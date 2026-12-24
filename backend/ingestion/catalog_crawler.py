"""
CartoApp — Universal Site Catalog Crawler & Targeted Product Extractor.
Extracts either ALL products ('all') or ONLY user-specified products ('selected')
from ANY website / store / catalog / mini-app URL:
  1. Direct JSON / YML / XML catalog URLs
  2. JSON-LD ItemList / Product arrays
  3. Linked JS catalog data files (e.g. products.js / catalog.js on custom sites & mini-apps)
  4. Multi-product HTML links -> concurrent `scrape_donor_url`
  5. Single-page on-card product grids (.product-card / .card / article)
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from rapidfuzz import fuzz

from backend.ingestion.donor_scraper import (
    scrape_donor_url,
    validate_url_ssrf,
)
from backend.ingestion.file_parsers import _parse_number_str, parse_tabular_bytes
from backend.models import ProductDimensions, RawProductInput, WholesaleTier

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
}

_PRICE_RE = re.compile(r"(\d[\d\s\u00a0]{0,10}(?:[.,]\d{1,2})?)\s*(?:₴|грн|uah|\$|€|usd|eur)?", re.IGNORECASE)
_PRODUCT_LINK_HINT_RE = re.compile(
    r"(/p\d+|/product/|/products/|/item/|/tovar/|/goods/|/card/|/catalog/.+/.+|-p\d+)",
    re.IGNORECASE,
)
_BANNED_IMG_RE = re.compile(r"(logo|icon|sprite|favicon|avatar|badge|pixel|1x1|\.svg$)", re.IGNORECASE)


def _clean_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _parse_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if val > 0 else None
    s = str(val).replace("\u00a0", " ").strip()
    m = re.search(r"\d[\d\s\u00a0\u202f.,]*", s)
    if not m:
        return None
    v = _parse_number_str(m.group(0).rstrip("., "))
    return v if (v is not None and v > 0) else None


def _resolve_images(raw_imgs: Any, base_url: str) -> list[str]:
    if not raw_imgs:
        return []
    if isinstance(raw_imgs, str):
        candidates = [raw_imgs]
    elif isinstance(raw_imgs, list):
        candidates = []
        for entry in raw_imgs:
            if isinstance(entry, str):
                candidates.append(entry)
            elif isinstance(entry, dict):
                u = entry.get("url") or entry.get("src") or entry.get("image") or ""
                if u:
                    candidates.append(str(u))
    else:
        return []

    out: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        c = c.strip()
        if not c or c.startswith("data:"):
            continue
        full = urljoin(base_url, c)
        if _BANNED_IMG_RE.search(full):
            continue
        if full not in seen:
            seen.add(full)
            out.append(full)
    return out


def _to_cm(val: float, unit: str) -> float:
    u = (unit or "см").strip().lower().rstrip(".")
    if u in ("мм", "mm"):
        return round(val / 10.0, 4)
    if u in ("м", "m"):
        return round(val * 100.0, 4)
    return round(val, 4)


def _to_kg(val: float, unit: str) -> float:
    u = (unit or "г").strip().lower().rstrip(".")
    if u in ("кг", "kg"):
        return round(val, 4)
    return round(val / 1000.0, 4)


def _num_from_str(s: str) -> float:
    return float(s.replace(",", ".").strip())


def estimate_nfc_card_weight_kg(
    title: str,
    specs: dict[str, Any] | None,
    dims: ProductDimensions | None,
) -> float | None:
    """
    Returns realistic physical weight (kg) ONLY for NFC cards/stands/tags when explicit weight
    was NOT found in source data. For non-NFC products always returns None (never fabricates).
    """
    specs_text = " ".join(f"{k} {v}" for k, v in (specs or {}).items() if k or v)
    hay = f"{title or ''} {specs_text}".lower()
    if "nfc" not in hay:
        return None

    max_dim: float | None = None
    if dims is not None:
        dim_vals = [
            float(v)
            for v in (dims.length_cm, dims.width_cm, dims.height_cm)
            if v is not None and v > 0
        ]
        if dim_vals:
            max_dim = max(dim_vals)

    is_stand = bool(re.search(r"(?<![а-яіїєґa-z])(?:підставк|подставк|тейбл|стенд)", hay))
    is_round = bool(re.search(r"(?<![а-яіїєґa-z])кругл", hay))
    is_square = bool(re.search(r"(?<![а-яіїєґa-z])квадрат", hay))
    is_rect = bool(re.search(r"(?<![а-яіїєґa-z])(?:прямокутн|прямоугольн|візитк|визитк)", hay))

    # Large stand / tabletop holder (> 14 cm or explicit stand/table-tent) -> 50 g
    if is_stand or (max_dim is not None and max_dim > 14.0):
        return 0.05

    # Round NFC card -> 25 g
    if is_round:
        return 0.025

    # Rectangular / small visiting card (<= 9.5 cm and not round/square) -> 15 g
    if is_rect or (max_dim is not None and max_dim <= 9.5 and not is_square):
        return 0.015

    # Square 10x10 / 12x12 cm NFC card (or max dimension 10-14 cm) -> 25 g
    if is_square or (max_dim is not None and 9.5 < max_dim <= 14.0):
        return 0.025

    # Default small NFC card / tag fallback -> 15 g
    return 0.015


def extract_dimensions_from_text(
    raw_specs: dict[str, str] | None = None,
    raw_description: str = "",
    raw_title: str = "",
) -> ProductDimensions | None:
    """Extracts physical dimensions (cm) & weight (kg) from specs, description, and title."""
    length_cm: float | None = None
    width_cm: float | None = None
    height_cm: float | None = None
    weight_kg: float | None = None

    specs_parts = [f"{k}: {v}" for k, v in (raw_specs or {}).items() if k or v]
    corpus = "\n".join([*specs_parts, raw_description or "", raw_title or ""])

    # 1. 3D dimensions: e.g. "12 × 12 × 0.3 см" or "86 x 54 x 1 мм"
    m3 = re.search(
        r"(\d+(?:[.,]\d+)?)\s*[×xх*]\s*(\d+(?:[.,]\d+)?)\s*[×xх*]\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm|м|m)(?![a-zа-яіїєґ])",
        corpus,
        re.IGNORECASE,
    )
    if m3:
        unit = m3.group(4)
        length_cm = _to_cm(_num_from_str(m3.group(1)), unit)
        width_cm = _to_cm(_num_from_str(m3.group(2)), unit)
        height_cm = _to_cm(_num_from_str(m3.group(3)), unit)

    # 2. 2D dimensions: e.g. "12 × 12 см", "9 x 5.5 см", "86 × 54 мм"
    if length_cm is None or width_cm is None:
        m2 = re.search(
            r"(\d+(?:[.,]\d+)?)\s*[×xх*]\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm|м|m)(?![a-zа-яіїєґ])",
            corpus,
            re.IGNORECASE,
        )
        if m2:
            unit = m2.group(3)
            length_cm = _to_cm(_num_from_str(m2.group(1)), unit)
            width_cm = _to_cm(_num_from_str(m2.group(2)), unit)

    # 3. Diameter (round items): e.g. "діаметр 9 см", "диаметр 90 мм"
    if length_cm is None or width_cm is None:
        md = re.search(
            r"(?:діаметр\w*|диаметр\w*|diameter|ø)\s*:?\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm)(?![a-zа-яіїєґ])",
            corpus,
            re.IGNORECASE,
        )
        if md:
            d_cm = _to_cm(_num_from_str(md.group(1)), md.group(2))
            length_cm = length_cm if length_cm is not None else d_cm
            width_cm = width_cm if width_cm is not None else d_cm

    # 4. Thickness / Height: e.g. "товщиною 3 мм", "товщина 1 мм", "висота 15 см"
    if height_cm is None:
        mh = re.search(
            r"(?:товщин\w*|толщин\w*|висот\w*|высот\w*|height|thickness)\s*:?\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm)(?![a-zа-яіїєґ])",
            corpus,
            re.IGNORECASE,
        )
        if mh:
            height_cm = _to_cm(_num_from_str(mh.group(1)), mh.group(2))

    # 5. Explicit Length / Width if still missing
    if length_cm is None:
        ml = re.search(
            r"(?:довжин\w*|длин\w*|length)\s*:?\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm|м|m)(?![a-zа-яіїєґ])",
            corpus,
            re.IGNORECASE,
        )
        if ml:
            length_cm = _to_cm(_num_from_str(ml.group(1)), ml.group(2))
    if width_cm is None:
        mw = re.search(
            r"(?:ширин\w*|width)\s*:?\s*(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm|м|m)(?![a-zа-яіїєґ])",
            corpus,
            re.IGNORECASE,
        )
        if mw:
            width_cm = _to_cm(_num_from_str(mw.group(1)), mw.group(2))

    # 6. Weight: e.g. "вага 50 г", "вес 0.2 кг", "маса 120 гр"
    mwt = re.search(
        r"(?:ваг\w*|вес\w*|мас\w*|weight)\s*[:\-—]?\s*(\d+(?:[.,]\d+)?)\s*(кг|kg|гр\.?|г|g)(?![a-zа-яіїєґ])",
        corpus,
        re.IGNORECASE,
    )
    if mwt:
        weight_kg = _to_kg(_num_from_str(mwt.group(1)), mwt.group(2))
    elif raw_specs:
        for k, v in raw_specs.items():
            kl = k.lower()
            if any(tok in kl for tok in ("ваг", "вес", "мас", "weight")):
                mv = re.search(r"(\d+(?:[.,]\d+)?)\s*(кг|kg|гр\.?|г|g)?", str(v), re.IGNORECASE)
                if mv:
                    unit = mv.group(2) or ("кг" if ("кг" in kl or "kg" in kl) else "г")
                    weight_kg = _to_kg(_num_from_str(mv.group(1)), unit)
                    break

    # 7. Physical weight for NFC cards/stands/tags ONLY when explicit weight was not found
    if weight_kg is None:
        provisional = ProductDimensions(
            length_cm=length_cm,
            width_cm=width_cm,
            height_cm=height_cm,
            weight_kg=None,
        )
        weight_kg = estimate_nfc_card_weight_kg(raw_title, raw_specs, provisional)

    if all(v is None for v in (length_cm, width_cm, height_cm, weight_kg)):
        return None
    return ProductDimensions(
        length_cm=length_cm,
        width_cm=width_cm,
        height_cm=height_cm,
        weight_kg=weight_kg,
    )


def _parse_min_qty_from_tier(tier: dict[str, Any]) -> int | None:
    for key in ("min_qty", "minQty", "min", "from", "qty"):
        val = tier.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                iv = int(float(val))
                if iv > 0:
                    return iv
            except (ValueError, TypeError):
                pass
    label = str(tier.get("label") or tier.get("range") or tier.get("title") or "").strip()
    if label:
        m = re.search(r"(\d+)", label)
        if m:
            try:
                iv = int(m.group(1))
                if iv > 0:
                    return iv
            except ValueError:
                pass
    return None


def _parse_wholesale_tiers(
    tier_list: Any,
    base_price: float | None = None,
) -> tuple[float | None, list[WholesaleTier]]:
    """
    Parses a list of pricing tiers (e.g. `PRICING_TIERS` entries like
    `[{label: "1–19 шт", price: 250}, {label: "20–99 шт", price: 200}, {label: "100+ шт", price: 150}]`)
    into `(resolved_base_price, list[WholesaleTier])`.
    Extracts all tiers after the base tier where `min_qty > 1` and `price < base_price`.
    """
    if not isinstance(tier_list, list) or not tier_list:
        return base_price, []

    resolved_base = base_price
    if resolved_base is None:
        for entry in tier_list:
            if isinstance(entry, dict):
                p = _parse_float(entry.get("price"))
                if p is not None:
                    resolved_base = p
                    break

    by_qty: dict[int, float] = {}
    for idx, entry in enumerate(tier_list):
        if not isinstance(entry, dict):
            continue
        p = _parse_float(entry.get("price"))
        if p is None or p <= 0:
            continue
        min_qty = _parse_min_qty_from_tier(entry)
        if min_qty is None:
            continue
        # Skip the base retail tier (min_qty <= 1 or first tier when it sets base price)
        if min_qty <= 1:
            continue
        if resolved_base is not None and p >= resolved_base:
            continue
        if min_qty not in by_qty or p < by_qty[min_qty]:
            by_qty[min_qty] = float(p)

    tiers = [WholesaleTier(min_qty=q, price=by_qty[q]) for q in sorted(by_qty.keys())]
    return resolved_base, tiers


def _parse_int_optional(val: Any) -> int | None:
    """Parses an explicit non-negative integer stock count; returns None if absent or non-numeric."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val if val >= 0 else None
    if isinstance(val, float):
        return int(val) if val >= 0 and val.is_integer() else None
    s = str(val).replace("\u00a0", " ").strip()
    if not s:
        return None
    m = re.match(r"^(\d+)(?:\s*(?:шт\.?|pcs\.?|од\.?|ед\.?))?$", s, re.IGNORECASE)
    if not m:
        return None
    try:
        iv = int(m.group(1))
        return iv if iv >= 0 else None
    except ValueError:
        return None


def _parse_min_order_qty(val: Any) -> int | None:
    """Returns explicit minimum order quantity ONLY when >= 2; single-piece items return None."""
    iv = _parse_int_optional(val)
    return iv if (iv is not None and iv >= 2) else None


def _normalize_availability_text(raw_val: str) -> tuple[bool, str] | None:
    s = (raw_val or "").strip().lower()
    if not s:
        return None
    if any(tok in s for tok in ("під замовлення", "под заказ", "on_order", "on order", "preorder", "pre-order")):
        return True, "on_order"
    if any(
        tok in s
        for tok in (
            "немає в наявності",
            "нет в наличии",
            "out_of_stock",
            "out of stock",
            "outofstock",
            "unavailable",
            "sold out",
            "закінчивс",
            "закончилс",
            "немає",
            "відсутн",
            "отсутств",
        )
    ):
        return False, "out_of_stock"
    if any(tok in s for tok in ("в наявності", "в наличии", "in_stock", "in stock", "instock", "available")):
        return True, "in_stock"
    return None


def _resolve_availability(obj: dict[str, Any]) -> tuple[bool, str]:
    """Maps explicit availability strings and inStock/in_stock flags into (in_stock, availability_status)."""
    for key in ("availability_status", "availability", "stockStatus", "stock_status", "status"):
        raw_v = obj.get(key)
        if isinstance(raw_v, str) and raw_v.strip():
            mapped = _normalize_availability_text(raw_v)
            if mapped is not None:
                return mapped

    # Check schema.org offers.availability too (supports dict OR list of Offer dicts!)
    offers = obj.get("offers")
    if isinstance(offers, list) and offers:
        offers = next((o for o in offers if isinstance(o, dict)), None)
    if isinstance(offers, dict) and isinstance(offers.get("availability"), str):
        mapped = _normalize_availability_text(offers["availability"])
        if mapped is not None:
            return mapped

    for bkey in ("inStock", "in_stock", "available"):
        if bkey in obj and obj[bkey] is not None:
            v = obj[bkey]
            if isinstance(v, bool):
                return (True, "in_stock") if v else (False, "out_of_stock")
            if isinstance(v, (int, float)):
                return (True, "in_stock") if v > 0 else (False, "out_of_stock")
            if isinstance(v, str):
                mapped = _normalize_availability_text(v)
                if mapped is not None:
                    return mapped
                vl = v.strip().lower()
                if vl in ("false", "0", "no", "ні", "нет"):
                    return False, "out_of_stock"
                if vl in ("true", "1", "yes", "так", "да"):
                    return True, "in_stock"

    return True, "in_stock"


_PACKAGING_HINT_RE = re.compile(r"(упаковк\w*|коробк\w*|пакет\w*|блістер\w*|блистер\w*)", re.IGNORECASE)


def extract_packaging_from_text(
    raw_specs: dict[str, str] | None = None,
    raw_description: str = "",
    explicit: str = "",
) -> str:
    """Returns packaging type ONLY if explicitly provided or mentioned in specs/description; otherwise ''."""
    if explicit and explicit.strip():
        return _clean_text(explicit)
    if raw_specs:
        for k, v in raw_specs.items():
            kl = str(k or "").lower()
            vs = _clean_text(str(v or ""))
            if not vs:
                continue
            if any(tok in kl for tok in ("упаковк", "пакуван", "packaging", "тара")):
                return vs
            if _PACKAGING_HINT_RE.search(vs):
                return vs[:100]
    if raw_description and _PACKAGING_HINT_RE.search(raw_description):
        for clause in re.split(r"[.;\n]+", raw_description):
            if _PACKAGING_HINT_RE.search(clause):
                cleaned = _clean_text(clause)
                if cleaned:
                    return cleaned[:100]
    return ""


def _infer_folder_group(title: str, category: str, explicit: str = "") -> str:
    if explicit and explicit.strip():
        return _clean_text(explicit)
    if "nfc" in (title or "").lower():
        return "NFC картки"
    if category and category.strip():
        return _clean_text(category)
    return ""


def _dict_to_raw_product(obj: dict[str, Any], base_url: str) -> RawProductInput | None:
    title = _clean_text(
        str(
            obj.get("title")
            or obj.get("name")
            or obj.get("name_uk")
            or obj.get("title_uk")
            or obj.get("raw_title")
            or ""
        )
    )
    if not title or len(title) < 2:
        return None

    # STRICT NO-FAKE-DATA: only populate SKU from explicit SKU/article/vendorCode/code fields (never id/folder)
    sku = _clean_text(
        str(
            obj.get("sku")
            or obj.get("article")
            or obj.get("articul")
            or obj.get("vendorCode")
            or obj.get("code")
            or ""
        )
    )
    offers_obj = obj.get("offers")
    if isinstance(offers_obj, list) and offers_obj:
        offers_obj = next((o for o in offers_obj if isinstance(o, dict)), None)
    offer_price = offers_obj.get("price") if isinstance(offers_obj, dict) else None
    price = _parse_float(
        obj.get("price")
        or obj.get("price_uah")
        or obj.get("retail_price")
        or offer_price
    )
    desc = _clean_text(
        str(obj.get("description") or obj.get("desc") or obj.get("details") or obj.get("fullDescription") or "")
    )
    category = _clean_text(str(obj.get("category") or obj.get("category_name") or obj.get("type") or ""))
    raw_brand = obj.get("brand")
    if isinstance(raw_brand, dict):
        brand_val = raw_brand.get("name") or obj.get("vendor") or ""
    else:
        brand_val = raw_brand or obj.get("vendor") or ""
    brand = _clean_text(str(brand_val))
    country = _clean_text(str(obj.get("country") or obj.get("country_of_origin") or ""))
    url = str(obj.get("url") or obj.get("href") or obj.get("link") or "").strip()
    if url:
        url = urljoin(base_url, url)

    images = _resolve_images(
        obj.get("images") or obj.get("photos") or obj.get("image") or obj.get("photo") or obj.get("gallery"),
        base_url,
    )

    specs: dict[str, str] = {}
    raw_specs = obj.get("specs") or obj.get("characteristics") or obj.get("attributes") or obj.get("params")
    if isinstance(raw_specs, dict):
        for k, v in raw_specs.items():
            ks, vs = _clean_text(str(k)), _clean_text(str(v))
            if ks and vs:
                specs[ks] = vs
    elif isinstance(raw_specs, list):
        for row in raw_specs:
            if isinstance(row, dict):
                k = _clean_text(str(row.get("name") or row.get("label") or row.get("key") or ""))
                v = _clean_text(str(row.get("value") or row.get("val") or ""))
                if k and v:
                    specs[k] = v

    raw_tiers = obj.get("wholesale_prices") or obj.get("wholesalePrices") or obj.get("pricing_tiers") or obj.get("tiers")
    price, wholesale_tiers = _parse_wholesale_tiers(raw_tiers, base_price=price)

    dims_obj = obj.get("dimensions")
    if isinstance(dims_obj, ProductDimensions):
        dimensions: ProductDimensions | None = dims_obj
    elif isinstance(dims_obj, dict):
        try:
            dimensions = ProductDimensions(**dims_obj)
        except Exception:
            dimensions = extract_dimensions_from_text(specs, desc, title)
    else:
        dimensions = extract_dimensions_from_text(specs, desc, title)

    if dimensions is None or dimensions.weight_kg is None:
        est_w = estimate_nfc_card_weight_kg(title, specs, dimensions)
        if est_w is not None:
            if dimensions is None:
                dimensions = ProductDimensions(weight_kg=est_w)
            else:
                dimensions = dimensions.model_copy(update={"weight_kg": est_w})

    in_stock, availability_status = _resolve_availability(obj)

    # STRICT NO-FAKE-DATA: only populate numeric stock_quantity when explicitly present
    stock_quantity: int | None = None
    for skey in ("stock_quantity", "stock", "quantity", "qty", "count", "remains", "zalishok"):
        if skey in obj:
            parsed_qty = _parse_int_optional(obj.get(skey))
            if parsed_qty is not None:
                stock_quantity = parsed_qty
                break

    min_order_qty: int | None = None
    for mkey in ("min_order_qty", "minOrderQty", "min_order", "minQty"):
        if mkey in obj and obj.get(mkey) is not None:
            parsed_min = _parse_min_order_qty(obj.get(mkey))
            if parsed_min is not None:
                min_order_qty = parsed_min
                break

    # STRICT NO-FAKE-DATA: NEVER copy sku into mpn; only explicit fields
    mpn = _clean_text(str(obj.get("mpn") or obj.get("manufacturerCode") or obj.get("partNumber") or ""))
    gtin = _clean_text(str(obj.get("gtin") or obj.get("ean") or obj.get("barcode") or obj.get("upc") or ""))
    packaging_type = extract_packaging_from_text(
        specs,
        desc,
        explicit=str(obj.get("packaging_type") or obj.get("packaging") or ""),
    )
    folder_group = _infer_folder_group(
        title=title,
        category=category,
        explicit=str(obj.get("folder_group") or obj.get("group") or ""),
    )
    product_type = str(obj.get("product_type") or "product").strip() or "product"

    return RawProductInput(
        raw_title=title,
        sku=sku,
        donor_url=url or base_url,
        raw_price=price,
        raw_category=category,
        raw_description=desc,
        brand=brand,
        country=country,
        raw_specs=specs,
        raw_images=images,
        in_stock=in_stock,
        stock_quantity=stock_quantity,
        min_order_qty=min_order_qty,
        wholesale_prices=wholesale_tiers,
        product_type=product_type,
        availability_status=availability_status,
        dimensions=dimensions,
        mpn=mpn,
        gtin=gtin,
        packaging_type=packaging_type,
        folder_group=folder_group,
    )


def _extract_balanced_js_literal(js_text: str, start_idx: int) -> str | None:
    """Extracts a balanced `[...]` or `{...}` JS literal starting at `start_idx`, respecting strings & comments."""
    if start_idx < 0 or start_idx >= len(js_text):
        return None
    open_ch = js_text[start_idx]
    close_ch = "]" if open_ch == "[" else ("}" if open_ch == "{" else "")
    if not close_ch:
        return None

    depth = 0
    in_str: str | None = None
    i = start_idx
    n = len(js_text)
    while i < n:
        ch = js_text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        # Outside string: skip comments
        if ch == "/" and i + 1 < n:
            nxt = js_text[i + 1]
            if nxt == "/":
                nl = js_text.find("\n", i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == "*":
                end = js_text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
        if ch in ('"', "'", "`"):
            in_str = ch
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return js_text[start_idx : i + 1]
        i += 1
    return None


def _js_literal_to_python(js_literal: str) -> Any:
    """Safely converts a JS object/array literal (with comments, unquoted keys, trailing commas) into Python."""
    try:
        return json.loads(js_literal)
    except Exception:
        pass

    # Token-aware transform: copy string literals untouched, clean comments/keys outside strings
    out: list[str] = []
    i = 0
    n = len(js_literal)
    while i < n:
        ch = js_literal[i]
        # String literal
        if ch in ('"', "'", "`"):
            quote = ch
            j = i + 1
            buf: list[str] = []
            while j < n:
                c = js_literal[j]
                if c == "\\" and j + 1 < n:
                    nxt = js_literal[j + 1]
                    if quote == "'" and nxt == "'":
                        buf.append("'")
                    elif nxt == '"':
                        buf.append('\\"')
                    else:
                        buf.append("\\" + nxt)
                    j += 2
                    continue
                if c == quote:
                    j += 1
                    break
                if c == '"':
                    buf.append('\\"')
                elif c == "\n":
                    buf.append("\\n")
                elif c == "\r":
                    pass
                else:
                    buf.append(c)
                j += 1
            out.append('"' + "".join(buf) + '"')
            i = j
            continue
        # Line comment
        if ch == "/" and i + 1 < n and js_literal[i + 1] == "/":
            nl = js_literal.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        # Block comment
        if ch == "/" and i + 1 < n and js_literal[i + 1] == "*":
            end = js_literal.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        # Unquoted identifier key followed by ':'
        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (js_literal[j].isalnum() or js_literal[j] in ("_", "$")):
                j += 1
            ident = js_literal[i:j]
            k = j
            while k < n and js_literal[k] in (" ", "\t", "\r", "\n"):
                k += 1
            if k < n and js_literal[k] == ":":
                out.append(f'"{ident}"')
                i = j
                continue
            out.append(ident)
            i = j
            continue
        out.append(ch)
        i += 1

    cleaned = "".join(out)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        return None


def _extract_js_product_array(js_text: str, base_url: str) -> list[RawProductInput]:
    """
    Extracts product arrays from custom JS catalog files like `const PRODUCTS = [...]`
    or `window.products = [...]`, and automatically resolves `PRICING_TIERS` references.
    """
    # Optional PRICING_TIERS lookup
    pricing_tiers: dict[str, Any] = {}
    pm = re.search(r"(?:const|let|var|window\.)\s*PRICING_TIERS\s*=\s*\{", js_text)
    if pm:
        brace_idx = js_text.find("{", pm.start())
        tier_lit = _extract_balanced_js_literal(js_text, brace_idx)
        if tier_lit:
            parsed_tiers = _js_literal_to_python(tier_lit)
            if isinstance(parsed_tiers, dict):
                pricing_tiers = parsed_tiers

    m = re.search(
        r"(?:const|let|var|window\.)\s*(?:PRODUCTS|products|CATALOG|catalog|ITEMS|items)\s*=\s*\[",
        js_text,
    )
    if not m:
        return []
    bracket_idx = js_text.find("[", m.start())
    raw_arr = _extract_balanced_js_literal(js_text, bracket_idx)
    if not raw_arr:
        return []

    parsed = _js_literal_to_python(raw_arr)
    if not isinstance(parsed, list):
        return []

    out: list[RawProductInput] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        obj = dict(entry)
        # Resolve pricingType -> retail price + ALL wholesale tiers from PRICING_TIERS
        if obj.get("pricingType") and pricing_tiers:
            tier_list = pricing_tiers.get(str(obj["pricingType"]))
            if isinstance(tier_list, list) and tier_list:
                base_p = _parse_float(obj.get("price"))
                resolved_base, resolved_tiers = _parse_wholesale_tiers(tier_list, base_price=base_p)
                if not obj.get("price") and resolved_base is not None:
                    obj["price"] = resolved_base
                if resolved_tiers and not obj.get("wholesale_prices"):
                    obj["wholesale_prices"] = [t.model_dump() for t in resolved_tiers]
        # STRICT NO-FAKE-DATA: do NOT synthesize sku from folder/id
        item = _dict_to_raw_product(obj, base_url)
        if item:
            out.append(item)
    return out


def _extract_jsonld_items(soup: BeautifulSoup, base_url: str) -> list[RawProductInput]:
    items: list[RawProductInput] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        nodes = data if isinstance(data, list) else [data]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            graph = node.get("@graph")
            if isinstance(graph, list):
                nodes.extend([g for g in graph if isinstance(g, dict)])
            ntype = str(node.get("@type", "")).lower()
            if ntype == "product":
                p = _dict_to_raw_product(node, base_url)
                if p:
                    items.append(p)
            elif ntype == "itemlist" and isinstance(node.get("itemListElement"), list):
                for el in node["itemListElement"]:
                    if not isinstance(el, dict):
                        continue
                    sub = el.get("item") if isinstance(el.get("item"), dict) else el
                    p = _dict_to_raw_product(sub, base_url)
                    if p:
                        items.append(p)
    return items


def _extract_onpage_cards(soup: BeautifulSoup, base_url: str) -> list[RawProductInput]:
    """Extracts products directly from repeating product cards on single-page catalogs."""
    selectors = [
        "[data-product]",
        ".product-card",
        ".product-item",
        ".goods-tile",
        ".catalog-item",
        ".item-card",
        "article.product",
        "article.card",
        ".card",
    ]
    cards = []
    for sel in selectors:
        found = soup.select(sel)
        if len(found) >= 2:
            cards = found
            break

    items: list[RawProductInput] = []
    seen_titles: set[str] = set()
    for card in cards:
        title_el = card.select_one("h1, h2, h3, h4, .product-title, .card-title, .title, [itemprop='name']")
        title = _clean_text(title_el.get_text() if title_el else "")
        if not title or len(title) < 2 or title.lower() in seen_titles:
            continue

        price_el = card.select_one(".price, .product-price, [itemprop='price'], [data-price]")
        price_val = _parse_float(
            (price_el.get("data-price") or price_el.get("content") or price_el.get_text()) if price_el else card.get_text()
        )

        sku_el = card.select_one(".sku, .article, [itemprop='sku'], [data-sku]")
        sku = _clean_text((sku_el.get("data-sku") or sku_el.get_text()) if sku_el else "")
        sku = re.sub(r"^(?:арт\.?|sku|код)\s*:?\s*", "", sku, flags=re.IGNORECASE).strip()

        mpn_el = card.select_one("[itemprop='mpn'], [data-mpn]")
        mpn = _clean_text((mpn_el.get("data-mpn") or mpn_el.get("content") or mpn_el.get_text()) if mpn_el else "")

        gtin_el = card.select_one("[itemprop='gtin'], [itemprop='gtin13'], [data-gtin], [data-ean]")
        gtin = _clean_text(
            (gtin_el.get("data-gtin") or gtin_el.get("data-ean") or gtin_el.get("content") or gtin_el.get_text())
            if gtin_el
            else ""
        )

        stock_qty: int | None = None
        qty_el = card.select_one("[data-stock], [data-qty], [data-quantity]")
        if qty_el:
            for attr in ("data-stock", "data-qty", "data-quantity"):
                if qty_el.get(attr) is not None:
                    stock_qty = _parse_int_optional(qty_el.get(attr))
                    if stock_qty is not None:
                        break

        in_stock = True
        availability_status = "in_stock"
        avail_el = card.select_one(".availability, .stock-status, .in-stock, .out-of-stock, [data-in-stock], [itemprop='availability']")
        if avail_el:
            avail_raw = str(
                avail_el.get("data-in-stock")
                or avail_el.get("content")
                or avail_el.get("href")
                or avail_el.get_text()
                or ""
            )
            mapped_avail = _normalize_availability_text(avail_raw)
            if mapped_avail is not None:
                in_stock, availability_status = mapped_avail
            elif avail_raw.strip().lower() in ("false", "0"):
                in_stock, availability_status = False, "out_of_stock"

        desc_el = card.select_one(".description, .product-desc, .card-desc, p")
        desc = _clean_text(desc_el.get_text() if desc_el else "")

        link_el = card.select_one("a[href]")
        item_url = urljoin(base_url, str(link_el.get("href"))) if link_el and link_el.get("href") else base_url

        imgs: list[str] = []
        for img in card.select("img"):
            src = img.get("data-src") or img.get("src") or ""
            imgs.extend(_resolve_images(src, base_url))

        specs: dict[str, str] = {}
        for li in card.select("li, .spec-row, .param-row"):
            txt = _clean_text(li.get_text())
            if ":" in txt and len(txt) < 120:
                k, v = txt.split(":", 1)
                if k.strip() and v.strip():
                    specs[k.strip()] = v.strip()

        seen_titles.add(title.lower())
        items.append(
            RawProductInput(
                raw_title=title,
                sku=sku,
                donor_url=item_url,
                raw_price=price_val,
                raw_description=desc,
                raw_specs=specs,
                raw_images=imgs,
                in_stock=in_stock,
                stock_quantity=stock_qty,
                min_order_qty=None,
                availability_status=availability_status,
                dimensions=extract_dimensions_from_text(specs, desc, title),
                mpn=mpn,
                gtin=gtin,
                packaging_type=extract_packaging_from_text(specs, desc),
                folder_group=_infer_folder_group(title, ""),
            )
        )
    return items


def _discover_product_links(soup: BeautifulSoup, base_url: str, max_links: int) -> list[str]:
    base_host = (urlparse(base_url).hostname or "").lower()
    links: list[str] = []
    seen: set[str] = set()

    # Priority 1: links inside product containers
    for a in soup.select(
        ".product-card a[href], .product-item a[href], .goods-tile a[href], .catalog-item a[href], article a[href]"
    ):
        href = str(a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        full = urljoin(base_url, href).split("#")[0]
        if (urlparse(full).hostname or "").lower() != base_host:
            continue
        if full == base_url.rstrip("/") or full in seen:
            continue
        seen.add(full)
        links.append(full)
        if len(links) >= max_links:
            return links

    # Priority 2: any internal link matching product URL pattern
    for a in soup.select("a[href]"):
        href = str(a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        full = urljoin(base_url, href).split("#")[0]
        parsed = urlparse(full)
        if (parsed.hostname or "").lower() != base_host:
            continue
        if full in seen or full.rstrip("/") == base_url.rstrip("/"):
            continue
        if _PRODUCT_LINK_HINT_RE.search(parsed.path):
            seen.add(full)
            links.append(full)
            if len(links) >= max_links:
                break
    return links


def filter_products_by_queries(
    products: list[RawProductInput], filter_list: str, min_score: int = 62
) -> list[RawProductInput]:
    """
    Filters a site's catalog to ONLY the exact products requested by the user:
      1. Exact SKU match
      2. Exact normalized word-for-word title match
      3. Exact phrase substring (preferring closest length)
      4. Strict weighted fuzzy match (penalizing extra/mismatched words like color/variant)
    """
    queries = [
        _clean_text(line)
        for line in re.split(r"[\r\n]+", filter_list or "")
        if _clean_text(line)
    ]
    if not queries:
        return products

    def _norm_words(s: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s]+", " ", s.lower())).strip()

    selected: list[RawProductInput] = []
    used_indices: set[int] = set()

    for q in queries:
        q_low = q.lower().strip()
        q_norm = _norm_words(q)
        best_idx = -1
        best_score = -1.0

        for idx, prod in enumerate(products):
            if idx in used_indices:
                continue
            sku_low = (prod.sku or "").lower().strip()
            title_low = (prod.raw_title or "").lower().strip()
            title_norm = _norm_words(prod.raw_title or "")

            # 1. Exact SKU match wins immediately
            if sku_low and (q_low == sku_low or (len(sku_low) >= 4 and sku_low in q_low)):
                best_idx = idx
                best_score = 100.0
                break

            # 2. Exact title match (case/punctuation insensitive)
            if q_low == title_low or (q_norm and q_norm == title_norm):
                best_idx = idx
                best_score = 99.5
                break

            # 3. Exact phrase substring match (closer length wins!)
            if q_low in title_low or (q_norm and q_norm in title_norm):
                len_diff = abs(len(title_norm) - len(q_norm))
                score = max(86.0, 96.0 - len_diff * 0.12)
            else:
                haystack = f"{title_norm} {sku_low} {(prod.brand or '').lower()}".strip()
                sort_r = fuzz.token_sort_ratio(q_norm or q_low, title_norm or title_low)
                set_r = fuzz.token_set_ratio(q_norm or q_low, haystack)
                score = 0.65 * sort_r + 0.35 * set_r

            if score > best_score:
                best_score = score
                best_idx = idx

        if best_idx >= 0 and best_score >= min_score:
            used_indices.add(best_idx)
            selected.append(products[best_idx])

    return selected


async def crawl_site_catalog(
    site_url: str,
    mode: str = "all",
    filter_list: str = "",
    max_items: int = 100,
    allow_local_for_tests: bool = False,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """
    Extracts products from ANY site/catalog URL.
      - mode="all": returns all discovered products (up to max_items)
      - mode="selected": filters discovered products strictly to items listed in `filter_list`
    """
    clean_url = (site_url or "").strip()
    await validate_url_ssrf(clean_url, allow_local_for_tests=allow_local_for_tests)
    max_items = max(1, min(int(max_items or 100), 500))

    async def _ssrf_hook(request: httpx.Request) -> None:
        await validate_url_ssrf(str(request.url), allow_local_for_tests=allow_local_for_tests)

    event_hooks = {"request": [_ssrf_hook]}
    async with httpx.AsyncClient(
        headers=_BROWSER_HEADERS,
        follow_redirects=True,
        timeout=httpx.Timeout(timeout),
        event_hooks=event_hooks,
    ) as client:
        resp = await client.get(clean_url)
        resp.raise_for_status()
        final_url = str(resp.url)
        ctype = (resp.headers.get("content-type") or "").lower()
        body_bytes = resp.content
        body_text = resp.text

        discovered: list[RawProductInput] = []

        # Strategy 1: Direct XML/YML/JSON feed URL
        if "xml" in ctype or body_text.lstrip().startswith("<?xml") or "<yml_catalog" in body_text[:600]:
            discovered = parse_tabular_bytes(body_bytes, "feed.xml")
        elif "json" in ctype or body_text.lstrip().startswith(("[", "{")):
            try:
                jdata = json.loads(body_text)
                arr = jdata if isinstance(jdata, list) else (
                    jdata.get("products") or jdata.get("items") or jdata.get("data") or []
                )
                if isinstance(arr, list):
                    for obj in arr:
                        if isinstance(obj, dict):
                            p = _dict_to_raw_product(obj, final_url)
                            if p:
                                discovered.append(p)
            except Exception:
                pass

        if not discovered:
            soup = BeautifulSoup(body_text, "lxml")

            # Strategy 2: JSON-LD ItemList / Product
            discovered = _extract_jsonld_items(soup, final_url)

            # Strategy 3: Inline or linked JS product catalogs (products.js / catalog.js)
            if len(discovered) < 2:
                js_items = _extract_js_product_array(body_text, final_url)
                if js_items:
                    discovered = js_items
                else:
                    for sc in soup.find_all("script", src=True):
                        src = str(sc.get("src") or "").strip()
                        if re.search(r"(product|catalog|goods|items|data).*\.js", src, re.IGNORECASE):
                            js_url = urljoin(final_url, src)
                            try:
                                js_resp = await client.get(js_url)
                                if js_resp.status_code == 200:
                                    js_items = _extract_js_product_array(js_resp.text, final_url)
                                    if js_items:
                                        discovered = js_items
                                        break
                            except Exception:
                                continue

            # Strategy 4: Product detail links -> concurrent donor_scraper
            if len(discovered) < 2:
                links = _discover_product_links(soup, final_url, max_links=max_items)
                if links:
                    sem = asyncio.Semaphore(6)

                    async def _scrape_one(u: str) -> RawProductInput | None:
                        async with sem:
                            try:
                                p = await scrape_donor_url(
                                    u, allow_local_for_tests=allow_local_for_tests, timeout=timeout
                                )
                                return p if p.raw_title else None
                            except Exception:
                                return None

                    results = await asyncio.gather(*[_scrape_one(u) for u in links])
                    discovered = [r for r in results if r is not None]

            # Strategy 5: Single-page on-card product grids
            if len(discovered) < 2:
                card_items = _extract_onpage_cards(soup, final_url)
                if len(card_items) > len(discovered):
                    discovered = card_items

            # Strategy 6: Single product page fallback
            if not discovered:
                single = await scrape_donor_url(
                    final_url, allow_local_for_tests=allow_local_for_tests, timeout=timeout
                )
                if single.raw_title:
                    discovered = [single]

    # Deduplicate by normalized title + sku (or first image when sku is empty)
    unique_all: list[RawProductInput] = []
    seen_keys: set[str] = set()
    for p in discovered:
        first_img = p.raw_images[0].lower().strip() if p.raw_images else ""
        key = f"{p.raw_title.lower().strip()}|{p.sku.lower().strip() or first_img}"
        if key not in seen_keys:
            seen_keys.add(key)
            unique_all.append(p)

    total_found = len(unique_all)
    if (mode or "all").strip().lower() == "selected" and (filter_list or "").strip():
        final_items = filter_products_by_queries(unique_all, filter_list)[:max_items]
    else:
        final_items = unique_all[:max_items]

    return {
        "site_url": final_url,
        "mode": "selected" if (mode or "").strip().lower() == "selected" else "all",
        "total_found_on_site": total_found,
        "count": len(final_items),
        "items": final_items,
    }
