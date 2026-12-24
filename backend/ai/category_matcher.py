"""
DWS Cards — "Category Eyes" Zero-Token Category Hinting & Spec Matcher.
Matches product specifications to real DOM fields (<select>, combobox, <input>)
across Rozetka, Prom.ua, OLX, and Хорошоп using Ukrainian/Russian synonym groups,
unit normalization (20000 мАг <-> 20000 mAh), and RapidFuzz matching at 0 AI tokens.
"""
from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz, process

from ..models import CategoryFieldOption

# ---------------------------------------------------------------------------
# 1. Built-in Ukrainian Marketplace Category Hints & Mandatory Templates
# ---------------------------------------------------------------------------
CATEGORY_HINTS_DB: dict[str, dict[str, Any]] = {
    "audio_headphones": {
        "triggers": [
            "навушник", "наушник", "гарнітур", "гарнитур", "airpods", "earbuds",
            "tws", "headphone", "headset", "вкладиш", "вакуумні",
        ],
        "paths": {
            "rozetka": "Навушники та гарнітури",
            "prom": "Електроніка > Аудіотехніка > Навушники та гарнітури",
            "olx": "Електроніка / Аудіотехніка / Навушники",
            "horoshop": "Аудіо та навушники",
            "universal": "Навушники та гарнітури",
        },
        "category_ids": {
            "rozetka": "audio_headphones",
            "prom": "Навушники та гарнітури",
            "olx": "Електроніка / Аудіотехніка / Навушники",
            "horoshop": "Аудіо та навушники",
        },
        "mandatory_specs": [
            "Тип навушників",
            "Тип підключення",
            "Мікрофон",
            "Колір",
            "Країна-виробник",
            "Гарантія",
        ],
    },
    "powerbanks": {
        "triggers": [
            "павербанк", "повербанк", "power bank", "powerbank", "зовнішній акумулятор",
            "мобільна батарея", "універсальна мобільна батарея", "умб", "зарядна станція",
        ],
        "paths": {
            "rozetka": "Універсальні мобільні батареї (Powerbank)",
            "prom": "Електроніка > Аксесуари > Повербанки та зарядні станції",
            "olx": "Електроніка / Аксесуари для телефонів",
            "horoshop": "Мобільні аксесуари та павербанки",
            "universal": "Універсальні мобільні батареї (Powerbank)",
        },
        "category_ids": {
            "rozetka": "powerbanks",
            "prom": "Повербанки та зарядні станції",
            "olx": "Електроніка / Аксесуари для телефонів",
            "horoshop": "Мобільні аксесуари та павербанки",
        },
        "mandatory_specs": [
            "Ємність батареї",
            "Вихідний струм",
            "Потужність",
            "Інтерфейс підключення",
            "Колір",
            "Країна-виробник",
            "Гарантія",
        ],
    },
    "chargers_cables": {
        "triggers": [
            "зарядний пристрій", "зарядка", "мережевий адаптер", "кабель", "шнур",
            "перехідник", "хаб", "type-c", "lightning", "micro-usb", "magsafe",
        ],
        "paths": {
            "rozetka": "Зарядні пристрої та кабелі",
            "prom": "Електроніка > Аксесуари > Зарядні пристрої та кабелі",
            "olx": "Електроніка / Аксесуари для телефонів",
            "horoshop": "Мобільні аксесуари та павербанки",
            "universal": "Зарядні пристрої та кабелі",
        },
        "category_ids": {
            "rozetka": "chargers_cables",
            "prom": "Зарядні пристрої та кабелі",
            "olx": "Електроніка / Аксесуари для телефонів",
            "horoshop": "Мобільні аксесуари та павербанки",
        },
        "mandatory_specs": [
            "Інтерфейс підключення",
            "Потужність",
            "Вихідний струм",
            "Колір",
            "Країна-виробник",
            "Гарантія",
        ],
    },
    "smartphones_gadgets": {
        "triggers": [
            "смартфон", "телефон", "iphone", "смарт-годинник", "фітнес-браслет",
            "планшет", "чохол", "захисне скло",
        ],
        "paths": {
            "rozetka": "Смартфони, ТВ і електроніка",
            "prom": "Електроніка > Мобільні телефони та аксесуари",
            "olx": "Електроніка / Телефони та аксесуари",
            "horoshop": "Смартфони та гаджети",
            "universal": "Смартфони та аксесуари",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Зарядні пристрої та кабелі",
            "olx": "Електроніка / Аксесуари для телефонів",
            "horoshop": "Мобільні аксесуари та павербанки",
        },
        "mandatory_specs": ["Бренд", "Колір", "Стан", "Країна-виробник", "Гарантія"],
    },
    "home_kitchen": {
        "triggers": [
            "чайник", "блендер", "міксер", "пилосос", "зволожувач", "лампа", "світильник",
            "ліхтар", "посуд", "сковород", "каструл", "термос", "термочашка", "праска",
            "фен", "обігрівач", "кавоварка", "мультиварка", "аерогриль",
        ],
        "paths": {
            "rozetka": "Техніка для дому та кухні",
            "prom": "Дім і сад > Товари для дому",
            "olx": "Дім і сад",
            "horoshop": "Товари для дому",
            "universal": "Дім, кухня та освітлення",
        },
        "category_ids": {
            "rozetka": "home_appliances",
            "prom": "Товари для дому",
            "olx": "Дім і сад",
            "horoshop": "Товари для дому",
        },
        "mandatory_specs": ["Матеріал", "Потужність", "Колір", "Країна-виробник", "Гарантія"],
    },
    "tools_garden": {
        "triggers": [
            "шуруповерт", "дриль", "перфоратор", "болгарка", "інструмент", "набір ключів",
            "викрутк", "паяльник", "мультиметр", "пила", "шліфмашин",
        ],
        "paths": {
            "rozetka": "Інструменти та автотовари",
            "prom": "Інструменти та обладнання",
            "olx": "Дім і сад",
            "horoshop": "Товари для дому",
            "universal": "Інструменти та обладнання",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Товари для дому",
            "olx": "Дім і сад",
            "horoshop": "Товари для дому",
        },
        "mandatory_specs": ["Потужність", "Живлення", "Країна-виробник", "Гарантія"],
    },
    "clothing_footwear": {
        "triggers": [
            "футболка", "худі", "світшот", "куртка", "штани", "джинси", "сукня",
            "костюм", "кросівки", "черевики", "кеди", "шапка", "рюкзак", "сумка",
        ],
        "paths": {
            "rozetka": "Одяг, взуття та прикраси",
            "prom": "Одяг, взуття, аксесуари",
            "olx": "Мода і стиль",
            "horoshop": "Одяг та аксесуари",
            "universal": "Одяг, взуття та аксесуари",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Одяг та взуття",
            "olx": "Мода і стиль",
            "horoshop": "Одяг та аксесуари",
        },
        "mandatory_specs": ["Розмір", "Колір", "Матеріал", "Стать", "Сезон", "Країна-виробник"],
    },
    "auto_goods": {
        "triggers": [
            "автомобільн", "автотримач", "відеореєстратор", "автокомпресор",
            "автопилосос", "пуско-зарядн", "fm-модулятор", "автохімія", "килимки в авто",
        ],
        "paths": {
            "rozetka": "Автотовари",
            "prom": "Авто-, мото",
            "olx": "Автозапчастини та аксесуари",
            "horoshop": "Каталог товарів",
            "universal": "Автотовари",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Автотовари",
            "olx": "Автозапчастини та аксесуари",
            "horoshop": "Каталог товарів",
        },
        "mandatory_specs": ["Бренд", "Колір", "Країна-виробник", "Гарантія"],
    },
    "beauty_health": {
        "triggers": [
            "тример", "електробритва", "машинка для стрижки", "масажер", "епілятор",
            "зубна щітка", "іригатор", "крем", "шампунь", "сироватка", "парфум",
        ],
        "paths": {
            "rozetka": "Краса та здоров'я",
            "prom": "Краса та здоров'я",
            "olx": "Мода і стиль",
            "horoshop": "Каталог товарів",
            "universal": "Краса та здоров'я",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Краса та здоров'я",
            "olx": "Мода і стиль",
            "horoshop": "Каталог товарів",
        },
        "mandatory_specs": ["Бренд", "Призначення", "Країна-виробник", "Гарантія"],
    },
    "puzzles_toys": {
        "triggers": [
            "кубик рубік", "кубик рубик", "головоломк", "спілкуб", "спидкуб", "gan 356",
            "конструктор", "іграшк", "игрушк", "настільна гра", "настольная игра", "пазл",
        ],
        "paths": {
            "rozetka": "Дитячий світ / Іграшки / Головоломки",
            "prom": "Іграшки / Головоломки",
            "zakupka": "Дитячий світ / Іграшки / Головоломки",
            "olx": "Дитячий світ / Іграшки",
            "horoshop": "Каталог товарів",
            "universal": "Іграшки / Головоломки",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Головоломки",
            "olx": "Іграшки",
            "horoshop": "Каталог товарів",
        },
        "mandatory_specs": ["Бренд", "Матеріал", "Вікова група", "Країна-виробник"],
    },
    "pc_peripherals": {
        "triggers": [
            "мишка", "мышка", "миша комп", "клавіатур", "клавиатур", "геймпад", "джойстик",
            "килимок для миш", "коврик для мыш", "веб-камера", "вебкамера",
        ],
        "paths": {
            "rozetka": "Комп'ютери та ноутбуки / Комп'ютерна периферія / Миші",
            "prom": "Комп'ютерна периферія / Миші та клавіатури",
            "zakupka": "Комп'ютери та комплектуючі / Миші та клавіатури",
            "olx": "Електроніка / Комп'ютери та комплектуючі",
            "horoshop": "Каталог товарів",
            "universal": "Комп'ютерна периферія",
        },
        "category_ids": {
            "rozetka": "general_goods",
            "prom": "Комп'ютерна периферія",
            "olx": "Комп'ютери та комплектуючі",
            "horoshop": "Каталог товарів",
        },
        "mandatory_specs": ["Бренд", "Тип підключення", "Колір", "Країна-виробник", "Гарантія"],
    },
}


def detect_category_hint(
    title: str,
    raw_category: str = "",
    marketplace: str = "prom",
) -> dict[str, Any]:
    """Detects marketplace category path, category_id, and mandatory parameter templates."""
    haystack = f"{title} {raw_category}".lower()
    mp = (marketplace or "universal").lower()

    best_key = ""
    best_hits = 0
    for cat_key, info in CATEGORY_HINTS_DB.items():
        hits = sum(1 for trig in info["triggers"] if trig in haystack)
        if hits > best_hits:
            best_hits = hits
            best_key = cat_key

    if best_key:
        entry = CATEGORY_HINTS_DB[best_key]
        paths = entry["paths"]
        cat_ids = entry.get("category_ids", {})
        return {
            "category_key": best_key,
            "category_hint": paths.get(mp) or paths.get("universal", ""),
            "category_id": cat_ids.get(mp, ""),
            "mandatory_specs": list(entry.get("mandatory_specs", [])),
        }

    fallback_paths = {
        "rozetka": "Товари загального призначення",
        "prom": "Інші товари",
        "olx": "Інше",
        "horoshop": "Каталог товарів",
        "universal": raw_category.strip() or "Товари загального призначення",
    }
    fallback_ids = {
        "rozetka": "general_goods",
        "prom": "Універсальна категорія",
        "olx": "Інше",
        "horoshop": "Каталог товарів",
    }
    return {
        "category_key": "general_goods",
        "category_hint": raw_category.strip() or fallback_paths.get(mp, "Товари загального призначення"),
        "category_id": fallback_ids.get(mp, ""),
        "mandatory_specs": ["Бренд", "Колір", "Країна-виробник", "Гарантія"],
    }


# ---------------------------------------------------------------------------
# 2. Ukrainian / Russian / English Spec Label Synonym Groups
# ---------------------------------------------------------------------------
SYNONYM_GROUPS: dict[str, tuple[str, ...]] = {
    "color": (
        "колір", "цвет", "відтінок", "оттенок", "кольорова гама", "забарвлення",
        "расцветка", "color", "colour",
    ),
    "brand": (
        "бренд", "виробник", "марка", "торгова марка", "марка / бренд", "бренд / виробник",
        "производитель", "торговая марка", "brand", "manufacturer", "тм",
    ),
    "country": (
        "країна-виробник", "країна виробник", "країна виробництва", "країна-виробник товару",
        "країна походження", "страна производитель",
        "страна-производитель", "страна производства", "country",
    ),
    "brand_country": (
        "країна реєстрації бренду", "страна регистрации бренда",
    ),
    "connection_type": (
        "тип підключення", "інтерфейс підключення", "спосіб підключення", "підключення",
        "інтерфейс", "роз'єм", "роз'єми", "вхідні інтерфейси", "вихідні інтерфейси",
        "тип подключения", "интерфейс подключения", "способ подключения", "интерфейс", "разъем",
    ),
    "battery_capacity": (
        "ємність акумулятора", "ємність батареї", "ємність", "ємність, маг", "ємність умб",
        "емкость аккумулятора", "емкость батареи", "емкость", "об'єм акумулятора",
        "battery capacity",
    ),
    "headphone_type": (
        "тип навушників", "конструкція навушників", "вид навушників", "форм-фактор навушників",
        "тип конструкції", "тип наушников", "конструкция наушников", "вид наушников",
    ),
    "microphone": (
        "мікрофон", "наявність мікрофона", "вбудований мікрофон", "конструкція мікрофона",
        "микрофон", "наличие микрофона",
    ),
    "warranty": (
        "гарантія", "гарантійний термін", "термін гарантії", "гарантія, міс",
        "гарантия", "гарантийный срок", "warranty",
    ),
    "output_current": (
        "вихідний струм", "сила струму", "максимальний вихідний струм", "струм заряду",
        "вихідна сила струму", "выходной ток", "сила тока", "ток заряда",
    ),
    "power": (
        "потужність", "максимальна потужність", "вихідна потужність", "споживана потужність",
        "потужність зарядки", "мощность", "выходная мощность", "потребляемая мощность",
    ),
    "voltage": (
        "напруга", "вихідна напруга", "вхідна напруга", "живлення", "напруга живлення",
        "напряжение", "выходное напряжение", "питание",
    ),
    "material": (
        "матеріал", "матеріал корпусу", "матеріал виготовлення", "матеріал амбушур",
        "матеріал верху", "склад", "материал", "материал корпуса", "состав",
    ),
    "condition": (
        "стан", "стан товару", "состояние", "состояние товара", "condition",
    ),
    "weight": (
        "вага", "маса", "вага товару", "вес", "масса", "weight",
    ),
    "dimensions": (
        "розмір", "розміри", "габарити", "габаритні розміри", "размер", "размеры", "габариты",
    ),
    "cable_length": (
        "довжина кабелю", "довжина шнура", "довжина дроту", "довжина",
        "длина кабеля", "длина шнура", "длина провода", "длина",
    ),
    "protection": (
        "ступінь захисту", "вологозахист", "клас захисту", "стандарт захисту", "пиловологозахист",
        "влагозащита", "степень защиты", "класс защиты",
    ),
    "bluetooth_version": (
        "версія bluetooth", "стандарт bluetooth", "bluetooth", "версия bluetooth",
    ),
    "working_time": (
        "час роботи", "час автономної роботи", "автономність", "время работы",
        "время автономной работы",
    ),
    "fast_charging": (
        "швидка зарядка", "підтримка швидкої зарядки", "технологія швидкої зарядки",
        "особливості зарядки", "быстрая зарядка",
    ),
    "unit": (
        "одиниця виміру", "одиниці виміру", "единица измерения",
    ),
    "gender": (
        "стать", "для кого", "категорія статі", "пол",
    ),
    "season": (
        "сезон", "сезонність", "сезонность",
    ),
    "purpose": (
        "призначення", "сумісність", "особливості", "назначение", "совместимость",
    ),
}

# Build fast lookup map from normalized phrase -> canonical group name
_LABEL_TO_GROUP: dict[str, str] = {}
for _grp, _variants in SYNONYM_GROUPS.items():
    for _v in _variants:
        _LABEL_TO_GROUP[_v] = _grp


# Value-level RU/EN -> UK translation & semantic equivalents for option matching
_VALUE_EQUIVALENT_SETS: tuple[tuple[str, ...], ...] = (
    ("чорний", "чорні", "чорна", "черный", "черные", "black"),
    ("білий", "білі", "біла", "белый", "белые", "white"),
    ("синій", "сині", "синя", "голубий", "блакитний", "синий", "голубой", "blue", "navy"),
    ("сірий", "сірі", "сіра", "графіт", "серый", "графит", "gray", "grey", "space gray"),
    ("червоний", "червоні", "червона", "красный", "red"),
    ("зелений", "зелені", "зелена", "хакі", "оливковий", "зеленый", "green", "olive"),
    ("рожевий", "рожеві", "рожева", "пудровий", "розовый", "pink", "rose"),
    ("бежевий", "бежеві", "бежева", "кремовий", "бежевый", "beige"),
    ("фіолетовий", "фіолетові", "бузковий", "фиолетовый", "сиреневый", "purple", "violet"),
    ("жовтий", "жовті", "золотий", "золотистий", "желтый", "золотой", "yellow", "gold"),
    ("помаранчевий", "помаранчеві", "помаранчева", "оранжевий", "оранжеві", "оранжевый", "orange", "мідний", "медный", "теракотовий", "cosmic orange"),
    ("коричневий", "коричневі", "коричнева", "коричневый", "шоколадний", "бронзовий", "brown", "bronze"),
    ("прозорий", "прозорі", "прозора", "прозрачный", "transparent", "clear"),
    ("сріблястий", "срібний", "серебристый", "серебряный", "silver", "титановий", "титан", "titanium"),
    ("бездротове", "бездротові", "бездротовий", "беспроводное", "беспроводные", "bluetooth", "tws", "wireless"),
    ("дротове", "дротові", "дротовий", "провідне", "проводное", "проводные", "wired"),
    ("комбіноване", "комбіновані", "комбинированное", "bluetooth + кабель"),
    ("tws (повністю бездротові)", "tws", "повністю бездротові", "полностью беспроводные"),
    ("вакуумні", "внутрішньоканальні", "вакуумные", "внутриканальные", "in-ear", "затички"),
    ("вкладиші", "вкладыши", "earbuds"),
    ("накладні", "накладные", "on-ear"),
    ("повнорозмірні", "полноразмерные", "over-ear"),
    ("так", "є", "вбудований", "присутній", "з мікрофоном", "да", "есть", "встроенный", "yes", "true"),
    ("ні", "немає", "відсутній", "без мікрофона", "нет", "отсутствует", "no", "false"),
    ("новий", "нова", "нове", "нові", "новый", "new"),
    ("вживаний", "б/в", "б/у", "бу", "бывший в употреблении", "used"),
    ("китай", "кнр", "china", "prc"),
    ("україна", "украина", "ukraine"),
    ("сша", "usa", "сполучені штати", "сполучені штати америки", "united states"),
    ("в'єтнам", "вьетнам", "vietnam"),
    ("німеччина", "германия", "germany"),
    ("франція", "франция", "france"),
    ("японія", "япония", "japan"),
    ("південна корея", "южная корея", "корея", "korea"),
    ("ємнісний", "емкостный", "capacitive"),
    ("незнімний", "несъемный", "вбудований", "встроенный", "non-removable"),
    ("знімний", "съемный", "removable"),
)

_PLACEHOLDER_OPTION_RE = re.compile(
    r"^(?:[-–—\s]*(?:оберіть|виберіть|не обрано|не вибрано|вкажіть|select|choose|none|пусто)\b.*|[-–—.\s]*)$",
    re.IGNORECASE,
)


def normalize_label(label: str) -> str:
    """Normalizes a DOM label or spec key for comparison."""
    s = str(label or "").lower()
    s = s.replace("’", "'").replace("ʼ", "'").replace("`", "'")
    # Strip trailing asterisks, colons, and measurement unit suffixes like ", мАг" or "(Вт)"
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r",\s*(?:маг|mah|вт|w|а|a|мм|см|м|кг|г|гр|міс|рік|в|v|гц)\b.*$", "", s)
    s = re.sub(r"[*:?.!]+$", "", s)
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def resolve_synonym_group(label: str) -> str | None:
    """Maps a normalized label to its canonical semantic group if known."""
    norm = normalize_label(label)
    if not norm:
        return None
    if norm in _LABEL_TO_GROUP:
        return _LABEL_TO_GROUP[norm]
    # Also test space-vs-hyphen variants (e.g. "країна-виробник" <-> "країна виробник")
    norm_spaced = norm.replace("-", " ")
    if norm_spaced in _LABEL_TO_GROUP:
        return _LABEL_TO_GROUP[norm_spaced]
    # Check if label starts with a specific multi-word variant (e.g. "країна-виробник товару")
    for variant, grp in sorted(_LABEL_TO_GROUP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if len(variant) >= 6 and (norm == variant or norm.startswith(variant + " ")):
            return grp
    return None


def _normalize_units_and_numbers(val: str) -> str:
    """Normalizes measurement units (20 000 мАг == 20000 mAh, 1 рік == 12 місяців, etc.)."""
    s = str(val or "").lower().strip()
    s = s.replace("’", "'").replace("ʼ", "'")
    # Remove thousands separator spaces between digits: "20 000" -> "20000", but keep decimal comma -> dot
    s = re.sub(r"(\d)\s+(?=\d{3}\b)", r"\1", s)
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)

    # Convert "1 рік" -> "12 months", "2 роки" -> "24 months" for warranty matching
    def _years_to_months(m: re.Match[str]) -> str:
        yrs = float(m.group(1))
        months = int(round(yrs * 12))
        return f"{months} months"

    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:рік|роки|років|год|года|лет)\b", _years_to_months, s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:місяців|місяці|місяць|міс\.?|месяцев|месяца|мес\.?|months?)\b", r"\1 months", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:днів|дні|день|дней|дня|days?)\b", r"\1 days", s)

    # Battery capacity units
    s = re.sub(
        r"\b(\d+(?:\.\d+)?)\s*(?:ма[·*•/\-]?год|маг|mah|mаh|мач|мaг)\b",
        r"\1 mah",
        s,
    )
    # Current, Power, Voltage, Length, Weight
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:ампер|амп|amp|а|a)\b", r"\1 a", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:ват|вт|watt|w)\b", r"\1 w", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:вольт|в|v)\b", r"\1 v", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:мм|mm)\b", r"\1 mm", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:см|cm)\b", r"\1 cm", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:кг|kg)\b", r"\1 kg", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:грам|гр|г|g)\b", r"\1 g", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _extract_numbers(norm_val: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", norm_val)]


def match_value_to_allowed_options(value: str, allowed_options: list[str]) -> str | None:
    """
    Matches a free-text spec value against strict dropdown/combobox `allowed_options`.
    Handles unit conversions (20000 мАг <-> 20000 mAh, 1 рік <-> 12 місяців),
    numeric range buckets (e.g. 20000 - 29999 mAh), semantic synonyms, and RapidFuzz.
    """
    if not value or not allowed_options:
        return None

    valid_opts = [
        opt.strip()
        for opt in allowed_options
        if opt and opt.strip() and not _PLACEHOLDER_OPTION_RE.match(opt.strip())
    ]
    if not valid_opts:
        return None

    val_clean = value.strip()
    val_lower = val_clean.lower()

    # 1. Direct case-insensitive match
    for opt in valid_opts:
        if opt.lower() == val_lower:
            return opt

    norm_val = _normalize_units_and_numbers(val_clean)
    val_nums = _extract_numbers(norm_val)
    norm_opts = [(opt, _normalize_units_and_numbers(opt)) for opt in valid_opts]

    # 2. Exact match after unit & number normalization (e.g. "20000 мАг" == "20000 mAh")
    for orig_opt, n_opt in norm_opts:
        if n_opt == norm_val:
            return orig_opt

    # 3. Numeric match: exact primary number + compatible unit, or range bucket (e.g. "10000 - 19999 mAh")
    if val_nums:
        primary_num = val_nums[0]
        for orig_opt, n_opt in norm_opts:
            range_m = re.search(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", n_opt)
            if range_m:
                lo, hi = float(range_m.group(1)), float(range_m.group(2))
                if lo <= primary_num <= hi:
                    return orig_opt
        exact_num_candidates: list[tuple[str, float]] = []
        for orig_opt, n_opt in norm_opts:
            opt_nums = _extract_numbers(n_opt)
            if opt_nums and abs(opt_nums[0] - primary_num) < 1e-6:
                score = fuzz.WRatio(norm_val, n_opt)
                exact_num_candidates.append((orig_opt, score))
        if exact_num_candidates:
            exact_num_candidates.sort(key=lambda x: x[1], reverse=True)
            return exact_num_candidates[0][0]

    # 4. Semantic equivalence sets (colors, connection types, microphone presence, headphone types)
    val_tokens = set(re.findall(r"[a-zа-яіїєґ0-9+/-]+", val_lower))
    for eq_set in _VALUE_EQUIVALENT_SETS:
        val_in_set = val_lower in eq_set or any(
            (phrase in val_lower if " " in phrase else phrase in val_tokens)
            for phrase in eq_set
        )
        if val_in_set:
            for orig_opt, _ in norm_opts:
                opt_l = orig_opt.lower()
                opt_tokens = set(re.findall(r"[a-zа-яіїєґ0-9+/-]+", opt_l))
                if opt_l in eq_set or any(
                    (phrase in opt_l if " " in phrase else phrase in opt_tokens)
                    for phrase in eq_set
                ):
                    return orig_opt

    # 5. Substring containment for compound options (e.g. "TWS" -> "TWS (повністю бездротові)")
    if not val_nums and len(val_lower) >= 3:
        for orig_opt, _ in norm_opts:
            opt_l = orig_opt.lower()
            if val_lower in opt_l or opt_l in val_lower:
                return orig_opt

    # 6. RapidFuzz fallback (guarding against numeric mismatch like 10000 mAh vs 20000 mAh!)
    choices_map = {idx: n_opt for idx, (_, n_opt) in enumerate(norm_opts)}
    best = process.extractOne(norm_val, choices_map, scorer=fuzz.WRatio)
    if best is not None:
        _, score, idx = best
        cand_orig, cand_norm = norm_opts[idx]
        cand_nums = _extract_numbers(cand_norm)
        if val_nums and cand_nums and abs(val_nums[0] - cand_nums[0]) > 1e-6:
            return None
        if score >= 68.0:
            return cand_orig

    return None


def _translate_common_ru_value_to_uk(val: str) -> str:
    """Translates common Russian spec values to clean Ukrainian for free-text inputs."""
    mapping = {
        "черный": "Чорний",
        "черные": "Чорні",
        "белый": "Білий",
        "белые": "Білі",
        "синий": "Синій",
        "серый": "Сірий",
        "красный": "Червоний",
        "зеленый": "Зелений",
        "розовый": "Рожевий",
        "бежевый": "Бежевий",
        "серебристый": "Сріблястий",
        "золотой": "Золотий",
        "беспроводное": "Бездротове",
        "беспроводные": "Бездротові",
        "проводное": "Дротове",
        "вакуумные": "Вакуумні",
        "вкладыши": "Вкладиші",
        "накладные": "Накладні",
        "полноразмерные": "Повнорозмірні",
        "встроенный": "Вбудований",
        "да": "Так",
        "есть": "Є",
        "нет": "Немає",
        "новый": "Новий",
    }
    low = val.strip().lower()
    if low in mapping:
        return mapping[low]
    # Normalize Russian unit "мАч" -> "мАг"
    out = re.sub(r"\bмАч\b", "мАг", val, flags=re.IGNORECASE)
    return out.strip()


def match_specs_to_category_fields(
    card_specs: dict[str, str],
    page_fields: list[CategoryFieldOption],
    brand: str = "",
    country: str = "",
) -> list[tuple[CategoryFieldOption, str]]:
    """
    Matches product `card_specs` (+ `brand` + `country`) to live DOM `CategoryFieldOption`s
    at 0 AI tokens using Ukrainian/Russian synonym groups and RapidFuzz.
    """
    if not page_fields:
        return []

    # Assemble candidate pool: explicit card_specs + brand + country
    pool: list[tuple[str, str, str, str | None]] = []
    for k, v in (card_specs or {}).items():
        if k and v is not None and str(v).strip():
            pool.append((k, str(v).strip(), normalize_label(k), resolve_synonym_group(k)))

    has_brand_in_pool = any(g == "brand" for _, _, _, g in pool)
    if brand and brand.strip() and not has_brand_in_pool:
        pool.append(("Бренд", brand.strip(), "бренд", "brand"))

    has_country_in_pool = any(g == "country" for _, _, _, g in pool)
    if country and country.strip() and not has_country_in_pool:
        pool.append(("Країна-виробник", country.strip(), "країна-виробник", "country"))

    if not pool:
        return []

    matched_pairs: list[tuple[CategoryFieldOption, str]] = []

    for field in page_fields:
        f_norm = normalize_label(field.label)
        if not f_norm:
            continue
        f_group = resolve_synonym_group(field.label)

        chosen_raw_val: str | None = None

        # Pass 1: Exact normalized label match
        for _, val, k_norm, _ in pool:
            if k_norm == f_norm or k_norm.replace("-", " ") == f_norm.replace("-", " "):
                chosen_raw_val = val
                break

        # Pass 2: Canonical synonym group match (e.g. "Цвет" -> "Колір", "Страна производитель" -> "Країна реєстрації бренду")
        if chosen_raw_val is None and f_group is not None:
            group_hits = [
                (val, fuzz.WRatio(f_norm, k_norm))
                for _, val, k_norm, k_grp in pool
                if k_grp == f_group
            ]
            if group_hits:
                group_hits.sort(key=lambda x: x[1], reverse=True)
                chosen_raw_val = group_hits[0][0]

        # Pass 3: RapidFuzz similarity match (preventing cross-group false positives like "Тип навушників" vs "Тип підключення")
        if chosen_raw_val is None:
            best_score = 0.0
            best_val: str | None = None
            for _, val, k_norm, k_grp in pool:
                if f_group is not None and k_grp is not None and f_group != k_grp:
                    continue
                score = fuzz.token_sort_ratio(f_norm, k_norm)
                if score > best_score:
                    best_score = score
                    best_val = val
            if best_val is not None and best_score >= 76.0:
                chosen_raw_val = best_val

        if chosen_raw_val is None:
            continue

        # Format / coerce value to fit target field_type & allowed_options
        if field.allowed_options:
            opt_match = match_value_to_allowed_options(chosen_raw_val, field.allowed_options)
            if opt_match is not None:
                matched_pairs.append((field, opt_match))
        elif field.field_type == "number":
            nums = _extract_numbers(_normalize_units_and_numbers(chosen_raw_val))
            if nums:
                num_val = nums[0]
                formatted_num = str(int(num_val)) if float(num_val).is_integer() else str(num_val)
                matched_pairs.append((field, formatted_num))
        elif field.field_type == "checkbox":
            low = chosen_raw_val.strip().lower()
            is_truthy = low in {"так", "є", "да", "есть", "yes", "true", "1", "вбудований", "присутній"}
            matched_pairs.append((field, "true" if is_truthy else "false"))
        else:
            matched_pairs.append((field, _translate_common_ru_value_to_uk(chosen_raw_val)))

    return matched_pairs
