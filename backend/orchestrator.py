"""
DWS Cards — Heavy-Duty Async Batch Orchestrator (1 to 5000+ cards).
Features:
  - Checkpoint-per-card recovery (resumes cleanly from exact unfinished item)
  - Instant Pause / Stop / Partner Kill-Switch enforcement mid-batch
  - Seamless routing between Local Chrome CDP, Built-in Test Sandbox,
    Remote Windows Connector (RunnerHub), and Bulk File Exporters (.xlsx / .xml)
"""
from __future__ import annotations

import asyncio
import random
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Page

from .config import DEFAULT_CDP_URL, DEFAULT_HOST, DEFAULT_PORT, EXPORTS_DIR
from .db import Database
from .models import (
    AutofillResult,
    FieldFillSettings,
    GeneratedCardData,
    ProductDimensions,
    RawProductInput,
    WholesaleTier,
)
from .runner_hub import runner_hub


def build_raw_product_from_db_item(item: dict[str, Any]) -> RawProductInput:
    """Reconstructs a full RawProductInput from a hydrated SQLite product row without losing extended fields."""
    raw_tiers = item.get("wholesale_prices") or []
    tiers: list[WholesaleTier] = []
    for t in raw_tiers:
        if isinstance(t, WholesaleTier):
            tiers.append(t)
        elif isinstance(t, dict) and t.get("min_qty") is not None and t.get("price") is not None:
            try:
                tiers.append(WholesaleTier(min_qty=int(t["min_qty"]), price=float(t["price"])))
            except (ValueError, TypeError):
                pass

    raw_dims = item.get("dimensions")
    dims: ProductDimensions | None = None
    if isinstance(raw_dims, ProductDimensions):
        dims = raw_dims
    elif isinstance(raw_dims, dict) and any(v is not None for v in raw_dims.values()):
        try:
            dims = ProductDimensions(**raw_dims)
        except Exception:
            dims = None

    in_stock = item.get("in_stock")
    in_stock_bool = True if in_stock is None else bool(in_stock)
    avail = str(item.get("availability_status") or "").strip() or (
        "in_stock" if in_stock_bool else "out_of_stock"
    )

    raw_stock_qty = item.get("stock_quantity")
    stock_qty: int | None = None
    if raw_stock_qty is not None and not isinstance(raw_stock_qty, bool):
        try:
            iv = int(raw_stock_qty)
            if iv >= 0:
                stock_qty = iv
        except (ValueError, TypeError):
            stock_qty = None

    raw_min_qty = item.get("min_order_qty")
    min_order_qty: int | None = None
    if raw_min_qty is not None and not isinstance(raw_min_qty, bool):
        try:
            mv = int(raw_min_qty)
            if mv >= 2:
                min_order_qty = mv
        except (ValueError, TypeError):
            min_order_qty = None

    return RawProductInput(
        raw_title=item.get("raw_title") or "",
        sku=item.get("sku") or "",
        donor_url=item.get("donor_url") or "",
        raw_price=item.get("raw_price"),
        currency=item.get("currency") or "UAH",
        raw_category=item.get("raw_category") or "",
        raw_description=item.get("raw_description") or "",
        brand=item.get("brand") or "",
        country=item.get("country") or "",
        raw_specs=item.get("raw_specs") or {},
        raw_images=item.get("raw_images") or [],
        in_stock=in_stock_bool,
        stock_quantity=stock_qty,
        min_order_qty=min_order_qty,
        wholesale_prices=tiers,
        product_type=str(item.get("product_type") or "product"),
        availability_status=avail,
        dimensions=dims,
        mpn=str(item.get("mpn") or ""),
        gtin=str(item.get("gtin") or ""),
        packaging_type=str(item.get("packaging_type") or ""),
        folder_group=str(item.get("folder_group") or ""),
    )


class BatchOrchestrator:
    """Manages active background batch execution tasks."""

    def __init__(self, db: Database, server_base_url: str | None = None) -> None:
        self.db = db
        self.server_base_url = server_base_url or f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"
        self._tasks: dict[int, asyncio.Task] = {}
        self._stop_flags: dict[int, str] = {}  # 'pause' | 'stop'
        self._lock = asyncio.Lock()

    def is_running(self, batch_id: int) -> bool:
        t = self._tasks.get(batch_id)
        return bool(t and not t.done())

    @staticmethod
    def _format_lesson_items(raw_items: Any) -> str:
        if isinstance(raw_items, str):
            return raw_items.strip()
        if not isinstance(raw_items, list):
            return ""
        parts: list[str] = []
        for it in raw_items[:6]:
            if isinstance(it, str) and it.strip():
                parts.append(it.strip())
            elif isinstance(it, dict):
                txt = (
                    str(it.get("note") or "").strip()
                    or f"{it.get('field_role', '')} ({it.get('selector_hint', '')})".strip(" ()")
                )
                if txt:
                    parts.append(txt)
        return "; ".join(parts)

    def _log_agent_learning(
        self, batch_id: int, seq: int, autofill_dict: dict[str, Any]
    ) -> None:
        if not isinstance(autofill_dict, dict):
            return
        applied_raw = autofill_dict.get("lessons_applied")
        if applied_raw:
            summary = self._format_lesson_items(applied_raw)
            if summary:
                self.db.add_batch_log(
                    batch_id,
                    f"🧠 [#{seq}] Застосовано вивчені правила: {summary}",
                    "info",
                )
        diagnosis = str(autofill_dict.get("agent_diagnosis") or "").strip()
        if diagnosis:
            diag_level = "info" if autofill_dict.get("success") else "warning"
            self.db.add_batch_log(
                batch_id,
                f"🧠 [#{seq}] AI-діагноз: {diagnosis}",
                diag_level,
            )
        learned_raw = autofill_dict.get("lessons_learned")
        if learned_raw:
            summary = self._format_lesson_items(learned_raw)
            if summary:
                self.db.add_batch_log(
                    batch_id,
                    f"🧠 [#{seq}] AI-Агент запам'ятав нове правило: {summary}",
                    "success",
                )

    async def start_batch(self, batch_id: int, server_base_url: str | None = None) -> bool:
        if server_base_url:
            self.server_base_url = server_base_url.rstrip("/")
        async with self._lock:
            if self.is_running(batch_id):
                return True
            batch = self.db.get_batch(batch_id)
            if not batch:
                return False
            self._stop_flags.pop(batch_id, None)
            self.db.update_batch_status(batch_id, "running")
            self.db.add_batch_log(batch_id, "Запуск обробки партії...", "info")
            task = asyncio.create_task(self._run_batch_loop(batch_id))
            self._tasks[batch_id] = task
            return True

    async def pause_batch(self, batch_id: int) -> bool:
        self._stop_flags[batch_id] = "pause"
        batch = self.db.get_batch(batch_id)
        if batch:
            await runner_hub.cancel_active_jobs(int(batch["license_id"]))
        if not self.is_running(batch_id):
            self.db.update_batch_status(batch_id, "paused")
        self.db.add_batch_log(batch_id, "Пауза — миттєво зупинено поточну дію в браузері.", "warning")
        return True

    async def stop_batch(self, batch_id: int) -> bool:
        self._stop_flags[batch_id] = "stop"
        batch = self.db.get_batch(batch_id)
        if batch:
            await runner_hub.cancel_active_jobs(int(batch["license_id"]))
        if not self.is_running(batch_id):
            self.db.update_batch_status(batch_id, "stopped")
        self.db.add_batch_log(batch_id, "Стоп — миттєво зупинено виконання партії.", "warning")
        return True

    async def stop_all_for_license(self, license_id: int) -> None:
        """Triggered immediately when Owner blocks a Partner's license."""
        batches = self.db.list_batches(license_id=license_id)
        for b in batches:
            bid = int(b["id"])
            if self.is_running(bid) or b["status"] == "running":
                self._stop_flags[bid] = "stop"
                self.db.update_batch_status(bid, "stopped")
                self.db.add_batch_log(bid, "Зупинено: доступ ліцензії вимкнено власником.", "error")

    async def _run_batch_loop(self, batch_id: int) -> None:
        pw = None
        browser: Browser | None = None
        owned_browser = False
        page: Page | None = None

        try:
            from .ai.gemini_engine import GeminiCardEngine
            from .automation.cdp_manager import check_cdp_status
            from .exporters.marketplace_exporters import export_batch_cards
            from .ingestion.donor_scraper import scrape_donor_url
            from .media.image_pipeline import (
                prepare_product_images,
                score_exact_product_match,
                search_product_donor_urls,
            )

            gemini_engine = GeminiCardEngine(self.db)

            batch = self.db.get_batch(batch_id)
            if not batch:
                return

            license_id = int(batch["license_id"])
            marketplace = str(batch["marketplace"])
            mode = str(batch["mode"])
            settings = FieldFillSettings(**(batch.get("settings") or {}))

            use_browser = mode in ("browser_cdp", "hybrid_both")
            remote_runner = runner_hub.get_runner(license_id) if use_browser else None

            if use_browser and remote_runner is not None:
                default_mp_urls = {
                    "zakupka": "https://zakupka.com/cabinet/tovary-foto/new/",
                    "prom": "https://my.prom.ua/cms/product/create",
                    "bigl": "https://my.prom.ua/cms/product/create",
                    "rozetka": "https://seller.rozetka.com.ua/main/goods/add",
                    "olx": "https://www.olx.ua/d/uk/adding/",
                    "shafa": "https://shafa.ua/uk/new",
                    "horoshop": "https://admin.horoshop.ua/",
                    "opencart": "",
                }
                start_url = (settings.target_admin_url or "").strip() or default_mp_urls.get(
                    marketplace, "https://my.prom.ua"
                )
                self.db.add_batch_log(
                    batch_id,
                    f"Підключено до Windows-конектора на вашому ПК ({remote_runner.display_name}).",
                    "info",
                )
                if remote_runner.kind != "extension":
                    # Старий Python-конектор відкривав ОКРЕМИЙ Chrome з порожнім профілем ("гостьовий").
                    # Працюємо ТІЛЬКИ у вашому звичайному відкритому Chrome через розширення CartoApp.
                    self.db.add_batch_log(
                        batch_id,
                        "Підключено старий фоновий Python-конектор замість Chrome-розширення. "
                        "Він відкриває окремий порожній Chrome, тому заповнення зупинено. "
                        "Закрийте конектор, відкрийте сайт CartoApp у своєму Chrome з розширенням і натисніть СТАРТ.",
                        "error",
                    )
                    self.db.update_batch_status(batch_id, "paused")
                    return

            if use_browser and remote_runner is None:
                try:
                    from playwright.async_api import async_playwright
                except ImportError:
                    self.db.add_batch_log(
                        batch_id,
                        "Chrome-розширення CartoApp ще не підключено! Встановіть розширення (вкладка «Браузер & Клієнт» → Блок 03), оновіть сторінку і натисніть СТАРТ.",
                        "error",
                    )
                    self.db.update_batch_status(batch_id, "paused")
                    return
                pw = await async_playwright().start()
                cdp_state = await check_cdp_status(DEFAULT_CDP_URL)
                is_sandbox_target = "/sandbox/" in (settings.target_admin_url or "")

                if cdp_state.get("connected"):
                    browser = await pw.chromium.connect_over_cdp(DEFAULT_CDP_URL)
                    owned_browser = False
                    ctx: BrowserContext = (
                        browser.contexts[0] if browser.contexts else await browser.new_context()
                    )
                    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                    self.db.add_batch_log(
                        batch_id,
                        f"Підключено до живого Chrome CDP ({cdp_state.get('browser', '9222')}).",
                        "info",
                    )
                elif is_sandbox_target:
                    browser = await pw.chromium.launch(headless=True)
                    owned_browser = True
                    ctx = await browser.new_context(viewport={"width": 1366, "height": 900})
                    page = await ctx.new_page()
                    self.db.add_batch_log(
                        batch_id,
                        "Запущено вбудований браузер для Тестового Полігону.",
                        "info",
                    )
                else:
                    self.db.add_batch_log(
                        batch_id,
                        "Не знайдено відкритий Робочий Chrome (порт 9222) або підключений Windows-конектор! Відкрийте вкладку 'Браузер & Клієнт' і натисніть 'Запустити Робочий Chrome'.",
                        "error",
                    )
                    self.db.update_batch_status(batch_id, "paused")
                    return

            async def _prepare_card_pipeline(target_item: dict[str, Any]) -> tuple[RawProductInput, GeneratedCardData]:
                """Fast parallel product research + image prep + Gemini generation (15-35s)."""
                t_pid = int(target_item["id"])
                t_seq = int(target_item["seq_num"])
                t_label = target_item.get("raw_title") or target_item.get("donor_url") or f"Товар #{t_seq}"
                raw_input = build_raw_product_from_db_item(target_item)
                already_scraped_url = ""

                # 0.5. Thorough product discovery (Rozetka / Prom / Web) — exact price + full photo count!
                if (
                    not raw_input.donor_url
                    and raw_input.raw_title
                    and not raw_input.raw_title.startswith("http")
                    and (not raw_input.raw_images or not raw_input.raw_specs or not raw_input.raw_price or float(raw_input.raw_price or 0) <= 0)
                    and settings.auto_search_photos_if_missing
                ):
                    self.db.update_product_progress(t_pid, batch_id, "scraping")
                    try:
                        found_urls = await search_product_donor_urls(
                            raw_input.raw_title,
                            sku=raw_input.sku,
                            research_source=settings.research_source,
                            max_urls=6,
                        )
                        best_scraped = None
                        best_scraped_url = ""
                        best_scraped_score = 0
                        fallback_donor_price: float | None = None

                        for cand_url in found_urls[:5]:
                            try:
                                scraped_web = await scrape_donor_url(
                                    cand_url, allow_local_for_tests=False, timeout=16.0
                                )
                                if (
                                    fallback_donor_price is None
                                    and scraped_web.raw_price is not None
                                    and float(scraped_web.raw_price) > 0
                                ):
                                    fallback_donor_price = float(scraped_web.raw_price)
                                got_useful = bool(
                                    scraped_web.raw_images
                                    or scraped_web.raw_specs
                                    or scraped_web.raw_description
                                    or (scraped_web.raw_price and float(scraped_web.raw_price) > 0)
                                )
                                if not got_useful:
                                    continue
                                sc_match = score_exact_product_match(
                                    raw_input.raw_title,
                                    f"{scraped_web.raw_title} {scraped_web.sku}",
                                    sku=raw_input.sku,
                                    candidate_title=scraped_web.raw_title,
                                )
                                if sc_match == -50 and raw_input.sku:
                                    sc_fb = score_exact_product_match(
                                        raw_input.raw_title,
                                        scraped_web.raw_title,
                                        sku="",
                                        candidate_title=scraped_web.raw_title,
                                    )
                                    if sc_fb >= 12:
                                        sc_match = min(sc_fb, 18)
                                if sc_match > best_scraped_score:
                                    best_scraped_score = sc_match
                                    best_scraped = scraped_web
                                    best_scraped_url = cand_url
                                # Stop early when we have an exact match with photos and real price
                                if (
                                    sc_match >= 22
                                    and len(scraped_web.raw_images) >= 2
                                    and scraped_web.raw_price is not None
                                    and float(scraped_web.raw_price) > 0
                                ):
                                    break
                            except Exception:
                                continue

                        if best_scraped is not None and best_scraped_score >= 12:
                            raw_input.donor_url = best_scraped_url
                            already_scraped_url = best_scraped_url
                            raw_input.sku = raw_input.sku or best_scraped.sku
                            # Take donor price whenever user didn't specify a positive price (> 0)
                            if not raw_input.raw_price or float(raw_input.raw_price) <= 0:
                                if best_scraped.raw_price is not None and float(best_scraped.raw_price) > 0:
                                    raw_input.raw_price = float(best_scraped.raw_price)
                            raw_input.raw_category = raw_input.raw_category or best_scraped.raw_category
                            raw_input.raw_description = raw_input.raw_description or best_scraped.raw_description
                            raw_input.brand = raw_input.brand or best_scraped.brand
                            if best_scraped.raw_specs:
                                merged_specs = dict(best_scraped.raw_specs)
                                merged_specs.update(raw_input.raw_specs)
                                raw_input.raw_specs = merged_specs
                            # STRICT SINGLE-PRODUCT PHOTOS: ONLY take photos from THIS exact best_scraped page!
                            if best_scraped.raw_images:
                                raw_input.raw_images = list(
                                    dict.fromkeys([*raw_input.raw_images, *best_scraped.raw_images])
                                )
                            price_note = f", ціна: {raw_input.raw_price:.0f} ₴" if raw_input.raw_price else ""
                            self.db.add_batch_log(
                                batch_id,
                                f"[#{t_seq}] Знайдено точний товар ({settings.research_source}, збіг {best_scraped_score}): {best_scraped.raw_title[:60]} (фото: {len(raw_input.raw_images)}, характ.: {len(raw_input.raw_specs)}{price_note})",
                                "info",
                            )
                        else:
                            self.db.add_batch_log(
                                batch_id,
                                f"[#{t_seq}] Точного донора не знайдено — генерую картку та шукаю чисті студійні фото напряму для «{raw_input.raw_title[:60]}».",
                                "info",
                            )
                    except Exception:
                        pass

                # 1. Scrape donor URL if provided by user and not already scraped above
                if (
                    raw_input.donor_url
                    and raw_input.donor_url != already_scraped_url
                    and (
                        not raw_input.raw_specs
                        or not raw_input.raw_images
                        or raw_input.raw_title.startswith("http")
                        or not raw_input.raw_price
                        or float(raw_input.raw_price or 0) <= 0
                    )
                ):
                    self.db.update_product_progress(t_pid, batch_id, "scraping")
                    allow_local = "127.0.0.1" in raw_input.donor_url or "localhost" in raw_input.donor_url
                    try:
                        scraped = await asyncio.wait_for(
                            scrape_donor_url(raw_input.donor_url, allow_local_for_tests=allow_local),
                            timeout=12.0,
                        )
                        if not raw_input.raw_title or raw_input.raw_title.startswith("http"):
                            raw_input.raw_title = scraped.raw_title or raw_input.raw_title
                        raw_input.sku = raw_input.sku or scraped.sku
                        if not raw_input.raw_price or float(raw_input.raw_price) <= 0:
                            if scraped.raw_price is not None and float(scraped.raw_price) > 0:
                                raw_input.raw_price = float(scraped.raw_price)
                        raw_input.raw_category = raw_input.raw_category or scraped.raw_category
                        raw_input.raw_description = raw_input.raw_description or scraped.raw_description
                        raw_input.brand = raw_input.brand or scraped.brand
                        if scraped.raw_specs:
                            merged_specs = dict(scraped.raw_specs)
                            merged_specs.update(raw_input.raw_specs)
                            raw_input.raw_specs = merged_specs
                        if scraped.raw_images:
                            raw_input.raw_images = list(
                                dict.fromkeys([*raw_input.raw_images, *scraped.raw_images])
                            )
                    except Exception as scrape_err:
                        self.db.add_batch_log(
                            batch_id,
                            f"[#{t_seq}] Попередження парсингу URL: {scrape_err}",
                            "warning",
                        )

                # 2 & 3. Run Photo Preparation + Gemini AI Generation IN PARALLEL!
                self.db.update_product_progress(t_pid, batch_id, "generating")
                self.db.add_batch_log(
                    batch_id,
                    f"[#{t_seq}/{batch['total_items']}] AI генерація SEO, ключів та фото: {t_label}...",
                    "info",
                )

                async def _prep_photos():
                    if not settings.fill_photos:
                        return [], list(raw_input.raw_images)
                    allow_local_img = any(
                        ("127.0.0.1" in u or "localhost" in u) for u in raw_input.raw_images
                    )
                    is_sandbox = "/sandbox/" in (settings.target_admin_url or "")
                    # prepare_product_images ONLY runs DuckDuckGo fallback if <2 raw_images actually downloaded!
                    return await prepare_product_images(
                        raw_images=raw_input.raw_images,
                        search_query=raw_input.raw_title.strip(),
                        settings=settings,
                        product_key=f"b{batch_id}_p{t_pid}",
                        allow_local_for_tests=allow_local_img,
                        search_enabled=not is_sandbox,
                        vision_auditor=gemini_engine.audit_product_photos_vision if not is_sandbox else None,
                        product_title=raw_input.raw_title.strip(),
                    )

                (local_imgs, remote_imgs), card = await asyncio.gather(
                    _prep_photos(),
                    gemini_engine.generate_card(
                        raw=raw_input,
                        marketplace=marketplace,
                        settings=settings,
                    ),
                )
                card.local_images = local_imgs
                card.remote_images = remote_imgs
                return raw_input, card

            # Background lookahead prefetch state: while Chrome fills #N, prepare #N+1 in background!
            prefetch_pid: int | None = None
            prefetch_task: asyncio.Task | None = None

            def _cancel_prefetch() -> None:
                nonlocal prefetch_pid, prefetch_task
                old_pid = prefetch_pid
                old_task = prefetch_task
                prefetch_task = None
                prefetch_pid = None
                if old_task is not None:
                    if not old_task.done():
                        old_task.cancel()
                    def _consume_exc(t: asyncio.Task) -> None:
                        try:
                            if not t.cancelled():
                                t.exception()
                        except Exception:
                            pass
                    old_task.add_done_callback(_consume_exc)
                # Ensure cancelled prefetched product does NOT stay stuck in scraping/generating!
                if old_pid is not None:
                    try:
                        with self.db._lock, self.db._connect() as conn:
                            conn.execute(
                                "UPDATE batch_products SET status = 'queued' WHERE id = ? AND batch_id = ? AND status IN ('scraping', 'generating')",
                                (old_pid, batch_id),
                            )
                    except Exception:
                        pass

            def _start_prefetch_next(current_pid: int) -> None:
                nonlocal prefetch_pid, prefetch_task
                if not use_browser or prefetch_task is not None:
                    return
                try:
                    upcoming = self.db.list_batch_products(batch_id, status_filter="queued", limit=5)
                    next_item = next((p for p in upcoming if int(p["id"]) != current_pid), None)
                    if next_item:
                        prefetch_pid = int(next_item["id"])
                        prefetch_task = asyncio.create_task(_prepare_card_pipeline(next_item))
                except Exception:
                    pass

            consecutive_failures = 0
            while True:
                flag = self._stop_flags.get(batch_id)
                if flag == "pause":
                    _cancel_prefetch()
                    self.db.update_batch_status(batch_id, "paused")
                    self.db.add_batch_log(batch_id, "Партію поставлено на паузу.", "warning")
                    return
                if flag == "stop":
                    _cancel_prefetch()
                    self.db.update_batch_status(batch_id, "stopped")
                    self.db.add_batch_log(batch_id, "Партію зупинено.", "warning")
                    return

                # Verify license is still active (kill-switch enforcement)
                lic = self.db.get_license_by_id(license_id)
                if not lic or not lic.get("is_active"):
                    _cancel_prefetch()
                    self.db.update_batch_status(batch_id, "stopped")
                    self.db.add_batch_log(batch_id, "Зупинено: ліцензія неактивна.", "error")
                    return

                item = self.db.get_next_queued_product(batch_id)
                if not item:
                    _cancel_prefetch()
                    break

                pid = int(item["id"])
                seq = int(item["seq_num"])
                raw_label = item.get("raw_title") or item.get("donor_url") or f"Товар #{seq}"

                try:
                    if prefetch_task is not None and prefetch_pid == pid:
                        raw_input, card = await prefetch_task
                        prefetch_task = None
                        prefetch_pid = None
                    else:
                        _cancel_prefetch()
                        raw_input, card = await _prepare_card_pipeline(item)

                    # Kick off background generation of item #(N+1) right as Chrome starts filling #N!
                    _start_prefetch_next(pid)

                    # 4. Execute Browser Autofill if enabled
                    autofill_dict: dict[str, Any] = {}
                    if use_browser:
                        self.db.update_product_progress(
                            pid, batch_id, "filling", generated=card.model_dump()
                        )
                        try:
                            active_remote = runner_hub.get_runner(license_id)
                            # Grace wait up to 20s for Chrome extension WebSocket reconnect between cards!
                            if active_remote is None and page is None:
                                for _wait_s in range(20):
                                    if self._stop_flags.get(batch_id) in ("pause", "stop"):
                                        break
                                    await asyncio.sleep(1.0)
                                    active_remote = runner_hub.get_runner(license_id)
                                    if active_remote is not None:
                                        break
                            if active_remote is not None and active_remote.kind != "extension":
                                raise RuntimeError(
                                    "Замість Chrome-розширення підключився фоновий Python-конектор (він відкриває окремий порожній Chrome). Закрийте його і натисніть СТАРТ."
                                )
                            if active_remote is not None:
                                safe_base = self.server_base_url
                                if safe_base.startswith("http://") and (".onrender.com" in safe_base or ".vercel.app" in safe_base):
                                    safe_base = "https://" + safe_base[len("http://"):]
                                img_dl_urls = [
                                    f"{safe_base}/api/runner/media?path={quote(p)}"
                                    for p in card.local_images
                                ]
                                photo_note = (
                                    f" (фото: {len(img_dl_urls)} підготовлено)"
                                    if img_dl_urls
                                    else (
                                        f" (фото: {len(card.remote_images)} віддалених)"
                                        if card.remote_images
                                        else " (⚠️ 0 фото знайдено)"
                                    )
                                )
                                self.db.add_batch_log(
                                    batch_id,
                                    f"[#{seq}/{batch['total_items']}] Заповнюю картку в Chrome: {card.title_uk}{photo_note}...",
                                    "info",
                                )
                                af_timeout = (
                                    1800.0
                                    if (settings.specs_mode == "manual" or settings.save_mode == "fill_only_no_submit")
                                    else 600.0
                                )
                                autofill_dict = await runner_hub.dispatch_autofill(
                                    license_id=license_id,
                                    card_payload=card.model_dump(),
                                    marketplace=marketplace,
                                    settings_payload=settings.model_dump(),
                                    image_download_urls=img_dl_urls,
                                    timeout_sec=af_timeout,
                                )
                                self._log_agent_learning(batch_id, seq, autofill_dict)
                                if not autofill_dict.get("success"):
                                    err_txt = str(
                                        autofill_dict.get("error")
                                        or "Помилка заповнення у Windows-конекторі."
                                    )
                                    self.db.update_product_progress(
                                        product_id=pid,
                                        batch_id=batch_id,
                                        status="error",
                                        generated=card.model_dump(),
                                        autofill_result=autofill_dict,
                                        error_message=err_txt,
                                    )
                                    self.db.add_batch_log(
                                        batch_id,
                                        f"[#{seq}] Помилка ({raw_label}): {err_txt}",
                                        "error",
                                    )
                                    self.db.update_batch_status(batch_id, "paused")
                                    self.db.add_batch_log(
                                        batch_id,
                                        f"Автопауза: картку #{seq} не вдалося зберегти після 5 спроб — партію зупинено на незавершеному товарі, щоб не переходити до нового.",
                                        "warning",
                                    )
                                    return
                            elif page is not None:
                                from .automation.adapters import autofill_product_on_page

                                af_res: AutofillResult = await autofill_product_on_page(
                                    page=page,
                                    card=card,
                                    marketplace=marketplace,
                                    settings=settings,
                                    gemini_engine=gemini_engine,
                                    db=self.db,
                                )
                                autofill_dict = af_res.model_dump()
                                if not af_res.success:
                                    err_txt = str(
                                        af_res.error or "Не вдалося заповнити форму в браузері."
                                    )
                                    self.db.update_product_progress(
                                        product_id=pid,
                                        batch_id=batch_id,
                                        status="error",
                                        generated=card.model_dump(),
                                        autofill_result=autofill_dict,
                                        error_message=err_txt,
                                    )
                                    self.db.add_batch_log(
                                        batch_id,
                                        f"[#{seq}] Помилка ({raw_label}): {err_txt}",
                                        "error",
                                    )
                                    self.db.update_batch_status(batch_id, "paused")
                                    self.db.add_batch_log(
                                        batch_id,
                                        f"Автопауза: картку #{seq} не вдалося зберегти після 5 спроб — партію зупинено на незавершеному товарі, щоб не переходити до нового.",
                                        "warning",
                                    )
                                    return
                            else:
                                raise RuntimeError(
                                    "Chrome-розширення CartoApp відключилось! Відкрийте/оновіть вкладку сайту CartoApp у своєму Chrome і натисніть СТАРТ."
                                )
                        except asyncio.CancelledError:
                            raise
                        except Exception as browser_exc:
                            err_txt = str(browser_exc)
                            if not autofill_dict:
                                autofill_dict = {
                                    "success": False,
                                    "marketplace": marketplace,
                                    "error": err_txt,
                                }
                            self.db.update_product_progress(
                                product_id=pid,
                                batch_id=batch_id,
                                status="error",
                                generated=card.model_dump(),
                                autofill_result=autofill_dict,
                                error_message=err_txt,
                            )
                            self.db.add_batch_log(
                                batch_id,
                                f"[#{seq}] Помилка ({raw_label}): {err_txt}",
                                "error",
                            )
                            self.db.update_batch_status(batch_id, "paused")
                            self.db.add_batch_log(
                                batch_id,
                                f"Автопауза: картку #{seq} не вдалося зберегти після 5 спроб — партію зупинено на незавершеному товарі, щоб не затирати форму.",
                                "warning",
                            )
                            return

                    consecutive_failures = 0
                    is_dup_skip = bool(autofill_dict.get("skipped_duplicate"))
                    self.db.update_product_progress(
                        product_id=pid,
                        batch_id=batch_id,
                        status="done",
                        generated=card.model_dump(),
                        autofill_result=autofill_dict,
                        error_message="",
                        increment_license_counter_id=None if is_dup_skip else license_id,
                    )
                    if is_dup_skip:
                        self.db.add_batch_log(
                            batch_id,
                            f"⏭️ [#{seq}/{batch['total_items']}] Пропущено дубль (товар вже існує на сайті): {card.title_uk}",
                            "warning",
                        )
                    else:
                        fixed_note = ""
                        if autofill_dict.get("validation_errors_fixed"):
                            fixed_note = f" [Авто-виправлено: {', '.join(autofill_dict['validation_errors_fixed'])}]"
                        self.db.add_batch_log(
                            batch_id,
                            f"[#{seq}/{batch['total_items']}] Готово: {card.title_uk}{fixed_note}",
                            "success",
                        )
                        for warn_msg in (autofill_dict.get("warnings") or [])[:4]:
                            w_str = str(warn_msg or "").strip()
                            if w_str:
                                self.db.add_batch_log(batch_id, f"[#{seq}] ⚠️ {w_str}", "warning")

                    if use_browser and settings.between_cards_delay_sec > 0:
                        jitter = random.uniform(0.75, 1.2)
                        await asyncio.sleep(min(settings.between_cards_delay_sec * jitter, 30.0))

                except asyncio.CancelledError:
                    # Immediate pause/stop mid-card: return item cleanly to queue (not error!)
                    self.db.update_product_progress(
                        product_id=pid,
                        batch_id=batch_id,
                        status="queued",
                        error_message="",
                    )
                    flag_now = self._stop_flags.get(batch_id, "pause")
                    self.db.update_batch_status(batch_id, "stopped" if flag_now == "stop" else "paused")
                    self.db.add_batch_log(
                        batch_id,
                        f"[#{seq}] Зупинено користувачем — картку повернено в чергу.",
                        "warning",
                    )
                    return

                except Exception as item_exc:
                    err_txt = str(item_exc).strip() or (
                        "Перевищено ліміт часу очікування відповіді від Chrome-розширення (TimeoutError)."
                        if isinstance(item_exc, asyncio.TimeoutError)
                        else f"{type(item_exc).__name__}"
                    )
                    self.db.update_product_progress(
                        product_id=pid,
                        batch_id=batch_id,
                        status="error",
                        error_message=err_txt,
                    )
                    self.db.add_batch_log(
                        batch_id,
                        f"[#{seq}] Помилка ({raw_label}): {err_txt}",
                        "error",
                    )

            # 5. Export ready-to-import spreadsheet/XML at completion for ALL batches!
            all_products = self.db.list_batch_products(batch_id, limit=10000)
            done_cards = [
                GeneratedCardData(**p["generated"])
                for p in all_products
                if p.get("generated") and p["generated"].get("title_uk")
            ]
            export_path_str = ""
            if done_cards:
                exp_path: Path = export_batch_cards(
                    cards=done_cards,
                    marketplace=marketplace,
                    output_dir=EXPORTS_DIR,
                    batch_id=batch_id,
                )
                export_path_str = str(exp_path)
                self.db.add_batch_log(
                    batch_id,
                    f"Сформовано файл масового імпорту: {exp_path.name} ({len(done_cards)} карток).",
                    "success",
                )

            refreshed = self.db.get_batch(batch_id) or {}
            final_status = (
                "completed"
                if refreshed.get("done_items", 0) > 0 or refreshed.get("failed_items", 0) == 0
                else "failed"
            )
            self.db.update_batch_status(batch_id, final_status, export_file_path=export_path_str)
            self.db.add_batch_log(
                batch_id,
                f"Партію завершено! Готово: {refreshed.get('done_items', 0)}, Помилок: {refreshed.get('failed_items', 0)}.",
                "success" if final_status == "completed" else "error",
            )

        except Exception as fatal_exc:
            traceback.print_exc()
            self.db.update_batch_status(batch_id, "failed")
            self.db.add_batch_log(batch_id, f"Критична помилка потоку: {fatal_exc}", "error")
        finally:
            try:
                _cancel_prefetch()
            except Exception:
                pass
            if owned_browser and browser is not None:
                try:
                    await browser.close()
                except Exception:
                    pass
            if pw is not None:
                try:
                    await pw.stop()
                except Exception:
                    pass
            self._tasks.pop(batch_id, None)
            self._stop_flags.pop(batch_id, None)
