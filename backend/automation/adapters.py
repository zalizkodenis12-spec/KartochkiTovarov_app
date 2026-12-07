"""
DWS Cards — Playwright Marketplace Adapters + Category Eyes + Self-Healing Rescue Loop.
Includes:
  - `PromAdapter`           (Prom.ua Кабінет Продавця + custom characteristic rows)
  - `RozetkaAdapter`        (Rozetka Seller + dynamic AJAX category specs + mandatory validation rescue)
  - `OlxAdapter`            (OLX Бізнес + plain-text description + rubric parameters)
  - `UniversalSmartMapper`  (0-token SQLite-cached universal CMS field mapper)
  - `HoroshopAdapter`       (Хорошоп / OpenCart admin adapter powered by UniversalSmartMapper)
  - `autofill_product_on_page(...)` unified entrypoint
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Coroutine
from urllib.parse import urlparse

if TYPE_CHECKING:
    from playwright.async_api import Page

from ..ai.category_matcher import (
    match_specs_to_category_fields,
    normalize_label,
    resolve_synonym_group,
)
from ..ai.gemini_engine import GeminiCardEngine
from ..db import Database
from ..models import (
    AutofillResult,
    CategoryFieldOption,
    FieldFillSettings,
    GeneratedCardData,
)
from .humanizer import (
    human_pause,
    human_scroll_to,
    human_select_option,
    human_type,
    is_fast_settings,
)


# ---------------------------------------------------------------------------
# "Category Eyes" — Live DOM Dynamic Category Field Discovery (0 AI Tokens)
# ---------------------------------------------------------------------------
async def inspect_dynamic_category_fields(
    page: Page,
    container_selector: str = "",
) -> list[CategoryFieldOption]:
    """
    Scans visible <select>, <input>, and <textarea> inside characteristics/parameters sections
    on the live page, stamping a stable `data-dws-spec-id` selector when no `#id` exists,
    and extracting real `<option>` lists into `CategoryFieldOption`.
    """
    raw_fields: list[dict[str, Any]] = await page.evaluate(
        """(containerSel) => {
            const roots = [];
            if (containerSel) {
                document.querySelectorAll(containerSel).forEach(r => roots.push(r));
            }
            if (roots.length === 0) {
                document.querySelectorAll(
                    '[data-section="specs"], #rz-dynamic-specs, #prom-specs-section, ' +
                    '#olx-params-section, #hs-specs-box, [id*="spec" i], [class*="characteristic" i], ' +
                    '[class*="attribute" i], [id*="param" i]'
                ).forEach(r => roots.push(r));
            }
            const seen = new Set();
            const out = [];
            let autoIdx = 1;

            const resolveLabel = (el) => {
                if (el.dataset && el.dataset.specLabel) return el.dataset.specLabel.trim();
                if (el.id) {
                    const byFor = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                    if (byFor && byFor.textContent.trim()) return byFor.textContent.trim();
                }
                const wrapLbl = el.closest('label');
                if (wrapLbl && wrapLbl.textContent.trim()) return wrapLbl.textContent.trim();
                const parentField = el.closest('.field, .form-group, tr, li, div');
                if (parentField) {
                    const l = parentField.querySelector('label, th, .label');
                    if (l && l.textContent.trim()) return l.textContent.trim();
                }
                return (el.getAttribute('aria-label') || el.placeholder || el.name || '').trim();
            };

            const scanRoot = (root) => {
                root.querySelectorAll('select, input, textarea').forEach(el => {
                    if (seen.has(el)) return;
                    seen.add(el);
                    const tag = el.tagName.toLowerCase();
                    const type = (el.getAttribute('type') || '').toLowerCase();
                    if (['hidden', 'file', 'submit', 'button', 'reset', 'image'].includes(type)) return;
                    if (el.classList.contains('custom-spec-key') || el.classList.contains('custom-spec-val')) return;

                    const style = window.getComputedStyle(el);
                    if (style.display === 'none' || style.visibility === 'hidden') return;

                    const label = resolveLabel(el);
                    if (!label) return;

                    let selector = '';
                    if (el.id) {
                        selector = '#' + CSS.escape(el.id);
                    } else {
                        const stamp = 'dws_spec_' + (autoIdx++);
                        el.setAttribute('data-dws-spec-id', stamp);
                        selector = `[data-dws-spec-id="${stamp}"]`;
                    }

                    let fieldType = 'text';
                    let allowedOptions = [];
                    if (tag === 'select') {
                        fieldType = 'select';
                        allowedOptions = Array.from(el.options)
                            .filter(o => !o.disabled && (o.value !== '' || !o.textContent.includes('--')))
                            .map(o => (o.textContent || '').trim())
                            .filter(Boolean);
                    } else if (type === 'checkbox') {
                        fieldType = 'checkbox';
                    } else if (type === 'number') {
                        fieldType = 'number';
                    } else if (el.getAttribute('role') === 'combobox' || el.getAttribute('list')) {
                        fieldType = 'combobox';
                        const listId = el.getAttribute('list');
                        if (listId) {
                            const dl = document.getElementById(listId);
                            if (dl) {
                                allowedOptions = Array.from(dl.options).map(o => (o.value || o.textContent || '').trim()).filter(Boolean);
                            }
                        }
                    }

                    const required = Boolean(
                        el.required ||
                        el.getAttribute('aria-required') === 'true' ||
                        label.includes('*')
                    );

                    out.push({
                        field_id: el.id || el.name || selector,
                        label: label,
                        selector: selector,
                        field_type: fieldType,
                        required: required,
                        allowed_options: allowedOptions
                    });
                });
            };

            roots.forEach(scanRoot);
            return out;
        }""",
        container_selector,
    )
    return [CategoryFieldOption(**item) for item in raw_fields]


# ---------------------------------------------------------------------------
# Base Marketplace Adapter with Rich-Text, File Upload & Self-Healing Loop
# ---------------------------------------------------------------------------
class BaseMarketplaceAdapter:
    marketplace_name: str = "universal"

    async def _prepare_page(self, page: Page, settings: FieldFillSettings, fast: bool) -> None:
        if settings.target_admin_url and settings.target_admin_url.strip():
            await page.goto(settings.target_admin_url.strip(), wait_until="domcontentloaded")
            await human_pause(settings.human_delay_min_sec * 0.4, settings.human_delay_max_sec * 0.5, fast_mode=fast)
            return

        # If staying on an active seller cabinet listing page, click "Додати товар" if form isn't open
        has_inputs = await page.locator("input[type='text'], textarea").count()
        if has_inputs == 0:
            add_btn = page.locator(
                "a:has-text('Додати товар'), button:has-text('Додати товар'), "
                "a:has-text('Додати позицію'), button:has-text('Додати позицію'), "
                "a:has-text('Створити оголошення')"
            ).first
            if await add_btn.count() > 0:
                await add_btn.click()
                await page.wait_for_load_state("domcontentloaded")
                await human_pause(settings.human_delay_min_sec * 0.4, settings.human_delay_max_sec * 0.5, fast_mode=fast)

    async def _fill_first_matching(
        self,
        page: Page,
        selectors: list[str],
        value: str,
        fast: bool,
        fast_for_long: bool = True,
    ) -> bool:
        if not value:
            return False
        for sel in selectors:
            if not sel:
                continue
            loc = page.locator(sel).first
            if await loc.count() > 0:
                if await human_type(page, loc, value, fast_for_long_text=fast_for_long, fast_mode=fast):
                    return True
        return False

    async def _select_first_matching(
        self,
        page: Page,
        selectors: list[str],
        desired: str,
        fast: bool,
    ) -> str | None:
        if not desired:
            return None
        for sel in selectors:
            if not sel:
                continue
            loc = page.locator(sel).first
            if await loc.count() > 0:
                picked = await human_select_option(page, loc, desired, fast_mode=fast)
                if picked:
                    return picked
        return None

    async def _fill_description(
        self,
        page: Page,
        selectors: list[str],
        card: GeneratedCardData,
        prefer_plain: bool,
        fast: bool,
    ) -> bool:
        html_val = card.description_html_uk or card.description_uk
        plain_val = card.description_uk or card.description_html_uk
        if not (html_val or plain_val):
            return False

        # 1. Check TinyMCE / CKEditor global instances if present and not plain-text mode
        if not prefer_plain:
            injected_wysiwyg = await page.evaluate(
                """(htmlContent) => {
                    if (window.tinymce && window.tinymce.activeEditor) {
                        window.tinymce.activeEditor.setContent(htmlContent);
                        window.tinymce.activeEditor.save();
                        return true;
                    }
                    if (window.CKEDITOR && window.CKEDITOR.instances) {
                        const keys = Object.keys(window.CKEDITOR.instances);
                        if (keys.length > 0) {
                            window.CKEDITOR.instances[keys[0]].setData(htmlContent);
                            return true;
                        }
                    }
                    return false;
                }""",
                html_val,
            )
            if injected_wysiwyg:
                return True

        # 2. Check target selectors (<iframe.tox-edit-area__iframe>, [contenteditable], or <textarea>)
        for sel in selectors:
            if not sel:
                continue
            loc = page.locator(sel).first
            if await loc.count() == 0:
                continue
            tag_info = await loc.evaluate(
                """el => ({
                    tag: el.tagName.toLowerCase(),
                    ce: Boolean(el.isContentEditable),
                    name: (el.name || el.id || '').toLowerCase()
                })"""
            )
            if tag_info["tag"] == "iframe":
                body = page.frame_locator(sel).locator("body").first
                if await body.count() > 0:
                    await body.evaluate(
                        """(b, h) => {
                            b.innerHTML = h;
                            b.dispatchEvent(new Event('input', { bubbles: true }));
                        }""",
                        html_val if not prefer_plain else plain_val,
                    )
                    return True
            elif tag_info["ce"]:
                return await human_type(page, loc, html_val, fast_for_long_text=True, fast_mode=fast)
            else:
                use_html = (not prefer_plain) and ("html" in tag_info["name"])
                chosen_text = html_val if use_html else plain_val
                return await human_type(page, loc, chosen_text, fast_for_long_text=True, fast_mode=fast)

        return False

    async def _upload_photos(
        self,
        page: Page,
        selectors: list[str],
        card: GeneratedCardData,
        settings: FieldFillSettings,
    ) -> bool:
        valid_files = [
            str(Path(p).resolve())
            for p in (card.local_images or [])[: settings.max_photos]
            if p and Path(p).is_file()
        ]
        if not valid_files:
            return False

        for sel in selectors:
            if not sel:
                continue
            loc = page.locator(sel).first
            if await loc.count() > 0:
                await loc.set_input_files(valid_files)
                await loc.evaluate("el => el.dispatchEvent(new Event('change', { bubbles: true }))")
                return True
        return False

    async def _fill_category_eyes_specs(
        self,
        page: Page,
        card: GeneratedCardData,
        container_selector: str,
        fast: bool,
    ) -> tuple[list[str], set[str]]:
        """Runs Category Eyes DOM discovery + 0-token RapidFuzz/synonym matching."""
        discovered = await inspect_dynamic_category_fields(page, container_selector=container_selector)
        if not discovered:
            return [], set()

        matches = match_specs_to_category_fields(
            card_specs=card.specs,
            page_fields=discovered,
            brand=card.brand,
            country=card.country,
        )

        filled_labels: list[str] = []
        filled_groups: set[str] = set()

        for field_opt, val in matches:
            loc = page.locator(field_opt.selector).first
            if await loc.count() == 0:
                continue
            ok = False
            if field_opt.field_type == "select":
                picked = await human_select_option(page, loc, val, fast_mode=fast)
                ok = picked is not None
            elif field_opt.field_type == "checkbox":
                should_check = val.lower() == "true"
                if should_check:
                    await loc.check()
                else:
                    await loc.uncheck()
                ok = True
            else:
                ok = await human_type(page, loc, val, fast_for_long_text=True, fast_mode=fast)

            if ok:
                filled_labels.append(f"spec:{field_opt.label}")
                grp = resolve_synonym_group(field_opt.label)
                if grp:
                    filled_groups.add(grp)
                filled_groups.add(normalize_label(field_opt.label))

        return filled_labels, filled_groups

    async def _read_validation_errors(self, page: Page) -> list[str]:
        return await page.evaluate(
            """() => {
                const msgs = [];
                const errSelectors = [
                    '.rz-validation-error',
                    '.validation-error-banner',
                    '.olx-validation-error',
                    '.invalid-feedback',
                    '.field-error',
                    '.form-error',
                    '[role="alert"].error-banner'
                ];
                errSelectors.forEach(sel => {
                    document.querySelectorAll(sel).forEach(el => {
                        const st = window.getComputedStyle(el);
                        if (st.display !== 'none' && st.visibility !== 'hidden') {
                            const txt = (el.textContent || '').trim();
                            if (txt) msgs.push(txt);
                        }
                    });
                });
                document.querySelectorAll('[aria-invalid="true"]').forEach(el => {
                    const lbl = el.dataset.specLabel ||
                        (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)?.textContent) ||
                        el.name || '';
                    if (lbl && msgs.length === 0) {
                        msgs.push(`Поле '${lbl.replace('*', '').trim()}' є обов'язковим`);
                    }
                });
                return Array.from(new Set(msgs));
            }"""
        )

    async def _collect_unfilled_fields(self, page: Page) -> list[dict[str, Any]]:
        return await page.evaluate(
            """() => {
                const out = [];
                let rescueIdx = 1;
                document.querySelectorAll('select, input, textarea').forEach(el => {
                    const type = (el.getAttribute('type') || '').toLowerCase();
                    if (['hidden', 'file', 'submit', 'button', 'reset'].includes(type)) return;
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden') return;
                    const curVal = String(el.value || '').trim();
                    if (curVal !== '') return;

                    let label = (el.dataset && el.dataset.specLabel) ? el.dataset.specLabel : '';
                    if (!label && el.id) {
                        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                        if (l) label = l.textContent || '';
                    }
                    if (!label) label = el.placeholder || el.name || '';
                    label = label.trim();
                    if (!label) return;

                    let selector = '';
                    if (el.id) {
                        selector = '#' + CSS.escape(el.id);
                    } else {
                        const rid = 'dws_rescue_' + (rescueIdx++);
                        el.setAttribute('data-dws-rescue-id', rid);
                        selector = `[data-dws-rescue-id="${rid}"]`;
                    }

                    const tag = el.tagName.toLowerCase();
                    let allowed = [];
                    if (tag === 'select') {
                        allowed = Array.from(el.options)
                            .filter(o => !o.disabled && o.value !== '')
                            .map(o => (o.textContent || '').trim())
                            .filter(Boolean);
                    }

                    out.push({
                        selector: selector,
                        label: label,
                        field_type: tag === 'select' ? 'select' : (type === 'number' ? 'number' : 'text'),
                        required: Boolean(el.required || el.getAttribute('aria-required') === 'true' || label.includes('*')),
                        aria_invalid: el.getAttribute('aria-invalid') === 'true',
                        allowed_options: allowed
                    });
                });
                return out;
            }"""
        )

    async def _self_heal_if_needed(
        self,
        page: Page,
        card: GeneratedCardData,
        settings: FieldFillSettings,
        gemini_engine: GeminiCardEngine,
        click_submit_fn: Callable[[], Coroutine[Any, Any, bool]],
        fast: bool,
    ) -> tuple[list[str], str]:
        """
        Checks for post-submit validation errors; if found and `enable_rescue_agent=True`,
        invokes `gemini_engine.rescue_validation_errors`, fills missing required fields, and re-submits!
        Returns `(validation_errors_fixed, remaining_error)`.
        """
        errors = await self._read_validation_errors(page)
        if not errors:
            return [], ""

        if not settings.enable_rescue_agent:
            return [], "; ".join(errors)

        unfilled = await self._collect_unfilled_fields(page)
        fixes = await gemini_engine.rescue_validation_errors(errors, unfilled, card)
        if not fixes:
            return [], "; ".join(errors)

        fixed_records: list[str] = []
        label_by_sel = {str(u["selector"]): str(u["label"]).rstrip(" *") for u in unfilled}

        for key, val in fixes.items():
            loc = page.locator(key).first if (key.startswith("#") or key.startswith("[") or key.startswith(".")) else None
            if loc is None or await loc.count() == 0:
                # Match by label inside unfilled
                matched_sel = next(
                    (
                        str(u["selector"])
                        for u in unfilled
                        if normalize_label(str(u["label"])) == normalize_label(key)
                    ),
                    "",
                )
                if matched_sel:
                    loc = page.locator(matched_sel).first
                    key = matched_sel

            if loc is None or await loc.count() == 0:
                continue

            tag = await loc.evaluate("el => el.tagName.toLowerCase()")
            applied = False
            if tag == "select":
                picked = await human_select_option(page, loc, val, fast_mode=fast)
                if picked:
                    val = picked
                    applied = True
            else:
                applied = await human_type(page, loc, val, fast_for_long_text=True, fast_mode=fast)

            if applied:
                human_lbl = label_by_sel.get(key, key)
                fixed_records.append(f"{human_lbl}={val}")

        if fixed_records:
            await click_submit_fn()
            await human_pause(0.05, 0.15, fast_mode=fast)
            remaining = await self._read_validation_errors(page)
            if not remaining:
                return fixed_records, ""
            return fixed_records, "; ".join(remaining)

        return [], "; ".join(errors)


# ---------------------------------------------------------------------------
# 1. Prom.ua Seller Cabinet Adapter
# ---------------------------------------------------------------------------
class PromAdapter(BaseMarketplaceAdapter):
    marketplace_name = "prom"

    async def autofill(
        self,
        page: Page,
        card: GeneratedCardData,
        settings: FieldFillSettings,
        gemini_engine: GeminiCardEngine,
        db: Database,
    ) -> AutofillResult:
        t0 = time.perf_counter()
        fast = is_fast_settings(settings.human_delay_min_sec, settings.human_delay_max_sec)
        filled: list[str] = []
        warnings: list[str] = []

        await self._prepare_page(page, settings, fast)

        if settings.fill_category and (card.category_id or card.category_hint):
            picked = await self._select_first_matching(
                page,
                ["#prom-category", "select[name='category']", "select[data-qaid='category_select']"],
                card.category_id or card.category_hint,
                fast,
            )
            if picked:
                filled.append("category")

        if settings.fill_title and card.title_uk:
            if await self._fill_first_matching(
                page,
                ["#prom-name-uk", "input[name='name_uk']", "input[data-qaid='product_name_input']", "input[name*='name' i]"],
                card.title_uk,
                fast,
                fast_for_long=False,
            ):
                filled.append("title_uk")

        if (settings.fill_Title_ru or settings.language == "uk_ru") and card.title_ru:
            if await self._fill_first_matching(
                page,
                ["#prom-name-ru", "input[name='name_ru']"],
                card.title_ru,
                fast,
                fast_for_long=False,
            ):
                filled.append("title_ru")

        if settings.fill_sku and card.sku:
            if await self._fill_first_matching(
                page,
                ["#prom-sku", "input[name='sku']", "input[data-qaid='product_sku_input']"],
                card.sku,
                fast,
                fast_for_long=False,
            ):
                filled.append("sku")

        if settings.fill_price and card.price is not None:
            price_str = str(int(card.price)) if float(card.price).is_integer() else f"{card.price:.2f}"
            if await self._fill_first_matching(
                page,
                ["#prom-price", "input[name='price']", "input[data-qaid='product_price_input']"],
                price_str,
                fast,
                fast_for_long=False,
            ):
                filled.append("price")

        if settings.fill_stock:
            desired_stock = "В наявності" if card.in_stock else "Немає в наявності"
            if await self._select_first_matching(
                page, ["#prom-presence", "select[name='presence']"], desired_stock, fast
            ):
                filled.append("stock")

        if settings.fill_description and (card.description_html_uk or card.description_uk):
            if await self._fill_description(
                page,
                ["#prom-description-rte", "[data-qaid='product_description'] [contenteditable='true']", "textarea[name*='description' i]"],
                card,
                prefer_plain=False,
                fast=fast,
            ):
                filled.append("description")

        if settings.fill_keywords and card.keywords_uk:
            kw_str = ", ".join(card.keywords_uk)
            if await self._fill_first_matching(
                page,
                ["#prom-keywords", "input[name='keywords']", "input[data-qaid='search_terms_input']"],
                kw_str,
                fast,
            ):
                filled.append("keywords")

        if settings.fill_specs:
            spec_filled, matched_groups = await self._fill_category_eyes_specs(
                page, card, container_selector="#prom-specs-section", fast=fast
            )
            filled.extend(spec_filled)

            # Add remaining custom specs via Prom's "+ Додати власну характеристику" button if present
            add_spec_btn = page.locator("#prom-add-spec-btn").first
            if await add_spec_btn.count() > 0:
                for k, v in card.specs.items():
                    k_grp = resolve_synonym_group(k)
                    k_norm = normalize_label(k)
                    if (k_grp and k_grp in matched_groups) or k_norm in matched_groups:
                        continue
                    await add_spec_btn.click()
                    rows = page.locator(".custom-spec-row")
                    last_row = rows.nth((await rows.count()) - 1)
                    await human_type(page, last_row.locator(".custom-spec-key"), k, fast_mode=fast)
                    await human_type(page, last_row.locator(".custom-spec-val"), v, fast_mode=fast)
                    filled.append(f"spec:{k}")

        if settings.fill_photos and card.local_images:
            if await self._upload_photos(
                page, ["#prom-photo-input", "input[type='file']"], card, settings
            ):
                filled.append("photos")

        if settings.save_mode == "fill_only_no_submit":
            return AutofillResult(
                success=True,
                marketplace="prom",
                saved_as="fill_only_no_submit",
                product_url=page.url,
                filled_fields=filled,
                warnings=warnings,
                duration_sec=round(time.perf_counter() - t0, 3),
            )

        async def _click_save() -> bool:
            btn_sels = (
                ["#prom-publish", "button[data-save-mode='publish']", "button:has-text('Опублікувати')"]
                if settings.save_mode == "publish"
                else ["#prom-save-draft", "button[data-save-mode='draft']", "button:has-text('чернетк')"]
            )
            for s in btn_sels:
                b = page.locator(s).first
                if await b.count() > 0:
                    await human_scroll_to(page, b, fast_mode=fast)
                    await b.click()
                    return True
            return False

        await _click_save()
        await human_pause(0.05, 0.15, fast_mode=fast)
        fixed_errs, rem_err = await self._self_heal_if_needed(
            page, card, settings, gemini_engine, _click_save, fast
        )

        return AutofillResult(
            success=(rem_err == ""),
            marketplace="prom",
            saved_as=settings.save_mode,
            product_url=page.url,
            filled_fields=filled,
            warnings=warnings,
            validation_errors_fixed=fixed_errs,
            error=rem_err,
            duration_sec=round(time.perf_counter() - t0, 3),
        )


# ---------------------------------------------------------------------------
# 2. Rozetka Seller Cabinet Adapter (Dynamic AJAX Specs + Self-Healing Rescue)
# ---------------------------------------------------------------------------
class RozetkaAdapter(BaseMarketplaceAdapter):
    marketplace_name = "rozetka"

    async def autofill(
        self,
        page: Page,
        card: GeneratedCardData,
        settings: FieldFillSettings,
        gemini_engine: GeminiCardEngine,
        db: Database,
    ) -> AutofillResult:
        t0 = time.perf_counter()
        fast = is_fast_settings(settings.human_delay_min_sec, settings.human_delay_max_sec)
        filled: list[str] = []
        warnings: list[str] = []

        await self._prepare_page(page, settings, fast)

        # 1. Pick Rozetka category first so dynamic AJAX characteristic <select>/<input> fields render!
        if settings.fill_category and (card.category_id or card.category_hint):
            picked = await self._select_first_matching(
                page,
                ["#rz-category", "select[name='category_id']", "select[name*='category' i]"],
                card.category_id or card.category_hint,
                fast,
            )
            if picked:
                filled.append("category")
                # Wait for dynamic category parameters to mount in `#rz-dynamic-specs`
                try:
                    await page.wait_for_selector(
                        "#rz-dynamic-specs select, #rz-dynamic-specs input",
                        timeout=1500,
                    )
                except Exception:
                    await asyncio.sleep(0.08)

        # 2. Core Rozetka product fields
        if settings.fill_title and card.title_uk:
            if await self._fill_first_matching(
                page,
                ["#rz-title-uk", "input[name='title_uk']", "input[placeholder*='Назва товару' i]"],
                card.title_uk,
                fast,
                fast_for_long=False,
            ):
                filled.append("title_uk")

        if (settings.fill_Title_ru or settings.language == "uk_ru") and card.title_ru:
            if await self._fill_first_matching(
                page, ["#rz-title-ru", "input[name='title_ru']"], card.title_ru, fast, fast_for_long=False
            ):
                filled.append("title_ru")

        if settings.fill_specs and card.brand:
            if await self._fill_first_matching(
                page, ["#rz-brand", "input[name='brand']"], card.brand, fast, fast_for_long=False
            ):
                filled.append("brand")

        if settings.fill_sku and card.sku:
            if await self._fill_first_matching(
                page, ["#rz-sku", "input[name='article']", "input[name='sku']"], card.sku, fast, fast_for_long=False
            ):
                filled.append("sku")

        if settings.fill_price and card.price is not None:
            price_str = str(int(card.price)) if float(card.price).is_integer() else f"{card.price:.2f}"
            if await self._fill_first_matching(
                page, ["#rz-price", "input[name='price']"], price_str, fast, fast_for_long=False
            ):
                filled.append("price")

        if settings.fill_stock:
            avail_label = "В наявності" if card.in_stock else "Немає в наявності"
            if await self._select_first_matching(
                page, ["#rz-availability", "select[name='availability']"], avail_label, fast
            ):
                filled.append("stock")

        if settings.fill_description and (card.description_html_uk or card.description_uk):
            if await self._fill_description(
                page,
                ["#rz-description-editor", "[contenteditable='true']", "textarea[name*='description' i]"],
                card,
                prefer_plain=False,
                fast=fast,
            ):
                filled.append("description")

        if settings.fill_keywords and card.keywords_uk:
            if await self._fill_first_matching(
                page, ["#rz-keywords", "input[name='keywords']"], ", ".join(card.keywords_uk), fast
            ):
                filled.append("keywords")

        # 3. Category Eyes: inspect dynamic Rozetka category fields & match at 0 AI tokens!
        if settings.fill_specs:
            spec_filled, _ = await self._fill_category_eyes_specs(
                page, card, container_selector="#rz-dynamic-specs", fast=fast
            )
            filled.extend(spec_filled)

        # 4. Upload photos
        if settings.fill_photos and card.local_images:
            if await self._upload_photos(page, ["#rz-photos", "input[type='file']"], card, settings):
                filled.append("photos")

        if settings.save_mode == "fill_only_no_submit":
            return AutofillResult(
                success=True,
                marketplace="rozetka",
                saved_as="fill_only_no_submit",
                product_url=page.url,
                filled_fields=filled,
                warnings=warnings,
                duration_sec=round(time.perf_counter() - t0, 3),
            )

        async def _click_save() -> bool:
            btn_sels = (
                ["#btn-publish", "button[data-save-mode='publish']", "button:has-text('Опублікувати')"]
                if settings.save_mode == "publish"
                else ["#btn-save-draft", "button[data-save-mode='draft']", "button:has-text('чернетк')"]
            )
            for s in btn_sels:
                b = page.locator(s).first
                if await b.count() > 0:
                    await human_scroll_to(page, b, fast_mode=fast)
                    await b.click()
                    return True
            return False

        await _click_save()
        await human_pause(0.05, 0.15, fast_mode=fast)

        # 5. Self-Healing Rescue Loop (e.g. catches missing mandatory 'Гарантія', fills '12 місяців', re-saves!)
        fixed_errs, rem_err = await self._self_heal_if_needed(
            page, card, settings, gemini_engine, _click_save, fast
        )

        return AutofillResult(
            success=(rem_err == ""),
            marketplace="rozetka",
            saved_as=settings.save_mode,
            product_url=page.url,
            filled_fields=filled,
            warnings=warnings,
            validation_errors_fixed=fixed_errs,
            error=rem_err,
            duration_sec=round(time.perf_counter() - t0, 3),
        )


# ---------------------------------------------------------------------------
# 3. OLX Ukraine Business Adapter (Plain-Text Description + Rubric Params)
# ---------------------------------------------------------------------------
class OlxAdapter(BaseMarketplaceAdapter):
    marketplace_name = "olx"

    async def autofill(
        self,
        page: Page,
        card: GeneratedCardData,
        settings: FieldFillSettings,
        gemini_engine: GeminiCardEngine,
        db: Database,
    ) -> AutofillResult:
        t0 = time.perf_counter()
        fast = is_fast_settings(settings.human_delay_min_sec, settings.human_delay_max_sec)
        filled: list[str] = []
        warnings: list[str] = []

        await self._prepare_page(page, settings, fast)

        if settings.fill_category and (card.category_id or card.category_hint):
            if await self._select_first_matching(
                page, ["#olx-category", "select[name='category']"], card.category_id or card.category_hint, fast
            ):
                filled.append("category")

        if settings.fill_title and card.title_uk:
            if await self._fill_first_matching(
                page,
                ["#olx-title", "input[name='title']", "textarea[name='title']"],
                card.title_uk[:120],
                fast,
                fast_for_long=False,
            ):
                filled.append("title_uk")

        if settings.fill_description and card.description_uk:
            if await self._fill_description(
                page,
                ["#olx-description", "textarea[name='description']", "textarea"],
                card,
                prefer_plain=True,
                fast=fast,
            ):
                filled.append("description")

        if settings.fill_price and card.price is not None:
            price_str = str(int(round(card.price)))
            if await self._fill_first_matching(
                page, ["#olx-price", "input[name='price']", "input[data-testid='price-input']"], price_str, fast, fast_for_long=False
            ):
                filled.append("price")

        if settings.fill_sku and card.sku:
            if await self._fill_first_matching(
                page, ["#olx-sku", "input[name='external_sku']"], card.sku, fast, fast_for_long=False
            ):
                filled.append("sku")

        if settings.fill_specs:
            spec_filled, _ = await self._fill_category_eyes_specs(
                page, card, container_selector="#olx-params-section", fast=fast
            )
            filled.extend(spec_filled)

        if settings.fill_photos and card.local_images:
            if await self._upload_photos(page, ["#olx-photos", "input[type='file']"], card, settings):
                filled.append("photos")

        if settings.save_mode == "fill_only_no_submit":
            return AutofillResult(
                success=True,
                marketplace="olx",
                saved_as="fill_only_no_submit",
                product_url=page.url,
                filled_fields=filled,
                warnings=warnings,
                duration_sec=round(time.perf_counter() - t0, 3),
            )

        async def _click_save() -> bool:
            btn_sels = (
                ["#olx-publish", "button[data-save-mode='publish']", "button:has-text('Опублікувати')"]
                if settings.save_mode == "publish"
                else ["#olx-save-draft", "button[data-save-mode='draft']", "button:has-text('чернетк')"]
            )
            for s in btn_sels:
                b = page.locator(s).first
                if await b.count() > 0:
                    await human_scroll_to(page, b, fast_mode=fast)
                    await b.click()
                    return True
            return False

        await _click_save()
        await human_pause(0.05, 0.15, fast_mode=fast)
        fixed_errs, rem_err = await self._self_heal_if_needed(
            page, card, settings, gemini_engine, _click_save, fast
        )

        return AutofillResult(
            success=(rem_err == ""),
            marketplace="olx",
            saved_as=settings.save_mode,
            product_url=page.url,
            filled_fields=filled,
            warnings=warnings,
            validation_errors_fixed=fixed_errs,
            error=rem_err,
            duration_sec=round(time.perf_counter() - t0, 3),
        )


# ---------------------------------------------------------------------------
# 4. Universal Smart Mapper & Хорошоп / OpenCart Adapter (0-Token Cached DOM Map)
# ---------------------------------------------------------------------------
class UniversalSmartMapper(BaseMarketplaceAdapter):
    marketplace_name = "universal"

    @staticmethod
    async def _summarize_dom_inputs(page: Page) -> list[dict[str, Any]]:
        return await page.evaluate(
            """() => {
                const items = [];
                let uid = 1;
                document.querySelectorAll('input, select, textarea, [contenteditable="true"], button').forEach(el => {
                    const tag = el.tagName.toLowerCase();
                    const type = (el.getAttribute('type') || '').toLowerCase();
                    if (type === 'hidden') return;
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden') return;

                    let selector = '';
                    if (el.id) {
                        selector = '#' + CSS.escape(el.id);
                    } else if (el.name && document.querySelectorAll(`[name="${CSS.escape(el.name)}"]`).length === 1) {
                        selector = `${tag}[name="${CSS.escape(el.name)}"]`;
                    } else {
                        const key = 'dws_uni_' + (uid++);
                        el.setAttribute('data-dws-uni', key);
                        selector = `[data-dws-uni="${key}"]`;
                    }

                    let label = '';
                    if (el.id) {
                        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                        if (l) label = (l.textContent || '').trim();
                    }
                    if (!label) {
                        const wrap = el.closest('.field, .form-group, label');
                        if (wrap) {
                            const l2 = wrap.querySelector('label');
                            if (l2) label = (l2.textContent || '').trim();
                        }
                    }

                    const inSpecs = Boolean(
                        el.closest('[data-section="specs"], #hs-specs-box, [id*="spec" i], [class*="spec" i]') ||
                        (el.dataset && el.dataset.specLabel)
                    );

                    items.push({
                        selector: selector,
                        tag: tag,
                        type: type,
                        id: el.id || '',
                        name: el.getAttribute('name') || '',
                        label: label,
                        placeholder: el.getAttribute('placeholder') || '',
                        contenteditable: Boolean(el.isContentEditable),
                        data_save_mode: (el.dataset && el.dataset.saveMode) ? el.dataset.saveMode : '',
                        text: tag === 'button' ? (el.textContent || '').trim().slice(0, 60) : '',
                        in_specs_section: inSpecs
                    });
                });
                return items;
            }"""
        )

    def _derive_domain_key(self, page_url: str, marketplace: str) -> str:
        parsed = urlparse(page_url or "")
        if parsed.netloc:
            if "/sandbox/" in parsed.path:
                return f"{parsed.netloc}{parsed.path}".lower()
            return parsed.netloc.lower()
        return f"local.{marketplace.lower()}"

    async def autofill(
        self,
        page: Page,
        card: GeneratedCardData,
        settings: FieldFillSettings,
        gemini_engine: GeminiCardEngine,
        db: Database,
    ) -> AutofillResult:
        t0 = time.perf_counter()
        mp_label = self.marketplace_name
        fast = is_fast_settings(settings.human_delay_min_sec, settings.human_delay_max_sec)
        filled: list[str] = []
        warnings: list[str] = []

        await self._prepare_page(page, settings, fast)

        summary = await self._summarize_dom_inputs(page)
        domain_key = self._derive_domain_key(page.url, mp_label)
        mapping = await gemini_engine.map_unknown_dom_fields(domain_key, summary)

        if settings.fill_category and (card.category_id or card.category_hint) and mapping.get("category"):
            if await self._select_first_matching(
                page, [mapping["category"]], card.category_id or card.category_hint, fast
            ):
                filled.append("category")

        if settings.fill_title and card.title_uk and mapping.get("title_uk"):
            if await self._fill_first_matching(
                page, [mapping["title_uk"]], card.title_uk, fast, fast_for_long=False
            ):
                filled.append("title_uk")

        if (settings.fill_Title_ru or settings.language == "uk_ru") and card.title_ru and mapping.get("title_ru"):
            if await self._fill_first_matching(
                page, [mapping["title_ru"]], card.title_ru, fast, fast_for_long=False
            ):
                filled.append("title_ru")

        if settings.fill_sku and card.sku and mapping.get("sku"):
            if await self._fill_first_matching(page, [mapping["sku"]], card.sku, fast, fast_for_long=False):
                filled.append("sku")

        if settings.fill_price and card.price is not None and mapping.get("price"):
            price_str = str(int(card.price)) if float(card.price).is_integer() else f"{card.price:.2f}"
            if await self._fill_first_matching(page, [mapping["price"]], price_str, fast, fast_for_long=False):
                filled.append("price")

        if settings.fill_stock and mapping.get("stock"):
            stock_sel = mapping["stock"]
            loc = page.locator(stock_sel).first
            if await loc.count() > 0:
                tag = await loc.evaluate("el => el.tagName.toLowerCase()")
                if tag == "select":
                    lbl = "В наявності" if card.in_stock else "Немає в наявності"
                    if await human_select_option(page, loc, lbl, fast_mode=fast):
                        filled.append("stock")
                else:
                    if await human_type(page, loc, "15" if card.in_stock else "0", fast_mode=fast):
                        filled.append("stock")

        if settings.fill_specs and card.brand and mapping.get("brand"):
            if await self._fill_first_matching(page, [mapping["brand"]], card.brand, fast, fast_for_long=False):
                filled.append("brand")

        if settings.fill_keywords and card.keywords_uk and mapping.get("keywords"):
            if await self._fill_first_matching(page, [mapping["keywords"]], ", ".join(card.keywords_uk), fast):
                filled.append("keywords")

        if settings.fill_description and (card.description_html_uk or card.description_uk) and mapping.get("description"):
            if await self._fill_description(
                page, [mapping["description"]], card, prefer_plain=False, fast=fast
            ):
                filled.append("description")

        if settings.fill_specs:
            spec_filled, _ = await self._fill_category_eyes_specs(
                page, card, container_selector="", fast=fast
            )
            filled.extend(spec_filled)

        if settings.fill_photos and card.local_images:
            photo_sels = [mapping["photo_input"]] if mapping.get("photo_input") else []
            photo_sels.append("input[type='file']")
            if await self._upload_photos(page, photo_sels, card, settings):
                filled.append("photos")

        if settings.save_mode == "fill_only_no_submit":
            return AutofillResult(
                success=True,
                marketplace=mp_label,
                saved_as="fill_only_no_submit",
                product_url=page.url,
                filled_fields=filled,
                warnings=warnings,
                duration_sec=round(time.perf_counter() - t0, 3),
            )

        async def _click_save() -> bool:
            mapped_btn = (
                mapping.get("publish_btn")
                if settings.save_mode == "publish"
                else mapping.get("save_draft_btn") or mapping.get("publish_btn")
            )
            btn_sels = [mapped_btn] if mapped_btn else []
            if settings.save_mode == "publish":
                btn_sels.extend(["button[data-save-mode='publish']", "button:has-text('Опублікувати')", "button[type='submit']"])
            else:
                btn_sels.extend(["button[data-save-mode='draft']", "button:has-text('чернетк')", "button:has-text('Зберегти')"])

            for s in btn_sels:
                if not s:
                    continue
                b = page.locator(s).first
                if await b.count() > 0:
                    await human_scroll_to(page, b, fast_mode=fast)
                    await b.click()
                    return True
            return False

        await _click_save()
        await human_pause(0.05, 0.15, fast_mode=fast)
        fixed_errs, rem_err = await self._self_heal_if_needed(
            page, card, settings, gemini_engine, _click_save, fast
        )

        return AutofillResult(
            success=(rem_err == ""),
            marketplace=mp_label,
            saved_as=settings.save_mode,
            product_url=page.url,
            filled_fields=filled,
            warnings=warnings,
            validation_errors_fixed=fixed_errs,
            error=rem_err,
            duration_sec=round(time.perf_counter() - t0, 3),
        )


class HoroshopAdapter(UniversalSmartMapper):
    """Хорошоп CMS Admin Adapter powered by UniversalSmartMapper + 0-token SQLite DOM caching."""
    marketplace_name = "horoshop"


class BiglAdapter(UniversalSmartMapper):
    """Bigl.ua (EVO / Prom ecosystem) seller cabinet adapter with Category Eyes & DOM caching."""
    marketplace_name = "bigl"


class ZakupkaAdapter(UniversalSmartMapper):
    """Zakupka.com seller cabinet adapter with dynamic Category Eyes specs, keywords & rich-text."""
    marketplace_name = "zakupka"


# ---------------------------------------------------------------------------
# Unified Dispatcher
# ---------------------------------------------------------------------------
def get_marketplace_adapter(marketplace: str) -> BaseMarketplaceAdapter:
    mp = (marketplace or "universal").strip().lower()
    if mp == "prom":
        return PromAdapter()
    if mp == "rozetka":
        return RozetkaAdapter()
    if mp == "olx":
        return OlxAdapter()
    if mp == "horoshop":
        return HoroshopAdapter()
    if mp == "bigl":
        return BiglAdapter()
    if mp == "zakupka":
        return ZakupkaAdapter()
    adapter = UniversalSmartMapper()
    adapter.marketplace_name = mp or "universal"
    return adapter


async def autofill_product_on_page(
    page: Page,
    card: GeneratedCardData,
    marketplace: str,
    settings: FieldFillSettings,
    gemini_engine: GeminiCardEngine,
    db: Database,
) -> AutofillResult:
    """
    Unified entrypoint for filling 1 product card onto any open seller cabinet page.
    Routes to PromAdapter, RozetkaAdapter, OlxAdapter, HoroshopAdapter, or UniversalSmartMapper.
    """
    adapter = get_marketplace_adapter(marketplace)
    return await adapter.autofill(
        page=page,
        card=card,
        settings=settings,
        gemini_engine=gemini_engine,
        db=db,
    )
