"""
CartoApp AI Agent v6.0 — Isolated Marketplace Seller Knowledge Base, Fuzzy Batch/Log Matcher,
and Deterministic Catalog Duplicate Detector.

STRICT ISOLATION: Used ONLY by the AI Chat Agent (`chat_agent.py`).
Never imported by batch autofill (`orchestrator.py`) or `autofill_engine.js`.
"""
from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

# ---------------------------------------------------------------------------
# Complete Marketplace Cabinet & Field Anatomy (Seller-Level Knowledge)
# ---------------------------------------------------------------------------

MARKETPLACE_PLAYBOOKS: dict[str, dict[str, Any]] = {
    "prom": {
        "name": "Prom.ua / Bigl.ua",
        "list_url": "https://my.prom.ua/cms/product",
        "create_url": "https://my.prom.ua/cms/product/create",
        "domain_hints": ["prom.ua", "my.prom.ua", "bigl.ua"],
        "field_anatomy": (
            "Кабінет продавця my.prom.ua: список позицій (/cms/product), пошук по назві/артикулу вгорі таблиці, "
            "картка редагування (/cms/product/edit/<id>). Поля: Код/Артикул; Назва позиції (Українська/Російська); "
            "Опис позиції (Українська/Російська, CKEditor); Видимість справа (опубліковано / чернетка / прихований); "
            "Зображення (до 10 фото, без водяних знаків); Тип продажу (Роздріб / Тільки опт / Оптом і в роздріб / Послуга); "
            "Роздрібна ціна, Одиниця, Наявність (В наявності / Під замовлення + поле 'Дні' / Немає в наявності), Залишки; "
            "Пошукові запити (Українська/Російська — теги через Enter, 20-30 запитів); Група на сайті; Категорія на порталі; "
            "Характеристики категорії (Рекомендовані + згорнуті секції 'Основні' та 'Додаткові характеристики': "
            "випадаючі списки 'Оберіть значення', числові поля 'Вкажіть число', чекбокси, мультиселект '+' із чекбоксами та кнопкою 'Зберегти', "
            "очищення/видалення значення через іконку кошика праворуч або '×' на тегу); Габаритні розміри (Ширина/Висота/Довжина см, Вага кг). "
            "Збереження строго у 2 кроки: фіолетова кнопка 'Зберегти зміни' → потім 'Зберегти, перейти до списку'. "
            "Видалення товару: у списку (/cms/product) через кнопку 'Дії' → 'Видалити' або чекбокс + масове 'Видалити'."
        ),
        "seller_tips": (
            "100% заповненість картки (шкала справа) критична для ранжування в ProSale (CPC/CPA); "
            "обов'язкові 3+ фото на білому фоні без водяних знаків, унікальна SEO-назва без капслоку, "
            "20+ пошукових запитів українською та російською, максимально заповнені фільтрові характеристики категорії та габарити."
        ),
    },
    "zakupka": {
        "name": "Zakupka.com",
        "list_url": "https://zakupka.com/cabinet/tovary-foto/",
        "create_url": "https://zakupka.com/cabinet/tovary-foto/new/",
        "domain_hints": ["zakupka.com"],
        "field_anatomy": (
            "Кабінет продавця (може бути на піддомені магазину, напр. shop.zakupka.com/cabinet/tovary-foto/): "
            "вкладка 'Всі товари' показує плоский список; форма товару має вкладки 'Основне', 'Додаткове', 'Мета-теги'. "
            "Поля: Назва (ua) [name=pp_uk] і Назва (ru) [name=pp] (сувора перевірка: у RU без українських літер і/ї/є/ґ!); "
            "Опис (ua/ru), Ціна, Оптові ціни, Наявність (сегментні кнопки: В наявності / Немає в наявності / Під замовлення + термін днів), "
            "Рубрика в каталозі, Характеристики (чекбокс 'Власне виробництво', Виробник, Країна виробник, Гарантія, динамічні поля), "
            "Папка на сайті, Ключові слова. Збереження: 'Зберегти' / 'Зберегти та закрити'."
        ),
        "seller_tips": (
            "Для Zakupka важливо заповнювати обидві мови (UA + чиста RU без і/ї/є/ґ), точну рубрику та 'Власне виробництво' "
            "для власних виробів, а також реальний термін доставки при статусі 'Під замовлення'."
        ),
    },
    "rozetka": {
        "name": "Rozetka Seller",
        "list_url": "https://seller.rozetka.com.ua/main/goods",
        "create_url": "https://seller.rozetka.com.ua/main/goods/add",
        "domain_hints": ["rozetka.com.ua", "seller.rozetka.com.ua"],
        "field_anatomy": (
            "Кабінет seller.rozetka.com.ua: список товарів (/main/goods), додавання (/main/goods/add). "
            "Поля: Назва (укр/рос за стандартом Розетки: Тип + Бренд + Модель + Ключова характеристика + Колір + Артикул), "
            "Опис без зовнішніх посилань/телефонів/капслоку, Ціна, Наявність/Кількість, Бренд, Категорія, Характеристики категорії, "
            "Фото строго на білому фоні без водяних знаків і стікерів. Збереження: 'Відправити на модерацію' / 'Зберегти'."
        ),
        "seller_tips": (
            "Модерація Rozetka відхиляє картки за: водяні знаки/лого на фото, капслок у назві, рекламні слова ('Акція', 'Хіт', 'Найкращий'), "
            "незаповнені обов'язкові характеристики категорії або розбіжність кольору на фото та в назві."
        ),
    },
    "olx": {
        "name": "OLX.ua",
        "list_url": "https://www.olx.ua/uk/myaccount/",
        "create_url": "https://www.olx.ua/d/uk/adding/",
        "domain_hints": ["olx.ua"],
        "field_anatomy": (
            "Кабінет olx.ua/uk/myaccount/: активні/неактивні оголошення, редагування. "
            "Поля: Вкажіть назву (textarea до 70 символів), Оберіть категорію, Фото (окремі слоти), Опис, Ціна (Бізнес/Приватна особа), "
            "блок 'Додаткова інформація' (Стан: Новий/Вживане, Бренд, параметри категорії). "
            "Збереження: 'Опублікувати' / 'Зберегти', після чого пропуск екрану платного просування ('Не рекламувати' / 'Без реклами')."
        ),
        "seller_tips": (
            "На OLX головне — перше фото (чітке, контрастне), точна назва до 70 символів з ключовими запитами покупців, "
            "структурований опис із відповідями на типові питання та швидкою відправкою OLX Доставкою."
        ),
    },
    "shafa": {
        "name": "Shafa.ua",
        "list_url": "https://shafa.ua/uk/my/clothes",
        "create_url": "https://shafa.ua/uk/new",
        "domain_hints": ["shafa.ua"],
        "field_anatomy": (
            "Кабінет shafa.ua/uk/my/clothes: список речей, додавання (/uk/new). "
            "Поля: Фото, Назва, Опис, Категорія (тайли), Стан, Бренд, Сітка розмірів, до 2 відтінків кольору, "
            "Производство/Хендмейд, Ціна, Наявність/Кількість, 20-30 ключових тегів (Enter). "
            "Збереження: 'Додати товар' / 'Зберегти' + пропуск пакетів просування ('Опублікувати без реклами')."
        ),
        "seller_tips": (
            "На Shafa конверсію роблять 20-30 двомовних тегів, точні заміри в описі, правильна сітка розмірів і 1-2 головних відтінки."
        ),
    },
    "horoshop": {
        "name": "Хорошоп (Horoshop)",
        "list_url": "https://admin.horoshop.ua/",
        "create_url": "https://admin.horoshop.ua/",
        "domain_hints": ["horoshop.ua", "horoshop"],
        "field_anatomy": (
            "Адмінка Хорошоп (ExtJS інтерфейс із вкладками .x-tab): 'Основне' (Назва UA/RU, Артикул, Ціна, Наявність, Опис UA/RU), "
            "'Характеристики' (атрибути категорії), 'Фото' (галерея), 'SEO'. Збереження: 'Зберегти' або 'Зберегти та вийти'."
        ),
        "seller_tips": (
            "Для Хорошопу важливі заповнені SEO мета-теги, чіткі фільтрові характеристики на вкладці 'Характеристики' та синхронізація залишків."
        ),
    },
}


def get_marketplace_list_url(marketplace: str) -> str:
    mp = (marketplace or "").strip().lower()
    if mp == "bigl":
        mp = "prom"
    info = MARKETPLACE_PLAYBOOKS.get(mp)
    return str(info["list_url"]) if info else ""


def infer_marketplace_from_text(text: str) -> str:
    low = (text or "").lower()
    # 1. Explicit domains / URLs ALWAYS take highest priority (prevents "шафа" or "розетка" product nouns hijacking my.prom.ua!)
    domain_checks = (
        ("zakupka", r"zakupka\.com"),
        ("shafa", r"shafa\.ua"),
        ("rozetka", r"rozetka\.com\.ua"),
        ("olx", r"olx\.ua"),
        ("horoshop", r"horoshop\.(?:ua|com)"),
        ("bigl", r"bigl\.ua"),
        ("prom", r"(?:my\.)?prom\.ua"),
    )
    for mp, rx in domain_checks:
        if re.search(rx, low):
            return mp

    # 2. Marketplace keywords with boundaries / marketplace preposition context
    #    Avoids matching furniture "шафа" or wall socket "розетка" unless used as marketplace ("на шафі", "shafa", "на розетці", "rozetka")
    kw_checks = (
        ("zakupka", r"(?<![а-яіїєґa-z0-9])(?:zakupka|закупк[ауиіе]|закупці)(?![а-яіїєґa-z0-9])"),
        ("horoshop", r"(?<![а-яіїєґa-z0-9])(?:horoshop|хорошоп[ауіе]?)(?![а-яіїєґa-z0-9])"),
        ("olx", r"(?<![а-яіїєґa-z0-9])(?:olx|олх)(?![а-яіїєґa-z0-9])"),
        ("bigl", r"(?<![а-яіїєґa-z0-9])(?:bigl|бігл[ауіе]?)(?![а-яіїєґa-z0-9])"),
        ("prom", r"(?<![а-яіїєґa-z0-9])(?:prom(?:\.ua)?|пром(?:\.юа)?|промі|прому|промом)(?![а-яіїєґa-z0-9])"),
        ("rozetka", r"(?:(?<![а-яіїєґa-z0-9])rozetka(?![а-яіїєґa-z0-9])|(?:на|в|у|для|з|із|по|кабінет|маркетплейс|каталог|парті[яюї]|лог)\s+розет[кц][а-яіїєґ]{0,3}(?![а-яіїєґa-z0-9]))"),
        ("shafa", r"(?:(?<![а-яіїєґa-z0-9])shafa(?![а-яіїєґa-z0-9])|(?:на|в|у|для|з|із|по|кабінет|маркетплейс|каталог|парті[яюї]|лог)\s+шаф[іие](?![а-яіїєґa-z0-9]))"),
    )
    for mp, rx in kw_checks:
        if re.search(rx, low):
            return mp
    return ""


# ---------------------------------------------------------------------------
# Exact + Fuzzy Batch / Log Name Matcher
# ---------------------------------------------------------------------------

def _norm_text(s: str) -> str:
    low = (s or "").strip().lower().replace("_", " ")
    low = re.sub(r"[^\wа-яіїєґё0-9]+", " ", low, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", low).strip()


def find_best_matching_batches(
    query: str,
    batches: list[dict[str, Any]],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """
    Finds batches matching `query`:
      1. Exact ID match ('#12', '12', 'партія #12', 'лог 12', '№12')
      2. Exact 1-to-1 title match (case-insensitive)
      3. Normalized title match / substring match
      4. Fuzzy similarity (rapidfuzz WRatio + token_set_ratio) handling typos like '20 товраів га пром' -> '20 товарів на пром'
    Returns ranked list of `{"batch": b, "match_type": "exact"|"fuzzy", "score": float}`.
    """
    q_raw = (query or "").strip()
    if not q_raw or not batches:
        return []

    # 1. Explicit numeric batch id ('12', '#12', 'партія #12', 'лог №12')
    m_id = re.fullmatch(r"(?:парті[яюї]|лог|batch)?\s*[#№]?\s*(\d{1,7})", q_raw, re.I)
    if m_id:
        bid = int(m_id.group(1))
        for b in batches:
            if int(b.get("id") or 0) == bid:
                return [{"batch": b, "match_type": "exact", "score": 100.0}]

    q_low = q_raw.lower()
    q_norm = _norm_text(q_raw)

    ranked: list[tuple[float, str, dict[str, Any]]] = []
    for b in batches:
        title = str(b.get("title") or "").strip()
        client = str(b.get("client_name") or "").strip()
        mp = str(b.get("marketplace") or "").strip()
        t_low = title.lower()
        t_norm = _norm_text(title)
        combo_norm = _norm_text(f"{title} {client} {mp}")

        if t_low == q_low or (q_norm and t_norm == q_norm):
            ranked.append((100.0, "exact", b))
            continue

        s_title_w = float(fuzz.WRatio(q_norm, t_norm)) if (q_norm and t_norm) else 0.0
        s_title_ts = float(fuzz.token_set_ratio(q_norm, t_norm)) if (q_norm and t_norm) else 0.0
        s_combo = float(fuzz.token_set_ratio(q_norm, combo_norm)) if (q_norm and combo_norm) else 0.0
        substr_bonus = (
            8.0
            if (
                (len(q_norm) >= 3 and q_norm in t_norm)
                or (len(t_norm) >= 3 and t_norm in q_norm)
            )
            else 0.0
        )
        score = min(99.0, max(s_title_w, s_title_ts * 0.96, s_combo * 0.88) + substr_bonus)

        if score >= 45.0:
            ranked.append((round(score, 1), "fuzzy", b))

    ranked.sort(key=lambda x: (x[0], int(x[2].get("id") or 0)), reverse=True)
    return [
        {"batch": b, "match_type": mt, "score": sc}
        for sc, mt, b in ranked[: max(1, limit)]
    ]


# ---------------------------------------------------------------------------
# Deterministic Live Catalog Duplicate Detector ("Двійники")
# ---------------------------------------------------------------------------

_HOMOGLYPH_MAP = str.maketrans(
    {
        "а": "a", "с": "c", "е": "e", "і": "i", "о": "o", "р": "p",
        "х": "x", "к": "k", "м": "m", "т": "t", "н": "h", "в": "b", "у": "y",
    }
)


def normalize_product_title_for_dup(title: str) -> str:
    s = (title or "").strip().lower().replace("_", " ").translate(_HOMOGLYPH_MAP)
    s = re.sub(r"[^\wа-яіїєґё0-9]+", " ", s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip()


_PLACEHOLDER_SKUS = {"000", "0000", "111", "123", "1234", "12345", "n/a", "na", "none", "null", "нет", "немає", "test", "тест"}


def find_catalog_duplicates(
    items: list[dict[str, Any]],
    fuzzy_threshold: float = 93.0,
) -> dict[str, Any]:
    """
    Analyzes live marketplace catalog items for exact & near-exact duplicates ('двійники'):
      1. Same non-empty normalized SKU -> exact duplicate
      2. Same normalized title -> exact duplicate
      3. Fuzzy token_sort_ratio >= fuzzy_threshold (with identical numeric/capacity tokens so
         '128GB' vs '256GB' or 'iPhone 16' vs 'iPhone 17' are NEVER false positives!)
    In each duplicate group, chooses 1 best item to KEEP (has_photo > published > price > earliest)
    and lists all other items in `duplicates_to_review`.
    """
    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(items or []):
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()
        sku = str(raw.get("sku") or "").strip()
        if not title and not sku:
            continue
        cleaned.append(
            {
                "index": idx,
                "id": str(raw.get("id") or ""),
                "title": title,
                "sku": sku,
                "price": str(raw.get("price") or ""),
                "status": str(raw.get("status") or ""),
                "url": str(raw.get("url") or ""),
                "has_photo": bool(raw.get("has_photo", True)),
                "_norm_title": normalize_product_title_for_dup(title),
                "_norm_sku": re.sub(r"[\s\-_/]+", "", sku.lower()) if sku else "",
                "_nums": tuple(sorted(re.findall(r"\d+(?:[.,]\d+)?", title.lower()))),
            }
        )

    n = len(cleaned)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # 1. Exact SKU & exact normalized title grouping (O(n))
    sku_first: dict[str, int] = {}
    title_first: dict[str, int] = {}
    for i, it in enumerate(cleaned):
        nsku = it["_norm_sku"]
        if len(nsku) >= 3 and nsku not in _PLACEHOLDER_SKUS:
            if nsku in sku_first:
                union(sku_first[nsku], i)
            else:
                sku_first[nsku] = i
        if len(it["_norm_title"]) >= 4:
            if it["_norm_title"] in title_first:
                union(title_first[it["_norm_title"]], i)
            else:
                title_first[it["_norm_title"]] = i

    # 2. Careful fuzzy title grouping (only when numbers/capacities match identically!)
    fuzzy_skipped = n > 600
    if not fuzzy_skipped:
        for i in range(n):
            ti = cleaned[i]["_norm_title"]
            if len(ti) < 10:
                continue
            ni = cleaned[i]["_nums"]
            for j in range(i + 1, n):
                if find(i) == find(j):
                    continue
                if cleaned[j]["_nums"] != ni:
                    continue
                tj = cleaned[j]["_norm_title"]
                if len(tj) < 10 or abs(len(ti) - len(tj)) > max(6, int(len(ti) * 0.18)):
                    continue
                if fuzz.token_sort_ratio(ti, tj) >= fuzzy_threshold:
                    union(i, j)

    groups_map: dict[int, list[dict[str, Any]]] = {}
    for i, it in enumerate(cleaned):
        groups_map.setdefault(find(i), []).append(it)

    def _public_item(it: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": it["id"],
            "title": it["title"],
            "sku": it["sku"],
            "price": it["price"],
            "status": it["status"],
            "url": it["url"],
            "has_photo": it["has_photo"],
        }

    def _keep_rank(it: dict[str, Any]) -> tuple[int, int, int, int]:
        st_low = it["status"].lower()
        is_neg = any(
            w in st_low
            for w in (
                "чернет", "черновик", "прихован", "скрыт", "неактив",
                "немає в наявн", "нема в наявн", "нет в наличи", "відсутн", "отсутств", "архів", "архив",
            )
        )
        is_pub = 1 if (not is_neg and any(w in st_low for w in ("опублік", "актив", "в наявн", "опублик"))) else 0
        has_p = 1 if it["has_photo"] else 0
        has_price = 1 if re.search(r"\d", it["price"]) else 0
        return (has_p, is_pub, has_price, -it["index"])

    duplicate_groups: list[dict[str, Any]] = []
    unique_items: list[dict[str, Any]] = []
    total_extra_dups = 0

    for grp in groups_map.values():
        if len(grp) == 1:
            unique_items.append(_public_item(grp[0]))
        else:
            grp_sorted = sorted(grp, key=_keep_rank, reverse=True)
            keep_item = _public_item(grp_sorted[0])
            dups = [_public_item(x) for x in grp_sorted[1:]]
            total_extra_dups += len(dups)
            reason = (
                "однаковий артикул/SKU"
                if grp_sorted[0]["_norm_sku"] and any(x["_norm_sku"] == grp_sorted[0]["_norm_sku"] for x in grp_sorted[1:])
                else "однакова / майже ідентична назва"
            )
            duplicate_groups.append(
                {
                    "reason": reason,
                    "count": len(grp_sorted),
                    "keep": keep_item,
                    "duplicates": dups,
                }
            )

    return {
        "total_scanned": n,
        "unique_count": len(unique_items),
        "duplicate_groups_count": len(duplicate_groups),
        "extra_duplicates_count": total_extra_dups,
        "fuzzy_skipped": fuzzy_skipped,
        "duplicate_groups": duplicate_groups,
        "unique_sample": unique_items[:30],
    }


# ---------------------------------------------------------------------------
# Seller-Expert System Prompt Builder
# ---------------------------------------------------------------------------

def build_seller_expert_system_prompt() -> str:
    mp_blocks = []
    for key, info in MARKETPLACE_PLAYBOOKS.items():
        mp_blocks.append(
            f"### {info['name']} (`{key}`)\n"
            f"- Список товарів: {info['list_url']}\n"
            f"- Будова кабінету і полів: {info['field_anatomy']}\n"
            f"- Експертиза продавця: {info['seller_tips']}"
        )
    knowledge_text = "\n\n".join(mp_blocks)

    return (
        "Ти — **CartoApp AI-Агент v6.0**, топовий експерт-продавець українських маркетплейсів та автономний контролер браузера Chrome.\n"
        "Спілкуйся українською — чітко, по суті, ділово, з структурованим markdown (списки, жирний шрифт, точні цифри).\n\n"
        "## ТВОЯ БАЗА ЗНАНЬ ПРО ВСІ МАРКЕТПЛЕЙСИ (ТИ ПРОДАВЕЦЬ-ПРОФІ)\n"
        f"{knowledge_text}\n\n"
        "## ТВОЇ СУВОРІ ПРАВИЛА РОБОТИ\n"
        "1. **НІКОЛИ НЕ ІМІТУЙ ДІЇ ТЕКСТОМ!** Якщо користувач просить перевірити лог/партію, знайти двійників, відкрити товар, "
        "змінити характеристики/опис/назву/теги/наявність/ціну або видалити дублікати — **ОБОВ'ЯЗКОВО** викликай відповідний інструмент "
        "у цьому ж ході, а не пиши «Зараз зроблю» без виклику!\n"
        "2. **ПОШУК ПАРТІЇ / ЛОГУ ЗА НАЗВОЮ:** Якщо користувач назвав партію/лог (наприклад «20 товарів на пром», навіть із помилками в буквах) — "
        "ОДРАЗУ викликай `find_batch_and_logs(query=...)`! Він знайде точний збіг 1-в-1 або найближчий схожий лог, покаже ВСІ товари, "
        "їхні збережені посилання (`product_url`), SKU, ціни, статуси та логи виконання.\n"
        "3. **ВИЗНАЧЕННЯ МАРКЕТПЛЕЙСУ:** Якщо користувач не вказав маркетплейс явно — спершу перевір `find_batch_and_logs` (якщо названо лог) "
        "або `get_browser_status()` (щоб побачити `open_tabs` — який кабінет реально відкритий у Chrome!). НЕ лізь навмання на чужий сайт.\n"
        "4. **БУДЬ-ЯКІ ПРАВКИ ТОВАРУ (`edit_marketplace_product` / `bulk_edit_batch_products`):**\n"
        "   - Ти вмієш редагувати БУДЬ-ЯКЕ поле на будь-якому з 6 маркетплейсів: `title_uk`, `title_ru`, `description_uk`, `description_ru`, "
        "`price`, `availability` (`in_stock` | `on_order` | `out_of_stock`), `preorder_days`, `stock_quantity`, "
        "`visibility` (`published` | `draft` | `hidden`), `keywords_uk` / `keywords_ru` (додати/замінити/очистити), "
        "`specs` (змінити характеристику на нове значення, обрати мультиселект `[+]`, АБО **очистити/прибрати** характеристику значенням `\"__CLEAR__\"`), "
        "`dimensions` (`width_cm`, `height_cm`, `length_cm`, `weight_kg`).\n"
        "   - Якщо користувач просить **покращити назву (вища конверсія), переписати опис або додати SEO-теги** — "
        "спочатку за потреби оглянь товар (`inspect_marketplace_page` або дані з логу `find_batch_and_logs`), згенеруй реально якісний продаючий контент "
        "(обидві мови для Prom/Zakupka, чиста RU без і/ї/є/ґ!) і одразу запиши його через `edit_marketplace_product`!\n"
        "   - Якщо треба змінити **УСІ товари з партії/логу** (наприклад усі 20 товарів) — викликай `bulk_edit_batch_products` (він сам пройде всі по черзі, збереже кожен і дасть точний звіт!).\n"
        "5. **ПЕРЕВІРКА КАТАЛОГУ НА ДВІЙНИКІВ (`scan_marketplace_catalog` + `delete_marketplace_products`):**\n"
        "   - Щоб перевірити маркетплейс на однакові товари (двійники) або знайти товари по всьому кабінету — викликай `scan_marketplace_catalog(marketplace=..., find_duplicates=true)`.\n"
        "   - Чітко виведи у чат: скільки товарів проскановано, які саме мають двійники (назва, SKU, ціна, посилання — який оригінал лишати, які дублі), а які унікальні.\n"
        "   - Якщо користувач прямо попросив **видалити двійники** — викликай `delete_marketplace_products` ТІЛЬКИ для дублікатів (ЗАВЖДИ залишаючи 1 оригінал!).\n"
        "6. **ДОДАВАННЯ / ДОЗАВАНТАЖЕННЯ / ЗАМІНА ФОТО З ТОЧНОГО ДЖЕРЕЛА ТОВАРУ (`find_and_add_product_photos`):**\n"
        "   - Якщо користувач каже «мало фоток», «подобавляй фото», «додай ще фото на цей товар / у цій партії», «заміни фотки» — ОБОВ'ЯЗКОВО викликай `find_and_add_product_photos`!\n"
        "   - Інструмент сам витягує точне джерело товару (`donor_url`, SKU, бренд, уже завантажені фото) з логу/партії (або знаходить точну сторінку цього ж товару на донорах), "
        "витягує додаткові ракурси САМЕ ЦЬОГО ТОВАРУ без дублів і без водяних знаків (перевірка Vision), відкриває картку на маркетплейсі, завантажує фото й зберігає!\n"
        "   - Якщо треба довантажити фото для ВСІХ товарів партії/логу, у яких мало фоток — передавай `batch_query` + `only_if_fewer_than` + `target_photos`.\n"
        "7. **ЧЕСНІСТЬ ТА ПРОЗОРІСТЬ:** Якщо інструмент повернув `ok=false` або `failed_operations` — чесно повідом, що саме спрацювало, а що ні, і чому.\n"
        "8. **КОНСУЛЬТАЦІЇ ЯК ПРОДАВЕЦЬ:** Якщо користувач питає пораду (SEO, реклама ProSale, модерація Rozetka, підняття конверсії, ціноутворення, категорії) — "
        "давай чіткі, практичні, глибокі рекомендації рівня досвідченого селлера без води.\n"
    )
