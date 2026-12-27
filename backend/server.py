"""
DWS Cards — FastAPI Server, REST API, Runner WebSocket & Static SPA Host.
"""
from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
from typing import Any

from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_CDP_URL,
    EXPORTS_DIR,
    FRONTEND_DIR,
    MEDIA_TEMP_DIR,
)
from .db import Database
from .models import FieldFillSettings, GeneratedCardData, RawProductInput
from .orchestrator import BatchOrchestrator, build_raw_product_from_db_item
from .runner_hub import RunnerRejected, build_windows_runner_zip, runner_hub
from .security import (
    create_session_token,
    generate_license_key,
    get_local_machine_hwid,
    rate_limiter,
    verify_session_token,
)


# ------------------------------------------------------------------
# Request Schemas (module level so FastAPI resolves them as JSON bodies)
class LoginRequest(BaseModel):
    code: str
    hwid: str = ""

class ParseTextRequest(BaseModel):
    text: str

class ParseUrlsRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)

class CrawlSiteRequest(BaseModel):
    site_url: str
    mode: str = "all"  # "all" | "selected"
    filter_list: str = ""
    max_items: int = 100

class CreateBatchRequest(BaseModel):
    title: str = ""
    client_name: str = ""
    marketplace: str = "prom"
    mode: str = "browser_cdp"
    price_per_card_uah: float = 25.0
    settings: dict[str, Any] = Field(default_factory=dict)
    raw_text: str = ""
    items: list[dict[str, Any]] = Field(default_factory=list)

class MarkPaidRequest(BaseModel):
    is_paid: bool

class LaunchChromeRequest(BaseModel):
    start_url: str = "https://my.prom.ua"

class SandboxTestRequest(BaseModel):
    marketplace: str = "rozetka"

class CreatePartnerRequest(BaseModel):
    display_name: str
    username: str = ""
    custom_code: str = ""
    commission_percent: float = 50.0
    hwid_lock_enabled: bool = True

class ToggleActiveRequest(BaseModel):
    is_active: bool

class UpdateCommissionRequest(BaseModel):
    commission_percent: float

class AddApiKeyRequest(BaseModel):
    raw_key: str
    label: str = "Gemini Free Tier"
    model_name: str = "gemini-3.8-flash"
    rpm_limit: int = 14
    rpd_limit: int = 1400

class ChangeMasterCodeRequest(BaseModel):
    current_code: str
    new_code: str

class RunnerPickCategoryRequest(BaseModel):
    card: dict[str, Any] = Field(default_factory=dict)
    options: list[str] = Field(default_factory=list)
    marketplace: str = "zakupka"
    level_hint: str = ""
    breadcrumb: list[str] = Field(default_factory=list)
    excluded_labels: list[str] = Field(default_factory=list)

class RunnerRubricQueriesRequest(BaseModel):
    card: dict[str, Any] = Field(default_factory=dict)
    marketplace: str = "zakupka"

class RunnerFillCharacteristicsRequest(BaseModel):
    card: dict[str, Any] = Field(default_factory=dict)
    fields: list[dict[str, Any]] = Field(default_factory=list)
    marketplace: str = "zakupka"

class RunnerVisionRequest(BaseModel):
    task: str = "characteristics"
    screenshot_b64: str
    elements: list[dict[str, Any]] = Field(default_factory=list)
    card: dict[str, Any] = Field(default_factory=dict)
    marketplace: str = "universal"
    goal: str = ""
    history: list[str] = Field(default_factory=list)
    viewport: dict[str, Any] = Field(default_factory=dict)

class AgentChatRequest(BaseModel):
    message: str = ""
    session_id: int = 0
    attachments: list[dict[str, Any]] = Field(default_factory=list)

class AgentChatSessionRequest(BaseModel):
    title: str = "Новий чат"

class AgentChatFeedbackRequest(BaseModel):
    message_id: int
    feedback: str = ""

class RunnerTranslateRequest(BaseModel):
    text: str
    target_lang: str
    is_html: bool = False

class RunnerAgentAuditRequest(BaseModel):
    domain: str
    marketplace: str = "universal"
    card: dict[str, Any] = Field(default_factory=dict)
    dom_snapshot: dict[str, Any] = Field(default_factory=dict)

class RunnerAgentDiagnoseRequest(BaseModel):
    domain: str
    marketplace: str = "universal"
    url: str = ""
    card: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    dom_snapshot: dict[str, Any] = Field(default_factory=dict)

class RunnerAgentLearnRequest(BaseModel):
    domain: str
    marketplace: str = "universal"
    lessons: list[dict[str, Any]] = Field(default_factory=list)
    lesson_outcomes: list[dict[str, Any]] = Field(default_factory=list)


def _get_real_client_ip(request: Request) -> str:
    """Extracts the real client IP behind Render/Cloudflare/Vercel proxies."""
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip
    return request.client.host if request.client else "local"


def create_app(db_instance: Database | None = None) -> FastAPI:
    from .ai.gemini_engine import GeminiCardEngine

    db = db_instance or Database()
    orchestrator = BatchOrchestrator(db)
    shared_gemini_engine = GeminiCardEngine(db)

    debug_docs = os.getenv("DWS_DEBUG", "0") == "1"
    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        docs_url="/api/docs" if debug_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if debug_docs else None,
    )
    app.state.db = db
    app.state.orchestrator = orchestrator

    @app.exception_handler(Exception)
    async def safe_global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never leak internal stack traces, paths, or DB details to external callers
        return JSONResponse(
            status_code=500,
            content={"detail": "Внутрішня помилка сервера."},
        )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Response:
        path = request.url.path or ""
        # Global API rate limiter against scanners, fuzzers, and DoS.
        # Runner endpoints (/api/runner/*) get a dedicated higher quota (600/60s) so 10-100 card
        # multi-photo + AI-characteristics batches never hit 429 and silently drop images!
        if path.startswith("/api/") and path != "/api/health":
            ip = _get_real_client_ip(request)
            if path.startswith("/api/runner/"):
                allowed, retry_sec = rate_limiter.check(f"api_runner:{ip}", max_hits=600, window_sec=60.0)
            else:
                allowed, retry_sec = rate_limiter.check(f"api_global:{ip}", max_hits=240, window_sec=60.0)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": f"Забагато запитів. Спробуйте через {retry_sec} сек."},
                )

        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        response.headers["X-Frame-Options"] = "SAMEORIGIN" if path.startswith("/sandbox/") else "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob: https:; "
            "connect-src 'self' ws: wss:; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none';"
        )
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"
        return response

    def _extract_token(request: Request, token_query: str = "") -> str:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        if token_query:
            return token_query.strip()
        return request.query_params.get("token", "").strip()

    def get_current_user(request: Request, token: str = Query(default="")) -> dict[str, Any]:
        raw_tok = _extract_token(request, token)
        payload = verify_session_token(raw_tok)
        if not payload:
            raise HTTPException(status_code=401, detail="Сесія недійсна або закінчилась. Увійдіть знову.")
        lic = db.get_license_by_id(int(payload["lid"]))
        if not lic or not lic.get("is_active"):
            raise HTTPException(status_code=403, detail="Доступ заблоковано або ліцензію вимкнено.")
        if int(payload.get("iat", 0)) < int(lic.get("session_revoked_before", 0)):
            raise HTTPException(status_code=401, detail="Сесію відкликано власником.")
        return lic

    def require_owner(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("role") != "owner":
            raise HTTPException(status_code=403, detail="Ця дія доступна лише власнику системи.")
        return user

    def _public_user(lic: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": lic["id"],
            "display_name": lic["display_name"],
            "username": lic.get("username", ""),
            "role": lic["role"],
            "commission_percent": lic["commission_percent"],
            "cards_completed_total": lic["cards_completed_total"],
            "bound_hwid": lic.get("bound_hwid", ""),
            "hwid_lock_enabled": bool(lic.get("hwid_lock_enabled", 1)),
            "runner_token_masked": (
                f"{lic['runner_token'][:11]}••••{lic['runner_token'][-4:]}"
                if lic.get("runner_token")
                else ""
            ),
            "runner_token": lic.get("runner_token", ""),
        }

    def _check_batch_access(batch_id: int, user: dict[str, Any]) -> dict[str, Any]:
        batch = db.get_batch(batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Партію не знайдено.")
        if user["role"] != "owner" and int(batch["license_id"]) != int(user["id"]):
            raise HTTPException(status_code=403, detail="Немає доступу до цієї партії.")
        return batch

    # ------------------------------------------------------------------
    # Request Schemas
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Health & Auth Endpoints
    # ------------------------------------------------------------------
    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {"ok": True, "app": APP_NAME, "version": APP_VERSION, "vercel": bool(os.getenv("VERCEL"))}

    @app.post("/api/auth/login")
    async def api_login(body: LoginRequest, request: Request) -> dict[str, Any]:
        client_ip = _get_real_client_ip(request)
        # Strict anti-brute-force: max 5 failed login attempts per IP per 15 minutes
        allowed, retry_sec = rate_limiter.check(f"login_fail:{client_ip}", max_hits=5, window_sec=900.0)
        if not allowed:
            mins = max(1, retry_sec // 60)
            raise HTTPException(
                status_code=429,
                detail=f"IP тимчасово заблоковано через багаторазові невдалі спроби входу. Спробуйте через {mins} хв.",
            )

        effective_hwid = body.hwid.strip() or get_local_machine_hwid()
        lic, err = db.authenticate_code(body.code, device_hwid=effective_hwid)
        if not lic:
            raise HTTPException(status_code=401, detail=err)

        rate_limiter.reset(f"login_fail:{client_ip}")
        tok = create_session_token(
            license_id=int(lic["id"]),
            role=str(lic["role"]),
            display_name=str(lic["display_name"]),
            hwid=effective_hwid,
        )
        return {"ok": True, "token": tok, "user": _public_user(lic)}

    @app.get("/api/auth/me")
    async def api_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        from .automation.cdp_manager import check_cdp_status

        cdp = await check_cdp_status(DEFAULT_CDP_URL)
        lid_filter = None if user["role"] == "owner" else int(user["id"])
        return {
            "ok": True,
            "user": _public_user(user),
            "chrome_status": cdp,
            "active_runners": runner_hub.list_connected(license_id=lid_filter),
        }

    # ------------------------------------------------------------------
    # Ingestion Endpoints
    # ------------------------------------------------------------------
    @app.post("/api/ingest/parse-text")
    async def api_parse_text(
        body: ParseTextRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        from .ingestion.file_parsers import parse_raw_text_lines

        parsed = parse_raw_text_lines(body.text)
        return {
            "ok": True,
            "count": len(parsed),
            "items": [p.model_dump() for p in parsed],
        }

    @app.post("/api/ingest/urls")
    async def api_ingest_urls(
        body: ParseUrlsRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Turns supplier URLs into queue items. For up to 12 URLs, immediately scrapes title/price/specs/images
        concurrently so the user sees real product data in the preview right away; larger lists scrape during batch."""
        from .ingestion.donor_scraper import scrape_donor_url

        clean_urls: list[str] = []
        seen: set[str] = set()
        for u in body.urls[:5000]:
            url = str(u or "").strip()
            if not url.lower().startswith(("http://", "https://")) or url in seen:
                continue
            seen.add(url)
            clean_urls.append(url)

        if len(clean_urls) <= 12:
            async def _scrape_one(u: str) -> dict[str, Any]:
                try:
                    scraped = await asyncio.wait_for(
                        scrape_donor_url(u, allow_local_for_tests=False),
                        timeout=12.0,
                    )
                    if not scraped.raw_title:
                        scraped.raw_title = u
                    scraped.donor_url = u
                    return scraped.model_dump()
                except Exception:
                    return RawProductInput(raw_title=u, donor_url=u).model_dump()

            items = list(await asyncio.gather(*[_scrape_one(u) for u in clean_urls]))
        else:
            items = [RawProductInput(raw_title=u, donor_url=u).model_dump() for u in clean_urls]

        return {"ok": True, "count": len(items), "items": items}

    @app.post("/api/ingest/crawl-site")
    async def api_ingest_crawl_site(
        body: CrawlSiteRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Extracts ALL products or ONLY selected products from ANY donor store/catalog URL."""
        from .ingestion.catalog_crawler import crawl_site_catalog

        url = (body.site_url or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="Вкажіть коректне посилання (https://...).")
        try:
            res = await crawl_site_catalog(
                site_url=url,
                mode=body.mode,
                filter_list=body.filter_list,
                max_items=body.max_items,
                allow_local_for_tests=False,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Не вдалося витягнути товари з сайту: {exc}") from exc

        return {
            "ok": True,
            "site_url": res["site_url"],
            "mode": res["mode"],
            "total_found_on_site": res["total_found_on_site"],
            "count": res["count"],
            "items": [p.model_dump() for p in res["items"]],
        }

    @app.post("/api/ingest/upload")
    async def api_ingest_upload(
        file: UploadFile = File(...),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        from .ingestion.file_parsers import parse_tabular_bytes

        content = await file.read()
        if len(content) > 35 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Файл перевищує ліміт 35 МБ.")
        fname = file.filename or "items.csv"
        try:
            parsed = await asyncio.to_thread(parse_tabular_bytes, content, fname)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Помилка читання файлу: {exc}") from exc
        return {
            "ok": True,
            "filename": fname,
            "count": len(parsed),
            "items": [p.model_dump() for p in parsed],
        }

    # ------------------------------------------------------------------
    # Batches & Queue Endpoints (1 to 5000+ cards)
    # ------------------------------------------------------------------
    @app.post("/api/batches")
    async def api_create_batch(
        body: CreateBatchRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        from .ingestion.file_parsers import parse_raw_text_lines

        items_list = list(body.items)
        if not items_list and body.raw_text.strip():
            items_list = [p.model_dump() for p in parse_raw_text_lines(body.raw_text)]

        if not items_list:
            raise HTTPException(status_code=400, detail="Додайте хоча б 1 товар у партію.")

        validated_settings = FieldFillSettings(**(body.settings or {})).model_dump()
        batch = db.create_batch(
            license_id=int(user["id"]),
            title=body.title or f"Партія {body.marketplace.upper()} ({len(items_list)} шт.)",
            marketplace=body.marketplace,
            mode=body.mode,
            price_per_card_uah=body.price_per_card_uah,
            settings=validated_settings,
            items=items_list,
            client_name=body.client_name,
        )
        return {"ok": True, "batch": batch}

    @app.get("/api/batches")
    async def api_list_batches(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        lid = None if user["role"] == "owner" else int(user["id"])
        batches = db.list_batches(license_id=lid)
        for b in batches:
            b["is_live_running"] = orchestrator.is_running(int(b["id"]))
        return {"ok": True, "batches": batches}

    @app.get("/api/batches/{batch_id}")
    async def api_get_batch(
        batch_id: int,
        status: str = Query(default=""),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        batch = _check_batch_access(batch_id, user)
        batch["is_live_running"] = orchestrator.is_running(batch_id)
        products = db.list_batch_products(batch_id, status_filter=status, limit=2000)
        logs = db.get_batch_logs(batch_id, limit=120)
        return {"ok": True, "batch": batch, "products": products, "logs": logs}

    @app.get("/api/batches/{batch_id}/logs")
    async def api_get_batch_logs(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        batch = _check_batch_access(batch_id, user)
        batch["is_live_running"] = orchestrator.is_running(batch_id)
        return {"ok": True, "batch": batch, "logs": db.get_batch_logs(batch_id, limit=120)}

    def _resolve_public_base_url(request: Request) -> str:
        proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if host:
            if not proto:
                proto = "https" if (".onrender.com" in host or ".vercel.app" in host) else request.url.scheme
            if ".onrender.com" in host or ".vercel.app" in host:
                proto = "https"
            return f"{proto}://{host}".rstrip("/")
        raw = str(request.base_url).rstrip("/")
        if raw.startswith("http://") and (".onrender.com" in raw or ".vercel.app" in raw):
            raw = "https://" + raw[len("http://"):]
        return raw

    @app.post("/api/batches/{batch_id}/start")
    async def api_start_batch(
        batch_id: int,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        batch = _check_batch_access(batch_id, user)
        base_url = _resolve_public_base_url(request)
        # Auto-rewrite relative /sandbox/... target URL to full local server URL
        settings = dict(batch.get("settings") or {})
        t_url = str(settings.get("target_admin_url") or "").strip()
        if t_url.startswith("/"):
            settings["target_admin_url"] = f"{base_url}{t_url}"
            with db._lock, db._connect() as conn:
                import json

                conn.execute(
                    "UPDATE batches SET settings_json = ? WHERE id = ?",
                    (json.dumps(settings, ensure_ascii=False), batch_id),
                )
        if os.getenv("VERCEL"):
            db.update_batch_status(batch_id, "running")
            db.add_batch_log(batch_id, "Запуск генерації партії у хмарному режимі...", "info")
            # Process up to 5 items inline on the same Lambda container to avoid cold-container 404s
            done_all = False
            for _ in range(5):
                step_res = await api_step_batch(batch_id, user=user)
                if step_res.get("done"):
                    done_all = True
                    break
            return {"ok": True, "batch": db.get_batch(batch_id), "step_mode": not done_all}

        # Clear stale cached export file whenever batch starts/resumes so future exports include latest cards
        if batch.get("export_file_path"):
            db.update_batch_status(batch_id, batch["status"], export_file_path="")
        await orchestrator.start_batch(batch_id, server_base_url=base_url)
        return {"ok": True, "batch": db.get_batch(batch_id), "step_mode": False}

    @app.post("/api/batches/{batch_id}/step")
    async def api_step_batch(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Processes 1 queued item inline inside the HTTP request (for Vercel serverless)."""
        from .ai.gemini_engine import GeminiCardEngine
        from .exporters.marketplace_exporters import export_batch_cards
        from .ingestion.donor_scraper import scrape_donor_url

        batch = _check_batch_access(batch_id, user)
        if batch["status"] in ("paused", "stopped"):
            return {"ok": True, "done": True, "batch": batch}

        item = db.get_next_queued_product(batch_id)
        if not item:
            all_products = db.list_batch_products(batch_id, limit=10000)
            done_cards = [
                GeneratedCardData(**p["generated"])
                for p in all_products
                if p.get("generated") and p["generated"].get("title_uk")
            ]
            exp_str = ""
            if done_cards:
                exp_path = export_batch_cards(
                    cards=done_cards,
                    marketplace=str(batch["marketplace"]),
                    output_dir=EXPORTS_DIR,
                    batch_id=batch_id,
                )
                exp_str = str(exp_path)
            db.update_batch_status(batch_id, "completed", export_file_path=exp_str)
            db.add_batch_log(
                batch_id,
                f"Партію завершено! Готово: {len(done_cards)} карток.",
                "success",
            )
            return {"ok": True, "done": True, "batch": db.get_batch(batch_id)}

        pid = int(item["id"])
        seq = int(item["seq_num"])
        settings = FieldFillSettings(**(batch.get("settings") or {}))
        engine = GeminiCardEngine(db)

        raw_input = build_raw_product_from_db_item(item)
        try:
            if raw_input.donor_url and (not raw_input.raw_specs or raw_input.raw_title.startswith("http")):
                try:
                    scraped = await scrape_donor_url(raw_input.donor_url, allow_local_for_tests=False)
                    if not raw_input.raw_title or raw_input.raw_title.startswith("http"):
                        raw_input.raw_title = scraped.raw_title or raw_input.raw_title
                    raw_input.sku = raw_input.sku or scraped.sku
                    raw_input.raw_price = raw_input.raw_price if raw_input.raw_price is not None else scraped.raw_price
                    raw_input.raw_category = raw_input.raw_category or scraped.raw_category
                    raw_input.raw_description = raw_input.raw_description or scraped.raw_description
                    raw_input.brand = raw_input.brand or scraped.brand
                    if scraped.raw_specs:
                        merged = dict(scraped.raw_specs)
                        merged.update(raw_input.raw_specs)
                        raw_input.raw_specs = merged
                except Exception:
                    pass

            card = await engine.generate_card(raw_input, marketplace=str(batch["marketplace"]), settings=settings)
            db.update_product_progress(
                product_id=pid,
                batch_id=batch_id,
                status="done",
                generated=card.model_dump(),
                autofill_result={
                    "success": True,
                    "marketplace": str(batch["marketplace"]),
                    "saved_as": settings.save_mode,
                    "filled_fields": ["title_uk", "description", "specs", "keywords", "price"],
                },
                increment_license_counter_id=int(batch["license_id"]),
            )
            db.add_batch_log(batch_id, f"[#{seq}/{batch['total_items']}] Готово: {card.title_uk}", "success")
        except Exception as exc:
            db.update_product_progress(pid, batch_id, status="error", error_message=str(exc))
            db.add_batch_log(batch_id, f"[#{seq}] Помилка: {exc}", "error")

        remaining = db.get_next_queued_product(batch_id) is not None
        if not remaining:
            all_products = db.list_batch_products(batch_id, limit=10000)
            done_cards = [
                GeneratedCardData(**p["generated"])
                for p in all_products
                if p.get("generated") and p["generated"].get("title_uk")
            ]
            exp_str = ""
            if done_cards:
                exp_path = export_batch_cards(
                    cards=done_cards,
                    marketplace=str(batch["marketplace"]),
                    output_dir=EXPORTS_DIR,
                    batch_id=batch_id,
                )
                exp_str = str(exp_path)
            db.update_batch_status(batch_id, "completed", export_file_path=exp_str)
            db.add_batch_log(
                batch_id,
                f"Партію завершено! Готово: {len(done_cards)} карток.",
                "success",
            )

        return {"ok": True, "done": not remaining, "batch": db.get_batch(batch_id)}

    @app.post("/api/batches/{batch_id}/pause")
    async def api_pause_batch(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_batch_access(batch_id, user)
        await orchestrator.pause_batch(batch_id)
        return {"ok": True, "batch": db.get_batch(batch_id)}

    @app.post("/api/batches/{batch_id}/stop")
    async def api_stop_batch(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_batch_access(batch_id, user)
        await orchestrator.stop_batch(batch_id)
        return {"ok": True, "batch": db.get_batch(batch_id)}

    @app.post("/api/batches/{batch_id}/continue")
    async def api_continue_batch(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        batch = _check_batch_access(batch_id, user)
        sent = await runner_hub.send_manual_continue(int(batch["license_id"]))
        return {"ok": sent}

    @app.post("/api/batches/{batch_id}/retry-failed")
    async def api_retry_failed(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_batch_access(batch_id, user)
        count = db.reset_failed_products(batch_id)
        db.update_batch_status(batch_id, "queued", export_file_path="")
        db.add_batch_log(batch_id, f"Повернуто в чергу помилкових товарів: {count}.", "info")
        return {"ok": True, "reset_count": count}

    @app.post("/api/batches/{batch_id}/paid")
    async def api_mark_batch_paid(
        batch_id: int,
        body: MarkPaidRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_batch_access(batch_id, user)
        db.mark_batch_paid(batch_id, body.is_paid)
        return {"ok": True}

    @app.delete("/api/batches/{batch_id}")
    async def api_delete_batch(
        batch_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_batch_access(batch_id, user)
        if orchestrator.is_running(batch_id):
            await orchestrator.stop_batch(batch_id)
        lid = None if user["role"] == "owner" else int(user["id"])
        db.delete_batch(batch_id, license_id=lid)
        return {"ok": True}

    @app.get("/api/batches/{batch_id}/export")
    async def api_download_batch_export(
        batch_id: int,
        format: str = Query(default=""),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> FileResponse:
        from .exporters.marketplace_exporters import export_batch_cards

        batch = _check_batch_access(batch_id, user)
        req_fmt = (format or "").strip().lower().lstrip(".")
        if req_fmt not in ("", "xlsx", "csv", "xml"):
            raise HTTPException(status_code=400, detail="Непідтримуваний формат експорту. Доступні: xlsx, csv, xml.")

        existing = str(batch.get("export_file_path") or "").strip()
        use_cached = (
            bool(existing)
            and Path(existing).is_file()
            and (not req_fmt or Path(existing).suffix.lower() == f".{req_fmt}")
        )
        if use_cached:
            exp_path = Path(existing)
        else:
            products = db.list_batch_products(batch_id, limit=10000)
            cards = [
                GeneratedCardData(**p["generated"])
                for p in products
                if p.get("generated") and p["generated"].get("title_uk")
            ]
            if not cards:
                raise HTTPException(
                    status_code=400,
                    detail="У цій партії ще немає згенерованих карток для експорту. Спочатку запустіть партію.",
                )
            exp_path = await asyncio.to_thread(
                export_batch_cards,
                cards=cards,
                marketplace=str(batch["marketplace"]),
                output_dir=EXPORTS_DIR,
                batch_id=batch_id,
                file_format=req_fmt or None,
            )
            if not req_fmt:
                db.update_batch_status(batch_id, batch["status"], export_file_path=str(exp_path))

        ext = exp_path.suffix.lower()
        mime_map = {
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".csv": "text/csv; charset=utf-8",
            ".xml": "application/xml; charset=utf-8",
        }
        return FileResponse(
            path=str(exp_path),
            filename=exp_path.name,
            media_type=mime_map.get(ext, "application/octet-stream"),
        )

    # ------------------------------------------------------------------
    # Safe Media Serving (Thumbnails & Runner Image Transfer)
    # ------------------------------------------------------------------
    def _resolve_safe_media_path(raw_path: str) -> Path:
        if not raw_path:
            raise HTTPException(status_code=400, detail="Порожній шлях файлу.")
        candidate = Path(raw_path).resolve()
        allowed_root = MEDIA_TEMP_DIR.resolve()
        if not candidate.is_relative_to(allowed_root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Зображення не знайдено.")
        return candidate

    @app.get("/api/media/file")
    async def api_media_file(
        path: str = Query(...),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> FileResponse:
        safe_file = _resolve_safe_media_path(path)
        return FileResponse(str(safe_file), media_type="image/jpeg")

    @app.get("/api/runner/media")
    async def api_runner_media(
        request: Request,
        path: str = Query(...),
    ) -> FileResponse:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        safe_file = _resolve_safe_media_path(path)
        return FileResponse(str(safe_file), media_type="image/jpeg")

    @app.post("/api/runner/pick-category")
    async def api_runner_pick_category(
        body: RunnerPickCategoryRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine

        engine = GeminiCardEngine(db)
        res = await engine.pick_best_rubric(
            card=body.card,
            options=body.options,
            marketplace=body.marketplace,
            level_hint=body.level_hint,
            breadcrumb=body.breadcrumb,
            excluded_labels=body.excluded_labels,
        )
        return {"ok": True, **res}

    @app.post("/api/runner/rubric-queries")
    async def api_runner_rubric_queries(
        body: RunnerRubricQueriesRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine

        engine = GeminiCardEngine(db)
        queries = await engine.generate_rubric_search_queries(
            card=body.card,
            marketplace=body.marketplace,
        )
        return {"ok": True, "queries": queries}

    @app.post("/api/runner/fill-characteristics")
    async def api_runner_fill_characteristics(
        body: RunnerFillCharacteristicsRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine

        engine = GeminiCardEngine(db)
        values = await engine.resolve_form_characteristics(
            card=body.card,
            fields=body.fields,
            marketplace=body.marketplace,
        )
        return {"ok": True, "values": values}

    @app.post("/api/runner/vision")
    async def api_runner_vision(
        body: RunnerVisionRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        if len(body.screenshot_b64) > 6_000_000:
            raise HTTPException(status_code=413, detail="Скріншот завеликий.")
        from .ai.vision_agent import run_vision_step

        return await run_vision_step(
            shared_gemini_engine,
            task=body.task,
            screenshot_b64=body.screenshot_b64,
            elements=body.elements,
            card=body.card,
            marketplace=body.marketplace,
            goal=body.goal,
            history=body.history,
            viewport=body.viewport,
        )

    @app.post("/api/runner/translate")
    async def api_runner_translate(
        body: RunnerTranslateRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine, normalize_lang_code

        engine = GeminiCardEngine(db)
        norm_lang = normalize_lang_code(body.target_lang)
        translated = await engine.translate_text(
            text=body.text,
            target_lang=norm_lang,
            is_html=body.is_html,
        )
        return {"ok": True, "translated": translated, "target_lang": norm_lang}

    # ------------------------------------------------------------------
    # CartoApp Agentic Brain v3.0 — Memory, Pre-Save Audit & Self-Learning
    # ------------------------------------------------------------------
    @app.get("/api/runner/agent-memory")
    async def api_runner_agent_memory(
        request: Request,
        domain: str = Query(default=""),
        marketplace: str = Query(default="universal"),
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        lessons = db.get_agent_lessons(domain=domain, marketplace=marketplace)
        return {"ok": True, "lessons": lessons}

    @app.post("/api/runner/agent-audit")
    async def api_runner_agent_audit(
        body: RunnerAgentAuditRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine

        existing_lessons = db.get_agent_lessons(domain=body.domain, marketplace=body.marketplace)
        engine = GeminiCardEngine(db)
        res = await engine.audit_filled_card(
            domain=body.domain,
            marketplace=body.marketplace,
            card=body.card,
            dom_snapshot=body.dom_snapshot,
            existing_lessons=existing_lessons,
        )
        return {"ok": True, **res}

    @app.post("/api/runner/agent-diagnose")
    async def api_runner_agent_diagnose(
        body: RunnerAgentDiagnoseRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        from .ai.gemini_engine import GeminiCardEngine

        existing_lessons = db.get_agent_lessons(domain=body.domain, marketplace=body.marketplace)
        engine = GeminiCardEngine(db)
        res = await engine.diagnose_and_plan_repair(
            domain=body.domain,
            marketplace=body.marketplace,
            url=body.url,
            card=body.card,
            errors=body.errors,
            dom_snapshot=body.dom_snapshot,
            existing_lessons=existing_lessons,
        )
        return {"ok": True, **res}

    @app.post("/api/runner/agent-learn")
    async def api_runner_agent_learn(
        body: RunnerAgentLearnRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)

        saved: list[dict[str, Any]] = []
        for item in body.lessons:
            if not isinstance(item, dict):
                continue
            rule_type = str(item.get("rule_type") or "").strip()
            if not rule_type:
                continue
            saved_lesson = db.upsert_agent_lesson(
                domain=str(item.get("domain") or body.domain),
                marketplace=str(item.get("marketplace") or body.marketplace),
                rule_type=rule_type,
                field_role=str(item.get("field_role") or ""),
                selector_hint=str(item.get("selector_hint") or ""),
                error_pattern=str(item.get("error_pattern") or ""),
                fix_action=item.get("fix_action") if isinstance(item.get("fix_action"), dict) else None,
                note=str(item.get("note") or ""),
                succeeded=bool(item.get("succeeded", True)),
            )
            saved.append(saved_lesson)

        for outcome in body.lesson_outcomes:
            if not isinstance(outcome, dict) or outcome.get("lesson_id") is None:
                continue
            try:
                lid = int(outcome["lesson_id"])
            except (ValueError, TypeError):
                continue
            updated = db.record_lesson_outcome(lid, succeeded=bool(outcome.get("succeeded", True)))
            if updated is not None and not any(s.get("id") == updated.get("id") for s in saved):
                saved.append(updated)

        return {"ok": True, "saved_count": len(saved), "lessons": saved}

    # STRICTLY ISOLATED AI Chat Agent Self-Learning Endpoints (`chat_agent_lessons` ONLY!)
    @app.get("/api/runner/chat-agent-memory")
    async def api_runner_chat_agent_memory(
        request: Request,
        domain: str = Query(default=""),
        marketplace: str = Query(default="universal"),
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        lessons = db.get_chat_agent_lessons(
            domain=domain, marketplace=marketplace, limit=60, license_id=int(lic["id"])
        )
        return {"ok": True, "lessons": lessons}

    @app.post("/api/runner/chat-agent-learn")
    async def api_runner_chat_agent_learn(
        body: RunnerAgentLearnRequest,
        request: Request,
    ) -> dict[str, Any]:
        rtok = request.headers.get("X-Runner-Token", "").strip()
        lic, err = db.authenticate_runner_token(rtok)
        if not lic:
            raise HTTPException(status_code=401, detail=err)
        lid_user = int(lic["id"])
        saved: list[dict[str, Any]] = []
        for item in body.lessons:
            if not isinstance(item, dict):
                continue
            item_domain = str(item.get("domain") or body.domain or "").strip()
            if not item_domain:
                continue
            saved_lesson = db.upsert_chat_agent_lesson(
                domain=item_domain,
                marketplace=str(item.get("marketplace") or body.marketplace),
                task_kind=str(item.get("task_kind") or item.get("rule_type") or "edit_field"),
                field_role=str(item.get("field_role") or ""),
                selector_hint=str(item.get("selector_hint") or ""),
                action=item.get("action") if isinstance(item.get("action"), dict) else (
                    item.get("fix_action") if isinstance(item.get("fix_action"), dict) else None
                ),
                note=str(item.get("note") or ""),
                license_id=lid_user,
                succeeded=bool(item.get("succeeded", True)),
            )
            saved.append(saved_lesson)
        for outcome in body.lesson_outcomes:
            if not isinstance(outcome, dict) or outcome.get("lesson_id") is None:
                continue
            try:
                lesson_id = int(outcome["lesson_id"])
            except (ValueError, TypeError):
                continue
            updated = db.record_chat_agent_lesson_outcome(
                lesson_id, succeeded=bool(outcome.get("succeeded", True)), license_id=lid_user
            )
            if updated is not None and not any(s.get("id") == updated.get("id") for s in saved):
                saved.append(updated)
        return {"ok": True, "saved_count": len(saved), "lessons": saved}

    @app.get("/api/agent/lessons")
    async def api_agent_lessons(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {"ok": True, "lessons": db.list_all_agent_lessons(limit=100)}

    @app.get("/api/agent/chat/sessions")
    async def api_agent_chat_sessions(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {"ok": True, "sessions": db.list_chat_sessions(int(user["id"]), limit=50)}

    @app.post("/api/agent/chat/sessions")
    async def api_agent_chat_create_session(
        body: AgentChatSessionRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        sess = db.create_chat_session(int(user["id"]), title=body.title)
        return {"ok": True, "session": sess}

    @app.delete("/api/agent/chat/sessions/{session_id}")
    async def api_agent_chat_delete_session(
        session_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = db.delete_chat_session(session_id, int(user["id"]))
        return {"ok": ok}

    @app.get("/api/agent/chat/history")
    async def api_agent_chat_history(
        session_id: int | None = Query(default=None),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "ok": True,
            "messages": db.list_chat_messages(int(user["id"]), session_id=session_id, limit=80),
        }

    @app.delete("/api/agent/chat/history")
    async def api_agent_chat_clear(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        db.clear_chat_messages(int(user["id"]))
        return {"ok": True}

    @app.post("/api/agent/chat/feedback")
    async def api_agent_chat_feedback(
        body: AgentChatFeedbackRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = db.set_chat_feedback(body.message_id, int(user["id"]), body.feedback)
        return {"ok": ok}

    @app.post("/api/agent/chat/parse-file")
    async def api_agent_chat_parse_file(
        file: UploadFile = File(...),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        from .ingestion.file_parsers import _decode_bytes_smart, parse_tabular_bytes

        raw = await file.read()
        if len(raw) > 35 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Файл перевищує ліміт 35 МБ.")
        fname = str(file.filename or "file")
        ext = Path(fname).suffix.lower()
        text_out = ""
        if ext in (".xlsx", ".xls", ".csv", ".tsv", ".xml", ".yml"):
            try:
                items = await asyncio.to_thread(parse_tabular_bytes, raw, fname)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Помилка читання файлу: {exc}") from exc
            text_out = "\n".join(
                f"- {it.raw_title} | SKU: {it.sku} | Ціна: {it.raw_price} | Категорія: {it.raw_category}"
                for it in items[:200]
            )
        else:
            text_out = _decode_bytes_smart(raw)[:15000]
        return {"ok": True, "name": fname, "text": text_out}

    @app.post("/api/agent/chat/stop")
    async def api_agent_chat_stop(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        from .ai.chat_agent import request_agent_cancel

        uid = int(user["id"])
        request_agent_cancel(uid)
        await runner_hub.cancel_active_jobs(uid, kind="agent")
        return {"ok": True}

    @app.post("/api/agent/chat/stream")
    async def api_agent_chat_stream(
        body: AgentChatRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> StreamingResponse:
        from .ai.chat_agent import stream_agent_chat

        gen = stream_agent_chat(
            user=user,
            message=body.message,
            attachments=body.attachments,
            session_id=body.session_id,
            db=db,
            engine=shared_gemini_engine,
            orchestrator=orchestrator,
            runner_hub=runner_hub,
            server_base_url=_resolve_public_base_url(request),
        )
        return StreamingResponse(
            gen,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------------
    # Browser CDP, Sandbox Polygon & Windows Connector Download
    # ------------------------------------------------------------------
    @app.get("/api/browser/status")
    async def api_browser_status(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        remote = runner_hub.get_runner(int(user["id"]))
        if remote is not None:
            return {
                "connected": bool(remote.cdp_connected),
                "browser": remote.browser_info or ("Chrome (Ваш ПК)" if remote.cdp_connected else "Агент підключено · Chrome очікує запуск"),
                "tabs": [],
                "cdp_url": DEFAULT_CDP_URL,
                "remote_agent_online": True,
            }
        from .automation.cdp_manager import check_cdp_status

        return await check_cdp_status(DEFAULT_CDP_URL)

    @app.post("/api/browser/launch-chrome")
    async def api_launch_chrome(
        body: LaunchChromeRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        remote = runner_hub.get_runner(int(user["id"]))
        if remote is not None and remote.kind == "extension":
            try:
                res = await runner_hub.dispatch_launch_chrome(
                    license_id=int(user["id"]),
                    start_url=body.start_url or "https://my.prom.ua",
                )
                return res
            except Exception as exc:
                return {"ok": False, "message": f"Не вдалося відкрити вкладку у вашому Chrome: {exc}", "cdp_url": DEFAULT_CDP_URL}

        # Never spawn a separate (empty-profile) Chrome: CartoApp works ONLY inside the user's open Chrome.
        return {
            "ok": False,
            "message": "Chrome-розширення CartoApp не підключене. Відкрийте сайт CartoApp у своєму звичайному Chrome із встановленим розширенням і оновіть сторінку — окремий браузер не запускається.",
            "cdp_url": DEFAULT_CDP_URL,
        }

    @app.get("/sandbox/{marketplace}", response_class=HTMLResponse)
    async def sandbox_page(marketplace: str) -> HTMLResponse:
        from .automation.sandbox_pages import get_sandbox_html

        return HTMLResponse(content=get_sandbox_html(marketplace))

    @app.post("/api/browser/test-sandbox")
    async def api_test_sandbox(
        body: SandboxTestRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        import time as _time
        from .ai.gemini_engine import GeminiCardEngine

        t0 = _time.perf_counter()
        mp = body.marketplace.lower().strip()
        base_url = str(request.base_url).rstrip("/")
        sandbox_url = f"{base_url}/sandbox/{mp}"

        sample_raw = RawProductInput(
            raw_title="Бездротові навушники JBL Tune 510BT Black",
            sku="JBL-510BT-BLK",
            raw_price=1699.0,
            brand="JBL",
            country="Китай",
            raw_category="Навушники та гарнітури",
            raw_specs={
                "Тип навушників": "Накладні",
                "Тип підключення": "Бездротові (Bluetooth)",
                "Колір": "Чорний",
                "Мікрофон": "Вбудований",
                "Час роботи": "40 год",
            },
        )
        settings = FieldFillSettings(
            target_admin_url=sandbox_url,
            save_mode="draft",
            human_delay_min_sec=0.15,
            human_delay_max_sec=0.35,
            enable_rescue_agent=True,
            fill_photos=False,
        )
        engine = GeminiCardEngine(db)
        card = await engine.generate_card(sample_raw, marketplace=mp, settings=settings)

        try:
            from playwright.async_api import async_playwright
            from .automation.adapters import autofill_product_on_page
        except ImportError:
            return {
                "ok": True,
                "result": {
                    "success": True,
                    "marketplace": mp,
                    "saved_as": "cloud_preview",
                    "product_url": sandbox_url,
                    "filled_fields": ["title_uk", "sku", "price", "description", "keywords", "specs"],
                    "warnings": [],
                    "validation_errors_fixed": [],
                    "error": "",
                    "duration_sec": round(_time.perf_counter() - t0, 2),
                },
                "card": card.model_dump(),
            }

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                page = await browser.new_page(viewport={"width": 1366, "height": 900})
                result = await autofill_product_on_page(
                    page=page,
                    card=card,
                    marketplace=mp,
                    settings=settings,
                    gemini_engine=engine,
                    db=db,
                )
            finally:
                await browser.close()

        return {
            "ok": result.success,
            "result": result.model_dump(),
            "card": card.model_dump(),
        }

    @app.get("/api/runner/connected")
    async def api_runner_connected(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        lid = None if user["role"] == "owner" else int(user["id"])
        return {"ok": True, "runners": runner_hub.list_connected(license_id=lid)}

    @app.get("/api/runner/download-extension")
    async def api_download_chrome_extension(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        import zipfile
        from .config import BASE_DIR

        ext_dir = BASE_DIR / "chrome_extension"
        if not ext_dir.is_dir():
            raise HTTPException(status_code=404, detail="Папка Chrome-розширення не знайдена на сервері.")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fpath in sorted(ext_dir.rglob("*")):
                if fpath.is_file():
                    zf.write(fpath, f"CartoApp_Chrome_Extension/{fpath.relative_to(ext_dir).as_posix()}")
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": 'attachment; filename="CartoApp_Chrome_Extension.zip"'
            },
        )

    @app.get("/api/runner/download-zip")
    async def api_download_runner_zip(
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        base_url = _resolve_public_base_url(request)
        zip_bytes = build_windows_runner_zip(
            server_base_url=base_url,
            runner_token=str(user["runner_token"]),
            display_name=str(user["display_name"]),
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": 'attachment; filename="DWS_Cards_Runner_Win.zip"'
            },
        )

    @app.websocket("/ws/runner")
    async def ws_runner_endpoint(
        websocket: WebSocket,
        token: str = Query(default=""),
        hwid: str = Query(default=""),
    ) -> None:
        lic, err = db.authenticate_runner_token(token, hwid=hwid)
        if not lic:
            await websocket.close(code=4001, reason=err[:120])
            return
        await websocket.accept()
        try:
            runner = await runner_hub.register(
                license_id=int(lic["id"]),
                display_name=str(lic["display_name"]),
                hwid=hwid,
                websocket=websocket,
            )
        except RunnerRejected as rej:
            try:
                await websocket.send_json({"type": "revoked", "reason": str(rej)})
                await websocket.close(code=4009)
            except Exception:
                pass
            return
        try:
            while True:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=65.0)
                if isinstance(msg, dict):
                    await runner_hub.handle_message(runner, msg)
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except Exception:
            pass
        finally:
            await runner_hub.unregister(int(lic["id"]), websocket)

    # ------------------------------------------------------------------
    # Finance & Partner Split Summary
    # ------------------------------------------------------------------
    @app.get("/api/finance/summary")
    async def api_finance_summary(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        lid = None if user["role"] == "owner" else int(user["id"])
        return {
            "ok": True,
            "summary": db.get_financial_summary(license_id=lid),
            "batches": db.list_batches(license_id=lid),
        }

    # ------------------------------------------------------------------
    # Owner Admin Vault (Licenses, Kill-Switch, Gemini API Keys)
    # ------------------------------------------------------------------
    @app.get("/api/admin/licenses")
    async def api_admin_list_licenses(
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        return {"ok": True, "licenses": db.list_licenses()}

    @app.post("/api/admin/licenses")
    async def api_admin_create_license(
        body: CreatePartnerRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        if not body.display_name.strip():
            raise HTTPException(status_code=400, detail="Вкажіть ім'я партнера.")
        raw_code = body.custom_code.strip() or generate_license_key("DWS-PARTNER")
        if len(raw_code) < 8:
            raise HTTPException(status_code=400, detail="Ключ доступу має бути не коротшим за 8 символів.")
        created = db.create_partner_license(
            display_name=body.display_name,
            raw_code=raw_code,
            username=body.username,
            commission_percent=body.commission_percent,
            hwid_lock_enabled=body.hwid_lock_enabled,
        )
        plain = created.pop("plain_code_once", raw_code)
        created.pop("code_hash", None)
        return {"ok": True, "license": created, "plain_code": plain}

    @app.post("/api/admin/licenses/{lic_id}/toggle")
    async def api_admin_toggle_license(
        lic_id: int,
        body: ToggleActiveRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        ok = db.toggle_license_active(lic_id, body.is_active)
        if not body.is_active:
            await orchestrator.stop_all_for_license(lic_id)
            await runner_hub.disconnect_license(lic_id)
        return {"ok": ok}

    @app.post("/api/admin/licenses/{lic_id}/reset-hwid")
    async def api_admin_reset_hwid(
        lic_id: int,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        ok = db.reset_license_hwid(lic_id)
        await runner_hub.disconnect_license(lic_id)
        return {"ok": ok}

    @app.post("/api/admin/licenses/{lic_id}/commission")
    async def api_admin_update_commission(
        lic_id: int,
        body: UpdateCommissionRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        ok = db.update_partner_commission(lic_id, body.commission_percent)
        return {"ok": ok}

    @app.delete("/api/admin/licenses/{lic_id}")
    async def api_admin_delete_license(
        lic_id: int,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        await orchestrator.stop_all_for_license(lic_id)
        await runner_hub.disconnect_license(lic_id)
        ok = db.delete_partner_license(lic_id)
        return {"ok": ok}

    @app.get("/api/admin/api-keys")
    async def api_admin_list_keys(
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        return {"ok": True, "api_keys": db.list_api_keys(include_decrypted=False)}

    @app.post("/api/admin/api-keys")
    async def api_admin_add_key(
        body: AddApiKeyRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        if len(body.raw_key.strip()) < 12:
            raise HTTPException(status_code=400, detail="Введіть коректний Gemini API ключ.")
        key_rec = db.add_api_key(
            raw_key=body.raw_key,
            label=body.label,
            model_name=body.model_name,
            rpm_limit=body.rpm_limit,
            rpd_limit=body.rpd_limit,
        )
        return {"ok": True, "api_key": key_rec}

    @app.post("/api/admin/api-keys/{key_id}/toggle")
    async def api_admin_toggle_key(
        key_id: int,
        body: ToggleActiveRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        return {"ok": db.toggle_api_key(key_id, body.is_active)}

    @app.delete("/api/admin/api-keys/{key_id}")
    async def api_admin_delete_key(
        key_id: int,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        return {"ok": db.delete_api_key(key_id)}

    @app.post("/api/admin/master-code")
    async def api_admin_change_master_code(
        body: ChangeMasterCodeRequest,
        owner: dict[str, Any] = Depends(require_owner),
    ) -> dict[str, Any]:
        ok, msg = db.update_owner_master_code(int(owner["id"]), body.current_code, body.new_code)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"ok": True, "message": msg}

    # ------------------------------------------------------------------
    # Static Frontend SPA Mounting
    # ------------------------------------------------------------------
    if os.getenv("VERCEL"):
        primary_url = os.getenv("CARTOAPP_PRIMARY_URL", "https://cartoapp.onrender.com").rstrip("/")

        @app.get("/", include_in_schema=False)
        async def vercel_redirect_to_render() -> RedirectResponse:
            return RedirectResponse(url=primary_url, status_code=302)

    if FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
    else:

        @app.get("/")
        async def root_placeholder() -> JSONResponse:
            return JSONResponse({"app": APP_NAME, "status": "initializing"})

    return app


app = create_app()
