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
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps, ImageStat

from backend.config import MEDIA_TEMP_DIR
from backend.ingestion.donor_scraper import validate_url_ssrf
from backend.models import FieldFillSettings

_BANNED_URL_SUBSTRINGS = (
    "watermark",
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


def _decode_and_process_image(
    raw_bytes: bytes,
    settings: FieldFillSettings,
    seen_signatures: list[_ImageSignature],
) -> bytes | None:
    """
    Validate dimensions & aspect ratio, deduplicate perceptually, normalize onto #FFFFFF
    if configured, cap max dimension at 1600px, and encode clean EXIF-stripped JPEG bytes.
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
            return buf.getvalue()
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


def _search_ddgs_sync(query: str, max_results: int) -> list[str]:
    from ddgs import DDGS

    urls: list[str] = []
    with DDGS() as ddgs_client:
        hits = ddgs_client.images(f"{query} білий фон товар", max_results=max_results)
        for hit in hits or []:
            if isinstance(hit, dict):
                u = str(hit.get("image") or hit.get("url") or "").strip()
                if u.startswith(("http://", "https://")) and u not in urls:
                    urls.append(u)
    return urls


async def prepare_product_images(
    raw_images: list[str],
    search_query: str,
    settings: FieldFillSettings,
    product_key: str = "",
    allow_local_for_tests: bool = False,
    search_enabled: bool = True,
) -> tuple[list[str], list[str]]:
    """
    Prepare validated, deduplicated, normalized product photos.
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

        async def _try_candidate(candidate: str) -> None:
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

            jpeg_bytes = await asyncio.to_thread(
                _decode_and_process_image,
                raw_bytes,
                settings,
                seen_signatures,
            )
            if not jpeg_bytes:
                return

            img_index = len(local_file_paths) + 1
            out_file = target_folder / f"img_{img_index:02d}.jpg"
            await asyncio.to_thread(out_file.write_bytes, jpeg_bytes)
            local_file_paths.append(str(out_file.resolve()))
            if is_remote:
                remote_image_urls.append(src)

        # Priority 1: Provided raw_images (remote URLs or existing local files)
        for item in raw_images or []:
            if len(local_file_paths) >= settings.max_photos:
                break
            await _try_candidate(item)

        # Priority 2: DuckDuckGo Images fallback if fewer than min(2, settings.max_photos)
        min_desired = min(2, settings.max_photos)
        clean_query = (search_query or "").strip()
        if (
            len(local_file_paths) < min_desired
            and settings.auto_search_photos_if_missing
            and search_enabled
            and clean_query
        ):
            try:
                ddg_urls = await asyncio.to_thread(
                    _search_ddgs_sync,
                    clean_query,
                    settings.max_photos + 6,
                )
            except Exception:
                ddg_urls = []

            for ddg_url in ddg_urls:
                if len(local_file_paths) >= settings.max_photos:
                    break
                await _try_candidate(ddg_url)

    return local_file_paths, remote_image_urls
