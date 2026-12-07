"""
DWS Cards — Anti-Detect Humanizer for Playwright CDP Sessions.
Simulates natural human scrolling, realistic keystroke cadence, and dropdown selection
while supporting `fast_mode=True` (or sub-0.25s delay settings) for rapid automated tests.
"""
from __future__ import annotations

import asyncio
import random
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page

from ..ai.category_matcher import match_value_to_allowed_options


def is_fast_settings(min_delay: float, max_delay: float, fast_mode: bool = False) -> bool:
    """Returns True when caller explicitly requested fast execution (e.g. automated test suites)."""
    return bool(fast_mode or max_delay <= 0.25)


async def human_pause(
    min_s: float = 0.35,
    max_s: float = 1.1,
    fast_mode: bool = False,
) -> None:
    """Natural jittered pause between UI interactions."""
    if fast_mode:
        await asyncio.sleep(random.uniform(0.004, 0.015))
        return
    lo = max(0.01, float(min_s))
    hi = max(lo + 0.01, float(max_s))
    if hi <= 0.25:
        await asyncio.sleep(random.uniform(0.01, 0.035))
        return
    # Triangular distribution feels closer to natural human reaction times than flat uniform
    mid = lo + (hi - lo) * 0.4
    await asyncio.sleep(random.triangular(lo, hi, mid))


async def human_scroll_to(
    page: Page,
    locator: Locator,
    fast_mode: bool = False,
) -> bool:
    """Smoothly brings target element into the visible viewport."""
    target = locator.first
    if await target.count() == 0:
        return False
    try:
        if fast_mode:
            await target.scroll_into_view_if_needed(timeout=2500)
        else:
            await target.evaluate(
                "el => el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' })"
            )
            await human_pause(0.08, 0.22, fast_mode=fast_mode)
        return True
    except Exception:
        try:
            await target.scroll_into_view_if_needed(timeout=2000)
            return True
        except Exception:
            return False


async def human_type(
    page: Page,
    locator: Locator,
    text: str,
    fast_for_long_text: bool = True,
    fast_mode: bool = False,
) -> bool:
    """
    Types text into an <input>, <textarea>, or [contenteditable] locator.
    Uses character-by-character cadence for short fields in production,
    and clean instant fill + DOM event dispatch in fast_mode or for long text blocks.
    """
    val = str(text or "")
    target = locator.first
    if await target.count() == 0:
        return False

    await human_scroll_to(page, target, fast_mode=fast_mode)

    try:
        is_ce = await target.evaluate("el => Boolean(el.isContentEditable)")
    except Exception:
        is_ce = False

    if is_ce:
        await target.click(timeout=3000)
        await target.evaluate(
            """(el, v) => {
                el.innerHTML = v;
                el.dispatchEvent(new InputEvent('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }""",
            val,
        )
        await human_pause(0.05, 0.15, fast_mode=fast_mode)
        return True

    await target.click(timeout=3000)
    await target.fill("")

    if fast_mode or (fast_for_long_text and len(val) > 90):
        await target.fill(val)
    else:
        await target.press_sequentially(val, delay=random.randint(16, 42))

    # Ensure reactive frameworks (Vue/React/Angular/vanilla listeners) register change
    try:
        await target.evaluate(
            """el => {
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
                el.dispatchEvent(new Event('blur', { bubbles: true }));
            }"""
        )
    except Exception:
        pass

    await human_pause(0.06, 0.18, fast_mode=fast_mode)
    return True


async def human_select_option(
    page: Page,
    locator: Locator,
    value_or_label: str,
    fast_mode: bool = False,
) -> str | None:
    """
    Selects an option in a <select> or combobox element using exact or smart fuzzy/unit matching.
    Returns the selected option's visible label (or value) on success, or None if unmatched.
    """
    desired = str(value_or_label or "").strip()
    if not desired:
        return None

    target = locator.first
    if await target.count() == 0:
        return None

    await human_scroll_to(page, target, fast_mode=fast_mode)

    tag_name = await target.evaluate("el => el.tagName.toLowerCase()")
    if tag_name == "select":
        options: list[dict[str, str]] = await target.evaluate(
            """el => Array.from(el.options).map(o => ({
                value: o.value || '',
                label: (o.textContent || '').trim(),
                disabled: Boolean(o.disabled)
            }))"""
        )
        valid_opts = [o for o in options if not o["disabled"] and (o["value"] or o["label"])]
        if not valid_opts:
            return None

        chosen: dict[str, str] | None = None
        low_desired = desired.lower()

        # 1. Exact value or exact label match
        for o in valid_opts:
            if o["value"].lower() == low_desired or o["label"].lower() == low_desired:
                chosen = o
                break

        # 2. Smart unit / synonym / RapidFuzz match against option labels
        if chosen is None:
            labels = [o["label"] for o in valid_opts if o["label"]]
            matched_lbl = match_value_to_allowed_options(desired, labels)
            if matched_lbl is not None:
                for o in valid_opts:
                    if o["label"] == matched_lbl:
                        chosen = o
                        break

        # 3. Substring containment fallback (e.g. category breadcrumb "Навушники" in "Електроніка > Навушники")
        if chosen is None:
            for o in valid_opts:
                lbl_l = o["label"].lower()
                if lbl_l and not lbl_l.startswith("--") and "оберіть" not in lbl_l:
                    if low_desired in lbl_l or lbl_l in low_desired:
                        chosen = o
                        break

        if chosen is None:
            return None

        if chosen["value"]:
            await target.select_option(value=chosen["value"])
        else:
            await target.select_option(label=chosen["label"])

        await target.evaluate(
            """el => {
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }"""
        )
        await human_pause(0.08, 0.22, fast_mode=fast_mode)
        return chosen["label"] or chosen["value"]

    # Custom ARIA combobox or text input with datalist
    ok = await human_type(page, target, desired, fast_for_long_text=True, fast_mode=fast_mode)
    return desired if ok else None
