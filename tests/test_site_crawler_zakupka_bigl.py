"""
CartoApp — Real Tests for:
  1. Universal Site Catalog Crawler (`mode="all"` on 14-item catalog + `mode="selected"` filtering)
  2. Zakupka.com & Bigl.ua Playwright Browser Adapters on realistic interactive sandboxes
  3. Zakupka.com (.xml YML) & Bigl.ua (.xlsx) Exporters
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from playwright.async_api import async_playwright

from backend.ai.gemini_engine import GeminiCardEngine
from backend.automation.adapters import autofill_product_on_page
from backend.automation.sandbox_pages import get_sandbox_html
from backend.db import Database
from backend.exporters.marketplace_exporters import export_batch_cards
from backend.ingestion.catalog_crawler import crawl_site_catalog
from backend.models import FieldFillSettings, RawProductInput


def _build_14_products_js() -> str:
    items = []
    for i in range(1, 15):
        items.append(
            {
                "id": f"NFC-{i:02d}",
                "title": f"NFC картка Google Відгуки Преміум #{i}",
                "price": 450 + i * 25,
                "category": "NFC картки та візитки",
                "brand": "DenisWeb Studio",
                "description": f"Стильна безконтактна NFC картка #{i} для миттєвого збору відгуків у Google Maps.",
                "images": [f"photos/card-{i:02d}/front.jpg"],
                "specs": {
                    "Колір": "Чорний матовий" if i % 2 else "Білий глянець",
                    "Матеріал": "ПВХ пластик",
                    "Країна виробник": "Україна",
                    "Гарантія": "12 місяців",
                },
            }
        )
    return "const PRODUCTS = " + json.dumps(items, ensure_ascii=False) + ";"


def _build_html_cards_page() -> str:
    cards = []
    for i in range(1, 7):
        cards.append(
            f"""
            <article class="product-card">
              <h3>NFC візитка Метал #{i}</h3>
              <span class="sku">Арт. MET-{i:02d}</span>
              <span class="price">{800 + i * 50} грн</span>
              <p class="description">Преміальна металева NFC візитка з лазерним гравіюванням.</p>
              <img src="/photos/metal-{i}.jpg" alt="Metal {i}">
              <ul><li>Матеріал: Метал</li><li>Колір: Чорний</li></ul>
            </article>
            """
        )
    return f"<!DOCTYPE html><html lang='uk'><body>{''.join(cards)}</body></html>"


class _CatalogMockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/js-catalog":
            html = "<!DOCTYPE html><html><head><script src='/products.js'></script></head><body><h1>NFC Catalog</h1></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        elif self.path == "/products.js":
            body = _build_14_products_js().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/html-catalog":
            body = _build_html_cards_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


class TestSiteCrawlerAndZakupkaBigl(unittest.IsolatedAsyncioTestCase):
    server: HTTPServer
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="carto_zk_test_", ignore_cleanup_errors=True)
        cls.tmp_path = Path(cls._tmp.name)
        cls.img_path = cls.tmp_path / "nfc_front.png"
        Image.new("RGB", (800, 800), (20, 120, 220)).save(cls.img_path)

        cls.server = HTTPServer(("127.0.0.1", 0), _CatalogMockHandler)
        port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls._tmp.cleanup()

    async def test_01_crawl_14_item_js_catalog_all_and_selected(self) -> None:
        # Mode ALL -> extracts all 14 products with exact prices, specs, and resolved image URLs
        res_all = await crawl_site_catalog(
            f"{self.base_url}/js-catalog",
            mode="all",
            allow_local_for_tests=True,
        )
        self.assertEqual(res_all["total_found_on_site"], 14)
        self.assertEqual(res_all["count"], 14)
        first = res_all["items"][0]
        self.assertEqual(first.sku, "NFC-01")
        self.assertEqual(first.raw_price, 475.0)
        self.assertEqual(first.raw_specs.get("Матеріал"), "ПВХ пластик")
        self.assertTrue(first.raw_images[0].startswith(self.base_url))

        # Mode SELECTED -> extracts strictly the 3 requested products (by SKU & by fuzzy title)
        res_sel = await crawl_site_catalog(
            f"{self.base_url}/js-catalog",
            mode="selected",
            filter_list="NFC-03\nNFC картка Google Відгуки Преміум #11\nNFC-14",
            allow_local_for_tests=True,
        )
        self.assertEqual(res_sel["total_found_on_site"], 14)
        self.assertEqual(res_sel["count"], 3)
        skus = [p.sku for p in res_sel["items"]]
        self.assertEqual(skus, ["NFC-03", "NFC-11", "NFC-14"])

    async def test_02_crawl_html_onpage_cards_catalog(self) -> None:
        res = await crawl_site_catalog(
            f"{self.base_url}/html-catalog",
            mode="selected",
            filter_list="MET-02\nNFC візитка Метал #5",
            allow_local_for_tests=True,
        )
        self.assertEqual(res["total_found_on_site"], 6)
        self.assertEqual(res["count"], 2)
        self.assertEqual([p.sku for p in res["items"]], ["MET-02", "MET-05"])

    async def test_03_playwright_zakupka_and_bigl_adapters_plus_exporters(self) -> None:
        db = Database(self.tmp_path / "zk_bigl.db")
        engine = GeminiCardEngine(db)
        raw = RawProductInput(
            raw_title="NFC картка Google Відгуки Преміум Чорна",
            sku="NFC-01",
            raw_price=550.0,
            brand="DenisWeb Studio",
            country="Україна",
            raw_category="NFC картки та візитки",
            raw_specs={
                "Колір": "Чорний матовий",
                "Матеріал": "ПВХ пластик",
                "Країна виробник": "Україна",
                "Гарантія": "12 місяців",
            },
            raw_images=[str(self.img_path)],
        )
        settings = FieldFillSettings(
            save_mode="draft",
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            card_zk = await engine.generate_card(raw, "zakupka", settings)
            card_zk.local_images = [str(self.img_path)]
            card_bg = await engine.generate_card(raw, "bigl", settings)
            card_bg.local_images = [str(self.img_path)]

            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                try:
                    # 1. Zakupka.com sandbox full autofill
                    page = await browser.new_page()
                    await page.set_content(get_sandbox_html("zakupka"))
                    res_zk = await autofill_product_on_page(page, card_zk, "zakupka", settings, engine, db)
                    self.assertTrue(res_zk.success, res_zk.error)
                    zk_payload = json.loads(await page.locator("#submitted-payload").inner_text())
                    self.assertEqual(zk_payload["marketplace"], "zakupka")
                    self.assertEqual(zk_payload["sku"], "NFC-01")
                    self.assertEqual(zk_payload["price"], "550")
                    self.assertEqual(zk_payload["brand"], "DenisWeb Studio")
                    self.assertEqual(zk_payload["category"], "NFC картки та візитки")
                    self.assertEqual(zk_payload["photos"], ["nfc_front.png"])
                    self.assertEqual((zk_payload["specs"].get("Матеріал") or "").lower(), "пвх пластик")
                    self.assertEqual(zk_payload["specs"].get("Гарантія"), "12 місяців")
                    await page.close()

                    # 2. Bigl.ua sandbox full autofill
                    page2 = await browser.new_page()
                    await page2.set_content(get_sandbox_html("bigl"))
                    res_bg = await autofill_product_on_page(page2, card_bg, "bigl", settings, engine, db)
                    self.assertTrue(res_bg.success, res_bg.error)
                    bg_payload = json.loads(await page2.locator("#submitted-payload").inner_text())
                    self.assertEqual(bg_payload["marketplace"], "bigl")
                    self.assertEqual(bg_payload["sku"], "NFC-01")
                    self.assertEqual(bg_payload["price"], "550")
                    self.assertEqual(bg_payload["photos"], ["nfc_front.png"])
                    await page2.close()
                finally:
                    await browser.close()

        # 3. Verify Zakupka XML & Bigl XLSX exporters
        zk_xml = export_batch_cards([card_zk], "zakupka", output_dir=self.tmp_path, batch_id=7)
        bg_xlsx = export_batch_cards([card_bg], "bigl", output_dir=self.tmp_path, batch_id=8)
        self.assertTrue(zk_xml.is_file() and zk_xml.suffix == ".xml")
        self.assertIn(b"<offer", zk_xml.read_bytes())
        self.assertTrue(bg_xlsx.is_file() and bg_xlsx.suffix == ".xlsx")


if __name__ == "__main__":
    unittest.main()
