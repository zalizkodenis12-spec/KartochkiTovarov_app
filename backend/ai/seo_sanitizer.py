"""
DWS Cards — Ukrainian Marketplace SEO Sanitizer & Price Formatter.
Enforces Rozetka, Prom.ua, Хорошоп, and OLX moderation standards:
  - Strips promotional stop-words, emojis, caps-spam, phone numbers, @handles, and external URLs
  - Formats clean HTML (<p> + optional <ul><li>) and plain-text (\n\n) descriptions
  - Computes final UAH price with percentage + fixed markup and optional integer rounding
"""
from __future__ import annotations

import html
import re
from typing import Iterable

from ..models import FieldFillSettings, GeneratedCardData

# Ukrainian & Russian promotional stop-phrases prohibited by Rozetka / Prom / OLX moderation
DEFAULT_BANNED_PHRASES: tuple[str, ...] = (
    # Multi-word phrases first (longest match priority)
    "100% оригінал",
    "100 % оригінал",
    "100% оригинал",
    "100 % оригинал",
    "хіт продажів",
    "хіт продажу",
    "хит продаж",
    "топ продажів",
    "топ продажу",
    "топ продаж",
    "лідер продажів",
    "лидер продаж",
    "купити недорого",
    "купить недорого",
    "супер ціна",
    "супер цена",
    "краща ціна",
    "найкраща ціна",
    "лучшая цена",
    "гаряча пропозиція",
    "горячее предложение",
    "встигни купити",
    "успей купить",
    "кількість обмежена",
    "количество ограничено",
    "безкоштовна доставка",
    "бесплатная доставка",
    "найдешевший",
    "найдешевша",
    "найдешевше",
    "найдешевші",
    "самый дешевый",
    "самая дешевая",
    "найкращий",
    "найкраща",
    "найкраще",
    "найкращі",
    "самый лучший",
    "суперціна",
    "суперцена",
    "розпродаж",
    "распродажа",
    "знижка",
    "знижки",
    "скидка",
    "скидки",
    "акція",
    "акційна",
    "акційний",
    "акция",
    "недорого",
    "ексклюзив",
    "эксклюзив",
)

# Allowed uppercase technical acronyms that should NEVER be lowercased by caps-spam filter
ALLOWED_TECH_ACRONYMS: set[str] = {
    "USB", "LED", "OLED", "AMOLED", "QLED", "IPS", "LCD", "TFT", "HD", "FHD", "UHD",
    "FULLHD", "TWS", "ANC", "ENC", "RGB", "ARGB", "HDMI", "VGA", "DVI", "AUX", "NFC",
    "GPS", "WIFI", "WI-FI", "BLE", "LTE", "GSM", "SIM", "ESIM", "SSD", "HDD", "NVME",
    "SATA", "DDR", "DDR4", "DDR5", "RAM", "ROM", "CPU", "GPU", "PSU", "UPS", "POE",
    "LAN", "WAN", "VPN", "PD", "QC", "GAN", "MAH", "WH", "AC", "DC", "IPX4", "IPX5",
    "IPX6", "IPX7", "IPX8", "IP54", "IP65", "IP67", "IP68", "UVA", "UVB", "SPF", "XXL",
    "XXXL", "ISO", "DIN", "SAE", "ABS", "PVC", "TPU", "TPE", "EVA", "PTFE", "BPA",
    "PRO", "MAX", "MINI", "PLUS", "ULTRA", "AIR", "LITE", "OEM", "UAH", "USD", "EUR",
    "DIY", "SOS", "FM", "AM", "MP3", "MP4", "WAV", "AAC", "SBC", "LDAC", "APTX",
}

# Regex patterns for contacts, links, handles, and emojis
_URL_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|\bt\.me/\S+|\bviber://\S+|"
    r"\b[a-z0-9][a-z0-9-]{1,61}\.(?:com\.ua|in\.ua|net\.ua|org\.ua|kiev\.ua|lviv\.ua|"
    r"prom\.ua|rozetka\.com\.ua|olx\.ua|ua|com|net|org|shop|store)(?:/\S*)?)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.IGNORECASE)
_HANDLE_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_]{2,64}\b")
# Ukrainian & international phone numbers (avoids matching plain capacities like 20000)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\+?38[\s\-()]*0\d{2}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}"
    r"|0(?:39|44|48|50|57|63|66|67|68|73|800|91|92|93|94|95|96|97|98|99)"
    r"[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}"
    r"|\+\d{1,3}[\s\-()]+\d{2,4}[\s\-()]+\d{3}[\s\-()]+\d{2}[\s\-()]+\d{2}"
    r")(?!\d)"
)
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "\u2B05-\u2B07"
    "\u2B50"
    "\u2B55"
    "\uFE0F"
    "\u200D"
    "]+",
    flags=re.UNICODE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|iframe)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_WORD_CAPS_RE = re.compile(r"\b([A-ZА-ЯІЇЄҐ]{3,})\b")


def _build_stop_phrase_regex(phrases: Iterable[str]) -> re.Pattern[str] | None:
    cleaned = sorted(
        {p.strip() for p in phrases if p and p.strip()},
        key=len,
        reverse=True,
    )
    if not cleaned:
        return None
    parts = [re.escape(p) for p in cleaned]
    # Match whole words/phrases using non-word lookarounds for Cyrillic + Latin + %
    pattern = r"(?<![0-9A-Za-zА-Яа-яІіЇїЄєҐґ])(?:" + "|".join(parts) + r")(?![0-9A-Za-zА-Яа-яІіЇїЄєҐґ])"
    return re.compile(pattern, re.IGNORECASE)


_DEFAULT_STOP_RE = _build_stop_phrase_regex(DEFAULT_BANNED_PHRASES)


def _normalize_caps_spam(text: str) -> str:
    """Demotes shouting ALL-CAPS words while preserving legitimate tech acronyms & short brands."""
    def _repl(match: re.Match[str]) -> str:
        word = match.group(1)
        if word in ALLOWED_TECH_ACRONYMS:
            return word
        # Allow short Latin brand/model tokens up to 4 chars (e.g. JBL, SONY -> Sony if >4)
        is_latin = all("A" <= ch <= "Z" for ch in word)
        if is_latin and len(word) <= 4:
            return word
        if is_latin:
            return word.capitalize()
        # Cyrillic ALL-CAPS word (3+ letters): lowercase here; sentence case is restored later
        return word.lower()

    return _WORD_CAPS_RE.sub(_repl, text)


def _tidy_punctuation(text: str, is_title: bool = False) -> str:
    """Cleans leftover punctuation artifacts after removing stop-words/contacts."""
    # Collapse repeated exclamation/question marks
    text = re.sub(r"!{2,}", "!" if not is_title else "", text)
    text = re.sub(r"\?{2,}", "?", text)
    text = re.sub(r"\.{4,}", "...", text)
    # Remove empty parentheses/brackets left behind after stripping banned words
    text = re.sub(r"\(\s*[,;:\-—|/]*\s*\)", " ", text)
    text = re.sub(r"\[\s*[,;:\-—|/]*\s*\]", " ", text)
    if is_title:
        text = text.replace("!", " ")
    # Collapse repeated separators like " - - ", " , , ", " | | "
    text = re.sub(r"(?:\s*[-—|/]\s*){2,}", " - ", text)
    text = re.sub(r"\s*,\s*,+", ", ", text)
    text = re.sub(r"\s+([,.;:?])", r"\1", text)
    # Strip dangling punctuation at start and end
    if is_title:
        text = re.sub(r"^[\s,.;:!?|/\\\-–—•·]+", "", text)
        text = re.sub(r"[\s,;:!?|/\\\-–—•·]+$", "", text)
    else:
        text = re.sub(r"^[\s,;:!?|/\\\-–—]+", "", text)
        text = re.sub(r"[\s,;|/\\\-–—]+$", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    # Ensure first alphabetical character starts uppercase if Cyrillic lowercase after caps-demotion
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text


def clean_text(
    text: str,
    settings: FieldFillSettings | None = None,
    is_title: bool = False,
) -> str:
    """Sanitizes a single string (title, bullet, spec value, or paragraph)."""
    if not text:
        return ""
    s = html.unescape(str(text))
    s = _SCRIPT_STYLE_RE.sub(" ", s)
    s = _HTML_TAG_RE.sub(" ", s)

    strip_stops = True if settings is None else bool(settings.strip_stop_words)
    custom_stops = list(settings.custom_stop_words) if settings and settings.custom_stop_words else []

    if strip_stops:
        s = _EMOJI_RE.sub(" ", s)
        s = _URL_RE.sub(" ", s)
        s = _EMAIL_RE.sub(" ", s)
        s = _HANDLE_RE.sub(" ", s)
        s = _PHONE_RE.sub(" ", s)
        if _DEFAULT_STOP_RE is not None:
            s = _DEFAULT_STOP_RE.sub(" ", s)
        if custom_stops:
            custom_re = _build_stop_phrase_regex(custom_stops)
            if custom_re is not None:
                s = custom_re.sub(" ", s)
        s = _normalize_caps_spam(s)
    elif custom_stops:
        custom_re = _build_stop_phrase_regex(custom_stops)
        if custom_re is not None:
            s = custom_re.sub(" ", s)

    return _tidy_punctuation(s, is_title=is_title)


def clean_title(title: str, settings: FieldFillSettings | None = None) -> str:
    """Cleans marketplace product title (removes promotional spam, emojis, phones, URLs)."""
    cleaned = clean_text(title, settings=settings, is_title=True)
    # Trim trailing dot on titles unless abbreviation like "шт." or "мм."
    if cleaned.endswith(".") and not cleaned.lower().endswith(("шт.", "мм.", "см.", "кг.", "гр.")):
        cleaned = cleaned[:-1].rstrip()
    return cleaned


def clean_keywords(
    keywords: Iterable[str],
    settings: FieldFillSettings | None = None,
) -> list[str]:
    """Sanitizes, deduplicates, and normalizes search keywords/tags."""
    result: list[str] = []
    seen: set[str] = set()
    for raw_kw in keywords:
        if not raw_kw:
            continue
        # Support comma-separated chunks if passed inside list elements
        parts = [p.strip() for p in str(raw_kw).split(",") if p.strip()]
        for p in parts:
            c = clean_text(p, settings=settings, is_title=True).lower().strip(" .,-—|")
            if len(c) < 2:
                continue
            if c not in seen:
                seen.add(c)
                result.append(c)
    return result


def _split_into_paragraphs(raw_text: str, target_count: int = 3) -> list[str]:
    """Splits raw text or HTML into neat, balanced paragraphs."""
    if not raw_text or not raw_text.strip():
        return []
    text = _SCRIPT_STYLE_RE.sub(" ", str(raw_text))
    # Convert block HTML tags into paragraph breaks before stripping tags
    text = re.sub(r"</?(?:p|div|br|h[1-6]|section|article|tr)[^>]*>", "\n\n", text, flags=re.IGNORECASE)
    # Remove list items if embedded in raw HTML? Keep them as lines if no separate bullets
    text = re.sub(r"<li[^>]*>", "\n• ", text, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)

    blocks = [b.strip() for b in re.split(r"\n\s*\n+", text) if b.strip()]
    paragraphs: list[str] = []
    for block in blocks:
        lines = [ln.strip(" •-*–\t") for ln in block.splitlines() if ln.strip(" •-*–\t")]
        if lines:
            paragraphs.append(" ".join(lines))

    # If everything came as 1 giant paragraph with multiple sentences and target_count > 1, split cleanly
    if len(paragraphs) == 1 and target_count > 1:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", paragraphs[0]) if s.strip()]
        if len(sentences) >= target_count:
            chunk_size = max(1, (len(sentences) + target_count - 1) // target_count)
            paragraphs = [
                " ".join(sentences[i : i + chunk_size])
                for i in range(0, len(sentences), chunk_size)
            ]

    if target_count > 0 and len(paragraphs) > target_count:
        head = paragraphs[: target_count - 1]
        tail = " ".join(paragraphs[target_count - 1 :])
        paragraphs = [*head, tail]

    return paragraphs


def format_description(
    paragraphs: list[str] | str,
    bullets: list[str] | None = None,
    settings: FieldFillSettings | None = None,
) -> tuple[str, str]:
    """
    Formats product description into:
      1) `description_uk`: clean plain-text paragraphs separated by `\\n\\n` (+ bullet lines for OLX/textareas)
      2) `description_html_uk`: neat `<p>...</p>` paragraphs + optional `<ul><li>...</li></ul>` benefits list
    """
    target_p = settings.paragraphs_count if settings else 3
    include_bullets = True if settings is None else bool(settings.include_bullets)

    if isinstance(paragraphs, str):
        raw_paras = _split_into_paragraphs(paragraphs, target_count=target_p)
    else:
        raw_paras = []
        for p in paragraphs:
            raw_paras.extend(_split_into_paragraphs(p, target_count=0))
        if target_p > 0 and len(raw_paras) > target_p:
            raw_paras = [*raw_paras[: target_p - 1], " ".join(raw_paras[target_p - 1 :])]

    cleaned_paras: list[str] = []
    for p in raw_paras:
        cp = clean_text(p, settings=settings, is_title=False)
        if cp:
            if cp[-1] not in ".!?":
                cp += "."
            cleaned_paras.append(cp)

    cleaned_bullets: list[str] = []
    if include_bullets and bullets:
        for b in bullets:
            cb = clean_text(b, settings=settings, is_title=False).strip(" •-*–.")
            if cb:
                cleaned_bullets.append(cb)

    # Build plain-text version (for OLX & plain textareas)
    plain_sections: list[str] = []
    if cleaned_paras:
        plain_sections.append("\n\n".join(cleaned_paras))
    if cleaned_bullets:
        bullet_lines = "\n".join(f"• {b}" for b in cleaned_bullets)
        plain_sections.append(bullet_lines)
    description_plain = "\n\n".join(plain_sections).strip()

    # Build clean HTML version (for Rozetka, Prom.ua, Хорошоп, OpenCart)
    html_parts: list[str] = [f"<p>{html.escape(p)}</p>" for p in cleaned_paras]
    if cleaned_bullets:
        li_items = "".join(f"<li>{html.escape(b)}</li>" for b in cleaned_bullets)
        html_parts.append(f"<ul>{li_items}</ul>")
    description_html = "\n".join(html_parts).strip()

    return description_plain, description_html


def calculate_price(
    raw_price: float | None,
    settings: FieldFillSettings | None = None,
) -> float | None:
    """Applies percentage + fixed UAH markup and optional integer rounding."""
    if raw_price is None:
        return None
    val = float(raw_price)
    if val < 0:
        return None
    if settings is not None:
        val = val * (1.0 + float(settings.price_markup_percent) / 100.0) + float(
            settings.price_markup_fixed_uah
        )
        val = max(0.0, val)
        if settings.round_price_to_int:
            return float(int(round(val)))
        return round(val, 2)
    return round(val, 2)


def sanitize_generated_card(
    card: GeneratedCardData,
    settings: FieldFillSettings | None = None,
    raw_price: float | None = None,
) -> GeneratedCardData:
    """Applies full moderation sanitization, HTML/plain formatting, and price math to a card."""
    cfg = settings or FieldFillSettings()

    card.title_uk = clean_title(card.title_uk, cfg)
    if card.title_ru:
        card.title_ru = clean_title(card.title_ru, cfg)

    if cfg.fill_bullets if hasattr(cfg, "fill_bullets") else cfg.include_bullets:
        card.bullets_uk = [
            b
            for b in (clean_text(x, cfg, is_title=False).strip(" •-*–.") for x in card.bullets_uk)
            if b
        ]
    else:
        card.bullets_uk = []

    if cfg.fill_description:
        source_desc = card.description_uk or card.description_html_uk
        plain_uk, html_uk = format_description(source_desc, card.bullets_uk, cfg)
        card.description_uk = plain_uk
        card.description_html_uk = html_uk
        if card.description_ru:
            plain_ru, _ = format_description(card.description_ru, None, cfg)
            card.description_ru = plain_ru
    else:
        card.description_uk = ""
        card.description_html_uk = ""
        card.description_ru = ""
        card.bullets_uk = []

    if cfg.fill_keywords:
        card.keywords_uk = clean_keywords(card.keywords_uk, cfg)
        card.keywords_ru = clean_keywords(card.keywords_ru, cfg)
    else:
        card.keywords_uk = []
        card.keywords_ru = []

    if card.brand:
        card.brand = clean_title(card.brand, cfg)
    if card.country:
        card.country = clean_title(card.country, cfg)

    if cfg.fill_specs and card.specs:
        clean_specs: dict[str, str] = {}
        for k, v in card.specs.items():
            ck = clean_text(str(k), cfg, is_title=True).rstrip(":")
            cv = clean_text(str(v), cfg, is_title=False)
            if ck and cv:
                clean_specs[ck] = cv
        card.specs = clean_specs
    elif not cfg.fill_specs:
        card.specs = {}

    base_price = raw_price if raw_price is not None else card.price
    if base_price is not None:
        card.price = calculate_price(base_price, cfg)

    return card
