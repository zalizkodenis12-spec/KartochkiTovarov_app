"""
DWS Cards — Multi-format Product Ingestion Parsers
Supports raw text lines, CSV/TSV (UTF-8/CP1251/Latin-1), native zero-dependency XLSX (zipfile + lxml),
and Prom.ua / Rozetka XML & YML feeds.
"""
from __future__ import annotations

import csv
import io
import re
import sys
import zipfile
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin
from lxml import etree

from backend.models import RawProductInput

try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except Exception:
    pass

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

_URL_RE = re.compile(r"https?://[^\s<>\"'|;]+", re.IGNORECASE)

# Strict left Unicode word boundary + explicit separator after keyword so words like
# "Смартфон" ("см+арт+фон") or "Картка" ("к+арт+ка") NEVER trigger false SKU extraction!
_INLINE_SKU_RE = re.compile(
    r"(?:\(\s*)?(?<![A-Za-zА-Яа-яІіЇїЄєҐґ0-9])(?:артикул|арт\.?|sku|код(?:\s+товар[уа])?|vendor\s*code)"
    r"(?:\s*[:#№\-]\s*|\s+)"
    r"([A-Za-zА-Яа-яІіЇїЄєҐґ0-9][A-Za-zА-Яа-яІіЇїЄєҐґ0-9._/\-]{1,45})(?:\s*\))?",
    re.IGNORECASE,
)

_INLINE_LABELED_PRICE_RE = re.compile(
    r"(?<![A-Za-zА-Яа-яІіЇїЄєҐґ0-9])(?:ціна|цена|price)\s*[:=\-]\s*"
    r"(?P<sym_pre>[\$€₴])?\s*"
    r"(?P<val>\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*"
    r"(?P<cur_post>грн\.?|uah|₴|usd|\$|eur|€|pln|zł)?(?![A-Za-zА-Яа-яІіЇїЄєҐґ0-9])",
    re.IGNORECASE,
)

_INLINE_PRICE_WITH_CURRENCY_RE = re.compile(
    r"(?:(?P<sym_pre>[\$€₴])\s*(?P<val1>\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?))"
    r"|(?:(?<![A-Za-zА-Яа-яІіЇїЄєҐґ0-9\-/])(?P<val2>\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?P<cur_post>грн\.?|uah|₴|usd|\$|eur|€|pln|zł)(?![A-Za-zА-Яа-яІіЇїЄєҐґ]))",
    re.IGNORECASE,
)

_PURE_PRICE_SEGMENT_RE = re.compile(
    r"^\s*(?:ціна|цена|price)?\s*[:\-]?\s*"
    r"(?P<sym_pre>[\$€₴])?\s*"
    r"(?P<val>\d{1,3}(?:[\s\u00a0]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*"
    r"(?P<cur_post>грн\.?|uah|₴|usd|\$|eur|€|pln|zł)?\s*$",
    re.IGNORECASE,
)

_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")

_IMAGE_SPLIT_RE = re.compile(r"[\n;|,]+")

# ---------------------------------------------------------------------------
# Header Mapping Dictionaries
# ---------------------------------------------------------------------------

_TITLE_PRIMARY_HEADERS = {
    "назва",
    "назва_позиції_укр",
    "название_позиции_укр",
    "назва_укр",
    "назва_(ua)",
    "назва_ua",
    "назва_товару",
    "товар",
    "title",
    "name",
    "product_name",
    "product",
    "title_uk",
    "name_ua",
}

_TITLE_FALLBACK_HEADERS = {
    "назва_позиції",
    "наименование",
    "название",
    "название_позиции",
    "наименование_товара",
    "назва_(ru)",
    "назва_ru",
    "title_ru",
    "name_ru",
}

_SKU_HEADERS = {
    "артикул",
    "код_товару",
    "код_товара",
    "код",
    "sku",
    "vendorcode",
    "vendor_code",
    "article",
    "арт",
}

_PRICE_HEADERS = {
    "ціна",
    "цена",
    "price",
    "роздрібна_ціна",
    "ціна_роздрібна",
    "розничная_цена",
    "вартість",
    "cost",
}

_CURRENCY_HEADERS = {
    "валюта",
    "currency",
    "currencyid",
    "currency_id",
    "ідентифікатор_валюти",
}

_DESC_PRIMARY_HEADERS = {
    "опис",
    "опис_укр",
    "описание_укр",
    "опис_(ua)",
    "опис_ua",
    "description",
    "description_uk",
    "description_ua",
    "повний_опис",
}

_DESC_FALLBACK_HEADERS = {
    "описание",
    "опис_(ru)",
    "опис_ru",
    "description_ru",
}

_IMAGE_HEADERS = {
    "фото",
    "изображения",
    "изображение",
    "посилання_зображення",
    "ссылка_изображения",
    "зображення",
    "image",
    "images",
    "picture",
    "pictures",
    "photos",
    "photo",
    "img",
    "image_url",
}

_IMAGE_NUMBERED_RE = re.compile(
    r"^(?:фото|зображення|посилання_зображення|ссылка_изображения|изображение|image|photo|picture|img)_?\d+$"
)

_CATEGORY_HEADERS = {
    "категорія",
    "категория",
    "category",
    "група",
    "назва_групи",
    "название_группы",
    "розділ",
    "category_name",
}

_BRAND_HEADERS = {
    "бренд",
    "виробник",
    "производитель",
    "vendor",
    "brand",
    "марка",
    "торгова_марка",
}

_COUNTRY_HEADERS = {
    "країна",
    "страна",
    "country",
    "країна_виробник",
    "країна_виробник_товару",
    "країна_виробництва",
    "країна_реєстрації_бренду",
    "страна_производитель",
    "страна_производитель_товара",
    "страна_производства",
    "страна_регистрации_бренда",
    "country_of_origin",
}

_URL_HEADERS = {
    "url",
    "посилання",
    "ссылка",
    "donor_url",
    "link",
    "product_url",
    "посилання_на_товар",
}

_AVAILABILITY_HEADERS = {
    "наявність",
    "наличие",
    "in_stock",
    "available",
    "availability",
}

_QUANTITY_HEADERS = {
    "кількість",
    "количество",
    "залишок",
    "остаток",
    "quantity",
    "stock_quantity",
    "stock",
    "qty",
}

_STOCK_HEADERS = _AVAILABILITY_HEADERS | _QUANTITY_HEADERS

_IGNORED_META_HEADERS = {
    "пошукові_запити",
    "пошукові_запити_укр",
    "ключові_слова",
    "ключевые_слова",
    "keywords",
    "ключові_запити",
    "тип_товару",
    "одиниця_виміру",
    "единица_измерения",
    "ідентифікатор_товару",
    "ідентифікатор_підрозділу",
    "номер_групи",
    "унікальний_ідентифікатор",
    "стан",
    "condition",
    "знижка",
    "термін_дії_знижки_від",
    "термін_дії_знижки_до",
}

_PROM_SPEC_NAME_PREFIXES = ("назва_характеристики", "название_характеристики")
_PROM_SPEC_UNIT_PREFIXES = ("вимір_характеристики", "измерение_характеристики")
_PROM_SPEC_VAL_PREFIXES = ("значення_характеристики", "значение_характеристики")

_ALL_RECOGNIZED_HEADERS = (
    _TITLE_PRIMARY_HEADERS
    | _TITLE_FALLBACK_HEADERS
    | _SKU_HEADERS
    | _PRICE_HEADERS
    | _CURRENCY_HEADERS
    | _DESC_PRIMARY_HEADERS
    | _DESC_FALLBACK_HEADERS
    | _IMAGE_HEADERS
    | _CATEGORY_HEADERS
    | _BRAND_HEADERS
    | _COUNTRY_HEADERS
    | _URL_HEADERS
    | _STOCK_HEADERS
)


# ---------------------------------------------------------------------------
# Value Normalization Helpers
# ---------------------------------------------------------------------------

def _norm_header(raw: str) -> str:
    cleaned = raw.lstrip("\ufeff").strip().lower()
    cleaned = re.sub(r"[\s\-]+", "_", cleaned)
    cleaned = cleaned.strip("_.")
    return cleaned


def _norm_header_base(raw: str) -> str:
    """Normalize header AND strip trailing currency/unit suffixes like 'Ціна, грн' or 'Price (UAH)'."""
    nh = _norm_header(raw)
    if nh in _ALL_RECOGNIZED_HEADERS:
        return nh
    stripped = re.sub(
        r"(?:[,\s_\(]+(?:грн\.?|uah|usd|eur|pln|₴|\$|€|шт\.?|см|мм|кг|г)\)?)+$",
        "",
        raw.lstrip("\ufeff").strip().lower(),
    )
    cand = _norm_header(stripped)
    return cand if cand in _ALL_RECOGNIZED_HEADERS else nh


def _detect_currency(token: str, default: str = "UAH") -> str:
    t = token.strip().lower()
    if not t:
        return default
    if "$" in t or "usd" in t or "дол" in t or "у.о" in t:
        return "USD"
    if "€" in t or "eur" in t or "євр" in t or "евр" in t:
        return "EUR"
    if "pln" in t or "zł" in t or "злот" in t:
        return "PLN"
    if "₴" in t or "uah" in t or "грн" in t:
        return "UAH"
    upper = token.strip().upper()
    if upper in {"UAH", "USD", "EUR", "PLN", "GBP"}:
        return upper
    return default


def _parse_number_str(num_str: str) -> float | None:
    s = num_str.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").strip()
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            s = s.replace(",", ".")
        elif len(parts) == 2 and len(parts[1]) == 3 and parts[0].isdigit() and parts[1].isdigit() and len(parts[0]) <= 3:
            # English thousands separator e.g. "1,499" -> 1499.0
            s = s.replace(",", "")
        elif len(parts) > 2:
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    try:
        val = float(s)
        return val if val >= 0 else None
    except ValueError:
        return None


def parse_price_and_currency(raw: str, default_currency: str = "UAH") -> tuple[float | None, str]:
    """Extract numeric float price and normalized currency code from arbitrary price text."""
    if not raw or not str(raw).strip():
        return None, default_currency
    text = str(raw).strip()
    currency = _detect_currency(text, default=default_currency)
    # Find numeric portion
    m = re.search(r"\d[\d\s\u00a0\u202f.,]*", text)
    if not m:
        return None, currency
    num_candidate = m.group(0).rstrip("., ")
    val = _parse_number_str(num_candidate)
    return val, currency


def _parse_availability_and_stock(raw: str) -> tuple[bool, str]:
    s = str(raw).strip().lower()
    if not s:
        return True, "in_stock"
    if s in {"&", "під замовлення", "под заказ", "on_order", "on order", "preorder", "pre-order"} or "замовлен" in s or "под заказ" in s:
        return True, "on_order"
    if s in {"-", "false", "0", "no", "ні", "нет", "немає", "немає в наявності", "нет в наличии", "out of stock", "out_of_stock"}:
        return False, "out_of_stock"
    if s in {"+", "true", "1", "yes", "так", "да", "є", "в наявності", "в наличии", "in stock", "in_stock", "available"}:
        return True, "in_stock"
    num = _parse_number_str(s)
    if num is not None:
        return (num > 0), ("in_stock" if num > 0 else "out_of_stock")
    return True, "in_stock"


def _parse_stock_flag(raw: str) -> bool:
    in_stock, status = _parse_availability_and_stock(raw)
    if status == "on_order":
        return False
    return in_stock


def _split_image_list(raw: str, base_url: str = "") -> list[str]:
    if not raw or not raw.strip():
        return []
    text = raw.strip()
    items: list[str] = []
    # Split on newlines, semicolons, pipes, OR commas that separate URLs (never shred Cloudinary transforms like w_800,h_800!)
    parts = re.split(r"[\n;|]+|,(?=\s*(?:https?://|//|/[A-Za-z0-9_]))", text)
    for part in parts:
        cleaned = part.strip().strip(",")
        if not cleaned:
            continue
        urls_inside = _URL_RE.findall(cleaned)
        if len(urls_inside) > 1:
            items.extend(u.rstrip(",") for u in urls_inside)
        else:
            items.append(cleaned)
    # Deduplicate preserving order & resolve relative URLs when base_url is provided
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        resolved = urljoin(base_url, it) if (base_url and not it.lower().startswith(("http://", "https://", "data:"))) else it
        if resolved and resolved not in seen:
            seen.add(resolved)
            out.append(resolved)
    return out


# ---------------------------------------------------------------------------
# 1. Raw Text Lines Parser
# ---------------------------------------------------------------------------

def parse_raw_text_lines(text: str) -> list[RawProductInput]:
    """
    Parse 1 product per non-empty line.
    Supports pipe/tab/semicolon separated lines, inline SKU/price/URL annotations,
    bare product titles, or bare donor URLs.
    """
    if not text:
        return []

    results: list[RawProductInput] = []
    for raw_line in text.splitlines():
        line = raw_line.lstrip("\ufeff").strip()
        if not line:
            continue

        # Choose delimiter if line is structured
        delimiter: str | None = None
        if "\t" in line:
            delimiter = "\t"
        elif "|" in line:
            delimiter = "|"
        elif ";" in line:
            parts_semi = [p.strip() for p in line.split(";") if p.strip()]
            if len(parts_semi) >= 2:
                delimiter = ";"

        if delimiter is not None:
            item = _parse_delimited_line(line, delimiter)
        else:
            item = _parse_freeform_line(line)

        if item is not None:
            results.append(item)

    return results


def _parse_delimited_line(line: str, delimiter: str) -> RawProductInput | None:
    segments = [seg.strip() for seg in line.split(delimiter)]
    segments = [seg for seg in segments if seg]
    if not segments:
        return None

    donor_url = ""
    sku = ""
    raw_price: float | None = None
    currency = "UAH"
    remaining: list[str] = []

    # Pass 1: pull out pure URL segments
    for seg in segments:
        url_m = _URL_RE.fullmatch(seg)
        if url_m and not donor_url:
            donor_url = url_m.group(0)
        else:
            remaining.append(seg)

    if not remaining:
        return RawProductInput(raw_title=donor_url, donor_url=donor_url)

    # First non-URL segment is the product title
    raw_title = remaining[0]
    tail = remaining[1:]

    # Extract embedded URL inside title if no URL segment existed
    if not donor_url:
        m_url = _URL_RE.search(raw_title)
        if m_url:
            donor_url = m_url.group(0)
            raw_title = (raw_title[:m_url.start()] + " " + raw_title[m_url.end():]).strip()

    # Pass 2: classify tail segments (SKU, Price, Brand/Category extras)
    unclassified: list[str] = []
    for seg in tail:
        # Check explicit SKU marker
        m_sku = _INLINE_SKU_RE.fullmatch(seg)
        if m_sku and not sku:
            sku = m_sku.group(1).strip()
            continue

        # Check explicit price with currency symbol/word or decimal price
        m_price = _PURE_PRICE_SEGMENT_RE.match(seg)
        if m_price and raw_price is None:
            has_cur = bool(m_price.group("sym_pre") or m_price.group("cur_post"))
            val_str = m_price.group("val")
            has_decimal = ("," in val_str or "." in val_str)
            if has_cur or has_decimal:
                val = _parse_number_str(val_str)
                if val is not None:
                    raw_price = val
                    currency = _detect_currency(seg, default="UAH")
                    continue

        unclassified.append(seg)

    # Pass 3: positional resolution for remaining columns (e.g. Title | SKU | 1599)
    if len(unclassified) >= 2:
        if not sku:
            sku = unclassified[0].strip()
        if raw_price is None:
            m_p = _PURE_PRICE_SEGMENT_RE.match(unclassified[1])
            if m_p:
                raw_price = _parse_number_str(m_p.group("val"))
                currency = _detect_currency(unclassified[1], default=currency)
    elif len(unclassified) == 1:
        only = unclassified[0].strip()
        m_p = _PURE_PRICE_SEGMENT_RE.match(only)
        # If there are already 3+ total columns or SKU already found, a pure number is price;
        # otherwise in a 2-column "Title | COL2" line: alphanumeric -> SKU, pure number -> SKU if SKU explicitly expected?
        # Check if `only` has letters/hyphens (definitely SKU) vs pure reasonable price when SKU already extracted from title
        if m_p and sku and raw_price is None:
            raw_price = _parse_number_str(m_p.group("val"))
        elif not sku and re.search(r"[A-Za-zА-Яа-яІіЇїЄєҐґ\-_/]", only):
            sku = only
        elif m_p and raw_price is None and not sku:
            # In "Title | 1599", treat reasonable numeric value as price unless >= 7-digit article code
            digits_only = re.sub(r"\D", "", only)
            if len(digits_only) <= 6:
                raw_price = _parse_number_str(m_p.group("val"))
            else:
                sku = only
        elif not sku:
            sku = only

    # Also check inline SKU inside title if still empty
    if not sku:
        raw_title, inline_sku = _extract_inline_sku(raw_title)
        if inline_sku:
            sku = inline_sku

    raw_title = re.sub(r"\s{2,}", " ", raw_title).strip(" -–—|,;")
    if not raw_title:
        raw_title = donor_url or sku or line

    return RawProductInput(
        raw_title=raw_title,
        sku=sku,
        donor_url=donor_url,
        raw_price=raw_price,
        currency=currency,
    )


def _extract_inline_sku(title: str) -> tuple[str, str]:
    m = _INLINE_SKU_RE.search(title)
    if not m:
        return title, ""
    sku_val = m.group(1).strip().rstrip(".,;)")
    cleaned = (title[:m.start()] + " " + title[m.end():]).strip()
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -–—|,;")
    return cleaned, sku_val


def _parse_freeform_line(line: str) -> RawProductInput | None:
    # Bare URL line
    if _URL_RE.fullmatch(line):
        return RawProductInput(raw_title=line, donor_url=line)

    working = line
    donor_url = ""
    m_url = _URL_RE.search(working)
    if m_url:
        donor_url = m_url.group(0).rstrip(".,)")
        working = (working[:m_url.start()] + " " + working[m_url.end():]).strip()

    working, sku = _extract_inline_sku(working)

    raw_price: float | None = None
    currency = "UAH"
    m_labeled_price = _INLINE_LABELED_PRICE_RE.search(working)
    if m_labeled_price:
        val = _parse_number_str(m_labeled_price.group("val") or "")
        if val is not None:
            raw_price = val
            currency = _detect_currency(m_labeled_price.group(0), default="UAH")
            working = (working[:m_labeled_price.start()] + " " + working[m_labeled_price.end():]).strip()

    if raw_price is None:
        m_price = _INLINE_PRICE_WITH_CURRENCY_RE.search(working)
        if m_price:
            val_raw = m_price.group("val1") or m_price.group("val2") or ""
            val = _parse_number_str(val_raw)
            if val is not None:
                raw_price = val
                currency = _detect_currency(m_price.group(0), default="UAH")
                working = (working[:m_price.start()] + " " + working[m_price.end():]).strip()

    working = re.sub(r"\(\s*\)", "", working)
    working = re.sub(r"\s{2,}", " ", working).strip(" -–—|,;")
    if not working:
        working = donor_url or sku or line

    return RawProductInput(
        raw_title=working,
        sku=sku,
        donor_url=donor_url,
        raw_price=raw_price,
        currency=currency,
    )


# ---------------------------------------------------------------------------
# 2. Tabular & Feed Bytes Dispatcher
# ---------------------------------------------------------------------------

def parse_tabular_bytes(content: bytes, filename: str) -> list[RawProductInput]:
    """
    Unified file/bytes ingestion entry point.
    Dispatches by extension (.csv, .tsv, .txt, .xlsx, .xml, .yml) with content sniffing fallback.
    """
    if not content:
        return []

    ext = Path(filename or "").suffix.lower()
    # Strip UTF-8 / UTF-16 BOM before sniffing magic bytes!
    raw_no_bom = content
    if raw_no_bom.startswith(b"\xef\xbb\xbf"):
        raw_no_bom = raw_no_bom[3:]
    elif raw_no_bom.startswith((b"\xff\xfe", b"\xfe\xff")):
        raw_no_bom = _decode_bytes_smart(raw_no_bom).encode("utf-8", errors="ignore")
    stripped_head = raw_no_bom.lstrip()[:128]

    # Reject legacy binary OLE2 Excel 97-2003 (.xls) with a clear actionable message instead of garbage rows
    if stripped_head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError(
            "Файл у старому бінарному форматі Excel 97-2003 (.xls). Перезбережіть його в Excel/Google Sheets як .xlsx або .csv."
        )

    if ext == ".xlsx" or stripped_head.startswith(b"PK\x03\x04"):
        return _parse_xlsx_bytes(content)

    # Excel 2003 SpreadsheetML XML (<Workbook ...><Worksheet><Table><Row><Cell><Data>)
    if b"<workbook" in stripped_head.lower() or (b"schemas-microsoft-com:office:spreadsheet" in raw_no_bom[:1024].lower()):
        sm_rows = _parse_spreadsheetml_bytes(content)
        if sm_rows:
            return _rows_to_products(sm_rows)

    if ext in {".xml", ".yml"} or stripped_head.startswith((b"<?xml", b"<yml_catalog", b"<offers", b"<price", b"<items", b"<products", b"<catalog")):
        return _parse_xml_yml_bytes(content)

    # Many supplier .xls exports are actually HTML tables
    head_low = stripped_head.lower()
    if b"<table" in head_low or b"<html" in head_low or b"<!doctype html" in head_low:
        html_rows = _parse_html_table_bytes(content)
        if html_rows:
            return _rows_to_products(html_rows)

    text = _decode_bytes_smart(content)
    if ext == ".txt":
        # Check if it's actually a TSV/CSV with recognizable headers
        first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
        if "\t" in first_line or ";" in first_line:
            delim = _detect_csv_delimiter(text, preferred="\t" if "\t" in first_line else ";")
            sample_cells = [_norm_header(c) for c in next(csv.reader([first_line], delimiter=delim), [])]
            if sum(1 for c in sample_cells if c in _ALL_RECOGNIZED_HEADERS) >= 2:
                return _parse_csv_text(text, forced_delimiter=delim)
        return parse_raw_text_lines(text)

    if ext == ".tsv":
        return _parse_csv_text(text, forced_delimiter="\t")

    return _parse_csv_text(text)


# ---------------------------------------------------------------------------
# Encoding & CSV/TSV Parsing
# ---------------------------------------------------------------------------

def _decode_bytes_smart(content: bytes) -> str:
    if content.startswith(b"\xff\xfe") or content.startswith(b"\xfe\xff"):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            pass

    for enc in ("utf-8-sig", "utf-8"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue

    # Check if high bytes look like Cyrillic CP1251 (0xC0..0xFF plus Ukrainian ІіЇїЄєҐґ)
    high_bytes = [b for b in content if b >= 0x80]
    cyrillic_hits = sum(
        1 for b in high_bytes
        if (0xC0 <= b <= 0xFF) or b in {0xA5, 0xAA, 0xAF, 0xB2, 0xB3, 0xB4, 0xBA, 0xBF, 0xA8, 0xB8}
    )
    if high_bytes and (cyrillic_hits / len(high_bytes)) >= 0.45:
        try:
            return content.decode("cp1251")
        except UnicodeDecodeError:
            return content.decode("cp1251", errors="replace")

    for enc in ("cp1251", "latin1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue

    return content.decode("latin1", errors="replace")


def _detect_csv_delimiter(text: str, preferred: str | None = None) -> str:
    cleaned = text.replace("\x00", "")
    if not cleaned.strip():
        return preferred or ","

    candidates = [";", "\t", ","]
    if preferred and preferred in candidates:
        candidates.remove(preferred)
        candidates.insert(0, preferred)

    best_delim = candidates[0]
    best_score = -1.0
    for delim in candidates:
        try:
            sample_rows: list[list[str]] = []
            reader = csv.reader(io.StringIO(cleaned), delimiter=delim)
            for row in reader:
                if any(c.strip() for c in row):
                    sample_rows.append(row)
                if len(sample_rows) >= 10:
                    break
        except Exception:
            continue
        if not sample_rows:
            continue
        widths = [len(r) for r in sample_rows]
        max_w = max(widths)
        if max_w <= 1:
            continue
        # Score by: recognized headers in any of the first 5 rows + column width consistency across non-banner rows
        header_hits = 0
        for r in sample_rows[:5]:
            hits = sum(
                1
                for c in r
                if _norm_header_base(c) in _ALL_RECOGNIZED_HEADERS
                or _IMAGE_NUMBERED_RE.match(_norm_header(c))
                or _is_prom_spec_col(_norm_header(c), _PROM_SPEC_NAME_PREFIXES)
            )
            if hits > header_hits:
                header_hits = hits
        multi_col_widths = [w for w in widths if w > 1]
        if not multi_col_widths:
            continue
        most_common_w = max(set(multi_col_widths), key=multi_col_widths.count)
        consistency = multi_col_widths.count(most_common_w) / max(1, len(multi_col_widths))
        score = header_hits * 25.0 + most_common_w * 3.0 + consistency * 15.0
        if delim == ";":
            score += 0.5  # gentle tie-breaker for UA/EU semicolon CSVs
        if score > best_score:
            best_score = score
            best_delim = delim

    return best_delim if best_score > 0 else (preferred or ",")


def _parse_csv_text(text: str, forced_delimiter: str | None = None) -> list[RawProductInput]:
    clean_text = text.replace("\x00", "")
    delim = forced_delimiter or _detect_csv_delimiter(clean_text)
    reader = csv.reader(io.StringIO(clean_text), delimiter=delim)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return []
    return _rows_to_products(rows)


# ---------------------------------------------------------------------------
# Native Zero-Dependency XLSX Parser (zipfile + lxml.etree)
# ---------------------------------------------------------------------------

def _col_letters_to_index(col_letters: str) -> int:
    idx = 0
    for ch in col_letters.upper():
        if "A" <= ch <= "Z":
            idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _local_tag(elem: etree._Element) -> str:
    tag = elem.tag
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _extract_si_text(si_or_is_elem: etree._Element) -> str:
    """Extract string from <si> or <is>, concatenating rich-text <r><t> runs while skipping phonetic <rPh>."""
    parts: list[str] = []
    for child in si_or_is_elem:
        lname = _local_tag(child)
        if lname == "t":
            parts.append(child.text or "")
        elif lname == "r":
            for sub in child:
                if _local_tag(sub) == "t":
                    parts.append(sub.text or "")
    return "".join(parts)


def _format_numeric_cell(raw_val: str) -> str:
    s = raw_val.strip()
    if not s:
        return ""
    try:
        f = float(s)
        if f.is_integer() and abs(f) < 1e18:
            # Handle scientific-notation EAN/SKU integers like 4.820123456789E+12 cleanly!
            return str(int(round(f)))
        return s
    except ValueError:
        return s


def _safe_xml_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=True)


def _discover_xlsx_sheets(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Return list of (sheet_name, zip_entry_path) in workbook order."""
    names = set(zf.namelist())
    parser = _safe_xml_parser()
    ordered: list[tuple[str, str]] = []
    seen_paths: set[str] = set()

    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        try:
            rels_root = etree.fromstring(zf.read("xl/_rels/workbook.xml.rels"), parser=parser)
            rel_map: dict[str, str] = {}
            for rel in rels_root:
                if _local_tag(rel) == "Relationship":
                    r_id = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "").lstrip("/")
                    if target and not target.startswith("xl/"):
                        target = f"xl/{target}"
                    if r_id and target:
                        rel_map[r_id] = target

            wb_root = etree.fromstring(zf.read("xl/workbook.xml"), parser=parser)
            for el in wb_root.iter():
                if _local_tag(el) == "sheet":
                    sname = el.attrib.get("name", "")
                    r_id = ""
                    for attr_k, attr_v in el.attrib.items():
                        if attr_k.endswith("}id") or attr_k == "r:id":
                            r_id = attr_v
                            break
                    target = rel_map.get(r_id, "")
                    if target in names and target not in seen_paths:
                        seen_paths.add(target)
                        ordered.append((sname, target))
        except Exception:
            ordered = []
            seen_paths = set()

    sheet_candidates = sorted(
        (n for n in names if n.startswith("xl/worksheets/") and n.endswith(".xml")),
        key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)],
    )
    for sc in sheet_candidates:
        if sc not in seen_paths:
            seen_paths.add(sc)
            ordered.append((Path(sc).stem, sc))

    return ordered


def _parse_spreadsheetml_bytes(content: bytes) -> list[list[str]]:
    parser = _safe_xml_parser()
    try:
        root = etree.fromstring(content, parser=parser)
    except Exception:
        decoded = _decode_bytes_smart(content)
        decoded = re.sub(r'encoding\s*=\s*["\'][^"\']+["\']', 'encoding="utf-8"', decoded, count=1, flags=re.I)
        root = etree.fromstring(decoded.encode("utf-8"), parser=parser)
    if root is None:
        return []
    rows: list[list[str]] = []
    for row_el in root.iter():
        if _local_tag(row_el) != "Row":
            continue
        cells: list[str] = []
        col_idx = 0
        for c_el in row_el:
            if _local_tag(c_el) != "Cell":
                continue
            idx_attr = next((v for k, v in c_el.attrib.items() if k.endswith("}Index") or k == "Index"), "")
            if idx_attr.isdigit():
                target_idx = max(0, int(idx_attr) - 1)
                while col_idx < target_idx:
                    cells.append("")
                    col_idx += 1
            txt = "".join(c_el.itertext()).strip()
            cells.append(txt)
            col_idx += 1
        if any(c.strip() for c in cells):
            rows.append(cells)
    return rows


def _parse_html_table_bytes(content: bytes) -> list[list[str]]:
    from bs4 import BeautifulSoup

    text = _decode_bytes_smart(content)
    soup = BeautifulSoup(text, "lxml")
    rows: list[list[str]] = []
    for tr in soup.find_all("tr"):
        cells = [
            re.sub(r"\s+", " ", td.get_text(" ", strip=True))
            for td in tr.find_all(["th", "td"])
        ]
        if any(cells):
            rows.append(cells)
    return rows


_SKIP_SHEET_NAME_RE = re.compile(
    r"(export\s+groups|groups\s+sheet|^групи$|^группы$|^категор[іїяи]+$|^довідник|^справочник|^інструкц|^инструкц|^info$|^readme$)",
    re.IGNORECASE,
)


def _parse_xlsx_bytes(content: bytes) -> list[RawProductInput]:
    parser = _safe_xml_parser()
    products: list[RawProductInput] = []

    with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
        # Zip-bomb guard (max 150 MB total uncompressed XML inside XLSX)
        total_uncompressed = sum(info.file_size for info in zf.infolist())
        if total_uncompressed > 150 * 1024 * 1024:
            raise ValueError("Файл XLSX перевищує безпечний ліміт розпакованого розміру (150 МБ).")

        names = set(zf.namelist())

        # 1. Load sharedStrings.xml if present
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = etree.fromstring(zf.read("xl/sharedStrings.xml"), parser=parser)
            for el in ss_root:
                if _local_tag(el) == "si":
                    shared_strings.append(_extract_si_text(el))

        # 2. Iterate over worksheets in workbook order, skipping Prom.ua Groups/Reference sheets!
        sheets = _discover_xlsx_sheets(zf)
        for sheet_name, sheet_path in sheets:
            if len(sheets) > 1 and _SKIP_SHEET_NAME_RE.search(sheet_name.strip()):
                continue
            sheet_root = etree.fromstring(zf.read(sheet_path), parser=parser)
            rows: list[list[str]] = []

            for elem in sheet_root.iter():
                if _local_tag(elem) != "row":
                    continue

                row_cells: dict[int, str] = {}
                next_col_idx = 0

                for cell in elem:
                    if _local_tag(cell) != "c":
                        continue

                    ref = cell.attrib.get("r", "")
                    m_ref = _CELL_REF_RE.match(ref)
                    if m_ref:
                        col_idx = _col_letters_to_index(m_ref.group(1))
                    else:
                        col_idx = next_col_idx
                    next_col_idx = col_idx + 1

                    cell_type = cell.attrib.get("t", "")
                    val_str = ""

                    if cell_type == "inlineStr":
                        for sub in cell:
                            if _local_tag(sub) == "is":
                                val_str = _extract_si_text(sub)
                                break
                    elif cell_type == "s":
                        v_text = ""
                        for sub in cell:
                            if _local_tag(sub) == "v":
                                v_text = (sub.text or "").strip()
                                break
                        if v_text:
                            try:
                                ss_idx = int(v_text)
                                if 0 <= ss_idx < len(shared_strings):
                                    val_str = shared_strings[ss_idx]
                            except ValueError:
                                val_str = v_text
                    elif cell_type == "e":
                        val_str = ""
                    elif cell_type == "b":
                        for sub in cell:
                            if _local_tag(sub) == "v":
                                val_str = "true" if (sub.text or "").strip() == "1" else "false"
                                break
                    else:
                        # Numeric, formula string ("str"), or untyped cell (may still hold <is> or <v>)
                        has_is = False
                        for sub in cell:
                            sub_tag = _local_tag(sub)
                            if sub_tag == "is":
                                val_str = _extract_si_text(sub)
                                has_is = True
                                break
                            elif sub_tag == "v":
                                raw_v = sub.text or ""
                                val_str = raw_v if cell_type == "str" else _format_numeric_cell(raw_v)
                                break
                        if not has_is and not val_str and cell.text and cell.text.strip():
                            val_str = cell.text.strip()

                    row_cells[col_idx] = val_str

                if row_cells and any(v.strip() for v in row_cells.values()):
                    max_col = max(row_cells.keys())
                    dense_row = [row_cells.get(i, "") for i in range(max_col + 1)]
                    rows.append(dense_row)

            if rows:
                # If workbook has multiple sheets, skip secondary sheets that lack any product-title/price/SKU header (e.g. Prom Groups Sheet)
                if len(sheets) > 1 and products:
                    h_idx = _select_header_row_index(rows)
                    h_norms = {_norm_header_base(c) for c in rows[h_idx]}
                    has_product_cols = bool(h_norms & (_TITLE_PRIMARY_HEADERS | _TITLE_FALLBACK_HEADERS | _PRICE_HEADERS | _SKU_HEADERS))
                    if not has_product_cols:
                        continue
                products.extend(_rows_to_products(rows))

    return products


# ---------------------------------------------------------------------------
# Smart Header Mapping & Row Conversion (CSV / TSV / XLSX)
# ---------------------------------------------------------------------------

def _is_prom_spec_col(norm_h: str, prefixes: tuple[str, ...]) -> bool:
    for p in prefixes:
        if norm_h == p or (norm_h.startswith(p + "_") and norm_h[len(p) + 1:].isdigit()):
            return True
    return False


def _select_header_row_index(rows: list[list[str]]) -> int:
    best_idx = 0
    best_score = -1
    scan_limit = min(len(rows), 10)
    for idx in range(scan_limit):
        score = 0
        for cell in rows[idx]:
            nh = _norm_header_base(cell)
            if not nh:
                continue
            if nh in _ALL_RECOGNIZED_HEADERS:
                score += 3
            elif _IMAGE_NUMBERED_RE.match(nh) or _is_prom_spec_col(nh, _PROM_SPEC_NAME_PREFIXES):
                score += 2
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx if best_score > 0 else 0


def _rows_to_products(rows: list[list[str]]) -> list[RawProductInput]:
    if not rows:
        return []

    header_row_idx = _select_header_row_index(rows)
    raw_headers = rows[header_row_idx]
    norm_headers = [_norm_header_base(h) for h in raw_headers]

    # Check if single-column or headerless raw list
    recognized_count = sum(
        1
        for nh in norm_headers
        if nh in _ALL_RECOGNIZED_HEADERS
        or _IMAGE_NUMBERED_RE.match(nh)
        or _is_prom_spec_col(nh, _PROM_SPEC_NAME_PREFIXES)
    )
    if recognized_count == 0 and len(rows) >= 1:
        # If first row looks like data (has URL, numeric price, or single column) rather than column labels, parse all rows
        joined_first = " | ".join(c for c in raw_headers if c.strip())
        has_price_cell = any(re.fullmatch(r"\d+(?:[.,]\d{1,2})?(?:\s*(?:грн|uah|usd|\$|€))?", c.strip(), re.I) for c in raw_headers if c.strip())
        if len(raw_headers) == 1 or _URL_RE.search(joined_first) or has_price_cell:
            joined_all = "\n".join(" | ".join(c.strip() for c in r if c.strip()) for r in rows)
            return parse_raw_text_lines(joined_all)

    data_rows = rows[header_row_idx + 1:]
    if not data_rows:
        return []

    num_cols = len(raw_headers)

    # Identify column roles by index (preserving duplicate header names such as Prom.ua triplets)
    title_primary_cols: list[int] = []
    title_fallback_cols: list[int] = []
    sku_cols: list[int] = []
    price_cols: list[int] = []
    currency_cols: list[int] = []
    desc_primary_cols: list[int] = []
    desc_fallback_cols: list[int] = []
    image_cols: list[int] = []
    category_cols: list[int] = []
    brand_cols: list[int] = []
    country_cols: list[int] = []
    url_cols: list[int] = []
    avail_cols: list[int] = []
    qty_cols: list[int] = []

    # Prom.ua characteristic triplets: (name_idx, unit_idx | None, val_idx)
    prom_triplets: list[tuple[int, int | None, int]] = []
    consumed_cols: set[int] = set()

    i = 0
    while i < num_cols:
        nh = norm_headers[i]
        if _is_prom_spec_col(nh, _PROM_SPEC_NAME_PREFIXES):
            unit_col: int | None = None
            val_col: int | None = None
            if i + 1 < num_cols and _is_prom_spec_col(norm_headers[i + 1], _PROM_SPEC_UNIT_PREFIXES):
                unit_col = i + 1
                if i + 2 < num_cols and _is_prom_spec_col(norm_headers[i + 2], _PROM_SPEC_VAL_PREFIXES):
                    val_col = i + 2
            elif i + 1 < num_cols and _is_prom_spec_col(norm_headers[i + 1], _PROM_SPEC_VAL_PREFIXES):
                val_col = i + 1

            consumed_cols.add(i)
            if unit_col is not None:
                consumed_cols.add(unit_col)
            if val_col is not None:
                consumed_cols.add(val_col)
                prom_triplets.append((i, unit_col, val_col))
                i = val_col + 1
                continue
        i += 1

    extra_spec_cols: list[tuple[int, str]] = []

    for col_idx in range(num_cols):
        if col_idx in consumed_cols:
            continue
        nh = norm_headers[col_idx]
        orig_h = raw_headers[col_idx].lstrip("\ufeff").strip()
        if not nh:
            continue

        if nh in _TITLE_PRIMARY_HEADERS:
            title_primary_cols.append(col_idx)
        elif nh in _TITLE_FALLBACK_HEADERS:
            title_fallback_cols.append(col_idx)
        elif nh in _SKU_HEADERS:
            sku_cols.append(col_idx)
        elif nh in _PRICE_HEADERS:
            price_cols.append(col_idx)
        elif nh in _CURRENCY_HEADERS:
            currency_cols.append(col_idx)
        elif nh in _DESC_PRIMARY_HEADERS:
            desc_primary_cols.append(col_idx)
        elif nh in _DESC_FALLBACK_HEADERS:
            desc_fallback_cols.append(col_idx)
        elif nh in _IMAGE_HEADERS or _IMAGE_NUMBERED_RE.match(nh):
            image_cols.append(col_idx)
        elif nh in _CATEGORY_HEADERS:
            category_cols.append(col_idx)
        elif nh in _BRAND_HEADERS:
            brand_cols.append(col_idx)
        elif nh in _COUNTRY_HEADERS:
            country_cols.append(col_idx)
        elif nh in _URL_HEADERS:
            url_cols.append(col_idx)
        elif nh in _AVAILABILITY_HEADERS:
            avail_cols.append(col_idx)
        elif nh in _QUANTITY_HEADERS:
            qty_cols.append(col_idx)
        elif (
            nh in _IGNORED_META_HEADERS
            or _is_prom_spec_col(nh, _PROM_SPEC_UNIT_PREFIXES)
            or _is_prom_spec_col(nh, _PROM_SPEC_VAL_PREFIXES)
        ):
            continue
        else:
            extra_spec_cols.append((col_idx, orig_h))

    def first_non_empty(row: list[str], indices: Iterable[int]) -> str:
        for idx in indices:
            if idx < len(row) and row[idx].strip():
                return row[idx].strip()
        return ""

    results: list[RawProductInput] = []
    for row in data_rows:
        if not any(c.strip() for c in row):
            continue

        raw_title = first_non_empty(row, title_primary_cols) or first_non_empty(row, title_fallback_cols)
        sku = first_non_empty(row, sku_cols)
        donor_url = first_non_empty(row, url_cols)

        # Fallback if no header matched title column at all: use first non-empty cell
        if not raw_title and not title_primary_cols and not title_fallback_cols:
            raw_title = next((c.strip() for c in row if c.strip()), "")

        if not raw_title and not donor_url and not sku:
            continue
        if not raw_title:
            raw_title = donor_url or sku

        currency_cell = first_non_empty(row, currency_cols)
        default_cur = _detect_currency(currency_cell, default="UAH") if currency_cell else "UAH"

        price_cell = first_non_empty(row, price_cols)
        raw_price, currency = parse_price_and_currency(price_cell, default_currency=default_cur)

        raw_description = first_non_empty(row, desc_primary_cols) or first_non_empty(row, desc_fallback_cols)
        raw_category = first_non_empty(row, category_cols)
        brand = first_non_empty(row, brand_cols)
        country = first_non_empty(row, country_cols)

        avail_cell = first_non_empty(row, avail_cols)
        qty_cell = first_non_empty(row, qty_cols)
        stock_quantity: int | None = None
        if qty_cell:
            parsed_q = _parse_number_str(qty_cell)
            if parsed_q is not None:
                stock_quantity = max(0, int(round(parsed_q)))

        if avail_cell:
            in_stock, availability_status = _parse_availability_and_stock(avail_cell)
            if in_stock and stock_quantity is not None and stock_quantity <= 0 and availability_status != "on_order":
                in_stock = False
                availability_status = "out_of_stock"
        elif stock_quantity is not None:
            in_stock = stock_quantity > 0
            availability_status = "in_stock" if in_stock else "out_of_stock"
        elif qty_cell:
            in_stock, availability_status = _parse_availability_and_stock(qty_cell)
        else:
            in_stock, availability_status = True, "in_stock"

        raw_images: list[str] = []
        for img_idx in image_cols:
            if img_idx < len(row) and row[img_idx].strip():
                for img_url in _split_image_list(row[img_idx], base_url=donor_url):
                    if img_url not in raw_images:
                        raw_images.append(img_url)

        raw_specs: dict[str, str] = {}
        # 1. Extra columns -> raw_specs
        for spec_col_idx, spec_label in extra_spec_cols:
            if spec_col_idx < len(row):
                val = row[spec_col_idx].strip()
                if val and spec_label:
                    raw_specs[spec_label] = val

        # 2. Prom.ua characteristic triplets -> raw_specs
        for name_idx, unit_idx, val_idx in prom_triplets:
            s_name = row[name_idx].strip() if name_idx < len(row) else ""
            s_unit = row[unit_idx].strip() if (unit_idx is not None and unit_idx < len(row)) else ""
            s_val = row[val_idx].strip() if val_idx < len(row) else ""
            if s_name and s_val:
                if s_unit and not s_val.lower().endswith(s_unit.lower()):
                    raw_specs[s_name] = f"{s_val} {s_unit}"
                else:
                    raw_specs[s_name] = s_val

        results.append(
            RawProductInput(
                raw_title=raw_title,
                sku=sku,
                donor_url=donor_url,
                raw_price=raw_price,
                currency=currency,
                raw_category=raw_category,
                raw_description=raw_description,
                brand=brand,
                country=country,
                raw_specs=raw_specs,
                raw_images=raw_images,
                in_stock=in_stock,
                availability_status=availability_status,
                stock_quantity=stock_quantity,
            )
        )

    return results


# ---------------------------------------------------------------------------
# XML / YML Price-List Feed Parser (Prom.ua / Rozetka / Horoshop YML)
# ---------------------------------------------------------------------------

def _parse_xml_yml_bytes(content: bytes) -> list[RawProductInput]:
    parser = _safe_xml_parser()
    # Strip UTF-8 BOM if present; rewrite XML declaration encoding when falling back to smart decode (fixes CP1251 mojibake!)
    clean_bytes = content[3:] if content.startswith(b"\xef\xbb\xbf") else content
    root = None
    try:
        root = etree.fromstring(clean_bytes, parser=parser)
    except Exception:
        root = None

    # Check if strict parse failed or produced empty/corrupted CP1251 text
    if root is None or len(root) == 0:
        decoded = _decode_bytes_smart(clean_bytes)
        decoded = re.sub(r'encoding\s*=\s*["\'][^"\']+["\']', 'encoding="utf-8"', decoded, count=1, flags=re.I)
        root = etree.fromstring(decoded.encode("utf-8", errors="ignore"), parser=parser)

    if root is None:
        return []

    # Discover base shop URL for resolving relative <picture> URLs
    shop_base_url = ""
    for el in root.iter():
        if _local_tag(el) == "shop":
            for ch in el:
                if _local_tag(ch) == "url" and (ch.text or "").strip():
                    shop_base_url = (ch.text or "").strip()
                    break
            break

    # 1. Map <categories><category id="...">Name</category></categories>
    category_map: dict[str, str] = {}
    for el in root.iter():
        if _local_tag(el) == "category":
            cat_id = el.attrib.get("id", "").strip()
            cat_name = "".join(el.itertext()).strip()
            if cat_id and cat_name:
                category_map[cat_id] = cat_name

    # 2. Parse <offer>, <item>, or <product> elements (YML / Prom / Rozetka / HotLine / Price.ua feeds)
    offer_nodes = [el for el in root.iter() if _local_tag(el) == "offer"]
    if not offer_nodes:
        offer_nodes = [el for el in root.iter() if _local_tag(el) in {"item", "product"}]

    results: list[RawProductInput] = []
    for offer in offer_nodes:
        avail_attr = offer.attrib.get("available", "").strip()
        offer_id = offer.attrib.get("id", "").strip()

        name_ua = ""
        name_default = ""
        type_prefix = ""
        model_name = ""
        vendor_code = ""
        price_text = ""
        currency_text = ""
        category_id = ""
        vendor = ""
        country = ""
        desc_ua = ""
        desc_default = ""
        donor_url = ""
        stock_qty_text = ""
        avail_text = ""
        pictures: list[str] = []
        raw_specs: dict[str, str] = {}

        for child in offer:
            tag = _local_tag(child).lower()
            lang_attr = (child.attrib.get("lang") or "").strip().lower()
            text_val = "".join(child.itertext()).strip()

            if tag in {"name_ua", "title_ua", "name_uk"} or (tag in {"name", "title"} and lang_attr in {"uk", "ua"}):
                if text_val:
                    name_ua = text_val
            elif tag in {"name", "title"}:
                if text_val and not name_default:
                    name_default = text_val
            elif tag == "typeprefix":
                type_prefix = text_val
            elif tag == "model":
                model_name = text_val
            elif tag in {"vendorcode", "vendor_code", "sku", "article", "code"}:
                if text_val and not vendor_code:
                    vendor_code = text_val
            elif tag in {"price", "price_uah", "priceuah", "price_rrc"}:
                if text_val and not price_text:
                    price_text = text_val
                    if "uah" in tag and not currency_text:
                        currency_text = "UAH"
            elif tag in {"currencyid", "currency"}:
                if text_val:
                    currency_text = text_val
            elif tag in {"categoryid", "category"}:
                if text_val and not category_id:
                    category_id = text_val
            elif tag in {"picture", "image", "photo"}:
                if text_val:
                    for pic in _split_image_list(text_val, base_url=donor_url or shop_base_url):
                        if pic not in pictures:
                            pictures.append(pic)
            elif tag in {"vendor", "brand", "manufacturer"}:
                if text_val:
                    vendor = text_val
            elif tag in {"country_of_origin", "country"}:
                if text_val:
                    country = text_val
            elif tag in {"description_ua", "description_uk"} or (tag == "description" and lang_attr in {"uk", "ua"}):
                if text_val:
                    desc_ua = text_val
            elif tag == "description":
                if text_val and not desc_default:
                    desc_default = text_val
            elif tag == "url":
                if text_val:
                    donor_url = text_val
            elif tag in {"available", "availability", "stock"}:
                if text_val:
                    avail_text = text_val
            elif tag in {"stock_quantity", "quantity_in_stock", "quantity"}:
                if text_val:
                    stock_qty_text = text_val
            elif tag == "param":
                param_name = (child.attrib.get("name") or "").strip()
                param_unit = (child.attrib.get("unit") or "").strip()
                if param_name and text_val:
                    if param_unit and not text_val.lower().endswith(param_unit.lower()):
                        full_val = f"{text_val} {param_unit}"
                    else:
                        full_val = text_val
                    # Join duplicate <param name="Колір"> values instead of overwriting!
                    if param_name in raw_specs:
                        if full_val not in raw_specs[param_name].split(", "):
                            raw_specs[param_name] = f"{raw_specs[param_name]}, {full_val}"
                    else:
                        raw_specs[param_name] = full_val
                    if not country and _norm_header_base(param_name) in _COUNTRY_HEADERS:
                        country = text_val
                    if not vendor and _norm_header_base(param_name) in _BRAND_HEADERS:
                        vendor = text_val

        # Resolve any relative pictures using offer's donor_url if it came after <picture>
        if donor_url or shop_base_url:
            base_u = donor_url or shop_base_url
            pictures = [
                urljoin(base_u, p) if not p.lower().startswith(("http://", "https://", "data:")) else p
                for p in pictures
            ]

        raw_title = name_ua or name_default
        if not raw_title:
            composed = " ".join(p for p in (type_prefix, vendor, model_name) if p)
            raw_title = composed or donor_url or vendor_code or offer_id
        if not raw_title:
            continue

        sku = vendor_code or offer_id
        default_cur = _detect_currency(currency_text, default="UAH") if currency_text else "UAH"
        raw_price, currency = parse_price_and_currency(price_text, default_currency=default_cur)
        raw_category = category_map.get(category_id, category_id)
        raw_description = desc_ua or desc_default

        stock_quantity: int | None = None
        if stock_qty_text:
            parsed_q = _parse_number_str(stock_qty_text)
            if parsed_q is not None:
                stock_quantity = max(0, int(round(parsed_q)))

        raw_avail = avail_attr or avail_text
        if raw_avail:
            in_stock, availability_status = _parse_availability_and_stock(raw_avail)
            if in_stock and stock_quantity is not None and stock_quantity <= 0 and availability_status != "on_order":
                in_stock = False
                availability_status = "out_of_stock"
        elif stock_quantity is not None:
            in_stock = stock_quantity > 0
            availability_status = "in_stock" if in_stock else "out_of_stock"
        else:
            in_stock, availability_status = True, "in_stock"

        results.append(
            RawProductInput(
                raw_title=raw_title,
                sku=sku,
                donor_url=donor_url,
                raw_price=raw_price,
                currency=currency,
                raw_category=raw_category,
                raw_description=raw_description,
                brand=vendor,
                country=country,
                raw_specs=raw_specs,
                raw_images=pictures,
                in_stock=in_stock,
                availability_status=availability_status,
                stock_quantity=stock_quantity,
            )
        )

    return results
