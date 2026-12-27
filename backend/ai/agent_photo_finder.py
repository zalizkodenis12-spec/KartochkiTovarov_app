"""
CartoApp AI Agent v6.1 — Isolated Donor-Source Exact Product Photo Finder.

100% isolated from batch autofill (`orchestrator.py` / `autofill_engine.js`):
  - Extracts the exact donor source (`donor_url`, `sku`, `title`, `existing_urls`, `existing_local_paths`)
    from batch DB records and logs for any product.
  - Re-scrapes the original `donor_url` FIRST to grab additional clean gallery angles of the EXACT same product.
  - Falls back to strict exact-product donor discovery (`search_product_donor_urls` + `score_exact_product_match`)
    when the original donor page has fewer photos than requested.
  - Deduplicates new photos against photos already on the card (by URL key AND 16x16 perceptual signature!)
    and runs zero-watermark Gemini Vision verification via `prepare_product_images`.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from PIL import Image, ImageOps

from backend.ingestion.donor_scraper import scrape_donor_url
from backend.media.image_pipeline import (
    _compute_perceptual_signature,
    _is_duplicate_signature,
    prepare_product_images,
    score_exact_product_match,
    search_product_donor_urls,
)
from backend.models import FieldFillSettings


_URL_IN_LOG_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)


def _normalize_img_url_key(url: str) -> str:
    """Normalizes an image URL to catch size/query variants of the exact same photo."""
    s = (url or "").strip()
    if not s:
        return ""
    try:
        p = urlparse(s)
        host = (p.netloc or "").lower().removeprefix("www.")
        path = (p.path or "").strip().lower().rstrip("/")
        # Strip common CDN resize path segments AND Prom.ua inline `_w640_h640_` size tokens!
        norm_path = re.sub(r"/(?:w\d+_h\d+|big|small|medium|large|original|goods/images/\w+)/", "/", path)
        norm_path = re.sub(r"_w\d+_h\d+(?=_|\.)", "", norm_path)
        return f"{host}{norm_path}"
    except Exception:
        return s.lower()


def _img_filename_stem(url: str) -> str:
    """Extracts a meaningful numeric/hash stem (len >= 6) from image filename for cross-size dedup."""
    try:
        name = Path(urlparse(url).path).stem.lower()
        # Strip trailing/inline size suffixes like _600x600, _w200_h200_, -big
        name = re.sub(r"_w\d+_h\d+", "", name)
        name = re.sub(r"(?:[_-](?:\d+x\d+|big|small|thumb|medium|orig|preview))+$", "", name)
        if len(name) >= 6 and name not in ("image", "photo", "picture", "product", "default", "noimage"):
            return name
    except Exception:
        pass
    return ""


def extract_product_donor_context(
    product_row: dict[str, Any],
    batch_logs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Extracts every donor & photo clue stored for a product in a batch/log:
    donor_url, product_url, title, sku, brand, existing image URLs, and existing local files.
    """
    gen = product_row.get("generated") if isinstance(product_row.get("generated"), dict) else {}
    af = product_row.get("autofill_result") if isinstance(product_row.get("autofill_result"), dict) else {}

    donor_url = str(product_row.get("donor_url") or gen.get("source_url") or "").strip()
    seq = int(product_row.get("seq_num") or 0)

    # Check batch logs for any donor URL mentioned for [#seq]
    if not donor_url and batch_logs and seq > 0:
        seq_tag = f"[#{seq}]"
        for log in batch_logs:
            msg = str(log.get("message") or "")
            if seq_tag not in msg:
                continue
            for m_url in _URL_IN_LOG_RE.findall(msg):
                low = m_url.lower()
                if any(bad in low for bad in ("/cms/product", "/cabinet/tovary", "/main/goods", "cartoapp", "onrender.com")):
                    continue
                donor_url = m_url.rstrip(".,;:")
                break
            if donor_url:
                break

    raw_imgs = [str(u).strip() for u in (product_row.get("raw_images") or []) if str(u).strip()]
    rem_imgs = [str(u).strip() for u in (gen.get("remote_images") or []) if str(u).strip()]
    loc_imgs = [str(p).strip() for p in (gen.get("local_images") or []) if str(p).strip()]
    existing_urls = list(dict.fromkeys([*raw_imgs, *rem_imgs]))

    donor_domains: list[str] = []
    for u in [donor_url, *existing_urls]:
        if u.startswith("http"):
            try:
                h = (urlparse(u).netloc or "").lower().removeprefix("www.")
                if h and h not in donor_domains:
                    donor_domains.append(h)
            except Exception:
                pass

    return {
        "product_id": int(product_row.get("id") or 0),
        "seq": seq,
        "title": str(gen.get("title_uk") or product_row.get("raw_title") or "").strip(),
        "raw_title": str(product_row.get("raw_title") or "").strip(),
        "sku": str(gen.get("sku") or product_row.get("sku") or "").strip(),
        "brand": str(product_row.get("brand") or "").strip(),
        "donor_url": donor_url,
        "product_url": str(af.get("product_url") or "").strip(),
        "existing_urls": existing_urls,
        "existing_local_paths": loc_imgs,
        "donor_domains": donor_domains,
    }


def _load_existing_signatures(local_paths: list[str]) -> list[Any]:
    sigs: list[Any] = []
    for raw_p in local_paths[:12]:
        try:
            p = Path(raw_p)
            if not p.is_file():
                continue
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                sigs.append(_compute_perceptual_signature(im))
        except Exception:
            continue
    return sigs


async def find_exact_extra_photos_for_product(
    *,
    title: str,
    sku: str = "",
    brand: str = "",
    donor_url: str = "",
    existing_urls: list[str] | None = None,
    existing_local_paths: list[str] | None = None,
    need_count: int = 4,
    mode: str = "add",
    vision_auditor: Callable[..., Awaitable[list[int]]] | None = None,
    server_base_url: str = "",
    allow_local_for_tests: bool = False,
    search_enabled: bool = True,
) -> dict[str, Any]:
    """
    Finds additional verified, watermark-free photos of the EXACT same product:
      1. Scrapes the exact `donor_url` first (pulls every gallery image on the source product page).
      2. If still short of `need_count`, searches exact matching donor pages (`score_exact_product_match >= 55`)
         on Ukrainian marketplaces (Rozetka, Prom, manufacturer stores) and pulls their gallery photos.
      3. In `mode='add'`, excludes photos already on the card by URL key, filename stem, and 16x16 perceptual hash.
      4. Runs `prepare_product_images` (+ Gemini Vision watermark & exact-product audit) and returns
         ready-to-upload `/api/runner/media?path=...` URLs + remote fallback URLs.
    """
    want = max(1, min(10, int(need_count or 4)))
    clean_mode = "replace" if str(mode or "add").lower() == "replace" else "add"
    clean_title = (title or "").strip()
    clean_sku = (sku or "").strip()
    clean_donor = (donor_url or "").strip()

    seen_existing_keys: set[str] = set()
    seen_existing_stems: set[str] = set()
    if clean_mode == "add":
        for eu in (existing_urls or []):
            k = _normalize_img_url_key(eu)
            if k:
                seen_existing_keys.add(k)
            st = _img_filename_stem(eu)
            if st:
                seen_existing_stems.add(st)

    donor_urls_used: list[str] = []
    candidate_images: list[str] = []
    candidate_seen: set[str] = set()
    skipped_existing = 0

    def _add_candidates(urls: list[str]) -> None:
        nonlocal skipped_existing
        for u in urls:
            su = str(u or "").strip()
            if not su.startswith("http"):
                continue
            k = _normalize_img_url_key(su)
            st = _img_filename_stem(su)
            if not k or k in candidate_seen:
                continue
            if clean_mode == "add" and (k in seen_existing_keys or (st and st in seen_existing_stems)):
                skipped_existing += 1
                continue
            candidate_seen.add(k)
            candidate_images.append(su)

    # 1. Exact original donor_url FIRST (highest precision!)
    if clean_donor.startswith("http"):
        try:
            scraped = await asyncio.wait_for(
                scrape_donor_url(clean_donor, allow_local_for_tests=allow_local_for_tests),
                timeout=12.0,
            )
            if scraped:
                donor_urls_used.append(clean_donor)
                if not clean_title and scraped.raw_title:
                    clean_title = scraped.raw_title.strip()
                if not clean_sku and scraped.sku:
                    clean_sku = scraped.sku.strip()
                if not brand and scraped.brand:
                    brand = scraped.brand.strip()
                if scraped.raw_images:
                    _add_candidates(list(scraped.raw_images))
        except Exception:
            pass

    # 2. Secondary exact-product donor search if still fewer candidates than needed
    if search_enabled and clean_title and len(candidate_images) < want + 2:
        try:
            found_donor_urls = await asyncio.wait_for(
                search_product_donor_urls(
                    query=clean_title,
                    sku=clean_sku,
                    research_source="auto",
                    max_urls=8,
                ),
                timeout=16.0,
            )
            to_scrape = [u for u in found_donor_urls if u != clean_donor][:6]

            async def _scrape_one(u: str):
                try:
                    sc = await asyncio.wait_for(
                        scrape_donor_url(u, allow_local_for_tests=allow_local_for_tests),
                        timeout=9.0,
                    )
                    if not sc or not sc.raw_images:
                        return None
                    cand_text = f"{sc.raw_title or ''} {sc.sku or ''}".strip()
                    score = score_exact_product_match(
                        query=clean_title,
                        candidate_text=cand_text,
                        sku=clean_sku,
                        candidate_title=sc.raw_title or "",
                    )
                    # Seller-SKU mismatch fallback (matches orchestrator.py:383-391)
                    if score == -50 and clean_sku:
                        sc_fb = score_exact_product_match(
                            query=clean_title,
                            candidate_text=sc.raw_title or "",
                            sku="",
                            candidate_title=sc.raw_title or "",
                        )
                        if sc_fb >= 12:
                            score = min(sc_fb, 18)
                    if score >= 12:
                        return (score, u, sc)
                except Exception:
                    return None
                return None

            if to_scrape:
                scraped_list = await asyncio.gather(*[_scrape_one(u) for u in to_scrape])
                valid = [x for x in scraped_list if x is not None]
                valid.sort(key=lambda x: x[0], reverse=True)
                for _sc_val, u, sc_obj in valid[:3]:
                    donor_urls_used.append(u)
                    _add_candidates(list(sc_obj.raw_images or []))
                    if len(candidate_images) >= want + 4:
                        break
        except Exception:
            pass

    if not candidate_images and not (search_enabled and clean_title):
        return {
            "ok": False,
            "error": "Не знайдено нових фото для цього товару.",
            "donor_urls_used": donor_urls_used,
            "found_count": 0,
            "local_paths": [],
            "image_urls": [],
            "remote_images": [],
            "skipped_existing_count": skipped_existing,
        }

    # 3. Prepare, clean, deduplicate & Vision-verify (ZERO watermarks!)
    search_q = " ".join(x for x in [clean_title, clean_sku] if x).strip()
    key_seed = f"agent_{int(time.time())}_{hashlib.md5((search_q or clean_donor).encode('utf-8')).hexdigest()[:8]}"
    # Request a couple extra so perceptual dedup against existing local files still leaves `want` fresh photos
    existing_sigs = _load_existing_signatures(existing_local_paths or []) if clean_mode == "add" else []
    fetch_cap = min(10, want + (len(existing_sigs) if existing_sigs else 0))
    photo_settings = FieldFillSettings(fill_photos=True, max_photos=fetch_cap)

    local_paths, remote_imgs = await prepare_product_images(
        raw_images=candidate_images,
        search_query=search_q,
        settings=photo_settings,
        product_key=key_seed,
        allow_local_for_tests=allow_local_for_tests,
        search_enabled=search_enabled,
        vision_auditor=vision_auditor,
        product_title=clean_title or search_q,
    )

    # 4. Perceptual dedup against existing local images already on the card (keep remote_imgs in lockstep!)
    final_local_paths: list[str] = []
    final_remote_urls: list[str] = []
    for idx_lp, lp in enumerate(local_paths):
        if len(final_local_paths) >= want:
            break
        if existing_sigs:
            try:
                with Image.open(lp) as im:
                    sig = _compute_perceptual_signature(ImageOps.exif_transpose(im).convert("RGB"))
                if _is_duplicate_signature(sig, existing_sigs):
                    skipped_existing += 1
                    continue
                existing_sigs.append(sig)
            except Exception:
                pass
        final_local_paths.append(lp)
        if idx_lp < len(remote_imgs) and str(remote_imgs[idx_lp]).startswith("http"):
            final_remote_urls.append(str(remote_imgs[idx_lp]))

    if not final_local_paths and remote_imgs:
        final_remote_urls = [u for u in remote_imgs if str(u).startswith("http")][:want]
    base = (server_base_url or "").strip().rstrip("/")
    final_image_urls = (
        [f"{base}/api/runner/media?path={quote(p)}" for p in final_local_paths]
        if base
        else []
    )

    total_ready = len(final_image_urls) or len(final_local_paths) or len(final_remote_urls)
    return {
        "ok": total_ready > 0,
        "donor_urls_used": donor_urls_used,
        "found_count": total_ready,
        "local_paths": final_local_paths,
        "image_urls": final_image_urls,
        "remote_images": final_remote_urls,
        "skipped_existing_count": skipped_existing,
        "resolved_title": clean_title,
        "resolved_sku": clean_sku,
    }
