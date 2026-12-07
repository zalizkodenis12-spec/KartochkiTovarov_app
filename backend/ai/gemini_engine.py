"""
DWS Cards — Frugal Gemini 2.5 Flash Engine + Multi-Key Pool Rotation + Offline Smart Fallback.
Key architectural guarantees:
  - At most 1 compact text-only Gemini call per product card
  - Free-tier multi-key pool with sliding-window RPM + SQLite RPD + 65s automatic 429 cooldown
  - 0-token cached DOM selector mapping per domain (`site_mappings` table)
  - Self-healing validation error rescue agent (Gemini + deterministic Ukrainian heuristics)
  - Full offline deterministic Ukrainian card generator (`local_smart_template`) when 0 keys exist
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from ..db import Database
from ..models import (
    CategoryFieldOption,
    FieldFillSettings,
    GeneratedCardData,
    RawProductInput,
)
from .category_matcher import (
    detect_category_hint,
    match_specs_to_category_fields,
    match_value_to_allowed_options,
    normalize_label,
    resolve_synonym_group,
)
from .seo_sanitizer import clean_title, sanitize_generated_card

# Known international & Ukrainian brands for deterministic brand extraction
_KNOWN_BRANDS: tuple[str, ...] = (
    "Baseus", "Xiaomi", "Redmi", "POCO", "Samsung", "Apple", "Anker", "Ugreen", "Hoco",
    "Borofone", "Remax", "JBL", "Sony", "Marshall", "Sennheiser", "Logitech", "Razer",
    "HyperX", "SteelSeries", "Asus", "Lenovo", "Acer", "HP", "Dell", "MSI", "TP-Link",
    "Mercusys", "MikroTik", "Philips", "Bosch", "Makita", "DeWalt", "Dnipro-M", "Intertool",
    "Tefal", "Moulinex", "Rowenta", "Braun", "Dyson", "Karcher", "Delonghi", "Gorenje",
    "Nike", "Adidas", "Puma", "New Balance", "Reebok", "Columbia", "Zara", "Casio",
    "Garmin", "Huawei", "Honor", "OnePlus", "Realme", "Motorola", "Defender", "Canyon",
    "Gelius", "Promate", "ColorWay", "2E", "RZTK", "Sigma", "Nitecore", "Fenix", " Stanley",
)

_COLOR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:чорн[а-яіїєґ]*|черн[а-яіїєґ]*|black)\b", re.I), "Чорний"),
    (re.compile(r"\b(?:біл[а-яіїєґ]*|бел[а-яіїєґ]*|white)\b", re.I), "Білий"),
    (re.compile(r"\b(?:син[а-яіїєґ]*|блакитн[а-яіїєґ]*|голуб[а-яіїєґ]*|blue|navy)\b", re.I), "Синій"),
    (re.compile(r"\b(?:сір[а-яіїєґ]*|сер[а-яіїєґ]*|графіт[а-яіїєґ]*|gray|grey|space\s*gray)\b", re.I), "Сірий"),
    (re.compile(r"\b(?:червон[а-яіїєґ]*|красн[а-яіїєґ]*|red)\b", re.I), "Червоний"),
    (re.compile(r"\b(?:зелен[а-яіїєґ]*|хакі|оливков[а-яіїєґ]*|green|olive)\b", re.I), "Зелений"),
    (re.compile(r"\b(?:рожев[а-яіїєґ]*|розов[а-яіїєґ]*|пудров[а-яіїєґ]*|pink|rose)\b", re.I), "Рожевий"),
    (re.compile(r"\b(?:бежев[а-яіїєґ]*|кремов[а-яіїєґ]*|beige)\b", re.I), "Бежевий"),
    (re.compile(r"\b(?:фіолетов[а-яіїєґ]*|бузков[а-яіїєґ]*|purple|violet)\b", re.I), "Фіолетовий"),
    (re.compile(r"\b(?:срібляст[а-яіїєґ]*|срібн[а-яіїєґ]*|серебр[а-яіїєґ]*|silver)\b", re.I), "Сріблястий"),
    (re.compile(r"\b(?:золот[а-яіїєґ]*|жовт[а-яіїєґ]*|gold|yellow)\b", re.I), "Золотий"),
)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Safely extracts a JSON object from model output even if wrapped in markdown fences."""
    if not raw_text:
        return {}
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                pass
    return {}


def _is_quota_or_rate_error(exc: Exception) -> bool:
    msg = f"{type(exc).__name__}: {exc}".lower()
    return any(
        tok in msg
        for tok in (
            "429",
            "resource_exhausted",
            "quota",
            "rate limit",
            "ratelimit",
            "too many requests",
            "exhausted",
        )
    )


class GeminiCardEngine:
    """
    Multi-key Gemini 2.5 Flash engine with automatic Free-Tier rotation,
    65-second 429 cooldowns, 0-token site mapping cache, and offline deterministic fallback.
    """

    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.RLock()
        self._rpm_windows: dict[int, deque[float]] = {}
        self._rr_cursor: int = 0
        # In-memory state for optional GEMINI_API_KEY env fallback (key_id = -1)
        self._env_key_cooldown_until: float = 0.0
        self._env_key_requests_today: int = 0
        self._env_key_day_bucket: str = ""

    # ------------------------------------------------------------------
    # Key Pool Selection & Rotation
    # ------------------------------------------------------------------
    def _get_candidate_keys(self) -> list[dict[str, Any]]:
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        db_keys = self.db.list_api_keys(include_decrypted=True)

        candidates: list[dict[str, Any]] = []
        seen_plain: set[str] = set()

        for k in db_keys:
            if not k.get("is_active"):
                continue
            plain = (k.get("plain_key") or "").strip()
            if not plain:
                continue
            seen_plain.add(plain)
            if float(k.get("cooldown_until") or 0.0) > now:
                continue
            rpd_limit = int(k.get("rpd_limit") or 1400)
            if int(k.get("requests_today") or 0) >= rpd_limit:
                continue
            kid = int(k["id"])
            rpm_limit = max(1, int(k.get("rpm_limit") or 14))
            with self._lock:
                win = self._rpm_windows.setdefault(kid, deque())
                while win and (now - win[0]) >= 60.0:
                    win.popleft()
                if len(win) >= rpm_limit:
                    continue
            candidates.append(k)

        # Bonus fallback: check os.getenv("GEMINI_API_KEY")
        env_key = os.getenv("GEMINI_API_KEY", "").strip()
        if env_key and env_key not in seen_plain:
            with self._lock:
                if self._env_key_day_bucket != today:
                    self._env_key_day_bucket = today
                    self._env_key_requests_today = 0
                win = self._rpm_windows.setdefault(-1, deque())
                while win and (now - win[0]) >= 60.0:
                    win.popleft()
                if (
                    self._env_key_cooldown_until <= now
                    and self._env_key_requests_today < 1400
                    and len(win) < 14
                ):
                    candidates.append(
                        {
                            "id": -1,
                            "plain_key": env_key,
                            "model_name": "gemini-3.8-flash",
                            "rpm_limit": 14,
                            "rpd_limit": 1400,
                        }
                    )

        if len(candidates) > 1:
            with self._lock:
                start = self._rr_cursor % len(candidates)
                self._rr_cursor += 1
            candidates = candidates[start:] + candidates[:start]

        return candidates

    def _record_success(self, key_id: int) -> None:
        now = time.time()
        with self._lock:
            self._rpm_windows.setdefault(key_id, deque()).append(now)
            if key_id == -1:
                self._env_key_requests_today += 1
        if key_id > 0:
            self.db.record_api_key_usage(key_id, cooldown_seconds=0.0, error_msg="")

    def _record_failure(self, key_id: int, cooldown_sec: float, err_msg: str) -> None:
        now = time.time()
        with self._lock:
            self._rpm_windows.setdefault(key_id, deque()).append(now)
            if key_id == -1:
                self._env_key_requests_today += 1
                self._env_key_cooldown_until = max(self._env_key_cooldown_until, now + cooldown_sec)
        if key_id > 0:
            self.db.record_api_key_usage(
                key_id, cooldown_seconds=cooldown_sec, error_msg=err_msg
            )

    def _call_gemini_sync(
        self,
        api_key: str,
        model_name: str,
        prompt: str,
        json_mode: bool = True,
    ) -> str:
        """Executes a synchronous google-genai request (invoked via asyncio.to_thread)."""
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=15000),
        )
        config = types.GenerateContentConfig(
            temperature=0.3,
            response_mime_type="application/json" if json_mode else "text/plain",
        )
        target_model = (model_name or "gemini-3.8-flash").strip()
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=target_model,
                    contents=prompt,
                    config=config,
                )
                return (response.text or "").strip()
            except Exception as exc:
                last_exc = exc
                err_l = str(exc).lower()
                if "503" in err_l or "unavailable" in err_l or "high demand" in err_l:
                    if attempt < 1:
                        time.sleep(1.0)
                        continue
                if target_model != "gemini-3.8-flash" and (
                    "404" in err_l or "not found" in err_l or "no longer available" in err_l
                ):
                    target_model = "gemini-3.8-flash"
                    continue
                raise
        raise last_exc or RuntimeError("Gemini request failed")

    async def _request_json_with_rotation(self, prompt: str) -> dict[str, Any] | None:
        """
        Attempts prompt across active keys in the pool.
        On 429 / quota error, applies a 65s cooldown to that key and immediately rotates to the next!
        Returns None if 0 keys are configured or all keys are exhausted.
        """
        tried_ids: set[int] = set()
        while True:
            candidates = [
                k for k in self._get_candidate_keys() if int(k["id"]) not in tried_ids
            ]
            if not candidates:
                return None

            key_info = candidates[0]
            key_id = int(key_info["id"])
            tried_ids.add(key_id)
            plain_key = str(key_info["plain_key"])
            model_name = str(key_info.get("model_name") or "gemini-3.8-flash")

            try:
                raw_resp = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._call_gemini_sync, plain_key, model_name, prompt, True
                    ),
                    timeout=25.0,
                )
                parsed = _extract_json_object(raw_resp)
                if parsed:
                    self._record_success(key_id)
                    return parsed
                self._record_failure(key_id, cooldown_sec=5.0, err_msg="Empty/invalid JSON response")
            except Exception as exc:
                cd = 65.0 if _is_quota_or_rate_error(exc) else 65.0
                self._record_failure(key_id, cooldown_sec=cd, err_msg=str(exc))
                continue

    # ------------------------------------------------------------------
    # 1. Product Card Generation (1 compact AI call OR Smart Offline Template)
    # ------------------------------------------------------------------
    async def generate_card(
        self,
        raw: RawProductInput,
        marketplace: str,
        settings: FieldFillSettings,
        discovered_fields: list[CategoryFieldOption] | None = None,
    ) -> GeneratedCardData:
        cat_info = detect_category_hint(raw.raw_title, raw.raw_category, marketplace)
        sku = raw.sku.strip()
        if not sku and settings.fill_sku:
            digest = hashlib.sha1(raw.raw_title.encode("utf-8", errors="ignore")).hexdigest()[:6].upper()
            sku = f"DWS-{digest}"

        local_imgs = [p for p in raw.raw_images if p and not p.startswith("http") and Path(p).exists()]
        remote_imgs = [p for p in raw.raw_images if p and p.startswith("http")]

        prompt = self._build_card_prompt(raw, marketplace, settings, cat_info, discovered_fields)
        ai_json = await self._request_json_with_rotation(prompt)

        if ai_json and (ai_json.get("title_uk") or not settings.fill_title):
            merged_specs = dict(raw.raw_specs or {})
            if settings.fill_specs and isinstance(ai_json.get("specs"), dict):
                for k, v in ai_json["specs"].items():
                    if k and v is not None and str(v).strip():
                        merged_specs[str(k).strip()] = str(v).strip()

            raw_paras = ai_json.get("paragraphs_uk") or ai_json.get("description_uk") or ""
            if isinstance(raw_paras, list):
                desc_source = "\n\n".join(str(x) for x in raw_paras if x)
            else:
                desc_source = str(raw_paras)

            card = GeneratedCardData(
                title_uk=str(ai_json.get("title_uk") or raw.raw_title).strip(),
                title_ru=str(ai_json.get("title_ru") or "").strip()
                if (settings.fill_Title_ru or settings.language == "uk_ru")
                else "",
                description_uk=desc_source if settings.fill_description else "",
                description_ru=str(ai_json.get("description_ru") or "").strip()
                if (settings.fill_description and settings.language == "uk_ru")
                else "",
                bullets_uk=[str(b) for b in (ai_json.get("bullets_uk") or []) if b]
                if (settings.fill_description and settings.include_bullets)
                else [],
                brand=str(ai_json.get("brand") or raw.brand or "").strip(),
                country=str(ai_json.get("country") or raw.country or "").strip(),
                sku=sku,
                category_hint=str(ai_json.get("category_hint") or cat_info["category_hint"]).strip(),
                category_id=cat_info.get("category_id", ""),
                price=raw.raw_price,
                currency=raw.currency or settings.default_currency,
                in_stock=raw.in_stock if raw.in_stock is not None else settings.default_in_stock,
                keywords_uk=[str(k) for k in (ai_json.get("keywords_uk") or []) if k]
                if settings.fill_keywords
                else [],
                keywords_ru=[str(k) for k in (ai_json.get("keywords_ru") or []) if k]
                if (settings.fill_keywords and settings.language == "uk_ru")
                else [],
                specs=merged_specs if settings.fill_specs else {},
                local_images=local_imgs[: settings.max_photos],
                remote_images=remote_imgs[: settings.max_photos],
                condition="new",
                generation_source="gemini",
            )
            return sanitize_generated_card(card, settings=settings, raw_price=raw.raw_price)

        # Offline Smart Deterministic Fallback (0 keys or all keys on cooldown)
        return self._generate_offline_smart_card(
            raw=raw,
            marketplace=marketplace,
            settings=settings,
            cat_info=cat_info,
            sku=sku,
            local_imgs=local_imgs,
            remote_imgs=remote_imgs,
            discovered_fields=discovered_fields,
        )

    def _build_card_prompt(
        self,
        raw: RawProductInput,
        marketplace: str,
        settings: FieldFillSettings,
        cat_info: dict[str, Any],
        discovered_fields: list[CategoryFieldOption] | None,
    ) -> str:
        schema_parts = ['"title_uk": "чиста SEO назва українською без капслоку та рекламного спаму"']
        if settings.fill_Title_ru or settings.language == "uk_ru":
            schema_parts.append('"title_ru": "название товара на русском"')
        schema_parts.extend([
            '"brand": "бренд або пустий рядок"',
            '"country": "країна-виробник українською"',
            '"category_hint": "рекомендована категорія"',
        ])
        if settings.fill_description:
            schema_parts.append(
                f'"paragraphs_uk": [" рівно {settings.paragraphs_count} змістовних абзаців опису українською у стилі {settings.description_style} "]'
            )
            if settings.include_bullets:
                schema_parts.append('"bullets_uk": ["4-5 коротких переваг товару"]')
            if settings.language == "uk_ru":
                schema_parts.append('"description_ru": "описание на русском"')
        if settings.fill_keywords:
            schema_parts.append('"keywords_uk": ["8-10 пошукових запитів українською"]')
            if settings.language == "uk_ru":
                schema_parts.append('"keywords_ru": ["6-8 поисковых запросов"]')
        if settings.fill_specs:
            schema_parts.append('"specs": {"Назва характеристики": "Значення"}')

        discovered_hint = ""
        if settings.fill_specs and discovered_fields:
            compact_fields = []
            for df in discovered_fields[:25]:
                opts = f" (опції: {', '.join(df.allowed_options[:18])})" if df.allowed_options else ""
                req = "*" if df.required else ""
                compact_fields.append(f"- {df.label}{req}{opts}")
            discovered_hint = "\nПоля категорії на сторінці (заповни в specs точними значеннями):\n" + "\n".join(compact_fields)

        custom_rules = f"\nДодаткові вимоги: {settings.custom_prompt_rules}" if settings.custom_prompt_rules else ""

        return (
            f"Ти SEO-редактор українських маркетплейсів ({marketplace.upper()}).\n"
            f"Сирі дані товару:\n"
            f"- Назва: {raw.raw_title}\n"
            f"- Бренд: {raw.brand}\n"
            f"- Країна: {raw.country}\n"
            f"- Категорія: {raw.raw_category or cat_info['category_hint']}\n"
            f"- Сирий опис: {raw.raw_description[:900]}\n"
            f"- Характеристики: {json.dumps(raw.raw_specs, ensure_ascii=False)}\n"
            f"{discovered_hint}{custom_rules}\n"
            f"Суворо без слів 'акція', 'хіт', 'суперціна', телефонів, посилань та емодзі.\n"
            f"Поверни ТІЛЬКИ валідний JSON за схемою:\n{{{', '.join(schema_parts)}}}"
        )

    def _generate_offline_smart_card(
        self,
        raw: RawProductInput,
        marketplace: str,
        settings: FieldFillSettings,
        cat_info: dict[str, Any],
        sku: str,
        local_imgs: list[str],
        remote_imgs: list[str],
        discovered_fields: list[CategoryFieldOption] | None,
    ) -> GeneratedCardData:
        """
        Synthesizes a clean, well-structured Ukrainian marketplace card deterministically
        at 0 tokens when no Gemini keys are configured or available.
        """
        base_title = clean_title(raw.raw_title, settings) or "Товар"
        combined_text = f"{raw.raw_title} {raw.raw_description}"

        # 1. Extract Brand
        brand = clean_title(raw.brand, settings) if raw.brand else ""
        if not brand:
            for k, v in (raw.raw_specs or {}).items():
                if resolve_synonym_group(k) == "brand" and v:
                    brand = clean_title(v, settings)
                    break
        if not brand:
            for kb in _KNOWN_BRANDS:
                if re.search(rf"\b{re.escape(kb.strip())}\b", combined_text, flags=re.I):
                    brand = kb.strip()
                    break
        if not brand:
            # Look for capitalized Latin brand word in raw_title (excluding pure units/acronyms)
            for m in re.finditer(r"\b([A-Z][A-Za-z0-9-]{2,15})\b", base_title):
                cand = m.group(1)
                if cand.upper() not in {
                    "USB", "TWS", "LED", "RGB", "PRO", "MAX", "MINI", "MAH", "TYPE-C", "AUX", "BLUETOOTH",
                }:
                    brand = cand
                    break

        # 2. Extract Color
        color = ""
        for k, v in (raw.raw_specs or {}).items():
            if resolve_synonym_group(k) == "color" and v:
                color = clean_title(v, settings)
                break
        if not color:
            for pat, canonical_color in _COLOR_PATTERNS:
                if pat.search(combined_text):
                    color = canonical_color
                    break

        # 3. Extract Country
        country = clean_title(raw.country, settings) if raw.country else ""
        if not country:
            for k, v in (raw.raw_specs or {}).items():
                if resolve_synonym_group(k) == "country" and v:
                    country = clean_title(v, settings)
                    break
        if not country:
            country = "Україна" if "україн" in combined_text.lower() else "Китай"

        # 4. Extract Model & Technical Specs from raw title/description + merge raw.raw_specs
        specs: dict[str, str] = {}
        for k, v in (raw.raw_specs or {}).items():
            if k and v is not None and str(v).strip():
                specs[str(k).strip()] = str(v).strip()

        if brand and not any(resolve_synonym_group(k) == "brand" for k in specs):
            specs["Бренд"] = brand
        if color and not any(resolve_synonym_group(k) == "color" for k in specs):
            specs["Колір"] = color
        if country and not any(resolve_synonym_group(k) == "country" for k in specs):
            specs["Країна-виробник"] = country

        # Auto-extract capacity (mAh / мАг)
        cap_m = re.search(r"\b(\d{3,6})\s*(?:mAh|мАг|мАч|маг|мА·год)\b", combined_text, re.I)
        if cap_m and not any(resolve_synonym_group(k) == "battery_capacity" for k in specs):
            specs["Ємність акумулятора"] = f"{cap_m.group(1)} мАг"

        # Auto-extract power (W / Вт)
        pwr_m = re.search(r"\b(\d{1,4}(?:[.,]\d+)?)\s*(?:W|Вт|ват)\b", combined_text, re.I)
        if pwr_m and not any(resolve_synonym_group(k) == "power" for k in specs):
            specs["Потужність"] = f"{pwr_m.group(1).replace(',', '.')} Вт"

        # Auto-extract current (A / А)
        cur_m = re.search(r"\b(\d(?:[.,]\d+)?)\s*(?:A|А|ампер)\b", combined_text, re.I)
        if cur_m and not any(resolve_synonym_group(k) == "output_current" for k in specs):
            specs["Вихідний струм"] = f"{cur_m.group(1).replace(',', '.')} А"

        # Auto-extract headphone / wireless traits when audio category
        low_comb = combined_text.lower()
        cat_key = cat_info.get("category_key", "")
        if cat_key == "audio_headphones":
            if not any(resolve_synonym_group(k) == "headphone_type" for k in specs):
                if "tws" in low_comb:
                    specs["Тип навушників"] = "TWS (повністю бездротові)"
                elif "вакуум" in low_comb or "in-ear" in low_comb:
                    specs["Тип навушників"] = "Вакуумні"
                elif "повнорозмір" in low_comb or "over-ear" in low_comb:
                    specs["Тип навушників"] = "Повнорозмірні"
                elif "накладн" in low_comb:
                    specs["Тип навушників"] = "Накладні"
                else:
                    specs["Тип навушників"] = "Вкладиші"
            if not any(resolve_synonym_group(k) == "connection_type" for k in specs):
                if any(w in low_comb for w in ("бездротов", "беспровод", "bluetooth", "tws")):
                    specs["Тип підключення"] = "Бездротове"
                else:
                    specs["Тип підключення"] = "Дротове"
            if not any(resolve_synonym_group(k) == "microphone" for k in specs):
                specs["Мікрофон"] = "Вбудований"

        elif cat_key == "powerbanks":
            if not any(resolve_synonym_group(k) == "output_current" for k in specs):
                specs["Вихідний струм"] = "2.4 A"
            if not any(resolve_synonym_group(k) == "connection_type" for k in specs):
                specs["Інтерфейс підключення"] = "USB Type-C"

        if not any(resolve_synonym_group(k) == "condition" for k in specs):
            specs["Стан"] = "Новий"

        # If discovered_fields were passed directly into generate_card, align specs to them
        if discovered_fields and settings.fill_specs:
            matched_df = match_specs_to_category_fields(specs, discovered_fields, brand=brand, country=country)
            for df_opt, df_val in matched_df:
                specs[df_opt.label] = df_val

        # 5. Synthesize clean Ukrainian paragraphs & bullets
        paragraphs: list[str] = []
        bullets: list[str] = []
        if settings.fill_description:
            brand_phrase = f" від бренду {brand}" if brand and brand.lower() not in base_title.lower() else ""
            p1 = (
                f"{base_title}{brand_phrase} — надійне та практичне рішення для щоденного використання, "
                f"яке поєднує продуману ергономіку, якісні матеріали та стабільну роботу."
            )
            if raw.raw_description and len(raw.raw_description.strip()) > 30:
                p2 = raw.raw_description.strip()
            else:
                spec_highlights = [
                    f"{k.lower()}: {v}"
                    for k, v in list(specs.items())[:4]
                    if k.lower() not in {"стан"}
                ]
                spec_str = ", ".join(spec_highlights) if spec_highlights else "сучасним стандартам якості"
                p2 = (
                    f"Модель вирізняється ретельно підібраними характеристиками ({spec_str}), "
                    f"що забезпечує комфорт у повсякденній експлуатації та довговічність."
                )
            p3 = (
                "Пристрій проходить ретельний контроль якості перед відправленням, зручний у транспортуванні "
                "та повністю готовий до роботи одразу після розпакування."
            )
            p4 = (
                "Оптимальне поєднання функціональності та стриманого сучасного дизайну робить цей товар "
                "вдалим вибором як для власного користування, так і на подарунок."
            )
            pool_paras = [p1, p2, p3, p4]
            paragraphs = pool_paras[: max(1, settings.paragraphs_count)]

            if settings.include_bullets:
                bullets = [
                    f"Якісне виконання та перевірена надійність{f' {brand}' if brand else ''}",
                    "Зручна ергономіка та продумана конструкція для щоденного комфорту",
                ]
                for k, v in list(specs.items())[:3]:
                    bullets.append(f"{k}: {v}")

        # 6. Synthesize Ukrainian search keywords
        keywords_uk: list[str] = []
        if settings.fill_keywords:
            title_words = [
                w.lower()
                for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9-]{3,}", base_title)
            ]
            kw_candidates = [
                base_title.lower(),
                cat_info["category_hint"].split(">")[-1].split("/")[-1].strip().lower(),
            ]
            if brand:
                kw_candidates.append(brand.lower())
                if title_words:
                    kw_candidates.append(f"{title_words[0]} {brand.lower()}")
            if color:
                kw_candidates.append(f"{title_words[0] if title_words else 'товар'} {color.lower()}")
            kw_candidates.extend(title_words[:6])
            keywords_uk = kw_candidates

        title_ru = ""
        if settings.fill_Title_ru or settings.language == "uk_ru":
            title_ru = base_title

        card = GeneratedCardData(
            title_uk=base_title,
            title_ru=title_ru,
            description_uk="\n\n".join(paragraphs) if settings.fill_description else "",
            bullets_uk=bullets if (settings.fill_description and settings.include_bullets) else [],
            brand=brand,
            country=country,
            sku=sku,
            category_hint=cat_info["category_hint"],
            category_id=cat_info.get("category_id", ""),
            price=raw.raw_price,
            currency=raw.currency or settings.default_currency,
            in_stock=raw.in_stock if raw.in_stock is not None else settings.default_in_stock,
            keywords_uk=keywords_uk if settings.fill_keywords else [],
            specs=specs if settings.fill_specs else {},
            local_images=local_imgs[: settings.max_photos],
            remote_images=remote_imgs[: settings.max_photos],
            condition="new",
            generation_source="local_smart_template",
        )
        return sanitize_generated_card(card, settings=settings, raw_price=raw.raw_price)

    # ------------------------------------------------------------------
    # 2. Universal Unknown DOM Mapper (0-Token SQLite Cache + AI/Heuristic)
    # ------------------------------------------------------------------
    async def map_unknown_dom_fields(
        self, domain: str, inputs_summary: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Maps arbitrary CMS form inputs (Хорошоп, OpenCart, custom admin) to semantic roles.
        Checks `db.get_site_mapping(domain)` first (0 tokens!).
        Only calls Gemini once per new domain if needed, merged with deterministic heuristics,
        and caches via `db.save_site_mapping`.
        """
        domain_key = (domain or "unknown_site").lower().strip()
        cached = self.db.get_site_mapping(domain_key)
        if cached:
            return cached

        heuristic_map = self._heuristic_map_dom_fields(inputs_summary)

        if inputs_summary:
            prompt = (
                "Визнач CSS-селектори полів форми додавання товару в адмін-панелі.\n"
                f"Елементи DOM:\n{json.dumps(inputs_summary[:60], ensure_ascii=False)}\n"
                "Поверни JSON зі знайденими селекторами (пропусти ключі, яких немає на сторінці):\n"
                '{"title_uk": "...", "title_ru": "...", "sku": "...", "price": "...", '
                '"stock": "...", "category": "...", "brand": "...", "keywords": "...", '
                '"description": "...", "photo_input": "...", "save_draft_btn": "...", "publish_btn": "..."}'
            )
            ai_map = await self._request_json_with_rotation(prompt)
            if isinstance(ai_map, dict):
                for role, sel in ai_map.items():
                    if isinstance(sel, str) and sel.strip():
                        heuristic_map[role] = sel.strip()

        if heuristic_map:
            self.db.save_site_mapping(domain_key, heuristic_map, marketplace="universal")
        return heuristic_map

    @staticmethod
    def _heuristic_map_dom_fields(inputs_summary: list[dict[str, Any]]) -> dict[str, str]:
        """Deterministic 0-token DOM field classifier for Horoshop, OpenCart, Prom, etc."""
        mapping: dict[str, str] = {}

        for item in inputs_summary:
            sel = str(item.get("selector") or "").strip()
            if not sel:
                continue
            tag = str(item.get("tag") or "").lower()
            itype = str(item.get("type") or "").lower()
            in_specs = bool(item.get("in_specs_section"))
            hay = " ".join(
                str(item.get(k) or "")
                for k in ("id", "name", "label", "placeholder", "data_save_mode", "text")
            ).lower()

            if tag == "button" or itype in ("submit", "button"):
                save_mode = str(item.get("data_save_mode") or "").lower()
                if save_mode == "draft" or any(w in hay for w in ("чернетк", "черновик", "draft")):
                    mapping.setdefault("save_draft_btn", sel)
                elif save_mode == "publish" or any(
                    w in hay for w in ("опублікуват", "опубликоват", "publish", "зберегти", "сохранить", "створити")
                ):
                    mapping.setdefault("publish_btn", sel)
                continue

            if itype == "file":
                mapping.setdefault("photo_input", sel)
                continue

            if in_specs:
                continue

            if any(w in hay for w in ("бренд", "brand", "виробник", "производитель", "vendor", "manufacturer")) and "країн" not in hay and "страна" not in hay:
                mapping.setdefault("brand", sel)
            elif any(w in hay for w in ("title_ru", "name_ru", "(ru)", "(рос)", "по-русски", "російськ")):
                mapping.setdefault("title_ru", sel)
            elif any(w in hay for w in ("назв", "заголовок", "найменування", "title", "product_name", "name_uk")):
                mapping.setdefault("title_uk", sel)
            elif any(w in hay for w in ("артикул", "sku", "article", "код товару", "код/артикул", "vendor_code", "model")):
                mapping.setdefault("sku", sel)
            elif any(w in hay for w in ("ціна", "цена", "price", "вартість")):
                mapping.setdefault("price", sel)
            elif any(w in hay for w in ("наявн", "склад", "stock", "presence", "availability", "кількість")):
                mapping.setdefault("stock", sel)
            elif any(w in hay for w in ("категор", "розділ", "рубрик", "category")):
                mapping.setdefault("category", sel)
            elif any(w in hay for w in ("ключов", "пошуков", "keywords", "meta_keyword", "теги", "tags")):
                mapping.setdefault("keywords", sel)
            elif any(w in hay for w in ("бренд", "виробник", "марка", "brand", "manufacturer")):
                mapping.setdefault("brand", sel)
            elif (
                tag == "textarea"
                or item.get("contenteditable")
                or any(w in hay for w in ("опис", "описание", "description", "content"))
            ):
                mapping.setdefault("description", sel)

        return mapping

    # ------------------------------------------------------------------
    # 3. Self-Healing Validation Error Rescue Agent
    # ------------------------------------------------------------------
    async def rescue_validation_errors(
        self,
        error_texts: list[str],
        unfilled_fields: list[dict[str, Any]],
        card: GeneratedCardData,
    ) -> dict[str, str]:
        """
        Given validation error messages read from the page after submit
        (e.g. "Поле 'Гарантія' є обов'язковим") and unfilled inputs/selects,
        returns `{selector_or_label: value_to_fill}`.
        Works via Gemini if a key is available PLUS deterministic smart Ukrainian heuristics (0 tokens).
        """
        fixes = self._heuristic_rescue_validation_errors(error_texts, unfilled_fields, card)

        if unfilled_fields and error_texts:
            prompt = (
                "На сторінці збереження товару виникли помилки валідації:\n"
                f"Помилки: {json.dumps(error_texts, ensure_ascii=False)}\n"
                f"Незаповнені поля: {json.dumps(unfilled_fields[:30], ensure_ascii=False)}\n"
                f"Дані товару: назва='{card.title_uk}', бренд='{card.brand}', країна='{card.country}', "
                f"характеристики={json.dumps(card.specs, ensure_ascii=False)}\n"
                "Поверни JSON формату {\"<selector або label поля>\": \"<точне значення для заповнення>\"}. "
                "Для select-полів обирай ТІЛЬКИ значення зі списку allowed_options."
            )
            ai_fixes = await self._request_json_with_rotation(prompt)
            if isinstance(ai_fixes, dict):
                field_by_key: dict[str, dict[str, Any]] = {}
                for uf in unfilled_fields:
                    if uf.get("selector"):
                        field_by_key[str(uf["selector"])] = uf
                    if uf.get("label"):
                        field_by_key[str(uf["label"])] = uf

                for k, v in ai_fixes.items():
                    if not k or v is None or not str(v).strip():
                        continue
                    val_str = str(v).strip()
                    uf = field_by_key.get(k)
                    target_key = str(uf.get("selector") or k) if uf else str(k)
                    if uf and uf.get("allowed_options"):
                        coerced = match_value_to_allowed_options(val_str, list(uf["allowed_options"]))
                        if coerced:
                            fixes[target_key] = coerced
                    else:
                        fixes[target_key] = val_str

        return fixes

    @staticmethod
    def _heuristic_rescue_validation_errors(
        error_texts: list[str],
        unfilled_fields: list[dict[str, Any]],
        card: GeneratedCardData,
    ) -> dict[str, str]:
        """0-token self-healing heuristics for Ukrainian mandatory marketplace fields."""
        fixes: dict[str, str] = {}
        err_blob = " | ".join(error_texts or []).lower()

        # Extract quoted field labels from error banners (e.g. "Поле 'Гарантія' є обов'язковим")
        mentioned_labels: set[str] = set()
        for err in error_texts or []:
            for m in re.finditer(r"['\"«„]([^'\"»“]{2,60})['\"»“]", err):
                mentioned_labels.add(normalize_label(m.group(1)))

        default_by_group: dict[str, str] = {
            "warranty": card.specs.get("Гарантія") or "12 місяців",
            "country": card.country or card.specs.get("Країна-виробник") or "Китай",
            "condition": "Новий" if card.condition == "new" else "Вживаний",
            "unit": "шт.",
            "brand": card.brand or "OEM",
            "color": card.specs.get("Колір") or "Чорний",
            "headphone_type": card.specs.get("Тип навушників") or "Вакуумні",
            "connection_type": card.specs.get("Тип підключення") or "Бездротове",
            "microphone": card.specs.get("Мікрофон") or "Вбудований",
            "battery_capacity": card.specs.get("Ємність акумулятора") or "10000 mAh",
            "output_current": card.specs.get("Вихідний струм") or "2 A",
            "power": card.specs.get("Потужність") or "20 Вт",
            "material": card.specs.get("Матеріал") or "Пластик",
        }

        for uf in unfilled_fields or []:
            label = str(uf.get("label") or "").strip()
            selector = str(uf.get("selector") or label).strip()
            if not selector:
                continue

            norm_lbl = normalize_label(label)
            is_required = bool(uf.get("required")) or bool(uf.get("aria_invalid"))
            is_mentioned = bool(
                norm_lbl
                and (
                    norm_lbl in mentioned_labels
                    or norm_lbl in err_blob
                    or any(ml in norm_lbl or norm_lbl in ml for ml in mentioned_labels)
                )
            )
            if not (is_required or is_mentioned):
                continue

            grp = resolve_synonym_group(label)
            allowed_opts: list[str] = [str(o) for o in (uf.get("allowed_options") or []) if str(o).strip()]
            ftype = str(uf.get("field_type") or "text").lower()

            # Choose best candidate value
            candidate = ""
            if label in card.specs:
                candidate = card.specs[label]
            elif grp and grp in default_by_group:
                candidate = default_by_group[grp]
            elif "наявн" in norm_lbl:
                candidate = "В наявності"
            elif "одиниц" in norm_lbl or "вимір" in norm_lbl:
                candidate = "шт."
            elif "гарант" in norm_lbl:
                candidate = "12 місяців"
            elif "країн" in norm_lbl or "стран" in norm_lbl:
                candidate = card.country or "Китай"
            elif "стан" in norm_lbl or "состоян" in norm_lbl:
                candidate = "Новий"
            elif "ціна" in norm_lbl or "price" in norm_lbl:
                candidate = str(int(card.price or 100))
            elif ftype == "number":
                candidate = "1"

            if allowed_opts:
                matched = match_value_to_allowed_options(candidate, allowed_opts) if candidate else None
                if not matched:
                    # Pick first non-placeholder option as safe fallback for strict mandatory select
                    valid = [
                        o.strip()
                        for o in allowed_opts
                        if o.strip() and not o.strip().startswith("-") and "оберіть" not in o.lower() and "не обрано" not in o.lower()
                    ]
                    matched = valid[0] if valid else None
                if matched:
                    fixes[selector] = matched
            elif candidate:
                fixes[selector] = candidate

        # If error_texts mentioned a known field and unfilled_fields was empty or lacked it, provide label fallback
        if not fixes and error_texts:
            if "гарант" in err_blob:
                fixes["Гарантія"] = "12 місяців"
            if "країн" in err_blob:
                fixes["Країна-виробник"] = card.country or "Китай"
            if "стан" in err_blob:
                fixes["Стан"] = "Новий"
            if "одиниц" in err_blob:
                fixes["Одиниця виміру"] = "шт."

        return fixes
