"""
DWS Cards — Donor Product URL Scraper
Extracts structured RawProductInput from supplier/marketplace pages via JSON-LD,
OpenGraph, semantic HTML, specification tables, and gallery selectors with SSRF protection.
"""
from __future__ import annotations

import asyncio
import html as html_lib
import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from backend.ingestion.file_parsers import _detect_currency, parse_price_and_currency
from backend.models import RawProductInput

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "uk-UA,uk;q=0.9,ru;q=0.8,en-US;q=0.7,en;q=0.6",
}

_BANNED_IMG_TOKENS = (
    ".svg",
    "svg",
    "icon",
    "logo",
    "sprite",
    "1x1",
    "pixel",
    "spacer",
    "loader",
    "spinner",
    "avatar",
    "favicon",
    "placeholder",
    "watermark",
    "payment",
)

_SKU_TEXT_RE = re.compile(
    r"(?<![A-Za-zА-Яа-яІіЇїЄєҐґ0-9])(?:Артикул|Код\s+товару|Код\s+товара|Код|SKU|Vendor\s*code|Арт\.?)"
    r"(?:\s*[:#№\-]\s*|\s+)"
    r"([A-Za-zА-Яа-яІіЇїЄєҐґ0-9][A-Za-zА-Яа-яІіЇїЄєҐґ0-9._\-/]{1,39})",
    re.IGNORECASE,
)

_BREADCRUMB_SKIP = {
    "головна",
    "главная",
    "home",
    "каталог",
    "каталог товарів",
    "catalog",
    "інтернет-магазин",
    "интернет-магазин",
}

_BRAND_SPEC_KEYS = {"бренд", "виробник", "производитель", "торгова марка", "марка", "brand", "vendor"}
_COUNTRY_SPEC_KEYS = {
    "країна виробник",
    "країна-виробник",
    "країна-виробник товару",
    "країна виробництва",
    "країна реєстрації бренду",
    "страна производитель",
    "страна-производитель",
    "страна производства",
    "country",
    "country of origin",
}


# ---------------------------------------------------------------------------
# SSRF Guard
# ---------------------------------------------------------------------------

def _is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


async def validate_url_ssrf(url: str, allow_local_for_tests: bool = False) -> None:
    """Validate URL scheme and reject private/loopback/link-local targets unless explicitly allowed for tests."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}. Only http and https are allowed.")
    hostname = (parsed.hostname or "").strip()
    if not hostname:
        raise ValueError("URL is missing a valid hostname.")

    if allow_local_for_tests:
        return

    lower_host = hostname.lower().rstrip(".")
    if lower_host in {"localhost", "localhost.localdomain", "ip6-localhost"} or lower_host.endswith(
        (".localhost", ".local", ".internal")
    ):
        raise ValueError(f"SSRF protection blocked local hostname: {hostname}")

    # Direct IP literal check
    try:
        ip_lit = ipaddress.ip_address(lower_host)
    except ValueError:
        ip_lit = None

    if ip_lit is not None:
        if not _is_public_ip(ip_lit):
            raise ValueError(f"SSRF protection blocked non-public IP: {hostname}")
        return

    # DNS resolution check
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        addr_infos = await asyncio.to_thread(
            socket.getaddrinfo, lower_host, port, type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname {hostname!r}: {exc}") from exc

    if not addr_infos:
        raise ValueError(f"Hostname {hostname!r} resolved to no addresses.")

    for _, _, _, _, sockaddr in addr_infos:
        raw_ip = str(sockaddr[0]).split("%", 1)[0]
        ip_obj = ipaddress.ip_address(raw_ip)
        if not _is_public_ip(ip_obj):
            raise ValueError(f"SSRF protection blocked resolved non-public IP {raw_ip} for host {hostname}")


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

_AGGREGATOR_BOILERPLATE_RE = re.compile(
    r"(?:порівняй\s+пропозиції\s+всіх\s+інтернет-магазинів[^.!?\n]*[.!?]?|"
    r"сравни\s+предложения\s+всех\s+интернет-магазинов[^.!?\n]*[.!?]?|"
    r"hotline\s+зна[єе],?\s*де\s+дешевше[.!?]?|"
    r"ekatalog[^.!?\n]*порівня[^.!?\n]*[.!?]?)",
    re.IGNORECASE,
)


async def _try_rozetka_api_enrich(clean_url: str, timeout: float = 12.0) -> RawProductInput | None:
    """Fast direct Rozetka JSON API extractor for /p<goodsId>/ URLs (exact price, full-res photos, brand)."""
    m = re.search(r"rozetka\.com\.ua/.+?/p(\d{5,12})(?:/|\?|$)", clean_url, re.I)
    if not m:
        return None
    goods_id = m.group(1)
    api_urls = (
        f"https://common-api.rozetka.com.ua/v2/goods/get-main?goodsId={goods_id}&lang=ua",
        f"https://rozetka.com.ua/api/product-api/v4/goods/get-main?front-type=xl&country=UA&lang=ua&goodsId={goods_id}",
    )
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(min(timeout, 10.0)),
            headers={**_BROWSER_HEADERS, "Accept": "application/json, text/plain, */*"},
        ) as client:
            for api_u in api_urls:
                try:
                    r = await client.get(api_u)
                    if r.status_code != 200:
                        continue
                    payload = r.json()
                    data = payload.get("data") if isinstance(payload, dict) else None
                    if not isinstance(data, dict) or not data.get("title"):
                        continue
                    title = str(data.get("title") or "").strip()
                    price_val = data.get("price")
                    raw_price = float(price_val) if price_val is not None and float(price_val) > 0 else None
                    brand = str(data.get("brand") or "").strip()
                    imgs: list[str] = []
                    for im in (data.get("images") or []):
                        if isinstance(im, dict):
                            u = (
                                (im.get("original") or {}).get("url")
                                or (im.get("big") or {}).get("url")
                                or (im.get("large") or {}).get("url")
                                or im.get("url")
                                or ""
                            )
                            if u and u not in imgs:
                                imgs.append(str(u))
                    cat = ""
                    if isinstance(data.get("category"), dict):
                        cat = str(data["category"].get("title") or "").strip()
                    return RawProductInput(
                        raw_title=title,
                        sku=goods_id,
                        donor_url=clean_url,
                        raw_price=raw_price,
                        currency="UAH",
                        raw_category=cat,
                        brand=brand,
                        raw_images=imgs[:10],
                        in_stock=str(data.get("sell_status") or "").lower() != "unavailable",
                    )
                except Exception:
                    continue
    except Exception:
        pass
    return None


async def scrape_donor_url(
    url: str,
    allow_local_for_tests: bool = False,
    timeout: float = 16.0,
) -> RawProductInput:
    """
    Fetch and parse a supplier/donor product page into a normalized RawProductInput.
    """
    clean_url = (url or "").strip()
    await validate_url_ssrf(clean_url, allow_local_for_tests=allow_local_for_tests)

    # Rozetka direct API (gets exact live price like 135 UAH + all original photos even behind Angular SPA)
    rozetka_api_item: RawProductInput | None = None
    if not allow_local_for_tests and "rozetka.com.ua" in clean_url.lower():
        rozetka_api_item = await _try_rozetka_api_enrich(clean_url, timeout=timeout)

    async def _on_request(request: httpx.Request) -> None:
        if not allow_local_for_tests:
            await validate_url_ssrf(str(request.url), allow_local_for_tests=False)

    html_text = ""
    final_url = clean_url
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(timeout),
            headers=_BROWSER_HEADERS,
            event_hooks={"request": [_on_request]},
        ) as client:
            resp = await client.get(clean_url)
            resp.raise_for_status()
            final_url = str(resp.url)
            html_text = resp.text
    except Exception:
        if rozetka_api_item is not None:
            return rozetka_api_item
        raise

    parsed = parse_donor_html(html_text, base_url=final_url, source_url=clean_url)
    # Strip Hotline / aggregator boilerplate from scraped descriptions
    if parsed.raw_description:
        parsed.raw_description = _AGGREGATOR_BOILERPLATE_RE.sub("", parsed.raw_description).strip()
    if rozetka_api_item is not None:
        if (not parsed.raw_price or float(parsed.raw_price) <= 0) and rozetka_api_item.raw_price:
            parsed.raw_price = rozetka_api_item.raw_price
        if rozetka_api_item.raw_images:
            parsed.raw_images = list(dict.fromkeys([*rozetka_api_item.raw_images, *parsed.raw_images]))[:12]
        if not parsed.brand and rozetka_api_item.brand:
            parsed.brand = rozetka_api_item.brand
        if not parsed.raw_category and rozetka_api_item.raw_category:
            parsed.raw_category = rozetka_api_item.raw_category
    return parsed


# ---------------------------------------------------------------------------
# HTML Extraction Pipeline
# ---------------------------------------------------------------------------

def parse_donor_html(html_text: str, base_url: str, source_url: str = "") -> RawProductInput:
    soup = BeautifulSoup(html_text, "lxml")

    # 1. Extract JSON-LD Product & BreadcrumbList
    ld_data = _extract_json_ld(soup)

    # 2. Extract OpenGraph / Meta / Microdata
    og_data = _extract_meta_and_og(soup)

    # 3. Title resolution (JSON-LD name -> H1 -> OG title -> <title>)
    h1_el = soup.find("h1")
    h1_text = _clean_ws(h1_el.get_text(" ", strip=True)) if h1_el else ""
    doc_title = _clean_ws(soup.title.get_text(" ", strip=True)) if soup.title else ""

    raw_title = (
        ld_data.get("title")
        or h1_text
        or og_data.get("title")
        or doc_title
        or source_url
        or base_url
    )

    # 4. SKU resolution
    sku = (
        ld_data.get("sku")
        or og_data.get("sku")
        or _extract_dom_sku(soup)
    )

    # 5. Price & Currency resolution
    raw_price: float | None = ld_data.get("price")
    currency: str = ld_data.get("currency") or og_data.get("currency") or "UAH"

    if raw_price is None and og_data.get("price") is not None:
        raw_price = og_data["price"]

    if raw_price is None:
        dom_price, dom_cur = _extract_dom_price(soup, default_currency=currency)
        raw_price = dom_price
        if dom_cur:
            currency = dom_cur

    # 6. Stock availability
    in_stock = True
    if ld_data.get("in_stock") is not None:
        in_stock = bool(ld_data["in_stock"])
    elif og_data.get("in_stock") is not None:
        in_stock = bool(og_data["in_stock"])

    # 7. Breadcrumbs / Category
    raw_category = (
        _extract_dom_breadcrumbs(soup, raw_title)
        or ld_data.get("category")
        or og_data.get("category")
        or ""
    )

    # 8. Specifications table (<table tr>, <dl dt/dd>, .characteristics)
    raw_specs: dict[str, str] = {}
    if ld_data.get("specs"):
        raw_specs.update(ld_data["specs"])
    dom_specs = _extract_dom_specs(soup)
    raw_specs.update(dom_specs)

    # 9. Brand & Country (JSON-LD / OG / Specs fallback)
    brand = ld_data.get("brand") or og_data.get("brand") or ""
    country = ld_data.get("country") or ""
    for k, v in raw_specs.items():
        kl = _clean_spec_key(k).lower()
        if not brand and kl in _BRAND_SPEC_KEYS:
            brand = v
        if not country and kl in _COUNTRY_SPEC_KEYS:
            country = v

    # 10. Clean description
    raw_description = (
        _extract_dom_description(soup)
        or ld_data.get("description")
        or og_data.get("description")
        or ""
    )

    # 11. Product gallery images (filtered & resolved against base_url)
    raw_images = _extract_gallery_images(
        soup=soup,
        base_url=base_url,
        seed_urls=[*ld_data.get("images", []), *og_data.get("images", [])],
    )

    return RawProductInput(
        raw_title=raw_title,
        sku=sku,
        donor_url=source_url or base_url,
        raw_price=raw_price,
        currency=currency,
        raw_category=raw_category,
        raw_description=raw_description,
        brand=brand,
        country=country,
        raw_specs=raw_specs,
        raw_images=raw_images,
        in_stock=in_stock,
    )


# ---------------------------------------------------------------------------
# Sub-extractors
# ---------------------------------------------------------------------------

def _clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text or "")).strip()


def _strip_html_fragment(raw: str) -> str:
    if not raw:
        return ""
    if "<" in raw and ">" in raw:
        frag = BeautifulSoup(raw, "lxml")
        for bad in frag(["script", "style", "noscript"]):
            bad.decompose()
        lines = [_clean_ws(line) for line in frag.get_text("\n").splitlines()]
        return "\n".join(ln for ln in lines if ln)
    return _clean_ws(raw)


def _clean_spec_key(key: str) -> str:
    cleaned = _clean_ws(key)
    cleaned = re.sub(r"[.…:_]+$", "", cleaned).strip()
    return cleaned


def _has_type(node: dict[str, Any], target_types: set[str]) -> bool:
    raw_t = node.get("@type")
    if isinstance(raw_t, str):
        return raw_t.split("/")[-1] in target_types
    if isinstance(raw_t, list):
        return any(isinstance(x, str) and x.split("/")[-1] in target_types for x in raw_t)
    return False


def _collect_ld_nodes(obj: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        out.append(obj)
        if "@graph" in obj:
            _collect_ld_nodes(obj["@graph"], out)
        for k, v in obj.items():
            if k != "@graph" and isinstance(v, (dict, list)):
                _collect_ld_nodes(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_ld_nodes(item, out)


def _extract_ld_images(img_field: Any) -> list[str]:
    urls: list[str] = []
    if isinstance(img_field, str) and img_field.strip():
        urls.append(img_field.strip())
    elif isinstance(img_field, dict):
        u = img_field.get("url") or img_field.get("contentUrl") or ""
        if isinstance(u, str) and u.strip():
            urls.append(u.strip())
    elif isinstance(img_field, list):
        for item in img_field:
            urls.extend(_extract_ld_images(item))
    return urls


def _extract_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    result: dict[str, Any] = {"images": [], "specs": {}}
    all_nodes: list[dict[str, Any]] = []

    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        parsed: Any = None
        for candidate in (raw, re.sub(r"[\x00-\x1f]+", " ", raw)):
            try:
                parsed = json.loads(candidate)
                break
            except Exception:
                continue
        if parsed is not None:
            _collect_ld_nodes(parsed, all_nodes)

    # Extract BreadcrumbList if present
    for node in all_nodes:
        if _has_type(node, {"BreadcrumbList"}) and not result.get("category"):
            elements = node.get("itemListElement")
            if isinstance(elements, list):
                crumbs: list[str] = []
                for el in elements:
                    if isinstance(el, dict):
                        name = ""
                        item_obj = el.get("item")
                        if isinstance(item_obj, dict):
                            name = str(item_obj.get("name") or "")
                        if not name:
                            name = str(el.get("name") or "")
                        name = _clean_ws(name)
                        if name and name.lower() not in _BREADCRUMB_SKIP:
                            crumbs.append(name)
                if crumbs:
                    result["category"] = " > ".join(crumbs[:-1] if len(crumbs) > 1 else crumbs)

    # Extract Product node
    for node in all_nodes:
        if not _has_type(node, {"Product", "ProductGroup", "IndividualProduct", "ProductModel"}):
            continue

        if not result.get("title") and isinstance(node.get("name"), str):
            result["title"] = _clean_ws(node["name"])

        if not result.get("sku"):
            for sku_key in ("sku", "mpn", "productID", "gtin13", "gtin"):
                val = node.get(sku_key)
                if isinstance(val, (str, int)) and str(val).strip():
                    result["sku"] = str(val).strip()
                    break

        if not result.get("description") and isinstance(node.get("description"), str):
            result["description"] = _strip_html_fragment(node["description"])

        if not result.get("brand"):
            b = node.get("brand") or node.get("manufacturer")
            if isinstance(b, str):
                result["brand"] = _clean_ws(b)
            elif isinstance(b, dict) and isinstance(b.get("name"), str):
                result["brand"] = _clean_ws(b["name"])

        if not result.get("country"):
            co = node.get("countryOfOrigin")
            if isinstance(co, str):
                result["country"] = _clean_ws(co)
            elif isinstance(co, dict) and isinstance(co.get("name"), str):
                result["country"] = _clean_ws(co["name"])

        if not result.get("category") and isinstance(node.get("category"), str):
            result["category"] = _clean_ws(node["category"])

        for img_u in _extract_ld_images(node.get("image")):
            if img_u not in result["images"]:
                result["images"].append(img_u)

        # Offers
        offers = node.get("offers")
        offer_list: list[dict[str, Any]] = []
        if isinstance(offers, dict):
            offer_list.append(offers)
            if isinstance(offers.get("offers"), list):
                offer_list.extend(x for x in offers["offers"] if isinstance(x, dict))
        elif isinstance(offers, list):
            offer_list.extend(x for x in offers if isinstance(x, dict))

        for off in offer_list:
            p_raw = off.get("price") if off.get("price") is not None else off.get("lowPrice")
            cur_raw = str(off.get("priceCurrency") or "")
            if p_raw is not None and result.get("price") is None:
                p_val, cur_val = parse_price_and_currency(str(p_raw), default_currency=_detect_currency(cur_raw, "UAH"))
                if p_val is not None:
                    result["price"] = p_val
                    result["currency"] = cur_val
            avail = str(off.get("availability") or "").lower()
            if avail and "in_stock" not in result:
                if any(tok in avail for tok in ("outofstock", "soldout", "discontinued")):
                    result["in_stock"] = False
                elif any(tok in avail for tok in ("instock", "preorder", "limitedavailability", "onlineonly")):
                    result["in_stock"] = True

        # additionalProperty
        add_props = node.get("additionalProperty")
        if isinstance(add_props, list):
            for prop in add_props:
                if isinstance(prop, dict):
                    p_name = _clean_spec_key(str(prop.get("name") or ""))
                    p_val = _clean_ws(str(prop.get("value") or ""))
                    p_unit = _clean_ws(str(prop.get("unitText") or ""))
                    if p_name and p_val:
                        result["specs"][p_name] = f"{p_val} {p_unit}".strip() if p_unit else p_val

    return result


def _extract_meta_and_og(soup: BeautifulSoup) -> dict[str, Any]:
    out: dict[str, Any] = {"images": []}

    def get_meta(*keys: str) -> str:
        for k in keys:
            tag = soup.find("meta", attrs={"property": re.compile(rf"^{re.escape(k)}$", re.I)}) or soup.find(
                "meta", attrs={"name": re.compile(rf"^{re.escape(k)}$", re.I)}
            )
            if tag and tag.get("content"):
                val = _clean_ws(str(tag["content"]))
                if val:
                    return val
        return ""

    out["title"] = get_meta("og:title", "twitter:title")
    out["description"] = get_meta("og:description", "description", "twitter:description")
    out["brand"] = get_meta("product:brand", "og:brand")
    out["sku"] = get_meta("product:retailer_item_id", "product:mfr_part_no", "sku")
    out["category"] = get_meta("product:category")

    cur_meta = get_meta("product:price:currency", "og:price:currency")
    out["currency"] = _detect_currency(cur_meta, "UAH") if cur_meta else ""

    price_meta = get_meta("product:price:amount", "og:price:amount")
    if price_meta:
        p_val, p_cur = parse_price_and_currency(price_meta, default_currency=out["currency"] or "UAH")
        out["price"] = p_val
        if not out["currency"]:
            out["currency"] = p_cur

    avail_meta = get_meta("product:availability", "og:availability").lower()
    if avail_meta:
        if "out" in avail_meta or "oos" in avail_meta:
            out["in_stock"] = False
        elif "in" in avail_meta or "instock" in avail_meta:
            out["in_stock"] = True

    for prop in ("og:image", "og:image:secure_url", "og:image:url", "twitter:image"):
        for m in soup.find_all("meta", attrs={"property": re.compile(rf"^{re.escape(prop)}$", re.I)}) + soup.find_all(
            "meta", attrs={"name": re.compile(rf"^{re.escape(prop)}$", re.I)}
        ):
            c = str(m.get("content") or "").strip()
            if c and c not in out["images"]:
                out["images"].append(c)

    return out


def _extract_dom_sku(soup: BeautifulSoup) -> str:
    # Semantic itemprop / data attributes / dedicated SKU elements
    for sel in ('[itemprop="sku"]', "[data-sku]", ".product-sku", ".sku", ".vendor-code", ".article", ".product-code"):
        for el in soup.select(sel):
            attr_val = str(el.get("content") or el.get("data-sku") or "").strip()
            if attr_val:
                return attr_val
            txt = _clean_ws(el.get_text(" ", strip=True))
            m = _SKU_TEXT_RE.search(txt)
            if m:
                return m.group(1).strip()
            if txt and len(txt) <= 36 and " " not in txt:
                return txt

    # Fallback regex search in visible text
    body_text = soup.get_text("\n", strip=True)
    m = _SKU_TEXT_RE.search(body_text)
    if m:
        return m.group(1).strip()
    return ""


def _extract_dom_price(soup: BeautifulSoup, default_currency: str = "UAH") -> tuple[float | None, str]:
    # Check microdata itemprop="price" first
    cur_el = soup.select_one('[itemprop="priceCurrency"]')
    if cur_el:
        c_raw = str(cur_el.get("content") or cur_el.get_text(strip=True) or "")
        if c_raw:
            default_currency = _detect_currency(c_raw, default_currency)

    for el in soup.select('[itemprop="price"], .product-price, .price-current, .current-price, .price-value, .price'):
        # Skip old/crossed-out price elements
        classes_str = " ".join(el.get("class") or []).lower()
        if any(old_tok in classes_str for old_tok in ("old", "prev", "strike", "crossed", "discount-old")):
            continue
        if el.find_parent(["del", "s"]):
            continue

        content_attr = str(el.get("content") or "").strip()
        if content_attr:
            val, cur = parse_price_and_currency(content_attr, default_currency=default_currency)
            if val is not None and val > 0:
                return val, cur

        # Clone text excluding nested <del>/<s>/.old-price
        clone = BeautifulSoup(str(el), "lxml")
        for old_sub in clone.select("del, s, .old-price, .price-old"):
            old_sub.decompose()
        txt = _clean_ws(clone.get_text(" ", strip=True))
        val, cur = parse_price_and_currency(txt, default_currency=default_currency)
        if val is not None and val > 0:
            return val, cur

    return None, default_currency


def _extract_dom_breadcrumbs(soup: BeautifulSoup, product_title: str) -> str:
    selectors = (
        'nav[aria-label*="breadcrumb" i]',
        '[itemtype*="BreadcrumbList"]',
        ".breadcrumbs",
        ".breadcrumb",
        "ul.breadcrumb",
        "ol.breadcrumb",
    )
    title_norm = _clean_ws(product_title).lower()

    for sel in selectors:
        container = soup.select_one(sel)
        if not container:
            continue
        items: list[str] = []
        links_or_items = container.select("li, a, [itemprop='name']")
        if links_or_items:
            for node in links_or_items:
                # Avoid duplicating text when <li> wraps <a> wraps <span itemprop="name">
                if node.name == "li" and node.find(["a", "span"]):
                    txt = _clean_ws(node.get_text(" ", strip=True))
                elif node.find_parent("li") and links_or_items and any(x.name == "li" for x in links_or_items):
                    continue
                else:
                    txt = _clean_ws(node.get_text(" ", strip=True))
                txt = txt.strip("/>»›| ")
                if not txt or txt.lower() in _BREADCRUMB_SKIP:
                    continue
                if title_norm and txt.lower() == title_norm:
                    continue
                if txt not in items:
                    items.append(txt)
        else:
            raw_parts = re.split(r"\s*[/»›>]\s*", container.get_text(" ", strip=True))
            for part in raw_parts:
                txt = _clean_ws(part)
                if txt and txt.lower() not in _BREADCRUMB_SKIP and txt.lower() != title_norm:
                    if txt not in items:
                        items.append(txt)

        if items:
            return " > ".join(items)

    return ""


def _extract_dom_description(soup: BeautifulSoup) -> str:
    selectors = (
        '[itemprop="description"]',
        "#description",
        ".product-description",
        ".product-about__description-content",
        ".description-content",
        ".description",
    )
    for sel in selectors:
        el = soup.select_one(sel)
        if not el:
            continue
        clone = BeautifulSoup(str(el), "lxml")
        for bad in clone(["script", "style", "noscript", "svg"]):
            bad.decompose()
        paragraphs: list[str] = []
        blocks = clone.find_all(["p", "li"])
        if blocks:
            for b in blocks:
                t = _clean_ws(b.get_text(" ", strip=True))
                if t:
                    paragraphs.append(f"- {t}" if b.name == "li" else t)
            joined = "\n\n".join(paragraphs).strip()
            if len(joined) >= 20:
                return joined

        plain = _strip_html_fragment(str(clone))
        if len(plain) >= 15:
            return plain

    return ""


def _extract_dom_specs(soup: BeautifulSoup) -> dict[str, str]:
    specs: dict[str, str] = {}

    def add_pair(raw_k: str, raw_v: str) -> None:
        k = _clean_spec_key(raw_k)
        v = _clean_ws(raw_v)
        if not k or not v:
            return
        if len(k) > 90 or len(v) > 300:
            return
        if k.lower() in {"характеристики", "опис", "параметр", "значення"} and v.lower() in {"значення", ""}:
            return
        specs[k] = v

    # 1. Specification <table> rows
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cells = tr.find_all(["th", "td"], recursive=False) or tr.find_all(["th", "td"])
            if len(cells) == 2:
                add_pair(cells[0].get_text(" ", strip=True), cells[1].get_text(" ", strip=True))
            elif len(cells) == 3:
                c0 = _clean_ws(cells[0].get_text(" ", strip=True))
                c1 = _clean_ws(cells[1].get_text(" ", strip=True))
                c2 = _clean_ws(cells[2].get_text(" ", strip=True))
                if c0 and c2 and len(c1) <= 12:
                    add_pair(c0, f"{c2} {c1}".strip() if c1 else c2)

    # 2. Definition lists <dl> (<dt> + <dd>)
    for dl in soup.find_all("dl"):
        dts = dl.find_all("dt")
        dds = dl.find_all("dd")
        if len(dts) == len(dds) and dts:
            for dt, dd in zip(dts, dds):
                add_pair(dt.get_text(" ", strip=True), dd.get_text(" ", strip=True))
        else:
            current_dt: str | None = None
            for child in dl.descendants:
                if isinstance(child, Tag):
                    if child.name == "dt":
                        current_dt = child.get_text(" ", strip=True)
                    elif child.name == "dd" and current_dt:
                        add_pair(current_dt, child.get_text(" ", strip=True))
                        current_dt = None

    # 3. Div/List based .characteristics / .specs containers
    for container in soup.select(".characteristics, .specs, .specifications, .product-specs, .product-features"):
        for row in container.find_all(["li", "div"], recursive=True):
            # Only consider leaf-ish rows with exactly 2 child elements or colon-separated text
            child_tags = [c for c in row.children if isinstance(c, Tag)]
            if len(child_tags) == 2 and not child_tags[0].find(["div", "ul", "table"]):
                add_pair(child_tags[0].get_text(" ", strip=True), child_tags[1].get_text(" ", strip=True))
            elif row.name == "li" and not child_tags:
                txt = _clean_ws(row.get_text(" ", strip=True))
                if ":" in txt:
                    k_part, v_part = txt.split(":", 1)
                    add_pair(k_part, v_part)

    return specs


def _pick_best_srcset(srcset: str) -> str:
    best_url = ""
    best_score = -1
    for entry in srcset.split(","):
        parts = entry.strip().split()
        if not parts:
            continue
        u = parts[0]
        score = 1
        if len(parts) > 1:
            m = re.match(r"^(\d+)(w|x)$", parts[1].lower())
            if m:
                score = int(m.group(1)) * (1000 if m.group(2) == "x" else 1)
        if score >= best_score:
            best_score = score
            best_url = u
    return best_url


def _is_acceptable_gallery_url(resolved_url: str, tag: Tag | None = None) -> bool:
    if not resolved_url:
        return False
    parsed = urlparse(resolved_url)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False

    check_target = (parsed.path + "?" + parsed.query).lower()
    for bad in _BANNED_IMG_TOKENS:
        if bad in check_target:
            return False

    if tag is not None:
        # Check explicit small width/height attributes on <img>
        for dim_attr in ("width", "height"):
            raw_dim = str(tag.get(dim_attr) or "").strip().rstrip("px")
            if raw_dim.isdigit() and int(raw_dim) < 80:
                return False

        meta_text = " ".join(
            [
                " ".join(tag.get("class") or []),
                str(tag.get("id") or ""),
                str(tag.get("alt") or ""),
            ]
        ).lower()
        if any(tok in meta_text for tok in ("logo", "icon", "sprite", "avatar", "favicon", "1x1", "pixel")):
            return False

    return True


def _extract_gallery_images(soup: BeautifulSoup, base_url: str, seed_urls: list[str]) -> list[str]:
    collected: list[str] = []
    seen: set[str] = set()

    def try_add(raw_u: str, tag: Tag | None = None) -> None:
        u = (raw_u or "").strip()
        if not u or u.startswith(("data:", "blob:", "javascript:", "#")):
            return
        resolved = urljoin(base_url, u)
        if resolved in seen:
            return
        if _is_acceptable_gallery_url(resolved, tag=tag):
            seen.add(resolved)
            collected.append(resolved)

    # 1. Seed URLs from JSON-LD and OpenGraph
    for su in seed_urls:
        try_add(su)

    # 2. High-res links inside gallery containers
    for a_tag in soup.select(
        ".gallery a[href], .product-gallery a[href], .product-images a[href], "
        "[data-fancybox][href], .swiper-slide a[href]"
    ):
        href = str(a_tag.get("href") or "")
        if re.search(r"\.(?:jpe?g|png|webp)(?:\?|$)", href, re.I):
            try_add(href, tag=a_tag)

    # 3. Product / page <img> elements (prioritizing gallery containers first, then main content)
    prioritized_imgs = soup.select(
        ".gallery img, .product-gallery img, .product-images img, .product-photo img, "
        "[itemprop='image'], main img, article img, .product img"
    )
    all_imgs = prioritized_imgs + [im for im in soup.find_all("img") if im not in prioritized_imgs]

    for img in all_imgs:
        # Skip images inside header/footer/nav chrome unless explicitly marked itemprop="image"
        if img.get("itemprop") != "image" and img.find_parent(["header", "footer", "nav"]):
            continue

        candidate = ""
        for attr in ("data-zoom-image", "data-large", "data-full", "data-original", "data-src", "data-lazy"):
            val = str(img.get(attr) or "").strip()
            if val and not val.startswith("data:"):
                candidate = val
                break
        if not candidate and img.get("srcset"):
            candidate = _pick_best_srcset(str(img.get("srcset") or ""))
        if not candidate:
            candidate = str(img.get("src") or "").strip()

        if candidate:
            try_add(candidate, tag=img)

    return collected
