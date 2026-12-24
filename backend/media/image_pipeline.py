"""
DWS Cards — Zero-Token Product Media & Image Quality Pipeline
Handles remote/local image ingestion, DuckDuckGo fallback search, URL & dimension filtering,
perceptual 16x16 SHA-256/aHash deduplication, pure white (#FFFFFF) alpha normalization,
and EXIF-stripped JPEG export.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps, ImageStat

from backend.config import MEDIA_TEMP_DIR
from backend.ingestion.donor_scraper import validate_url_ssrf
from backend.models import FieldFillSettings

_BANNED_URL_SUBSTRINGS = (
    "watermark",
    "wm_",
    "/wm/",
    "_wm.",
    "stamped",
    "logo",
    "banner",
    "sprite",
    "avatar",
    "icon",
    "favicon",
    "placeholder",
    ".svg",
    "1x1",
    "pixel",
    "spacer",
    "badge",
    "sticker",
    "promo_label",
)

_IMAGE_HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
}

_MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety cap
_MAX_OUTPUT_SIDE_PX = 1600
_MIN_ASPECT_RATIO = 0.35
_MAX_ASPECT_RATIO = 2.80


@dataclass(slots=True)
class _ImageSignature:
    sha256_hex: str
    ahash_bits: bytes
    mean_rgb: tuple[float, float, float]
    uniform: bool


def _has_banned_substring(source: str, is_remote: bool) -> bool:
    if is_remote:
        parsed = urlparse(source)
        target = f"{parsed.path}?{parsed.query}".lower()
    else:
        target = Path(source).name.lower()
    return any(bad in target for bad in _BANNED_URL_SUBSTRINGS)


def _composite_on_white(img: Image.Image) -> Image.Image:
    """Composite any transparency/palette alpha onto a pure #FFFFFF RGB canvas."""
    has_alpha = (
        img.mode in {"RGBA", "LA", "PA"}
        or ("transparency" in img.info)
    )
    if has_alpha:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    if img.mode != "RGB":
        return img.convert("RGB")
    # Create a clean RGB copy so original EXIF/info metadata dict is never carried over
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    return clean


def _compute_perceptual_signature(rgb_img: Image.Image) -> _ImageSignature:
    """
    Compute a normalized 16x16 grayscale perceptual signature + SHA-256 digest
    capable of catching exact duplicates as well as resized/recompressed copies.
    """
    gray16 = rgb_img.convert("L").resize((16, 16), Image.Resampling.LANCZOS)
    pixels = list(gray16.tobytes())
    min_px = min(pixels)
    max_px = max(pixels)
    mean_px = sum(pixels) / len(pixels)

    stat_rgb = ImageStat.Stat(rgb_img.resize((16, 16), Image.Resampling.LANCZOS))
    mean_rgb = (
        float(stat_rgb.mean[0]),
        float(stat_rgb.mean[1]),
        float(stat_rgb.mean[2]),
    )

    uniform = (max_px - min_px) < 4
    if uniform:
        # For flat uniform colors, hash quantized 16x16 RGB buckets so resized copies match
        # while different solid colors remain distinct.
        rgb16 = rgb_img.resize((16, 16), Image.Resampling.LANCZOS)
        quantized = bytes(b // 8 for b in rgb16.tobytes())
        sha_hex = hashlib.sha256(quantized).hexdigest()
        bits = bytes(256)
    else:
        bits = bytes(1 if p >= mean_px else 0 for p in pixels)
        coarse_color = bytes(min(7, max(0, int(c) // 32)) for c in mean_rgb)
        sha_hex = hashlib.sha256(bits + coarse_color).hexdigest()

    return _ImageSignature(
        sha256_hex=sha_hex,
        ahash_bits=bits,
        mean_rgb=mean_rgb,
        uniform=uniform,
    )


def _is_duplicate_signature(candidate: _ImageSignature, seen: list[_ImageSignature]) -> bool:
    for prev in seen:
        if candidate.sha256_hex == prev.sha256_hex:
            return True
        if not candidate.uniform and not prev.uniform:
            # Fuzzy perceptual check for resized / JPEG-recompressed copies of the same photo
            rgb_close = all(abs(a - b) <= 18.0 for a, b in zip(candidate.mean_rgb, prev.mean_rgb))
            if rgb_close:
                hamming = sum(a != b for a, b in zip(candidate.ahash_bits, prev.ahash_bits))
                if hamming <= 12:  # <= 4.7% bit difference across 256 bits
                    return True
    return False


def _compute_white_bg_score(rgb_img: Image.Image) -> float:
    """Returns 0.0..1.0 fraction of border pixels that are pure studio white (R,G,B >= 240)."""
    try:
        small = rgb_img.resize((64, 64), Image.Resampling.BILINEAR)
        px = small.load()
        white = 0
        total = 0
        for x in range(64):
            for y in (0, 1, 2, 61, 62, 63):
                r, g, b = px[x, y]
                total += 1
                if r >= 240 and g >= 240 and b >= 240:
                    white += 1
        for y in range(3, 61):
            for x in (0, 1, 2, 61, 62, 63):
                r, g, b = px[x, y]
                total += 1
                if r >= 240 and g >= 240 and b >= 240:
                    white += 1
        return (white / float(total)) if total else 0.0
    except Exception:
        return 0.0


def _decode_and_process_image(
    raw_bytes: bytes,
    settings: FieldFillSettings,
    seen_signatures: list[_ImageSignature],
) -> tuple[bytes, float] | None:
    """
    Validate dimensions & aspect ratio, deduplicate perceptually, normalize onto #FFFFFF
    if configured, cap max dimension at 1600px, and encode clean EXIF-stripped JPEG bytes
    along with its studio white-background purity score (0.0..1.0).
    """
    if not raw_bytes or len(raw_bytes) > _MAX_DOWNLOAD_BYTES:
        return None

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            opened.load()
            transposed = ImageOps.exif_transpose(opened)
            width, height = transposed.size

            if width < settings.min_image_width or height < settings.min_image_height:
                return None

            aspect = width / float(height)
            if not (_MIN_ASPECT_RATIO <= aspect <= _MAX_ASPECT_RATIO):
                return None

            # Always compute perceptual signature on white-composited RGB for alpha consistency
            white_rgb = _composite_on_white(transposed)
            sig = _compute_perceptual_signature(white_rgb)
            if _is_duplicate_signature(sig, seen_signatures):
                return None

            white_score = _compute_white_bg_score(white_rgb)

            if settings.white_background_normalize:
                work_img = white_rgb
            else:
                if transposed.mode == "RGB":
                    work_img = Image.new("RGB", transposed.size)
                    work_img.paste(transposed)
                else:
                    work_img = _composite_on_white(transposed)

            max_side = max(work_img.width, work_img.height)
            if max_side > _MAX_OUTPUT_SIDE_PX:
                scale = _MAX_OUTPUT_SIDE_PX / float(max_side)
                new_w = max(1, round(work_img.width * scale))
                new_h = max(1, round(work_img.height * scale))
                work_img = work_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            work_img.save(buf, format="JPEG", quality=92, optimize=True)
            seen_signatures.append(sig)
            return buf.getvalue(), white_score
    except Exception:
        return None


def _build_safe_folder(product_key: str, search_query: str, raw_images: list[str]) -> Path:
    seed = (product_key or search_query or "|".join(raw_images[:3]) or "item").strip()
    slug = re.sub(r"[^\w\-]+", "_", product_key or search_query or "product", flags=re.UNICODE).strip("_")
    if not slug:
        slug = "product"
    slug = slug[:40]
    digest = hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:8]
    folder = MEDIA_TEMP_DIR / f"{slug}_{digest}"
    folder.mkdir(parents=True, exist_ok=True)
    # Clean stale img_*.jpg files if re-running for the exact same product key
    for old_file in folder.glob("img_*.jpg"):
        try:
            old_file.unlink()
        except OSError:
            pass
    return folder


async def _fetch_remote_image_bytes(
    client: httpx.AsyncClient,
    url: str,
    allow_local_for_tests: bool,
) -> bytes | None:
    try:
        await validate_url_ssrf(url, allow_local_for_tests=allow_local_for_tests)
        parsed_u = urlparse(url)
        ref_origin = f"{parsed_u.scheme}://{parsed_u.netloc}/" if parsed_u.scheme and parsed_u.netloc else ""
        req_headers = {"Referer": ref_origin} if ref_origin else {}
        resp = await client.get(url, headers=req_headers)
        if resp.status_code != 200 and req_headers:
            # Retry once without Referer for CDNs that dislike self-referer
            resp = await client.get(url)
        if resp.status_code != 200:
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if "svg" in ctype or "text/html" in ctype:
            return None
        content = resp.content
        if not content or len(content) > _MAX_DOWNLOAD_BYTES:
            return None
        return content
    except Exception:
        return None


_BANNED_SEARCH_DOMAINS = (
    "microsoft.com",
    "office.com",
    "live.com",
    "azure.com",
    "msn.com",
    "istockphoto.com",
    "shutterstock.com",
    "dreamstime.com",
    "depositphotos.com",
    "123rf.com",
    "vecteezy.com",
    "freepik.com",
    "alamy.com",
    "gettyimages.com",
    "bigstockphoto.com",
    "canstockphoto.com",
    "pond5.com",
    "stock.adobe.com",
    "megapixl.com",
    "colourbox.com",
    "yayimages.com",
    "agefotostock.com",
    "olxcdn.com",
    "olx.ua",
    "shafa.ua",
    "ria.com",
    "avito.ru",
    "kufar.by",
    "wikipedia.org",
    "wikimedia.org",
    "youtube.com",
    "youtu.be",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "pinterest.com",
    "linkedin.com",
    "reddit.com",
    "quora.com",
)

_SEARCH_STOPWORDS = {
    "для", "під", "под", "без", "при", "про", "або", "или", "та", "також",
    "товар", "товари", "купити", "купить", "ціна", "цена", "україна", "украина",
    "білий", "белый", "фон", "фото", "the", "and", "for", "with", "buy", "price",
}


def _extract_query_tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-zа-яіїєґё0-9]{2,}", (text or "").lower())
    out: list[str] = []
    for idx, tok in enumerate(raw):
        if tok in _SEARCH_STOPWORDS:
            continue
        # Keep 1-2 digit generation numbers right after a Latin brand/model token (e.g. 'iphone 18', 'xiaomi 18', 'pixel 9')!
        if tok.isdigit() and len(tok) <= 2:
            prev_tok = raw[idx - 1] if idx > 0 else ""
            if not (prev_tok and re.fullmatch(r"[a-z]{2,}", prev_tok)):
                continue
        if tok not in out:
            out.append(tok)
    return out


def _is_banned_domain(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return True
    if host.endswith((".ru", ".by", ".su")):
        return True
    return any(bad in host for bad in _BANNED_SEARCH_DOMAINS)


def _relevance_score(query_tokens: list[str], candidate_blob: str) -> int:
    if not query_tokens:
        return 1
    low = (candidate_blob or "").lower()
    # Reject obvious software/unrelated traps when query isn't software
    if any(w in low for w in ("microsoft 365", "office 365", "enterprise e3", "sharepoint", "onedrive", "powerpoint")):
        if not any(t in ("microsoft", "office", "windows", "excel", "word") for t in query_tokens):
            return -100
    hits = 0
    alpha_hits = 0
    for tok in query_tokens:
        stem = tok[:5] if len(tok) >= 6 else tok
        if tok in low or (len(stem) >= 4 and stem in low):
            hits += 1
            if any(ch.isalpha() for ch in tok):
                alpha_hits += 1
    # Require at least one alphabetic product word match if query has alphabetic words
    has_alpha_query = any(any(ch.isalpha() for ch in t) for t in query_tokens)
    if has_alpha_query and alpha_hits == 0:
        return 0
    return hits


_VARIANT_QUALIFIERS = {
    "lite", "pro", "max", "plus", "ultra", "mini", "air", "se", "fe", "neo",
    "standard", "premium", "uv", "maglev", "magnetic", "stickerless", "smart",
    "wireless", "wired", "bluetooth", "5g", "4g", "lte", "nfc",
}

_CONFLICTING_QUALIFIER_PAIRS = (
    ({"lite", "mini"}, {"pro", "max", "ultra", "plus"}),
    ({"pro"}, {"lite", "mini"}),
    ({"max", "ultra"}, {"lite", "mini"}),
)


def _extract_model_tokens(text: str, sku: str = "") -> tuple[list[str], list[str]]:
    """
    Splits product query into:
      - `model_tokens`: high-precision model/article codes & variant qualifiers (e.g. '356m', 'lite', '20000mah', 'airpods', 'pro')
      - `general_tokens`: ordinary descriptive words
    """
    blob = f"{text} {sku}".strip().lower()
    raw = re.findall(r"[a-zа-яіїєґё0-9]+(?:-[a-z0-9]+)?", blob)
    model_tokens: list[str] = []
    general_tokens: list[str] = []
    for tok in raw:
        if len(tok) < 2 or tok in _SEARCH_STOPWORDS:
            continue
        is_alnum_code = bool(re.search(r"[a-z]", tok) and re.search(r"\d", tok))
        is_long_num = tok.isdigit() and len(tok) >= 3
        is_qualifier = tok in _VARIANT_QUALIFIERS
        is_latin_brand_or_model = bool(re.fullmatch(r"[a-z]{2,}", tok)) and tok not in _SEARCH_STOPWORDS
        if is_alnum_code or is_long_num or is_qualifier or is_latin_brand_or_model:
            if tok not in model_tokens:
                model_tokens.append(tok)
        else:
            if tok not in general_tokens:
                general_tokens.append(tok)
    if sku:
        sku_clean = sku.strip().lower()
        if len(sku_clean) >= 3 and sku_clean not in model_tokens:
            model_tokens.insert(0, sku_clean)
    return model_tokens, general_tokens


_GENERIC_LATIN_WORDS = {
    "pro", "max", "plus", "ultra", "mini", "air", "lite", "new", "white", "black",
    "silver", "gold", "blue", "red", "green", "pink", "gray", "grey", "orange",
    "beige", "purple", "yellow", "brown", "titanium", "cosmic", "midnight", "starlight",
    "gb", "tb", "mb", "mah", "usb", "nfc", "qr", "led", "rgb", "hd", "fhd", "uhd",
    "smart", "auto", "home", "studio", "stand", "photo", "case", "cover", "glass",
    "cable", "charger", "edition", "limited", "original", "official", "type", "set",
}


def _extract_brand_and_gen_anchors(query: str) -> tuple[list[str], list[tuple[str, str]]]:
    """
    Extracts primary brand/model Latin anchors (e.g. 'xiaomi', 'iphone', 'apple', 'samsung', 'dyson')
    and brand+generation pairs (e.g. ('xiaomi', '18'), ('iphone', '18'), ('galaxy', '25')).
    """
    raw = re.findall(r"[a-zа-яіїєґё0-9]+", (query or "").lower())
    anchors: list[str] = []
    gen_pairs: list[tuple[str, str]] = []
    for i, tok in enumerate(raw):
        if re.fullmatch(r"[a-z]{3,}", tok) and tok not in _GENERIC_LATIN_WORDS and tok not in _SEARCH_STOPWORDS:
            if tok not in anchors:
                anchors.append(tok)
            if i + 1 < len(raw) and re.fullmatch(r"\d{1,2}[a-z]?", raw[i + 1]):
                gen_pairs.append((tok, raw[i + 1]))
    return anchors, gen_pairs


def score_exact_product_match(
    query: str,
    candidate_text: str,
    sku: str = "",
    candidate_title: str = "",
) -> int:
    """
    Strict brand + model + SKU identity scorer:
      - NEVER awards free SKU points from a fabricated URL if the candidate title is a different product!
      - HARD BRAND/CORE-NOUN GATE: if query specifies a brand/model (e.g. 'xiaomi', 'iphone', 'apple'),
        and the candidate title contains NONE of those brand/model anchors -> INSTANTLY returns -100!
      - Penalizes conflicting model generation numbers (e.g. iPhone 18 vs iPhone 15, Xiaomi 18 vs Xiaomi 14)
        and accessory traps (e.g. 'чохол' / 'скло' / 'кабель' when query asks for a phone!).
    """
    # Strip raw URLs when checking title identity so fabricated Rozetka /p<sku>/ URLs NEVER fake a match!
    title_only = (candidate_title or re.sub(r"https?://\S+", " ", candidate_text or "")).strip().lower()
    low = (candidate_text or "").lower()

    q_tokens = _extract_query_tokens(query)
    base_rel = _relevance_score(q_tokens, title_only)
    if base_rel <= 0:
        return -100

    # HARD BRAND/MODEL ANCHOR GATE: if user asked for Xiaomi / iPhone / Dyson / Tefal etc.,
    # the donor's ACTUAL TITLE MUST contain at least one primary brand/model anchor!
    brand_anchors, gen_pairs = _extract_brand_and_gen_anchors(query)
    if brand_anchors:
        matched_anchors = [
            a for a in brand_anchors
            if re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", title_only)
        ]
        if not matched_anchors:
            return -100

    # HARD ACCESSORY-VS-DEVICE GATE: if user asked for a phone/laptop/tablet, reject cases/glass/cables!
    q_low_full = f"{query} {sku}".lower()
    is_phone_query = bool(re.search(r"(смартфон|мобільн\w*\s+телефон|iphone|xiaomi|samsung\s+galaxy|redmi|poco|pixel)", q_low_full))
    asks_accessory = bool(re.search(r"(чохол|чехол|скло|стекло|плівк|пленк|кабел|зарядк|адаптер|тримач|держател|ремінець|накладк|бампер|кейс|case|cover|glass)", q_low_full))
    if is_phone_query and not asks_accessory:
        if re.search(r"(чохол|чехол|захисн\w*\s+скл|защитн\w*\s+стекл|плівк|пленк|накладк|бампер|тримач|держател|кабел|шнур|адаптер|блок\s+живлен|\bcase\b|\bcover\b|\bglass\b|фон\s+з\s+тримач|photo\s+studio|background)", title_only):
            return -100

    # HARD GENERATION NUMBER CHECK (e.g. 'xiaomi 18' vs 'xiaomi 14', 'iphone 18' vs 'iphone 15')
    gen_score_delta = 0
    for b_tok, g_num in gen_pairs:
        if re.search(rf"(?<![a-z]){re.escape(b_tok)}\s+{re.escape(g_num)}(?![a-z0-9])", title_only):
            gen_score_delta += 18
        else:
            # Check if candidate has the same brand followed by a DIFFERENT generation number!
            m_other_gen = re.search(rf"(?<![a-z]){re.escape(b_tok)}\s+(\d{{1,2}}[a-z]?)(?![a-z0-9])", title_only)
            if m_other_gen and m_other_gen.group(1) != g_num:
                return -80
            gen_score_delta -= 18

    # STRICT SKU/ARTICLE GUARD: when user explicitly provides a SKU/article (>=3 chars),
    # check against candidate_text (title + scraped sku), NEVER rewarding fabricated URL alone!
    sku_clean = (sku or "").strip().lower()
    sku_bonus = 0
    if len(sku_clean) >= 3:
        sku_norm = re.sub(r"[\s\-_/]+", "", sku_clean)
        cand_norm = re.sub(r"[\s\-_/]+", "", low)
        title_norm = re.sub(r"[\s\-_/]+", "", title_only)
        if sku_norm and sku_norm not in cand_norm:
            return -50
        if sku_norm and sku_norm in title_norm:
            sku_bonus = 30
        elif sku_norm and sku_norm in cand_norm:
            sku_bonus = 12

    # Normalize spaced capacity/RAM tokens so "256 GB" matches "256GB" identically!
    def _norm_caps(s: str) -> str:
        return re.sub(r"\b(\d{1,5})\s+(gb|tb|mb|mah|гб|тб|мб|маг|w|вт|mm|мм|cm|см)\b", r"\1\2", s, flags=re.I)

    title_only_norm = _norm_caps(title_only)
    query_norm = _norm_caps(query)
    model_tokens, general_tokens = _extract_model_tokens(query_norm, "")
    score = sku_bonus + gen_score_delta

    # Reward exact MPN / manufacturer model code (e.g. MJXP4AF/A, 2611FPNFAG, KO2608) strongly!
    for mpn_m in re.finditer(r"\b([A-Za-z0-9]{4,}(?:/[A-Za-z0-9]{1,4}|-[A-Za-z0-9]{2,}))\b|\b((?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9]{6,})\b", query):
        mpn_tok = (mpn_m.group(1) or mpn_m.group(2) or "").lower()
        if not mpn_tok or re.fullmatch(r"\d+(?:gb|tb|mb|mah)", mpn_tok):
            continue
        if mpn_tok in title_only:
            score += 32
        elif mpn_tok.split("/")[0] in title_only:
            score += 14

    for mt in model_tokens:
        # Strict word-boundary check for alphanumeric model codes so 'mg356' does NOT falsely match '356m'!
        if re.search(rf"(?<![a-z0-9]){re.escape(mt)}(?![a-z0-9])", title_only_norm):
            score += 14
        elif len(mt) >= 4 and mt in title_only_norm:
            score += 6
        else:
            # Missing an explicit alphanumeric model code (e.g. '356m' or '20000mah') is a strong penalty!
            if re.search(r"[a-z]", mt) and re.search(r"\d", mt):
                score -= 14
            elif mt in _VARIANT_QUALIFIERS:
                score -= 8

    for gt in general_tokens:
        stem = gt[:5] if len(gt) >= 6 else gt
        if gt in title_only_norm or (len(stem) >= 4 and stem in title_only_norm):
            score += 2

    # Penalize conflicting capacity/size numbers (e.g. 10000mAh when query asks for 20000mAh, or 128GB vs 256GB)
    q_caps = set(re.findall(r"\b(\d{2,5}(?:mah|gb|tb|w|вт|гб|мг))\b", _norm_caps(f"{query} {sku}".lower())))
    c_caps = set(re.findall(r"\b(\d{2,5}(?:mah|gb|tb|w|вт|гб|мг))\b", title_only_norm))
    if q_caps and c_caps and not (q_caps & c_caps):
        score -= 25

    # Penalize conflicting variant qualifiers (e.g. candidate says 'pro'/'max' when query says 'lite')
    q_set = set(model_tokens)
    for grp_a, grp_b in _CONFLICTING_QUALIFIER_PAIRS:
        if q_set & grp_a:
            for conflict_word in grp_b:
                if conflict_word not in q_set and re.search(rf"(?<![a-z]){conflict_word}(?![a-z])", title_only_norm):
                    score -= 16

    # Penalize conflicting color variants (e.g. 'Burgundy' when query asks for 'Silver', 'White' when 'Black')
    _COLOR_GROUPS = (
        ("black", "чорн", "черн", "midnight", "obsidian", "graphite", "графіт"),
        ("white", "біл", "бел", "starlight", "pearl"),
        ("red", "червон", "красн"),
        ("burgundy", "бордов", "вишнев", "wine", "maroon"),
        ("orange", "помаранчев", "оранжев", "coral", "корал", "cosmic orange"),
        ("blue", "синій", "синя", "сине", "синий", "голуб", "блакит", "ultramarine", "navy", "teal"),
        ("green", "зелен", "sage", "mint", "м'ят", "оливк"),
        ("pink", "рожев", "розов", "rose"),
        ("yellow", "жовт", "желт"),
        ("purple", "фіолет", "фиолет", "lilac", "бузк", "lavender"),
        ("beige", "беж", "sand", "desert"),
        ("brown", "коричнев", "coffee", "кавов", "bronze"),
        ("silver", "срібл", "серебр", "natural titanium"),
        ("gold", "золот"),
    )
    q_color_idxs = {i for i, grp in enumerate(_COLOR_GROUPS) if any(w in q_low_full for w in grp)}
    if q_color_idxs:
        c_color_idxs = {i for i, grp in enumerate(_COLOR_GROUPS) if any(w in title_only for w in grp)}
        if c_color_idxs and not (q_color_idxs & c_color_idxs):
            score -= 26

    # Penalize replica/copy/used/markdown/defective listings unless the user explicitly searched for them
    if re.search(r"(уцінк|уценк|дефект|неробоч|на\s+запчаст|\bб/?[ув]\b|вживан|пошкоджен|\(\s*rep\s*\)|репліка|реплика)", title_only, re.I):
        if not re.search(r"(уцінк|уценк|б/?[ув]|вживан|used|rep|репліка|реплика)", q_low_full, re.I):
            score -= 22

    return score


async def _search_prom_direct(query: str, sku: str = "", max_urls: int = 5) -> list[str]:
    """Direct live search on Prom.ua extracting BOTH product URL AND real title for exact model scoring."""
    from bs4 import BeautifulSoup

    base_q = f"{sku} {query}".strip() if sku and sku.lower() not in query.lower() else query.strip()
    if not base_q:
        return []
    # When explicit SKU is provided, try exact SKU query first on Prom.ua if combined query yields nothing
    prom_queries = [base_q]
    if sku and len(sku.strip()) >= 3 and sku.strip().lower() != base_q.lower():
        prom_queries.append(sku.strip())
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(10.0),
            headers=_IMAGE_HTTP_HEADERS,
        ) as client:
            seen: set[str] = set()
            candidates: list[tuple[int, int, str]] = []
            idx = 0
            for pq in prom_queries:
                resp = await client.get("https://prom.ua/ua/search", params={"search_term": pq})
                if resp.status_code != 200 or not resp.text:
                    continue
                soup = BeautifulSoup(resp.text, "lxml")
                anchors = soup.select('a[data-qaid="product_link"]') or soup.find_all("a", href=True)
                for a in anchors:
                    href = str(a.get("href") or "").strip()
                    m = re.search(r"((?:https://prom\.ua)?/(?:ua/)?[pm]-?\d+-[a-z0-9\-]+\.html(?:\?[^\s\"']*)?)", href, re.I)
                    if not m:
                        continue
                    u = m.group(1)
                    if u.startswith("/"):
                        u = f"https://prom.ua{u}"
                    base_u = u.split("?", 1)[0]
                    if base_u in seen:
                        continue
                    title_txt = (a.get("title") or a.get_text(" ", strip=True) or "").strip()
                    if len(title_txt) < 4:
                        title_txt = re.sub(r"^[pm]-?\d+-|\.html$", "", base_u.rsplit("/", 1)[-1]).replace("-", " ")
                    seen.add(base_u)
                    sc = score_exact_product_match(query, f"{title_txt} {base_u}", sku=sku, candidate_title=title_txt)
                    if sc >= 8:
                        candidates.append((sc, -idx, u))
                    idx += 1
                if candidates:
                    break
            candidates.sort(reverse=True)
            return [u for _, _, u in candidates[:max_urls]]
    except Exception:
        return []


def _search_product_donor_urls_sync(
    query: str,
    sku: str = "",
    research_source: str = "auto",
    max_urls: int = 6,
) -> list[str]:
    from ddgs import DDGS

    base_q = f"{query} {sku}".strip() if sku and sku.lower() not in query.lower() else query.strip()
    if not base_q:
        return []
    q_tokens = _extract_query_tokens(base_q)
    src = (research_source or "auto").lower().strip()

    # Single DDG text call to avoid rate-limiting on shared cloud IPs!
    if src == "rozetka":
        sq = f"site:rozetka.com.ua {base_q}"
    elif src == "prom":
        sq = f"site:prom.ua {base_q}"
    else:
        sq = f"{base_q} купити ціна"

    scored: list[tuple[int, str]] = []
    seen_urls: set[str] = set()
    seen_product_keys: set[str] = set()

    try:
        with DDGS() as ddgs_client:
            hits = ddgs_client.text(sq, region="ua-uk", max_results=10) or []
            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                u = str(hit.get("href") or hit.get("url") or "").strip()
                if not u.startswith(("http://", "https://")) or u in seen_urls:
                    continue
                if _is_banned_domain(u):
                    continue
                if re.search(r"/(search|catalog|c\d+)/?(\?.*)?$", u, re.I):
                    continue
                norm_key = re.sub(r"https?://(?:www\.)?", "", u.lower()).replace("/ua/", "/").rstrip("/")
                if norm_key in seen_product_keys:
                    continue
                title = str(hit.get("title") or "")
                body = str(hit.get("body") or "")
                sc = _relevance_score(q_tokens, f"{title} {u} {body[:160]}")
                if sc <= 0:
                    continue
                u_low = u.lower()
                if "prom.ua" in u_low and "/p" in u_low:
                    sc += 5
                elif "rozetka.com.ua" in u_low and "/p" in u_low:
                    sc += 3 if src == "rozetka" else 1
                elif any(u_low.endswith(ext) or f".{ext}/" in u_low for ext in ("com.ua", "ua", "in.ua", "kiev.ua")):
                    sc += 2
                seen_urls.add(u)
                seen_product_keys.add(norm_key)
                scored.append((sc, u))
    except Exception:
        pass

    scored.sort(key=lambda pair: pair[0], reverse=True)
    diverse: list[str] = []
    host_counts: dict[str, int] = {}
    for _, u in scored:
        host = (urlparse(u).hostname or "").lower().replace("www.", "")
        if host_counts.get(host, 0) >= 2:
            continue
        host_counts[host] = host_counts.get(host, 0) + 1
        diverse.append(u)
        if len(diverse) >= max_urls:
            break
    return diverse


async def search_product_donor_urls(
    query: str,
    sku: str = "",
    research_source: str = "auto",
    max_urls: int = 6,
) -> list[str]:
    async def _run_search(active_sku: str) -> list[str]:
        src = (research_source or "auto").lower().strip()
        found: list[str] = []
        # Direct Rozetka product URL probe when user provided a numeric Rozetka code (6-11 digits, e.g. 563307897)
        sku_digits = re.sub(r"\D+", "", active_sku or "")
        if src in ("rozetka", "auto") and 6 <= len(sku_digits) <= 11 and sku_digits == (active_sku or "").strip():
            found.append(f"https://rozetka.com.ua/ua/{sku_digits}/p{sku_digits}/")
        if src in ("prom", "auto"):
            for u in await _search_prom_direct(query, active_sku, max_urls=min(4, max_urls)):
                if u not in found:
                    found.append(u)
        if len(found) < max_urls and src != "prom":
            try:
                ddg_urls = await asyncio.to_thread(
                    _search_product_donor_urls_sync,
                    query,
                    active_sku,
                    src,
                    max_urls,
                )
                for u in ddg_urls:
                    if u not in found:
                        found.append(u)
            except Exception:
                pass
        if not found and src != "prom":
            found.extend(await _search_prom_direct(query, active_sku, max_urls=min(4, max_urls)))
        return found[:max_urls]

    # Pass 1: Strict exact SKU match (if SKU provided)
    out = await _run_search(sku)
    # Pass 2: If exact SKU yielded 0 results OR ONLY a speculative Rozetka probe URL (no Prom/Web hits),
    # ALSO search by exact product title + MPN without the store SKU so we find real Prom/Web pages!
    only_speculative_rozetka = bool(out) and all("rozetka.com.ua/ua/" in u for u in out) and len(out) <= 1
    if (not out or only_speculative_rozetka) and sku and len(sku.strip()) >= 3:
        extra = await _run_search("")
        for u in extra:
            if u not in out:
                out.append(u)
    return out[:max_urls]


def _search_ddgs_sync(query: str, max_results: int, research_source: str = "auto") -> list[str]:
    from ddgs import DDGS

    clean_q = (query or "").strip()
    if not clean_q:
        return []
    q_tokens = _extract_query_tokens(clean_q)
    src = (research_source or "auto").lower().strip()
    search_q = clean_q
    if src == "rozetka":
        search_q = f"{clean_q} rozetka"
    elif src == "prom":
        search_q = f"{clean_q} prom"

    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    with DDGS() as ddgs_client:
        hits = ddgs_client.images(search_q, region="ua-uk", max_results=max(12, max_results * 2)) or []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            u = str(hit.get("image") or hit.get("url") or "").strip()
            src_url = str(hit.get("url") or "").strip()
            title = str(hit.get("title") or "").strip()
            if not u.startswith(("http://", "https://")) or u in seen:
                continue
            if _is_banned_domain(u) or (src_url and _is_banned_domain(src_url)):
                continue
            sc = score_exact_product_match(clean_q, f"{title} {u} {src_url}", sku="", candidate_title=title or u)
            if sc <= 0:
                continue
            if any(dom in (u + " " + src_url).lower() for dom in ("rozetka.com.ua", "prom.ua", "content.rozetka", "images.prom.ua")):
                sc += 3
            seen.add(u)
            scored.append((sc, u))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [u for _, u in scored[:max_results]]


async def prepare_product_images(
    raw_images: list[str],
    search_query: str,
    settings: FieldFillSettings,
    product_key: str = "",
    allow_local_for_tests: bool = False,
    search_enabled: bool = True,
    vision_auditor: Callable[[str, list[bytes]], Awaitable[list[dict[str, Any]] | None]] | None = None,
    product_title: str = "",
) -> tuple[list[str], list[str]]:
    """
    Prepare validated, deduplicated, watermark-free, product-matched studio photos.
    Uses optional `vision_auditor` (Gemini 3.8 Flash Vision) to HARD-REJECT any watermarked,
    store-logo-stamped, or wrong-product photo!
    Returns (local_file_paths, remote_image_urls).
    """
    if settings.max_photos <= 0 or not settings.fill_photos:
        return [], []

    target_folder = _build_safe_folder(product_key, search_query, raw_images)
    local_file_paths: list[str] = []
    remote_image_urls: list[str] = []
    seen_signatures: list[_ImageSignature] = []
    tried_sources: set[str] = set()

    async def _on_request(request: httpx.Request) -> None:
        if not allow_local_for_tests:
            await validate_url_ssrf(str(request.url), allow_local_for_tests=False)

    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=httpx.Timeout(10.0),
        headers=_IMAGE_HTTP_HEADERS,
        event_hooks={"request": [_on_request]},
    ) as client:

        # Collect decoded candidates with studio white-bg score so pure-white studio photos ALWAYS go first!
        # Each tuple: (is_pure_white: bool, white_score: float, orig_idx: int, jpeg_bytes: bytes, is_remote: bool, src: str)
        collected: list[tuple[bool, float, int, bytes, bool, str]] = []
        max_pool = max(settings.max_photos + 4, 8)

        async def _try_candidate(candidate: str) -> None:
            if len(collected) >= max_pool:
                return
            src = (candidate or "").strip()
            if not src or src in tried_sources:
                return
            tried_sources.add(src)

            is_remote = src.lower().startswith(("http://", "https://"))
            if is_remote:
                if _has_banned_substring(src, is_remote=True):
                    return
                raw_bytes = await _fetch_remote_image_bytes(client, src, allow_local_for_tests=allow_local_for_tests)
            else:
                if src.lower().startswith(("data:", "blob:", "ftp://", "file://", "javascript:")):
                    return
                try:
                    local_path = Path(src)
                    if not local_path.is_file():
                        return
                except OSError:
                    return
                if _has_banned_substring(src, is_remote=False):
                    return
                try:
                    raw_bytes = await asyncio.to_thread(local_path.read_bytes)
                except OSError:
                    return

            if not raw_bytes:
                return

            decoded = await asyncio.to_thread(
                _decode_and_process_image,
                raw_bytes,
                settings,
                seen_signatures,
            )
            if not decoded:
                return
            jpeg_bytes, w_score = decoded
            collected.append((w_score >= 0.78, w_score, len(collected), jpeg_bytes, is_remote, src))

        # Priority 1: Provided raw_images (remote URLs or existing local files)
        for item in raw_images or []:
            if len(collected) >= max_pool:
                break
            await _try_candidate(item)

        # Priority 2: DuckDuckGo Images fallback ONLY if fewer than min(3, max_photos) real photos downloaded!
        # (Never run loose DDG search when the exact product page already gave >=3 real photos!)
        min_desired = min(3, settings.max_photos)
        clean_query = (search_query or "").strip()
        if (
            len(collected) < min_desired
            and settings.auto_search_photos_if_missing
            and search_enabled
            and clean_query
        ):
            try:
                ddg_urls = await asyncio.to_thread(
                    _search_ddgs_sync,
                    clean_query,
                    settings.max_photos + 6,
                    getattr(settings, "research_source", "auto"),
                )
            except Exception:
                ddg_urls = []

            for ddg_url in ddg_urls:
                if len(collected) >= max_pool:
                    break
                await _try_candidate(ddg_url)

            # Simplified fallback query if full title + MPN code yielded too few photos
            if len(collected) < min_desired:
                simplified = re.sub(
                    r"^(?:мобільний\s+телефон|смартфон|ноутбук|планшет|телевізор|навушники|пилосос|холодильник)\s+",
                    "",
                    clean_query,
                    flags=re.IGNORECASE,
                )
                simplified = re.sub(r"\([^)]{3,30}\)", " ", simplified)
                simplified = re.sub(r"\b[A-Z0-9]{4,}[-/][A-Z0-9]{1,}\b", " ", simplified)
                simplified = re.sub(r"\b\d{6,12}\b", " ", simplified)
                simplified = re.sub(r"\s+", " ", simplified).strip()
                if simplified and simplified.lower() != clean_query.lower() and len(simplified) >= 4:
                    try:
                        ddg_urls_2 = await asyncio.to_thread(
                            _search_ddgs_sync,
                            simplified,
                            settings.max_photos + 6,
                            getattr(settings, "research_source", "auto"),
                        )
                    except Exception:
                        ddg_urls_2 = []
                    for ddg_url in ddg_urls_2:
                        if len(collected) >= max_pool:
                            break
                        await _try_candidate(ddg_url)

        # Layer 3 — ZERO-TOLERANCE VISION WATERMARK & WRONG-PRODUCT AUDIT!
        # Inspects downloaded candidates in ONE fast Gemini Vision call:
        #   - ANY photo with watermark / store logo / promo badge -> HARD REJECTED!
        #   - ANY photo showing a different product (cats, studio backdrop, case, wrong model) -> HARD REJECTED!
        #   - If too few clean photos survive, fetches fresh studio white-bg photos & audits those too!
        audit_label = (product_title or clean_query or "").strip()

        async def _run_vision_filter(
            items: list[tuple[bool, float, int, bytes, bool, str]],
        ) -> list[tuple[bool, float, int, bytes, bool, str]]:
            if not items or vision_auditor is None or not audit_label:
                return items
            try:
                verdicts = await vision_auditor(audit_label, [c[3] for c in items])
            except Exception:
                return items
            if not verdicts or not isinstance(verdicts, list):
                return items
            by_idx = {
                int(v["index"]): v
                for v in verdicts
                if isinstance(v, dict) and str(v.get("index", "")).isdigit()
            }
            clean_out: list[tuple[bool, float, int, bytes, bool, str]] = []
            for idx_i, tup in enumerate(items):
                v = by_idx.get(idx_i)
                if not v:
                    continue
                if bool(v.get("has_watermark")):
                    continue  # ZERO TOLERANCE for watermarks/logos/stamps!
                if v.get("matches_product") is False:
                    continue  # ZERO TOLERANCE for wrong product photos!
                is_clean_white = bool(v.get("clean_white_bg")) or tup[0]
                boosted_w = max(tup[1], 0.92) if bool(v.get("clean_white_bg")) else tup[1]
                clean_out.append((is_clean_white, boosted_w, tup[2], tup[3], tup[4], tup[5]))
            return clean_out

        verified = await _run_vision_filter(collected)

        # Automatic clean studio-white retry if watermark/relevance filter rejected candidates
        if (
            vision_auditor is not None
            and len(verified) < min_desired
            and settings.auto_search_photos_if_missing
            and search_enabled
            and audit_label
        ):
            retry_q = re.sub(
                r"^(?:мобільний\s+телефон|смартфон|ноутбук|планшет|телевізор|навушники)\s+",
                "",
                audit_label,
                flags=re.IGNORECASE,
            )
            retry_q = re.sub(r"\([^)]{3,30}\)", " ", retry_q)
            retry_q = re.sub(r"\b[A-Z0-9]{4,}[-/][A-Z0-9]{1,}\b", " ", retry_q)
            retry_q = re.sub(r"\b\d{6,12}\b", " ", retry_q)
            retry_q = re.sub(r"\s+", " ", retry_q).strip()
            if retry_q:
                try:
                    studio_urls = await asyncio.to_thread(
                        _search_ddgs_sync,
                        f"{retry_q} official product photo white background",
                        settings.max_photos + 8,
                        "web",
                    )
                except Exception:
                    studio_urls = []
                extra_pool: list[tuple[bool, float, int, bytes, bool, str]] = []
                orig_collected = collected
                collected = extra_pool
                for su in studio_urls:
                    if len(extra_pool) >= max(6, settings.max_photos + 2):
                        break
                    await _try_candidate(su)
                collected = orig_collected
                if extra_pool:
                    verified_extra = await _run_vision_filter(extra_pool)
                    verified.extend(verified_extra)

        # Rank: pure studio white background FIRST, then higher white_score, preserving original order for ties
        verified.sort(key=lambda c: (0 if c[0] else 1, -round(c[1], 1), c[2]))
        for idx, (_is_w, _wscore, _oidx, jpeg_bytes, is_remote, src) in enumerate(verified[: settings.max_photos], start=1):
            out_file = target_folder / f"img_{idx:02d}.jpg"
            await asyncio.to_thread(out_file.write_bytes, jpeg_bytes)
            local_file_paths.append(str(out_file.resolve()))
            if is_remote:
                remote_image_urls.append(src)

    return local_file_paths, remote_image_urls
