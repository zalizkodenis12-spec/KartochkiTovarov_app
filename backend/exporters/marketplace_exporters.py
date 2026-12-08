"""
DWS Cards — Marketplace Exporters
Generates ready-to-import files for Prom.ua (.xlsx), Rozetka (.xml YML),
Horoshop (.xlsx & .csv), and Universal/OLX/OpenCart (.xlsx).
"""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from lxml import etree
import xlsxwriter

from backend.config import EXPORTS_DIR
from backend.models import GeneratedCardData

_ILLEGAL_XML_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)

_SPEC_UNIT_SPLIT_RE = re.compile(
    r"^(?P<num>\d+(?:[.,]\d+)?)\s+(?P<unit>г|кг|мг|мм|см|м|км|мл|л|вт|квт|а|ма|в|кв|гц|кгц|мгц|ггц|мб|гб|тб|маг|год|хв|с|дюйм(?:ів|а)?|шт\.?|%)$",
    re.IGNORECASE,
)


def _xml_safe(text: str | None) -> str:
    if not text:
        return ""
    return _ILLEGAL_XML_CHARS_RE.sub("", str(text))


def _make_cdata(text: str | None) -> etree.CDATA:
    cleaned = _xml_safe(text)
    # Prevent premature CDATA termination if description contains ']]>'
    cleaned = cleaned.replace("]]>", "]]]]><![CDATA[>")
    return etree.CDATA(cleaned)


def _split_spec_value_and_unit(raw_value: str) -> tuple[str, str]:
    """
    Split obvious numeric+unit values like '250 г' -> ('250', 'г') for Prom.ua triplets,
    leaving compound or non-unit values like 'Bluetooth 5.0' or 'Чорний' intact as ('...', '').
    """
    val = (raw_value or "").strip()
    m = _SPEC_UNIT_SPLIT_RE.match(val)
    if m:
        return m.group("num"), m.group("unit")
    return val, ""


def _card_images_for_export(card: GeneratedCardData) -> list[str]:
    """Prefer remote HTTP(S) image URLs for marketplace feeds; fallback to local filenames only if remote empty."""
    if card.remote_images:
        return [u.strip() for u in card.remote_images if u and u.strip()]
    return []


def _format_price_xml(price: float) -> str:
    if float(price).is_integer():
        return str(int(round(price)))
    return f"{price:.2f}"


def _collect_unique_spec_keys(cards: list[GeneratedCardData]) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    for card in cards:
        for k in card.specs.keys():
            clean_k = k.strip()
            if clean_k and clean_k not in seen:
                seen.add(clean_k)
                keys.append(clean_k)
    return keys


# ---------------------------------------------------------------------------
# Main Batch Dispatcher
# ---------------------------------------------------------------------------

def export_batch_cards(
    cards: list[GeneratedCardData],
    marketplace: str,
    output_dir: Path | None = None,
    batch_id: int = 0,
) -> Path:
    """
    Export a list of GeneratedCardData items to the native import file format
    of the requested marketplace ('prom', 'rozetka', 'horoshop', or universal .xlsx).
    """
    target_dir = Path(output_dir) if output_dir is not None else EXPORTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    mp = (marketplace or "universal").strip().lower()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_mp = re.sub(r"[^a-z0-9_\-]+", "_", mp) or "universal"

    if mp == "prom":
        out_path = target_dir / f"carto_prom_batch_{batch_id}_{stamp}.xlsx"
        return export_prom_xlsx(cards, out_path)
    if mp == "bigl":
        out_path = target_dir / f"carto_bigl_batch_{batch_id}_{stamp}.xlsx"
        return export_prom_xlsx(cards, out_path)
    if mp == "rozetka":
        out_path = target_dir / f"carto_rozetka_batch_{batch_id}_{stamp}.xml"
        return export_rozetka_xml(cards, out_path)
    if mp == "zakupka":
        out_path = target_dir / f"carto_zakupka_batch_{batch_id}_{stamp}.xml"
        return export_rozetka_xml(cards, out_path)
    if mp == "horoshop":
        out_path = target_dir / f"carto_horoshop_batch_{batch_id}_{stamp}.xlsx"
        return export_horoshop_xlsx(cards, out_path)
    if mp == "shafa":
        out_path = target_dir / f"carto_shafa_batch_{batch_id}_{stamp}.xlsx"
        return export_shafa_xlsx(cards, out_path)

    out_path = target_dir / f"carto_{safe_mp}_batch_{batch_id}_{stamp}.xlsx"
    return export_universal_xlsx(cards, out_path, marketplace_label=mp.upper())


# ---------------------------------------------------------------------------
# 1. Prom.ua Official Ukrainian XLSX Exporter
# ---------------------------------------------------------------------------

def export_prom_xlsx(cards: list[GeneratedCardData], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    max_specs = max((len(c.specs) for c in cards), default=0)

    base_headers = [
        "Код_товару",
        "Назва_позиції_укр",
        "Назва_позиції",
        "Пошукові_запити_укр",
        "Опис_укр",
        "Тип_товару",
        "Ціна",
        "Валюта",
        "Одиниця_виміру",
        "Посилання_зображення",
        "Наявність",
        "Виробник",
        "Країна_виробник",
        "Назва_групи",
    ]

    spec_headers: list[str] = []
    for _ in range(max_specs):
        spec_headers.extend(
            [
                "Назва_Характеристики",
                "Вимір_Характеристики",
                "Значення_Характеристики",
            ]
        )

    headers = base_headers + spec_headers

    wb = xlsxwriter.Workbook(str(output_path), {"strings_to_urls": False})
    try:
        ws = wb.add_worksheet("Export Products Sheet")
        header_fmt = wb.add_format(
            {
                "bold": True,
                "bg_color": "#1E293B",
                "font_color": "#FFFFFF",
                "border": 1,
                "valign": "vcenter",
            }
        )
        cell_fmt = wb.add_format({"valign": "top", "border": 1})
        price_fmt = wb.add_format({"valign": "top", "border": 1, "num_format": "0.##"})

        ws.freeze_panes(1, 0)
        ws.set_row(0, 24)

        for col_idx, h_text in enumerate(headers):
            ws.write_string(0, col_idx, h_text, header_fmt)

        col_widths = [16, 38, 34, 30, 46, 12, 12, 10, 14, 42, 12, 18, 18, 24]
        for idx, w in enumerate(col_widths):
            ws.set_column(idx, idx, w)
        if max_specs > 0:
            ws.set_column(len(base_headers), len(headers) - 1, 20)

        for row_idx, card in enumerate(cards, start=1):
            desc_uk = card.description_html_uk or card.description_uk
            images_str = ", ".join(_card_images_for_export(card))
            keywords_str = ", ".join(k.strip() for k in card.keywords_uk if k.strip())

            ws.write_string(row_idx, 0, card.sku or "", cell_fmt)
            ws.write_string(row_idx, 1, card.title_uk or "", cell_fmt)
            ws.write_string(row_idx, 2, card.title_ru or card.title_uk or "", cell_fmt)
            ws.write_string(row_idx, 3, keywords_str, cell_fmt)
            ws.write_string(row_idx, 4, desc_uk or "", cell_fmt)
            ws.write_string(row_idx, 5, "r", cell_fmt)

            if card.price is not None:
                ws.write_number(row_idx, 6, float(card.price), price_fmt)
            else:
                ws.write_string(row_idx, 6, "", cell_fmt)

            ws.write_string(row_idx, 7, card.currency or "UAH", cell_fmt)
            ws.write_string(row_idx, 8, "шт.", cell_fmt)
            ws.write_string(row_idx, 9, images_str, cell_fmt)
            ws.write_string(row_idx, 10, "+" if card.in_stock else "-", cell_fmt)
            ws.write_string(row_idx, 11, card.brand or "", cell_fmt)
            ws.write_string(row_idx, 12, card.country or "", cell_fmt)
            ws.write_string(row_idx, 13, card.category_hint or "", cell_fmt)

            spec_items = list(card.specs.items())
            for spec_i in range(max_specs):
                base_col = len(base_headers) + spec_i * 3
                if spec_i < len(spec_items):
                    s_name, s_raw_val = spec_items[spec_i]
                    s_val, s_unit = _split_spec_value_and_unit(s_raw_val)
                    ws.write_string(row_idx, base_col, s_name, cell_fmt)
                    ws.write_string(row_idx, base_col + 1, s_unit, cell_fmt)
                    ws.write_string(row_idx, base_col + 2, s_val, cell_fmt)
                else:
                    ws.write_string(row_idx, base_col, "", cell_fmt)
                    ws.write_string(row_idx, base_col + 1, "", cell_fmt)
                    ws.write_string(row_idx, base_col + 2, "", cell_fmt)
    finally:
        wb.close()

    return output_path


# ---------------------------------------------------------------------------
# 2. Rozetka UTF-8 YML / XML Price-List Exporter
# ---------------------------------------------------------------------------

def export_rozetka_xml(cards: list[GeneratedCardData], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    yml_catalog = etree.Element("yml_catalog", date=now_str)
    shop = etree.SubElement(yml_catalog, "shop")

    etree.SubElement(shop, "name").text = "DWS Cards"
    etree.SubElement(shop, "company").text = "DWS Cards"

    # Currencies
    currencies_el = etree.SubElement(shop, "currencies")
    seen_currencies: list[str] = ["UAH"]
    for c in cards:
        cur = (c.currency or "UAH").strip().upper()
        if cur and cur not in seen_currencies:
            seen_currencies.append(cur)
    for cur_code in seen_currencies:
        etree.SubElement(currencies_el, "currency", id=cur_code, rate="1")

    # Categories mapping
    categories_el = etree.SubElement(shop, "categories")
    cat_name_to_id: dict[str, str] = {}
    used_cat_ids: set[str] = set()
    next_auto_id = 1

    for c in cards:
        cat_label = _xml_safe(c.category_hint).strip() or "Товари"
        explicit_id = _xml_safe(c.category_id).strip()
        if cat_label not in cat_name_to_id:
            if explicit_id and explicit_id not in used_cat_ids:
                cid = explicit_id
            else:
                while str(next_auto_id) in used_cat_ids:
                    next_auto_id += 1
                cid = str(next_auto_id)
                next_auto_id += 1
            used_cat_ids.add(cid)
            cat_name_to_id[cat_label] = cid
            cat_el = etree.SubElement(categories_el, "category", id=cid)
            cat_el.text = cat_label

    if not cat_name_to_id:
        cat_el = etree.SubElement(categories_el, "category", id="1")
        cat_el.text = "Товари"
        cat_name_to_id["Товари"] = "1"

    # Offers
    offers_el = etree.SubElement(shop, "offers")
    used_offer_ids: set[str] = set()

    for idx, card in enumerate(cards, start=1):
        raw_id = _xml_safe(card.sku).strip() or f"item-{idx}"
        offer_id = re.sub(r"\s+", "_", raw_id)
        if offer_id in used_offer_ids:
            offer_id = f"{offer_id}-{idx}"
        used_offer_ids.add(offer_id)

        avail_str = "true" if card.in_stock else "false"
        offer_el = etree.SubElement(offers_el, "offer", id=offer_id, available=avail_str)

        name_el = etree.SubElement(offer_el, "name")
        name_el.text = _xml_safe(card.title_ru or card.title_uk)

        name_ua_el = etree.SubElement(offer_el, "name_ua")
        name_ua_el.text = _xml_safe(card.title_uk)

        cat_label = _xml_safe(card.category_hint).strip() or "Товари"
        etree.SubElement(offer_el, "categoryId").text = cat_name_to_id[cat_label]

        if card.price is not None:
            etree.SubElement(offer_el, "price").text = _format_price_xml(card.price)

        etree.SubElement(offer_el, "currencyId").text = _xml_safe(card.currency or "UAH").upper()
        etree.SubElement(offer_el, "stock_quantity").text = "100" if card.in_stock else "0"

        etree.SubElement(offer_el, "vendor").text = _xml_safe(card.brand)
        etree.SubElement(offer_el, "vendorCode").text = _xml_safe(card.sku or offer_id)

        if card.country:
            etree.SubElement(offer_el, "country_of_origin").text = _xml_safe(card.country)

        for pic_url in _card_images_for_export(card):
            etree.SubElement(offer_el, "picture").text = _xml_safe(pic_url)

        desc_uk = card.description_html_uk or card.description_uk
        desc_ru_or_uk = card.description_ru or desc_uk

        desc_el = etree.SubElement(offer_el, "description")
        desc_el.text = _make_cdata(desc_ru_or_uk)

        desc_ua_el = etree.SubElement(offer_el, "description_ua")
        desc_ua_el.text = _make_cdata(desc_uk)

        for spec_k, spec_v in card.specs.items():
            clean_k = _xml_safe(spec_k).strip()
            clean_v = _xml_safe(spec_v).strip()
            if clean_k and clean_v:
                param_el = etree.SubElement(offer_el, "param", name=clean_k)
                param_el.text = clean_v

    xml_bytes = etree.tostring(
        yml_catalog,
        encoding="utf-8",
        xml_declaration=True,
        pretty_print=True,
    )
    output_path.write_bytes(xml_bytes)
    return output_path


# ---------------------------------------------------------------------------
# 3. Horoshop XLSX & CSV Exporters
# ---------------------------------------------------------------------------

_HOROSHOP_CORE_HEADERS = [
    "Артикул",
    "Назва (UA)",
    "Назва (RU)",
    "Категорія",
    "Ціна",
    "Валюта",
    "Наявність",
    "Бренд",
    "Країна виробництва",
    "Ключові слова",
    "Опис (UA)",
    "Фото",
]


def _resolve_dynamic_spec_columns(
    cards: list[GeneratedCardData],
    reserved_headers: list[str],
) -> list[tuple[str, str]]:
    """
    Returns list of (spec_dict_key, header_column_label), avoiding accidental name collisions
    with reserved core marketplace columns.
    """
    reserved_lower = {h.strip().lower() for h in reserved_headers}
    spec_keys = _collect_unique_spec_keys(cards)
    out: list[tuple[str, str]] = []
    for k in spec_keys:
        col_title = f"Характеристика: {k}" if k.lower() in reserved_lower else k
        out.append((k, col_title))
    return out


def export_horoshop_xlsx(cards: list[GeneratedCardData], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec_cols = _resolve_dynamic_spec_columns(cards, _HOROSHOP_CORE_HEADERS)
    headers = _HOROSHOP_CORE_HEADERS + [col_label for _, col_label in spec_cols]

    wb = xlsxwriter.Workbook(str(output_path), {"strings_to_urls": False})
    try:
        ws = wb.add_worksheet("Horoshop Import")
        header_fmt = wb.add_format(
            {
                "bold": True,
                "bg_color": "#0F766E",
                "font_color": "#FFFFFF",
                "border": 1,
                "valign": "vcenter",
            }
        )
        cell_fmt = wb.add_format({"valign": "top", "border": 1})
        price_fmt = wb.add_format({"valign": "top", "border": 1, "num_format": "0.##"})

        ws.freeze_panes(1, 0)
        ws.set_row(0, 24)

        for col_idx, h_text in enumerate(headers):
            ws.write_string(0, col_idx, h_text, header_fmt)

        widths = [16, 38, 34, 24, 12, 10, 18, 18, 20, 30, 46, 40]
        for idx, w in enumerate(widths):
            ws.set_column(idx, idx, w)
        if spec_cols:
            ws.set_column(len(_HOROSHOP_CORE_HEADERS), len(headers) - 1, 20)

        for row_idx, card in enumerate(cards, start=1):
            desc_uk = card.description_html_uk or card.description_uk
            photos_str = "; ".join(_card_images_for_export(card))
            kw_str = ", ".join(k.strip() for k in card.keywords_uk if k.strip())
            stock_label = "В наявності" if card.in_stock else "Немає в наявності"

            ws.write_string(row_idx, 0, card.sku or "", cell_fmt)
            ws.write_string(row_idx, 1, card.title_uk or "", cell_fmt)
            ws.write_string(row_idx, 2, card.title_ru or "", cell_fmt)
            ws.write_string(row_idx, 3, card.category_hint or "", cell_fmt)

            if card.price is not None:
                ws.write_number(row_idx, 4, float(card.price), price_fmt)
            else:
                ws.write_string(row_idx, 4, "", cell_fmt)

            ws.write_string(row_idx, 5, card.currency or "UAH", cell_fmt)
            ws.write_string(row_idx, 6, stock_label, cell_fmt)
            ws.write_string(row_idx, 7, card.brand or "", cell_fmt)
            ws.write_string(row_idx, 8, card.country or "", cell_fmt)
            ws.write_string(row_idx, 9, kw_str, cell_fmt)
            ws.write_string(row_idx, 10, desc_uk or "", cell_fmt)
            ws.write_string(row_idx, 11, photos_str, cell_fmt)

            for offset, (spec_key, _) in enumerate(spec_cols):
                col_i = len(_HOROSHOP_CORE_HEADERS) + offset
                ws.write_string(row_idx, col_i, card.specs.get(spec_key, ""), cell_fmt)
    finally:
        wb.close()

    return output_path


def export_csv(
    cards: list[GeneratedCardData],
    output_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8-sig",
) -> Path:
    """Export cards to a Horoshop/Universal compatible CSV file (UTF-8 BOM by default)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec_cols = _resolve_dynamic_spec_columns(cards, _HOROSHOP_CORE_HEADERS)
    headers = _HOROSHOP_CORE_HEADERS + [col_label for _, col_label in spec_cols]

    with output_path.open("w", encoding=encoding, newline="") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(headers)
        for card in cards:
            desc_uk = card.description_html_uk or card.description_uk
            photos_str = ", ".join(_card_images_for_export(card))
            kw_str = ", ".join(k.strip() for k in card.keywords_uk if k.strip())
            stock_label = "В наявності" if card.in_stock else "Немає в наявності"
            price_str = (
                _format_price_xml(card.price)
                if card.price is not None
                else ""
            )

            row = [
                card.sku or "",
                card.title_uk or "",
                card.title_ru or "",
                card.category_hint or "",
                price_str,
                card.currency or "UAH",
                stock_label,
                card.brand or "",
                card.country or "",
                kw_str,
                desc_uk or "",
                photos_str,
            ]
            for spec_key, _ in spec_cols:
                row.append(card.specs.get(spec_key, ""))
            writer.writerow(row)

    return output_path


# ---------------------------------------------------------------------------
# 4. Rich Universal XLSX Exporter (OLX / OpenCart / Universal)
# ---------------------------------------------------------------------------

def export_universal_xlsx(
    cards: list[GeneratedCardData],
    output_path: Path,
    marketplace_label: str = "UNIVERSAL",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    core_headers = [
        "Артикул",
        "Назва (UA)",
        "Назва (RU)",
        "Категорія",
        "Ціна",
        "Валюта",
        "Наявність",
        "Стан",
        "Бренд",
        "Країна виробництва",
        "Ключові слова",
        "Опис (UA)",
        "Фото",
    ]
    spec_cols = _resolve_dynamic_spec_columns(cards, core_headers)
    headers = core_headers + [col_label for _, col_label in spec_cols]

    wb = xlsxwriter.Workbook(str(output_path), {"strings_to_urls": False})
    try:
        sheet_title = f"DWS {marketplace_label}"[:31]
        ws = wb.add_worksheet(sheet_title)

        header_fmt = wb.add_format(
            {
                "bold": True,
                "bg_color": "#312E81",
                "font_color": "#FFFFFF",
                "border": 1,
                "valign": "vcenter",
            }
        )
        even_fmt = wb.add_format({"valign": "top", "border": 1, "bg_color": "#FFFFFF"})
        odd_fmt = wb.add_format({"valign": "top", "border": 1, "bg_color": "#F8FAFC"})
        even_price_fmt = wb.add_format(
            {"valign": "top", "border": 1, "bg_color": "#FFFFFF", "num_format": "#,##0.##"}
        )
        odd_price_fmt = wb.add_format(
            {"valign": "top", "border": 1, "bg_color": "#F8FAFC", "num_format": "#,##0.##"}
        )

        ws.freeze_panes(1, 0)
        ws.set_row(0, 26)

        for col_idx, h_text in enumerate(headers):
            ws.write_string(0, col_idx, h_text, header_fmt)

        widths = [16, 40, 34, 24, 14, 10, 16, 12, 18, 20, 30, 48, 42]
        for idx, w in enumerate(widths):
            ws.set_column(idx, idx, w)
        if spec_cols:
            ws.set_column(len(core_headers), len(headers) - 1, 20)

        for row_idx, card in enumerate(cards, start=1):
            rfmt = odd_fmt if (row_idx % 2 == 1) else even_fmt
            pfmt = odd_price_fmt if (row_idx % 2 == 1) else even_price_fmt

            desc_uk = card.description_uk or card.description_html_uk
            photos_str = ", ".join(_card_images_for_export(card))
            kw_str = ", ".join(k.strip() for k in card.keywords_uk if k.strip())
            stock_str = "В наявності" if card.in_stock else "Немає"
            cond_str = "Новий" if card.condition == "new" else "Вживаний"

            ws.write_string(row_idx, 0, card.sku or "", rfmt)
            ws.write_string(row_idx, 1, card.title_uk or "", rfmt)
            ws.write_string(row_idx, 2, card.title_ru or "", rfmt)
            ws.write_string(row_idx, 3, card.category_hint or "", rfmt)

            if card.price is not None:
                ws.write_number(row_idx, 4, float(card.price), pfmt)
            else:
                ws.write_string(row_idx, 4, "", rfmt)

            ws.write_string(row_idx, 5, card.currency or "UAH", rfmt)
            ws.write_string(row_idx, 6, stock_str, rfmt)
            ws.write_string(row_idx, 7, cond_str, rfmt)
            ws.write_string(row_idx, 8, card.brand or "", rfmt)
            ws.write_string(row_idx, 9, card.country or "", rfmt)
            ws.write_string(row_idx, 10, kw_str, rfmt)
            ws.write_string(row_idx, 11, desc_uk or "", rfmt)
            ws.write_string(row_idx, 12, photos_str, rfmt)

            for offset, (spec_key, _) in enumerate(spec_cols):
                col_i = len(core_headers) + offset
                ws.write_string(row_idx, col_i, card.specs.get(spec_key, ""), rfmt)
    finally:
        wb.close()

    return output_path


# ---------------------------------------------------------------------------
# 5. Shafa.ua XLSX & CSV Exporters (20-30 SEO Keyword Tags + Brand/Condition/Color/Size)
# ---------------------------------------------------------------------------

_SHAFA_CORE_HEADERS = [
    "Артикул",
    "Назва (UA)",
    "Назва (RU)",
    "Категорія",
    "Бренд",
    "Стан",
    "Розмір",
    "Колір",
    "Ціна",
    "Валюта",
    "Наявність",
    "Ключові слова (теги Shafa)",
    "Опис (UA)",
    "Фото",
]


def _extract_shafa_spec(card: GeneratedCardData, keys: tuple[str, ...]) -> str:
    for k, v in (card.specs or {}).items():
        kl = k.strip().lower()
        if any(target in kl for target in keys) and str(v or "").strip():
            return str(v).strip()
    return ""


def export_shafa_xlsx(cards: list[GeneratedCardData], output_path: Path) -> Path:
    """Export cards to a clean Shafa.ua-ready XLSX workbook with full 20-30 keyword tags."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec_cols = _resolve_dynamic_spec_columns(cards, _SHAFA_CORE_HEADERS)
    headers = _SHAFA_CORE_HEADERS + [col_label for _, col_label in spec_cols]

    wb = xlsxwriter.Workbook(str(output_path), {"strings_to_urls": False})
    try:
        ws = wb.add_worksheet("Shafa.ua Import")
        header_fmt = wb.add_format(
            {
                "bold": True,
                "bg_color": "#BE185D",
                "font_color": "#FFFFFF",
                "border": 1,
                "valign": "vcenter",
            }
        )
        even_fmt = wb.add_format({"valign": "top", "border": 1, "bg_color": "#FFFFFF"})
        odd_fmt = wb.add_format({"valign": "top", "border": 1, "bg_color": "#FDF2F8"})
        even_price_fmt = wb.add_format(
            {"valign": "top", "border": 1, "bg_color": "#FFFFFF", "num_format": "#,##0.##"}
        )
        odd_price_fmt = wb.add_format(
            {"valign": "top", "border": 1, "bg_color": "#FDF2F8", "num_format": "#,##0.##"}
        )

        ws.freeze_panes(1, 0)
        ws.set_row(0, 26)

        for col_idx, h_text in enumerate(headers):
            ws.write_string(0, col_idx, h_text, header_fmt)

        widths = [16, 40, 34, 24, 18, 16, 14, 16, 14, 10, 16, 48, 48, 42]
        for idx, w in enumerate(widths):
            ws.set_column(idx, idx, w)
        if spec_cols:
            ws.set_column(len(_SHAFA_CORE_HEADERS), len(headers) - 1, 20)

        for row_idx, card in enumerate(cards, start=1):
            rfmt = odd_fmt if (row_idx % 2 == 1) else even_fmt
            pfmt = odd_price_fmt if (row_idx % 2 == 1) else even_price_fmt

            desc_uk = card.description_uk or card.description_html_uk
            photos_str = ", ".join(_card_images_for_export(card))
            kw_str = ", ".join(k.strip() for k in card.keywords_uk[:30] if k.strip())
            stock_str = "В наявності" if card.in_stock else "Немає"
            cond_str = "Новий" if card.condition == "new" else "Вживаний"
            size_str = _extract_shafa_spec(card, ("розмір", "размер", "size"))
            color_str = _extract_shafa_spec(card, ("колір", "цвет", "color"))

            ws.write_string(row_idx, 0, card.sku or "", rfmt)
            ws.write_string(row_idx, 1, card.title_uk or "", rfmt)
            ws.write_string(row_idx, 2, card.title_ru or "", rfmt)
            ws.write_string(row_idx, 3, card.category_hint or "", rfmt)
            ws.write_string(row_idx, 4, card.brand or "Інше", rfmt)
            ws.write_string(row_idx, 5, cond_str, rfmt)
            ws.write_string(row_idx, 6, size_str, rfmt)
            ws.write_string(row_idx, 7, color_str, rfmt)

            if card.price is not None:
                ws.write_number(row_idx, 8, float(card.price), pfmt)
            else:
                ws.write_string(row_idx, 8, "", rfmt)

            ws.write_string(row_idx, 9, card.currency or "UAH", rfmt)
            ws.write_string(row_idx, 10, stock_str, rfmt)
            ws.write_string(row_idx, 11, kw_str, rfmt)
            ws.write_string(row_idx, 12, desc_uk or "", rfmt)
            ws.write_string(row_idx, 13, photos_str, rfmt)

            for offset, (spec_key, _) in enumerate(spec_cols):
                col_i = len(_SHAFA_CORE_HEADERS) + offset
                ws.write_string(row_idx, col_i, card.specs.get(spec_key, ""), rfmt)
    finally:
        wb.close()

    return output_path


def export_shafa_csv(
    cards: list[GeneratedCardData],
    output_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8-sig",
) -> Path:
    """Export cards to a Shafa.ua-ready CSV file (UTF-8 BOM by default)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec_cols = _resolve_dynamic_spec_columns(cards, _SHAFA_CORE_HEADERS)
    headers = _SHAFA_CORE_HEADERS + [col_label for _, col_label in spec_cols]

    with output_path.open("w", encoding=encoding, newline="") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(headers)
        for card in cards:
            desc_uk = card.description_uk or card.description_html_uk
            photos_str = ", ".join(_card_images_for_export(card))
            kw_str = ", ".join(k.strip() for k in card.keywords_uk[:30] if k.strip())
            stock_str = "В наявності" if card.in_stock else "Немає"
            cond_str = "Новий" if card.condition == "new" else "Вживаний"
            size_str = _extract_shafa_spec(card, ("розмір", "размер", "size"))
            color_str = _extract_shafa_spec(card, ("колір", "цвет", "color"))
            price_str = _format_price_xml(card.price) if card.price is not None else ""

            row = [
                card.sku or "",
                card.title_uk or "",
                card.title_ru or "",
                card.category_hint or "",
                card.brand or "Інше",
                cond_str,
                size_str,
                color_str,
                price_str,
                card.currency or "UAH",
                stock_str,
                kw_str,
                desc_uk or "",
                photos_str,
            ]
            for spec_key, _ in spec_cols:
                row.append(card.specs.get(spec_key, ""))
            writer.writerow(row)

    return output_path
