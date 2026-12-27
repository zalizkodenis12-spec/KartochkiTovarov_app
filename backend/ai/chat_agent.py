"""
CartoApp AI Agent v6.0 — Isolated Autonomous Marketplace Seller & Browser Controller.
100% isolated from batch autofill (`orchestrator.py` / `autofill_engine.js`):
  - Exact + Fuzzy batch/log lookup (`find_batch_and_logs`)
  - Full product inspection & surgical editing on ALL 6 marketplaces (Prom, Rozetka, Zakupka, OLX, Shafa, Horoshop)
  - Bulk editing across every product in a named batch/log (`bulk_edit_batch_products`)
  - Live marketplace catalog scanner & deterministic duplicate ("двійники") auditor (`scan_marketplace_catalog`)
  - Safe duplicate/product removal (`delete_marketplace_products`)
  - Dedicated agent-only self-learning (`chat_agent_lessons` table — NEVER touches batch autofill memory!)
  - Deep Ukrainian marketplace seller consulting knowledge (`agent_knowledge.py`)
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
from typing import TYPE_CHECKING, Any, AsyncIterator

from google import genai
from google.genai import types

from .agent_knowledge import (
    build_seller_expert_system_prompt,
    find_best_matching_batches,
    find_catalog_duplicates,
    get_marketplace_list_url,
    infer_marketplace_from_text,
)
from .agent_photo_finder import (
    extract_product_donor_context,
    find_exact_extra_photos_for_product,
)

if TYPE_CHECKING:
    from ..db import Database
    from ..orchestrator import BatchOrchestrator
    from ..runner_hub import RunnerHub
    from .gemini_engine import GeminiCardEngine

# Per-user monotonically increasing run token so starting a new run supersedes any previous run
# without accidentally un-cancelling an older turn that is still finishing a tool call!
_ACTIVE_RUN_SEQ: dict[int, int] = {}
_CANCELLED_UP_TO: dict[int, int] = {}
_CHAT_WORKING_MODEL: str = ""


def request_agent_cancel(user_id: int) -> None:
    uid = int(user_id)
    cur = _ACTIVE_RUN_SEQ.get(uid, 0)
    _CANCELLED_UP_TO[uid] = max(_CANCELLED_UP_TO.get(uid, 0), cur)


def _start_agent_run(user_id: int) -> int:
    uid = int(user_id)
    nxt = _ACTIVE_RUN_SEQ.get(uid, 0) + 1
    _ACTIVE_RUN_SEQ[uid] = nxt
    return nxt


def _is_run_cancelled(user_id: int, run_seq: int) -> bool:
    uid = int(user_id)
    if run_seq <= 0:
        return False
    return _CANCELLED_UP_TO.get(uid, 0) >= run_seq or _ACTIVE_RUN_SEQ.get(uid, 0) > run_seq


def _safe_int(val: Any, default: int, lo: int = -10**9, hi: int = 10**9) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        m = re.search(r"-?\d+", str(val).strip())
        if not m:
            return default
        return max(lo, min(hi, int(m.group(0))))
    except Exception:
        return default


def _safe_bool(val: Any, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ("false", "0", "no", "ні", "нет", "off"):
        return False
    if s in ("true", "1", "yes", "так", "да", "on"):
        return True
    return default


def _norm_status_filter(val: Any, default: str = "") -> str:
    if val is None:
        return default
    s = str(val).strip().lower()
    if s in ("all", "*", "усі", "всі", "все"):
        return ""
    return s


def _is_direct_edit_url(url: str) -> bool:
    u = (url or "").strip()
    if not u.startswith("http"):
        return False
    if re.search(r"/(?:create|new|add|adding|add-product)(?:/|\?|$)", u, re.I):
        return False
    return bool(
        re.search(
            r"(?:/(?:edit|update|products?|goods|tovar(?:y-foto)?|clothes|advert|items?)[/=-]?\d+|/\d+/edit|[?&](?:id|product_id|goods_id)=\d+)",
            u,
            re.I,
        )
    )


def _rewrite_create_url_to_list(url: str, mp: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not re.search(r"/(?:create|new|add|adding|add-product)(?:/|\?|$)", u, re.I):
        return u
    m_orig = re.match(r"^(https?://[^/]+)", u)
    if m_orig and mp == "zakupka":
        return f"{m_orig.group(1)}/cabinet/tovary-foto/"
    if m_orig and mp == "horoshop":
        return f"{m_orig.group(1)}/"
    return get_marketplace_list_url(mp) or u


def _build_tools() -> list[types.Tool]:
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="find_batch_and_logs",
                    description=(
                        "Шукає партію/лог користувача в реальному часі за точною або приблизною назвою "
                        "(наприклад '20 товарів на пром', підтримує опечатки!). Повертає знайдену партію, "
                        "УСІ її товари (назва, SKU, ціна, статус, збережений product_url, помилки) та повні логи виконання."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "query": types.Schema(
                                type=types.Type.STRING,
                                description="Назва партії/логу або її ID (напр. '20 товарів на пром' або '17').",
                            ),
                            "status_filter": types.Schema(
                                type=types.Type.STRING,
                                description="Опційно фільтр товарів: '' (усі), 'done', 'error', 'queued'.",
                            ),
                            "limit": types.Schema(
                                type=types.Type.INTEGER,
                                description="Макс. кількість товарів у відповіді (за замовчуванням 100).",
                            ),
                        },
                        required=["query"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="list_batches",
                    description="Отримати список усіх останніх партій товарів користувача (ID, назва, маркетплейс, клієнт, статуси, кількість).",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "limit": types.Schema(type=types.Type.INTEGER, description="Кількість партій (до 50)."),
                        },
                    ),
                ),
                types.FunctionDeclaration(
                    name="get_batch_details",
                    description="Отримати детальні логи та список товарів конкретної партії за batch_id (з URL збережених карток, SKU, цінами, помилками).",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "batch_id": types.Schema(type=types.Type.INTEGER, description="ID партії"),
                            "status_filter": types.Schema(type=types.Type.STRING, description="Опційно: done | error | queued"),
                            "limit": types.Schema(type=types.Type.INTEGER, description="Макс. товарів (за замовчуванням 100)"),
                            "offset": types.Schema(type=types.Type.INTEGER, description="Зсув для пагінації"),
                        },
                        required=["batch_id"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="control_batch",
                    description="Керувати партією: запустити ('start'), поставити на паузу ('pause') або повернути помилкові в чергу ('retry_failed').",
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
                    description="Перевірити підключення Chrome-розширення та побачити відкриті вкладки кабінетів маркетплейсів (open_tabs).",
                    parameters=types.Schema(type=types.Type.OBJECT, properties={}),
                ),
                types.FunctionDeclaration(
                    name="scan_marketplace_catalog",
                    description=(
                        "Сканує живий каталог товарів у відкритому кабінеті маркетплейсу (Prom, Zakupka, Rozetka, OLX, Shafa, Horoshop) "
                        "по сторінках або за пошуковим запитом. Автоматично знаходить ДВІЙНИКІВ (дублікати за назвою/SKU) та повертає "
                        "повний структурований звіт (які товари мають двійники, який оригінал лишити, які дублі видаляти, а які унікальні)."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "marketplace": types.Schema(
                                type=types.Type.STRING,
                                description="prom | zakupka | rozetka | olx | shafa | horoshop | bigl",
                            ),
                            "search_query": types.Schema(
                                type=types.Type.STRING,
                                description="Опційно: пошуковий запит у кабінеті (якщо треба перевірити конкретний товар/бренд). Порожньо = весь каталог.",
                            ),
                            "max_pages": types.Schema(
                                type=types.Type.INTEGER,
                                description="Скільки сторінок каталогу просканувати (1..15, за замовчуванням 6).",
                            ),
                            "find_duplicates": types.Schema(
                                type=types.Type.BOOLEAN,
                                description="Чи запускати автоматичний пошук двійників (за замовчуванням true).",
                            ),
                            "start_url": types.Schema(
                                type=types.Type.STRING,
                                description="Опційно URL списку товарів (якщо нестандартний домен магазину, напр. shop.zakupka.com).",
                            ),
                        },
                    ),
                ),
                types.FunctionDeclaration(
                    name="inspect_marketplace_page",
                    description=(
                        "Прочитати живий стан відкритої сторінки товару (або спершу знайти та відкрити конкретний товар у кабінеті) "
                        "у режимі ТІЛЬКИ ЧИТАННЯ: бачить назву UA/RU, опис, ціну, наявність, видимість, теги та всі характеристики."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "marketplace": types.Schema(type=types.Type.STRING),
                            "product_query": types.Schema(type=types.Type.STRING, description="Назва/SKU товару для відкриття (якщо ще не відкритий)."),
                            "product_url": types.Schema(type=types.Type.STRING, description="Пряме посилання на картку редагування (якщо відоме з логу!)."),
                            "start_url": types.Schema(type=types.Type.STRING),
                        },
                    ),
                ),
                types.FunctionDeclaration(
                    name="edit_marketplace_product",
                    description=(
                        "Відкриває конкретний товар у кабінеті маркетплейсу (за прямим product_url або знаходячи його в каталозі через пошук/пагінацію) "
                        "і виконує БУДЬ-ЯКІ правки: зміна/очищення характеристик (дропдауни, числа, чекбокси, мультиселект [+], кошик '__CLEAR__'), "
                        "зміна наявності + терміну днів, ціни, видимості, назви UA/RU, опису UA/RU, пошукових тегів (додати/замінити/очистити), габаритів, "
                        "плюс Vision-допідстраховка та самонавчання агента. Після правок коректно зберігає картку."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "marketplace": types.Schema(
                                type=types.Type.STRING,
                                description="prom | zakupka | rozetka | olx | shafa | horoshop | bigl | universal",
                            ),
                            "product_query": types.Schema(
                                type=types.Type.STRING,
                                description="Точна назва або SKU товару, який треба відкрити у списку (якщо не передано product_url).",
                            ),
                            "product_url": types.Schema(
                                type=types.Type.STRING,
                                description="Прямий URL редагування товару (напр. з поля product_url у find_batch_and_logs — миттєво відкриває потрібну картку!).",
                            ),
                            "operations_json": types.Schema(
                                type=types.Type.STRING,
                                description=(
                                    "JSON-об'єкт точних правок. Підтримувані ключі: "
                                    "title_uk, title_ru, description_uk, description_ru, price, "
                                    "availability ('in_stock'|'on_order'|'out_of_stock'), preorder_days (int), stock_quantity (int|'__CLEAR__'), "
                                    "visibility ('published'|'draft'|'hidden'), "
                                    "keywords_uk (масив або об'єкт {mode:'add'|'replace'|'clear', items:[...]}), "
                                    "keywords_ru (аналогічно), "
                                    "specs ({'Назва характеристики': 'Значення' або ['опція1','опція2'] для [+] або '__CLEAR__' щоб очистити/прибрати!}), "
                                    "dimensions ({width_cm, height_cm, length_cm, weight_kg}), "
                                    "custom_goal (довільна текстова мета для Vision-допідстраховки)."
                                ),
                            ),
                            "save_after": types.Schema(
                                type=types.Type.BOOLEAN,
                                description="Зберегти картку після внесення правок (за замовчуванням true).",
                            ),
                            "goal": types.Schema(
                                type=types.Type.STRING,
                                description="Короткий опис задачі українською для Vision-страховки та журналу.",
                            ),
                            "start_url": types.Schema(type=types.Type.STRING),
                        },
                        required=["operations_json"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="bulk_edit_batch_products",
                    description=(
                        "Масове редагування УСІХ (або відфільтрованих) товарів із конкретної партії/логу за її назвою або ID! "
                        "Автоматично відкриває кожен товар по черзі (за product_url або пошуком по назві), застосовує operations_json, "
                        "зберігає картку і переходить до наступного. Ідеально для завдань на кшталт 'у лозі 20 товарів на пром поміняй наявність/характеристику/теги'."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "batch_query": types.Schema(
                                type=types.Type.STRING,
                                description="Назва партії/логу (підтримує неточну назву) або її числовий ID.",
                            ),
                            "operations_json": types.Schema(
                                type=types.Type.STRING,
                                description="JSON-об'єкт правок (такий самий формат як у edit_marketplace_product).",
                            ),
                            "status_filter": types.Schema(
                                type=types.Type.STRING,
                                description="Які товари з партії правити: 'done' (за замовчуванням — вже створені) або '' (усі).",
                            ),
                            "max_items": types.Schema(
                                type=types.Type.INTEGER,
                                description="Ліміт товарів за один прохід (1..100, за замовчуванням 50).",
                            ),
                            "save_after": types.Schema(type=types.Type.BOOLEAN),
                            "goal": types.Schema(type=types.Type.STRING),
                        },
                        required=["batch_query", "operations_json"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="delete_marketplace_products",
                    description=(
                        "Безпечно видаляє вказані товари (наприклад, знайдені двійники) у живому кабінеті маркетплейсу "
                        "із підтвердженням діалогу видалення та перевіркою зникнення зі списку."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "marketplace": types.Schema(type=types.Type.STRING),
                            "targets_json": types.Schema(
                                type=types.Type.STRING,
                                description="JSON-масив цілей для видалення: [{\"id\":\"...\", \"url\":\"...\", \"title\":\"...\", \"sku\":\"...\"}]",
                            ),
                            "start_url": types.Schema(type=types.Type.STRING),
                        },
                        required=["targets_json"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="find_and_add_product_photos",
                    description=(
                        "Витягує точне джерело фото/інфи товару (`donor_url`, SKU, бренд, уже використані фото) із партії/логу "
                        "(або знаходить точну сторінку саме цього товару на донорах), збирає додаткові чисті студійні фото "
                        "БЕЗ водяних знаків і дублів та завантажує їх прямо у живу картку на маркетплейсі! "
                        "Працює як для 1 товару, так і масово для ВСІХ товарів партії, де мало фоток."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "marketplace": types.Schema(type=types.Type.STRING),
                            "batch_query": types.Schema(
                                type=types.Type.STRING,
                                description="Назва партії/логу (можна приблизну) або ID — щоб витягнути donor_url/SKU або обробити всю партію.",
                            ),
                            "product_query": types.Schema(
                                type=types.Type.STRING,
                                description="Назва або артикул конкретного товару (якщо правимо один товар).",
                            ),
                            "product_url": types.Schema(
                                type=types.Type.STRING,
                                description="Пряме посилання на редагування картки товару (якщо відоме).",
                            ),
                            "donor_url": types.Schema(
                                type=types.Type.STRING,
                                description="Явне посилання на сторінку-донор товару, з якої взяти додаткові фото (якщо вказано).",
                            ),
                            "target_photos": types.Schema(
                                type=types.Type.INTEGER,
                                description="Бажана загальна кількість фото на картці (1..10, за замовчуванням 5).",
                            ),
                            "add_count": types.Schema(
                                type=types.Type.INTEGER,
                                description="Скільки саме ДОДАТКОВИХ фото довантажити зверху (опційно, 1..8).",
                            ),
                            "only_if_fewer_than": types.Schema(
                                type=types.Type.INTEGER,
                                description="Для масової обробки партії: чіпати лише картки, де фото менше цього числа (за замовчуванням 4).",
                            ),
                            "mode": types.Schema(
                                type=types.Type.STRING,
                                description="'add' (за замовчуванням — додати нові до існуючих) або 'replace' (видалити старі й залити нові).",
                            ),
                            "save_after": types.Schema(type=types.Type.BOOLEAN),
                            "start_url": types.Schema(type=types.Type.STRING),
                        },
                    ),
                ),
            ]
        )
    ]


async def _generate_with_retry(
    client: genai.Client,
    *,
    model: str,
    contents: Any,
    config: types.GenerateContentConfig,
    user_id: int = 0,
    run_seq: int = 0,
) -> Any:
    last_exc: Exception | None = None
    for attempt in range(2):
        if run_seq and _is_run_cancelled(user_id, run_seq):
            raise asyncio.CancelledError()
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
            is_transient = any(tok in err_l for tok in ("503", "unavailable", "high demand"))
            if is_transient and attempt < 1:
                await asyncio.sleep(1.2)
                continue
            raise
    raise last_exc  # type: ignore[misc]


def _resolve_marketplace_and_url(
    *,
    requested_mp: str,
    requested_url: str,
    user_message: str,
    user_id: int,
    is_owner: bool,
    db: "Database",
    runner_hub: "RunnerHub",
) -> tuple[str, str, bool]:
    """Resolves marketplace + cabinet list URL intelligently from explicit args, open Chrome tabs, and recent batches."""
    mp = (requested_mp or "").strip().lower()
    start_url = (requested_url or "").strip()

    runner = runner_hub.get_runner(user_id)
    open_tabs = list(getattr(runner, "open_tabs", []) or []) if runner else []
    # Prefer the active tab first when auto-detecting open marketplace
    open_tabs_sorted = sorted(open_tabs, key=lambda t: 0 if t.get("active") else 1)

    msg_mp = infer_marketplace_from_text(user_message)
    if not mp or mp == "universal":
        if start_url:
            mp = infer_marketplace_from_text(start_url) or mp
        if (not mp or mp == "universal") and msg_mp:
            mp = msg_mp
        if (not mp or mp == "universal") and open_tabs_sorted:
            for t in open_tabs_sorted:
                tab_mp = infer_marketplace_from_text(str(t.get("url") or ""))
                if tab_mp:
                    mp = tab_mp
                    break

    # CRITICAL: Never pass a `/create` / `/new/` / `/add` form URL as a catalog list `start_url`!
    if start_url and mp:
        start_url = _rewrite_create_url_to_list(start_url, mp)

    prefer_open_tab = False
    if open_tabs_sorted:
        for t in open_tabs_sorted:
            tu = str(t.get("url") or "")
            if not tu:
                continue
            if mp and infer_marketplace_from_text(tu) == mp:
                prefer_open_tab = True
                if not start_url:
                    # Preserve seller custom subdomain (e.g. deniswebstudio.zakupka.com)
                    m_orig = re.match(r"^(https?://[^/]+)", tu)
                    if m_orig and mp == "zakupka":
                        start_url = f"{m_orig.group(1)}/cabinet/tovary-foto/"
                    elif m_orig and mp == "horoshop":
                        start_url = f"{m_orig.group(1)}/"
                    else:
                        start_url = get_marketplace_list_url(mp) or tu
                break

    if not start_url and mp and mp != "universal":
        # Check recent batch target_admin_url for custom domains (Zakupka / Horoshop)
        recent = db.list_batches(license_id=None if is_owner else user_id)[:20]
        for b in recent:
            if str(b.get("marketplace") or "").lower() == mp:
                bu = str((b.get("settings") or {}).get("target_admin_url") or "").strip()
                if bu.startswith("http"):
                    if mp == "zakupka":
                        m_orig = re.match(r"^(https?://[^/]+)", bu)
                        if m_orig:
                            start_url = f"{m_orig.group(1)}/cabinet/tovary-foto/"
                            break
                    elif mp == "horoshop":
                        start_url = _rewrite_create_url_to_list(bu, mp)
                        break
        if not start_url:
            start_url = get_marketplace_list_url(mp)

    return mp or "universal", start_url, prefer_open_tab


def _format_batch_product_row(p: dict[str, Any]) -> dict[str, Any]:
    gen = p.get("generated") if isinstance(p.get("generated"), dict) else {}
    af = p.get("autofill_result") if isinstance(p.get("autofill_result"), dict) else {}
    raw_imgs = list(p.get("raw_images") or [])
    rem_imgs = list(gen.get("remote_images") or [])
    loc_imgs = list(gen.get("local_images") or [])
    return {
        "id": int(p.get("id") or 0),
        "seq": int(p.get("seq_num") or 0),
        "title_uk": str(gen.get("title_uk") or p.get("raw_title") or ""),
        "title_ru": str(gen.get("title_ru") or ""),
        "raw_title": str(p.get("raw_title") or ""),
        "sku": str(gen.get("sku") or p.get("sku") or ""),
        "donor_url": str(p.get("donor_url") or gen.get("source_url") or ""),
        "photos_saved_count": max(len(loc_imgs), len(rem_imgs), len(raw_imgs)),
        "price": gen.get("price") if gen.get("price") is not None else p.get("raw_price"),
        "availability_status": str(gen.get("availability_status") or p.get("availability_status") or ""),
        "status": str(p.get("status") or ""),
        "product_url": str(af.get("product_url") or ""),
        "filled_fields_count": len(af.get("filled_fields") or []) if isinstance(af.get("filled_fields"), list) else 0,
        "warnings": list(af.get("warnings") or [])[:5],
        "error": str(p.get("error_message") or ""),
    }


def _parse_json_arg(raw_str: str, default: Any) -> Any:
    s = (raw_str or "").strip()
    if not s:
        return default
    try:
        return json.loads(s)
    except Exception:
        return default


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
    engine: "GeminiCardEngine | None" = None,
    run_seq: int = 0,
) -> tuple[str, dict[str, Any]]:
    # 1. Exact + Fuzzy Batch & Log Search
    if name == "find_batch_and_logs":
        q = str(args.get("query") or "").strip()
        st_filter = _norm_status_filter(args.get("status_filter"), "")
        lim = _safe_int(args.get("limit"), 100, 1, 200)
        all_batches = db.list_batches(license_id=None if is_owner else user_id)
        matches = find_best_matching_batches(q, all_batches, limit=5)
        if not matches:
            return f"Лог «{q}» не знайдено", {
                "found": False,
                "query": q,
                "available_recent_batches": [
                    {"id": b["id"], "title": b["title"], "marketplace": b["marketplace"], "total": b["total_items"]}
                    for b in all_batches[:15]
                ],
            }
        top = matches[0]
        b = top["batch"]
        bid = int(b["id"])
        logs = db.get_batch_logs(bid, limit=80)
        prods = db.list_batch_products(bid, status_filter=st_filter, limit=lim)
        return f"Знайшов лог #{bid} «{b['title']}» ({top['match_type']}, {top['score']}%)", {
            "found": True,
            "match_type": top["match_type"],
            "match_score": top["score"],
            "batch": {
                "id": bid,
                "title": b["title"],
                "marketplace": b["marketplace"],
                "client_name": b.get("client_name") or "",
                "status": b["status"],
                "total": b["total_items"],
                "done": b["done_items"],
                "failed": b["failed_items"],
                "target_admin_url": str((b.get("settings") or {}).get("target_admin_url") or ""),
            },
            "other_candidates": [
                {"id": m["batch"]["id"], "title": m["batch"]["title"], "score": m["score"]}
                for m in matches[1:4]
            ],
            "products": [_format_batch_product_row(p) for p in prods],
            "logs": [{"level": l["level"], "msg": l["message"]} for l in logs[-50:]],
        }

    # 2. List batches
    if name == "list_batches":
        lim = max(1, min(50, int(args.get("limit") or 40)))
        rows = db.list_batches(license_id=None if is_owner else user_id)[:lim]
        slim = [
            {
                "id": b["id"],
                "title": b["title"],
                "marketplace": b["marketplace"],
                "client_name": b.get("client_name") or "",
                "status": b["status"],
                "target_admin_url": str((b.get("settings") or {}).get("target_admin_url") or ""),
                "total": b["total_items"],
                "done": b["done_items"],
                "failed": b["failed_items"],
            }
            for b in rows
        ]
        return f"Читаю список партій ({len(slim)})", {"batches": slim}

    # 3. Get batch details
    if name == "get_batch_details":
        bid = int(args.get("batch_id") or 0)
        st_filter = str(args.get("status_filter") or "").strip().lower()
        lim = max(1, min(200, int(args.get("limit") or 100)))
        off = max(0, int(args.get("offset") or 0))
        b = db.get_batch(bid)
        if not b or (not is_owner and int(b["license_id"]) != user_id):
            return f"Партію #{bid} не знайдено", {"error": "Партію не знайдено або немає доступу."}
        logs = db.get_batch_logs(bid, limit=80)
        prods = db.list_batch_products(bid, status_filter=st_filter, limit=lim, offset=off)
        return f"Читаю логи та товари партії #{bid} ({len(prods)} шт.)", {
            "batch": {
                "id": b["id"],
                "title": b["title"],
                "marketplace": b["marketplace"],
                "client_name": b.get("client_name") or "",
                "status": b["status"],
                "total": b["total_items"],
                "done": b["done_items"],
                "failed": b["failed_items"],
                "target_admin_url": str((b.get("settings") or {}).get("target_admin_url") or ""),
            },
            "logs": [{"level": l["level"], "msg": l["message"]} for l in logs[-50:]],
            "products": [_format_batch_product_row(p) for p in prods],
        }

    # 4. Control batch
    if name == "control_batch":
        bid = int(args.get("batch_id") or 0)
        act = str(args.get("action") or "")
        b = db.get_batch(bid)
        if not b or (not is_owner and int(b["license_id"]) != user_id):
            return f"Партію #{bid} не знайдено", {"error": "Партію не знайдено."}
        if act == "start":
            if b.get("export_file_path"):
                db.update_batch_status(bid, b["status"], export_file_path="")
            await orchestrator.start_batch(bid, server_base_url=server_base_url)
            return f"Запускаю партію #{bid}", {"ok": True, "status": "running"}
        if act == "pause":
            await orchestrator.pause_batch(bid)
            return f"Ставлю партію #{bid} на паузу", {"ok": True, "status": "paused"}
        if act == "retry_failed":
            cnt = db.reset_failed_products(bid)
            db.update_batch_status(bid, "queued", export_file_path="")
            db.add_batch_log(bid, f"AI-Агент повернув у чергу помилкових товарів: {cnt}.", "info")
            return f"Повертаю помилкові товари партії #{bid} ({cnt})", {"ok": True, "reset_count": cnt}
        return "Невідома дія", {"error": "Невідома дія"}

    # 5. Browser status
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

    # 6. Scan marketplace catalog & find duplicates ("двійники")
    if name == "scan_marketplace_catalog":
        mp, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=str(args.get("marketplace") or ""),
            requested_url=str(args.get("start_url") or ""),
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )
        search_q = str(args.get("search_query") or "").strip()
        max_pages = max(1, min(15, int(args.get("max_pages") or 6)))
        find_dups = bool(args.get("find_duplicates", True))
        try:
            res = await runner_hub.dispatch_agent_command(
                license_id=user_id,
                command="scan_catalog",
                payload={
                    "marketplace": mp,
                    "start_url": start_url,
                    "search_query": search_q,
                    "max_pages": max_pages,
                    "prefer_open_tab": prefer_open_tab,
                },
                timeout_sec=180.0,
            )
            items = list(res.get("items") or []) if isinstance(res, dict) else []
            out: dict[str, Any] = {
                "ok": bool(res and res.get("ok", True)),
                "marketplace": mp,
                "pages_scanned": int(res.get("pages_scanned") or 1) if isinstance(res, dict) else 0,
                "total_items": len(items),
                "url": str(res.get("url") or start_url) if isinstance(res, dict) else start_url,
            }
            if res and res.get("error"):
                out["error"] = res["error"]
            if find_dups and items:
                dup_report = find_catalog_duplicates(items)
                out["duplicate_report"] = dup_report
            else:
                out["items"] = items[:120]
            return f"Проскановано каталог {mp.upper()} ({len(items)} товарів)", out
        except Exception as exc:  # noqa: BLE001
            return "Помилка сканування каталогу", {"ok": False, "error": str(exc)}

    # 7. Inspect live marketplace page (read-only)
    if name == "inspect_marketplace_page":
        mp, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=str(args.get("marketplace") or ""),
            requested_url=str(args.get("start_url") or ""),
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )
        prod_q = str(args.get("product_query") or "").strip()
        prod_url = str(args.get("product_url") or "").strip()
        try:
            res = await runner_hub.dispatch_agent_command(
                license_id=user_id,
                command="inspect_page",
                payload={
                    "marketplace": mp,
                    "start_url": start_url,
                    "product_query": prod_q,
                    "product_url": prod_url,
                    "prefer_open_tab": prefer_open_tab,
                },
                timeout_sec=90.0,
            )
            return f"Оглядаю сторінку ({mp.upper()})", res if isinstance(res, dict) else {"ok": False}
        except Exception as exc:  # noqa: BLE001
            return "Помилка огляду сторінки", {"ok": False, "error": str(exc)}

    # 8. Edit single marketplace product
    if name == "edit_marketplace_product":
        mp, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=str(args.get("marketplace") or ""),
            requested_url=str(args.get("start_url") or ""),
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )
        prod_q = str(args.get("product_query") or "").strip()
        prod_url = str(args.get("product_url") or "").strip()
        ops = _parse_json_arg(str(args.get("operations_json") or "{}"), {})
        if not isinstance(ops, dict) or not ops:
            return "Порожні правки", {"ok": False, "error": "operations_json порожній або некоректний JSON. Вкажіть хоча б одне поле для зміни."}
        save_after = _safe_bool(args.get("save_after"), True)
        goal = str(args.get("goal") or user_message or "Відредагувати картку товару").strip()
        try:
            res = await runner_hub.dispatch_agent_command(
                license_id=user_id,
                command="edit_product",
                payload={
                    "marketplace": mp,
                    "start_url": start_url,
                    "product_query": prod_q,
                    "product_url": prod_url,
                    "operations": ops,
                    "save_after": save_after,
                    "goal": goal,
                    "prefer_open_tab": prefer_open_tab,
                    "max_steps": 10,
                },
                timeout_sec=210.0,
            )
            lbl_target = prod_q[:36] or prod_url[-28:] or mp.upper()
            return f"Редагую товар: {lbl_target}", res if isinstance(res, dict) else {"ok": False}
        except Exception as exc:  # noqa: BLE001
            return "Помилка редагування товару", {"ok": False, "error": str(exc)}

    # 9. Bulk edit ALL products from a named batch/log
    if name == "bulk_edit_batch_products":
        bq = str(args.get("batch_query") or "").strip()
        raw_st = args.get("status_filter")
        st_filter = "done" if raw_st is None else str(raw_st).strip().lower()
        if st_filter in ("all", "*", "усі", "всі"):
            st_filter = ""
        max_items = max(1, min(100, int(args.get("max_items") or 50)))
        save_after = bool(args.get("save_after", True))
        goal = str(args.get("goal") or user_message or "Масове редагування партії").strip()
        ops = _parse_json_arg(str(args.get("operations_json") or "{}"), {})
        if not isinstance(ops, dict) or not ops:
            return "Порожні правки", {"ok": False, "error": "operations_json порожній або некоректний JSON."}

        all_batches = db.list_batches(license_id=None if is_owner else user_id)
        matches = find_best_matching_batches(bq, all_batches, limit=3)
        if not matches:
            return f"Партію «{bq}» не знайдено", {"ok": False, "error": f"Не знайдено партію/лог «{bq}»."}

        batch = matches[0]["batch"]
        bid = int(batch["id"])
        mp = str(batch.get("marketplace") or "prom").lower()
        b_target = str((batch.get("settings") or {}).get("target_admin_url") or "").strip()
        _, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=mp,
            requested_url=b_target,
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )
        prods = db.list_batch_products(bid, status_filter=st_filter, limit=max_items)
        if not prods and st_filter == "done":
            prods = db.list_batch_products(bid, status_filter="", limit=max_items)
        if not prods:
            return f"У партії #{bid} немає товарів", {"ok": False, "error": "У цій партії немає товарів для редагування."}

        succeeded = 0
        failed = 0
        details: list[dict[str, Any]] = []
        cancelled = False
        for p in prods:
            if _is_run_cancelled(user_id, run_seq):
                cancelled = True
                break
            row = _format_batch_product_row(p)
            prod_title = row["title_uk"] or row["raw_title"]
            prod_url = row["product_url"]
            direct_edit_url = prod_url if _is_direct_edit_url(prod_url) else ""
            try:
                r = await runner_hub.dispatch_agent_command(
                    license_id=user_id,
                    command="edit_product",
                    payload={
                        "marketplace": mp,
                        "start_url": start_url,
                        "product_query": prod_title,
                        "product_url": direct_edit_url,
                        "operations": ops,
                        "save_after": save_after,
                        "goal": f"{goal} (Товар #{row['seq']}: {prod_title})",
                        "prefer_open_tab": prefer_open_tab,
                        "max_steps": 8,
                    },
                    timeout_sec=180.0,
                )
                ok_one = bool(r and r.get("ok"))
                if ok_one:
                    succeeded += 1
                else:
                    failed += 1
                details.append(
                    {
                        "seq": row["seq"],
                        "title": prod_title[:70],
                        "ok": ok_one,
                        "applied": (r or {}).get("applied", []),
                        "failed": (r or {}).get("failed", []),
                        "error": (r or {}).get("error", ""),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                failed += 1
                details.append({"seq": row["seq"], "title": prod_title[:70], "ok": False, "error": str(exc)})

        return f"Масове редагування «{batch['title']}»: {succeeded}/{len(prods)} успішно", {
            "ok": (not cancelled) and succeeded > 0 and failed == 0,
            "cancelled": cancelled,
            "partial": succeeded > 0 and (failed > 0 or cancelled),
            "batch_id": bid,
            "batch_title": batch["title"],
            "marketplace": mp,
            "total_processed": len(details),
            "succeeded": succeeded,
            "failed": failed,
            "details": details,
        }

    # 10. Safe duplicate / product deletion
    if name == "delete_marketplace_products":
        mp, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=str(args.get("marketplace") or ""),
            requested_url=str(args.get("start_url") or ""),
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )
        raw_targets = _parse_json_arg(str(args.get("targets_json") or "[]"), [])
        targets = [t for t in raw_targets if isinstance(t, dict)][:50] if isinstance(raw_targets, list) else []
        if not targets:
            return "Не вказано товарів для видалення", {"ok": False, "error": "targets_json порожній або не містить об'єктів."}
        try:
            res = await runner_hub.dispatch_agent_command(
                license_id=user_id,
                command="delete_products",
                payload={
                    "marketplace": mp,
                    "start_url": start_url,
                    "targets": targets,
                    "prefer_open_tab": prefer_open_tab,
                },
                timeout_sec=180.0,
            )
            return f"Видаляю {len(targets)} товар(ів) на {mp.upper()}", res if isinstance(res, dict) else {"ok": False}
        except asyncio.CancelledError:
            return "Видалення зупинено", {"ok": False, "cancelled": True}
        except Exception as exc:  # noqa: BLE001
            return "Помилка видалення товарів", {"ok": False, "error": str(exc)}

    # 11. Donor-source exact product photo finder & live card uploader (single OR whole batch!)
    if name == "find_and_add_product_photos":
        bq = str(args.get("batch_query") or "").strip()
        prod_q = str(args.get("product_query") or "").strip()
        prod_url = str(args.get("product_url") or "").strip()
        explicit_donor = str(args.get("donor_url") or "").strip()
        target_photos = _safe_int(args.get("target_photos"), 5, 1, 10)
        explicit_add_count = _safe_int(args.get("add_count"), 0, 0, 8)
        only_if_fewer = _safe_int(args.get("only_if_fewer_than"), 4, 1, 10)
        photo_mode = "replace" if str(args.get("mode") or "add").strip().lower() == "replace" else "add"
        save_after = _safe_bool(args.get("save_after"), True)
        vision_auditor = getattr(engine, "audit_product_photos_vision", None) if engine is not None else None

        # Gather target product descriptors (either from a matched batch OR single product / open card)
        batch_obj = None
        batch_logs: list[dict[str, Any]] = []
        target_items: list[dict[str, Any]] = []

        if bq:
            all_batches = db.list_batches(license_id=None if is_owner else user_id)
            matches = find_best_matching_batches(bq, all_batches, limit=3)
            if matches:
                batch_obj = matches[0]["batch"]
                bid = int(batch_obj["id"])
                batch_logs = db.get_batch_logs(bid, limit=200)
                db_prods = db.list_batch_products(bid, status_filter="", limit=100)
                if prod_q:
                    # Narrow to the best matching product inside this batch
                    pq_low = prod_q.lower()
                    picked = None
                    for p in db_prods:
                        ctx = extract_product_donor_context(p, batch_logs)
                        if (ctx["sku"] and ctx["sku"].lower() == pq_low) or (pq_low in ctx["title"].lower()) or (pq_low in ctx["raw_title"].lower()):
                            picked = ctx
                            break
                    if picked:
                        if explicit_donor:
                            picked["donor_url"] = explicit_donor
                        if prod_url:
                            picked["product_url"] = prod_url
                        target_items.append(picked)
                else:
                    for p in db_prods:
                        if str(p.get("status") or "") in ("done", "review_needed", "error"):
                            target_items.append(extract_product_donor_context(p, batch_logs))
                    if not target_items:
                        target_items = [extract_product_donor_context(p, batch_logs) for p in db_prods]

        # If no batch was given, try to find matching product in user's recent batches to recover its exact donor_url!
        if not target_items and (prod_q or prod_url):
            recovered_ctx: dict[str, Any] | None = None
            try:
                recent_batches = db.list_batches(license_id=None if is_owner else user_id)[:15]
                pq_low = prod_q.lower()
                for rb in recent_batches:
                    r_prods = db.list_batch_products(int(rb["id"]), status_filter="", limit=100)
                    for rp in r_prods:
                        ctx = extract_product_donor_context(rp)
                        if (prod_url and ctx["product_url"] and ctx["product_url"] == prod_url) or (
                            pq_low and (pq_low in ctx["title"].lower() or pq_low in ctx["raw_title"].lower() or (ctx["sku"] and ctx["sku"].lower() == pq_low))
                        ):
                            recovered_ctx = ctx
                            batch_obj = rb
                            break
                    if recovered_ctx:
                        break
            except Exception:
                recovered_ctx = None

            if recovered_ctx:
                if explicit_donor:
                    recovered_ctx["donor_url"] = explicit_donor
                if prod_url:
                    recovered_ctx["product_url"] = prod_url
                target_items.append(recovered_ctx)
            else:
                target_items.append(
                    {
                        "seq": 1,
                        "title": prod_q,
                        "raw_title": prod_q,
                        "sku": "",
                        "brand": "",
                        "donor_url": explicit_donor,
                        "product_url": prod_url,
                        "existing_urls": [],
                        "existing_local_paths": [],
                    }
                )

        # Fallback: inspect currently open product card in Chrome if user gave neither batch_query nor product_query
        mp_hint = str(args.get("marketplace") or (batch_obj.get("marketplace") if batch_obj else "") or "")
        url_hint = str(args.get("start_url") or ((batch_obj.get("settings") or {}).get("target_admin_url") if batch_obj else "") or "")
        mp, start_url, prefer_open_tab = _resolve_marketplace_and_url(
            requested_mp=mp_hint,
            requested_url=url_hint,
            user_message=user_message,
            user_id=user_id,
            is_owner=is_owner,
            db=db,
            runner_hub=runner_hub,
        )

        if not target_items:
            try:
                insp = await runner_hub.dispatch_agent_command(
                    license_id=user_id,
                    command="inspect_page",
                    payload={"marketplace": mp, "start_url": start_url, "prefer_open_tab": True},
                    timeout_sec=60.0,
                )
                live_title = str((insp or {}).get("title_uk") or (insp or {}).get("title_ru") or "").strip()
                live_sku = str((insp or {}).get("sku") or "").strip()
                live_url = str((insp or {}).get("url") or "").strip()
                live_srcs = list((insp or {}).get("existing_photo_srcs") or [])
                if live_title or explicit_donor:
                    target_items.append(
                        {
                            "seq": 1,
                            "title": live_title,
                            "raw_title": live_title,
                            "sku": live_sku,
                            "brand": "",
                            "donor_url": explicit_donor,
                            "product_url": live_url,
                            "existing_urls": live_srcs,
                            "existing_local_paths": [],
                            "_live_photos_count": int((insp or {}).get("photos_count") or 0),
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                return "Не вдалося визначити товар для фото", {"ok": False, "error": str(exc)}

        if not target_items:
            return "Не вказано товар або партію", {"ok": False, "error": "Вкажіть назву товару, посилання або партію/лог."}

        is_batch_mode = len(target_items) > 1
        succeeded = 0
        skipped_enough = 0
        failed = 0
        details: list[dict[str, Any]] = []

        cancelled = False
        for item in target_items[:50]:
            if _is_run_cancelled(user_id, run_seq):
                cancelled = True
                break
            p_title = item.get("title") or item.get("raw_title") or ""
            p_url = item.get("product_url") or ""
            direct_edit_url = p_url if _is_direct_edit_url(p_url) else ""

            # Inspect live card photo count first (skip if we ALREADY inspected the open tab above!)
            already_inspected = "_live_photos_count" in item
            live_count = int(item.get("_live_photos_count") or 0)
            live_srcs: list[str] = list(item.get("existing_urls") or [])
            if not already_inspected:
                try:
                    insp_live = await runner_hub.dispatch_agent_command(
                        license_id=user_id,
                        command="inspect_page",
                        payload={
                            "marketplace": mp,
                            "start_url": start_url,
                            "product_query": p_title,
                            "product_url": direct_edit_url,
                            "prefer_open_tab": prefer_open_tab,
                        },
                        timeout_sec=75.0,
                    )
                    if isinstance(insp_live, dict) and insp_live.get("ok"):
                        live_count = int(insp_live.get("photos_count") or 0)
                        for s in insp_live.get("existing_photo_srcs") or []:
                            if s and s not in live_srcs:
                                live_srcs.append(s)
                        if insp_live.get("url") and not direct_edit_url:
                            direct_edit_url = str(insp_live["url"])
                        if not p_title and insp_live.get("title_uk"):
                            p_title = str(insp_live["title_uk"])
                except RuntimeError as conn_err:
                    # Chrome disconnected — fail immediately instead of wasting 30s scraping donors!
                    if "не підключене" in str(conn_err).lower():
                        return "Chrome-розширення не підключене", {"ok": False, "error": str(conn_err)}
                except asyncio.CancelledError:
                    cancelled = True
                    break
                except Exception:
                    pass

            if is_batch_mode and photo_mode == "add" and live_count >= only_if_fewer:
                skipped_enough += 1
                details.append({"seq": item.get("seq"), "title": p_title[:65], "status": "skipped_enough_photos", "photos_count": live_count})
                continue

            if photo_mode == "replace":
                need_now = explicit_add_count or target_photos
            elif explicit_add_count:
                need_now = explicit_add_count
            else:
                need_now = max(1, target_photos - live_count)

            # Find exact extra photos from original donor_url FIRST, then exact-product donor search!
            found_res = await find_exact_extra_photos_for_product(
                title=p_title,
                sku=str(item.get("sku") or ""),
                brand=str(item.get("brand") or ""),
                donor_url=str(item.get("donor_url") or ""),
                existing_urls=live_srcs,
                existing_local_paths=list(item.get("existing_local_paths") or []),
                need_count=need_now,
                mode=photo_mode,
                vision_auditor=vision_auditor,
                server_base_url=server_base_url,
            )

            if not found_res.get("ok"):
                failed += 1
                details.append(
                    {
                        "seq": item.get("seq"),
                        "title": p_title[:65],
                        "ok": False,
                        "donor_urls_used": found_res.get("donor_urls_used", []),
                        "error": found_res.get("error") or "Не вдалося знайти додаткові фото цього товару.",
                    }
                )
                continue

            # Upload verified exact-product photos into the live card & save!
            try:
                up_res = await runner_hub.dispatch_agent_command(
                    license_id=user_id,
                    command="edit_product",
                    payload={
                        "marketplace": mp,
                        "start_url": start_url,
                        "product_query": p_title,
                        "product_url": direct_edit_url,
                        "image_urls": found_res.get("image_urls", []),
                        "remote_images": found_res.get("remote_images", []),
                        "max_photos": need_now,
                        "operations": {"photo_mode": photo_mode},
                        "save_after": save_after,
                        "goal": f"Додати {found_res.get('found_count', need_now)} фото для «{p_title[:50]}»",
                        "prefer_open_tab": prefer_open_tab,
                        "max_steps": 6,
                    },
                    timeout_sec=180.0,
                )
                ok_one = bool(up_res and up_res.get("ok"))
                if ok_one:
                    succeeded += 1
                else:
                    failed += 1
                details.append(
                    {
                        "seq": item.get("seq"),
                        "title": p_title[:65],
                        "ok": ok_one,
                        "donor_urls_used": found_res.get("donor_urls_used", []),
                        "photos_found": found_res.get("found_count", 0),
                        "photos_before": (up_res or {}).get("photos_before", live_count),
                        "photos_after": (up_res or {}).get("photos_after"),
                        "saved": bool((up_res or {}).get("saved")),
                        "error": (up_res or {}).get("error", ""),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                failed += 1
                details.append({"seq": item.get("seq"), "title": p_title[:65], "ok": False, "error": str(exc)})

        lbl_out = (
            f"Додав фото: {succeeded}/{len(target_items)} (пропущено достатньо: {skipped_enough})"
            if is_batch_mode
            else f"Фото для «{(target_items[0].get('title') or 'товару')[:32]}»: {'готово' if succeeded else 'помилка'}"
        )
        return lbl_out, {
            "ok": (not cancelled) and (succeeded > 0 or skipped_enough > 0) and failed == 0,
            "cancelled": cancelled,
            "partial": succeeded > 0 and (failed > 0 or cancelled),
            "marketplace": mp,
            "mode": photo_mode,
            "succeeded": succeeded,
            "skipped_enough": skipped_enough,
            "failed": failed,
            "details": details,
        }

    return f"Невідомий інструмент {name}", {"error": f"Unknown tool: {name}"}


def _build_user_parts(message: str, attachments: list[dict[str, Any]]) -> list[types.Part]:
    parts: list[types.Part] = []
    if message.strip():
        parts.append(types.Part.from_text(text=message.strip()))
    for att in attachments[:6]:
        mime = str(att.get("mime") or "")
        name = str(att.get("name") or "file")
        b64 = str(att.get("b64") or "")
        text_preview = str(att.get("text") or "")
        if mime.startswith("image/") and b64:
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                raw = base64.b64decode(b64)
                parts.append(types.Part.from_bytes(data=raw, mime_type=mime))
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
    global _CHAT_WORKING_MODEL
    user_id = int(user["id"])
    run_seq = _start_agent_run(user_id)
    is_owner = str(user.get("role") or "") == "owner"

    def _sse(obj: dict[str, Any]) -> str:
        return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

    session_obj: dict[str, Any] | None = None
    sid = int(session_id or 0)
    if sid <= 0:
        title_seed = (message or "").strip() or (attachments[0].get("name") if attachments else "") or "Новий чат"
        session_obj = db.create_chat_session(user_id, title=title_seed[:60])
        sid = int(session_obj["id"])

    saved_att_meta = []
    for a in attachments[:6]:
        meta: dict[str, Any] = {"name": str(a.get("name") or ""), "mime": str(a.get("mime") or "")}
        raw_b64 = str(a.get("b64") or "")
        if meta["mime"].startswith("image/") and raw_b64 and len(raw_b64) <= 600_000:
            meta["b64"] = raw_b64 if raw_b64.startswith("data:") else f"data:{meta['mime']};base64,{raw_b64}"
        saved_att_meta.append(meta)
    user_msg = db.add_chat_message(user_id, "user", message, attachments=saved_att_meta, session_id=sid)
    user_msg_id = int(user_msg.get("id") or 0)

    yield _sse({"type": "thinking", "session_id": sid, "session": session_obj})

    # Sanitize chat history so Gemini ALWAYS receives valid alternating user/model turns starting with user!
    history_rows = db.list_chat_messages(user_id, session_id=sid, limit=24)
    raw_turns: list[tuple[str, list[types.Part]]] = []
    for row in history_rows:
        if user_msg_id and int(row.get("id") or 0) == user_msg_id:
            continue
        txt = str(row.get("content") or "").strip()
        if not txt:
            continue
        role = "model" if row["role"] == "assistant" else "user"
        raw_turns.append((role, [types.Part.from_text(text=txt)]))
    raw_turns.append(("user", _build_user_parts(message, attachments)))

    # Strip leading model turns & merge consecutive same-role turns (prevents HTTP 400 INVALID_ARGUMENT!)
    while raw_turns and raw_turns[0][0] != "user":
        raw_turns.pop(0)
    contents: list[types.Content] = []
    for role, parts in raw_turns:
        if contents and contents[-1].role == role:
            contents[-1].parts.extend(parts)
        else:
            contents.append(types.Content(role=role, parts=list(parts)))

    system_instruction = build_seller_expert_system_prompt()
    tools = _build_tools()
    actions_log: list[str] = []
    final_text = ""

    try:
        candidates = engine._get_candidate_keys()
        if not candidates:
            err_msg = "Не додано жодного активного Gemini API-ключа (вкладка «Захист & API» або `GEMINI_API_KEY`)."
            saved = db.add_chat_message(user_id, "assistant", err_msg, session_id=sid)
            yield _sse({"type": "delta", "text": err_msg})
            yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
            return

        fake_promise_rx = re.compile(
            r"(запускаю\s+виконання|виконую\s+в\s+браузер|зараз\s+зробл|зараз\s+відкрию|починаю\s+скануван|застосовую\s+змін)",
            re.I,
        )
        # Require imperative action verbs (never bare consulting nouns like "які теги краще на Shafa?")
        action_request_rx = re.compile(
            r"(?<![а-яіїєґa-z])(зроб|виправ|поміня|змін[иі]|відкри[йт]|зайд[иі]|постав|додай|подобавл|довантаж|прибер|видал|проскан|перевір|знайд[иі]\s+(?:двійник|дублікат|лог|парті|фот|товар)|почист|онови|запусти|зупини)",
            re.I,
        )
        consulting_q_rx = re.compile(
            r"(^(?:як\s+|що\s+таке|порад|підкажи|чому\s+|які\s+|скільки\s+)|порадь|що\s+краще|як\s+краще|чим\s+відрізн)",
            re.I,
        )

        # Keep round_contents OUTSIDE key/model loops so mid-turn fallback NEVER re-executes mutating browser tools!
        round_contents = list(contents)
        last_exc: Exception | None = None
        succeeded = False
        cancelled_by_user = False

        for key in candidates:
            kid = int(key["id"])
            client = genai.Client(api_key=str(key["plain_key"]), http_options=types.HttpOptions(timeout=45000))
            primary_model = str(key.get("model_name") or "gemini-2.5-flash").strip()
            if primary_model in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
                primary_model = "gemini-2.5-flash"
            cached_engine_model = str(getattr(engine, "_WORKING_MODEL_CACHE", "") or "").strip()
            models_to_try: list[str] = []
            for m in (_CHAT_WORKING_MODEL, cached_engine_model, primary_model, "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"):
                if m and m not in models_to_try:
                    models_to_try.append(m)
            cfg = types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools,
                temperature=0.35,
            )
            for model_name in models_to_try:
                forced_tool_count = 0
                try:
                    for _round in range(60):
                        if _is_run_cancelled(user_id, run_seq):
                            final_text = "Зупинено користувачем."
                            cancelled_by_user = True
                            succeeded = True
                            break

                        # Stream SSE keepalive comment every 10s while waiting for Gemini response
                        gen_task = asyncio.create_task(
                            _generate_with_retry(
                                client,
                                model=model_name,
                                contents=round_contents,
                                config=cfg,
                                user_id=user_id,
                                run_seq=run_seq,
                            )
                        )
                        while not gen_task.done():
                            done_set, _ = await asyncio.wait({gen_task}, timeout=10.0)
                            if not done_set:
                                if _is_run_cancelled(user_id, run_seq):
                                    gen_task.cancel()
                                    break
                                yield ": ping\n\n"
                        if _is_run_cancelled(user_id, run_seq):
                            final_text = "Зупинено користувачем."
                            cancelled_by_user = True
                            succeeded = True
                            break
                        resp = await gen_task
                        _CHAT_WORKING_MODEL = model_name
                        engine._record_success(kid)

                        fcalls = list(getattr(resp, "function_calls", None) or [])
                        if not fcalls:
                            draft_txt = (resp.text or "").strip()
                            msg_clean = (message or "").strip()
                            looks_like_fake_promise = (not actions_log) and bool(fake_promise_rx.search(draft_txt))
                            first_turn_needs_action = (
                                _round == 0
                                and not actions_log
                                and bool(action_request_rx.search(msg_clean))
                                and not bool(consulting_q_rx.search(msg_clean))
                            )
                            if forced_tool_count < 2 and (looks_like_fake_promise or first_turn_needs_action):
                                forced_tool_count += 1
                                force_cfg = types.GenerateContentConfig(
                                    system_instruction=system_instruction,
                                    tools=tools,
                                    tool_config=types.ToolConfig(
                                        function_calling_config=types.FunctionCallingConfig(mode="ANY")
                                    ),
                                    temperature=0.25,
                                )
                                resp = await _generate_with_retry(
                                    client,
                                    model=model_name,
                                    contents=round_contents,
                                    config=force_cfg,
                                    user_id=user_id,
                                    run_seq=run_seq,
                                )
                                if _is_run_cancelled(user_id, run_seq):
                                    final_text = "Зупинено користувачем."
                                    cancelled_by_user = True
                                    succeeded = True
                                    break
                                fcalls = list(getattr(resp, "function_calls", None) or [])
                            if not fcalls:
                                final_text = (resp.text or "").strip()
                                break

                        cand_content = resp.candidates[0].content if resp.candidates else None
                        if not cand_content:
                            final_text = (resp.text or "").strip()
                            break
                        round_contents.append(cand_content)

                        fn_response_parts: list[types.Part] = []
                        for fc in fcalls:
                            if _is_run_cancelled(user_id, run_seq):
                                cancelled_by_user = True
                                break
                            fname = str(fc.name or "")
                            fargs = dict(fc.args or {})

                            # Run tool inside a task with SSE `: ping` keepalive every 10s so Render NEVER drops long tasks!
                            async def _run_tool_safe(_fn=fname, _fa=fargs) -> tuple[str, dict[str, Any]]:
                                try:
                                    return await _exec_tool(
                                        _fn,
                                        _fa,
                                        user_id,
                                        is_owner,
                                        db,
                                        orchestrator,
                                        runner_hub,
                                        user_message=message,
                                        server_base_url=server_base_url,
                                        engine=engine,
                                        run_seq=run_seq,
                                    )
                                except asyncio.CancelledError:
                                    return "Зупинено користувачем", {"ok": False, "cancelled": True}
                                except Exception as tool_exc:  # noqa: BLE001
                                    return f"Помилка інструменту {_fn}", {"ok": False, "error": str(tool_exc)[:300]}

                            tool_task = asyncio.create_task(_run_tool_safe())
                            while not tool_task.done():
                                done_set, _ = await asyncio.wait({tool_task}, timeout=10.0)
                                if not done_set:
                                    if _is_run_cancelled(user_id, run_seq):
                                        tool_task.cancel()
                                        break
                                    yield ": ping\n\n"
                            try:
                                label, tool_res = await tool_task
                            except asyncio.CancelledError:
                                label, tool_res = "Зупинено користувачем", {"ok": False, "cancelled": True}
                                cancelled_by_user = True

                            actions_log.append(label)
                            yield _sse({"type": "tool", "label": label})
                            fn_response_parts.append(
                                types.Part.from_function_response(name=fname, response=tool_res)
                            )
                            if cancelled_by_user:
                                break
                        if cancelled_by_user:
                            final_text = "Зупинено користувачем."
                            succeeded = True
                            break
                        round_contents.append(types.Content(role="user", parts=fn_response_parts))

                    succeeded = True
                    break
                except asyncio.CancelledError:
                    final_text = "Зупинено користувачем."
                    cancelled_by_user = True
                    succeeded = True
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    err_l = str(exc).lower()
                    if model_name != models_to_try[-1] and any(
                        tok in err_l
                        for tok in ("429", "resource_exhausted", "quota", "404", "not found", "not supported", "no longer available", "504", "deadline", "503", "unavailable")
                    ):
                        continue
                    is_transient = any(tok in err_l for tok in ("503", "unavailable", "high demand", "504", "deadline"))
                    cd = 5.0 if is_transient else (15.0 if len(candidates) == 1 else 65.0)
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
            final_text = "Виконав усі заплановані кроки. Якщо потрібно щось уточнити або продовжити — напиши."

        chunk_size = 24
        for i in range(0, len(final_text), chunk_size):
            yield _sse({"type": "delta", "text": final_text[i : i + chunk_size]})
            await asyncio.sleep(0.012)

        saved = db.add_chat_message(user_id, "assistant", final_text, actions=actions_log, session_id=sid)
        yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
    except asyncio.CancelledError:
        stop_txt = "Зупинено користувачем."
        saved = db.add_chat_message(user_id, "assistant", stop_txt, actions=actions_log, session_id=sid)
        yield _sse({"type": "delta", "text": stop_txt})
        yield _sse({"type": "done", "message": saved, "session_id": sid, "session": session_obj})
    except Exception as fatal_exc:  # noqa: BLE001
        err_txt = f"⚠️ Внутрішня помилка AI-агента: {str(fatal_exc)[:220]}"
        try:
            saved = db.add_chat_message(user_id, "assistant", err_txt, actions=actions_log, session_id=sid)
        except Exception:
            saved = None
        yield _sse({"type": "error", "error": err_txt, "message": saved, "session_id": sid, "session": session_obj})
