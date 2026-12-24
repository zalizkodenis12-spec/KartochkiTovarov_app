"""
CartoApp In-App AI Agent (Gemini-like Chat + Live Tool Execution + Browser Vision Control).

Streams SSE events:
  - {"type": "thinking"}
  - {"type": "tool", "label": "..."}
  - {"type": "delta", "text": "..."}
  - {"type": "done", "message": {...}}
  - {"type": "error", "error": "..."}
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
from typing import TYPE_CHECKING, Any, AsyncIterator

from google import genai
from google.genai import types

if TYPE_CHECKING:
    from ..db import Database
    from ..orchestrator import BatchOrchestrator
    from ..runner_hub import RunnerHub
    from .gemini_engine import GeminiCardEngine

_ACTIVE_CANCELS: set[int] = set()


def request_agent_cancel(user_id: int) -> None:
    _ACTIVE_CANCELS.add(int(user_id))


def _build_tools() -> list[types.Tool]:
    decls = [
        types.FunctionDeclaration(
            name="list_batches",
            description="Повертає список останніх партій користувача (id, назва, маркетплейс, статус, скільки готово/помилок).",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="get_batch_details",
            description="Отримує деталі партії: налаштування, останні логи і список товарів зі статусами та помилками.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "batch_id": types.Schema(type=types.Type.INTEGER, description="ID партії"),
                },
                required=["batch_id"],
            ),
        ),
        types.FunctionDeclaration(
            name="control_batch",
            description="Керування партією: 'start' (запустити/відновити), 'pause' (пауза), 'retry_failed' (повернути помилкові в чергу).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "batch_id": types.Schema(type=types.Type.INTEGER),
                    "action": types.Schema(type=types.Type.STRING, enum=["start", "pause", "retry_failed"]),
                },
                required=["batch_id", "action"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_browser_status",
            description="Перевіряє, чи підключене Chrome-розширення CartoApp у браузері користувача.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="run_browser_task",
            description=(
                "Виконує завдання прямо в живому браузері Chrome користувача за допомогою ЗОРУ (скріншоти + кліки/введення). "
                "Використовуй, коли треба відкрити кабінет, змінити категорію/опис/характеристики товару, додати фото чи перевірити сторінку."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "goal": types.Schema(
                        type=types.Type.STRING,
                        description="Чітка інструкція, що саме зробити на сторінці (українською).",
                    ),
                    "start_url": types.Schema(
                        type=types.Type.STRING,
                        description="URL, який треба відкрити (необов'язково, якщо вже відкрито потрібну вкладку).",
                    ),
                    "marketplace": types.Schema(
                        type=types.Type.STRING,
                        description="Назва маркетплейсу: shafa, prom, rozetka, zakupka, olx, horoshop, bigl, opencart, universal.",
                    ),
                    "product_query": types.Schema(
                        type=types.Type.STRING,
                        description="Назва (або частина назви) конкретного товару, який треба знайти й відкрити у списку товарів маркетплейсу (без зайвих слів).",
                    ),
                    "field_updates_json": types.Schema(
                        type=types.Type.STRING,
                        description='JSON-обʼєкт пар "Назва поля": "Значення" для миттєвого скрипта (напр. {"Гарантийный срок": "1 мес.", "Собственное производство": "true", "Состояние": "новый", "Страна производства": "Україна", "Наличие": "Под заказ", "Срок доставки": "3"}).',
                    ),
                    "save_after": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="true, якщо після заповнення/змін потрібно зберегти картку товару.",
                    ),
                },
                required=["goal"],
            ),
        ),
    ]
    return [types.Tool(function_declarations=decls)]


_MARKETPLACE_CABINET_URLS: dict[str, str] = {
    "zakupka": "https://zakupka.com/cabinet/tovary-foto/",
    "prom": "https://my.prom.ua/cms/product",
    "bigl": "https://my.prom.ua/cms/product",
    "rozetka": "https://seller.rozetka.com.ua/main/goods",
    "olx": "https://www.olx.ua/uk/myaccount/",
    "shafa": "https://shafa.ua/uk/my/clothes",
    "horoshop": "https://admin.horoshop.ua/",
}


def _infer_marketplace(text: str, fallback_mp: str = "universal") -> str:
    low = (text or "").lower()
    if any(k in low for k in ("zakupka", "закупк")):
        return "zakupka"
    if any(k in low for k in ("shafa", "шаф")):
        return "shafa"
    if any(k in low for k in ("rozetka", "розетк")):
        return "rozetka"
    if any(k in low for k in ("olx", "олх")):
        return "olx"
    if any(k in low for k in ("bigl", "бігл")):
        return "bigl"
    if any(k in low for k in ("prom.ua", "пром", "my.prom")):
        return "prom"
    if any(k in low for k in ("horoshop", "хорошоп")):
        return "horoshop"
    if "opencart" in low:
        return "opencart"
    return fallback_mp


async def _generate_with_retry(client: genai.Client, model: str, contents: Any, config: Any) -> Any:
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            return await asyncio.to_thread(
                client.models.generate_content,
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            err_l = str(exc).lower()
            is_transient = any(
                tok in err_l
                for tok in ("503", "unavailable", "high demand", "504", "deadline", "overloaded")
            )
            if is_transient and attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last_exc  # type: ignore[misc]


async def _exec_tool(
    name: str,
    args: dict[str, Any],
    user_id: int,
    is_owner: bool,
    db: "Database",
    orchestrator: "BatchOrchestrator",
    runner_hub: "RunnerHub",
    user_message: str = "",
    server_base_url: str = "",
) -> tuple[str, dict[str, Any]]:
    if name == "list_batches":
        rows = db.list_batches(license_id=None if is_owner else user_id)[:25]
        slim = [
            {
                "id": b["id"],
                "title": b["title"],
                "marketplace": b["marketplace"],
                "status": b["status"],
                "target_admin_url": str((b.get("settings") or {}).get("target_admin_url") or ""),
                "total": b["total_items"],
                "done": b["done_items"],
                "failed": b["failed_items"],
            }
            for b in rows
        ]
        return "Переглядаю список партій", {"batches": slim}

    if name == "get_batch_details":
        bid = int(args.get("batch_id") or 0)
        b = db.get_batch(bid)
        if not b or (not is_owner and int(b["license_id"]) != user_id):
            return f"Партію #{bid} не знайдено", {"error": "Партію не знайдено або немає доступу."}
        logs = db.get_batch_logs(bid, limit=40)
        prods = db.list_batch_products(bid, limit=40)
        slim_prods = [
            {
                "seq": p["seq_num"],
                "title": (p.get("generated") or {}).get("title_uk") or p.get("raw_title"),
                "status": p["status"],
                "error": p.get("error_message") or "",
            }
            for p in prods
        ]
        return f"Читаю логи та товари партії #{bid}", {
            "batch": {
                "id": b["id"],
                "title": b["title"],
                "marketplace": b["marketplace"],
                "status": b["status"],
                "target_admin_url": str((b.get("settings") or {}).get("target_admin_url") or ""),
            },
            "logs": [{"level": l["level"], "msg": l["message"]} for l in logs[-25:]],
            "products": slim_prods,
        }

    if name == "control_batch":
        bid = int(args.get("batch_id") or 0)
        act = str(args.get("action") or "")
        b = db.get_batch(bid)
        if not b or (not is_owner and int(b["license_id"]) != user_id):
            return f"Партію #{bid} не знайдено", {"error": "Партію не знайдено."}
        if act == "start":
            await orchestrator.start_batch(bid, server_base_url=server_base_url)
            return f"Запускаю партію #{bid}", {"ok": True, "status": "running"}
        if act == "pause":
            await orchestrator.pause_batch(bid)
            return f"Ставлю партію #{bid} на паузу", {"ok": True, "status": "paused"}
        if act == "retry_failed":
            cnt = db.reset_failed_products(bid)
            return f"Повертаю помилкові товари партії #{bid} ({cnt})", {"ok": True, "reset_count": cnt}
        return "Невідома дія", {"error": "Невідома дія"}

    if name == "get_browser_status":
        runner = runner_hub.get_runner(user_id)
        if runner and runner.kind == "extension":
            return "Перевіряю підключення Chrome", {
                "connected": True,
                "browser": runner.browser_info,
                "display_name": runner.display_name,
                "open_tabs": list(getattr(runner, "open_tabs", []) or []),
            }
        return "Перевіряю підключення Chrome", {"connected": False, "error": "Chrome-розширення не підключене."}

    if name == "run_browser_task":
        goal = str(args.get("goal") or "").strip()
        start_url = str(args.get("start_url") or "").strip()
        mp = str(args.get("marketplace") or "universal").strip().lower()
        product_query = str(args.get("product_query") or "").strip()
        save_after = bool(args.get("save_after", False))
        field_updates: dict[str, Any] = {}
        raw_fu = args.get("field_updates_json") or args.get("field_updates")
        if isinstance(raw_fu, dict):
            field_updates = raw_fu
        elif isinstance(raw_fu, str) and raw_fu.strip():
            try:
                parsed_fu = json.loads(raw_fu)
                if isinstance(parsed_fu, dict):
                    field_updates = parsed_fu
            except Exception:
                pass
        if not save_after and re.search(r"(зберег|сохран|опублік|опублик|закри|выйт|вийти)", goal, re.I):
            save_after = True
        has_explicit_url_in_user = bool(re.search(r"https?://", user_message or "", re.I))
        has_explicit_url = start_url.lower().startswith(("http://", "https://"))
        is_web_search = bool(
            re.search(
                r"(?:в\s+(?:інтернет|гугл|google|мереж)|пошукай\s+в\s+гугл|google\.com|на\s+сторонн)",
                f"{user_message} {goal}",
                re.I,
            )
        )
        explicit_user_mp = _infer_marketplace(user_message or "", "")
        runner = runner_hub.get_runner(user_id)
        open_tabs = list(getattr(runner, "open_tabs", []) or []) if runner else []
        prefer_open_tab = False

        if not explicit_user_mp and not has_explicit_url_in_user and not is_web_search and open_tabs:
            # User didn't name a marketplace or URL (e.g. "зайди в карточку NFC Facebook") ->
            # ALWAYS override any LLM-guessed marketplace/start_url with the ACTUALLY OPEN seller tab!
            active_tab = next((t for t in open_tabs if t.get("active")), None) or open_tabs[0]
            open_mp = str(active_tab.get("marketplace") or "").strip().lower()
            if open_mp:
                mp = open_mp
                prefer_open_tab = True
                has_explicit_url = False
                start_url = ""
        elif explicit_user_mp:
            mp = explicit_user_mp
        elif not mp or mp == "universal":
            mp = _infer_marketplace(f"{goal} {start_url}", "universal")

        if has_explicit_url:
            # Explicit URL provided (e.g. supplier site, Google, 1688, etc.): keep it and don't hijack with recent batch!
            pass
        elif is_web_search and mp == "universal":
            start_url = "https://www.google.com/"
        else:
            recent_batches = db.list_batches(license_id=None if is_owner else user_id)[:10]
            if (not mp or mp == "universal") and recent_batches:
                mp = str(recent_batches[0].get("marketplace") or "universal").strip().lower()
            # Prefer the exact target_admin_url saved in the batch/log (converting /new/, /create, /add, /edit/123 -> list URL for editing)
            batch_url = ""
            for b in recent_batches:
                if str(b.get("marketplace") or "").lower() == mp:
                    u = str((b.get("settings") or {}).get("target_admin_url") or "").strip()
                    if u.lower().startswith(("http://", "https://")):
                        u_clean = u.split("?", 1)[0].split("#", 1)[0]
                        batch_url = re.sub(
                            r"/(?:new|create|add|add-product|edit(?:/[^/]+)?)/?$",
                            "/",
                            u_clean,
                            flags=re.I,
                        )
                        break
            # Derive the list URL directly from the open tab's subdomain (e.g. deniswebstudio.zakupka.com)!
            open_for_mp = next((t for t in open_tabs if str(t.get("marketplace") or "").lower() == mp), None)
            open_tab_list_url = ""
            if open_for_mp and open_for_mp.get("url"):
                ou = str(open_for_mp["url"]).split("?", 1)[0].split("#", 1)[0]
                open_tab_list_url = re.sub(
                    r"/(?:new|create|add|add-product|edit(?:/[^/]+)?)/?$",
                    "/",
                    ou,
                    flags=re.I,
                )
            start_url = open_tab_list_url or batch_url or _MARKETPLACE_CABINET_URLS.get(mp, "")

        label = f"Виконую в Chrome ({mp}): {goal[:68]}"
        try:
            res = await runner_hub.dispatch_vision_task(
                license_id=user_id,
                goal=goal,
                start_url=start_url,
                marketplace=mp,
                max_steps=6,
                product_query=product_query,
                field_updates=field_updates,
                save_after=save_after,
                prefer_open_tab=prefer_open_tab,
            )
            return label, res
        except Exception as exc:  # noqa: BLE001
            return label, {"ok": False, "error": str(exc)}

    return name, {"error": "Unknown tool"}


def _build_user_parts(message: str, attachments: list[dict[str, Any]]) -> list[types.Part]:
    parts: list[types.Part] = []
    if message:
        parts.append(types.Part.from_text(text=message))
    for att in attachments[:6]:
        name = str(att.get("name") or "file")
        mime = str(att.get("mime") or "")
        b64 = str(att.get("b64") or "").split(",", 1)[-1]
        text_preview = str(att.get("text") or "")
        if mime.startswith("image/") and b64:
            try:
                raw = base64.b64decode(b64, validate=False)
                if len(raw) <= 6_000_000:
                    parts.append(types.Part.from_bytes(data=raw, mime_type=mime))
                    continue
            except Exception:
                pass
        if text_preview:
            parts.append(types.Part.from_text(text=f"\n[Вкладений файл: {name}]\n{text_preview[:15000]}"))
    if not parts:
        parts.append(types.Part.from_text(text="Привіт!"))
    return parts


async def stream_agent_chat(
    *,
    user: dict[str, Any],
    message: str,
    attachments: list[dict[str, Any]],
    session_id: int = 0,
    db: "Database",
    engine: "GeminiCardEngine",
    orchestrator: "BatchOrchestrator",
    runner_hub: "RunnerHub",
    server_base_url: str = "",
) -> AsyncIterator[str]:
    user_id = int(user["id"])
    _ACTIVE_CANCELS.discard(user_id)
    is_owner = str(user.get("role") or "") == "owner"

    # Auto-create session if none provided
    session_obj: dict[str, Any] | None = None
    sid = int(session_id or 0)
    if sid <= 0:
        title_seed = (message or "").strip() or (attachments[0].get("name") if attachments else "") or "Новий чат"
        session_obj = db.create_chat_session(user_id, title=title_seed[:60])
        sid = int(session_obj["id"])

    # Save user message immediately (keep image preview dataUrl so sent thumbnails stay viewable & zoomable!)
    saved_att_meta = []
    for a in attachments[:6]:
        meta: dict[str, Any] = {"name": str(a.get("name") or ""), "mime": str(a.get("mime") or "")}
        raw_b64 = str(a.get("b64") or "")
        if meta["mime"].startswith("image/") and raw_b64 and len(raw_b64) <= 600_000:
            meta["b64"] = raw_b64 if raw_b64.startswith("data:") else f"data:{meta['mime']};base64,{raw_b64}"
        saved_att_meta.append(meta)
    db.add_chat_message(user_id, "user", message, attachments=saved_att_meta, session_id=sid)

    def _sse(obj: dict[str, Any]) -> str:
        return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

    yield _sse({"type": "thinking", "session_id": sid, "session": session_obj})

    # Load recent conversation history for this session
    history_rows = db.list_chat_messages(user_id, session_id=sid, limit=24)
    contents: list[types.Content] = []
    for row in history_rows[:-1]:
        role = "model" if row["role"] == "assistant" else "user"
        if row["content"]:
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=row["content"])]))
    contents.append(types.Content(role="user", parts=_build_user_parts(message, attachments)))

    system_instruction = (
        "Ти — вбудований AI-асистент CartoApp. Спілкуйся українською у спокійному, діловому, експертному тоні "
        "(без зайвих смайликів). Використовуй структурований markdown (жирний шрифт, нумеровані та марковані списки). "
        "Ти маєш доступ до партій, логів і товарів користувача (`list_batches`, `get_batch_details`), а також можеш керувати його відкритим Chrome через `run_browser_task`. "
        "СУВОРІ ПРАВИЛА: "
        "1) НІКОЛИ не пиши «Запускаю виконання у браузері» чи «Зараз зроблю» просто текстом без реального виклику інструмента! "
        "Якщо користувач просить щось зробити на сайті/з карткою/товаром — ОБОВ'ЯЗКОВО одразу виклич інструмент у цьому ж ході. "
        "2) Якщо користувач НЕ назвав маркетплейс явно — спершу перевір `get_browser_status`, щоб побачити `open_tabs` (який кабінет зараз реально відкритий у Chrome, напр. `zakupka`), "
        "і НЕ відкривай навмання `prom` чи інший сайт! За потреби перевір `list_batches` / `get_batch_details`. "
        "3) Викликаючи `run_browser_task`: вказуй `marketplace` (тієї відкритої вкладки або названої користувачем), "
        "`product_query` (точна назва товару, який треба відкрити), `field_updates_json` (точний JSON УСІХ потрібних полів і значень, включно з характеристиками, наявністю та терміном доставки) і `save_after=true`; "
        "якщо ж треба знайти інформацію на сторонньому сайті чи в Google — вказуй `marketplace=\"universal\"` і точний `start_url` того сайту! "
        "4) ЧЕСНІСТЬ: якщо `run_browser_task` повернув `ok=false` або `failed_fields` — чесно скажи користувачу, які поля не вдалося змінити, НЕ вигадуй, що все зроблено! "
        "5) Для правок кількох товарів: якщо користувач попросив змінити 2, 3 чи ВСІ товари — опрацюй їх УСІ ПО ЧЕРЗІ."
    )

    tools = _build_tools()
    actions_log: list[str] = []
    final_text = ""

    candidates = engine._get_candidate_keys()
    if not candidates:
        err_msg = "Не додано жодного активного Gemini API-ключа (вкладка «Захист & API» або `GEMINI_API_KEY`)."
        saved = db.add_chat_message(user_id, "assistant", err_msg, session_id=sid)
        yield _sse({"type": "delta", "text": err_msg})
        yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
        return

    last_exc: Exception | None = None
    succeeded = False
    for key in candidates:
        kid = int(key["id"])
        client = genai.Client(api_key=str(key["plain_key"]), http_options=types.HttpOptions(timeout=30000))
        primary_model = str(key.get("model_name") or "gemini-3.8-flash").strip()
        if primary_model == "gemini-2.5-flash":
            primary_model = "gemini-3.8-flash"
        models_to_try: list[str] = []
        for m in (primary_model, "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash-lite"):
            if m and m not in models_to_try:
                models_to_try.append(m)
        cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            temperature=0.4,
        )
        for model_name in models_to_try:
            round_contents = list(contents)
            round_actions: list[str] = []
            try:
                # Tool-calling loop (up to 60 rounds so bulk edits of 10–100+ items run uninterrupted)
                forced_tool_once = False
                for _round in range(60):
                    if user_id in _ACTIVE_CANCELS:
                        final_text = "Зупинено користувачем."
                        succeeded = True
                        break
                    resp = await _generate_with_retry(
                        client,
                        model=model_name,
                        contents=round_contents,
                        config=cfg,
                    )
                    if user_id in _ACTIVE_CANCELS:
                        final_text = "Зупинено користувачем."
                        succeeded = True
                        break
                    fcalls = list(getattr(resp, "function_calls", None) or [])
                    if not fcalls:
                        draft_txt = (resp.text or "").strip()
                        # If the model promised to run in the browser (or user asked for an action) without calling a tool on round 0,
                        # force a real function_call right now so it NEVER fakes execution!
                        action_intent = bool(
                            re.search(
                                r"(запускаю\s+виконання|виконую\s+в\s+браузер|зараз\s+зробл|переходжу|застосовую)",
                                draft_txt,
                                re.I,
                            )
                            or re.search(
                                r"(зроб|виправ|поміня|змін|відкри|зайд|постав|додай|продовж|картк|товар|характер|наявн|заказ|zakupka|shafa|prom|rozetka|olx)",
                                message or "",
                                re.I,
                            )
                        )
                        if _round == 0 and not forced_tool_once and action_intent:
                            forced_tool_once = True
                            force_cfg = types.GenerateContentConfig(
                                system_instruction=system_instruction,
                                tools=tools,
                                tool_config=types.ToolConfig(
                                    function_calling_config=types.FunctionCallingConfig(mode="ANY")
                                ),
                                temperature=0.3,
                            )
                            resp = await _generate_with_retry(
                                client,
                                model=model_name,
                                contents=round_contents,
                                config=force_cfg,
                            )
                            fcalls = list(getattr(resp, "function_calls", None) or [])
                        if not fcalls:
                            final_text = (resp.text or "").strip()
                            break

                    cand_content = resp.candidates[0].content if resp.candidates else None
                    if cand_content:
                        round_contents.append(cand_content)

                    fn_response_parts: list[types.Part] = []
                    for fc in fcalls:
                        fname = str(fc.name or "")
                        fargs = dict(fc.args or {})
                        label, tool_res = await _exec_tool(
                            fname,
                            fargs,
                            user_id,
                            is_owner,
                            db,
                            orchestrator,
                            runner_hub,
                            user_message=message,
                            server_base_url=server_base_url,
                        )
                        round_actions.append(label)
                        actions_log.append(label)
                        yield _sse({"type": "tool", "label": label})
                        fn_response_parts.append(
                            types.Part.from_function_response(name=fname, response=tool_res)
                        )
                    round_contents.append(types.Content(role="user", parts=fn_response_parts))

                engine._record_success(kid)
                succeeded = True
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                err_l = str(exc).lower()
                if model_name != models_to_try[-1] and any(
                    tok in err_l
                    for tok in ("429", "resource_exhausted", "quota", "404", "not found", "no longer available", "504", "deadline", "503", "unavailable")
                ):
                    continue
                is_transient_503 = any(tok in err_l for tok in ("503", "unavailable", "high demand", "504", "deadline"))
                cd = 5.0 if is_transient_503 else (15.0 if len(candidates) == 1 else 65.0)
                engine._record_failure(kid, cooldown_sec=cd, err_msg=f"ChatAgent: {exc}")
                break
        if succeeded:
            break

    if not succeeded:
        err_txt = f"⚠️ Усі ключі Gemini повернули помилку: {str(last_exc)[:220]}"
        saved = db.add_chat_message(user_id, "assistant", err_txt, actions=actions_log, session_id=sid)
        yield _sse({"type": "delta", "text": err_txt})
        yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
        return

    if not final_text:
        final_text = "Готово! Якщо потрібно щось уточнити — напиши."

    # Stream text in smooth chunks so the user sees real-time typing like Gemini
    chunk_size = 18
    for i in range(0, len(final_text), chunk_size):
        yield _sse({"type": "delta", "text": final_text[i : i + chunk_size]})
        await asyncio.sleep(0.015)

    saved = db.add_chat_message(user_id, "assistant", final_text, actions=actions_log, session_id=sid)
    yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
