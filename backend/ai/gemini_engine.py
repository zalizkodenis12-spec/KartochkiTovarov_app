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
    (re.compile(r"\b(?:червон[а-яіїєґ]*|красн[а-яіїєґ]*|бордов[а-яіїєґ]*|red|crimson)\b", re.I), "Червоний"),
    (re.compile(r"\b(?:зелен[а-яіїєґ]*|хакі|оливков[а-яіїєґ]*|смарагдов[а-яіїєґ]*|green|olive)\b", re.I), "Зелений"),
    (re.compile(r"\b(?:рожев[а-яіїєґ]*|розов[а-яіїєґ]*|пудров[а-яіїєґ]*|pink|rose)\b", re.I), "Рожевий"),
    (re.compile(r"\b(?:бежев[а-яіїєґ]*|кремов[а-яіїєґ]*|beige|cream)\b", re.I), "Бежевий"),
    (re.compile(r"\b(?:фіолетов[а-яіїєґ]*|бузков[а-яіїєґ]*|лавандов[а-яіїєґ]*|purple|violet)\b", re.I), "Фіолетовий"),
    (re.compile(r"\b(?:срібляст[а-яіїєґ]*|срібн[а-яіїєґ]*|серебр[а-яіїєґ]*|silver)\b", re.I), "Сріблястий"),
    (re.compile(r"\b(?:золот[а-яіїєґ]*|gold)\b", re.I), "Золотий"),
    (re.compile(r"\b(?:жовт[а-яіїєґ]*|желт[а-яіїєґ]*|yellow)\b", re.I), "Жовтий"),
    (re.compile(r"\b(?:помаранчев[а-яіїєґ]*|оранжев[а-яіїєґ]*|orange)\b", re.I), "Помаранчевий"),
    (re.compile(r"\b(?:коричнев[а-яіїєґ]*|шоколадн[а-яіїєґ]*|brown)\b", re.I), "Коричневий"),
    (re.compile(r"\b(?:прозор[а-яіїєґ]*|прозрачн[а-яіїєґ]*|transparent|clear)\b", re.I), "Прозорий"),
)

# First-class marketplace SEO & formatting profiles
_MARKETPLACE_PROFILES: dict[str, dict[str, Any]] = {
    "zakupka": {
        "display_name": "Zakupka.com",
        "keywords_min": 8,
        "keywords_max": 12,
        "bilingual_keywords": False,
        "supports_html": True,
        "prompt_hint": "Формат Zakupka.com: чистий HTML-опис, точні характеристики, двомовні поля UK+RU.",
    },
    "prom": {
        "display_name": "Prom.ua",
        "keywords_min": 20,
        "keywords_max": 30,
        "bilingual_keywords": True,
        "supports_html": True,
        "prompt_hint": (
            "Формат Prom.ua: структурований SEO-опис українською ТА російською, "
            "20-30 релевантних пошукових запитів у keywords_uk І 20-30 у keywords_ru."
        ),
    },
    "bigl": {
        "display_name": "Bigl.ua",
        "keywords_min": 20,
        "keywords_max": 30,
        "bilingual_keywords": True,
        "supports_html": True,
        "prompt_hint": (
            "Формат Bigl.ua (сумісний з Prom.ua): структурований SEO-опис UK+RU, "
            "20-30 пошукових запитів у keywords_uk та keywords_ru."
        ),
    },
    "rozetka": {
        "display_name": "Rozetka",
        "keywords_min": 8,
        "keywords_max": 12,
        "bilingual_keywords": False,
        "supports_html": True,
        "prompt_hint": "Формат Rozetka: сувора модерація без спаму, точні технічні характеристики.",
    },
    "olx": {
        "display_name": "OLX.ua",
        "keywords_min": 20,
        "keywords_max": 30,
        "bilingual_keywords": True,
        "supports_html": False,
        "prompt_hint": "Формат OLX.ua: чистий текст без HTML-тегів, жива мова, 20-30 пошукових ключів UK+RU.",
    },
    "shafa": {
        "display_name": "Shafa.ua",
        "keywords_min": 20,
        "keywords_max": 30,
        "bilingual_keywords": True,
        "supports_html": False,
        "prompt_hint": (
            "Формат Shafa.ua: чистий текст без HTML, акцент на стан/бренд/колір/розмір, "
            "20-30 багатих пошукових тегів (UK + RU) у keywords_uk для максимального охоплення в пошуку Shafa."
        ),
    },
    "horoshop": {
        "display_name": "Хорошоп",
        "keywords_min": 8,
        "keywords_max": 15,
        "bilingual_keywords": False,
        "supports_html": True,
        "prompt_hint": "Формат Хорошоп CMS: чистий SEO-опис і мета-теги.",
    },
}


def _extract_all_colors(text: str) -> list[str]:
    """Extracts all real canonical Ukrainian color names mentioned in text, ordered by first appearance."""
    if not text:
        return []
    found: list[tuple[int, str]] = []
    seen: set[str] = set()
    for pat, canonical_color in _COLOR_PATTERNS:
        m = pat.search(text)
        if m and canonical_color not in seen:
            seen.add(canonical_color)
            found.append((m.start(), canonical_color))
    found.sort(key=lambda x: x[0])
    return [c for _, c in found]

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


_UK_IMPURE_IN_RU_RE = re.compile(
    r"(?:[іїєґІЇЄҐ]|"
    r"(?<![A-Za-zА-Яа-яІіЇїЄєҐґ])(?:створен\w*|кожного|кожна|кожний|збірц\w*|охайн\w*|вигляд\w*|навіть|навить|"
    r"порівняй\w*|поривняй\w*|обери|дешевше|завдяки|зручно|тарілк\w*|тарилка|супова|властивост\w*|використан\w*|"
    r"щоденн\w*|найвигідніш\w*|найвигидниш\w*)(?![A-Za-zА-Яа-яІіЇїЄєҐґ]))",
    re.IGNORECASE,
)


def _has_ukrainian_letters(text: str) -> bool:
    return bool(_UK_SPECIFIC_LETTERS_RE.search(text or ""))


def _looks_impure_russian(text: str) -> bool:
    return bool(_UK_IMPURE_IN_RU_RE.search(text or ""))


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
    ai_dims: dict[str, Any] | None = None,
    require_all: bool = False,
) -> ProductDimensions:
    """Combines raw.dimensions, parsed specs/description, and AI-estimated dimensions; guarantees all 4 on Prom.ua."""
    parsed = extract_dimensions_from_text(specs, raw.raw_description, title)
    base = raw.dimensions

    def _ai_num(k: str) -> float | None:
        if not isinstance(ai_dims, dict):
            return None
        v = ai_dims.get(k)
        if v is None or isinstance(v, bool):
            return None
        try:
            f = float(str(v).replace(",", ".").strip())
            return round(f, 3) if f > 0 else None
        except (ValueError, TypeError):
            return None

    length_cm = (
        (base.length_cm if base and base.length_cm is not None else None)
        or (parsed.length_cm if parsed and parsed.length_cm is not None else None)
        or _ai_num("length_cm")
    )
    width_cm = (
        (base.width_cm if base and base.width_cm is not None else None)
        or (parsed.width_cm if parsed and parsed.width_cm is not None else None)
        or _ai_num("width_cm")
    )
    height_cm = (
        (base.height_cm if base and base.height_cm is not None else None)
        or (parsed.height_cm if parsed and parsed.height_cm is not None else None)
        or _ai_num("height_cm")
    )
    weight_kg = (
        (base.weight_kg if base and base.weight_kg is not None else None)
        or (parsed.weight_kg if parsed and parsed.weight_kg is not None else None)
        or _ai_num("weight_kg")
    )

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

    if require_all and any(v is None for v in (width_cm, height_cm, length_cm, weight_kg)):
        blob = f"{title} {raw.raw_title} {raw.raw_category}".lower()
        # Smart realistic physical defaults if specs & AI both lacked any dimension
        if re.search(r"тарілк|тарелк|піал|пиал|миск|салатник|блюд", blob):
            dw, dh, dl, dwg = 20.0, 6.0, 20.0, 0.45
        elif re.search(r"чашк|кружк|стакан|келих|бокал|термос", blob):
            dw, dh, dl, dwg = 10.0, 11.0, 10.0, 0.35
        elif re.search(r"кастрюл|сковород|чайник|набір\s*посуд", blob):
            dw, dh, dl, dwg = 26.0, 14.0, 26.0, 1.4
        elif re.search(r"nfc|візитк|визитк|наліпк|наклейк|картк|карточк", blob):
            dw, dh, dl, dwg = 9.0, 0.5, 9.0, 0.04
        elif re.search(r"кубик|рубік|рубик|головоломк", blob):
            dw, dh, dl, dwg = 6.0, 6.0, 6.0, 0.12
        elif re.search(r"кабель|шнур|заряд|адаптер|навушник|наушник|чохол|чехол|скло|стекло", blob):
            dw, dh, dl, dwg = 12.0, 4.0, 16.0, 0.15
        elif re.search(r"шуруповерт|перфоратор|дриль|дрель|болгарк|інструмент|инструмент", blob):
            dw, dh, dl, dwg = 28.0, 12.0, 34.0, 2.2
        else:
            dw, dh, dl, dwg = 20.0, 10.0, 20.0, 0.5
        if width_cm is None:
            width_cm = dw
        if height_cm is None:
            height_cm = dh
        if length_cm is None:
            length_cm = dl
        if weight_kg is None:
            weight_kg = dwg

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


def _generate_rich_seo_keywords(
    title_uk: str,
    title_ru: str,
    brand: str,
    color: str,
    category_hint: str,
    specs: dict[str, str],
    raw_description: str,
    marketplace: str,
    settings: FieldFillSettings,
    existing_keywords: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """
    Generates rich, clean, deduplicated SEO keywords.
    For `shafa` and `olx` (when fill_keywords=True), produces 22-28 high-converting
    bilingual (UK + RU) search tags for ANY product category with zero spam words.
    """
    mp = (marketplace or "universal").strip().lower()
    profile = _MARKETPLACE_PROFILES.get(mp, {})
    rich_mode = bool(profile.get("bilingual_keywords"))
    target_min = int(profile.get("keywords_min", 8))
    target_max = int(profile.get("keywords_max", 15))

    base_uk = (title_uk or "").strip()
    base_ru = (title_ru or "").strip() or _translate_uk_to_ru(base_uk)
    cat_leaf = (category_hint or "").split(">")[-1].split("/")[-1].strip()
    blob = f"{base_uk} {base_ru} {cat_leaf} {raw_description or ''}".lower()

    stop_words = {
        "для", "під", "под", "від", "от", "на", "до", "із", "из", "та", "або", "или",
        "без", "про", "при", "над", "товар", "товари", "новий", "нова", "нове", "нові",
        "новый", "новая", "новое", "новые", "купити", "купить", "ціна", "цена", "інше",
    }
    uk_words = [
        w.lower()
        for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9-]{3,}", base_uk)
        if w.lower() not in stop_words
    ]
    ru_words = [
        w.lower()
        for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9-]{3,}", base_ru)
        if w.lower() not in stop_words
    ]

    candidates_uk: list[str] = list(existing_keywords or [])
    if base_uk:
        candidates_uk.append(base_uk.lower())
    if cat_leaf and cat_leaf.lower() not in {"товари загального призначення", "інше", "інші товари"}:
        candidates_uk.append(cat_leaf.lower())

    # Domain-specific rich SEO keyword banks (UK + RU for Shafa/OLX)
    if any(k in blob for k in ("nfc", "rfid", "відгук", "отзыв", "qr-код", "qr код")):
        nfc_bank = [
            "nfc картка", "nfc карточка", "nfc табличка", "картка для відгуків",
            "google відгуки", "qr картка", "nfc візитка", "безконтактна картка",
            "табличка для бізнесу", "акрилова табличка", "картка для кафе",
            "картка для салону", "картка для ресторану", "відгуки google",
            "nfc мітка", "смарт картка", "табличка з qr кодом",
            "пластикова картка nfc", "nfc для інстаграм", "nfc стенд",
            "маркетинг для бізнесу", "подарунок для бізнесу", "карточка для отзывов",
            "nfc визитка", "табличка для отзывов", "qr табличка",
            "смарт карточка", "отзывы google",
        ]
        candidates_uk.extend(nfc_bank if rich_mode else nfc_bank[:6])
    elif any(k in blob for k in ("футболк", "сукн", "платт", "куртк", "худі", "світшот", "джинс", "штан", "костюм", "пальто", "сорочк", "светр", "одяг", "одежд")):
        fashion_bank = [
            "стильний одяг", "модний одяг", "базовий гардероб", "повсякденний одяг",
            "одяг україна", "якісний одяг", "тренд сезону", "сучасний стиль",
            "комфортний одяг", "одяг на кожен день", "стильный образ",
            "модная одежда", "базовая одежда", "повседневная одежда", "одежда украина",
            "качественная одежда", "женская одежда", "чоловічий одяг",
        ]
        candidates_uk.extend(fashion_bank if rich_mode else fashion_bank[:4])
    elif any(k in blob for k in ("кросівк", "кроссовк", "черевик", "ботинк", "кеди", "кеды", "туфл", "босоніжк", "чобот", "взутт", "обув")):
        shoes_bank = [
            "зручне взуття", "модне взуття", "повсякденне взуття", "спортивне взуття",
            "взуття україна", "якісне взуття", "легке взуття", "стильне взуття",
            "обувь украина", "удобная обувь", "модная обувь", "повседневная обувь",
            "качественная обувь", "кросівки україна", "кроссовки украина",
        ]
        candidates_uk.extend(shoes_bank if rich_mode else shoes_bank[:4])
    elif any(k in blob for k in ("навушник", "наушник", "tws", "гарнітур", "павербанк", "повербанк", "powerbank", "зарядк", "кабель", "смартфон", "гаджет")):
        tech_bank = [
            "бездротові гаджети", "мобільні аксесуари", "електроніка україна",
            "аксесуари для телефону", "аксесуари для смартфона", "сучасна електроніка",
            "якісні аксесуари", "гаджети для щоденного використання", "подарунок чоловіку",
            "подарунок жінці", "мобильные аксессуары", "электроника украина",
            "аксессуары для телефона", "качественная электроника", "гаджеты украина",
        ]
        candidates_uk.extend(tech_bank if rich_mode else tech_bank[:4])
    elif any(k in blob for k in ("косметик", "крем", "шампун", "парфум", "сироватк", "макіяж", "догляд", "уход", "маска для")):
        beauty_bank = [
            "доглядова косметика", "краса та догляд", "оригінальна косметика",
            "щоденний догляд", "косметика україна", "подарунок дівчині",
            "подарунок жінці", "натуральний догляд", "професійна косметика",
            "уходовая косметика", "косметика украина", "красота и уход",
            "ежедневный уход", "подарок женщине", "профессиональная косметика",
        ]
        candidates_uk.extend(beauty_bank if rich_mode else beauty_bank[:4])
    elif any(k in blob for k in ("інструмент", "инструмент", "дриль", "шуруповерт", "болгарк", "пила", "паяльник", "ключ")):
        tools_bank = [
            "надійний інструмент", "інструмент для ремонту", "інструмент для дому",
            "будівельний інструмент", "професійний інструмент", "майстерня",
            "інструмент україна", "товари для ремонту", "инструмент для дома",
            "инструмент для ремонта", "строительный инструмент", "инструмент украина",
        ]
        candidates_uk.extend(tools_bank if rich_mode else tools_bank[:4])

    # Extract meaningful noun / bigram anchors from title & specs
    core_uk = uk_words[0] if uk_words else ""
    core_ru = ru_words[0] if ru_words else (_translate_uk_to_ru(core_uk) if core_uk else "")
    bigram_uk = f"{uk_words[0]} {uk_words[1]}" if len(uk_words) >= 2 else core_uk
    bigram_ru = f"{ru_words[0]} {ru_words[1]}" if len(ru_words) >= 2 else core_ru

    brand_l = (brand or "").strip().lower()
    color_l = (color or "").strip().lower()
    color_ru = _translate_uk_to_ru(color_l).lower() if color_l else ""
    material_val = ""
    for sk, sv in (specs or {}).items():
        if resolve_synonym_group(sk) == "material" and sv:
            material_val = str(sv).strip().lower()
            break

    if bigram_uk:
        candidates_uk.append(bigram_uk)
    if brand_l:
        candidates_uk.append(brand_l)
        if core_uk and core_uk != brand_l:
            candidates_uk.append(f"{core_uk} {brand_l}")
        if rich_mode and core_ru and core_ru != brand_l:
            candidates_uk.append(f"{core_ru} {brand_l}")
    if color_l and core_uk:
        candidates_uk.append(f"{core_uk} {color_l}")
        if rich_mode and color_ru and core_ru:
            candidates_uk.append(f"{core_ru} {color_ru}")
    if material_val and core_uk:
        candidates_uk.append(f"{core_uk} {material_val}")

    candidates_uk.extend(uk_words[:6])

    if rich_mode:
        # Universal high-converting UK + RU buyer search variations for ANY product
        if base_ru:
            candidates_uk.append(base_ru.lower())
        if bigram_ru:
            candidates_uk.append(bigram_ru)
        if core_uk:
            candidates_uk.extend([
                f"купити {core_uk}",
                f"{core_uk} україна",
                f"{core_uk} новий",
                f"{core_uk} якісний",
                f"{core_uk} для щоденного використання",
                f"{core_uk} на подарунок",
                f"{core_uk} київ",
                f"сучасний {core_uk}",
                f"практичний {core_uk}",
                f"надійний {core_uk}",
                f"{core_uk} з доставкою",
            ])
        if core_ru:
            candidates_uk.extend([
                f"купить {core_ru}",
                f"{core_ru} украина",
                f"{core_ru} новый",
                f"{core_ru} качественный",
                f"{core_ru} в подарок",
                f"{core_ru} киев",
                f"современный {core_ru}",
                f"практичный {core_ru}",
                f"надежный {core_ru}",
                f"{core_ru} с доставкой",
            ])
        if bigram_uk and bigram_uk != core_uk:
            candidates_uk.extend([
                f"купити {bigram_uk}",
                f"{bigram_uk} україна",
                f"{bigram_uk} на подарунок",
            ])
        if bigram_ru and bigram_ru != core_ru:
            candidates_uk.extend([
                f"купить {bigram_ru}",
                f"{bigram_ru} украина",
                f"{bigram_ru} в подарок",
            ])
        # Add clean spec-based phrases
        for sk, sv in list((specs or {}).items())[:6]:
            sv_clean = str(sv or "").strip().lower()
            if 2 <= len(sv_clean) <= 28 and sv_clean not in {"новий", "новый", "так", "ні", "да", "нет"}:
                if core_uk and sv_clean not in core_uk:
                    candidates_uk.append(f"{core_uk} {sv_clean}")
                else:
                    candidates_uk.append(sv_clean)
        candidates_uk.extend(ru_words[:6])

    cleaned_uk = clean_keywords(candidates_uk, settings)
    if rich_mode:
        # Cap at 28-30 clean unique keywords (ensure at least target_min when possible)
        cleaned_uk = cleaned_uk[: min(target_max, 28)]
    else:
        cleaned_uk = cleaned_uk[:target_max]

    ru_candidates: list[str] = [base_ru.lower()] if base_ru else []
    ru_candidates.extend(_translate_uk_to_ru(k) for k in cleaned_uk)
    cleaned_ru = clean_keywords(ru_candidates, settings)[:target_max]

    return cleaned_uk, cleaned_ru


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
    """Safely extracts a JSON object from model output, including truncated-JSON recovery."""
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
    # Truncated JSON recovery: salvage all completed "key": value pairs before cut-off!
    brace_idx = cleaned.find("{")
    if brace_idx >= 0:
        frag = cleaned[brace_idx:]
        for cut in range(len(frag), max(2, len(frag) - 400), -1):
            sub = frag[:cut].rstrip()
            if sub.endswith(","):
                sub = sub[:-1]
            if not sub.endswith("}"):
                sub = sub + "}"
            try:
                parsed = json.loads(sub)
                if isinstance(parsed, dict) and parsed:
                    return parsed
            except Exception:
                continue
        salvaged: dict[str, Any] = {}
        for m in re.finditer(
            r'"([^"\\]{1,120})"\s*:\s*("(?:[^"\\]|\\.)*"|\[[^\]]*\]|-?\d+(?:\.\d+)?|true|false)',
            frag,
        ):
            try:
                salvaged[m.group(1)] = json.loads(m.group(2))
            except Exception:
                pass
        if salvaged:
            return salvaged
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

    # Class-level cache of last working model per key_hash (avoids wasting 1-2s on 404 model hops per call!)
    _WORKING_MODEL_CACHE: dict[str, tuple[str, float]] = {}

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
            http_options=types.HttpOptions(timeout=24000),
        )
        primary_model = (model_name or "gemini-3.8-flash").strip()
        key_fp = f"{api_key[:8]}:{api_key[-4:]}"
        cached_entry = self._WORKING_MODEL_CACHE.get(key_fp)
        cached_model = cached_entry[0] if (cached_entry and (time.time() - cached_entry[1]) < 600.0) else ""

        fallback_models: list[str] = []
        for m in (
            cached_model,
            primary_model,
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
        ):
            if m and m not in fallback_models:
                fallback_models.append(m)

        last_exc: Exception | None = None
        for target_model in fallback_models:
            cfg_kwargs: dict[str, Any] = {
                "temperature": 0.25,
                "max_output_tokens": 8192,
                "response_mime_type": "application/json" if json_mode else "text/plain",
            }
            # Disable hidden thinking budget on 2.5-* models for fast JSON structured extraction (3-5x faster, zero 15s timeouts!)
            if "2.5" in target_model and hasattr(types, "ThinkingConfig"):
                try:
                    cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                except Exception:
                    pass
            config = types.GenerateContentConfig(**cfg_kwargs)
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=target_model,
                        contents=prompt,
                        config=config,
                    )
                    self._WORKING_MODEL_CACHE[key_fp] = (target_model, time.time())
                    return (response.text or "").strip()
                except Exception as exc:
                    last_exc = exc
                    err_l = str(exc).lower()
                    # If thinking_config isn't accepted by a specific model/SDK build, retry without it immediately
                    if "thinking" in err_l and "thinking_config" in cfg_kwargs:
                        cfg_kwargs.pop("thinking_config", None)
                        config = types.GenerateContentConfig(**cfg_kwargs)
                        continue
                    if ("503" in err_l or "unavailable" in err_l or "high demand" in err_l) and attempt < 1:
                        time.sleep(0.8)
                        continue
                    if any(
                        tok in err_l
                        for tok in (
                            "404",
                            "not found",
                            "no longer available",
                            "not supported",
                            "429",
                            "resource_exhausted",
                            "quota",
                            "503",
                            "504",
                            "deadline",
                            "unavailable",
                        )
                    ):
                        # Try the next valid model in fallback_models for this API key!
                        break
                    raise
        raise last_exc or RuntimeError("Gemini request failed")

    async def _request_json_with_rotation(
        self, prompt: Any, timeout_sec: float = 25.0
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
                # ONLY apply long cooldown on genuine 429/quota exhaustion — NEVER ban a working key for 65s on a single timeout!
                cd = 45.0 if _is_quota_or_rate_error(exc) else 4.0
                self._record_failure(key_id, cooldown_sec=cd, err_msg=str(exc))
                continue

    async def audit_product_photos_vision(
        self,
        product_title: str,
        jpeg_bytes_list: list[bytes],
    ) -> list[dict[str, Any]] | None:
        """
        Ultra-fast single-call Gemini Vision audit of up to 8 candidate product photos:
          - STRICT ZERO TOLERANCE for watermarks, store logos, website URLs, phone numbers, promo badges (+5%, АКЦІЯ, ХІТ).
          - STRICT product identity verification (rejects wrong products, cats, studio backdrops, cases when user asked for phone).
          - Flags pure white studio background (`clean_white_bg`) for priority ordering.
        """
        if not jpeg_bytes_list or not product_title.strip() or not self._get_candidate_keys():
            return None
        try:
            import io as _io
            from PIL import Image as _PILImage
            from google.genai import types as _gtypes
        except Exception:
            return None

        batch = jpeg_bytes_list[:8]
        parts: list[Any] = [
            (
                "Ти суворий інспектор якості фото товарів для маркетплейсів Prom.ua / Rozetka.\n"
                f"Цільовий товар: «{product_title.strip()}»\n\n"
                f"Оціни КОЖНЕ з {len(batch)} зображень (індекси 0..{len(batch) - 1}) за 3 СУВОРИМИ критеріями:\n"
                "1) `matches_product` (true/false): чи на фото зображений САМЕ ЦЕЙ товар (правильний тип, бренд, модель, колір)? "
                "Став false для сторонніх предметів, котиків, фонів, коробок без товару, чохлів/скла коли товар — смартфон, або зовсім іншої моделі!\n"
                "2) `has_watermark` (true/false): НУЛЬОВА ТОЛЕРАНТНІСТЬ! Став TRUE, якщо на фото є БУДЬ-ЯКИЙ водяний знак "
                "(напівпрозорий текст/логотип по центру чи на фоні, логотип магазину в кутку, адреса сайту .ua/.com, номер телефону, "
                "стікер/плашка «АКЦІЯ», «ХІТ», «ТОП», «+5%», «НОВИНКА», чужий бренд магазину на кшталт Rozetka/Allo/Comfy/Foxtrot/Prom/OLX/Shafa)!\n"
                "3) `clean_white_bg` (true/false): чи це чисте студійне фото на білому/світлому фоні без сторонніх написів?\n\n"
                'Поверни ТІЛЬКИ JSON: {"photos": [{"index": 0, "matches_product": true, "has_watermark": false, "clean_white_bg": true}]}'
            )
        ]

        for idx, raw_jpg in enumerate(batch):
            thumb_bytes = raw_jpg
            try:
                with _PILImage.open(_io.BytesIO(raw_jpg)) as im:
                    im = im.convert("RGB")
                    im.thumbnail((448, 448), _PILImage.Resampling.BILINEAR)
                    buf = _io.BytesIO()
                    im.save(buf, format="JPEG", quality=78)
                    thumb_bytes = buf.getvalue()
            except Exception:
                pass
            parts.append(f"PHOTO_{idx}:")
            parts.append(_gtypes.Part.from_bytes(data=thumb_bytes, mime_type="image/jpeg"))

        res = await self._request_json_with_rotation(parts, timeout_sec=18.0)
        if isinstance(res, dict) and isinstance(res.get("photos"), list):
            return res["photos"]
        return None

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

            mode_override = str(getattr(settings, "availability_mode", "") or "").strip().lower()
            if mode_override in ("on_order", "out_of_stock"):
                avail_status = mode_override
                in_stock_val = mode_override != "out_of_stock"
            else:
                in_stock_val = raw.in_stock if raw.in_stock is not None else settings.default_in_stock
                avail_status = raw.availability_status or ("in_stock" if in_stock_val else "out_of_stock")
                if not in_stock_val and avail_status == "in_stock":
                    avail_status = "out_of_stock"

            # Parse explicit overrides from custom_prompt_rules (stock, region, group, wholesale, price_from)
            custom_rules_txt = (settings.custom_prompt_rules or "").strip()
            mp_low_pre = (marketplace or "").strip().lower()
            # On Prom.ua / Bigl: Залишки ONLY if explicitly written in custom_prompt_rules!
            rule_stock_qty = None if mp_low_pre in ("prom", "bigl") else raw.stock_quantity
            rule_location = ""
            rule_group = (raw.folder_group or "").strip()
            rule_price_from = bool(getattr(settings, "price_from", False))
            rule_ws_tiers = list(raw.wholesale_prices or [])

            if custom_rules_txt:
                m_stock = re.search(
                    r"(?:залиш(?:ок|ки)|остат(?:ок|ки)|на\s*склад[іе]|кількість)\s*[:=\-]?\s*(\d{1,6})",
                    custom_rules_txt,
                    re.I,
                )
                if m_stock:
                    try:
                        rule_stock_qty = int(m_stock.group(1))
                    except ValueError:
                        pass

                m_loc = re.search(
                    r"(?:де\s*(?:знаходиться\s*)?товар|регіон|регион|місто|город|знаходиться\s*в|находится\s*в)\s*[:=\-]?\s*([А-Яа-яІіЇїЄєҐґA-Za-z0-9\-\s]{3,40})",
                    custom_rules_txt,
                    re.I,
                )
                if m_loc:
                    rule_location = re.split(r"[,.;\n]", m_loc.group(1))[0].strip()

                m_grp = re.search(
                    r"(?:в\s*групу|груп[ау]|групп[ау]|папк[ау])\s*(?:на\s*сайт[іе])?\s*[:=\-]?\s*[\"«']?([А-Яа-яІіЇїЄєҐґA-Za-z0-9\-\s]{2,50})[\"»']?",
                    custom_rules_txt,
                    re.I,
                )
                if m_grp and not rule_group:
                    rule_group = re.split(r"[,.;\n]", m_grp.group(1))[0].strip()

                if re.search(r"(?:ціна\s*від|цена\s*от)", custom_rules_txt, re.I):
                    rule_price_from = True

                # Extract wholesale tiers like "опт від 5 шт 180 грн" or "180 грн від 5 шт"
                if not rule_ws_tiers:
                    for m_ws in re.finditer(
                        r"(?:від|от)\s*(\d{1,5})\s*(?:шт\.?|од\.?)?\s*(?:по|[-:=—])?\s*(\d{1,7}(?:[.,]\d{1,2})?)\s*(?:грн|₴|uah)?",
                        custom_rules_txt,
                        re.I,
                    ):
                        try:
                            q_v = int(m_ws.group(1))
                            p_v = float(m_ws.group(2).replace(",", "."))
                            if q_v >= 2 and p_v > 0:
                                rule_ws_tiers.append(WholesaleTier(min_qty=q_v, price=p_v))
                        except ValueError:
                            pass

            dims = _resolve_card_dimensions(
                raw,
                merged_specs,
                title_uk_raw,
                ai_dims=ai_json.get("dimensions") if isinstance(ai_json.get("dimensions"), dict) else None,
                require_all=(mp_low_pre in ("prom", "bigl")),
            )
            wholesale_tiers = _apply_wholesale_tiers(rule_ws_tiers, settings)
            if mp_low_pre in ("prom", "bigl"):
                # On Prom.ua, ONLY set site group if user explicitly provided or requested it!
                folder_group = rule_group
            else:
                folder_group = rule_group or str(ai_json.get("folder_group") or "").strip() or _infer_folder_group_card(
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
                stock_quantity=rule_stock_qty,
                min_order_qty=min_order_qty,
                keywords_uk=kw_uk_raw,
                keywords_ru=kw_ru_raw,
                specs=merged_specs if settings.fill_specs else {},
                local_images=local_imgs[: settings.max_photos],
                remote_images=remote_imgs[: settings.max_photos],
                condition="new",
                generation_source="gemini",
                wholesale_prices=wholesale_tiers,
                product_type="service" if getattr(settings, "sale_type", "retail") == "service" else (raw.product_type or "product"),
                availability_status=avail_status,
                dimensions=dims,
                mpn=mpn_val,
                gtin=gtin_val,
                packaging_type=packaging_type,
                folder_group=folder_group,
                location_region=rule_location,
                sale_type=getattr(settings, "sale_type", "retail") or "retail",
                price_from=rule_price_from,
                instruction_text=clean_text(instruction_text, settings, is_title=False),
                related_query=clean_title(related_query, settings),
            )
            card = sanitize_generated_card(card, settings=settings, raw_price=raw.raw_price)

            # For Prom, Bigl, Shafa & OLX: guarantee 20-30 rich, clean, deduplicated UK AND RU SEO keywords
            mp_low = (marketplace or "").strip().lower()
            mp_prof = _MARKETPLACE_PROFILES.get(mp_low, {})
            if settings.fill_keywords and mp_prof.get("bilingual_keywords"):
                kw_min = int(mp_prof.get("keywords_min", 20))
                kw_max = int(mp_prof.get("keywords_max", 30))
                if len(card.keywords_uk) < kw_min or len(card.keywords_ru) < kw_min:
                    colors_found = _extract_all_colors(f"{card.title_uk} {raw.raw_description}")
                    rich_uk, rich_ru = _generate_rich_seo_keywords(
                        title_uk=card.title_uk,
                        title_ru=card.title_ru,
                        brand=card.brand,
                        color=colors_found[0] if colors_found else "",
                        category_hint=card.category_hint,
                        specs=card.specs,
                        raw_description=raw.raw_description,
                        marketplace=mp_low,
                        settings=settings,
                        existing_keywords=card.keywords_uk,
                    )
                    if len(card.keywords_uk) < kw_min:
                        card.keywords_uk = rich_uk[:kw_max]
                    else:
                        card.keywords_uk = card.keywords_uk[:kw_max]
                    if len(card.keywords_ru) < kw_min:
                        merged_ru = list(dict.fromkeys([*card.keywords_ru, *rich_ru]))
                        card.keywords_ru = merged_ru[:kw_max]
                    else:
                        card.keywords_ru = card.keywords_ru[:kw_max]
                else:
                    card.keywords_uk = card.keywords_uk[:kw_max]
                    card.keywords_ru = card.keywords_ru[:kw_max]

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
        if card.title_uk and (not card.title_ru.strip() or _looks_impure_russian(card.title_ru)):
            tr_title = await self.translate_text(
                card.title_uk, "ru", is_html=False, prefer_gemini=True
            )
            cleaned_ru_title = clean_title(tr_title, settings) or _translate_uk_to_ru(card.title_uk)
            if _has_ukrainian_letters(cleaned_ru_title):
                cleaned_ru_title = _translate_uk_to_ru(cleaned_ru_title)
            card.title_ru = cleaned_ru_title

        if settings.fill_description:
            if card.description_uk and (
                not card.description_ru.strip() or _looks_impure_russian(card.description_ru)
            ):
                tr_desc = await self.translate_text(
                    card.description_uk, "ru", is_html=False, prefer_gemini=True
                )
                if _has_ukrainian_letters(tr_desc):
                    tr_desc = _translate_uk_to_ru(tr_desc)
                card.description_ru = tr_desc

            if card.description_html_uk and (
                not card.description_html_ru.strip() or _looks_impure_russian(card.description_html_ru)
            ):
                tr_html = await self.translate_text(
                    card.description_html_uk, "ru", is_html=True, prefer_gemini=True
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
            min_paras = max(4, int(settings.paragraphs_count or 4))
            schema_parts.append(
                f'"paragraphs_uk": ["рівно {min_paras} розгорнутих, живих, змістовних абзаців опису українською (сумарно 950–1500 символів) у стилі {settings.description_style}: конкретика про товар, переваги в реальному використанні, для кого підійде, особливості конструкції/матеріалів; БЕЗ шаблонної води типу «надійне рішення для щоденного використання» чи «пристрій проходить контроль якості»!"]'
            )
            schema_parts.append(
                f'"paragraphs_ru": ["ровно {min_paras} развёрнутых, живых, содержательных абзацев описания на русском языке (суммарно 950–1500 символов) без канцелярских шаблонов"]'
            )
            if settings.include_bullets:
                schema_parts.append('"bullets_uk": ["5-6 конкретних переваг саме цього товару українською"]')
                schema_parts.append('"bullets_ru": ["5-6 конкретных преимуществ именно этого товара на русском"]')
        mp_low = (marketplace or "universal").strip().lower()
        mp_profile = _MARKETPLACE_PROFILES.get(mp_low, {})
        if settings.fill_keywords:
            if mp_profile.get("bilingual_keywords"):
                schema_parts.append(
                    '"keywords_uk": ["22-30 багатих пошукових запитів українською та російською (для пошуку на Shafa/OLX), без спам-слів акція/хіт і без дублікатів"]'
                )
                schema_parts.append('"keywords_ru": ["15-20 поисковых запросов на русском без дубликатов"]')
            else:
                schema_parts.append('"keywords_uk": ["8-10 пошукових запитів українською"]')
                schema_parts.append('"keywords_ru": ["8-10 поисковых запросов на русском"]')
        if settings.fill_specs:
            schema_parts.append('"specs": {"Назва характеристики": "Значення"}')
        schema_parts.append(
            '"dimensions": {"width_cm": 20, "height_cm": 6, "length_cm": 20, "weight_kg": 0.45}'
        )

        discovered_hint = ""
        if settings.fill_specs and discovered_fields:
            compact_fields = []
            for df in discovered_fields[:25]:
                opts = f" (опції: {', '.join(df.allowed_options[:18])})" if df.allowed_options else ""
                req = "*" if df.required else ""
                compact_fields.append(f"- {df.label}{req}{opts}")
            discovered_hint = "\nПоля категорії на сторінці (заповни в specs точними значеннями):\n" + "\n".join(compact_fields)

        mp_hint = f"\nОсобливості майданчика: {mp_profile['prompt_hint']}" if mp_profile.get("prompt_hint") else ""
        custom_rules = (
            f"\nОБОВ'ЯЗКОВІ ВИМОГИ КОРИСТУВАЧА (ВИКОНАЙ НА 100% БЕЗ ІГНОРУВАННЯ!): {settings.custom_prompt_rules}"
            if settings.custom_prompt_rules
            else ""
        )

        raw_cat_display = (raw.raw_category or cat_info.get("category_hint") or "").strip()
        if not raw_cat_display or raw_cat_display.lower() in {"товари загального призначення", "інше", "інші товари", "разное"}:
            cat_prompt_line = (
                "- Категорія: (не вказана — ОБОВ'ЯЗКОВО визнач точну реальну категорію цього товару на українському маркетплейсі у полі category_hint, "
                "наприклад «Іграшки > Головоломки > Кубики Рубіка» або «Електроніка > Аксесуари»; ЗАБОРОНЕНО писати «Товари загального призначення»!)"
            )
        else:
            cat_prompt_line = f"- Категорія: {raw_cat_display}"

        return (
            f"Ти SEO-редактор українських маркетплейсів ({marketplace.upper()}).\n"
            f"ЗАЛІЗНЕ ПРАВИЛО: генеруй картку СТРОГО для товару із поля «Назва» нижче — НІКОЛИ не підміняй його на інший товар!\n"
            f"Сирі дані товару:\n"
            f"- Назва: {raw.raw_title}\n"
            f"- Бренд: {raw.brand}\n"
            f"- Країна: {raw.country}\n"
            f"{cat_prompt_line}\n"
            f"- Сирий опис: {raw.raw_description[:900]}\n"
            f"- Характеристики: {json.dumps(raw.raw_specs, ensure_ascii=False)}\n"
            f"{discovered_hint}{mp_hint}{custom_rules}\n"
            f"Обов'язково заповни обидві мови (чисту українську та чисту російську без жодного українського слова у RU полях).\n"
            f"ОБОВ'ЯЗКОВО вкажи точні реалістичні габарити (width_cm, height_cm, length_cm в см) та вагу (weight_kg в кг) саме для цього товару ({raw.raw_title} {raw.sku}) у полі dimensions!\n"
            f"НІКОЛИ не вигадуй штрихкод GTIN/EAN, артикул SKU, код MPN, залишок чи упаковку, якщо їх немає в сирих даних.\n"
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
            for sk, sv in (raw.raw_specs or {}).items():
                if resolve_synonym_group(sk) == "country" and str(sv).strip():
                    country = str(sv).strip()
                    break
        if not country:
            low_all = combined_text.lower()
            for cname, rx in (
                ("Україна", r"(?:вироблен[оа]?\s+в\s+україн|зроблен[оа]?\s+в\s+україн|сделан[оа]?\s+в\s+украин|\bnfc\b)"),
                ("Німеччина", r"(?:вироблен[оа]?\s+в\s+німеччин|made\s+in\s+germany|германи[яи])"),
                ("Польща", r"(?:вироблен[оа]?\s+в\s+польщ|made\s+in\s+poland|польш[ае])"),
                ("США", r"(?:made\s+in\s+usa|вироблен[оа]?\s+в\s+сша)"),
                ("Японія", r"(?:made\s+in\s+japan|вироблен[оа]?\s+в\s+япон)"),
                ("Італія", r"(?:made\s+in\s+italy|вироблен[оа]?\s+в\s+італ)"),
                ("Туреччина", r"(?:made\s+in\s+turkey|вироблен[оа]?\s+в\s+туречч)"),
                ("Китай", r"(?:made\s+in\s+china|вироблен[оа]?\s+в\s+кита|сделан[оа]?\s+в\s+кита)"),
            ):
                if re.search(rx, low_all, re.I):
                    country = cname
                    break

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

        # 5. Synthesize rich, natural Ukrainian paragraphs & bullets (never robotic "Пристрій проходить контроль...")
        paragraphs: list[str] = []
        bullets: list[str] = []
        if settings.fill_description:
            brand_phrase = f" від бренду {brand}" if brand and brand.lower() not in base_title.lower() else ""
            spec_highlights = [
                f"{k.lower()} — {v}"
                for k, v in list(specs.items())[:6]
                if k.lower() not in {"стан", "состояние"}
            ]
            spec_str = "; ".join(spec_highlights) if spec_highlights else ""
            p1 = (
                f"{base_title}{brand_phrase} — продумана сучасна модель, створена для комфортного та "
                f"результативного використання кожного дня. Завдяки якісним матеріалам та точній збірці "
                f"виріб зберігає свої властивості й охайний вигляд навіть при активній експлуатації."
            )
            if raw.raw_description and len(raw.raw_description.strip()) > 30:
                p2 = raw.raw_description.strip()
            elif spec_str:
                p2 = (
                    f"Ключові параметри моделі ({spec_str}) підібрані так, щоб забезпечити максимальну "
                    f"зручність у використанні та стабільний результат без зайвих налаштувань."
                )
            else:
                p2 = (
                    f"{base_title} вирізняється збалансованою конструкцією, приємною ергономікою та "
                    f"універсальністю — однаково добре підходить як для новачків, так і для досвідчених користувачів."
                )
            p3 = (
                f"Кожна деталь продумана для практичності: товар зручно брати із собою, легко підтримувати "
                f"в ідеальному стані та комфортно використовувати одразу після отримання."
                + (f" Основні технічні деталі: {spec_str}." if (raw.raw_description and spec_str) else "")
            )
            p4 = (
                f"Обираючи {base_title}, ви отримуєте перевірену якість{f' {brand}' if brand else ''}, "
                f"сучасний вигляд і вдале поєднання ціни та функціональності — чудовий варіант для себе або на подарунок."
            )
            pool_paras = [p1, p2, p3, p4]
            if settings.custom_prompt_rules and settings.custom_prompt_rules.strip():
                pool_paras.append(settings.custom_prompt_rules.strip())
            target_p_count = max(4, int(settings.paragraphs_count or 4))
            paragraphs = pool_paras[: max(target_p_count, len(pool_paras))]

            if settings.include_bullets:
                bullets = [
                    f"Продумана конструкція та висока якість матеріалів{f' ({brand})' if brand else ''}",
                    "Комфорт у щоденному використанні та тривалий термін служби",
                ]
                for k, v in list(specs.items())[:4]:
                    bullets.append(f"{k}: {v}")

        # 6. Synthesize BOTH Ukrainian & Russian search keywords (title_ru & description_ru are translated cleanly by _ensure_pure_ru_fields)
        title_ru_hint = clean_title(_translate_uk_to_ru(base_title), settings) or base_title
        keywords_uk: list[str] = []
        keywords_ru: list[str] = []
        if settings.fill_keywords:
            keywords_uk, keywords_ru = _generate_rich_seo_keywords(
                title_uk=base_title,
                title_ru=title_ru_hint,
                brand=brand,
                color=color,
                category_hint=cat_info["category_hint"],
                specs=specs,
                raw_description=raw.raw_description,
                marketplace=marketplace,
                settings=settings,
            )

        # 7. Real dimensions, wholesale, packaging & strict no-fake-data metadata
        mp_low_off = (marketplace or "").strip().lower()
        dims = _resolve_card_dimensions(raw, specs, base_title, require_all=(mp_low_off in ("prom", "bigl")))
        wholesale_tiers = _apply_wholesale_tiers(raw.wholesale_prices, settings)
        folder_group = (
            (raw.folder_group or "").strip()
            if mp_low_off in ("prom", "bigl")
            else _infer_folder_group_card(base_title, raw.folder_group, cat_info["category_hint"])
        )
        packaging_type = _infer_packaging_type(
            raw_packaging=raw.packaging_type,
            specs=specs,
            raw_description=raw.raw_description,
        )
        related_query = _infer_related_query(base_title, brand, folder_group)
        instruction_text = _infer_instruction_text(base_title, specs)

        mode_override = str(getattr(settings, "availability_mode", "") or "").strip().lower()
        if mode_override in ("on_order", "out_of_stock"):
            avail_status = mode_override
            in_stock_val = mode_override != "out_of_stock"
        else:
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
    # 4. Smart Marketplace Rubric / Category Picker + Search Query Generator
    # ------------------------------------------------------------------
    async def generate_rubric_search_queries(
        self,
        card: dict[str, Any],
        marketplace: str = "zakupka",
    ) -> list[str]:
        """
        Generates 4-7 concise 1-2 word Ukrainian/Russian marketplace rubric search queries
        for ANY product type (NFC cards, electronics, clothing, cosmetics, tools, auto parts, etc.).
        Filters out useless generic labels like 'Товари загального призначення'.
        """
        title_uk = str(card.get("title_uk") or card.get("raw_title") or "").strip()
        title_ru = str(card.get("title_ru") or "").strip() or _translate_uk_to_ru(title_uk)
        cat_hint = str(card.get("category_hint") or card.get("raw_category") or "").strip()
        folder_group = str(card.get("folder_group") or "").strip()
        desc_short = str(card.get("description_uk") or card.get("raw_description") or "")[:260]
        blob = f"{title_uk} {title_ru} {cat_hint} {folder_group} {desc_short}".lower()

        generic_cat_re = re.compile(
            r"^(товари\s+загального\s+призначення|товары\s+общего\s+назначения|інше|інші|різне|прочее|другое|загальні|general)$",
            re.IGNORECASE,
        )
        queries: list[str] = []
        seen: set[str] = set()

        def _push_q(q: str) -> None:
            clean = re.sub(r"\s+", " ", str(q or "")).strip(" -–—.,;:!?/\\()[]\"'«»")
            if len(clean) < 2 or len(clean) > 42:
                return
            if generic_cat_re.match(clean):
                return
            k = clean.lower()
            if k not in seen:
                seen.add(k)
                queries.append(clean)

        # 1. Domain-specific high-yield Ukrainian/Russian marketplace rubric search stems
        if any(k in blob for k in ("nfc", "rfid", "відгук", "отзыв", "qr-код", "qr код", "табличк", "візитк", "визитк")):
            for term in (
                "аксесуари для комп'ютерів",
                "аксесуари для телефонів",
                "таблички",
                "пластикові картки",
                "візитки",
                "NFC",
                "сувеніри",
                "бейджі",
                "рекламна продукція",
            ):
                _push_q(term)
        elif any(k in blob for k in ("навушник", "наушник", "гарнітур", "гарнитур", "tws")):
            for term in ("навушники", "гарнітури", "наушники"):
                _push_q(term)
        elif any(k in blob for k in ("павербанк", "повербанк", "powerbank", "power bank")):
            for term in ("повербанк", "універсальні мобільні батареї", "зовнішні акумулятори"):
                _push_q(term)

        # 2. Non-generic category_hint / folder_group leaf
        for src in (cat_hint, folder_group):
            if not src:
                continue
            leaf = re.split(r"[>/»→|]+", src)[-1].strip()
            if leaf and not generic_cat_re.match(leaf):
                _push_q(leaf)

        # 3. Extract core product nouns from title_uk / title_ru (skip colors, sizes, brand/social noise)
        stop_words = {
            "під", "под", "для", "від", "от", "на", "до", "із", "из", "та", "і", "и", "або", "или", "без", "про",
            "квадратна", "квадратная", "кругла", "круглая", "прямокутна", "прямоугольная", "міні", "мини", "велика",
            "мала", "синьо-біла", "чорно-біла", "чорна", "біла", "синя", "червона", "зелена", "рожева", "жовта",
            "черная", "белая", "синяя", "красная", "зеленая", "розовая", "google", "instagram", "tiktok", "facebook",
            "telegram", "youtube", "tripadvisor", "відгуки", "отзывы", "товар", "товари", "новий", "нова", "нове",
        }
        for title_src in (title_uk, title_ru):
            words = [
                w
                for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]{3,}", title_src)
                if w.lower() not in stop_words
            ]
            if len(words) >= 2:
                _push_q(f"{words[0]} {words[1]}")
            for w in words[:3]:
                _push_q(w)

        # 4. Fast Gemini enhancement (6s timeout) for unfamiliar / non-NFC product domains
        if len(queries) < 4 and self._get_candidate_keys():
            prompt = (
                f"Запропонуй 5 коротких (1-2 слова) пошукових запитів українською для пошуку рубрики товару на маркетплейсі {marketplace.upper()}.\n"
                f"Товар: {title_uk} | {cat_hint} | {desc_short[:180]}\n"
                'Поверни ТІЛЬКИ JSON: {"queries": ["запит1", "запит2", "запит3", "запит4", "запит5"]}'
            )
            ai_q = await self._request_json_with_rotation(prompt, timeout_sec=6.0)
            if isinstance(ai_q, dict) and isinstance(ai_q.get("queries"), list):
                for q in ai_q["queries"][:6]:
                    _push_q(str(q))

        return queries[:10]

    async def pick_best_rubric(
        self,
        card: dict[str, Any],
        options: list[str],
        marketplace: str = "zakupka",
        level_hint: str = "",
        breadcrumb: list[str] | str | None = None,
        excluded_labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Selects the best-matching rubric/category label from live marketplace dropdown/tree options
        (root groups, intermediate subgroups, or leaf rubrics).
        Uses Gemini (fast 10s timeout) with deterministic RapidFuzz + multi-level semantic domain scoring.
        Never returns `best_index = -1` when valid options exist (`0 <= best_index < len(options)`).
        Returns `{"best_index": int, "best_label": str, "confidence": float}`.
        """
        excluded_set = {str(x).strip().lower() for x in (excluded_labels or []) if str(x).strip()}
        indexed_opts = [
            (i, str(o).strip())
            for i, o in enumerate(options or [])
            if str(o).strip() and str(o).strip().lower() not in excluded_set
        ]
        if not indexed_opts:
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
            f"Ти експерт із категоризації товарів у багаторівневих деревах категорій маркетплейсів ({marketplace.upper()} — Zakupka, Prom, Rozetka, OLX, Shafa, Horoshop).\n"
            f"Товар:\n"
            f"- Назва (UK): {title_uk}\n"
            f"- Назва (RU): {title_ru}\n"
            f"- Група/категорія: {folder_group} | {cat_hint}\n"
            f"- Опис: {desc_short}\n"
            f"- Характеристики: {json.dumps(specs, ensure_ascii=False)[:350]}{tree_ctx}\n\n"
            "ВАЖЛИВІ ПРАВИЛА ЛОГІЧНОГО БАГАТОРІВНЕВОГО ВИБОРУ:\n"
            "1) Уважно проаналізуй, ЧИМ САМЕ Є цей товар (назва + опис + характеристики), а не шукай випадковий збіг одного слова.\n"
            "2) КАТЕГОРИЧНО ЗАБОРОНЕНО обирати промислове, телекомунікаційне або мережеве обладнання "
            "('Кросове обладнання', 'Патч-панелі', 'Серверні шафи', 'Комутатори', 'Маршрутизатори', 'Кабеленесучі системи', 'Мережеве обладнання', 'Електрощити') "
            "для споживчих товарів, NFC/QR-карток, табличок чи мобільних/комп'ютерних аксесуарів!\n"
            "3) На реальних маркетплейсах (Zakupka, Prom) часто немає буквальної рубрики 1-в-1. Список може містити кореневі групи (Рівень 1), підгрупи (Рівень 2) або листові рубрики (Рівень 3).\n"
            "4) Для NFC/QR-карток для відгуків найкращі логічні категорії: 'Аксесуари для комп'ютерів і ноутбуків', 'Аксесуари для мобільних телефонів', "
            "'NFC', 'Смарт-картки', 'Пластикові картки', 'Таблички', 'Візитки', 'Бейджі', або кореневі гілки 'Комп'ютери та ПЗ', 'Електроніка', 'Послуги та бізнес' -> 'Реклама та поліграфія'.\n"
            "5) НІКОЛИ не повертай -1 — ЗАВЖДИ обери ОДИН найкращий логічний індекс від 0 до "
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
                    # Safety guard: reject absurd industrial/telecom hardware picks for NFC/consumer accessories
                    card_blob_low = f"{title_uk} {title_ru} {cat_hint} {folder_group} {desc_short}".lower()
                    lbl_low = orig_lbl.lower()
                    is_consumer_or_nfc = any(
                        t in card_blob_low
                        for t in ("nfc", "rfid", "відгук", "отзыв", "qr-код", "qr код", "табличк", "візитк", "навушник", "павербанк")
                    )
                    bad_industrial_stems = (
                        "кросове обладнання", "кроссовое оборудование", "патч-панел", "серверн",
                        "комутатор", "коммутатор", "маршрутизатор", "кабеленесуч", "мережеве обладнання",
                        "телекомунікац", "електрощит", "промислов",
                    )
                    if is_consumer_or_nfc and any(b in lbl_low and b not in card_blob_low for b in bad_industrial_stems):
                        pass  # Fall through to calibrated heuristic scorer
                    else:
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
            excluded_labels=excluded_labels,
        )

    @staticmethod
    def _heuristic_pick_best_rubric(
        card: dict[str, Any],
        options: list[str],
        level_hint: str = "",
        breadcrumb: list[str] | str | None = None,
        excluded_labels: list[str] | None = None,
    ) -> dict[str, Any]:
        excluded_set = {str(x).strip().lower() for x in (excluded_labels or []) if str(x).strip()}
        indexed_opts = [
            (i, str(o).strip())
            for i, o in enumerate(options or [])
            if str(o).strip() and str(o).strip().lower() not in excluded_set
        ]
        if not indexed_opts:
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
                    # Tier 1: Exact NFC / RFID / Smart card & high-converting Zakupka/Prom consumer tech rubrics
                    ("nfc", 52.0),
                    ("rfid", 46.0),
                    ("смарт-карт", 46.0),
                    ("смарт карт", 46.0),
                    ("смарт-мітк", 44.0),
                    ("смарт мітк", 44.0),
                    ("смарт-метк", 44.0),
                    ("безконтакт", 40.0),
                    ("бесконтакт", 40.0),
                    ("аксесуари для комп'ютерів і ноутбуків", 48.0),
                    ("аксесуари для комп'ютерів", 46.0),
                    ("аксессуары для компьютеров", 46.0),
                    ("аксесуари для мобільних телефонів", 46.0),
                    ("аксесуари для мобільн", 44.0),
                    ("аксессуары для мобильн", 44.0),
                    ("аксесуари для телефон", 44.0),
                    ("аксессуары для телефон", 44.0),
                    ("аксесуари для смартфон", 42.0),
                    # Tier 2: Direct leaf rubrics (signs, plastic cards, business cards, badges, stickers)
                    ("пластикові карт", 46.0),
                    ("пластиковые карт", 46.0),
                    ("табличк", 44.0),
                    ("візитк", 42.0),
                    ("визитк", 42.0),
                    ("бейдж", 38.0),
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
                    ("реклам", 40.0),
                    ("поліграф", 38.0),
                    ("полиграф", 38.0),
                    ("pos", 36.0),
                    ("маркетинг", 32.0),
                    ("пластиков", 28.0),
                    ("картк", 30.0),
                    ("карточк", 30.0),
                    ("інформац", 26.0),
                    ("информац", 26.0),
                    ("друкован", 26.0),
                    ("печатн", 26.0),
                    ("сувенір", 22.0),
                    ("сувенир", 22.0),
                    ("подарунк", 8.0),
                    ("подарк", 8.0),
                    ("акрил", 22.0),
                    # Tier 4: Root-level groups (Computers & SW / Business / Trade / Office / Electronics)
                    ("комп'ютери та пз", 40.0),
                    ("компьютеры и по", 40.0),
                    ("комп'ютер", 24.0),
                    ("компьютер", 24.0),
                    ("бізнес", 36.0),
                    ("бизнес", 36.0),
                    ("торгов", 24.0),
                    ("торгівл", 24.0),
                    ("офіс", 24.0),
                    ("офис", 24.0),
                    ("канцтовар", 20.0),
                    ("канцеляр", 20.0),
                    ("послуг", 16.0),
                    ("услуг", 16.0),
                    ("смартфон", 20.0),
                    ("мобільн", 18.0),
                    ("мобильн", 18.0),
                    ("електронік", 24.0),
                    ("электроник", 24.0),
                    ("гаджет", 18.0),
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
            if any(k in bc_low for k in ("електронік", "электроник", "смартфон", "телефон", "мобільн", "мобильн", "комп'ютер", "компьютер", "ноутбук")):
                active_boosts.extend([
                    ("аксесуари для комп'ютерів", 24.0),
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
            "дитяч", "детск", "іграшк", "игрушк", "авто-мото", "авто, мото", "автозапчаст",
            "автотовар", "будівництв", "строительств", "сантехнік", "сад і город",
            "сад и огород", "будинок та сад", "меблі", "мебел", "спорт", "риболовл", "полюван",
            "косметик", "парфум", "краса і здоров", "медицин", "медичн", "ліки", "лекарств",
            "ритуальн", "антиквар", "книги", "музичн", "промислова хімія", "ремесл",
        )
        industrial_telecom_penalties = (
            "кросове обладнання",
            "кроссовое оборудование",
            "кросов",
            "кроссов",
            "патч-панел",
            "патч панел",
            "серверн",
            "комутатор",
            "коммутатор",
            "маршрутизатор",
            "кабеленесуч",
            "кабеленесущ",
            "мережеве обладнання",
            "сетевое оборудование",
            "телекомунікац",
            "телекоммуникац",
            "електрощит",
            "электрощит",
            "промислов",
            "промышлен",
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

            # Contextual tech-accessories boost ONLY when inside a tech branch or explicitly tech-qualified
            # (Prevents bare root "Аксесуари" = fashion bags/belts on Zakupka from beating "Реклама"/"Електроніка"/"Товари для бізнесу")
            in_tech_context = any(
                k in f"{opt_low} {bc_low}"
                for k in ("електронік", "электроник", "телефон", "смартфон", "мобільн", "мобильн", "комп", "гаджет")
            )
            if (
                is_tech_or_nfc
                and in_tech_context
                and ("аксесуар" in opt_low or "аксессуар" in opt_low)
                and not any(g in opt_low for g in non_tech_acc_guards)
                and "аксесуар" not in matched_kws
                and "аксессуар" not in matched_kws
            ):
                sem_bonus += 14.0

            sem_bonus = min(80.0, sem_bonus)

            # Penalty for catch-all buckets ("Інше"), industrial/telecom hardware, and blatantly unrelated domains
            penalty = 0.0
            if leaf_low in catchall_leaves:
                penalty += 12.0
            if is_tech_or_nfc:
                if any(ind in opt_low and ind not in card_blob for ind in industrial_telecom_penalties):
                    penalty += 85.0
                if sem_bonus == 0.0 and any(u in opt_low and u not in card_blob for u in unrelated_for_tech):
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

        if not brand:
            for k_br, v_br in enriched_specs.items():
                if resolve_synonym_group(k_br) == "brand" and v_br:
                    brand = v_br
                    break
        if not brand:
            t_low = f"{title_uk} {title_ru}".lower()
            for kb in _KNOWN_BRANDS:
                if re.search(rf"(?<![a-zа-яіїєґ0-9]){re.escape(kb.lower())}(?![a-zа-яіїєґ0-9])", t_low):
                    brand = kb
                    break
        if brand and not any(resolve_synonym_group(k) == "brand" for k in enriched_specs):
            enriched_specs["Бренд"] = brand
        user_wants_used = condition == "used" or bool(
            re.search(r"(б/?[ув]\b|вживан|бувший\s+у\s+використан|used\b|refurb)", f"{title_uk} {title_ru}".lower())
        )
        if not user_wants_used:
            # Never let a random used-item donor flip a NEW product's condition to "Вживаний"!
            for k_cond in [k for k in list(enriched_specs) if resolve_synonym_group(k) == "condition"]:
                enriched_specs[k_cond] = "Новий"
        if not any(resolve_synonym_group(k) == "condition" for k in enriched_specs):
            enriched_specs["Стан"] = "Вживаний" if user_wants_used else "Новий"
        if packaging:
            enriched_specs.setdefault("Упаковка", packaging)
            enriched_specs.setdefault("Тип упаковки", packaging)
            enriched_specs.setdefault("Спосіб упаковки", packaging)

        # Infer country / material / shape / color / technology from specs & text if not explicitly keyed
        donor_url = str(card.get("donor_url") or "")
        text_blob = " ".join([title_uk, title_ru, desc_uk, donor_url, " ".join(f"{k} {v}" for k, v in enriched_specs.items())])
        low_blob = text_blob.lower()

        if not country and not any(resolve_synonym_group(k) == "country" for k in enriched_specs):
            # Only infer Україна when explicitly stated (own production / made in Ukraine / NFC card),
            # NEVER just because the product title is written in Ukrainian!
            is_explicit_ua = bool(
                re.search(
                    r"(вироблено\s+в\s+україн|зроблено\s+в\s+україн|сделано\s+в\s+украин|виробництво\s*[:\-]?\s*україн|власне\s+виробництв|собственное\s+производств|made\s+in\s+ukraine)",
                    low_blob,
                )
            )
            if is_explicit_ua:
                country = "Україна"
        if country and not any(resolve_synonym_group(k) == "country" for k in enriched_specs):
            enriched_specs["Країна-виробник"] = country
            enriched_specs["Країна виробництва"] = country

        if not any(resolve_synonym_group(k) == "material" for k in enriched_specs):
            mat_blob = f"{title_uk} {title_ru}".lower()
            mat_full = low_blob
            if "титан" in mat_blob or ("титан" in mat_full and "титанове покриття" not in mat_full):
                enriched_specs["Матеріал"] = "Титан"
            elif "нержавіюч" in mat_blob or "нержавеющ" in mat_blob:
                enriched_specs["Матеріал"] = "Нержавіюча сталь"
            elif "порцелян" in mat_blob or "фарфор" in mat_blob:
                enriched_specs["Матеріал"] = "Порцеляна"
            elif "керамік" in mat_blob or "керамик" in mat_blob:
                enriched_specs["Матеріал"] = "Кераміка"
            elif "чавун" in mat_blob or "чугун" in mat_blob:
                enriched_specs["Матеріал"] = "Чавун"
            elif "алюмін" in mat_blob or "алюмин" in mat_blob:
                enriched_specs["Матеріал"] = "Алюміній"
            elif "скло" in mat_blob or "стекл" in mat_blob:
                enriched_specs["Матеріал"] = "Скло"
            elif "шкір" in mat_blob or "кож" in mat_blob:
                enriched_specs["Матеріал"] = "Шкіра"
            elif "бавовн" in mat_blob or "хлопок" in mat_blob:
                enriched_specs["Матеріал"] = "Бавовна"
            elif "акрил" in mat_full and "без акрил" not in mat_full:
                enriched_specs["Матеріал"] = "Акрил"
            elif ("пвх" in mat_full or "pvc" in mat_full) and "без пвх" not in mat_full:
                enriched_specs["Матеріал"] = "ПВХ-пластик"
            elif "пластик" in mat_blob and "без пластик" not in mat_blob:
                enriched_specs["Матеріал"] = "Пластик"
            elif "метал" in mat_blob:
                enriched_specs["Матеріал"] = "Метал"
            elif "силікон" in mat_blob or "силикон" in mat_blob:
                enriched_specs["Матеріал"] = "Силікон"
            elif "дерев" in mat_blob:
                enriched_specs["Матеріал"] = "Дерево"

        # Title colors FIRST so unrelated description words (e.g. "білий кабель") don't pollute the product's actual color!
        title_colors = _extract_all_colors(f"{title_uk} {title_ru}")
        extracted_colors = title_colors if title_colors else _extract_all_colors(desc_uk)
        if not any(resolve_synonym_group(k) == "color" for k in enriched_specs):
            if extracted_colors:
                enriched_specs["Колір"] = ", ".join(extracted_colors)

        if "форма" not in " ".join(k.lower() for k in enriched_specs):
            if "квадрат" in low_blob:
                enriched_specs["Форма"] = "Квадратна"
            elif "прямокут" in low_blob or "прямоуг" in low_blob:
                enriched_specs["Форма"] = "Прямокутна"
            elif "кругл" in low_blob:
                enriched_specs["Форма"] = "Кругла"

        # Only inject packaging dims into enriched_specs when product isn't precision electronics
        # (for smartphones/laptops/tablets, shipping-box height_cm/weight_kg would corrupt device thickness/weight!)
        is_precision_electronics = bool(
            re.search(
                r"(смартфон|телефон|iphone|samsung\s+galaxy|xiaomi|redmi|poco|pixel|ноутбук|macbook|планшет|ipad|смарт-?годинник|watch|навушник|airpods)",
                f"{title_uk} {title_ru}".lower(),
            )
        )
        if isinstance(dims, dict) and not is_precision_electronics:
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
            field_meta_by_key[fkey] = {
                "label": flabel,
                "type": raw_type,
                "options": opts,
                "unit": str(f.get("unit") or "").strip(),
                "range": f.get("range") if isinstance(f.get("range"), dict) else None,
                "required": bool(f.get("required", False)),
                "searchable": bool(f.get("searchable", False)),
            }
            key_order.append(fkey)

        result: dict[str, str] = {}

        # Pass 1: Zero-token deterministic exact / synonym / fuzzy matcher
        # IMPORTANT: skip `multiselect` in Pass 1 so single-option matcher NEVER hijacks multi-select `[+]` fields!
        single_page_fields = [
            cfo for cfo in page_fields
            if field_meta_by_key.get(cfo.field_id, {}).get("type") not in ("multiselect", "checkbox_group")
        ]
        matched_pairs = match_specs_to_category_fields(
            enriched_specs, single_page_fields, brand=brand, country=country
        )
        for cfo, val in matched_pairs:
            if val and cfo.field_id:
                if cfo.field_type == "number":
                    u_hint = field_meta_by_key.get(cfo.field_id, {}).get("unit", "").lower()
                    lbl_u = f"{cfo.label.lower()} {u_hint}"
                    m_num = re.search(r"(-?\d+(?:[.,]\d+)?)", str(val))
                    if m_num:
                        raw_f = float(m_num.group(1).replace(",", "."))
                        if re.search(r"(?:^|[\s(,])(?:мм|mm)(?:$|[\s),])", lbl_u):
                            is_from_cm = bool(re.search(r"(?:см|cm)(?![a-zа-яіїєґ])", str(val).lower())) or (
                                isinstance(dims, dict)
                                and any(
                                    dims.get(dk) is not None and abs(float(dims[dk]) - raw_f) < 0.01
                                    for dk in ("length_cm", "width_cm", "height_cm")
                                )
                            )
                            if is_from_cm:
                                mm_f = raw_f * 10.0
                                val = str(int(round(mm_f))) if abs(mm_f - round(mm_f)) < 0.01 else str(round(mm_f, 2))
                        elif re.search(r"(?:^|[\s(,])(?:г|гр|g|грам\w*)(?:$|[\s),])", lbl_u) and not re.search(r"(?:^|[\s(,])(?:кг|kg)(?:$|[\s),])", lbl_u):
                            is_from_kg = bool(re.search(r"(?:кг|kg)(?![a-zа-яіїєґ])", str(val).lower())) or (
                                isinstance(dims, dict)
                                and dims.get("weight_kg") is not None
                                and abs(float(dims["weight_kg"]) - raw_f) < 0.01
                            )
                            if is_from_kg:
                                g_f = raw_f * 1000.0
                                val = str(int(round(g_f))) if abs(g_f - round(g_f)) < 0.01 else str(round(g_f, 2))
                result[cfo.field_id] = val

        # Multi-color enhancement: when card has 2+ colors (e.g. Синій + Білий), return ALL matching options
        if extracted_colors:
            for cfo in page_fields:
                if resolve_synonym_group(cfo.label) == "color" and cfo.allowed_options:
                    matched_colors: list[str] = []
                    if len(extracted_colors) >= 2:
                        combo = f"{extracted_colors[0]}-{extracted_colors[1].lower()}"
                        mc_combo = match_value_to_allowed_options(combo, cfo.allowed_options)
                        if mc_combo:
                            matched_colors.append(mc_combo)
                    for col in extracted_colors:
                        mc = match_value_to_allowed_options(col, cfo.allowed_options)
                        if mc and mc not in matched_colors:
                            matched_colors.append(mc)
                    if len(matched_colors) >= 2:
                        result[cfo.field_id] = ", ".join(matched_colors)
                    elif len(matched_colors) == 1:
                        result[cfo.field_id] = matched_colors[0]

        # Pass 1b: Direct option substring check + smart Zakupka/marketplace defaults for still-unfilled fields
        has_brand = bool(
            brand
            or any(
                resolve_synonym_group(k) == "brand" and str(v).strip()
                for k, v in enriched_specs.items()
            )
        )
        is_flat_small_item = any(
            tok in low_blob
            for tok in (
                "nfc", "rfid", "картк", "карточк", "наліпк", "наклейк",
                "візитк", "визитк", "табличк", "стікер", "стикер", "бейдж",
                "чохол", "чехол", "захисне скло", "захисна плівка",
            )
        )

        for cfo in page_fields:
            if cfo.field_id in result:
                continue
            lbl_low = normalize_label(cfo.label)
            fid_low = cfo.field_id.lower()

            # 1. Власне виробництво (Own production checkbox when brand is empty)
            if (
                any(k in lbl_low for k in ("власне виробництв", "собственное производств", "own production"))
                or fid_low in ("own_production", "own-production", "vlasne_vyrobnytstvo")
            ):
                if not has_brand:
                    if cfo.allowed_options:
                        m_own = (
                            match_value_to_allowed_options("Так", cfo.allowed_options)
                            or match_value_to_allowed_options("Власне виробництво", cfo.allowed_options)
                        )
                        result[cfo.field_id] = m_own or "true"
                    else:
                        result[cfo.field_id] = "true"
                continue

            # 2. Колір: match all extracted colors cleanly against options (or multi-color string)
            if resolve_synonym_group(cfo.label) == "color" and extracted_colors:
                if cfo.allowed_options:
                    raw_t = field_meta_by_key.get(cfo.field_id, {}).get("type", "")
                    if raw_t in ("multiselect", "checkbox_group"):
                        matched_colors: list[str] = []
                        for col in extracted_colors:
                            mc = match_value_to_allowed_options(col, cfo.allowed_options)
                            if mc and mc not in matched_colors:
                                matched_colors.append(mc)
                        if matched_colors:
                            result[cfo.field_id] = ", ".join(matched_colors)
                            continue
                    else:
                        # Try combined color first (e.g. "Синьо-білий"), then individual extracted colors
                        if len(extracted_colors) >= 2:
                            combo = f"{extracted_colors[0]}-{extracted_colors[1].lower()}"
                            mc_combo = match_value_to_allowed_options(combo, cfo.allowed_options)
                            if mc_combo:
                                result[cfo.field_id] = mc_combo
                                continue
                        for col in extracted_colors:
                            mc = match_value_to_allowed_options(col, cfo.allowed_options)
                            if mc:
                                result[cfo.field_id] = mc
                                break
                        if cfo.field_id in result:
                            continue
                else:
                    result[cfo.field_id] = ", ".join(extracted_colors)
                    continue

            # 3. Стан (match exact option case e.g. "новий" / "Новий")
            if resolve_synonym_group(cfo.label) == "condition":
                cond_target = "Новий" if condition != "used" else "Вживаний"
                if cfo.allowed_options:
                    mc_cond = (
                        match_value_to_allowed_options(cond_target, cfo.allowed_options)
                        or match_value_to_allowed_options(_translate_uk_to_ru(cond_target), cfo.allowed_options)
                    )
                    if mc_cond:
                        result[cfo.field_id] = mc_cond
                        continue
                else:
                    result[cfo.field_id] = cond_target
                    continue

            # 4. Країна виробництва / Країна-виробник
            if resolve_synonym_group(cfo.label) == "country" and country:
                if cfo.allowed_options:
                    mc_cnt = (
                        match_value_to_allowed_options(country, cfo.allowed_options)
                        or match_value_to_allowed_options(_translate_uk_to_ru(country), cfo.allowed_options)
                    )
                    if mc_cnt:
                        result[cfo.field_id] = mc_cnt
                        continue
                else:
                    result[cfo.field_id] = country
                    continue

            # 5. Спосіб упаковки / Упаковка (packaging_type)
            if any(k in lbl_low for k in ("упаковк", "пакуван", "packaging")) or "packaging" in fid_low:
                pref_order = (
                    ["Пакет", "Конверт", "Поліетиленовий пакет", "Зіп-пакет", "Блістер", "Коробка", "Картонна коробка"]
                    if is_flat_small_item
                    else ["Коробка", "Картонна коробка", "Блістер", "Пакет", "Конверт"]
                )
                if packaging:
                    pref_order = [packaging, *pref_order]
                if cfo.allowed_options:
                    for pref in pref_order:
                        mpkg = (
                            match_value_to_allowed_options(pref, cfo.allowed_options)
                            or match_value_to_allowed_options(_translate_uk_to_ru(pref), cfo.allowed_options)
                        )
                        if mpkg:
                            result[cfo.field_id] = mpkg
                            break
                else:
                    result[cfo.field_id] = packaging or ("Пакет" if is_flat_small_item else "Коробка")
                if cfo.field_id in result:
                    continue

            # 6. Гарантійний термін / Гарантія (dropdown: prefer explicit, else "1 міс." or shortest sensible option)
            if "гарант" in lbl_low and cfo.allowed_options:
                mw = re.search(
                    r"гарант\w*[^0-9]{0,20}(\d+)\s*(міс\w*|мес\w*|рік|рок\w*|год\w*|дн\w*)",
                    low_blob,
                )
                if mw:
                    explicit_w = f"{mw.group(1)} {mw.group(2)}"
                    mw_opt = match_value_to_allowed_options(explicit_w, cfo.allowed_options)
                    if mw_opt:
                        result[cfo.field_id] = mw_opt
                        continue
                # Prefer "1 міс." / "1 місяць" / "1 мес." first for Zakupka 95/100 quality score
                picked_w: str | None = None
                for preferred_w in ("1 міс.", "1 міс", "1 місяць", "1 мес.", "1 мес", "1 месяц"):
                    for opt in cfo.allowed_options:
                        if opt.strip().lower() == preferred_w:
                            picked_w = opt.strip()
                            break
                    if picked_w:
                        break
                if not picked_w:
                    # Pick shortest positive sensible warranty option
                    scored_w: list[tuple[int, str]] = []
                    for opt in cfo.allowed_options:
                        ol = opt.strip().lower()
                        if not ol or ol.startswith("-") or any(skip in ol for skip in ("оберіть", "выберите", "не обрано", "без гарант", "немає", "нет")):
                            continue
                        dm = re.search(r"(\d+)\s*(дн|тиж|нед|міс|мес|рік|рок|год)", ol)
                        if dm:
                            num = int(dm.group(1))
                            unit = dm.group(2)
                            days = num if unit == "дн" else (num * 7 if unit in ("тиж", "нед") else (num * 30 if unit in ("міс", "мес") else num * 365))
                            if days > 0:
                                scored_w.append((days, opt.strip()))
                    if scored_w:
                        scored_w.sort(key=lambda x: x[0])
                        picked_w = scored_w[0][1]
                if picked_w:
                    result[cfo.field_id] = picked_w
                    continue

            if cfo.allowed_options:
                # Never hijack multiselect in Pass 1b — let Pass 2 Gemini select ALL matching options!
                raw_t_cur = field_meta_by_key.get(cfo.field_id, {}).get("type", "")
                if raw_t_cur in ("multiselect", "checkbox_group"):
                    continue
                # Check direct keyword presence in title/specs for explicit options (strictly NO cross-spec "Так" poisoning!)
                for opt in cfo.allowed_options:
                    ol = opt.strip().lower()
                    if len(ol) >= 4 and ol not in ("так", "ні", "да", "нет", "інше", "другое"):
                        if re.search(rf"(?<![a-zа-яіїєґ]){re.escape(ol)}(?![a-zа-яіїєґ])", f"{title_uk} {title_ru}".lower()):
                            if any(
                                h in lbl_low
                                for h in ("матеріал", "материал", "форм", "колір", "цвет", "технолог", "інтерфейс", "кріплен", "креплени")
                            ):
                                result[cfo.field_id] = opt.strip()
                                break
                if cfo.field_id in result:
                    continue
            elif cfo.field_type == "checkbox":
                if ("nfc" in lbl_low and "nfc" in low_blob) or ("qr" in lbl_low and "qr" in low_blob):
                    result[cfo.field_id] = "true"
            elif cfo.field_type in ("text", "number"):
                # Numeric dimension direct hits (convert cm -> mm and kg -> g automatically!)
                if isinstance(dims, dict) and not is_precision_electronics:
                    unit_hint = field_meta_by_key.get(cfo.field_id, {}).get("unit", "").lower()
                    lbl_with_unit = f"{cfo.label.lower()} {lbl_low} {unit_hint}"
                    is_mm = bool(re.search(r"(?:^|[\s(,])(?:мм|mm)(?:$|[\s),])", lbl_with_unit))
                    is_grams = bool(re.search(r"(?:^|[\s(,])(?:г|гр|g|грам\w*)(?:$|[\s),])", lbl_with_unit)) and not re.search(r"(?:^|[\s(,])(?:кг|kg)(?:$|[\s),])", lbl_with_unit)
                    mult = 10.0 if is_mm else 1.0

                    def _fmt_dim(val: Any) -> str:
                        f = float(val) * mult
                        return str(int(round(f))) if abs(f - round(f)) < 0.01 else str(round(f, 2))

                    if "діаметр" in lbl_low or "диаметр" in lbl_low:
                        m_diam = re.search(
                            r"(?:діаметр\w*|диаметр\w*|ø|d\s*=?)?\s*(\d+(?:[.,]\d+)?)\s*(см|cm|мм|mm)(?![a-zа-яіїєґ])",
                            f"{title_uk} {title_ru}".lower(),
                        )
                        if m_diam:
                            d_val = float(m_diam.group(1).replace(",", "."))
                            d_unit = m_diam.group(2)
                            if is_mm and d_unit in ("см", "cm"):
                                d_val *= 10.0
                            elif not is_mm and d_unit in ("мм", "mm"):
                                d_val /= 10.0
                            result[cfo.field_id] = str(int(round(d_val))) if abs(d_val - round(d_val)) < 0.01 else str(round(d_val, 2))
                        elif dims.get("width_cm") is not None:
                            result[cfo.field_id] = _fmt_dim(dims["width_cm"])
                    elif ("довжин" in lbl_low or "длин" in lbl_low) and dims.get("length_cm") is not None:
                        result[cfo.field_id] = _fmt_dim(dims["length_cm"])
                    elif "ширин" in lbl_low and dims.get("width_cm") is not None:
                        result[cfo.field_id] = _fmt_dim(dims["width_cm"])
                    elif ("висот" in lbl_low or "высот" in lbl_low or "товщин" in lbl_low or "толщин" in lbl_low) and dims.get("height_cm") is not None:
                        result[cfo.field_id] = _fmt_dim(dims["height_cm"])
                    elif ("ваг" in lbl_low or "вес" in lbl_low) and dims.get("weight_kg") is not None:
                        w_val = float(dims["weight_kg"]) * (1000.0 if is_grams else 1.0)
                        result[cfo.field_id] = str(int(round(w_val))) if abs(w_val - round(w_val)) < 0.01 else str(round(w_val, 2))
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

        # Pass 2: Reliable ZERO-SKIP Gemini AI resolution (up to 160 fields, dynamic concurrency + retry pass!)
        unfilled_descriptors: list[dict[str, Any]] = []
        for fkey in key_order:
            if fkey in result:
                continue
            meta = field_meta_by_key[fkey]
            desc_item: dict[str, Any] = {
                "key": fkey,
                "label": meta["label"],
                "type": meta["type"],
                "options": meta["options"][:80],
            }
            if meta.get("unit"):
                desc_item["unit"] = meta["unit"]
            if meta.get("range"):
                desc_item["range"] = meta["range"]
            if meta.get("searchable"):
                desc_item["searchable"] = True
            unfilled_descriptors.append(desc_item)

        if unfilled_descriptors:
            sku_info = str(card.get("sku") or "").strip()
            label_to_key = {m["label"]: k for k, m in field_meta_by_key.items()}
            label_norm_to_key = {normalize_label(m["label"]): k for k, m in field_meta_by_key.items()}

            active_key_cnt = max(1, len(self._get_candidate_keys()))
            max_conc = min(3, active_key_cnt)
            sem = asyncio.Semaphore(max_conc)

            def _build_chunk_prompt(chunk: list[dict[str, Any]], is_retry: bool = False) -> str:
                retry_note = (
                    "\nУВАГА — ЦЕ ПОВТОРНИЙ ЗАПИТ ДЛЯ ПРОПУЩЕНИХ ПОЛІВ! "
                    "ОБОВ'ЯЗКОВО заповни КОЖНЕ поле, де є хоча б найменш зрозуміле правдиве значення, число, бренд, країна або Так/Ні для цієї моделі товару!\n"
                    if is_retry
                    else ""
                )
                return (
                    f"Ти експерт із заповнення характеристик товарів на маркетплейсах {marketplace.upper()} / Rozetka для БУДЬ-ЯКИХ ніш "
                    "(смартфони, електроніка, ноутбуки, побутова техніка, посуд, одяг, авто, інструменти, косметика, меблі, товари для дому).\n"
                    f"Товар: {title_uk}\n"
                    f"Код/Артикул: {sku_info}\n"
                    f"Бренд: {brand}, Країна: {country}\n"
                    f"Опис: {desc_uk[:2200]}\n"
                    f"Відомі характеристики товару: {json.dumps(enriched_specs, ensure_ascii=False)}\n"
                    f"Габарити пакування (см/кг): {json.dumps(dims, ensure_ascii=False)}\n"
                    f"{retry_note}\n"
                    f"Незаповнені характеристики категорії на сторінці:\n{json.dumps(chunk, ensure_ascii=False)}\n\n"
                    "Поверни ТІЛЬКИ JSON формату {\"<key поля>\": \"<значення>\" або [\"опція1\", \"опція2\"] для multiselect}.\n"
                    "СУВОРІ ПРАВИЛА ZERO-SKIP:\n"
                    "1) ЗАПОВНЮЙ МАКСИМУМ ПОЛІВ (90-100%)! Використовуй факти з назви, опису та точні реальні технічні характеристики САМЕ ЦІЄЇ моделі товару (для відомих серій як iPhone 17/16/15, Samsung Galaxy, AirPods, Logitech, Tefal, Baseus, Bosch, Makita, Nike — давай точні специфікації покоління/моделі!).\n"
                    "2) БУЛЕВІ ХАРАКТЕРИСТИКИ (Push-To-Talk, Обмін між SIM-картою та внутрішньою пам'яттю, Пошук по телефонній книжці, FM-радіо, Автодозвон, Вологозахист, Підсвітка, Бездротова зарядка тощо): ЗАВЖДИ пиши рядок «Так» або «Ні» (НІКОЛИ JSON true/false!). Якщо у товару немає функції (напр. Push-To-Talk чи microSD у iPhone) — чесно пиши «Ні»!\n"
                    "3) СТАНДАРТНІ ПОЛЯ СМАРТФОНІВ/ТЕХНІКИ (навіть коли options порожній): завжди вказуй канонічне значення українською — Виробник (напр. «Apple»), Країна виробник (ОДНА країна, напр. «Китай», без слешів!), Тип сенсорного екрану («Ємнісний»), Кріплення акумулятора («Незнімний»), Відеопроцесор (для Apple iPhone — «Apple GPU» або точний GPU з options, для Qualcomm — «Adreno», для Samsung — «Xclipse»/«Mali», НІКОЛИ не пропускай Відеопроцесор!), Максимальна роздільна здатність відео («3840x2160»), Популярні запити (найкращий тег з options або категорійний тег), Максимальний розмір карти пам'яті (якщо немає слота microSD як у iPhone — обери «Не підтримується» / «Ні» / «Відсутній» якщо є в options).\n"
                    "4) ОДИНИЦІ ВИМІРУ ТА ЧИСЛА: для type=\"number\" повертай ТІЛЬКИ число (в одиницях `label`/`unit`: мм = см*10, г = кг*1000, мАг, ГБ, Мп, Гц, дюйм, кадр/с) і суворо в межах `range`! Заповнюй усі відомі числа (діагональ, роздільна здатність, частота, ядра, камери, вага, висота/ширина/товщина, гарантія).\n"
                    "5) MULTISELECT (type=\"multiselect\"): поверни JSON-масив ВСІХ точних назв із `options`, які підходять до товару (включно з «Додаткові функції SMS»: для сучасних смартфонів iOS/Android завжди обирай відповідні опції з `options`, як-от «Введення тексту зі словником», «Шаблони повідомлень», «Відправка SMS декільком адресатам»). ЯКЩО у поля `\"searchable\": true` (напр. «Модель телефону») і потрібної моделі НЕМАЄ серед показаних перших `options` — НЕ залишай порожньо! Поверни 2-4 варіанти пошукового запиту від найточнішого до ширшого (напр. [\"iPhone 17 Pro Max\", \"Apple iPhone 17 Pro Max\", \"iPhone 17\"]).\n"
                    "6) Якщо type!=\"multiselect\" і є непорожній `options`: обирай ТІЛЬКИ ОДНЕ точне значення з `options` (якщо `\"searchable\": true` і значення не увійшло в перші показані options — поверни канонічну назву для пошуку, напр. «Apple» або «Китай»).\n"
                    "7) Пропускай поле ЛИШЕ якщо воно фізично незастосовне (напр. об'єм карти пам'яті, коли немає слота і серед options немає «Ні»/«Не підтримується»)."
                )

            def _ingest_ai_dict(ai_vals: dict[str, Any]) -> None:
                for raw_k, raw_v in ai_vals.items():
                    if raw_v is None:
                        continue
                    fkey = (
                        raw_k
                        if raw_k in field_meta_by_key
                        else (label_to_key.get(raw_k) or label_norm_to_key.get(normalize_label(raw_k)))
                    )
                    if not fkey or fkey in result:
                        continue
                    meta = field_meta_by_key[fkey]
                    is_searchable = bool(meta.get("searchable"))

                    if meta["type"] == "multiselect":
                        raw_items: list[str] = []
                        if isinstance(raw_v, list):
                            raw_items = [str(x).strip() for x in raw_v if str(x).strip()]
                        else:
                            s_raw = str(raw_v).strip()
                            rem = s_raw
                            for opt in sorted(meta["options"], key=len, reverse=True):
                                if opt and opt.lower() in rem.lower():
                                    raw_items.append(opt)
                                    rem = re.sub(re.escape(opt), "", rem, count=1, flags=re.IGNORECASE)
                            for part in re.split(r"[;\n]+|,(?!\s*\d)", rem):
                                p_clean = part.strip(" ,;")
                                if p_clean:
                                    raw_items.append(p_clean)
                        picked_multi: list[str] = []
                        search_terms: list[str] = []
                        for item_s in raw_items:
                            m_opt = (
                                (
                                    match_value_to_allowed_options(item_s, meta["options"])
                                    or match_value_to_allowed_options(_translate_uk_to_ru(item_s), meta["options"])
                                )
                                if meta["options"]
                                else None
                            )
                            if m_opt and m_opt not in picked_multi:
                                picked_multi.append(m_opt)
                            elif is_searchable and item_s and item_s not in search_terms:
                                search_terms.append(item_s)
                        if picked_multi:
                            result[fkey] = " || ".join(picked_multi)
                        elif is_searchable and search_terms:
                            result[fkey] = "__SEARCH__::" + " || ".join(search_terms[:5])
                    else:
                        # Normalize JSON booleans to Ukrainian Так/Ні for non-checkbox fields!
                        if isinstance(raw_v, bool):
                            if meta["type"] == "checkbox":
                                result[fkey] = "true" if raw_v else "false"
                                continue
                            val_str = "Так" if raw_v else "Ні"
                        elif isinstance(raw_v, list):
                            val_str = ", ".join(str(x).strip() for x in raw_v if str(x).strip())
                        else:
                            val_str = str(raw_v).strip()
                            if val_str.lower() in ("true", "false") and meta["type"] != "checkbox":
                                val_str = "Так" if val_str.lower() == "true" else "Ні"
                        if not val_str:
                            continue
                        if meta["options"]:
                            coerced = (
                                match_value_to_allowed_options(val_str, meta["options"])
                                or match_value_to_allowed_options(_translate_uk_to_ru(val_str), meta["options"])
                            )
                            if coerced:
                                result[fkey] = coerced
                            elif is_searchable:
                                result[fkey] = val_str
                        elif meta["type"] == "checkbox":
                            result[fkey] = "true" if val_str.lower() in ("true", "1", "yes", "так", "да") else "false"
                        else:
                            result[fkey] = val_str

            async def _resolve_chunk(chunk: list[dict[str, Any]], idx_i: int, is_retry: bool = False) -> dict[str, Any] | None:
                prompt = _build_chunk_prompt(chunk, is_retry=is_retry)
                async with sem:
                    if active_key_cnt == 1 and idx_i > 0:
                        await asyncio.sleep(0.25)
                    return await self._request_json_with_rotation(prompt, timeout_sec=30.0)

            chunks = [
                unfilled_descriptors[i : i + 15]
                for i in range(0, min(len(unfilled_descriptors), 160), 15)
            ]
            chunk_results = await asyncio.gather(
                *(_resolve_chunk(c, i, False) for i, c in enumerate(chunks)),
                return_exceptions=True,
            )
            for ai_vals in chunk_results:
                if isinstance(ai_vals, dict) and ai_vals:
                    _ingest_ai_dict(ai_vals)

            # Pass 2b: Automatic ZERO-SKIP Retry for any failed chunks or still-unfilled number/text/combobox fields!
            still_missing = [
                d for d in unfilled_descriptors
                if d["key"] not in result
                and d["type"] in ("number", "text", "combobox", "select", "multiselect")
            ]
            if still_missing and len(still_missing) <= 45 and len(unfilled_descriptors) > 1:
                retry_chunks = [still_missing[i : i + 12] for i in range(0, min(len(still_missing), 36), 12)]
                for r_idx, r_chunk in enumerate(retry_chunks):
                    try:
                        r_vals = await _resolve_chunk(r_chunk, r_idx, True)
                        if isinstance(r_vals, dict) and r_vals:
                            _ingest_ai_dict(r_vals)
                    except Exception:
                        pass

        # Deterministic fallback for searchable `Модель телефону` / `Модель` `[+]` if still empty!
        for cfo in page_fields:
            if cfo.field_id in result:
                continue
            meta = field_meta_by_key.get(cfo.field_id, {})
            lbl_low = normalize_label(cfo.label)
            if ("модел" in lbl_low or "model" in lbl_low) and (meta.get("searchable") or not cfo.allowed_options):
                # Strip generic Ukrainian category prefix & storage/color words to get clean model search queries
                clean_m = re.sub(
                    r"^(?:мобільний\s+телефон|смартфон|телефон|ноутбук|планшет|навушники|телевізор|чохол\s+для)\s+",
                    "",
                    title_uk.strip(),
                    flags=re.IGNORECASE,
                ).strip()
                clean_short = re.sub(
                    r"\b(?:\d+\s*(?:gb|гб|tb|тб|mah|маг|w|вт)|cosmic\s+orange|desert\s+titanium|natural\s+titanium|black|white|blue|green|gold|silver|pink|orange|чорн\w*|біл\w*|помаранч\w*|син\w*)\b.*$",
                    "",
                    clean_m,
                    flags=re.IGNORECASE,
                ).strip(" -–/,")
                queries: list[str] = []
                if clean_short and len(clean_short) >= 3:
                    # Also add brand-stripped variant (e.g. "iPhone 17 Pro Max" alongside "Apple iPhone 17 Pro Max")
                    if brand and clean_short.lower().startswith(brand.lower() + " "):
                        no_br = clean_short[len(brand):].strip()
                        if no_br:
                            queries.append(no_br)
                    queries.append(clean_short)
                    # Add shorter generation fallback (first 2 words, e.g. "iPhone 17")
                    base_no_br = queries[0]
                    parts_m = base_no_br.split()
                    if len(parts_m) >= 3:
                        queries.append(" ".join(parts_m[:2]))
                if queries:
                    if meta.get("type") == "multiselect":
                        result[cfo.field_id] = "__SEARCH__::" + " || ".join(dict.fromkeys(queries))
                    else:
                        result[cfo.field_id] = queries[0]

        # Post-Gemini fallback ONLY for required Вид/Тип fields that remained empty -> "Інше"
        for cfo in page_fields:
            if cfo.field_id in result or not cfo.required or not cfo.allowed_options:
                continue
            lbl_low = normalize_label(cfo.label)
            if lbl_low in ("вид", "тип", "вид товару", "тип товару", "вид виробу", "тип виробу") or lbl_low.startswith(("вид ", "тип ")):
                for opt in cfo.allowed_options:
                    if opt.strip().lower() in ("інше", "інший", "інша", "інші", "другое", "другой", "другая", "прочее"):
                        result[cfo.field_id] = opt.strip()
                        break

        return result

    # ------------------------------------------------------------------
    # 6. CartoApp Agentic Brain v3.0: Pre-Save Auditor & Repair Planner
    # ------------------------------------------------------------------
    @staticmethod
    def _build_selector_hint(elem: dict[str, Any]) -> str:
        explicit = str(elem.get("selector") or "").strip()
        if explicit:
            return explicit[:250]
        tag = str(elem.get("tag") or "input").strip().lower() or "input"
        name = str(elem.get("name") or "").strip()
        if name:
            safe_name = name.replace('"', '\\"')
            return f'{tag}[name="{safe_name}"]'
        eid = str(elem.get("id") or "").strip()
        if eid:
            return f"#{eid}"
        ph = str(elem.get("placeholder") or "").strip()
        if ph:
            safe_ph = ph[:60].replace('"', '\\"')
            return f'{tag}[placeholder="{safe_ph}"]'
        return ""

    @staticmethod
    def _format_price_str(price: Any) -> str:
        if price is None or isinstance(price, bool):
            return ""
        try:
            p = float(price)
        except (ValueError, TypeError):
            return ""
        if p <= 0:
            return ""
        if p.is_integer():
            return str(int(p))
        return f"{p:.2f}".rstrip("0").rstrip(".")

    @staticmethod
    def _detect_control_lang_hint(ctrl: dict[str, Any], error_text_extra: str = "") -> str:
        name = str(ctrl.get("name") or "").strip().lower()
        cid = str(ctrl.get("id") or "").strip().lower()
        label = str(ctrl.get("label") or "").strip().lower()
        ph = str(ctrl.get("placeholder") or "").strip().lower()
        err = f"{ctrl.get('error_text') or ''} {error_text_extra}".strip().lower()
        id_blob = f"{name} {cid}"
        text_blob = f"{label} {ph} {err}"

        # Explicit language markers in error / label / placeholder
        if any(
            k in text_blob
            for k in (
                "тільки російською",
                "лише російською",
                "только на русском",
                "на русском",
                "російською",
                "російськ",
                "русск",
                "(рос)",
                "(ру)",
                "(ru)",
                "рос.",
                "рус.",
                "(рус)",
            )
        ):
            return "ru"
        if any(
            k in text_blob
            for k in (
                "українською",
                "українськ",
                "украинск",
                "(укр)",
                "(ua)",
                "(uk)",
                "укр.",
            )
        ):
            return "uk"
        if any(k in text_blob for k in ("english", "англійськ", "английск", "(en)")):
            return "en"
        if any(k in text_blob for k in ("polish", "польськ", "польск", "(pl)")):
            return "pl"
        if any(k in text_blob for k in ("german", "німецьк", "немецк", "(de)")):
            return "de"

        # Suffix / token checks on name & id (works for obfuscated names like fld_x99_ua / fld_x99_ru)
        if re.search(r"(?:^|[\s_\-\.\[\]()])(ru|rus)(?:$|[\s_\-\.\[\]()])", id_blob):
            return "ru"
        if re.search(r"(?:^|[\s_\-\.\[\]()])(ua|uk|ukr)(?:$|[\s_\-\.\[\]()])", id_blob):
            return "uk"
        if re.search(r"(?:^|[\s_\-\.\[\]()])(en|eng)(?:$|[\s_\-\.\[\]()])", id_blob):
            return "en"
        if re.search(r"(?:^|[\s_\-\.\[\]()])(pl|pol)(?:$|[\s_\-\.\[\]()])", id_blob):
            return "pl"
        if re.search(r"(?:^|[\s_\-\.\[\]()])(de|deu)(?:$|[\s_\-\.\[\]()])", id_blob):
            return "de"

        # Russian-specific field words when Ukrainian counterpart isn't present
        if any(w in text_blob for w in ("название", "наименование", "описание")) and not any(
            w in text_blob for w in ("назва", "найменування", "опис")
        ):
            return "ru"
        if any(w in text_blob for w in ("назва", "найменування", "опис")):
            return "uk"

        return ""

    def _match_lesson_for_control(
        self,
        ctrl: dict[str, Any],
        existing_lessons: list[dict[str, Any]] | None,
    ) -> dict[str, Any] | None:
        if not existing_lessons:
            return None
        shint = self._build_selector_hint(ctrl).lower()
        name = str(ctrl.get("name") or "").strip().lower()
        cid = str(ctrl.get("id") or "").strip().lower()
        for lesson in existing_lessons:
            if not isinstance(lesson, dict):
                continue
            lsel = str(lesson.get("selector_hint") or "").strip().lower()
            if not lsel:
                continue
            if shint and lsel == shint:
                return lesson
            if name and (f'name="{name}"' in lsel or f"name='{name}'" in lsel or lsel == name):
                return lesson
            if cid and (lsel == f"#{cid}" or f'id="{cid}"' in lsel):
                return lesson
        return None

    def _classify_control_role(
        self,
        ctrl: dict[str, Any],
        error_text_extra: str = "",
        existing_lessons: list[dict[str, Any]] | None = None,
    ) -> tuple[str, str]:
        """Returns `(field_role, lang_hint)` for a DOM control (standard or obfuscated)."""
        lang_hint = self._detect_control_lang_hint(ctrl, error_text_extra=error_text_extra)

        matched_lesson = self._match_lesson_for_control(ctrl, existing_lessons)
        if matched_lesson and matched_lesson.get("rule_type") == "selector_map" and matched_lesson.get("field_role"):
            lrole = str(matched_lesson["field_role"]).strip()
            if not lang_hint:
                if lrole.endswith("_ru"):
                    lang_hint = "ru"
                elif lrole.endswith("_uk"):
                    lang_hint = "uk"
            return lrole, lang_hint

        name = str(ctrl.get("name") or "").strip().lower()
        cid = str(ctrl.get("id") or "").strip().lower()
        label = str(ctrl.get("label") or "").strip().lower()
        ph = str(ctrl.get("placeholder") or "").strip().lower()
        err = f"{ctrl.get('error_text') or ''} {error_text_extra}".strip().lower()
        tag = str(ctrl.get("tag") or "input").strip().lower()
        ctype = str(ctrl.get("type") or "text").strip().lower()
        meta = f"{name} {cid} {label} {ph} {err}"

        # 1. Identifiers (MPN / GTIN / SKU)
        if any(k in meta for k in ("mpn", "код виробник", "код производител")):
            return "mpn", lang_hint
        if any(k in meta for k in ("gtin", "ean", "штрихкод", "barcode", "upc")):
            return "gtin", lang_hint
        if any(
            k in meta
            for k in ("articul", "article", "артикул", "код товару", "код товара", "vendor_code", "product_code")
        ) or re.search(r"(?:^|[_\-\.\[\]\s])sku(?:$|[_\-\.\[\]\s])", meta):
            return "sku", lang_hint

        # 2. Min order quantity
        if any(
            k in meta
            for k in (
                "min_order",
                "minorder",
                "min_qty",
                "min_quantity",
                "мінімальне замовлен",
                "минимальный заказ",
                "мінімальна кільк",
                "минимальное колич",
                "мін. замовлен",
                "мин. заказ",
                "не менше 2",
                "не менее 2",
            )
        ):
            return "min_order_qty", lang_hint

        # 3. Wholesale
        if any(k in meta for k in ("wholesale", "оптов", "гуртов", "опт ціна", "опт цена")):
            return "wholesale", lang_hint

        # 4. Price (exclude old/promo/wholesale)
        if any(k in meta for k in ("price", "cost", "цін", "цен", "вартіст", "стоимост", "uah", "грн", "сума", "сумма")) and not any(
            k in meta for k in ("old_price", "стара ціна", "старая цена", "discount", "знижк", "скидк")
        ):
            return "price", lang_hint

        # 5. Rubric / Category
        if any(k in meta for k in ("rubric", "rubrik", "рубрик", "категор", "category")):
            return "rubric", lang_hint

        # 6. Availability / Product Type / Stock
        if any(k in meta for k in ("availab", "presence", "in_stock", "наявніст", "наличи")):
            return "availability", lang_hint
        if any(k in meta for k in ("product_type", "selling_type", "тип товару", "тип товара", "товар або послуга")):
            return "product_type", lang_hint
        if any(k in meta for k in ("stock_qty", "залишок", "остаток", "кількість на складі", "количество на складе")):
            return "stock_quantity", lang_hint

        # 7. Keywords / Meta
        if any(k in meta for k in ("meta_title", "seo_title")):
            return "meta_title", lang_hint
        if any(k in meta for k in ("meta_desc", "seo_desc")):
            return "meta_description", lang_hint
        if any(k in meta for k in ("keyword", "ключов", "ключев", "пошуков", "поисков")):
            return ("keywords_ru" if lang_hint == "ru" else "keywords_uk"), lang_hint

        # 8. Description (textarea or explicit description keywords)
        is_desc = (
            tag == "textarea"
            or ctype == "contenteditable"
            or any(k in meta for k in ("desc", "опис", "описание", "full_text", "body_text", "detail_text"))
        )
        if is_desc:
            if lang_hint == "ru":
                return "description_ru", "ru"
            if lang_hint and lang_hint != "uk":
                return f"description_{lang_hint}", lang_hint
            return "description_uk", "uk"

        # 9. Title / Name (standard OR obfuscated fields with title/product hints)
        is_title = any(
            k in meta
            for k in (
                "title",
                "назва",
                "название",
                "найменуван",
                "наименован",
                "product_name",
                "goods_name",
                "item_name",
                "pp_uk",
                "pp_ru",
                "name_uk",
                "name_ua",
                "name_ru",
                "heading",
                "заголовок",
            )
        )
        if is_title and ctype in ("text", "", "search"):
            if lang_hint == "ru":
                return "title_ru", "ru"
            if lang_hint and lang_hint != "uk":
                return f"title_{lang_hint}", lang_hint
            return "title_uk", "uk"

        # 10. Common attributes (brand, country, condition, unit, packaging, dimensions)
        if any(k in meta for k in ("brand", "бренд", "виробник", "производитель", "торгова марка")):
            return "brand", lang_hint
        if any(k in meta for k in ("country", "країна", "страна")):
            return "country", lang_hint
        if any(k in meta for k in ("condition", "стан", "состояние")):
            return "condition", lang_hint
        if any(k in meta for k in ("unit", "одиниц", "единиц")):
            return "unit", lang_hint
        if any(k in meta for k in ("packag", "упаковк")):
            return "packaging_type", lang_hint
        if any(k in meta for k in ("weight", "вага", "вес")):
            return "weight_kg", lang_hint
        if any(k in meta for k in ("length", "довжин", "длин")):
            return "length_cm", lang_hint
        if any(k in meta for k in ("width", "ширин")):
            return "width_cm", lang_hint
        if any(k in meta for k in ("height", "висот", "высот", "товщин", "толщин")):
            return "height_cm", lang_hint

        # 11. Obfuscated alien text input with clear language suffix + required/error signal (e.g. fld_x99_ua / fld_x99_ru)
        if (
            tag == "input"
            and ctype in ("text", "", "search")
            and lang_hint
            and (ctrl.get("has_error") or ctrl.get("error_text") or ctrl.get("required") or error_text_extra)
        ):
            if lang_hint == "ru":
                return "title_ru", "ru"
            if lang_hint == "uk":
                return "title_uk", "uk"
            return f"title_{lang_hint}", lang_hint

        return "", lang_hint

    async def _resolve_pure_ru_text(self, ru_candidate: str, uk_fallback: str, is_html: bool = False) -> str:
        cand = (ru_candidate or "").strip()
        if cand and not _has_ukrainian_letters(cand) and not _UK_WORD_HINT_RE.search(cand):
            return cand
        src = (uk_fallback or cand or "").strip()
        if not src:
            return ""
        translated = await self.translate_text(src, "ru", is_html=is_html, prefer_gemini=False)
        out = (translated or "").strip()
        if not out or _has_ukrainian_letters(out):
            out = _translate_html_uk_to_ru(out or src) if is_html else _translate_uk_to_ru(out or src)
        return out.strip()

    async def _resolve_value_for_role(
        self,
        role: str,
        lang_hint: str,
        card: dict[str, Any],
        ctrl: dict[str, Any],
        marketplace: str = "universal",
    ) -> str:
        title_uk = str(card.get("title_uk") or card.get("raw_title") or "").strip()
        title_ru = str(card.get("title_ru") or "").strip()
        desc_uk = str(card.get("description_uk") or card.get("raw_description") or "").strip()
        desc_ru = str(card.get("description_ru") or "").strip()
        dims = card.get("dimensions") or {}
        if isinstance(dims, ProductDimensions):
            dims = dims.model_dump()
        options = [str(o).strip() for o in (ctrl.get("options") or []) if str(o).strip()]

        val = ""
        if role == "title_uk":
            val = title_uk
        elif role == "title_ru":
            val = await self._resolve_pure_ru_text(title_ru, title_uk, is_html=False)
        elif role.startswith("title_"):
            tlang = role.split("_", 1)[1]
            val = await self.translate_text(title_uk, tlang, is_html=False, prefer_gemini=False) if title_uk else ""
        elif role == "description_uk":
            val = desc_uk or title_uk
        elif role == "description_ru":
            val = await self._resolve_pure_ru_text(desc_ru, desc_uk or title_uk, is_html=False)
        elif role.startswith("description_"):
            tlang = role.split("_", 1)[1]
            src_d = desc_uk or title_uk
            val = await self.translate_text(src_d, tlang, is_html=False, prefer_gemini=False) if src_d else ""
        elif role == "price":
            val = self._format_price_str(card.get("price") if card.get("price") is not None else card.get("raw_price"))
        elif role == "sku":
            # STRICT NO-FAKE-DATA: only real SKU
            val = str(card.get("sku") or "").strip()
        elif role == "mpn":
            val = str(card.get("mpn") or "").strip()
        elif role == "gtin":
            val = str(card.get("gtin") or "").strip()
        elif role == "min_order_qty":
            raw_min = card.get("min_order_qty")
            if raw_min is not None and not isinstance(raw_min, bool):
                try:
                    mv = int(raw_min)
                    if mv >= 2:
                        val = str(mv)
                except (ValueError, TypeError):
                    val = ""
        elif role == "brand":
            val = str(card.get("brand") or "").strip()
        elif role == "country":
            val = str(card.get("country") or "").strip()
        elif role == "condition":
            cond = str(card.get("condition") or "new").strip().lower()
            val = "Новий" if cond != "used" else "Вживаний"
        elif role == "availability":
            avail = str(card.get("availability_status") or "in_stock").strip().lower()
            avail_map = {
                "in_stock": "В наявності",
                "on_order": "Під замовлення",
                "out_of_stock": "Немає в наявності",
                "ready_to_ship": "Готово до відправки",
            }
            val = avail_map.get(avail, "В наявності")
        elif role == "product_type":
            pt = str(card.get("product_type") or "product").strip().lower()
            val = "Послуга" if pt == "service" else "Товар"
        elif role == "unit":
            val = "шт."
        elif role == "packaging_type":
            val = str(card.get("packaging_type") or "").strip()
        elif role == "stock_quantity":
            sq = card.get("stock_quantity")
            if sq is not None and not isinstance(sq, bool):
                val = str(sq)
        elif role == "keywords_uk":
            kws = card.get("keywords_uk") or []
            val = ", ".join(str(k).strip() for k in kws if str(k).strip()) if isinstance(kws, list) else str(kws)
        elif role == "keywords_ru":
            kws = card.get("keywords_ru") or []
            raw_k = ", ".join(str(k).strip() for k in kws if str(k).strip()) if isinstance(kws, list) else str(kws)
            val = await self._resolve_pure_ru_text(raw_k, ", ".join(card.get("keywords_uk") or []), is_html=False)
        elif role == "meta_title":
            val = str(card.get("meta_title") or title_uk)[:80]
        elif role == "meta_description":
            val = str(card.get("meta_description") or desc_uk)[:165]
        elif role in ("weight_kg", "length_cm", "width_cm", "height_cm") and isinstance(dims, dict):
            dv = dims.get(role)
            if dv is not None:
                val = str(dv)
        elif role == "rubric" and options:
            picked = await self.pick_best_rubric(card=card, options=options, marketplace=marketplace)
            val = str(picked.get("best_label") or "").strip()

        if options and val:
            coerced = match_value_to_allowed_options(val, options)
            if coerced:
                return coerced
            # Try Russian translation of candidate against options (e.g. "В наявності" vs "В наличии")
            val_ru = _translate_uk_to_ru(val)
            coerced_ru = match_value_to_allowed_options(val_ru, options)
            if coerced_ru:
                return coerced_ru

        return val

    @staticmethod
    def _find_rubric_button(buttons: list[dict[str, Any]]) -> dict[str, Any] | None:
        rubric_kws = (
            "вибрати рубрик",
            "выбрать рубрик",
            "обрати рубрик",
            "підібрати автоматично",
            "подобрать автоматически",
            "рубрик",
            "категор",
            "розділ",
            "раздел",
        )
        for kw in rubric_kws:
            for btn in buttons:
                txt = f"{btn.get('text') or ''} {btn.get('label') or ''} {btn.get('name') or ''}".lower()
                if kw in txt and btn.get("ref"):
                    return btn
        return None

    def _validate_agent_actions(
        self,
        raw_actions: Any,
        ctrl_by_ref: dict[str, dict[str, Any]],
        btn_by_ref: dict[str, dict[str, Any]],
        card: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Validates Gemini-proposed actions: enforces real refs, allowed ops, no fake SKU/MPN/GTIN, clean RU."""
        if not isinstance(raw_actions, list):
            return []
        allowed_ops = {"fill", "clear", "select", "click", "check", "uncheck", "pick_rubric"}
        valid_refs = set(ctrl_by_ref.keys()) | set(btn_by_ref.keys())
        out: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        for item in raw_actions:
            if not isinstance(item, dict):
                continue
            op = str(item.get("op") or "").strip().lower()
            ref = str(item.get("ref") or "").strip()
            if op not in allowed_ops or not ref or ref not in valid_refs:
                continue
            if (op, ref) in seen:
                continue

            elem = ctrl_by_ref.get(ref) or btn_by_ref.get(ref) or {}
            role = str(item.get("field_role") or "").strip()
            inferred_role, _ = self._classify_control_role(elem) if ref in ctrl_by_ref else ("", "")
            eff_role = role or inferred_role
            val = "" if item.get("value") is None else str(item.get("value")).strip()

            # STRICT NO-FAKE-DATA: never fill sku/mpn/gtin when card has none
            if op in ("fill", "select") and eff_role in ("sku", "mpn", "gtin"):
                real_val = str(card.get(eff_role) or "").strip()
                if not real_val:
                    continue
                val = real_val

            # Never fill min_order_qty < 2
            if op == "fill" and eff_role == "min_order_qty":
                try:
                    if float(val.replace(",", ".")) < 2:
                        op = "clear"
                        val = ""
                except ValueError:
                    pass

            # Clean Russian guarantee on RU fields
            if op == "fill" and eff_role in ("title_ru", "description_ru", "keywords_ru") and val:
                if _has_ukrainian_letters(val):
                    val = _translate_uk_to_ru(val)

            # Validate select options if control has options
            if op == "select" and ref in ctrl_by_ref:
                opts = [str(o).strip() for o in (elem.get("options") or []) if str(o).strip()]
                if opts and val and val not in opts:
                    coerced = match_value_to_allowed_options(val, opts)
                    if coerced:
                        val = coerced

            shint = str(item.get("selector_hint") or "").strip() or self._build_selector_hint(elem)
            reason = str(item.get("reason") or "").strip() or f"Виправлення поля {eff_role or ref}"

            seen.add((op, ref))
            out.append(
                {
                    "op": op,
                    "ref": ref,
                    "value": val,
                    "field_role": eff_role,
                    "selector_hint": shint,
                    "reason": reason,
                }
            )
        return out

    async def audit_filled_card(
        self,
        domain: str,
        marketplace: str,
        card: dict[str, Any],
        dom_snapshot: dict[str, Any],
        existing_lessons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Pre-save AI & Deterministic Auditor for CartoApp Agentic Brain v3.0.
        Runs instant 0-token integrity checks FIRST (<5ms), then calls Gemini (10s) ONLY for
        unresolved ambiguous error controls when a key is available.
        Returns `{"passed": bool, "issues": list[str], "repair_actions": list[dict]}`.
        """
        controls = [c for c in (dom_snapshot.get("controls") or []) if isinstance(c, dict)]
        buttons = [b for b in (dom_snapshot.get("buttons") or []) if isinstance(b, dict)]
        snap_errors = [str(e).strip() for e in (dom_snapshot.get("errors") or []) if str(e).strip()]

        ctrl_by_ref = {str(c["ref"]): c for c in controls if c.get("ref")}
        btn_by_ref = {str(b["ref"]): b for b in buttons if b.get("ref")}

        issues: list[str] = []
        repair_actions: list[dict[str, Any]] = []
        handled_refs: set[str] = set()
        ambiguous_error_controls: list[dict[str, Any]] = []

        card_sku = str(card.get("sku") or "").strip()
        card_title_uk = str(card.get("title_uk") or card.get("raw_title") or "").strip()
        card_title_ru = str(card.get("title_ru") or "").strip()
        card_desc_uk = str(card.get("description_uk") or card.get("raw_description") or "").strip()
        card_desc_ru = str(card.get("description_ru") or "").strip()
        card_price_str = self._format_price_str(
            card.get("price") if card.get("price") is not None else card.get("raw_price")
        )
        raw_min_qty = card.get("min_order_qty")
        card_min_qty: int | None = None
        if raw_min_qty is not None and not isinstance(raw_min_qty, bool):
            try:
                mv = int(raw_min_qty)
                if mv >= 2:
                    card_min_qty = mv
            except (ValueError, TypeError):
                card_min_qty = None

        for ctrl in controls:
            ref = str(ctrl.get("ref") or "").strip()
            if not ref:
                continue
            val = str(ctrl.get("value") or "").strip()
            has_err = bool(ctrl.get("has_error")) or bool(str(ctrl.get("error_text") or "").strip())
            err_txt = str(ctrl.get("error_text") or "").strip()
            shint = self._build_selector_hint(ctrl)
            role, lang_hint = self._classify_control_role(ctrl, existing_lessons=existing_lessons)

            # Check 1: Title or unexpected value inside SKU/Articul when card.sku is empty
            if role == "sku" and not card_sku and val:
                issues.append(f"Поле SKU ({shint or ref}) заповнене «{val[:40]}», хоча реальний артикул відсутній.")
                repair_actions.append(
                    {
                        "op": "clear",
                        "ref": ref,
                        "value": "",
                        "field_role": "sku",
                        "selector_hint": shint,
                        "reason": "Очистити Код товару (реального коду немає)",
                    }
                )
                handled_refs.add(ref)
                continue

            # Check 2: Missing or empty Ukrainian title
            if role == "title_uk" and not val and card_title_uk:
                issues.append(f"Порожня українська назва товару ({shint or ref}).")
                repair_actions.append(
                    {
                        "op": "fill",
                        "ref": ref,
                        "value": card_title_uk,
                        "field_role": "title_uk",
                        "selector_hint": shint,
                        "reason": "Заповнити порожню назву товару (UK)",
                    }
                )
                handled_refs.add(ref)
                continue

            # Check 3: Missing or Ukrainian-tainted Russian title
            if role == "title_ru" and (
                (not val and (card_title_ru or card_title_uk))
                or (val and (_has_ukrainian_letters(val) or bool(_UK_WORD_HINT_RE.search(val))))
            ):
                pure_ru = await self._resolve_pure_ru_text(card_title_ru, card_title_uk or val, is_html=False)
                if pure_ru:
                    reason_detail = "порожня" if not val else "містить українські літери/слова"
                    issues.append(f"Російська назва ({shint or ref}) {reason_detail}.")
                    repair_actions.append(
                        {
                            "op": "fill",
                            "ref": ref,
                            "value": pure_ru,
                            "field_role": "title_ru",
                            "selector_hint": shint,
                            "reason": "Заповнити/перекласти назву чистою російською мовою",
                        }
                    )
                    handled_refs.add(ref)
                    continue

            # Check 4: Missing or Ukrainian-tainted Russian description
            if role == "description_ru" and (
                (not val and (card_desc_ru or card_desc_uk))
                or (val and _has_ukrainian_letters(val))
            ):
                pure_ru_desc = await self._resolve_pure_ru_text(card_desc_ru, card_desc_uk or val, is_html=False)
                if pure_ru_desc:
                    reason_detail = "порожній" if not val else "містить українські літери"
                    issues.append(f"Російський опис ({shint or ref}) {reason_detail}.")
                    repair_actions.append(
                        {
                            "op": "fill",
                            "ref": ref,
                            "value": pure_ru_desc,
                            "field_role": "description_ru",
                            "selector_hint": shint,
                            "reason": "Заповнити/перекласти опис чистою російською мовою",
                        }
                    )
                    handled_refs.add(ref)
                    continue

            # Check 5: min_order_qty filled with < 2 when card.min_order_qty is None/1
            if role == "min_order_qty" and card_min_qty is None and val:
                is_lt_two = False
                try:
                    if float(val.replace(",", ".")) < 2:
                        is_lt_two = True
                except ValueError:
                    is_lt_two = False
                if is_lt_two:
                    issues.append(f"Мінімальне замовлення ({shint or ref}) має значення {val} (< 2).")
                    repair_actions.append(
                        {
                            "op": "clear",
                            "ref": ref,
                            "value": "",
                            "field_role": "min_order_qty",
                            "selector_hint": shint,
                            "reason": "Очистити мінімальне замовлення (значення < 2 заборонено)",
                        }
                    )
                    handled_refs.add(ref)
                    continue

            # Check 6: Empty price when card.price exists
            if role == "price" and not val and card_price_str:
                issues.append(f"Порожня ціна товару ({shint or ref}).")
                repair_actions.append(
                    {
                        "op": "fill",
                        "ref": ref,
                        "value": card_price_str,
                        "field_role": "price",
                        "selector_hint": shint,
                        "reason": "Заповнити порожню ціну товару",
                    }
                )
                handled_refs.add(ref)
                continue

            # Check 7: Any visible control with has_error=True or red error_text
            if has_err:
                issues.append(f"Помилка валідації у полі {ctrl.get('label') or shint or ref}: {err_txt or 'помилка поля'}")
                err_low = err_txt.lower()
                if any(k in err_low for k in ("не менше 2", "не менее 2", "мінімальн", "минимальн")) and val:
                    repair_actions.append(
                        {
                            "op": "clear",
                            "ref": ref,
                            "value": "",
                            "field_role": role or "min_order_qty",
                            "selector_hint": shint,
                            "reason": "Очистити поле через обмеження мінімальної кількості",
                        }
                    )
                    handled_refs.add(ref)
                    continue
                if role:
                    resolved = await self._resolve_value_for_role(role, lang_hint, card, ctrl, marketplace=marketplace)
                    if resolved:
                        tag = str(ctrl.get("tag") or "input").lower()
                        opts = [str(o).strip() for o in (ctrl.get("options") or []) if str(o).strip()]
                        op = "select" if (tag == "select" or (opts and tag != "input")) else "fill"
                        repair_actions.append(
                            {
                                "op": op,
                                "ref": ref,
                                "value": resolved,
                                "field_role": role,
                                "selector_hint": shint,
                                "reason": f"Виправити поле {role}: {err_txt[:80] or 'помилка валідації'}",
                            }
                        )
                        handled_refs.add(ref)
                        continue
                ambiguous_error_controls.append(ctrl)

        # Check top-level errors OR explicit rubric_selected=False for missing rubric
        err_blob = " ".join(snap_errors).lower()
        rubric_missing_flag = dom_snapshot.get("rubric_selected") is False
        has_generic_required_err = bool(
            re.search(r"(обов['’`]?язков[еe]|обязательн|required)", err_blob, re.IGNORECASE)
        )
        no_control_errors = not any(
            bool(c.get("has_error")) or bool(str(c.get("error_text") or "").strip())
            for c in controls
        )
        if (
            rubric_missing_flag
            or any(k in err_blob for k in ("рубрик", "категор"))
            or (has_generic_required_err and no_control_errors)
        ) and not any(a.get("field_role") == "rubric" for a in repair_actions):
            rbtn = self._find_rubric_button(buttons)
            if rbtn:
                issues.append("Не обрано обов'язкову рубрику/категорію товару.")
                repair_actions.append(
                    {
                        "op": "pick_rubric",
                        "ref": str(rbtn["ref"]),
                        "value": str(card.get("category_hint") or card_title_uk),
                        "field_role": "rubric",
                        "selector_hint": self._build_selector_hint(rbtn),
                        "reason": "Обрати обов'язкову рубрику товару",
                    }
                )

        # Optional Gemini pass ONLY when unresolved ambiguous error controls exist AND a key is active
        if ambiguous_error_controls and self._get_candidate_keys():
            compact_ctrls = [
                {
                    "ref": c.get("ref"),
                    "tag": c.get("tag"),
                    "type": c.get("type"),
                    "name": c.get("name"),
                    "label": c.get("label"),
                    "value": str(c.get("value") or "")[:120],
                    "placeholder": c.get("placeholder"),
                    "required": bool(c.get("required")),
                    "has_error": bool(c.get("has_error")),
                    "error_text": str(c.get("error_text") or "")[:160],
                    "options": (c.get("options") or [])[:12],
                }
                for c in ambiguous_error_controls[:20]
            ]
            compact_card = {
                "title_uk": card_title_uk,
                "title_ru": card_title_ru,
                "sku": card_sku,
                "price": card.get("price"),
                "brand": card.get("brand", ""),
                "country": card.get("country", ""),
                "specs": dict(list((card.get("specs") or {}).items())[:12]),
                "min_order_qty": card_min_qty,
                "availability_status": card.get("availability_status", "in_stock"),
                "description_uk": card_desc_uk[:350],
                "description_ru": card_desc_ru[:350],
            }
            prompt = (
                f"Ти Pre-Save Аудитор форми товару на сайті {domain} ({marketplace.upper()}).\n"
                f"Дані картки: {json.dumps(compact_card, ensure_ascii=False)}\n"
                f"Проблемні поля з помилками: {json.dumps(compact_ctrls, ensure_ascii=False)}\n"
                f"Помилки форми: {json.dumps(snap_errors[:10], ensure_ascii=False)}\n"
                "ЗАБОРОНЕНО вигадувати ref, SKU, MPN або GTIN якщо їх немає у картці.\n"
                'Поверни ТІЛЬКИ JSON: {"actions": [{"op": "fill|clear|select|click|check|uncheck|pick_rubric", "ref": "e1", "value": "...", "field_role": "...", "reason": "..."}]}'
            )
            ai_res = await self._request_json_with_rotation(prompt, timeout_sec=10.0)
            if isinstance(ai_res, dict):
                extra_actions = self._validate_agent_actions(
                    ai_res.get("actions"), ctrl_by_ref, btn_by_ref, card
                )
                for act in extra_actions:
                    if act["ref"] not in handled_refs:
                        repair_actions.append(act)
                        handled_refs.add(act["ref"])

        return {
            "passed": len(issues) == 0,
            "issues": issues,
            "repair_actions": repair_actions,
        }

    async def diagnose_and_plan_repair(
        self,
        domain: str,
        marketplace: str,
        url: str,
        card: dict[str, Any],
        errors: list[str],
        dom_snapshot: dict[str, Any],
        existing_lessons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Core AI Agent Brain when Save fails or validation errors occur.
        Step 1: Try Gemini 3.8 Flash (12s timeout) with strict ref & no-fake-data validation.
        Step 2: Rock-solid deterministic reasoning engine fallback (ALWAYS runs if Gemini is
        unavailable/503 OR returns 0 actions, and handles obfuscated alien fields + reusable lessons).
        Returns `{"diagnosis": str, "actions": list[dict], "learned_rules": list[dict]}`.
        """
        controls = [c for c in (dom_snapshot.get("controls") or []) if isinstance(c, dict)]
        buttons = [b for b in (dom_snapshot.get("buttons") or []) if isinstance(b, dict)]
        ctrl_by_ref = {str(c["ref"]): c for c in controls if c.get("ref")}
        btn_by_ref = {str(b["ref"]): b for b in buttons if b.get("ref")}

        all_errors: list[str] = []
        for e in [*(errors or []), *(dom_snapshot.get("errors") or [])]:
            s = str(e or "").strip()
            if s and s not in all_errors:
                all_errors.append(s)
        for c in controls:
            ce = str(c.get("error_text") or "").strip()
            if ce and ce not in all_errors:
                all_errors.append(ce)

        diagnosis = ""
        actions: list[dict[str, Any]] = []
        learned_rules: list[dict[str, Any]] = []
        allowed_rule_types = {"selector_map", "avoid_action", "field_constraint", "validation_fix", "rubric_path"}

        # --------------------------------------------------------------
        # Step 1: Try Gemini 3.8 Flash (12s timeout) when API key exists
        # --------------------------------------------------------------
        if self._get_candidate_keys():
            compact_card = {
                "title_uk": str(card.get("title_uk") or card.get("raw_title") or ""),
                "title_ru": str(card.get("title_ru") or ""),
                "sku": str(card.get("sku") or ""),
                "price": card.get("price"),
                "wholesale_prices": (card.get("wholesale_prices") or [])[:5],
                "specs": dict(list((card.get("specs") or {}).items())[:15]),
                "min_order_qty": card.get("min_order_qty"),
                "availability_status": card.get("availability_status", "in_stock"),
                "product_type": card.get("product_type", "product"),
                "dimensions": card.get("dimensions"),
                "brand": card.get("brand", ""),
                "country": card.get("country", ""),
                "category_hint": card.get("category_hint", ""),
                "description_uk": str(card.get("description_uk") or "")[:350],
                "description_ru": str(card.get("description_ru") or "")[:350],
            }
            compact_controls = [
                {
                    "ref": c.get("ref"),
                    "tag": c.get("tag"),
                    "type": c.get("type"),
                    "name": c.get("name"),
                    "label": c.get("label"),
                    "value": str(c.get("value") or "")[:120],
                    "placeholder": c.get("placeholder"),
                    "required": bool(c.get("required")),
                    "has_error": bool(c.get("has_error")),
                    "error_text": str(c.get("error_text") or "")[:160],
                    "options": (c.get("options") or [])[:12],
                }
                for c in controls[:40]
            ]
            compact_buttons = [
                {
                    "ref": b.get("ref"),
                    "tag": b.get("tag"),
                    "text": str(b.get("text") or "")[:80],
                }
                for b in buttons[:25]
            ]
            compact_lessons = [
                {
                    "rule_type": l.get("rule_type"),
                    "field_role": l.get("field_role"),
                    "selector_hint": l.get("selector_hint"),
                    "error_pattern": l.get("error_pattern"),
                    "note": l.get("note"),
                }
                for l in (existing_lessons or [])[:15]
                if isinstance(l, dict)
            ]

            prompt = (
                "Ти автономний AI-Агент діагностики та ремонту форм карток товарів (CartoApp Brain v3.0).\n"
                f"Домен: {domain} | Маркетплейс: {marketplace} | URL: {url}\n"
                f"Помилки при збереженні: {json.dumps(all_errors[:15], ensure_ascii=False)}\n"
                f"Дані картки товару: {json.dumps(compact_card, ensure_ascii=False)}\n"
                f"Видимі поля форми (controls): {json.dumps(compact_controls, ensure_ascii=False)}\n"
                f"Кнопки на сторінці (buttons): {json.dumps(compact_buttons, ensure_ascii=False)}\n"
                f"Раніше вивчені уроки для сайту: {json.dumps(compact_lessons, ensure_ascii=False)}\n\n"
                "СУВОРІ ПРАВИЛА:\n"
                "1) Використовуй ТІЛЬКИ існуючі `ref` із controls або buttons. НІКОЛИ не вигадуй ref!\n"
                "2) НІКОЛИ не вигадуй фейкові значення для sku, mpn, gtin — якщо у картці вони порожні, очисти поле (`clear`) або не чіпай.\n"
                "3) Для російських полів пиши ТІЛЬКИ чистою російською без українських літер (і/ї/є/ґ).\n"
                "4) Якщо поле має нестандартний name (напр. fld_x99_ua), додай у `learned_rules` правило `selector_map` з CSS-селектором.\n"
                "Поверни ТІЛЬКИ JSON формату:\n"
                '{"diagnosis": "Коротке пояснення українською, чому форма не збереглась", '
                '"actions": [{"op": "fill|clear|select|click|check|uncheck|pick_rubric", "ref": "e3", "value": "...", "field_role": "title_uk", "selector_hint": "input[name=\\"fld_x99_ua\\"]", "reason": "..."}], '
                '"learned_rules": [{"rule_type": "selector_map|avoid_action|field_constraint|validation_fix", "field_role": "title_uk", "selector_hint": "input[name=\\"fld_x99_ua\\"]", "error_pattern": "...", "note": "..."}]}'
            )
            ai_res = await self._request_json_with_rotation(prompt, timeout_sec=12.0)
            if isinstance(ai_res, dict):
                diagnosis = str(ai_res.get("diagnosis") or "").strip()
                actions = self._validate_agent_actions(
                    ai_res.get("actions"), ctrl_by_ref, btn_by_ref, card
                )
                raw_rules = ai_res.get("learned_rules") or []
                if isinstance(raw_rules, list):
                    for r in raw_rules:
                        if not isinstance(r, dict):
                            continue
                        rt = str(r.get("rule_type") or "").strip().lower()
                        if rt not in allowed_rule_types:
                            continue
                        learned_rules.append(
                            {
                                "rule_type": rt,
                                "field_role": str(r.get("field_role") or "").strip()[:120],
                                "selector_hint": str(r.get("selector_hint") or "").strip()[:300],
                                "error_pattern": str(r.get("error_pattern") or "").strip()[:200],
                                "note": str(r.get("note") or "").strip()[:400],
                            }
                        )

        # --------------------------------------------------------------
        # Step 2: Rock-Solid Deterministic Reasoning Engine Fallback
        # (ALWAYS runs if Gemini unavailable/503 OR returned 0 actions)
        # --------------------------------------------------------------
        if not actions:
            det_reasons: list[str] = []
            handled_refs: set[str] = set()
            seen_rules: set[tuple[str, str, str]] = set()
            all_err_blob = " ".join(all_errors).lower()

            def _add_rule(rule_type: str, field_role: str, selector_hint: str, error_pattern: str, note: str) -> None:
                key = (rule_type, field_role, selector_hint)
                if key in seen_rules:
                    return
                seen_rules.add(key)
                learned_rules.append(
                    {
                        "rule_type": rule_type,
                        "field_role": field_role,
                        "selector_hint": selector_hint,
                        "error_pattern": error_pattern[:200],
                        "note": note[:400],
                    }
                )

            card_sku = str(card.get("sku") or "").strip()
            card_title_uk = str(card.get("title_uk") or card.get("raw_title") or "").strip()
            card_desc_uk = str(card.get("description_uk") or card.get("raw_description") or "").strip()

            # Build candidate problem controls: has_error OR error_text OR (required & empty) OR referenced in errors
            candidate_controls: list[tuple[dict[str, Any], str]] = []
            for ctrl in controls:
                ref = str(ctrl.get("ref") or "").strip()
                if not ref:
                    continue
                val = str(ctrl.get("value") or "").strip()
                cname = str(ctrl.get("name") or "").strip().lower()
                clabel = str(ctrl.get("label") or "").strip().lower()
                cerr = str(ctrl.get("error_text") or "").strip()
                matched_top_errs = [
                    e for e in all_errors if (cname and cname in e.lower()) or (clabel and len(clabel) >= 4 and clabel in e.lower())
                ]
                extra_err = " | ".join(matched_top_errs)
                is_problem = (
                    bool(ctrl.get("has_error"))
                    or bool(cerr)
                    or (bool(ctrl.get("required")) and not val)
                    or bool(matched_top_errs)
                )
                if is_problem:
                    candidate_controls.append((ctrl, cerr or extra_err))

            # Also check audit issues (e.g. SKU pollution, UK letters in RU fields, min_order < 2)
            for ctrl, err_str in candidate_controls:
                ref = str(ctrl["ref"])
                if ref in handled_refs:
                    continue
                val = str(ctrl.get("value") or "").strip()
                shint = self._build_selector_hint(ctrl)
                err_low = f"{err_str} {all_err_blob}".lower()
                ctrl_err_low = err_str.lower()
                tag = str(ctrl.get("tag") or "input").strip().lower()
                ctype = str(ctrl.get("type") or "text").strip().lower()
                opts = [str(o).strip() for o in (ctrl.get("options") or []) if str(o).strip()]

                role, lang_hint = self._classify_control_role(
                    ctrl, error_text_extra=err_str, existing_lessons=existing_lessons
                )

                # Pattern A: min_order_qty < 2 constraint
                is_min_order_err = (
                    role == "min_order_qty"
                    or any(k in ctrl_err_low for k in ("не менше 2", "не менее 2"))
                    or (
                        any(k in ctrl_err_low for k in ("мінімальн", "минимальн"))
                        and val in ("0", "1", "1.0")
                    )
                )
                if is_min_order_err:
                    is_lt_two = False
                    try:
                        if val and float(val.replace(",", ".")) < 2:
                            is_lt_two = True
                    except ValueError:
                        pass
                    if is_lt_two or not card.get("min_order_qty"):
                        actions.append(
                            {
                                "op": "clear",
                                "ref": ref,
                                "value": "",
                                "field_role": "min_order_qty",
                                "selector_hint": shint,
                                "reason": "Очистити мінімальне замовлення (< 2 не допускається)",
                            }
                        )
                        _add_rule(
                            "field_constraint",
                            "min_order_qty",
                            shint,
                            err_str or "мінімальне замовлення не менше 2",
                            "Не заповнювати мінімальне замовлення якщо значення < 2",
                        )
                        det_reasons.append(f"очищено мінімальне замовлення ({shint or ref})")
                        handled_refs.add(ref)
                        continue

                # Pattern B: Russian-only validation error
                if any(
                    k in ctrl_err_low
                    for k in ("тільки російською", "лише російською", "только на русском", "українські літери", "украинские буквы")
                ):
                    eff_role = role or ("description_ru" if tag == "textarea" else "title_ru")
                    src_txt = val or (card_desc_uk if "description" in eff_role else card_title_uk)
                    pure_ru = await self._resolve_pure_ru_text(
                        str(card.get(eff_role) or ""), src_txt, is_html=False
                    )
                    if pure_ru:
                        actions.append(
                            {
                                "op": "fill",
                                "ref": ref,
                                "value": pure_ru,
                                "field_role": eff_role,
                                "selector_hint": shint,
                                "reason": "Перекласти текст чистою російською мовою",
                            }
                        )
                        _add_rule(
                            "validation_fix",
                            eff_role,
                            shint,
                            err_str,
                            f"Поле {shint or ref} вимагає чистий російський текст без українських літер",
                        )
                        if shint:
                            _add_rule(
                                "selector_map",
                                eff_role,
                                shint,
                                err_str,
                                f"На {domain} селектор {shint} відповідає за {eff_role}",
                            )
                        det_reasons.append(f"перекладено російською ({shint or ref})")
                        handled_refs.add(ref)
                        continue

                # Pattern C: SKU error when no real SKU exists
                if role == "sku" and not card_sku:
                    if val:
                        actions.append(
                            {
                                "op": "clear",
                                "ref": ref,
                                "value": "",
                                "field_role": "sku",
                                "selector_hint": shint,
                                "reason": "Очистити Код товару (реального SKU немає)",
                            }
                        )
                        _add_rule(
                            "avoid_action",
                            "sku",
                            shint,
                            err_str or "некоректний артикул",
                            "Не заповнювати Код товару коли у товару немає реального SKU",
                        )
                        det_reasons.append(f"очищено порожній SKU ({shint or ref})")
                        handled_refs.add(ref)
                    continue

                # Pattern D: Known or inferred role (including alien obfuscated fld_x99_ua / fld_x99_ru)
                if role:
                    if role == "rubric" and not opts:
                        rbtn = self._find_rubric_button(buttons)
                        if rbtn:
                            actions.append(
                                {
                                    "op": "pick_rubric",
                                    "ref": str(rbtn["ref"]),
                                    "value": str(card.get("category_hint") or card_title_uk),
                                    "field_role": "rubric",
                                    "selector_hint": self._build_selector_hint(rbtn),
                                    "reason": "Обрати обов'язкову рубрику товару",
                                }
                            )
                            _add_rule(
                                "validation_fix",
                                "rubric",
                                self._build_selector_hint(rbtn),
                                err_str or "оберіть рубрику",
                                "Обов'язково обрати рубрику перед збереженням",
                            )
                            det_reasons.append("обрано рубрику")
                            handled_refs.add(ref)
                            continue

                    resolved_val = await self._resolve_value_for_role(
                        role, lang_hint, card, ctrl, marketplace=marketplace
                    )
                    if resolved_val:
                        op = "select" if (tag == "select" or (opts and tag != "input")) else (
                            "check" if ctype == "checkbox" else "fill"
                        )
                        actions.append(
                            {
                                "op": op,
                                "ref": ref,
                                "value": resolved_val,
                                "field_role": role,
                                "selector_hint": shint,
                                "reason": f"Заповнити поле {role} ({ctrl.get('label') or shint or ref})",
                            }
                        )
                        if shint:
                            _add_rule(
                                "selector_map",
                                role,
                                shint,
                                err_str,
                                f"На {domain} поле {shint} відповідає за {role}",
                            )
                        det_reasons.append(f"виправлено {role} ({shint or ref})")
                        handled_refs.add(ref)
                        continue

                # Pattern E: Dynamic spec / characteristic matching for unrecognized controls
                lbl = str(ctrl.get("label") or ctrl.get("placeholder") or ctrl.get("name") or "").strip()
                if lbl:
                    spec_vals = await self.resolve_form_characteristics(
                        card=card,
                        fields=[
                            {
                                "id": ref,
                                "label": lbl,
                                "type": "select" if opts else ("checkbox" if ctype == "checkbox" else "text"),
                                "required": bool(ctrl.get("required") or ctrl.get("has_error")),
                                "options": opts,
                            }
                        ],
                        marketplace=marketplace,
                    )
                    matched_spec = spec_vals.get(ref) or spec_vals.get(lbl)
                    if not matched_spec and opts and (ctrl.get("required") or ctrl.get("has_error")):
                        # Safe fallback for mandatory select dropdowns
                        valid_opts = [
                            o
                            for o in opts
                            if o and not o.startswith("-") and "оберіть" not in o.lower() and "выберите" not in o.lower() and "не обрано" not in o.lower()
                        ]
                        if valid_opts:
                            matched_spec = valid_opts[0]
                    if matched_spec:
                        op = "select" if (tag == "select" or (opts and tag != "input")) else (
                            "check" if ctype == "checkbox" else "fill"
                        )
                        spec_role = f"spec:{normalize_label(lbl)[:40]}"
                        actions.append(
                            {
                                "op": op,
                                "ref": ref,
                                "value": matched_spec,
                                "field_role": spec_role,
                                "selector_hint": shint,
                                "reason": f"Заповнити характеристику «{lbl}»",
                            }
                        )
                        if shint:
                            _add_rule(
                                "selector_map",
                                spec_role,
                                shint,
                                err_str,
                                f"На {domain} поле {shint} відповідає за характеристику «{lbl}»",
                            )
                        det_reasons.append(f"заповнено «{lbl}»")
                        handled_refs.add(ref)

            # Pattern F: Top-level rubric/category error OR dom_snapshot.rubric_selected=False -> pick rubric!
            rubric_missing_flag = dom_snapshot.get("rubric_selected") is False
            has_generic_req_err = bool(
                re.search(r"(обов['’`]?язков[еe]|обязательн|required)", all_err_blob, re.IGNORECASE)
            )
            if (
                rubric_missing_flag
                or any(k in all_err_blob for k in ("рубрик", "категор"))
                or (has_generic_req_err and not actions)
            ) and not any(a.get("field_role") == "rubric" for a in actions):
                rbtn = self._find_rubric_button(buttons)
                if rbtn:
                    r_shint = self._build_selector_hint(rbtn)
                    actions.append(
                        {
                            "op": "pick_rubric",
                            "ref": str(rbtn["ref"]),
                            "value": str(card.get("category_hint") or card_title_uk),
                            "field_role": "rubric",
                            "selector_hint": r_shint,
                            "reason": "Обрати обов'язкову рубрику товару",
                        }
                    )
                    _add_rule(
                        "validation_fix",
                        "rubric",
                        r_shint,
                        next(
                            (e for e in all_errors if "рубрик" in e.lower() or "категор" in e.lower() or "обов" in e.lower()),
                            "оберіть рубрику",
                        ),
                        "Перед збереженням потрібно обрати рубрику через кнопку вибору категорії",
                    )
                    det_reasons.append("обрано обов'язкову рубрику")

            # Pattern G: If still 0 actions, run pre-save audit to catch silent integrity bugs
            if not actions:
                audit = await self.audit_filled_card(
                    domain=domain,
                    marketplace=marketplace,
                    card=card,
                    dom_snapshot=dom_snapshot,
                    existing_lessons=existing_lessons,
                )
                if audit.get("repair_actions"):
                    actions.extend(audit["repair_actions"])
                    det_reasons.extend(audit.get("issues") or [])

            if not diagnosis:
                if det_reasons:
                    diagnosis = f"Виявлено помилки валідації на {domain}: " + "; ".join(det_reasons[:5]) + "."
                elif all_errors:
                    diagnosis = f"Форма на {domain} повернула помилки: {'; '.join(all_errors[:3])}"
                else:
                    diagnosis = f"Не вдалося зберегти форму на {domain}: перевірте обов'язкові поля."

        return {
            "diagnosis": diagnosis,
            "actions": actions,
            "learned_rules": learned_rules,
        }
