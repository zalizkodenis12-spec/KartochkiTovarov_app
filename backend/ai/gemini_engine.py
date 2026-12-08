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

import httpx
from google import genai
from google.genai import types
from rapidfuzz import fuzz

from ..db import Database
from ..ingestion.catalog_crawler import (
    estimate_nfc_card_weight_kg,
    extract_dimensions_from_text,
    extract_packaging_from_text,
)
from ..models import (
    CategoryFieldOption,
    FieldFillSettings,
    GeneratedCardData,
    ProductDimensions,
    RawProductInput,
    WholesaleTier,
)
from .category_matcher import (
    detect_category_hint,
    match_specs_to_category_fields,
    match_value_to_allowed_options,
    normalize_label,
    resolve_synonym_group,
)
from .seo_sanitizer import (
    calculate_price,
    clean_keywords,
    clean_text,
    clean_title,
    format_description,
    sanitize_generated_card,
)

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

# Deterministic UK -> RU phrase & word dictionary for reliable bilingual generation even offline
_UK_TO_RU_PHRASES: tuple[tuple[str, str], ...] = (
    ("під відгуки", "для отзывов"),
    ("для відгуків", "для отзывов"),
    ("залиште нам відгук", "оставьте нам отзыв"),
    ("із заокругленими краями", "со скругленными краями"),
    ("міцний акрил товщиною", "прочный акрил толщиной"),
    ("пвх-пластик товщиною", "ПВХ-пластик толщиной"),
    ("наліпка з ламінованого оракалу", "наклейка из ламинированного оракала"),
    ("зона під qr-код", "зона под QR-код"),
    ("з qr-кодом", "с QR-кодом"),
    ("вбудований чип", "встроенный чип"),
    ("двосторонній тонкий скотч", "двусторонний тонкий скотч"),
    ("форма та розмір", "форма и размер"),
    ("матеріал основи", "материал основы"),
    ("покриття та друк", "покрытие и печать"),
    ("кріплення ззаду", "крепление сзади"),
    ("країна-виробник", "страна-производитель"),
    ("країна виробник", "страна производитель"),
    ("ємність акумулятора", "емкость аккумулятора"),
    ("ємність батареї", "емкость батареи"),
    ("вихідний струм", "выходной ток"),
    ("тип підключення", "тип подключения"),
    ("тип навушників", "тип наушников"),
    ("інтерфейс підключення", "интерфейс подключения"),
    ("одиниця виміру", "единица измерения"),
    ("в наявності", "в наличии"),
    ("під замовлення", "под заказ"),
    ("немає в наявності", "нет в наличии"),
    ("для щоденного використання", "для ежедневного использования"),
    ("контроль якості", "контроль качества"),
    ("навушники бездротові", "наушники беспроводные"),
    ("бездротові навушники", "беспроводные наушники"),
    ("зарядний пристрій", "зарядное устройство"),
    ("зовнішній акумулятор", "внешний аккумулятор"),
    ("універсальна мобільна батарея", "универсальная мобильная батарея"),
    ("захисне скло", "защитное стекло"),
    ("синьо-біла", "сине-белая"),
    ("чорно-біла", "черно-белая"),
    ("чорно-білий", "черно-белый"),
    ("синьо-білий", "сине-белый"),
    ("біло-чорна", "бело-черная"),
    ("під instagram", "для Instagram"),
    ("під tiktok", "для TikTok"),
    ("під google", "для Google"),
    ("під telegram", "для Telegram"),
    ("під wi-fi", "для Wi-Fi"),
    ("під меню", "для меню"),
    ("від бренду", "от бренда"),
    ("для бізнесу", "для бизнеса"),
    ("надійне та практичне рішення", "надежное и практичное решение"),
    ("продуману ергономіку", "продуманную эргономику"),
    ("якісні матеріали", "качественные материалы"),
    ("стабільну роботу", "стабильную работу"),
    ("перед відправленням", "перед отправкой"),
    ("одразу після розпакування", "сразу после распаковки"),
    ("на подарунок", "в подарок"),
    ("для власного користування", "для личного использования"),
    ("без батарейок", "без батареек"),
    ("без підзарядки", "без подзарядки"),
    ("одним дотиком", "одним касанием"),
    ("сучасного дизайну", "современного дизайна"),
)

_UK_TO_RU_WORDS: dict[str, str] = {
    "картка": "карточка",
    "картки": "карточки",
    "картку": "карточку",
    "карток": "карточек",
    "карточка": "карточка",
    "карточки": "карточки",
    "візитка": "визитка",
    "візитки": "визитки",
    "табличка": "табличка",
    "таблички": "таблички",
    "наліпка": "наклейка",
    "наліпки": "наклейки",
    "квадратна": "квадратная",
    "квадратний": "квадратный",
    "прямокутна": "прямоугольная",
    "прямокутний": "прямоугольный",
    "кругла": "круглая",
    "круглий": "круглый",
    "настільна": "настольная",
    "настільний": "настольный",
    "чорна": "черная",
    "чорний": "черный",
    "чорні": "черные",
    "біла": "белая",
    "білий": "белый",
    "білі": "белые",
    "синя": "синяя",
    "синій": "синий",
    "сині": "синие",
    "сіра": "серая",
    "сірий": "серый",
    "червона": "красная",
    "червоний": "красный",
    "зелена": "зеленая",
    "зелений": "зеленый",
    "рожева": "розовая",
    "рожевий": "розовый",
    "бежева": "бежевая",
    "бежевий": "бежевый",
    "фіолетова": "фиолетовая",
    "фіолетовий": "фиолетовый",
    "срібляста": "серебристая",
    "сріблястий": "серебристый",
    "золота": "золотая",
    "золотий": "золотой",
    "жовта": "желтая",
    "жовтий": "желтый",
    "матовий": "матовый",
    "матова": "матовая",
    "глянцевий": "глянцевый",
    "глянцева": "глянцевая",
    "прозорий": "прозрачный",
    "прозора": "прозрачная",
    "відгуки": "отзывы",
    "відгуків": "отзывов",
    "відгук": "отзыв",
    "навушники": "наушники",
    "гарнітура": "гарнитура",
    "бездротові": "беспроводные",
    "бездротове": "беспроводное",
    "бездротовий": "беспроводной",
    "дротові": "проводные",
    "дротове": "проводное",
    "вакуумні": "вакуумные",
    "вкладиші": "вкладыши",
    "накладні": "накладные",
    "повнорозмірні": "полноразмерные",
    "мікрофон": "микрофон",
    "вбудований": "встроенный",
    "павербанк": "повербанк",
    "повербанк": "повербанк",
    "акумулятор": "аккумулятор",
    "батарея": "батарея",
    "ємність": "емкость",
    "потужність": "мощность",
    "струм": "ток",
    "напруга": "напряжение",
    "колір": "цвет",
    "матеріал": "материал",
    "матеріали": "материалы",
    "акрил": "акрил",
    "акрилова": "акриловая",
    "акриловий": "акриловый",
    "пластик": "пластик",
    "пластикова": "пластиковая",
    "метал": "металл",
    "металева": "металлическая",
    "розмір": "размер",
    "розміри": "размеры",
    "діаметр": "диаметр",
    "товщина": "толщина",
    "товщиною": "толщиной",
    "висота": "высота",
    "ширина": "ширина",
    "довжина": "длина",
    "вага": "вес",
    "гарантія": "гарантия",
    "місяців": "месяцев",
    "місяці": "месяца",
    "місяць": "месяц",
    "рік": "год",
    "роки": "года",
    "новий": "новый",
    "нова": "новая",
    "нове": "новое",
    "нові": "новые",
    "вживаний": "б/у",
    "стан": "состояние",
    "україна": "Украина",
    "україні": "Украине",
    "китай": "Китай",
    "німеччина": "Германия",
    "польща": "Польша",
    "під": "для",
    "та": "и",
    "і": "и",
    "й": "и",
    "з": "с",
    "із": "со",
    "зі": "со",
    "від": "от",
    "до": "до",
    "для": "для",
    "без": "без",
    "або": "или",
    "яке": "которое",
    "який": "который",
    "яка": "которая",
    "які": "которые",
    "що": "что",
    "цей": "этот",
    "ця": "эта",
    "це": "это",
    "ці": "эти",
    "пристрій": "устройство",
    "товар": "товар",
    "товари": "товары",
    "товарів": "товаров",
    "виріб": "изделие",
    "рішення": "решение",
    "загального": "общего",
    "призначення": "назначения",
    "інші": "другие",
    "преміум": "премиум",
    "стильна": "стильная",
    "стильний": "стильный",
    "зручна": "удобная",
    "зручний": "удобный",
    "зручно": "удобно",
    "надійна": "надежная",
    "надійний": "надежный",
    "надійне": "надежное",
    "надійність": "надежность",
    "практична": "практичная",
    "практичний": "практичный",
    "практичне": "практичное",
    "міцний": "прочный",
    "міцна": "прочная",
    "міцне": "прочное",
    "міцні": "прочные",
    "якісне": "качественное",
    "якісний": "качественный",
    "якісна": "качественная",
    "виконання": "исполнение",
    "перевірена": "проверенная",
    "ергономіка": "эргономика",
    "конструкція": "конструкция",
    "щоденного": "ежедневного",
    "використання": "использования",
    "експлуатації": "эксплуатации",
    "повсякденній": "повседневной",
    "довговічність": "долговечность",
    "забезпечує": "обеспечивает",
    "дозволяє": "позволяет",
    "вирізняється": "отличается",
    "поєднує": "сочетает",
    "поєднання": "сочетание",
    "проходить": "проходит",
    "ретельний": "тщательный",
    "ретельно": "тщательно",
    "підібраними": "подобранными",
    "сучасним": "современным",
    "сучасний": "современный",
    "сучасна": "современная",
    "сучасне": "современное",
    "клієнт": "клиент",
    "клієнтам": "клиентам",
    "клієнтів": "клиентов",
    "сторінка": "страница",
    "сторінку": "страницу",
    "миттєво": "мгновенно",
    "швидко": "быстро",
    "працює": "работает",
    "поверхня": "поверхность",
    "поверхні": "поверхности",
    "стійка": "стойка",
    "стійці": "стойке",
    "кріплення": "крепление",
    "покриття": "покрытие",
    "друк": "печать",
    "ламінація": "ламинация",
    "скотч": "скотч",
    "двосторонній": "двусторонний",
    "чохол": "чехол",
    "кабель": "кабель",
    "шнур": "шнур",
    "зарядка": "зарядка",
    "адаптер": "адаптер",
    "перехідник": "переходник",
    "світильник": "светильник",
    "лампа": "лампа",
    "ліхтар": "фонарь",
    "тримач": "держатель",
    "підставка": "подставка",
    "маг": "мАч",
    "вт": "Вт",
    "шт": "шт",
    "см": "см",
    "мм": "мм",
    "кг": "кг",
    "грн": "грн",
    "так": "да",
    "ні": "нет",
}

_UK_CHAR_TO_RU = str.maketrans({
    "і": "и",
    "І": "И",
    "ї": "и",
    "Ї": "И",
    "є": "е",
    "Є": "Е",
    "ґ": "г",
    "Ґ": "Г",
})

_UK_SPECIFIC_LETTERS_RE = re.compile(r"[іїєґІЇЄҐ]")
_UK_WORD_HINT_RE = re.compile(
    r"(?<![A-Za-zА-Яа-яІіЇїЄєҐґ])(?:під|відгук\w*|картк\w*|наліпк\w*|візитк\w*|табличк\w*|наявност\w*|виробник\w*|пристрій|щоденн\w*|забезпечу\w*|дозволя\w*|вирізня\w*)(?![A-Za-zА-Яа-яІіЇїЄєҐґ])",
    re.IGNORECASE,
)

_LANG_ALIASES: dict[str, str] = {
    "ua": "uk",
    "uk": "uk",
    "ukr": "uk",
    "ukrainian": "uk",
    "укр": "uk",
    "українська": "uk",
    "украинский": "uk",
    "ru": "ru",
    "rus": "ru",
    "russian": "ru",
    "рос": "ru",
    "рус": "ru",
    "російська": "ru",
    "русский": "ru",
    "en": "en",
    "eng": "en",
    "english": "en",
    "англ": "en",
    "англійська": "en",
    "английский": "en",
    "pl": "pl",
    "pol": "pl",
    "polish": "pl",
    "пол": "pl",
    "польська": "pl",
    "польский": "pl",
    "de": "de",
    "deu": "de",
    "ger": "de",
    "german": "de",
    "нім": "de",
    "німецька": "de",
    "немецкий": "de",
    "fr": "fr",
    "fra": "fr",
    "fre": "fr",
    "french": "fr",
    "фр": "fr",
    "французька": "fr",
    "французский": "fr",
    "es": "es",
    "spa": "es",
    "spanish": "es",
    "ісп": "es",
    "іспанська": "es",
    "испанский": "es",
    "it": "it",
    "ita": "it",
    "italian": "it",
    "італ": "it",
    "італійська": "it",
    "итальянский": "it",
    "cs": "cs",
    "cz": "cs",
    "ces": "cs",
    "czech": "cs",
    "чес": "cs",
    "чеська": "cs",
    "чешский": "cs",
    "ro": "ro",
    "ron": "ro",
    "rom": "ro",
    "romanian": "ro",
    "рум": "ro",
    "румунська": "ro",
    "румынский": "ro",
    "tr": "tr",
    "tur": "tr",
    "turkish": "tr",
    "тур": "tr",
    "турецька": "tr",
    "турецкий": "tr",
    "pt": "pt",
    "por": "pt",
    "portuguese": "pt",
    "nl": "nl",
    "dutch": "nl",
    "hu": "hu",
    "hungarian": "hu",
    "sk": "sk",
    "slovak": "sk",
    "bg": "bg",
    "bulgarian": "bg",
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-tw": "zh-TW",
    "ja": "ja",
    "jp": "ja",
    "ko": "ko",
    "kr": "ko",
    "ar": "ar",
    "he": "he",
    "sv": "sv",
    "no": "no",
    "da": "da",
    "fi": "fi",
    "lt": "lt",
    "lv": "lv",
    "et": "et",
    "ka": "ka",
    "kk": "kk",
    "uz": "uz",
}

_LANG_DISPLAY_NAMES: dict[str, str] = {
    "uk": "Ukrainian",
    "ru": "Russian",
    "en": "English",
    "pl": "Polish",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "cs": "Czech",
    "ro": "Romanian",
    "tr": "Turkish",
    "pt": "Portuguese",
    "nl": "Dutch",
    "hu": "Hungarian",
    "sk": "Slovak",
    "bg": "Bulgarian",
    "zh-CN": "Simplified Chinese",
    "zh-TW": "Traditional Chinese",
    "ja": "Japanese",
    "ko": "Korean",
}


def normalize_lang_code(target_lang: str) -> str:
    raw = (target_lang or "").strip().lower().replace("_", "-")
    if not raw:
        return "ru"
    if raw in _LANG_ALIASES:
        return _LANG_ALIASES[raw]
    # Handle locale tags like "ru-ru", "uk-ua", "en-us"
    base = raw.split("-")[0]
    if raw.startswith("zh-"):
        return "zh-TW" if raw.endswith(("tw", "hk", "hant")) else "zh-CN"
    if base in _LANG_ALIASES:
        return _LANG_ALIASES[base]
    return raw


def _has_ukrainian_letters(text: str) -> bool:
    return bool(_UK_SPECIFIC_LETTERS_RE.search(text or ""))


def _preserve_case(template: str, replacement: str) -> str:
    if not template or not replacement:
        return replacement
    if template.isupper() and len(template) > 1:
        return replacement.upper()
    if template[0].isupper() and replacement[0].islower():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _translate_uk_to_ru_line(text: str) -> str:
    """Deterministic single-line Ukrainian -> Russian translator guaranteeing 0 Ukrainian letters."""
    if not text or not text.strip():
        return ""
    out = str(text)
    for uk_p, ru_p in _UK_TO_RU_PHRASES:
        pat = re.compile(
            r"(?<![A-Za-zА-Яа-яІіЇїЄєҐґ])" + re.escape(uk_p) + r"(?![A-Za-zА-Яа-яІіЇїЄєҐґ])",
            re.IGNORECASE,
        )
        out = pat.sub(lambda m, r=ru_p: _preserve_case(m.group(0), r), out)

    def _word_repl(match: re.Match[str]) -> str:
        word = match.group(0)
        lw = word.lower()
        if lw in _UK_TO_RU_WORDS:
            return _preserve_case(word, _UK_TO_RU_WORDS[lw])
        return word

    out = re.sub(r"[А-Яа-яІіЇїЄєҐґ]+(?:-[А-Яа-яІіЇїЄєҐґ]+)*", _word_repl, out)
    out = out.translate(_UK_CHAR_TO_RU)
    out = re.sub(r"([А-Яа-я])['’]([яюеёЯЮЕЁ])", r"\1ъ\2", out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def _translate_uk_to_ru(text: str) -> str:
    """Deterministic Ukrainian -> Russian translator preserving paragraph/line breaks."""
    if not text or not text.strip():
        return ""
    if "\n" not in text:
        return _translate_uk_to_ru_line(text)
    lines = text.splitlines()
    return "\n".join(_translate_uk_to_ru_line(ln) if ln.strip() else "" for ln in lines).strip()


def _translate_html_uk_to_ru(html_text: str) -> str:
    """Deterministic HTML-safe Ukrainian -> Russian translator (leaves HTML tags untouched)."""
    if not html_text or not html_text.strip():
        return ""
    parts = re.split(r"(<[^>]+>)", html_text)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("<") and part.endswith(">"):
            out.append(part)
        elif part.strip():
            lead = part[: len(part) - len(part.lstrip())]
            trail = part[len(part.rstrip()) :]
            out.append(lead + _translate_uk_to_ru(part.strip()) + trail)
        else:
            out.append(part)
    return "".join(out)


def _resolve_card_dimensions(
    raw: RawProductInput,
    specs: dict[str, str],
    title: str,
) -> ProductDimensions:
    """Combines raw.dimensions with parsed specs/description; estimates physical weight ONLY for NFC cards when missing."""
    parsed = extract_dimensions_from_text(specs, raw.raw_description, title)
    base = raw.dimensions
    length_cm = (base.length_cm if base else None) if (base and base.length_cm is not None) else (parsed.length_cm if parsed else None)
    width_cm = (base.width_cm if base else None) if (base and base.width_cm is not None) else (parsed.width_cm if parsed else None)
    height_cm = (base.height_cm if base else None) if (base and base.height_cm is not None) else (parsed.height_cm if parsed else None)
    weight_kg = (base.weight_kg if base else None) if (base and base.weight_kg is not None) else (parsed.weight_kg if parsed else None)

    if weight_kg is None:
        provisional = ProductDimensions(
            length_cm=length_cm,
            width_cm=width_cm,
            height_cm=height_cm,
            weight_kg=None,
        )
        weight_kg = estimate_nfc_card_weight_kg(
            title or raw.raw_title,
            specs or raw.raw_specs,
            provisional,
        )

    return ProductDimensions(
        length_cm=length_cm,
        width_cm=width_cm,
        height_cm=height_cm,
        weight_kg=weight_kg,
    )


def _infer_packaging_type(
    raw_packaging: str = "",
    specs: dict[str, str] | None = None,
    raw_description: str = "",
) -> str:
    """STRICT REAL-DATA: Returns packaging ONLY when genuinely present in source data; never fabricates."""
    return extract_packaging_from_text(specs, raw_description, explicit=raw_packaging)


def _infer_folder_group_card(title: str, raw_folder: str, cat_hint: str) -> str:
    if raw_folder and raw_folder.strip():
        return raw_folder.strip()
    if "nfc" in (title or "").lower():
        return "NFC картки"
    leaf = (cat_hint or "").split(">")[-1].split("/")[-1].strip()
    return leaf or "Товари"


def _infer_related_query(title: str, brand: str, folder_group: str) -> str:
    low = (title or "").lower()
    if "nfc" in low:
        return "NFC картка"
    words = re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]{3,}", title or "")
    if words and brand and brand.lower() != words[0].lower():
        return f"{words[0]} {brand}".strip()
    if words:
        return " ".join(words[:2]).strip()
    return folder_group or "Товар"


def _infer_instruction_text(title: str, specs: dict[str, str]) -> str:
    low = (title or "").lower()
    if "nfc" in low:
        qr_note = " або відсканувати QR-код камерою" if "qr" in low else ""
        return (
            "Зніміть захисну плівку з двостороннього скотчу на звороті та закріпіть картку на чистій сухій поверхні "
            "(каса, стійка адміністратора, столик). Для відкриття сторінки клієнту достатньо піднести розблокований "
            f"смартфон із увімкненим NFC до центру картки{qr_note}. Працює без батарейок та підзарядки."
        )
    if any(w in low for w in ("навушник", "наушник", "tws", "гарнітур")):
        return (
            "Перед першим використанням зарядіть пристрій, увімкніть Bluetooth на смартфоні та оберіть модель "
            "у списку доступних пристроїв для швидкого сполучення."
        )
    if any(w in low for w in ("павербанк", "повербанк", "powerbank")):
        return (
            "Зарядіть акумулятор до 100% перед першим циклом використання, підключіть гаджет через сумісний кабель "
            "та уникайте перегріву чи потрапляння вологи."
        )
    return (
        f"Перед використанням перевірте цілісність виробу «{title}» та дотримуйтесь базових правил експлуатації "
        "й зберігання у сухому місці."
    )


def _apply_wholesale_tiers(
    raw_tiers: list[WholesaleTier],
    settings: FieldFillSettings,
) -> list[WholesaleTier]:
    if not raw_tiers:
        return []
    has_markup = bool(settings.price_markup_percent or settings.price_markup_fixed_uah)
    out: list[WholesaleTier] = []
    for t in raw_tiers:
        p = calculate_price(t.price, settings) if has_markup else float(t.price)
        if p is not None and p > 0 and t.min_qty > 1:
            out.append(WholesaleTier(min_qty=int(t.min_qty), price=float(p)))
    out.sort(key=lambda x: x.min_qty)
    return out


def _build_meta_fields(
    title_uk: str,
    title_ru: str,
    desc_uk: str,
    sku: str,
    brand: str,
    keywords_uk: list[str],
    keywords_ru: list[str],
    price: float | None,
    currency: str,
    settings: FieldFillSettings,
) -> tuple[str, str, str]:
    mt_base = f"{title_uk} — купити в Україні" if len(title_uk) <= 52 else title_uk
    if sku and len(mt_base) + len(sku) + 3 <= 75 and sku.lower() not in mt_base.lower():
        mt_base = f"{mt_base} ({sku})"
    meta_title = clean_title(mt_base, settings)[:80]

    first_para = (desc_uk.split("\n\n")[0] if desc_uk else "").strip()
    if not first_para:
        first_para = f"{title_uk} — якісний товар із швидкою доставкою по Україні."
    price_part = f" Ціна {int(price)} {currency}." if price and price > 0 else ""
    md_raw = f"{first_para}{price_part}".strip()
    meta_description = clean_text(md_raw, settings, is_title=False)
    if len(meta_description) > 165:
        meta_description = meta_description[:162].rsplit(" ", 1)[0].rstrip(".,;:-") + "..."

    all_kw = clean_keywords([*keywords_uk[:7], *keywords_ru[:5], title_uk, title_ru, brand], settings)
    meta_keywords = ", ".join(all_kw[:12])
    return meta_title, meta_description, meta_keywords


def _build_ru_offline_description(
    title_ru: str,
    brand: str,
    specs: dict[str, str],
    raw_desc: str,
    settings: FieldFillSettings,
) -> tuple[str, str]:
    """Synthesizes natural Russian plain + HTML description at 0 tokens."""
    if not settings.fill_description:
        return "", ""
    low = title_ru.lower()
    brand_phrase = f" от бренда {brand}" if brand and brand.lower() not in low else ""
    if "nfc" in low:
        p1 = (
            f"{title_ru}{brand_phrase} — современное и эффективное решение для бизнеса, "
            "позволяющее клиентам переходить на нужную страницу одним касанием смартфона."
        )
        if raw_desc and len(raw_desc.strip()) > 30:
            p2 = _translate_uk_to_ru(raw_desc.strip())
        else:
            p2 = (
                "Карточка работает без батареек и приложений: встроенный NFC-чип мгновенно срабатывает "
                "при поднесении смартфона, ускоряя сбор отзывов и подписок."
            )
        p3 = (
            "Износостойкие материалы, аккуратная ламинация и надежное крепление обеспечивают "
            "длительный срок службы в кафе, салонах, магазинах и офисах."
        )
        p4 = (
            "Компактный формат легко размещается на стойке администратора, столике или возле кассы, "
            "органично вписываясь в интерьер заведения."
        )
    else:
        p1 = (
            f"{title_ru}{brand_phrase} — надежное и практичное решение для ежедневного использования, "
            "сочетающее продуманную эргономику, качественные материалы и стабильную работу."
        )
        if raw_desc and len(raw_desc.strip()) > 30:
            p2 = _translate_uk_to_ru(raw_desc.strip())
        else:
            spec_highlights = [
                f"{_translate_uk_to_ru(k).lower()}: {_translate_uk_to_ru(v)}"
                for k, v in list(specs.items())[:4]
                if k.lower() not in {"стан", "состояние"}
            ]
            spec_str = ", ".join(spec_highlights) if spec_highlights else "современным стандартам качества"
            p2 = (
                f"Модель отличается тщательно подобранными характеристиками ({spec_str}), "
                "обеспечивающими комфорт в повседневной эксплуатации и долговечность."
            )
        p3 = (
            "Товар проходит проверку качества перед отправкой, удобен при транспортировке "
            "и полностью готов к работе сразу после распаковки."
        )
        p4 = (
            "Оптимальное сочетание функциональности и лаконичного дизайна делает эту модель "
            "удачным выбором как для личного использования, так и в качестве подарка."
        )

    paragraphs_ru = [p1, p2, p3, p4][: max(1, settings.paragraphs_count)]
    bullets_ru: list[str] = []
    if settings.include_bullets:
        bullets_ru = [
            f"Качественное исполнение и проверенная надежность{f' {brand}' if brand else ''}",
            "Удобное использование и продуманная конструкция для ежедневного комфорта",
        ]
        for k, v in list(specs.items())[:3]:
            bullets_ru.append(f"{_translate_uk_to_ru(k)}: {_translate_uk_to_ru(v)}")

    return format_description(paragraphs_ru, bullets_ru if settings.include_bullets else None, settings)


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

    async def _request_json_with_rotation(
        self, prompt: str, timeout_sec: float = 25.0
    ) -> dict[str, Any] | None:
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
                    timeout=timeout_sec,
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

    async def _request_text_with_rotation(
        self, prompt: str, timeout_sec: float = 10.0
    ) -> str | None:
        """Attempts a plain-text prompt across active Gemini keys with fast timeout & rotation."""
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
                        self._call_gemini_sync, plain_key, model_name, prompt, False
                    ),
                    timeout=timeout_sec,
                )
                cleaned = (raw_resp or "").strip()
                if cleaned:
                    self._record_success(key_id)
                    return cleaned
                self._record_failure(key_id, cooldown_sec=5.0, err_msg="Empty text response")
            except Exception as exc:
                self._record_failure(key_id, cooldown_sec=65.0, err_msg=str(exc))
                continue

    @staticmethod
    def _strip_translation_wrappers(text: str) -> str:
        s = (text or "").strip()
        if s.startswith("```"):
            s = re.sub(r"^```(?:html|xml|text|markdown)?\s*", "", s, flags=re.IGNORECASE)
            s = re.sub(r"\s*```$", "", s)
        return s.strip()

    @staticmethod
    def _split_plain_for_translate(text: str, max_len: int = 1400) -> list[str]:
        """Splits long plain text by paragraphs/sentences without exceeding max_len per chunk."""
        if len(text) <= max_len:
            return [text]
        chunks: list[str] = []
        paras = text.split("\n\n")
        for para in paras:
            if len(para) <= max_len:
                chunks.append(para)
                continue
            buf = ""
            for sent in re.split(r"(?<=[.!?])\s+|\n", para):
                if not sent:
                    continue
                if len(buf) + len(sent) + 1 <= max_len:
                    buf = f"{buf} {sent}".strip() if buf else sent
                else:
                    if buf:
                        chunks.append(buf)
                    if len(sent) <= max_len:
                        buf = sent
                    else:
                        for i in range(0, len(sent), max_len):
                            chunks.append(sent[i : i + max_len])
                        buf = ""
            if buf:
                chunks.append(buf)
        return chunks

    async def _google_translate_chunk(
        self,
        client: httpx.AsyncClient,
        chunk: str,
        target_lang: str,
    ) -> str | None:
        if not chunk or not chunk.strip():
            return chunk
        # When translating into Russian from Ukrainian-looking text, hint sl=uk so Google Translate
        # doesn't mistake short Ukrainian phrases for Russian and leave words like "під" untouched.
        looks_uk = bool(_has_ukrainian_letters(chunk) or _UK_WORD_HINT_RE.search(chunk))
        sl = "uk" if (target_lang == "ru" and looks_uk) else "auto"

        now = time.time()
        cooldowns: dict[str, float] = getattr(self, "_tr_ep_cooldowns", {})
        if not hasattr(self, "_tr_ep_cooldowns"):
            self._tr_ep_cooldowns = cooldowns

        # 1 & 2: Google Translate public endpoints (gtx -> tw-ob)
        for ep_name, client_param in (("gtx", "gtx"), ("tw-ob", "tw-ob")):
            if cooldowns.get(ep_name, 0.0) > now:
                continue
            try:
                resp = await client.get(
                    "https://translate.googleapis.com/translate_a/single",
                    params={
                        "client": client_param,
                        "sl": sl,
                        "tl": target_lang,
                        "dt": "t",
                        "q": chunk,
                    },
                )
                if resp.status_code == 429:
                    cooldowns[ep_name] = now + 300.0
                    continue
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        out = "".join(
                            str(seg[0])
                            for seg in data[0]
                            if isinstance(seg, list) and seg and seg[0] is not None
                        )
                        if out.strip():
                            return out
            except Exception:
                continue

        # 3: Google Chrome dict extension public endpoint (clients5)
        if cooldowns.get("clients5", 0.0) <= now:
            try:
                resp = await client.get(
                    "https://clients5.google.com/translate_a/t",
                    params={
                        "client": "dict-chrome-ex",
                        "sl": sl,
                        "tl": target_lang,
                        "q": chunk,
                    },
                )
                if resp.status_code == 429:
                    cooldowns["clients5"] = now + 300.0
                elif resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and data:
                        first = data[0]
                        out = str(first[0]) if isinstance(first, list) and first else str(first)
                        if out.strip():
                            return out
            except Exception:
                pass

        # 4: Free MyMemory fallback (max ~500 chars per query)
        if len(chunk) <= 480 and cooldowns.get("mymemory", 0.0) <= now:
            src_guess = "uk" if looks_uk else ("ru" if re.search(r"[А-Яа-я]", chunk) else "en")
            if src_guess != target_lang:
                try:
                    resp = await client.get(
                        "https://api.mymemory.translated.net/get",
                        params={"q": chunk, "langpair": f"{src_guess}|{target_lang}"},
                    )
                    if resp.status_code == 429:
                        cooldowns["mymemory"] = now + 300.0
                    elif resp.status_code == 200:
                        data = resp.json()
                        tr_text = str((data.get("responseData") or {}).get("translatedText") or "").strip()
                        if tr_text and "MYMEMORY WARNING" not in tr_text.upper():
                            return tr_text
                except Exception:
                    pass

        return None

    async def _google_translate_text(
        self,
        text: str,
        target_lang: str,
        is_html: bool = False,
    ) -> str | None:
        """Translates plain text or HTML via free public Google Translate endpoint (130+ languages)."""
        if not text or not text.strip():
            return ""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
        try:
            async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
                if is_html:
                    parts = re.split(r"(<[^>]+>)", text)
                    sem = asyncio.Semaphore(5)

                    async def _tr_seg(seg: str) -> str | None:
                        if not seg or (seg.startswith("<") and seg.endswith(">")) or not seg.strip():
                            return seg
                        lead = seg[: len(seg) - len(seg.lstrip())]
                        trail = seg[len(seg.rstrip()) :]
                        inner = seg.strip()
                        async with sem:
                            if len(inner) <= 1400:
                                tr = await self._google_translate_chunk(client, inner, target_lang)
                            else:
                                sub_chunks = self._split_plain_for_translate(inner, max_len=1400)
                                sub_res = [
                                    await self._google_translate_chunk(client, sc, target_lang)
                                    for sc in sub_chunks
                                ]
                                if any(r is None for r in sub_res):
                                    return None
                                tr = " ".join(r for r in sub_res if r is not None)
                        if tr is None:
                            return None
                        return f"{lead}{tr}{trail}"

                    translated_parts = await asyncio.gather(*[_tr_seg(p) for p in parts])
                    if any(tp is None for tp in translated_parts):
                        return None
                    return "".join(tp for tp in translated_parts if tp is not None)

                # Plain text: split by paragraphs so \n\n layout is preserved
                paragraphs = text.split("\n\n")
                sem = asyncio.Semaphore(5)

                async def _tr_para(para: str) -> str | None:
                    if not para.strip():
                        return para
                    sub_chunks = self._split_plain_for_translate(para, max_len=1400)
                    async with sem:
                        out_sub: list[str] = []
                        for sc in sub_chunks:
                            tr = await self._google_translate_chunk(client, sc, target_lang)
                            if tr is None:
                                return None
                            out_sub.append(tr)
                        return " ".join(out_sub)

                translated_paras = await asyncio.gather(*[_tr_para(p) for p in paragraphs])
                if any(tp is None for tp in translated_paras):
                    return None
                return "\n\n".join(tp for tp in translated_paras if tp is not None)
        except Exception:
            return None

    async def translate_text(
        self,
        text: str,
        target_lang: str,
        is_html: bool = False,
        *,
        prefer_gemini: bool = True,
    ) -> str:
        """
        Universal multi-language translator supporting 130+ languages:
          1. Gemini (fast 10s timeout) preserving HTML tags & brand names
          2. Free HTTPS Google Translate public endpoint (zero API keys, <0.4s)
          3. Offline deterministic UK->RU fallback guaranteeing zero [іїєґІЇЄҐ] for target 'ru'
        """
        if not text or not text.strip():
            return ""
        lang = normalize_lang_code(target_lang)
        lang_name = _LANG_DISPLAY_NAMES.get(lang, lang)

        # Strategy 1: Gemini (when active keys exist and prefer_gemini=True)
        if prefer_gemini:
            html_rule = (
                "Preserve ALL HTML tags, attributes, and structure identically; translate ONLY visible text inside tags. "
                if is_html
                else "Preserve paragraph breaks and bullet points. "
            )
            prompt = (
                f"Translate the following e-commerce product text into pure {lang_name} (ISO code: {lang}).\n"
                f"{html_rule}"
                "Keep brand names, product codes, and tech acronyms unchanged (e.g. NFC, Google, Instagram, TikTok, QR, 3M, Wi-Fi, USB, Bluetooth).\n"
                "Return ONLY the translated text with no quotes, markdown fences, or explanations.\n\n"
                f"{text}"
            )
            gem_out = await self._request_text_with_rotation(prompt, timeout_sec=10.0)
            if gem_out:
                gem_clean = self._strip_translation_wrappers(gem_out)
                if gem_clean:
                    if lang == "ru" and _has_ukrainian_letters(gem_clean):
                        gem_clean = ""  # fall through to Google Translate
                    if gem_clean:
                        return gem_clean

        # Strategy 2: Free HTTPS Google Translate public endpoint
        gt_out = await self._google_translate_text(text, lang, is_html=is_html)
        if gt_out and gt_out.strip():
            if lang == "ru" and _has_ukrainian_letters(gt_out):
                gt_out = _translate_html_uk_to_ru(gt_out) if is_html else _translate_uk_to_ru(gt_out)
            return gt_out

        # Strategy 3: Final offline fallback (guaranteed 0 Ukrainian letters for 'ru')
        if lang == "ru":
            return _translate_html_uk_to_ru(text) if is_html else _translate_uk_to_ru(text)
        return text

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
        # STRICT NO-FAKE-DATA: NEVER synthesize fake SKU (DWS-...) when raw.sku is empty
        sku = raw.sku.strip()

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

            raw_paras_uk = ai_json.get("paragraphs_uk") or ai_json.get("description_uk") or ""
            if isinstance(raw_paras_uk, list):
                desc_uk_source = "\n\n".join(str(x) for x in raw_paras_uk if x)
            else:
                desc_uk_source = str(raw_paras_uk)

            raw_paras_ru = ai_json.get("paragraphs_ru") or ai_json.get("description_ru") or ""
            if isinstance(raw_paras_ru, list):
                desc_ru_source = "\n\n".join(str(x) for x in raw_paras_ru if x)
            else:
                desc_ru_source = str(raw_paras_ru)

            bullets_uk = (
                [str(b) for b in (ai_json.get("bullets_uk") or []) if b]
                if (settings.fill_description and settings.include_bullets)
                else []
            )
            bullets_ru = (
                [str(b) for b in (ai_json.get("bullets_ru") or []) if b]
                if (settings.fill_description and settings.include_bullets)
                else []
            )

            title_uk_raw = str(ai_json.get("title_uk") or raw.raw_title).strip()
            title_ru_raw = str(ai_json.get("title_ru") or "").strip()

            brand_val = str(ai_json.get("brand") or raw.brand or "").strip()
            country_val = str(ai_json.get("country") or raw.country or "").strip()
            cat_hint_val = str(ai_json.get("category_hint") or cat_info["category_hint"]).strip()

            kw_uk_raw = [str(k) for k in (ai_json.get("keywords_uk") or []) if k] if settings.fill_keywords else []
            kw_ru_raw = [str(k) for k in (ai_json.get("keywords_ru") or []) if k] if settings.fill_keywords else []
            if settings.fill_keywords and not kw_ru_raw and kw_uk_raw:
                kw_ru_raw = [_translate_uk_to_ru(k) for k in kw_uk_raw]

            in_stock_val = raw.in_stock if raw.in_stock is not None else settings.default_in_stock
            avail_status = raw.availability_status or ("in_stock" if in_stock_val else "out_of_stock")
            if not in_stock_val and avail_status == "in_stock":
                avail_status = "out_of_stock"

            dims = _resolve_card_dimensions(raw, merged_specs, title_uk_raw)
            wholesale_tiers = _apply_wholesale_tiers(raw.wholesale_prices, settings)
            folder_group = str(ai_json.get("folder_group") or "").strip() or _infer_folder_group_card(
                title_uk_raw, raw.folder_group, cat_hint_val
            )
            # STRICT NO-FAKE-DATA: packaging only if genuinely in source data
            packaging_type = _infer_packaging_type(
                raw_packaging=raw.packaging_type,
                specs=merged_specs,
                raw_description=raw.raw_description,
            )
            related_query = str(ai_json.get("related_query") or "").strip() or _infer_related_query(
                title_uk_raw, brand_val, folder_group
            )
            instruction_text = (
                str(ai_json.get("instruction_text") or "").strip()
                or _infer_instruction_text(title_uk_raw, merged_specs)
            )
            # STRICT NO-FAKE-DATA: NEVER copy sku into mpn, NEVER invent gtin
            mpn_val = (raw.mpn or "").strip()
            gtin_val = (raw.gtin or "").strip()
            min_order_qty: int | None = (
                int(raw.min_order_qty)
                if (
                    raw.min_order_qty is not None
                    and not isinstance(raw.min_order_qty, bool)
                    and int(raw.min_order_qty) >= 2
                )
                else None
            )

            card = GeneratedCardData(
                title_uk=title_uk_raw,
                title_ru=title_ru_raw,
                description_uk=desc_uk_source if settings.fill_description else "",
                description_ru=desc_ru_source if settings.fill_description else "",
                bullets_uk=bullets_uk,
                brand=brand_val,
                country=country_val,
                sku=sku,
                category_hint=cat_hint_val,
                category_id=cat_info.get("category_id", ""),
                price=raw.raw_price,
                currency=raw.currency or settings.default_currency,
                in_stock=in_stock_val,
                stock_quantity=raw.stock_quantity,
                min_order_qty=min_order_qty,
                keywords_uk=kw_uk_raw,
                keywords_ru=kw_ru_raw,
                specs=merged_specs if settings.fill_specs else {},
                local_images=local_imgs[: settings.max_photos],
                remote_images=remote_imgs[: settings.max_photos],
                condition="new",
                generation_source="gemini",
                wholesale_prices=wholesale_tiers,
                product_type=raw.product_type or "product",
                availability_status=avail_status,
                dimensions=dims,
                mpn=mpn_val,
                gtin=gtin_val,
                packaging_type=packaging_type,
                folder_group=folder_group,
                instruction_text=clean_text(instruction_text, settings, is_title=False),
                related_query=clean_title(related_query, settings),
            )
            card = sanitize_generated_card(card, settings=settings, raw_price=raw.raw_price)

            if settings.fill_description and desc_ru_source.strip():
                ru_bullets_eff = bullets_ru or (
                    [_translate_uk_to_ru(b) for b in card.bullets_uk] if settings.include_bullets else None
                )
                plain_ru, html_ru = format_description(desc_ru_source, ru_bullets_eff, settings)
                card.description_ru = plain_ru
                card.description_html_ru = html_ru
            elif not settings.fill_description:
                card.description_ru = ""
                card.description_html_ru = ""

            card = await self._ensure_pure_ru_fields(card, settings)

            # Populate SEO meta fields (preferring Gemini values with clean fallbacks)
            fb_mt, fb_md, fb_mk = _build_meta_fields(
                title_uk=card.title_uk,
                title_ru=card.title_ru,
                desc_uk=card.description_uk,
                sku=card.sku,
                brand=card.brand,
                keywords_uk=card.keywords_uk,
                keywords_ru=card.keywords_ru,
                price=card.price,
                currency=card.currency,
                settings=settings,
            )
            raw_mt = str(ai_json.get("meta_title") or "").strip()
            raw_md = str(ai_json.get("meta_description") or "").strip()
            raw_mk = ai_json.get("meta_keywords")
            if isinstance(raw_mk, list):
                raw_mk_str = ", ".join(clean_keywords([str(x) for x in raw_mk], settings))
            else:
                raw_mk_str = ", ".join(clean_keywords([str(raw_mk or "")], settings))

            card.meta_title = clean_title(raw_mt, settings)[:80] if raw_mt else fb_mt
            card.meta_description = clean_text(raw_md, settings, is_title=False)[:170] if raw_md else fb_md
            card.meta_keywords = raw_mk_str or fb_mk
            return card

        # Offline Smart Deterministic Fallback (0 keys or all keys on cooldown)
        card = self._generate_offline_smart_card(
            raw=raw,
            marketplace=marketplace,
            settings=settings,
            cat_info=cat_info,
            sku=sku,
            local_imgs=local_imgs,
            remote_imgs=remote_imgs,
            discovered_fields=discovered_fields,
        )
        card = await self._ensure_pure_ru_fields(card, settings)
        meta_title, meta_description, meta_keywords = _build_meta_fields(
            title_uk=card.title_uk,
            title_ru=card.title_ru,
            desc_uk=card.description_uk,
            sku=card.sku,
            brand=card.brand,
            keywords_uk=card.keywords_uk,
            keywords_ru=card.keywords_ru,
            price=card.price,
            currency=card.currency,
            settings=settings,
        )
        card.meta_title = meta_title
        card.meta_description = meta_description
        card.meta_keywords = meta_keywords
        return card

    async def _ensure_pure_ru_fields(
        self,
        card: GeneratedCardData,
        settings: FieldFillSettings,
    ) -> GeneratedCardData:
        """
        Guarantees title_ru, description_ru, description_html_ru, and keywords_ru are 100% pure Russian
        (ZERO Ukrainian letters [іїєґІЇЄҐ]), translating via translate_text whenever missing or impure.
        Uses prefer_gemini=False so it never consumes a 2nd Gemini call per card (uses Google Translate -> offline).
        """
        if card.title_uk and (not card.title_ru.strip() or _has_ukrainian_letters(card.title_ru)):
            tr_title = await self.translate_text(
                card.title_uk, "ru", is_html=False, prefer_gemini=False
            )
            cleaned_ru_title = clean_title(tr_title, settings) or _translate_uk_to_ru(card.title_uk)
            if _has_ukrainian_letters(cleaned_ru_title):
                cleaned_ru_title = _translate_uk_to_ru(cleaned_ru_title)
            card.title_ru = cleaned_ru_title

        if settings.fill_description:
            if card.description_uk and (
                not card.description_ru.strip() or _has_ukrainian_letters(card.description_ru)
            ):
                tr_desc = await self.translate_text(
                    card.description_uk, "ru", is_html=False, prefer_gemini=False
                )
                if _has_ukrainian_letters(tr_desc):
                    tr_desc = _translate_uk_to_ru(tr_desc)
                card.description_ru = tr_desc

            if card.description_html_uk and (
                not card.description_html_ru.strip() or _has_ukrainian_letters(card.description_html_ru)
            ):
                tr_html = await self.translate_text(
                    card.description_html_uk, "ru", is_html=True, prefer_gemini=False
                )
                if _has_ukrainian_letters(tr_html):
                    tr_html = _translate_html_uk_to_ru(tr_html)
                card.description_html_ru = tr_html
            elif card.description_ru and not card.description_html_ru.strip():
                _, html_ru = format_description(card.description_ru, None, settings)
                card.description_html_ru = (
                    _translate_html_uk_to_ru(html_ru) if _has_ukrainian_letters(html_ru) else html_ru
                )

            # Final hard guarantee against any stray Ukrainian letter
            if _has_ukrainian_letters(card.description_ru):
                card.description_ru = _translate_uk_to_ru(card.description_ru)
            if _has_ukrainian_letters(card.description_html_ru):
                card.description_html_ru = _translate_html_uk_to_ru(card.description_html_ru)
        else:
            card.description_ru = ""
            card.description_html_ru = ""

        if card.keywords_ru:
            card.keywords_ru = [
                _translate_uk_to_ru(k) if _has_ukrainian_letters(k) else k
                for k in card.keywords_ru
            ]

        return card

    def _build_card_prompt(
        self,
        raw: RawProductInput,
        marketplace: str,
        settings: FieldFillSettings,
        cat_info: dict[str, Any],
        discovered_fields: list[CategoryFieldOption] | None,
    ) -> str:
        # ALWAYS request BOTH Ukrainian and Russian fields for Ukrainian marketplaces (Zakupka/Prom/Rozetka)
        schema_parts = [
            '"title_uk": "чиста SEO назва українською без капслоку та рекламного спаму"',
            '"title_ru": "чистое SEO название товара на русском языке"',
            '"brand": "бренд або пустий рядок"',
            '"country": "країна-виробник українською"',
            '"category_hint": "рекомендована категорія"',
            '"folder_group": "коротка група/папка товару (напр. NFC картки)"',
            '"packaging_type": "тип упаковки ТІЛЬКИ якщо явно згадано в сирих даних, інакше порожній рядок"',
            '"related_query": "короткий пошуковий запит для супутніх товарів"',
            '"meta_title": "SEO meta title до 70 символів українською"',
            '"meta_description": "SEO meta description до 160 символів українською"',
            '"meta_keywords": "ключові слова через кому (укр та рос)"',
            '"instruction_text": "коротка корисна інструкція з використання українською (2-3 речення)"',
        ]
        if settings.fill_description:
            schema_parts.append(
                f'"paragraphs_uk": ["рівно {settings.paragraphs_count} змістовних абзаців опису українською у стилі {settings.description_style}"]'
            )
            schema_parts.append(
                f'"paragraphs_ru": ["ровно {settings.paragraphs_count} содержательных абзацев описания на русском языке"]'
            )
            if settings.include_bullets:
                schema_parts.append('"bullets_uk": ["4-5 коротких переваг товару українською"]')
                schema_parts.append('"bullets_ru": ["4-5 коротких преимуществ товара на русском"]')
        if settings.fill_keywords:
            schema_parts.append('"keywords_uk": ["8-10 пошукових запитів українською"]')
            schema_parts.append('"keywords_ru": ["8-10 поисковых запросов на русском"]')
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
            f"Обов'язково заповни обидві мови (чисту українську та чисту російську без українських літер і/ї/є/ґ у RU полях).\n"
            f"НІКОЛИ не вигадуй штрихкод GTIN/EAN, артикул SKU, код MPN, вагу, залишок чи упаковку, якщо їх немає в сирих даних.\n"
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
        Synthesizes a clean, well-structured bilingual (UK + RU) marketplace card deterministically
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
            # Look for capitalized Latin brand word in raw_title (excluding pure units/acronyms/social platforms)
            _non_brand_tokens = {
                "USB", "TWS", "LED", "RGB", "PRO", "MAX", "MINI", "MAH", "TYPE-C", "AUX", "BLUETOOTH",
                "NFC", "QR", "PVC", "ISO", "WIFI", "WI-FI", "HDMI", "SIM", "GOOGLE", "INSTAGRAM",
                "TIKTOK", "FACEBOOK", "TELEGRAM", "YOUTUBE", "TRIPADVISOR",
            }
            for m in re.finditer(r"\b([A-Z][A-Za-z0-9-]{2,15})\b", base_title):
                cand = m.group(1)
                if cand.upper() not in _non_brand_tokens:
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
            if "україн" in combined_text.lower() or "nfc" in combined_text.lower():
                country = "Україна"
            else:
                country = "Китай"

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

        # 6. Synthesize BOTH Ukrainian & Russian search keywords (title_ru & description_ru are translated cleanly by _ensure_pure_ru_fields)
        title_ru_hint = clean_title(_translate_uk_to_ru(base_title), settings) or base_title
        keywords_uk: list[str] = []
        keywords_ru: list[str] = []
        if settings.fill_keywords:
            title_words = [
                w.lower()
                for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9-]{3,}", base_title)
            ]
            kw_candidates = [
                base_title.lower(),
                cat_info["category_hint"].split(">")[-1].split("/")[-1].strip().lower(),
            ]
            if "nfc" in base_title.lower():
                kw_candidates.extend(["nfc картка", "nfc карточка", "nfc табличка", "картка для відгуків"])
            if brand:
                kw_candidates.append(brand.lower())
                if title_words:
                    kw_candidates.append(f"{title_words[0]} {brand.lower()}")
            if color:
                kw_candidates.append(f"{title_words[0] if title_words else 'товар'} {color.lower()}")
            kw_candidates.extend(title_words[:6])
            keywords_uk = kw_candidates

            ru_candidates = [title_ru_hint.lower()]
            if "nfc" in title_ru_hint.lower():
                ru_candidates.extend(["nfc карточка", "nfc табличка", "карточка для отзывов", "nfc визитка"])
            ru_candidates.extend([_translate_uk_to_ru(k) for k in kw_candidates])
            keywords_ru = ru_candidates

        # 7. Real dimensions, wholesale, packaging & strict no-fake-data metadata
        dims = _resolve_card_dimensions(raw, specs, base_title)
        wholesale_tiers = _apply_wholesale_tiers(raw.wholesale_prices, settings)
        folder_group = _infer_folder_group_card(base_title, raw.folder_group, cat_info["category_hint"])
        packaging_type = _infer_packaging_type(
            raw_packaging=raw.packaging_type,
            specs=specs,
            raw_description=raw.raw_description,
        )
        related_query = _infer_related_query(base_title, brand, folder_group)
        instruction_text = _infer_instruction_text(base_title, specs)

        in_stock_val = raw.in_stock if raw.in_stock is not None else settings.default_in_stock
        avail_status = raw.availability_status or ("in_stock" if in_stock_val else "out_of_stock")
        if not in_stock_val and avail_status == "in_stock":
            avail_status = "out_of_stock"

        # STRICT NO-FAKE-DATA: NEVER copy sku into mpn, NEVER invent gtin
        mpn_val = (raw.mpn or "").strip()
        gtin_val = (raw.gtin or "").strip()
        min_order_qty: int | None = (
            int(raw.min_order_qty)
            if (
                raw.min_order_qty is not None
                and not isinstance(raw.min_order_qty, bool)
                and int(raw.min_order_qty) >= 2
            )
            else None
        )

        card = GeneratedCardData(
            title_uk=base_title,
            title_ru="",
            description_uk="\n\n".join(paragraphs) if settings.fill_description else "",
            description_ru="",
            description_html_ru="",
            bullets_uk=bullets if (settings.fill_description and settings.include_bullets) else [],
            brand=brand,
            country=country,
            sku=sku,
            category_hint=cat_info["category_hint"],
            category_id=cat_info.get("category_id", ""),
            price=raw.raw_price,
            currency=raw.currency or settings.default_currency,
            in_stock=in_stock_val,
            stock_quantity=raw.stock_quantity,
            min_order_qty=min_order_qty,
            keywords_uk=keywords_uk if settings.fill_keywords else [],
            keywords_ru=keywords_ru if settings.fill_keywords else [],
            specs=specs if settings.fill_specs else {},
            local_images=local_imgs[: settings.max_photos],
            remote_images=remote_imgs[: settings.max_photos],
            condition="new",
            generation_source="local_smart_template",
            wholesale_prices=wholesale_tiers,
            product_type=raw.product_type or "product",
            availability_status=avail_status,
            dimensions=dims,
            mpn=mpn_val,
            gtin=gtin_val,
            packaging_type=packaging_type,
            folder_group=folder_group,
            instruction_text=clean_text(instruction_text, settings, is_title=False),
            related_query=clean_title(related_query, settings),
        )
        card = sanitize_generated_card(card, settings=settings, raw_price=raw.raw_price)
        return card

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

    # ------------------------------------------------------------------
    # 4. Smart Marketplace Rubric / Category Picker (Gemini 10s + RapidFuzz)
    # ------------------------------------------------------------------
    async def pick_best_rubric(
        self,
        card: dict[str, Any],
        options: list[str],
        marketplace: str = "zakupka",
        level_hint: str = "",
        breadcrumb: list[str] | str | None = None,
    ) -> dict[str, Any]:
        """
        Selects the best-matching rubric/category label from live marketplace dropdown/tree options
        (root groups, intermediate subgroups, or leaf rubrics).
        Uses Gemini (fast 10s timeout) with deterministic RapidFuzz + multi-level semantic domain scoring.
        Never returns `best_index = -1` when valid options exist (`0 <= best_index < len(options)`).
        Returns `{"best_index": int, "best_label": str, "confidence": float}`.
        """
        indexed_opts = [
            (i, str(o).strip())
            for i, o in enumerate(options or [])
            if str(o).strip()
        ]
        if not indexed_opts:
            return {"best_index": -1, "best_label": "", "confidence": 0.0}
        if len(indexed_opts) == 1:
            orig_i, lbl = indexed_opts[0]
            return {"best_index": orig_i, "best_label": lbl, "confidence": 0.9}

        eff_level_hint = str(level_hint or card.get("level_hint") or "").strip()
        raw_bc = breadcrumb if breadcrumb is not None else card.get("breadcrumb")
        if isinstance(raw_bc, (list, tuple)):
            eff_breadcrumb = " > ".join(str(x).strip() for x in raw_bc if str(x).strip())
        else:
            eff_breadcrumb = str(raw_bc or "").strip()

        title_uk = str(card.get("title_uk") or card.get("raw_title") or "").strip()
        title_ru = str(card.get("title_ru") or "").strip()
        cat_hint = str(card.get("category_hint") or card.get("raw_category") or "").strip()
        folder_group = str(card.get("folder_group") or "").strip()
        desc_short = str(card.get("description_uk") or card.get("raw_description") or "")[:300]
        specs = card.get("specs") or card.get("raw_specs") or {}

        # Try Gemini first with fast 10s timeout
        limited_opts = indexed_opts[:80]
        numbered = "\n".join(f"{pos}: {lbl}" for pos, (_, lbl) in enumerate(limited_opts))
        tree_ctx_lines: list[str] = []
        if eff_level_hint:
            tree_ctx_lines.append(f"- Поточний рівень дерева категорій: {eff_level_hint}")
        if eff_breadcrumb:
            tree_ctx_lines.append(f"- Вже обраний шлях (breadcrumb): {eff_breadcrumb}")
        tree_ctx = ("\n" + "\n".join(tree_ctx_lines)) if tree_ctx_lines else ""

        prompt = (
            f"Ти експерт із категоризації товарів у багаторівневих деревах категорій маркетплейсів ({marketplace.upper()} — Zakupka, Prom, Rozetka, OLX, Horoshop).\n"
            f"Товар:\n"
            f"- Назва (UK): {title_uk}\n"
            f"- Назва (RU): {title_ru}\n"
            f"- Група/категорія: {folder_group} | {cat_hint}\n"
            f"- Опис: {desc_short}\n"
            f"- Характеристики: {json.dumps(specs, ensure_ascii=False)[:350]}{tree_ctx}\n\n"
            "ВАЖЛИВІ ПРАВИЛА БАГАТОРІВНЕВОГО ВИБОРУ:\n"
            "1) На реальних маркетплейсах (Zakupka, Prom) часто НЕМАЄ буквальної рубрики 1-в-1 (наприклад, для NFC/QR-карток може не бути слова 'NFC' у списку).\n"
            "2) Список може містити кореневі групи (Рівень 1), підгрупи (Рівень 2) або кінцеві листові рубрики (Рівень 3).\n"
            "3) Якщо немає точного збігу слів, ОБОВ'ЯЗКОВО обери найближчу за змістом батьківську групу, підгрупу або кінцеву рубрику "
            "(наприклад, для NFC/QR-карток для відгуків: 'Послуги та бізнес' / 'Товари для бізнесу' -> 'Реклама та поліграфія' / 'POS-матеріали' -> "
            "'Візитки / Таблички / Бейджі' / 'Пластикові картки' / 'Сувеніри та подарунки', або якщо бізнес-розділу немає — 'Електроніка' -> 'Аксесуари для мобільних телефонів').\n"
            "4) НІКОЛИ не повертай -1 — ЗАВЖДИ обери ОДИН найкращий індекс від 0 до "
            f"{len(limited_opts) - 1}.\n"
            f"Список доступних варіантів:\n{numbered}\n\n"
            'Поверни ТІЛЬКИ JSON: {"best_index": <ціле число>, "confidence": <число від 0.0 до 1.0>}'
        )
        ai_res = await self._request_json_with_rotation(prompt, timeout_sec=10.0)
        if isinstance(ai_res, dict) and ai_res.get("best_index") is not None:
            try:
                pos = int(ai_res["best_index"])
                if 0 <= pos < len(limited_opts):
                    orig_idx, orig_lbl = limited_opts[pos]
                    conf = float(ai_res.get("confidence", 0.85))
                    conf = max(0.0, min(1.0, conf))
                    return {
                        "best_index": orig_idx,
                        "best_label": orig_lbl,
                        "confidence": round(conf, 3),
                    }
            except (ValueError, TypeError):
                pass

        # Deterministic RapidFuzz + Multi-Level Semantic Domain Scoring Fallback (0 tokens)
        return self._heuristic_pick_best_rubric(
            card,
            options,
            level_hint=eff_level_hint,
            breadcrumb=eff_breadcrumb,
        )

    @staticmethod
    def _heuristic_pick_best_rubric(
        card: dict[str, Any],
        options: list[str],
        level_hint: str = "",
        breadcrumb: list[str] | str | None = None,
    ) -> dict[str, Any]:
        indexed_opts = [
            (i, str(o).strip())
            for i, o in enumerate(options or [])
            if str(o).strip()
        ]
        if not indexed_opts:
            return {"best_index": -1, "best_label": "", "confidence": 0.0}

        if isinstance(breadcrumb, (list, tuple)):
            bc_low = " > ".join(str(x).strip() for x in breadcrumb if str(x).strip()).lower()
        else:
            bc_low = str(breadcrumb or card.get("breadcrumb") or "").strip().lower()

        title_uk = str(card.get("title_uk") or card.get("raw_title") or "")
        title_ru = str(card.get("title_ru") or "") or _translate_uk_to_ru(title_uk)
        cat_hint = str(card.get("category_hint") or card.get("raw_category") or "")
        folder_group = str(card.get("folder_group") or "")
        desc_short = str(card.get("description_uk") or card.get("raw_description") or "")[:250]
        kws = card.get("keywords_uk") or []
        kws_ru = card.get("keywords_ru") or []

        card_blob = " ".join(
            [
                title_uk,
                title_ru,
                cat_hint,
                folder_group,
                desc_short,
                " ".join(str(k) for k in kws[:8]),
                " ".join(str(k) for k in kws_ru[:8]),
            ]
        ).lower()
        query_cat = " ".join(x for x in (folder_group, cat_hint, title_uk, title_ru) if x).lower()

        generic_stop_tokens = {
            "товар", "товари", "товарів", "товары", "товаров",
            "інші", "інше", "другие", "другое", "прочее", "різне", "разное",
            "для", "при", "під", "под", "без", "про", "над", "все", "всі", "усі",
            "новий", "нова", "нове", "нові", "новый", "новая", "новое",
            "купити", "купить", "україна", "украина", "ціна", "цена",
        }
        card_tokens = {
            t for t in re.findall(r"[a-zа-яіїєґ0-9]{3,}", card_blob) if t not in generic_stop_tokens
        }

        # Domain semantic keyword boosts covering BOTH leaf rubrics AND multi-level parent/root branches:
        # (domain_name, card_triggers, option_boosters with calibrated weights: leaf > mid-branch > root-branch)
        semantic_domains: tuple[tuple[str, tuple[str, ...], tuple[tuple[str, float], ...]], ...] = (
            (
                "nfc_business",
                ("nfc", "rfid", "відгук", "отзыв", "qr-код", "qr код", "візитк", "визитк", "табличк", "наліпк", "наклейк"),
                (
                    # Tier 1: Exact NFC / RFID / Smart card leaf rubrics
                    ("nfc", 50.0),
                    ("rfid", 44.0),
                    ("смарт-карт", 44.0),
                    ("смарт карт", 44.0),
                    ("смарт-мітк", 42.0),
                    ("смарт мітк", 42.0),
                    ("смарт-метк", 42.0),
                    ("безконтакт", 38.0),
                    ("бесконтакт", 38.0),
                    # Tier 2: Direct leaf rubrics (signs, plastic cards, business cards, badges, stickers)
                    ("пластикові карт", 42.0),
                    ("пластиковые карт", 42.0),
                    ("табличк", 40.0),
                    ("візитк", 38.0),
                    ("визитк", 38.0),
                    ("бейдж", 34.0),
                    ("тейбл", 34.0),
                    ("наліпк", 32.0),
                    ("наклейк", 32.0),
                    ("стікер", 30.0),
                    ("стикер", 30.0),
                    ("вивіск", 30.0),
                    ("вывеск", 30.0),
                    ("стенд", 28.0),
                    ("підставк", 28.0),
                    ("подставк", 28.0),
                    ("цінник", 24.0),
                    ("ценник", 24.0),
                    # Tier 3: Mid-level category subgroups (Advertising / Printing / POS / Plastic cards / Souvenirs)
                    ("реклам", 38.0),
                    ("поліграф", 36.0),
                    ("полиграф", 36.0),
                    ("pos", 36.0),
                    ("маркетинг", 32.0),
                    ("пластиков", 28.0),
                    ("картк", 30.0),
                    ("карточк", 30.0),
                    ("інформац", 26.0),
                    ("информац", 26.0),
                    ("друкован", 26.0),
                    ("печатн", 26.0),
                    ("сувенір", 20.0),
                    ("сувенир", 20.0),
                    ("подарунк", 6.0),
                    ("подарк", 6.0),
                    ("акрил", 22.0),
                    # Tier 4: Root-level groups (Business / Services / Trade / Office)
                    ("бізнес", 34.0),
                    ("бизнес", 34.0),
                    ("торгов", 26.0),
                    ("торгівл", 26.0),
                    ("офіс", 24.0),
                    ("офис", 24.0),
                    ("канцтовар", 20.0),
                    ("канцеляр", 20.0),
                    ("послуг", 16.0),
                    ("услуг", 16.0),
                    ("обладнан", 14.0),
                    ("оборудован", 14.0),
                    # Tier 5: Tech / Electronics fallback path (when business/advertising branches aren't present)
                    ("аксесуари для мобільн", 28.0),
                    ("аксессуары для мобильн", 28.0),
                    ("аксесуари для телефон", 28.0),
                    ("аксессуары для телефон", 28.0),
                    ("аксесуари для смартфон", 28.0),
                    ("смартфон", 18.0),
                    ("мобільн", 16.0),
                    ("мобильн", 16.0),
                    ("електронік", 20.0),
                    ("электроник", 20.0),
                    ("гаджет", 16.0),
                    ("мітк", 22.0),
                    ("метк", 22.0),
                ),
            ),
            (
                "audio",
                ("навушник", "наушник", "гарнітур", "гарнитур", "tws", "airpods"),
                (
                    ("навушник", 44.0),
                    ("наушник", 44.0),
                    ("гарнітур", 38.0),
                    ("гарнитур", 38.0),
                    ("аудіо", 28.0),
                    ("аудио", 28.0),
                    ("портативн", 22.0),
                    ("смартфон", 18.0),
                    ("телефон", 18.0),
                    ("електронік", 22.0),
                    ("электроник", 22.0),
                    ("гаджет", 18.0),
                ),
            ),
            (
                "powerbank",
                ("павербанк", "повербанк", "powerbank", "power bank", "акумулятор", "аккумулятор"),
                (
                    ("павербанк", 44.0),
                    ("повербанк", 44.0),
                    ("power bank", 44.0),
                    ("універсальн", 28.0),
                    ("универсальн", 28.0),
                    ("акумулятор", 32.0),
                    ("аккумулятор", 32.0),
                    ("батаре", 28.0),
                    ("зарядн", 26.0),
                    ("аксесуари для мобільн", 26.0),
                    ("аксесуари для телефон", 26.0),
                    ("мобільн", 20.0),
                    ("мобильн", 20.0),
                    ("телефон", 20.0),
                    ("електронік", 20.0),
                    ("электроник", 20.0),
                ),
            ),
            (
                "cables",
                ("кабель", "зарядк", "адаптер", "перехідник", "переходник", "type-c"),
                (
                    ("кабел", 40.0),
                    ("зарядн", 36.0),
                    ("адаптер", 32.0),
                    ("перехідник", 32.0),
                    ("переходник", 32.0),
                    ("аксесуари для мобільн", 28.0),
                    ("аксесуари для телефон", 28.0),
                    ("телефон", 20.0),
                    ("комп'ютер", 18.0),
                    ("компьютер", 18.0),
                    ("електронік", 20.0),
                    ("электроник", 20.0),
                ),
            ),
            (
                "fashion",
                ("одяг", "одежд", "футболк", "куртк", "сукн", "платт", "взутт", "обув", "кросівк", "кроссовк"),
                (
                    ("одяг", 36.0),
                    ("одежд", 36.0),
                    ("взутт", 36.0),
                    ("обув", 36.0),
                    ("мода", 24.0),
                    ("стиль", 18.0),
                    ("гардероб", 18.0),
                ),
            ),
            (
                "beauty",
                ("косметик", "крем", "шампун", "парфум", "макіяж", "макияж", "догляд", "уход"),
                (
                    ("краса", 30.0),
                    ("красот", 30.0),
                    ("здоров", 24.0),
                    ("косметик", 38.0),
                    ("парфум", 36.0),
                    ("догляд", 28.0),
                    ("уход", 28.0),
                ),
            ),
            (
                "tools",
                ("інструмент", "инструмент", "дриль", "дрель", "шуруповерт", "болгарк", "пила"),
                (
                    ("інструмент", 38.0),
                    ("инструмент", 38.0),
                    ("електроінструмент", 42.0),
                    ("электроинструмент", 42.0),
                    ("будівництв", 24.0),
                    ("строительств", 24.0),
                    ("ремонт", 24.0),
                ),
            ),
        )

        active_domains: set[str] = set()
        active_boosts: list[tuple[str, float]] = []
        for dom_name, triggers, boosters in semantic_domains:
            if any(t in card_blob for t in triggers):
                active_domains.add(dom_name)
                active_boosts.extend(boosters)

        # Breadcrumb-aware context boosts so multi-level drilling stays aligned with chosen branch
        if bc_low and "nfc_business" in active_domains:
            if any(k in bc_low for k in ("електронік", "электроник", "смартфон", "телефон", "мобільн", "мобильн")):
                active_boosts.extend([
                    ("аксесуар", 18.0),
                    ("аксессуар", 18.0),
                    ("мобільн", 18.0),
                    ("смартфон", 18.0),
                    ("телефон", 16.0),
                    ("смарт", 18.0),
                    ("мітк", 24.0),
                    ("метк", 24.0),
                    ("гаджет", 16.0),
                ])
            elif any(k in bc_low for k in ("бізнес", "бизнес", "послуг", "услуг", "реклам", "поліграф", "полиграф", "сувенір", "сувенир")):
                active_boosts.extend([
                    ("реклам", 14.0),
                    ("поліграф", 14.0),
                    ("полиграф", 14.0),
                    ("візитк", 16.0),
                    ("визитк", 16.0),
                    ("табличк", 16.0),
                    ("бейдж", 14.0),
                    ("пластиков", 14.0),
                    ("картк", 14.0),
                    ("карточк", 14.0),
                    ("сувенір", 10.0),
                ])

        is_tech_or_nfc = bool(active_domains & {"nfc_business", "audio", "powerbank", "cables"})
        non_tech_acc_guards = (
            "одяг", "одежд", "взутт", "обув", "авто", "тварин", "животн",
            "діт", "дет", "іграш", "игруш", "кухн", "ванн", "спорт",
            "крас", "космет", "сумк", "ювелір", "годинник", "прикрас", "волосс",
        )
        unrelated_for_tech = (
            "продукти харчуван", "продукты питан", "їжа", "напої", "алкогол",
            "тварин", "зоотовар", "животн", "одяг", "одежд", "взутт", "обув",
            "дитяч", "детск", "іграшк", "игрушк", "авто-мото", "автозапчаст",
            "автотовар", "будівництв", "строительств", "сантехнік", "сад і город",
            "сад и огород", "меблі", "мебел", "спорт", "риболовл", "полюван",
            "косметик", "парфум", "медицин", "ліки", "лекарств",
        )
        catchall_leaves = {"інше", "інші", "різне", "прочее", "другое", "інші товари", "другие товары"}

        best_idx = indexed_opts[0][0]
        best_label = indexed_opts[0][1]
        best_score = -1e9

        for orig_idx, opt in indexed_opts:
            opt_low = opt.lower()
            # Support multi-level path strings like "Бізнес > Реклама > Таблички" by scoring both full path and leaf
            path_segments = [seg.strip() for seg in re.split(r"[>/»→|]+", opt_low) if seg.strip()]
            leaf_low = path_segments[-1] if path_segments else opt_low
            opt_tokens = {
                t for t in re.findall(r"[a-zа-яіїєґ0-9]{3,}", opt_low) if t not in generic_stop_tokens
            }

            s_cat = max(
                fuzz.token_set_ratio(query_cat, opt_low),
                fuzz.token_set_ratio(query_cat, leaf_low),
            )
            s_title_set = max(
                fuzz.token_set_ratio(title_uk.lower(), opt_low) if title_uk else 0.0,
                fuzz.token_set_ratio(title_ru.lower(), opt_low) if title_ru else 0.0,
            )
            s_partial = 0.0
            if len(leaf_low) >= 6:
                s_partial = max(
                    fuzz.partial_ratio(title_uk.lower(), leaf_low) if title_uk else 0.0,
                    fuzz.partial_ratio(title_ru.lower(), leaf_low) if title_ru else 0.0,
                )
            base = max(s_cat * 0.55, s_title_set * 0.50, s_partial * 0.25)

            # Direct stem overlap bonus (stop-words excluded)
            overlap = 0
            for ot in opt_tokens:
                stem = ot[:5] if len(ot) >= 5 else ot
                if any(ct.startswith(stem) or ot == ct for ct in card_tokens):
                    overlap += 1
            overlap_bonus = min(24.0, overlap * 9.0)

            # Semantic domain boost (matches both full path and leaf segment)
            sem_bonus = 0.0
            matched_kws: set[str] = set()
            for kw, pts in active_boosts:
                if kw in matched_kws:
                    continue
                if kw in ("аксесуар", "аксессуар") and any(g in opt_low for g in non_tech_acc_guards):
                    continue
                if kw in leaf_low:
                    matched_kws.add(kw)
                    eff_pts = pts * 1.12
                    sem_bonus = max(sem_bonus, eff_pts) if sem_bonus == 0.0 else sem_bonus + eff_pts * 0.45
                elif kw in opt_low:
                    matched_kws.add(kw)
                    sem_bonus = max(sem_bonus, pts) if sem_bonus == 0.0 else sem_bonus + pts * 0.45

            # Contextual tech-accessories boost for NFC/electronics when not fashion/auto/pet accessories
            if (
                is_tech_or_nfc
                and ("аксесуар" in opt_low or "аксессуар" in opt_low)
                and not any(g in opt_low for g in non_tech_acc_guards)
                and "аксесуар" not in matched_kws
                and "аксессуар" not in matched_kws
            ):
                sem_bonus += 14.0

            sem_bonus = min(80.0, sem_bonus)

            # Penalty for catch-all buckets ("Інше") and blatantly unrelated domains
            penalty = 0.0
            if leaf_low in catchall_leaves:
                penalty += 12.0
            if is_tech_or_nfc and sem_bonus == 0.0:
                if any(u in opt_low and u not in card_blob for u in unrelated_for_tech):
                    penalty += 18.0

            total = base + overlap_bonus + sem_bonus - penalty
            if total > best_score:
                best_score = total
                best_idx = orig_idx
                best_label = opt

        confidence = round(min(0.95, max(0.15, max(0.0, best_score) / 100.0)), 3)
        return {
            "best_index": best_idx,
            "best_label": best_label,
            "confidence": confidence,
        }

    # ------------------------------------------------------------------
    # 5. Dynamic Marketplace Characteristics Resolver (Exact/Fuzzy + Gemini)
    # ------------------------------------------------------------------
    async def resolve_form_characteristics(
        self,
        card: dict[str, Any],
        fields: list[dict[str, Any]],
        marketplace: str = "zakupka",
    ) -> dict[str, str]:
        """
        Maps `card` specs & attributes to dynamic marketplace form characteristics:
        `[{"id": "...", "label": "Матеріал", "type": "select|input|checkbox", "options": [...]}]`.
        Runs deterministic exact/synonym/fuzzy matching first, then Gemini for remaining unfilled fields.
        Returns `{field_id_or_label: chosen_value}`.
        """
        if not fields:
            return {}

        title_uk = str(card.get("title_uk") or card.get("raw_title") or "")
        title_ru = str(card.get("title_ru") or "")
        desc_uk = str(card.get("description_uk") or card.get("raw_description") or "")
        brand = str(card.get("brand") or "").strip()
        country = str(card.get("country") or "").strip()
        condition = str(card.get("condition") or "new").strip().lower()
        packaging = str(card.get("packaging_type") or "").strip()
        dims = card.get("dimensions") or {}
        if isinstance(dims, ProductDimensions):
            dims = dims.model_dump()

        # Assemble enriched spec dictionary from card.specs + card metadata
        enriched_specs: dict[str, str] = {}
        for k, v in (card.get("specs") or card.get("raw_specs") or {}).items():
            if k and v is not None and str(v).strip():
                enriched_specs[str(k).strip()] = str(v).strip()

        if brand and not any(resolve_synonym_group(k) == "brand" for k in enriched_specs):
            enriched_specs["Бренд"] = brand
        if country and not any(resolve_synonym_group(k) == "country" for k in enriched_specs):
            enriched_specs["Країна-виробник"] = country
        if not any(resolve_synonym_group(k) == "condition" for k in enriched_specs):
            enriched_specs["Стан"] = "Новий" if condition != "used" else "Вживаний"
        if packaging:
            enriched_specs.setdefault("Упаковка", packaging)
            enriched_specs.setdefault("Тип упаковки", packaging)

        # Infer material / shape / color / technology from specs & text if not explicitly keyed
        text_blob = " ".join([title_uk, title_ru, desc_uk, " ".join(f"{k} {v}" for k, v in enriched_specs.items())])
        low_blob = text_blob.lower()

        if not any(resolve_synonym_group(k) == "material" for k in enriched_specs):
            if "акрил" in low_blob:
                enriched_specs["Матеріал"] = "Акрил"
            elif "пвх" in low_blob or "pvc" in low_blob:
                enriched_specs["Матеріал"] = "ПВХ-пластик"
            elif "пластик" in low_blob:
                enriched_specs["Матеріал"] = "Пластик"
            elif "метал" in low_blob or "алюмін" in low_blob:
                enriched_specs["Матеріал"] = "Метал"
            elif "силікон" in low_blob:
                enriched_specs["Матеріал"] = "Силікон"
            elif "дерев" in low_blob:
                enriched_specs["Матеріал"] = "Дерево"

        if not any(resolve_synonym_group(k) == "color" for k in enriched_specs):
            for pat, canonical_color in _COLOR_PATTERNS:
                if pat.search(text_blob):
                    enriched_specs["Колір"] = canonical_color
                    break

        if "форма" not in " ".join(k.lower() for k in enriched_specs):
            if "квадрат" in low_blob:
                enriched_specs["Форма"] = "Квадратна"
            elif "прямокут" in low_blob or "прямоуг" in low_blob:
                enriched_specs["Форма"] = "Прямокутна"
            elif "кругл" in low_blob:
                enriched_specs["Форма"] = "Кругла"

        if isinstance(dims, dict):
            if dims.get("length_cm") is not None:
                enriched_specs.setdefault("Довжина", f"{dims['length_cm']} см")
            if dims.get("width_cm") is not None:
                enriched_specs.setdefault("Ширина", f"{dims['width_cm']} см")
            if dims.get("height_cm") is not None:
                enriched_specs.setdefault("Висота", f"{dims['height_cm']} см")
                enriched_specs.setdefault("Товщина", f"{dims['height_cm']} см")
            if dims.get("weight_kg") is not None:
                enriched_specs.setdefault("Вага", f"{dims['weight_kg']} кг")

        # Normalize incoming field descriptors into CategoryFieldOption
        page_fields: list[CategoryFieldOption] = []
        field_meta_by_key: dict[str, dict[str, Any]] = {}
        key_order: list[str] = []

        for f in fields:
            if not isinstance(f, dict):
                continue
            fid = str(f.get("id") or "").strip()
            flabel = str(f.get("label") or f.get("name") or fid).strip()
            fkey = fid or flabel
            if not fkey or not flabel:
                continue
            raw_type = str(f.get("type") or f.get("field_type") or "text").strip().lower()
            if raw_type in ("input", "textarea"):
                mapped_type = "text"
            elif raw_type in ("select", "radio"):
                mapped_type = "select"
            elif raw_type in ("combobox", "autocomplete"):
                mapped_type = "combobox"
            elif raw_type == "checkbox":
                mapped_type = "checkbox"
            elif raw_type == "number":
                mapped_type = "number"
            else:
                mapped_type = "text"

            opts_raw = f.get("options") if f.get("options") is not None else f.get("allowed_options")
            opts = [str(o).strip() for o in (opts_raw or []) if str(o).strip()]

            cfo = CategoryFieldOption(
                field_id=fkey,
                label=flabel,
                selector=fkey,
                field_type=mapped_type,  # type: ignore[arg-type]
                required=bool(f.get("required", False)),
                allowed_options=opts,
            )
            page_fields.append(cfo)
            field_meta_by_key[fkey] = {"label": flabel, "type": raw_type, "options": opts}
            key_order.append(fkey)

        result: dict[str, str] = {}

        # Pass 1: Zero-token deterministic exact / synonym / fuzzy matcher
        matched_pairs = match_specs_to_category_fields(
            enriched_specs, page_fields, brand=brand, country=country
        )
        for cfo, val in matched_pairs:
            if val and cfo.field_id:
                result[cfo.field_id] = val

        # Pass 1b: Direct option substring check against full text_blob for still-unfilled select/checkbox fields
        for cfo in page_fields:
            if cfo.field_id in result:
                continue
            lbl_low = normalize_label(cfo.label)
            if cfo.allowed_options:
                # Try matching any spec value whose text contains an option or matches option semantically
                for sv in enriched_specs.values():
                    m_opt = match_value_to_allowed_options(sv, cfo.allowed_options)
                    if m_opt:
                        # Only accept if the option actually makes sense for this label or is in the spec
                        if (
                            resolve_synonym_group(cfo.label) is not None
                            or m_opt.lower() in sv.lower()
                        ):
                            result[cfo.field_id] = m_opt
                            break
                if cfo.field_id in result:
                    continue
                # Check direct keyword presence in card text for explicit options (e.g. "Акрил", "ПВХ", "Квадратна", "NFC")
                for opt in cfo.allowed_options:
                    ol = opt.strip().lower()
                    if len(ol) >= 3 and re.search(rf"(?<![a-zа-яіїєґ]){re.escape(ol)}(?![a-zа-яіїєґ])", low_blob):
                        if any(
                            h in lbl_low
                            for h in ("матеріал", "материал", "форм", "колір", "цвет", "тип", "вид", "признач", "технолог", "інтерфейс", "кріплен", "креплени")
                        ):
                            result[cfo.field_id] = opt.strip()
                            break
            elif cfo.field_type == "checkbox":
                if ("nfc" in lbl_low and "nfc" in low_blob) or ("qr" in lbl_low and "qr" in low_blob):
                    result[cfo.field_id] = "true"
            elif cfo.field_type in ("text", "number"):
                # Numeric dimension direct hits
                if isinstance(dims, dict):
                    if ("довжин" in lbl_low or "длин" in lbl_low) and dims.get("length_cm") is not None:
                        result[cfo.field_id] = str(dims["length_cm"])
                    elif "ширин" in lbl_low and dims.get("width_cm") is not None:
                        result[cfo.field_id] = str(dims["width_cm"])
                    elif ("висот" in lbl_low or "высот" in lbl_low or "товщин" in lbl_low or "толщин" in lbl_low) and dims.get("height_cm") is not None:
                        result[cfo.field_id] = str(dims["height_cm"])
                    elif ("ваг" in lbl_low or "вес" in lbl_low) and dims.get("weight_kg") is not None:
                        result[cfo.field_id] = str(dims["weight_kg"])
                if cfo.field_id not in result:
                    # STRICT NO-FAKE-DATA: only fill warranty/codes when genuinely present in product data
                    if "гарант" in lbl_low:
                        mw = re.search(
                            r"гарант\w*[^0-9]{0,20}(\d+)\s*(міс\w*|мес\w*|рік|рок\w*|год\w*)",
                            low_blob,
                        )
                        if mw:
                            num = mw.group(1)
                            unit = mw.group(2)
                            if cfo.field_type == "number":
                                result[cfo.field_id] = str(int(num) * 12) if unit.startswith(("рік", "рок", "год")) else num
                            else:
                                result[cfo.field_id] = f"{num} {unit}"
                    elif "mpn" in lbl_low or "код виробник" in lbl_low or "код производител" in lbl_low:
                        mpn_val = str(card.get("mpn") or "").strip()
                        if mpn_val:
                            result[cfo.field_id] = mpn_val
                    elif "gtin" in lbl_low or "ean" in lbl_low or "штрихкод" in lbl_low or "barcode" in lbl_low:
                        gtin_val = str(card.get("gtin") or "").strip()
                        if gtin_val:
                            result[cfo.field_id] = gtin_val
                    elif "артикул" in lbl_low or "sku" in lbl_low or "код товар" in lbl_low:
                        sku_val = str(card.get("sku") or "").strip()
                        if sku_val:
                            result[cfo.field_id] = sku_val

        # Pass 2: Gemini AI resolution for remaining unfilled fields (fast 10s timeout)
        unfilled_descriptors: list[dict[str, Any]] = []
        for fkey in key_order:
            if fkey in result:
                continue
            meta = field_meta_by_key[fkey]
            unfilled_descriptors.append(
                {
                    "key": fkey,
                    "label": meta["label"],
                    "type": meta["type"],
                    "options": meta["options"][:25],
                }
            )

        if unfilled_descriptors:
            prompt = (
                f"Ти асистент заповнення характеристик товару на маркетплейсі {marketplace.upper()}.\n"
                f"Товар: {title_uk}\n"
                f"Бренд: {brand}, Країна: {country}\n"
                f"Опис: {desc_uk[:500]}\n"
                f"Характеристики товару: {json.dumps(enriched_specs, ensure_ascii=False)}\n"
                f"Габарити: {json.dumps(dims, ensure_ascii=False)}\n\n"
                f"Незаповнені поля форми:\n{json.dumps(unfilled_descriptors[:30], ensure_ascii=False)}\n\n"
                "Поверни JSON формату {\"<key поля>\": \"<значення>\"}.\n"
                "СУВОРЕ ПРАВИЛО БЕЗ ВИГАДОК:\n"
                "1) Заповнюй ТІЛЬКИ ті характеристики, для яких у назві, описі, габаритах чи характеристиках товару є реальне фактичне підтвердження.\n"
                "2) НІКОЛИ не вигадуй значення (гарантію, вагу, бренд, матеріал, колір, штрихкод, MPN тощо), якщо цієї інформації немає в даних товару — просто ПРОПУСТИ (не включай у JSON) таке поле!\n"
                "3) Якщо у поля є непорожній список options — обирай ТІЛЬКИ точне значення з options.\n"
                "4) Для checkbox повертай \"true\" або \"false\" лише якщо це прямо підтверджено фактами товару."
            )
            ai_vals = await self._request_json_with_rotation(prompt, timeout_sec=10.0)
            if isinstance(ai_vals, dict):
                label_to_key = {m["label"]: k for k, m in field_meta_by_key.items()}
                for raw_k, raw_v in ai_vals.items():
                    if raw_v is None or not str(raw_v).strip():
                        continue
                    fkey = raw_k if raw_k in field_meta_by_key else label_to_key.get(raw_k)
                    if not fkey or fkey in result:
                        continue
                    meta = field_meta_by_key[fkey]
                    val_str = str(raw_v).strip()
                    if meta["options"]:
                        coerced = match_value_to_allowed_options(val_str, meta["options"])
                        if coerced:
                            result[fkey] = coerced
                    elif meta["type"] == "checkbox":
                        result[fkey] = "true" if val_str.lower() in ("true", "1", "yes", "так", "да") else "false"
                    else:
                        result[fkey] = val_str

        return result
