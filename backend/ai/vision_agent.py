"""
CartoApp "Eyes" — Vision layer (screenshot + Set-of-Mark + Gemini Flash).

The Chrome extension draws numbered badges [N] over visible form controls, captures the
visible tab (JPEG) and sends it here together with the list of marked elements.
Gemini looks at the REAL rendered screen and returns strict JSON actions that reference
those numbers (with normalized 0..1000 coordinates as a fallback).

Uses the SAME free-tier key pool / rotation as the rest of the engine (Vault keys + GEMINI_API_KEY).
Screenshots are never stored on disk unless DWS_VISION_DEBUG=1.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from typing import TYPE_CHECKING, Any

from google.genai import types

from ..config import DATA_DIR

if TYPE_CHECKING:
    from .gemini_engine import GeminiCardEngine

VISION_DEBUG_DIR = DATA_DIR / "vision_debug"
_ALLOWED_ACTIONS = {"click", "type", "select", "scroll", "press_enter", "done", "wait"}
_ALLOWED_STATUS = {"done", "need_action", "saved", "errors", "unsaved", "unknown"}


def _card_brief(card: dict[str, Any]) -> dict[str, Any]:
    specs = card.get("specs") if isinstance(card.get("specs"), dict) else {}
    return {
        "title": str(card.get("title_uk") or card.get("raw_title") or "")[:200],
        "brand": str(card.get("brand") or ""),
        "country": str(card.get("country") or ""),
        "category_hint": str(card.get("category_hint") or ""),
        "condition": str(card.get("condition") or "new"),
        "price": card.get("price"),
        "specs": {str(k)[:60]: str(v)[:120] for k, v in list(specs.items())[:40]},
        "description_excerpt": str(card.get("description_uk") or "")[:600],
    }


def _task_instructions(task: str) -> str:
    if task == "characteristics":
        return (
            "ЗАВДАННЯ: уважно оглянь блок ХАРАКТЕРИСТИК товару на скріншоті (Prom.ua, Rozetka, Shafa, Zakupka тощо). "
            "Знайди порожні характеристики (placeholder «Оберіть/Виберіть/Не вибрано», порожній input або необрані кнопки/чекбокси) "
            "і заповни все, що чесно стосується або асоціюється з товаром (наприклад: Колір, Матеріал, «Беспроводные технологии» -> NFC, "
            "«ОС» -> Android/Apple iOS для сумісних гаджетів, на Shafa «Производство / Хендмейд» -> завжди «Производство»). "
            "СУВОРІ ПРАВИЛА: 1) Для кольорів/відтінків НИКОЛИ не вибирай більше 2 кольорів (максимум 1–2)! "
            "2) Якщо характеристика зовсім не стосується товару (наприклад, «Фронтальная камера», «Разрешение дисплея», "
            "«Частота обновления экрана» для NFC-картки) — сміливо ПРОПУСТИ її! "
            "3) Для випадаючого списку: якщо закритий — select/click по полю; якщо відкритий — click по потрібному пункту. "
            "Не чіпай назву, опис, ціну, фото, рубрику. Коли все потрібне на цьому екрані заповнено — поверни status=\"done\" і порожні actions."
        )
    if task == "save_state":
        return (
            "ЗАВДАННЯ: щойно було натиснуто «Зберегти». Визнач стан: "
            "saved — товар збережено (зелене повідомлення, сторінка списку товарів, сторінка редагування збереженого товару, "
            "повідомлення «збережено/додано/на модерації»); errors — видно червоні помилки/обов'язкові поля; "
            "unsaved — форма не відправлена (ніяких ознак). Дій не повертай."
        )
    if task == "fix_errors":
        return (
            "ЗАВДАННЯ: після натискання «Зберегти» форма показала помилки. Знайди червоні/обов'язкові поля "
            "і поверни дії, щоб їх виправити даними товару. Для випадаючих списків спочатку click по полю, "
            "у наступному кроці — click по потрібному пункту. Кнопку «Зберегти» НЕ натискай. "
            "Коли виправляти більше нічого — status=\"done\"."
        )
    return (
        "ЗАВДАННЯ: виконай мету користувача на цій сторінці, крок за кроком. За один крок можеш повернути до 5 дій "
        "(щоб заповнити одразу кілька видимих полів без зайвих скріншотів). "
        "СУВОРО ЗАБОРОНЕНО повертати status=\"done\", якщо потрібні поля на скріншоті ПОРОЖНІ або ще не змінені! "
        "Якщо потрібних полів не видно на поточному екрані — поверни дію scroll вниз (y=800), а не done! "
        "ВАЖЛИВО: якщо в меті сказано зберегти або вийти — ОБОВ'ЯЗКОВО знайди й натисни кнопку «Зберегти / Зберегти та вийти / "
        "Сохранить / Сохранить и выйти / Опублікувати» (за потреби прокрути сторінку), і тільки після цього повертай status=\"done\"."
    )


def build_vision_prompt(
    task: str,
    card: dict[str, Any],
    elements: list[dict[str, Any]],
    marketplace: str,
    goal: str = "",
    history: list[str] | None = None,
    viewport: dict[str, Any] | None = None,
) -> str:
    slim_elements = []
    for el in elements[:120]:
        slim_elements.append(
            {
                "id": el.get("id"),
                "tag": el.get("tag"),
                "type": el.get("type"),
                "label": str(el.get("label") or "")[:80],
                "value": str(el.get("value") or "")[:80],
                "placeholder": str(el.get("placeholder") or "")[:60],
                "role": el.get("role") or "",
            }
        )
    return (
        "Ти — візуальний агент CartoApp, який керує браузером продавця на маркетплейсі "
        f"«{marketplace}». На скріншоті поверх елементів намальовані сині бейджі з номерами [N]. "
        "Нижче — список цих елементів (id = номер бейджа). Орієнтуйся передусім на ЗОБРАЖЕННЯ.\n\n"
        f"{_task_instructions(task)}\n"
        + (f"\nМЕТА КОРИСТУВАЧА: {goal}\n" if goal else "")
        + f"\nДАНІ ТОВАРУ (JSON): {json.dumps(_card_brief(card), ensure_ascii=False)}\n"
        f"\nЕЛЕМЕНТИ З НОМЕРАМИ: {json.dumps(slim_elements, ensure_ascii=False)}\n"
        f"\nВЖЕ ЗРОБЛЕНІ КРОКИ: {json.dumps((history or [])[-12:], ensure_ascii=False)}\n"
        f"\nРОЗМІР ВІКНА: {json.dumps(viewport or {}, ensure_ascii=False)}\n\n"
        "Поверни СТРОГО JSON без тексту навколо:\n"
        '{"status": "done|need_action|saved|errors|unsaved", '
        '"summary": "коротко українською, що бачиш", '
        '"actions": [{"action": "click|type|select|scroll|press_enter|wait", "id": <номер або null>, '
        '"x": <0-1000 або null>, "y": <0-1000 або null>, "text": "<значення для type/select>", '
        '"reason": "<навіщо>"}]}\n'
        "Правила: максимум 5 дій за раз (заповнюй одразу всі видимі потрібні поля за один крок); для type/select обов'язково text; "
        "НІКОЛИ не вводь назву товару в пошук лівого меню налаштувань сайту! "
        "x/y (нормовані 0..1000) — тільки якщо потрібного елемента немає серед номерів; "
        "не повторюй дію, якщо вона вже є в «ВЖЕ ЗРОБЛЕНІ КРОКИ» і не дала результату."
    )


def _sanitize_result(raw: dict[str, Any], elements: list[dict[str, Any]]) -> dict[str, Any]:
    valid_ids = {int(e["id"]) for e in elements if isinstance(e.get("id"), int)}
    status = str(raw.get("status") or "unknown").strip().lower()
    if status not in _ALLOWED_STATUS:
        status = "unknown"
    actions_out: list[dict[str, Any]] = []
    for a in (raw.get("actions") or [])[:5]:
        if not isinstance(a, dict):
            continue
        act = str(a.get("action") or "").strip().lower()
        if act not in _ALLOWED_ACTIONS or act == "done":
            continue
        el_id = a.get("id")
        try:
            el_id = int(el_id) if el_id is not None and str(el_id).strip() != "" else None
        except (TypeError, ValueError):
            el_id = None
        if el_id is not None and el_id not in valid_ids:
            el_id = None

        def _norm(v: Any) -> int | None:
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return int(min(1000, max(0, f)))

        x, y = _norm(a.get("x")), _norm(a.get("y"))
        if act in ("click", "type", "select") and el_id is None and (x is None or y is None):
            continue
        text = str(a.get("text") or "")[:500]
        if act in ("type", "select") and not text.strip():
            continue
        raw_dir = str(a.get("direction") or "").strip().lower()
        if act == "scroll" and raw_dir not in ("up", "down"):
            raw_dir = "up" if (y is not None and y < 450) else "down"
        actions_out.append(
            {
                "action": act,
                "id": el_id,
                "x": x,
                "y": y,
                "direction": raw_dir if act == "scroll" else "",
                "text": text,
                "reason": str(a.get("reason") or "")[:200],
            }
        )
    return {
        "ok": True,
        "status": status,
        "summary": str(raw.get("summary") or "")[:400],
        "actions": actions_out,
    }


def _shrink_screenshot(image_bytes: bytes, max_width: int = 1100) -> bytes:
    """Downscale wide screenshots to ~1100px JPEG q=55 so Vision responds in 2-5s instead of 20-60s."""
    try:
        import io
        from PIL import Image

        im = Image.open(io.BytesIO(image_bytes))
        w, h = im.size
        if w > max_width:
            new_h = max(200, int(h * (max_width / float(w))))
            im = im.resize((max_width, new_h), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="JPEG", quality=55, optimize=True)
            shrunk = buf.getvalue()
            if 500 < len(shrunk) < len(image_bytes):
                return shrunk
    except Exception:
        pass
    return image_bytes


_VISION_WORKING_MODEL: str = ""


def _call_vision_sync(api_key: str, model_name: str, prompt: str, image_bytes: bytes, prefer_smart: bool = False) -> str:
    global _VISION_WORKING_MODEL
    from google import genai

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=22000))
    fast_image = _shrink_screenshot(image_bytes)
    primary_model = (model_name or "gemini-2.5-flash").strip()
    if primary_model in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
        primary_model = "gemini-2.5-flash"
    fallback_chain = []
    order = (
        (_VISION_WORKING_MODEL, primary_model, "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash")
        if prefer_smart
        else (_VISION_WORKING_MODEL, "gemini-2.5-flash-lite", primary_model, "gemini-2.5-flash", "gemini-2.0-flash")
    )
    for m in order:
        if m and m not in fallback_chain:
            fallback_chain.append(m)
    contents = [
        types.Part.from_bytes(data=fast_image, mime_type="image/jpeg"),
        prompt,
    ]
    last_exc: Exception | None = None
    for target_model in fallback_chain:
        cfg_kwargs: dict[str, Any] = {
            "temperature": 0.15,
            "max_output_tokens": 1024,
            "response_mime_type": "application/json",
        }
        if "2.5" in target_model:
            try:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
            except Exception:
                pass
        config = types.GenerateContentConfig(**cfg_kwargs)
        for attempt in range(2):
            try:
                resp = client.models.generate_content(model=target_model, contents=contents, config=config)
                _VISION_WORKING_MODEL = target_model
                return (resp.text or "").strip()
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                err_l = str(exc).lower()
                if "thinking" in err_l and "thinking_config" in cfg_kwargs:
                    cfg_kwargs.pop("thinking_config", None)
                    config = types.GenerateContentConfig(**cfg_kwargs)
                    continue
                if ("503" in err_l or "unavailable" in err_l or "high demand" in err_l) and attempt < 1:
                    time.sleep(0.8)
                    continue
                if any(
                    tok in err_l
                    for tok in ("429", "resource_exhausted", "quota", "404", "not found", "not supported", "no longer available", "504", "deadline", "503", "unavailable")
                ):
                    break
                raise
    raise last_exc or RuntimeError("Gemini vision request failed")


def _save_debug(image_bytes: bytes, task: str, result: dict[str, Any]) -> None:
    if os.getenv("DWS_VISION_DEBUG", "0") != "1":
        return
    try:
        VISION_DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
        (VISION_DEBUG_DIR / f"{stamp}_{task}.jpg").write_bytes(image_bytes)
        (VISION_DEBUG_DIR / f"{stamp}_{task}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        files = sorted(VISION_DEBUG_DIR.glob("*"), key=lambda p: p.stat().st_mtime)
        for old in files[:-100]:  # keep last 50 pairs
            old.unlink(missing_ok=True)
    except Exception:
        pass


async def run_vision_step(
    engine: "GeminiCardEngine",
    task: str,
    screenshot_b64: str,
    elements: list[dict[str, Any]],
    card: dict[str, Any],
    marketplace: str,
    goal: str = "",
    history: list[str] | None = None,
    viewport: dict[str, Any] | None = None,
    timeout_sec: float = 40.0,
) -> dict[str, Any]:
    b64 = (screenshot_b64 or "").split(",", 1)[-1]
    try:
        image_bytes = base64.b64decode(b64, validate=False)
    except Exception:
        return {"ok": False, "status": "unknown", "summary": "", "actions": [], "error": "Пошкоджений скріншот."}
    if len(image_bytes) < 500:
        return {"ok": False, "status": "unknown", "summary": "", "actions": [], "error": "Порожній скріншот."}

    prompt = build_vision_prompt(task, card, elements, marketplace, goal, history, viewport)
    tried: set[int] = set()
    last_err = "Немає активних Gemini-ключів (додайте ключ у вкладці «Захист & API» або GEMINI_API_KEY)."
    while True:
        candidates = [k for k in engine._get_candidate_keys() if int(k["id"]) not in tried]
        if not candidates:
            return {"ok": False, "status": "unknown", "summary": "", "actions": [], "error": last_err}
        key = candidates[0]
        kid = int(key["id"])
        tried.add(kid)
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(
                    _call_vision_sync,
                    str(key["plain_key"]),
                    str(key.get("model_name") or "gemini-3.8-flash"),
                    prompt,
                    image_bytes,
                    task in ("agent_goal", "fix_errors"),
                ),
                timeout=timeout_sec,
            )
            from .gemini_engine import _extract_json_object

            parsed = _extract_json_object(raw)
            if not parsed:
                engine._record_failure(kid, cooldown_sec=5.0, err_msg="Vision: invalid JSON")
                last_err = "Gemini повернув некоректну відповідь."
                continue
            engine._record_success(kid)
            result = _sanitize_result(parsed, elements)
            _save_debug(image_bytes, task, result)
            return result
        except Exception as exc:  # noqa: BLE001
            err_l = str(exc).lower()
            is_quota = any(tok in err_l for tok in ("429", "resource_exhausted", "quota", "rate"))
            cd = (15.0 if len(candidates) == 1 else 65.0) if is_quota else 8.0
            engine._record_failure(kid, cooldown_sec=cd, err_msg=f"Vision: {exc}")
            last_err = f"Помилка Gemini Vision: {str(exc)[:160]}"
            continue
