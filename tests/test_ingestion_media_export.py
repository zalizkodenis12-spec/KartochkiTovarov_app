"""
End-to-end unit & integration tests for DWS Cards Ingestion, Media Pipeline, and Marketplace Exporters.
Run with: python -m unittest tests/test_ingestion_media_export.py -v
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import xlsxwriter
from PIL import Image, ImageDraw

from backend.exporters import export_batch_cards, export_csv
from backend.ingestion import parse_raw_text_lines, parse_tabular_bytes, scrape_donor_url
from backend.media import prepare_product_images
from backend.models import FieldFillSettings, GeneratedCardData


def _make_product_graphic_png(
    width: int,
    height: int,
    transparent_bg: bool = False,
    accent_rgb: tuple[int, int, int] = (30, 110, 220),
    variant: int = 1,
) -> bytes:
    """Create a realistic multi-shape synthetic product PNG in memory."""
    mode = "RGBA" if transparent_bg else "RGB"
    bg = (0, 0, 0, 0) if transparent_bg else (248, 250, 252)
    img = Image.new(mode, (width, height), bg)
    draw = ImageDraw.Draw(img)

    pad_x = int(width * 0.18)
    pad_y = int(height * 0.18)
    fill_main = (*accent_rgb, 255) if transparent_bg else accent_rgb
    fill_dark = (25, 30, 40, 255) if transparent_bg else (25, 30, 40)
    fill_light = (240, 190, 40, 255) if transparent_bg else (240, 190, 40)

    if variant == 1:
        draw.rounded_rectangle([pad_x, pad_y, width - pad_x, height - pad_y], radius=30, fill=fill_main)
        draw.ellipse(
            [int(width * 0.32), int(height * 0.30), int(width * 0.68), int(height * 0.66)],
            fill=fill_dark,
        )
        draw.rectangle(
            [int(width * 0.25), int(height * 0.72), int(width * 0.75), int(height * 0.78)],
            fill=fill_light,
        )
    else:
        draw.polygon(
            [
                (width // 2, pad_y),
                (width - pad_x, height - pad_y),
                (pad_x, height - pad_y),
            ],
            fill=fill_main,
        )
        draw.rectangle(
            [int(width * 0.38), int(height * 0.48), int(width * 0.62), int(height * 0.80)],
            fill=fill_light,
        )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _DonorTestHTTPServer:
    """Lightweight ephemeral local HTTP server serving donor HTML + test PNG assets."""

    def __init__(self, routes: dict[str, tuple[str, bytes]]) -> None:
        self.routes = routes
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.base_url: str = ""

    def __enter__(self) -> "_DonorTestHTTPServer":
        routes_ref = self.routes

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                path_only = self.path.split("?", 1)[0]
                if path_only in routes_ref:
                    ctype, payload = routes_ref[path_only]
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return  # Silence test console noise

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3.0)


class TestIngestionMediaExport(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="dws_test_"))
        self._created_media_dirs: list[Path] = []

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        for p in self._created_media_dirs:
            shutil.rmtree(p, ignore_errors=True)

    # ------------------------------------------------------------------
    # 1. Raw Text Lines Parser Tests
    # ------------------------------------------------------------------
    def test_parse_raw_text_lines_variants(self) -> None:
        raw_text = "\n".join(
            [
                "Навушники JBL Tune 510BT Black | JBL-510 | 1599 | https://donor.example.com/jbl-510",
                "Навушники Sony WH-CH520 Blue (арт. SONY-520) 1 899.50 грн",
                "Миша Logitech G102 Lightsync Black",
                "https://supplier.example.com/item/123",
            ]
        )

        items = parse_raw_text_lines(raw_text)
        self.assertEqual(len(items), 4)

        # Item 1: pipe-separated with SKU, price, donor URL
        self.assertEqual(items[0].raw_title, "Навушники JBL Tune 510BT Black")
        self.assertEqual(items[0].sku, "JBL-510")
        self.assertEqual(items[0].raw_price, 1599.0)
        self.assertEqual(items[0].currency, "UAH")
        self.assertEqual(items[0].donor_url, "https://donor.example.com/jbl-510")

        # Item 2: inline '(арт. SONY-520)' + '1 899.50 грн'
        self.assertEqual(items[1].raw_title, "Навушники Sony WH-CH520 Blue")
        self.assertEqual(items[1].sku, "SONY-520")
        self.assertAlmostEqual(items[1].raw_price or 0.0, 1899.50)

        # Item 3: bare title with model number G102 (must NOT treat 102 as price)
        self.assertEqual(items[2].raw_title, "Миша Logitech G102 Lightsync Black")
        self.assertIsNone(items[2].raw_price)
        self.assertEqual(items[2].sku, "")

        # Item 4: bare donor URL
        self.assertEqual(items[3].donor_url, "https://supplier.example.com/item/123")
        self.assertTrue(bool(items[3].raw_title))

    # ------------------------------------------------------------------
    # 2. CP1251 Semicolon CSV Parser Tests
    # ------------------------------------------------------------------
    def test_parse_cp1251_semicolon_csv(self) -> None:
        csv_text = (
            "Артикул;Наименование;Цена;Валюта;Бренд;Країна;Фото;Інтерфейс;Колір\r\n"
            "KB-77;Клавіатура механічна Ігровий Хід Їжак;2450,50;грн;Keychron;Китай;"
            "https://img.example.com/kb1.jpg, https://img.example.com/kb2.jpg;USB Type-C;Чорний\r\n"
        )
        cp1251_bytes = csv_text.encode("cp1251")
        parsed = parse_tabular_bytes(cp1251_bytes, "supplier_price_cp1251.csv")

        self.assertEqual(len(parsed), 1)
        p = parsed[0]
        self.assertEqual(p.sku, "KB-77")
        self.assertEqual(p.raw_title, "Клавіатура механічна Ігровий Хід Їжак")
        self.assertAlmostEqual(p.raw_price or 0.0, 2450.50)
        self.assertEqual(p.currency, "UAH")
        self.assertEqual(p.brand, "Keychron")
        self.assertEqual(p.country, "Китай")
        self.assertEqual(len(p.raw_images), 2)
        self.assertEqual(p.raw_specs["Інтерфейс"], "USB Type-C")
        self.assertEqual(p.raw_specs["Колір"], "Чорний")

    # ------------------------------------------------------------------
    # 3. Native Zero-Dependency XLSX Parser Tests (Multi-sheet, AA1 sparse, inlineStr)
    # ------------------------------------------------------------------
    def test_parse_native_xlsx_multisheet_sparse_and_inlinestr(self) -> None:
        xlsx_path = self.tmp_dir / "supplier_multi.xlsx"
        wb = xlsxwriter.Workbook(str(xlsx_path))
        ws1 = wb.add_worksheet("Sheet1")
        # Write headers at A1, C1 (skipping B1 to test sparse columns!), and AA1 (col index 26!)
        ws1.write_string(0, 0, "Назва")
        ws1.write_string(0, 2, "Ціна")
        ws1.write_string(0, 3, "Артикул")
        ws1.write_string(0, 26, "Матеріал корпусу")  # Column AA1!

        ws1.write_string(1, 0, "Термочашка Stanley Classic")
        ws1.write_number(1, 2, 1399)
        ws1.write_number(1, 3, 998877)  # Numeric SKU should parse cleanly as "998877" (no ".0")
        ws1.write_string(1, 26, "Нержавіюча сталь")

        ws2 = wb.add_worksheet("Sheet2")
        ws2.write_string(0, 0, "Title")
        ws2.write_string(0, 1, "SKU")
        ws2.write_string(0, 2, "Price")
        ws2.write_string(1, 0, "Ліхтарик Fenix E12")
        ws2.write_string(1, 1, "FNX-E12")
        ws2.write_number(1, 2, 1150.75)
        wb.close()

        items = parse_tabular_bytes(xlsx_path.read_bytes(), "supplier_multi.xlsx")
        self.assertEqual(len(items), 2)

        self.assertEqual(items[0].raw_title, "Термочашка Stanley Classic")
        self.assertEqual(items[0].raw_price, 1399.0)
        self.assertEqual(items[0].sku, "998877")
        self.assertEqual(items[0].raw_specs.get("Матеріал корпусу"), "Нержавіюча сталь")

        self.assertEqual(items[1].raw_title, "Ліхтарик Fenix E12")
        self.assertEqual(items[1].sku, "FNX-E12")
        self.assertAlmostEqual(items[1].raw_price or 0.0, 1150.75)

        # Also verify pure inlineStr (<c r="A1" t="inlineStr"><is><t>...</t></is></c>) without sharedStrings.xml
        inline_buf = io.BytesIO()
        with zipfile.ZipFile(inline_buf, "w") as zf:
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                """<?xml version="1.0" encoding="UTF-8"?>
                <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                  <sheetData>
                    <row r="1">
                      <c r="A1" t="inlineStr"><is><t>Назва</t></is></c>
                      <c r="B1" t="inlineStr"><is><t>SKU</t></is></c>
                      <c r="AA1" t="inlineStr"><is><t>Колір</t></is></c>
                    </row>
                    <row r="2">
                      <c r="A2" t="inlineStr"><is><t>Рюкзак міський</t></is></c>
                      <c r="B2" t="inlineStr"><is><t>BAG-01</t></is></c>
                      <c r="AA2" t="inlineStr"><is><t>Сірий</t></is></c>
                    </row>
                  </sheetData>
                </worksheet>""",
            )
        inline_items = parse_tabular_bytes(inline_buf.getvalue(), "inline_only.xlsx")
        self.assertEqual(len(inline_items), 1)
        self.assertEqual(inline_items[0].raw_title, "Рюкзак міський")
        self.assertEqual(inline_items[0].sku, "BAG-01")
        self.assertEqual(inline_items[0].raw_specs["Колір"], "Сірий")

    # ------------------------------------------------------------------
    # 4. Donor Scraper + Pillow Image Quality Pipeline (Local HTTP Server)
    # ------------------------------------------------------------------
    async def test_donor_scraper_and_image_pipeline_end_to_end(self) -> None:
        # Prepare Pillow test images:
        # 1) Valid 900x900 RGBA transparent PNG
        png_transparent_valid = _make_product_graphic_png(
            900, 900, transparent_bg=True, accent_rgb=(35, 115, 225), variant=1
        )
        # 2) Duplicate resized 650x650 copy of image #1 (must be caught by 16x16 perceptual hash!)
        with Image.open(io.BytesIO(png_transparent_valid)) as im_orig:
            im_dup = im_orig.resize((650, 650), Image.Resampling.LANCZOS)
            dup_buf = io.BytesIO()
            im_dup.save(dup_buf, format="PNG")
            png_resized_duplicate = dup_buf.getvalue()

        # 3) Distinct 1900x1400 RGB PNG (must be accepted and downscaled so max side == 1600px)
        png_large_distinct = _make_product_graphic_png(
            1900, 1400, transparent_bg=False, accent_rgb=(210, 65, 55), variant=2
        )

        # 4) Tiny 50x50 PNG (must be rejected by min_image_width/height filter!)
        png_tiny = _make_product_graphic_png(50, 50, transparent_bg=False)

        # 5) Thin ad banner 1500x200 PNG (aspect 7.5 > 2.8 -> must be rejected!)
        png_banner = _make_product_graphic_png(1500, 200, transparent_bg=False)

        donor_html_template = """<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>Кавоварка DeLonghi Dedica EC685.M | Магазин</title>
  <meta property="og:title" content="Кавоварка ріжкова DeLonghi Dedica EC685.M">
  <meta property="og:image" content="{base}/media/main_rgba.png">
  <meta property="product:price:amount" content="7499">
  <meta property="product:price:currency" content="UAH">
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "Product",
    "name": "Кавоварка ріжкова DeLonghi Dedica EC685.M",
    "sku": "DL-EC685M",
    "brand": {{"@type": "Brand", "name": "DeLonghi"}},
    "image": [
      "{base}/media/main_rgba.png",
      "{base}/media/main_duplicate_650.png",
      "{base}/media/angle_view_1900.png",
      "{base}/media/tiny_50x50.png",
      "{base}/media/thin_ad_shape.png",
      "{base}/media/watermark_promo.png",
      "{base}/static/brand_logo.svg"
    ],
    "offers": {{
      "@type": "Offer",
      "price": "7499.00",
      "priceCurrency": "UAH",
      "availability": "https://schema.org/InStock"
    }}
  }}
  </script>
</head>
<body>
  <nav class="breadcrumbs">
    <a href="/">Головна</a> &gt;
    <a href="/appliances">Побутова техніка</a> &gt;
    <a href="/coffee">Кавоварки</a> &gt;
    <span>Кавоварка ріжкова DeLonghi Dedica EC685.M</span>
  </nav>
  <h1>Кавоварка ріжкова DeLonghi Dedica EC685.M</h1>
  <div class="product-description">
    <p>Компактна металева ріжкова кавоварка з тиском 15 бар для ідеального еспресо та капучино.</p>
    <p>Швидкий нагрів термоблоку за 35 секунд.</p>
  </div>
  <table class="specs-table">
    <tr><th>Потужність</th><td>1300 Вт</td></tr>
    <tr><th>Тиск пари</th><td>15 бар</td></tr>
    <tr><th>Країна виробник</th><td>Італія</td></tr>
  </table>
  <div class="product-gallery">
    <img src="/media/main_rgba.png" alt="Кавоварка фото 1">
    <img src="/media/tiny_50x50.png" alt="Мініатюра">
    <img src="/static/site_icon.png" class="icon" alt="icon">
  </div>
</body>
</html>"""

        routes: dict[str, tuple[str, bytes]] = {
            "/media/main_rgba.png": ("image/png", png_transparent_valid),
            "/media/main_duplicate_650.png": ("image/png", png_resized_duplicate),
            "/media/angle_view_1900.png": ("image/png", png_large_distinct),
            "/media/tiny_50x50.png": ("image/png", png_tiny),
            "/media/thin_ad_shape.png": ("image/png", png_banner),
            "/media/watermark_promo.png": ("image/png", png_large_distinct),
            "/static/brand_logo.svg": ("image/svg+xml", b"<svg></svg>"),
            "/static/site_icon.png": ("image/png", png_tiny),
        }

        with _DonorTestHTTPServer(routes) as srv:
            html_bytes = donor_html_template.format(base=srv.base_url).encode("utf-8")
            routes["/product/delonghi-ec685"] = ("text/html; charset=utf-8", html_bytes)
            product_url = f"{srv.base_url}/product/delonghi-ec685"

            # Verify SSRF guard blocks loopback when allow_local_for_tests=False
            with self.assertRaises(ValueError):
                await scrape_donor_url(product_url, allow_local_for_tests=False)

            # Scrape donor page with allow_local_for_tests=True
            scraped = await scrape_donor_url(product_url, allow_local_for_tests=True)

            self.assertEqual(scraped.raw_title, "Кавоварка ріжкова DeLonghi Dedica EC685.M")
            self.assertEqual(scraped.sku, "DL-EC685M")
            self.assertEqual(scraped.raw_price, 7499.0)
            self.assertEqual(scraped.currency, "UAH")
            self.assertEqual(scraped.brand, "DeLonghi")
            self.assertEqual(scraped.country, "Італія")
            self.assertEqual(scraped.raw_category, "Побутова техніка > Кавоварки")
            self.assertIn("15 бар", scraped.raw_description)
            self.assertEqual(scraped.raw_specs["Потужність"], "1300 Вт")
            self.assertEqual(scraped.raw_specs["Тиск пари"], "15 бар")

            # Ensure SVG and icon URLs were already filtered out by donor_scraper
            for u in scraped.raw_images:
                self.assertNotIn(".svg", u)
                self.assertNotIn("site_icon", u)

            # Now run prepare_product_images on scraped images (plus banned watermark URL)
            settings = FieldFillSettings(
                max_photos=5,
                min_image_width=500,
                min_image_height=500,
                white_background_normalize=True,
                auto_search_photos_if_missing=True,
            )
            candidate_urls = [
                f"{srv.base_url}/media/main_rgba.png",
                f"{srv.base_url}/media/main_duplicate_650.png",  # Resized duplicate -> MUST deduplicate!
                f"{srv.base_url}/media/tiny_50x50.png",          # Too small (50x50) -> MUST reject!
                f"{srv.base_url}/media/thin_ad_shape.png",       # Aspect 7.5 -> MUST reject!
                f"{srv.base_url}/media/watermark_promo.png",     # Banned substring -> MUST reject!
                f"{srv.base_url}/media/angle_view_1900.png",     # Valid 2nd distinct image -> MUST keep & cap at 1600px!
            ]

            local_paths, remote_urls = await prepare_product_images(
                raw_images=candidate_urls,
                search_query=scraped.raw_title,
                settings=settings,
                product_key="TEST_DL_EC685M",
                allow_local_for_tests=True,
                search_enabled=False,
            )

            # Track created media folder for cleanup
            for lp in local_paths:
                self._created_media_dirs.append(Path(lp).parent)

            # Exactly 2 valid unique photos should survive!
            self.assertEqual(len(local_paths), 2)
            self.assertEqual(
                remote_urls,
                [
                    f"{srv.base_url}/media/main_rgba.png",
                    f"{srv.base_url}/media/angle_view_1900.png",
                ],
            )

            # Inspect saved JPEG #1: transparent corners must be composited onto pure white (#FFFFFF)
            with Image.open(local_paths[0]) as saved1:
                self.assertEqual(saved1.format, "JPEG")
                self.assertEqual(saved1.size, (900, 900))
                corner_px = saved1.getpixel((5, 5))
                self.assertTrue(all(c >= 252 for c in corner_px), f"Expected white corner, got {corner_px}")

            # Inspect saved JPEG #2: 1900x1400 must be resized down so max side == 1600px
            with Image.open(local_paths[1]) as saved2:
                self.assertEqual(saved2.format, "JPEG")
                self.assertEqual(max(saved2.size), 1600)

    async def test_image_pipeline_ddgs_graceful_fallback(self) -> None:
        """Verify DDGS fallback is invoked when <2 photos exist and never crashes on network errors."""
        settings = FieldFillSettings(max_photos=3, auto_search_photos_if_missing=True)
        with patch("backend.media.image_pipeline._search_ddgs_sync", side_effect=RuntimeError("Offline network")) as mock_ddg:
            local_paths, remote_urls = await prepare_product_images(
                raw_images=[],
                search_query="Пилосос Rowenta",
                settings=settings,
                product_key="TEST_DDG_ERR",
                allow_local_for_tests=True,
                search_enabled=True,
            )
            mock_ddg.assert_called_once()
            self.assertEqual(local_paths, [])
            self.assertEqual(remote_urls, [])

    # ------------------------------------------------------------------
    # 5. Exporters (Prom, Rozetka, Horoshop, Universal) & Round-Trip Integrity
    # ------------------------------------------------------------------
    def test_exporters_and_round_trip_integrity(self) -> None:
        cards = [
            GeneratedCardData(
                title_uk="Навушники бездротові JBL Tune 510BT Чорні",
                title_ru="Наушники беспроводные JBL Tune 510BT Черные",
                description_uk="Чистий фірмовий бас JBL Pure Bass та до 40 годин автономної роботи.",
                description_html_uk="<p>Чистий фірмовий бас <b>JBL Pure Bass</b> та до 40 годин автономної роботи.</p>",
                bullets_uk=["До 40 годин роботи", "Швидка зарядка Type-C"],
                brand="JBL",
                country="Китай",
                sku="JBL-T510BT-BLK",
                category_hint="Навушники та гарнітури",
                category_id="401",
                price=1599.0,
                currency="UAH",
                in_stock=True,
                keywords_uk=["навушники jbl", "блютуз навушники", "бездротові навушники"],
                specs={
                    "Тип підключення": "Bluetooth 5.0",
                    "Вага": "160 г",
                    "Колір": "Чорний",
                },
                remote_images=[
                    "https://cdn.example.com/jbl510_1.jpg",
                    "https://cdn.example.com/jbl510_2.jpg",
                ],
            ),
            GeneratedCardData(
                title_uk="Ігрова миша Logitech G102 Lightsync Біла",
                title_ru="Игровая мышь Logitech G102 Lightsync Белая",
                description_uk="Точний оптичний сенсор 8000 DPI з RGB підсвіткою.",
                description_html_uk="<p>Точний оптичний сенсор 8000 DPI з RGB підсвіткою.</p>",
                brand="Logitech",
                country="Швейцарія",
                sku="LOGI-G102-WHT",
                category_hint="Комп'ютерні миші",
                category_id="402",
                price=999.50,
                currency="UAH",
                in_stock=False,
                keywords_uk=["миша logitech", "ігрова миша"],
                specs={
                    "Тип підключення": "Дротове USB",
                    "Вага": "85 г",
                    "Роздільна здатність": "8000 DPI",
                },
                remote_images=["https://cdn.example.com/g102_1.jpg"],
            ),
        ]

        # A) Prom.ua XLSX export + Round-Trip re-parse via native XLSX parser
        prom_path = export_batch_cards(cards, marketplace="prom", output_dir=self.tmp_dir, batch_id=10)
        self.assertTrue(prom_path.is_file())
        self.assertEqual(prom_path.suffix, ".xlsx")

        prom_reparsed = parse_tabular_bytes(prom_path.read_bytes(), prom_path.name)
        self.assertEqual(len(prom_reparsed), 2)

        p0, p1 = prom_reparsed[0], prom_reparsed[1]
        self.assertEqual(p0.sku, "JBL-T510BT-BLK")
        self.assertEqual(p0.raw_title, "Навушники бездротові JBL Tune 510BT Чорні")
        self.assertEqual(p0.raw_price, 1599.0)
        self.assertEqual(p0.currency, "UAH")
        self.assertTrue(p0.in_stock)
        self.assertEqual(p0.brand, "JBL")
        self.assertEqual(p0.country, "Китай")
        self.assertEqual(p0.raw_category, "Навушники та гарнітури")
        self.assertEqual(p0.raw_images, ["https://cdn.example.com/jbl510_1.jpg", "https://cdn.example.com/jbl510_2.jpg"])
        self.assertEqual(p0.raw_specs["Тип підключення"], "Bluetooth 5.0")
        self.assertEqual(p0.raw_specs["Вага"], "160 г")
        self.assertEqual(p0.raw_specs["Колір"], "Чорний")

        self.assertEqual(p1.sku, "LOGI-G102-WHT")
        self.assertAlmostEqual(p1.raw_price or 0.0, 999.50)
        self.assertFalse(p1.in_stock)
        self.assertEqual(p1.raw_specs["Вага"], "85 г")
        self.assertEqual(p1.raw_specs["Роздільна здатність"], "8000 DPI")

        # B) Rozetka YML XML export + Round-Trip re-parse via XML/YML parser
        roz_path = export_batch_cards(cards, marketplace="rozetka", output_dir=self.tmp_dir, batch_id=11)
        self.assertTrue(roz_path.is_file())
        self.assertEqual(roz_path.suffix, ".xml")
        raw_xml_text = roz_path.read_text(encoding="utf-8")
        self.assertIn("<![CDATA[", raw_xml_text)
        self.assertIn("<yml_catalog", raw_xml_text)

        roz_reparsed = parse_tabular_bytes(roz_path.read_bytes(), roz_path.name)
        self.assertEqual(len(roz_reparsed), 2)

        r0, r1 = roz_reparsed[0], roz_reparsed[1]
        self.assertEqual(r0.sku, "JBL-T510BT-BLK")
        self.assertEqual(r0.raw_title, "Навушники бездротові JBL Tune 510BT Чорні")
        self.assertEqual(r0.raw_price, 1599.0)
        self.assertEqual(r0.raw_category, "Навушники та гарнітури")
        self.assertEqual(r0.brand, "JBL")
        self.assertEqual(r0.country, "Китай")
        self.assertTrue(r0.in_stock)
        self.assertIn("JBL Pure Bass", r0.raw_description)
        self.assertEqual(r0.raw_images, ["https://cdn.example.com/jbl510_1.jpg", "https://cdn.example.com/jbl510_2.jpg"])
        self.assertEqual(r0.raw_specs["Вага"], "160 г")
        self.assertEqual(r0.raw_specs["Колір"], "Чорний")

        self.assertEqual(r1.sku, "LOGI-G102-WHT")
        self.assertAlmostEqual(r1.raw_price or 0.0, 999.50)
        self.assertFalse(r1.in_stock)
        self.assertEqual(r1.raw_category, "Комп'ютерні миші")

        # C) Horoshop XLSX & CSV + Universal XLSX exports
        horo_path = export_batch_cards(cards, marketplace="horoshop", output_dir=self.tmp_dir, batch_id=12)
        self.assertTrue(horo_path.is_file())
        horo_reparsed = parse_tabular_bytes(horo_path.read_bytes(), horo_path.name)
        self.assertEqual(len(horo_reparsed), 2)
        self.assertEqual(horo_reparsed[0].raw_specs["Колір"], "Чорний")
        self.assertEqual(horo_reparsed[1].raw_specs["Роздільна здатність"], "8000 DPI")

        csv_path = export_csv(cards, self.tmp_dir / "horoshop_export.csv")
        self.assertTrue(csv_path.is_file())
        csv_reparsed = parse_tabular_bytes(csv_path.read_bytes(), csv_path.name)
        self.assertEqual(len(csv_reparsed), 2)
        self.assertEqual(csv_reparsed[0].sku, "JBL-T510BT-BLK")

        univ_path = export_batch_cards(cards, marketplace="olx", output_dir=self.tmp_dir, batch_id=13)
        self.assertTrue(univ_path.is_file())
        univ_reparsed = parse_tabular_bytes(univ_path.read_bytes(), univ_path.name)
        self.assertEqual(len(univ_reparsed), 2)

    # ------------------------------------------------------------------
    # 6. Standalone Supplier YML Feed + Local Disk Image Input Tests
    # ------------------------------------------------------------------
    async def test_supplier_yml_feed_and_local_image_file_input(self) -> None:
        yml_feed = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog date="2026-12-01 12:00">
  <shop>
    <categories>
      <category id="10">Спорт і туризм</category>
      <category id="25" parentId="10">Термоси та пляшки</category>
    </categories>
    <offers>
      <offer id="TRM-900" available="true">
        <name>Термос Tramp Expedition Line 0.9 л</name>
        <name_ua>Термос туристичний Tramp Expedition Line 0.9 л Оливковий</name_ua>
        <vendor>Tramp</vendor>
        <vendorCode>TRC-027-OLIVE</vendorCode>
        <price>1120</price>
        <currencyId>UAH</currencyId>
        <categoryId>25</categoryId>
        <picture>https://supplier.example.com/tramp_1.jpg</picture>
        <picture>https://supplier.example.com/tramp_2.jpg</picture>
        <description><![CDATA[<p>Надійний експедиційний термос із подвійними стінками.</p>]]></description>
        <param name="Об'єм" unit="л">0.9</param>
        <param name="Країна реєстрації бренду">Естонія</param>
      </offer>
    </offers>
  </shop>
</yml_catalog>""".encode("utf-8")

        parsed = parse_tabular_bytes(yml_feed, "supplier_feed.yml")
        self.assertEqual(len(parsed), 1)
        item = parsed[0]
        self.assertEqual(item.raw_title, "Термос туристичний Tramp Expedition Line 0.9 л Оливковий")
        self.assertEqual(item.sku, "TRC-027-OLIVE")
        self.assertEqual(item.raw_price, 1120.0)
        self.assertEqual(item.raw_category, "Термоси та пляшки")
        self.assertEqual(item.brand, "Tramp")
        self.assertEqual(item.country, "Естонія")
        self.assertEqual(item.raw_specs["Об'єм"], "0.9 л")
        self.assertEqual(len(item.raw_images), 2)

        # Also test prepare_product_images reading a valid local disk PNG path
        local_png = self.tmp_dir / "local_product_photo.png"
        local_png.write_bytes(_make_product_graphic_png(800, 800, transparent_bg=True))
        settings = FieldFillSettings(max_photos=3, auto_search_photos_if_missing=False)

        local_out, remote_out = await prepare_product_images(
            raw_images=[str(local_png)],
            search_query=item.raw_title,
            settings=settings,
            product_key="TEST_LOCAL_PNG",
            allow_local_for_tests=True,
            search_enabled=False,
        )
        for lp in local_out:
            self._created_media_dirs.append(Path(lp).parent)

        self.assertEqual(len(local_out), 1)
        self.assertEqual(remote_out, [])
        self.assertTrue(Path(local_out[0]).is_file())


if __name__ == "__main__":
    unittest.main()
