/**
 * CartoApp Visual Live Autofill Engine v2.2.0 — Real-Form, Universal Translator & Rubric Tree Engine.
 * Deeply tailored for Zakupka.com AND works universally across Prom.ua, Rozetka,
 * Bigl.ua, OLX, Хорошоп, OpenCart, and custom seller cabinets.
 *
 * Features:
 * - Universal Translator Bridge (TRANSLATE_TEXT) for strict RU validation & multilingual sites (EN/PL/DE/FR/ES/CS/RO)
 * - Strict No-Fake-Data policy: empty SKU, MPN, GTIN, Stock, Packaging, and unknown optional specs remain untouched
 * - Account tariff/plan detection (Free vs Paid) + automatic paywall modal safety
 * - Full «Основне» coverage: Тип toggle/radio, Код товару isolation, Bilingual/Multilingual Title & Description
 *   (including ☐ Опис російською мовою checkbox), Price + Zakupka 5-row Wholesale + Min Order Qty,
 *   Deep Rubric Engine (Автопідбір + Search + Multi-Level Category Tree up to 5 levels) + ALL Category Filters,
 *   Folder modal/select + creation, Segmented Availability, Single-upload Photos
 * - Full «Додаткове» tab & Paid-plan tabs («Мета-теги», «Інструкції», «Супутні товари»)
 * - 3-attempt Active Error Detection & Self-Healing Save Verification Loop
 */
(function () {
  'use strict';

  function sleep(ms) {
    return new Promise((resolve, reject) => {
      if (window.__cartoAppCancelled) {
        reject(new Error('CANCELLED_BY_USER'));
        return;
      }
      const step = 100;
      let elapsed = 0;
      function tick() {
        if (window.__cartoAppCancelled) {
          reject(new Error('CANCELLED_BY_USER'));
          return;
        }
        if (elapsed >= ms) {
          resolve();
          return;
        }
        const wait = Math.min(step, ms - elapsed);
        elapsed += wait;
        setTimeout(tick, wait);
      }
      tick();
    });
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function getAllDocs() {
    const docs = [document];
    try {
      const iframes = Array.from(document.querySelectorAll('iframe'));
      for (const ifr of iframes) {
        try {
          const d = ifr.contentDocument || (ifr.contentWindow && ifr.contentWindow.document);
          if (d && d.body && !docs.includes(d)) {
            docs.push(d);
          }
        } catch (_e) {
          // Cross-origin iframe
        }
      }
    } catch (_e) {}
    return docs;
  }

  function queryAllDeep(selector, root) {
    const out = [];
    if (root && typeof root.querySelectorAll === 'function') {
      try {
        const list = root.querySelectorAll(selector);
        for (const el of list) out.push(el);
      } catch (_e) {}
      return out;
    }
    for (const doc of getAllDocs()) {
      try {
        const list = doc.querySelectorAll(selector);
        for (const el of list) out.push(el);
      } catch (_e) {}
    }
    return out;
  }

  function isVisible(el) {
    if (!el || !el.ownerDocument) return false;
    if (el.closest && el.closest('#__cartoapp_live_hud')) return false;
    const win = el.ownerDocument.defaultView || window;
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const style = win.getComputedStyle(cur);
      if (!style || style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) === 0) {
        return false;
      }
      cur = cur.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 2 && rect.height > 2;
  }

  function showHud(title, subtitle, tone = 'info') {
    let hud = document.getElementById('__cartoapp_live_hud');
    if (!hud) {
      hud = document.createElement('div');
      hud.id = '__cartoapp_live_hud';
      Object.assign(hud.style, {
        position: 'fixed',
        right: '20px',
        bottom: '20px',
        zIndex: '2147483647',
        minWidth: '310px',
        maxWidth: '430px',
        background: '#0f172a',
        color: '#ffffff',
        borderRadius: '16px',
        padding: '14px 18px',
        boxShadow: '0 16px 40px rgba(0,0,0,0.35)',
        border: '2px solid #0080ff',
        fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
        fontSize: '13px',
        lineHeight: '1.45',
      });
      document.body.appendChild(hud);
    }
    const borderColor =
      tone === 'ok' ? '#10b981' : tone === 'warn' ? '#f59e0b' : tone === 'err' ? '#ef4444' : '#0080ff';
    hud.style.borderColor = borderColor;
    hud.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:4px;">
        <div style="font-weight:700;font-size:13px;color:#38bdf8;">CartoApp v2.2 · Живе заповнення</div>
        <button id="__cartoapp_hud_close" style="background:none;border:none;color:#94a3b8;cursor:pointer;font-size:15px;padding:0 4px;">✕</button>
      </div>
      <div style="font-weight:600;color:#fff;margin-bottom:2px;">${escapeHtml(title)}</div>
      <div style="color:#cbd5e1;font-size:12px;">${escapeHtml(subtitle)}</div>
    `;
    const btn = document.getElementById('__cartoapp_hud_close');
    if (btn) btn.onclick = () => hud.remove();
  }

  function highlightEl(el) {
    try {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const prevOutline = el.style.outline;
      const prevTransition = el.style.transition;
      el.style.transition = 'outline 0.2s ease';
      el.style.outline = '3px solid #0080ff';
      setTimeout(() => {
        el.style.outline = prevOutline;
        el.style.transition = prevTransition;
      }, 1200);
    } catch (_e) {}
  }

  function setNativeValue(el, value) {
    const valStr = String(value ?? '');
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const proto =
      el.tagName === 'TEXTAREA'
        ? win.HTMLTextAreaElement.prototype
        : el.tagName === 'SELECT'
        ? win.HTMLSelectElement.prototype
        : win.HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && typeof desc.set === 'function') {
      desc.set.call(el, valStr);
    } else {
      el.value = valStr;
    }
    el.dispatchEvent(new win.Event('focus', { bubbles: true }));
    el.dispatchEvent(new win.Event('input', { bubbles: true }));
    el.dispatchEvent(new win.Event('change', { bubbles: true }));
    el.dispatchEvent(new win.Event('blur', { bubbles: true }));
  }

  function setCheckboxState(el, wantChecked) {
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const target = Boolean(wantChecked);
    if (el.checked === target) {
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
      return;
    }
    highlightEl(el);
    el.click();
    if (el.checked !== target) {
      const desc = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked');
      if (desc && typeof desc.set === 'function') {
        desc.set.call(el, target);
      } else {
        el.checked = target;
      }
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
    }
  }

  function setRadioChecked(el) {
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    highlightEl(el);
    el.click();
    if (!el.checked) {
      const desc = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked');
      if (desc && typeof desc.set === 'function') {
        desc.set.call(el, true);
      } else {
        el.checked = true;
      }
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
    }
  }

  function clickLikeHuman(el) {
    if (!el) return;
    highlightEl(el);
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    try {
      el.dispatchEvent(new win.MouseEvent('mousedown', { bubbles: true, cancelable: true }));
      el.dispatchEvent(new win.MouseEvent('mouseup', { bubbles: true, cancelable: true }));
    } catch (_e) {}
    el.click();
  }

  function askBackground(message) {
    return new Promise((resolve) => {
      try {
        if (typeof chrome !== 'undefined' && chrome.runtime && typeof chrome.runtime.sendMessage === 'function') {
          chrome.runtime.sendMessage(message, (resp) => {
            if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.lastError) {
              resolve({ ok: false, error: chrome.runtime.lastError.message });
              return;
            }
            resolve(resp || { ok: false });
          });
          return;
        }
      } catch (err) {
        resolve({ ok: false, error: String(err) });
        return;
      }
      resolve({ ok: false, error: 'chrome.runtime unavailable' });
    });
  }

  const translationCache = new Map();

  function hasUkrainianChars(s) {
    return /[\u0456\u0457\u0454\u0491\u0406\u0407\u0404\u0490]/.test(String(s || ''));
  }

  function stripHtmlToPlain(html) {
    return String(html || '')
      .replace(/<\s*br\s*\/?>/gi, '\n')
      .replace(/<\/(p|div|li|h[1-6])>/gi, '\n')
      .replace(/<[^>]+>/g, '')
      .replace(/&nbsp;/gi, ' ')
      .replace(/&amp;/gi, '&')
      .replace(/&lt;/gi, '<')
      .replace(/&gt;/gi, '>')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }

  async function requestTranslation(text, targetLang, isHtml = false) {
    const src = String(text || '').trim();
    if (!src) return '';
    const lang = String(targetLang || 'ru').toLowerCase().trim();
    const cacheKey = `${lang}|${isHtml ? '1' : '0'}|${src}`;
    if (translationCache.has(cacheKey)) {
      return translationCache.get(cacheKey);
    }
    const resp = await askBackground({
      type: 'TRANSLATE_TEXT',
      text: src,
      target_lang: lang,
      is_html: Boolean(isHtml),
    });
    const out = resp && resp.ok !== false && typeof resp.translated === 'string' ? resp.translated.trim() : '';
    if (out) {
      translationCache.set(cacheKey, out);
      return out;
    }
    return '';
  }

  async function ensureRussianText(primaryRu, fallbackUk, isHtml = false) {
    const ruStr = String(primaryRu || '').trim();
    const ukStr = String(fallbackUk || '').trim();
    if (ruStr && !hasUkrainianChars(ruStr)) {
      return ruStr;
    }
    const source = ruStr || ukStr;
    if (!source) return '';
    const translated = await requestTranslation(source, 'ru', isHtml);
    if (translated) return translated;
    return source;
  }

  function detectExtraLanguage(ctx, el) {
    const dataLang = String((el && el.getAttribute && el.getAttribute('data-lang')) || '')
      .toLowerCase()
      .trim();
    const supported = ['en', 'pl', 'de', 'fr', 'es', 'cs', 'ro'];
    if (dataLang === 'cz') return 'cs';
    if (supported.includes(dataLang)) return dataLang;

    const s = String(ctx || '').toLowerCase();
    if (/(\(\s*en\s*\)|_en\b|\[en\]|-en\b|\benglish\b|англ)/i.test(s)) return 'en';
    if (/(\(\s*pl\s*\)|_pl\b|\[pl\]|-pl\b|\bpolski\b|польськ)/i.test(s)) return 'pl';
    if (/(\(\s*de\s*\)|_de\b|\[de\]|-de\b|\bdeutsch\b|німецьк)/i.test(s)) return 'de';
    if (/(\(\s*fr\s*\)|_fr\b|\[fr\]|-fr\b|\bfrançais\b|\bfrench\b|французьк)/i.test(s)) return 'fr';
    if (/(\(\s*es\s*\)|_es\b|\[es\]|-es\b|\bespañol\b|\bspanish\b|іспанськ)/i.test(s)) return 'es';
    if (/(\(\s*(cs|cz)\s*\)|_(cs|cz)\b|\[(cs|cz)\]|-(cs|cz)\b|\bčeština\b|\bczech\b|чеськ)/i.test(s)) return 'cs';
    if (/(\(\s*ro\s*\)|_ro\b|\[ro\]|-ro\b|\bromână\b|\bromanian\b|румунськ)/i.test(s)) return 'ro';
    return '';
  }

  function isSafeLabelSibling(node) {
    if (!node || node.nodeType !== 1) return false;
    const tag = node.tagName;
    if (/^(H[1-6]|INPUT|SELECT|TEXTAREA|BUTTON|FORM|TABLE|UL|OL)$/.test(tag)) return false;
    if (
      node.classList &&
      (node.classList.contains('field') ||
        node.classList.contains('form-group') ||
        node.classList.contains('panel') ||
        node.classList.contains('card'))
    ) {
      return false;
    }
    if (node.querySelector && node.querySelector('input, select, textarea')) return false;
    const txt = (node.innerText || node.textContent || '').trim();
    return txt.length > 0 && txt.length <= 90;
  }

  function countFormControls(container) {
    if (!container || !container.querySelectorAll) return 0;
    return container.querySelectorAll(
      'input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="submit"]):not([type="button"]), select, textarea'
    ).length;
  }

  function getTightFieldContext(el) {
    const doc = el.ownerDocument || document;
    const parts = [
      el.getAttribute('name') || '',
      el.getAttribute('id') || '',
      el.getAttribute('placeholder') || '',
      el.getAttribute('aria-label') || '',
      el.getAttribute('data-testid') || '',
      el.getAttribute('data-name') || '',
      el.getAttribute('data-spec-label') || '',
      el.getAttribute('data-lang') || '',
      el.getAttribute('title') || '',
    ];
    if (el.id) {
      try {
        const lbl = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl) parts.push(lbl.innerText || lbl.textContent || '');
      } catch (_e) {}
    }
    const parentLabel = el.closest && el.closest('label');
    if (parentLabel) parts.push(parentLabel.innerText || parentLabel.textContent || '');

    const prev = el.previousElementSibling;
    if (isSafeLabelSibling(prev)) {
      parts.push(prev.innerText || prev.textContent || '');
    }
    if (el.parentElement && countFormControls(el.parentElement) <= 1 && el.parentElement.previousElementSibling) {
      const pprev = el.parentElement.previousElementSibling;
      if (isSafeLabelSibling(pprev)) {
        parts.push(pprev.innerText || pprev.textContent || '');
      }
    }

    const fieldBox = el.closest && el.closest('.field, .form-group, .b-input, [class*="field"], tr');
    if (fieldBox && countFormControls(fieldBox) <= 1) {
      const lblEl = fieldBox.querySelector('label, th, .label, [class*="label"], [class*="caption"]');
      if (lblEl && lblEl !== el && !lblEl.contains(el)) {
        parts.push((lblEl.innerText || lblEl.textContent || '').slice(0, 100));
      }
    }
    return parts.join(' ').replace(/\s+/g, ' ').trim().toLowerCase();
  }

  function getFieldContext(el) {
    return getTightFieldContext(el);
  }

  function getCleanFieldLabel(el) {
    const doc = el.ownerDocument || document;
    const explicit = el.getAttribute('data-spec-label');
    if (explicit && explicit.trim()) return explicit.trim();

    if (el.id) {
      try {
        const lbl = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl) {
          const txt = (lbl.innerText || lbl.textContent || '').replace(/\*/g, '').replace(/\s+/g, ' ').trim();
          if (txt && txt.length <= 90) return txt;
        }
      } catch (_e) {}
    }
    const parentLabel = el.closest && el.closest('label');
    if (parentLabel) {
      const txt = (parentLabel.innerText || parentLabel.textContent || '').replace(/\*/g, '').replace(/\s+/g, ' ').trim();
      if (txt && txt.length <= 90) return txt;
    }
    const row = el.closest && el.closest('.field, .form-group, tr, [class*="field"], [class*="spec"], [class*="param"]');
    if (row) {
      const lbl = row.querySelector('label, th, .label, [class*="label"]');
      if (lbl && lbl !== el) {
        const txt = (lbl.innerText || lbl.textContent || '').replace(/\*/g, '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length <= 90) return txt;
      }
    }
    return (
      el.getAttribute('aria-label') ||
      el.getAttribute('placeholder') ||
      el.getAttribute('name') ||
      el.id ||
      ''
    )
      .replace(/\*/g, '')
      .trim();
  }

  function getVisibleTextInputs(root) {
    return queryAllDeep(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]):not([type="search"])',
      root
    ).filter((el) => isVisible(el) && !el.disabled && !el.readOnly);
  }

  function findBestInput(matchFn, excludeFn, root) {
    const inputs = getVisibleTextInputs(root);
    for (const el of inputs) {
      const ctx = getFieldContext(el);
      if (excludeFn && excludeFn(ctx, el)) continue;
      if (matchFn(ctx, el)) return el;
    }
    return null;
  }

  function scoreTextMatch(optionText, targetText) {
    const opt = String(optionText || '').toLowerCase().trim();
    const tgt = String(targetText || '').toLowerCase().trim();
    if (!opt || !tgt) return 0;
    if (opt === tgt) return 100;
    let score = 0;
    if (opt.includes(tgt) || tgt.includes(opt)) score += 60;
    const tokens = tgt.split(/[\s,;/()\-]+/).filter((t) => t.length >= 2);
    for (const tk of tokens) {
      if (opt.includes(tk)) score += 16;
    }
    return score;
  }

  function selectBestOption(selEl, targetText, minScore = 15) {
    if (!selEl || selEl.tagName !== 'SELECT' || !selEl.options.length) return false;
    const targets = Array.isArray(targetText) ? targetText : [targetText];
    let bestOpt = null;
    let bestScore = 0;

    for (const opt of Array.from(selEl.options)) {
      const val = (opt.value || '').trim();
      const txt = (opt.textContent || '').toLowerCase().trim();
      if (!val || /^(--|—|оберіть|виберіть|выберите|не обрано|не выбрано)/i.test(txt)) continue;
      for (const rawT of targets) {
        if (!rawT) continue;
        const tgt = String(rawT).toLowerCase().trim();
        if (txt === tgt || val.toLowerCase() === tgt) {
          bestOpt = opt;
          bestScore = 120;
          break;
        }
        const s = Math.max(scoreTextMatch(txt, tgt), scoreTextMatch(val, tgt));
        if (s > bestScore) {
          bestScore = s;
          bestOpt = opt;
        }
      }
      if (bestScore >= 120) break;
    }

    if (!bestOpt || bestScore < minScore) return false;
    highlightEl(selEl);
    setNativeValue(selEl, bestOpt.value);
    return true;
  }

  function base64ToFile(photoObj) {
    const bin = atob(photoObj.b64);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return new File([arr], photoObj.name || 'photo.jpg', { type: photoObj.mime || 'image/jpeg' });
  }

  // =========================================================================
  // 1. ACCOUNT PLAN / TARIFF DETECTION & TAB NAVIGATION
  // =========================================================================

  function findTabElement(patterns) {
    const candidates = queryAllDeep(
      '[role="tab"], .nav-tabs a, .nav-tabs button, .tabs a, .tabs button, .tab-btn, [data-tab], [data-toggle="tab"], .b-tabs a, .b-tabs button, .b-tabs li, nav button, nav a'
    ).filter(isVisible);

    for (const rx of patterns) {
      const hit = candidates.find((el) => {
        const txt = (el.innerText || el.textContent || '').replace(/🔒/g, '').replace(/\s+/g, ' ').trim();
        return txt.length > 0 && txt.length <= 40 && rx.test(txt);
      });
      if (hit) return hit;
    }
    return null;
  }

  function isTabLocked(tabEl) {
    if (!tabEl) return false;
    if (tabEl.disabled || tabEl.getAttribute('aria-disabled') === 'true') return true;
    if (tabEl.getAttribute('data-locked') === 'true' || tabEl.dataset.locked === 'true') return true;
    const cls = String(tabEl.className || '').toLowerCase();
    if (/(locked|disabled|paywall|pro-only|upgrade)/.test(cls)) return true;
    const txt = tabEl.innerText || tabEl.textContent || '';
    if (txt.includes('🔒')) return true;
    if (tabEl.querySelector('.lock, .fa-lock, [class*="lock"], svg[data-icon="lock"]')) return true;
    return false;
  }

  function detectAccountPlan() {
    const headerScope = queryAllDeep('header, .topbar, .navbar, .cabinet-header, .tariff, .plan, .badge, [class*="tariff"], [class*="plan"], [class*="package"]')
      .filter(isVisible)
      .map((el) => el.innerText || el.textContent || '')
      .join(' ');
    const bodyHead = (document.body && document.body.innerText ? document.body.innerText.slice(0, 2500) : '');
    const combined = (headerScope + ' ' + bodyHead).toLowerCase();

    const freeRx = /(пакет\s*[:\-]?\s*безкоштовн|пакет\s*[:\-]?\s*бесплатн|тариф\s*[:\-]?\s*безкоштовн|тариф\s*[:\-]?\s*бесплатн|\bfree\s*plan\b)/i;
    const paidRx = /(пакет\s*[:\-]?\s*(стандарт|профі|профи|преміум|премиум|бізнес|бизнес|базов|pro|business|premium|optimal|vip|максимум)|тариф\s*[:\-]?\s*(стандарт|профі|профи|преміум|премиум|бізнес|бизнес|базов|pro|business|premium|optimal|vip))/i;

    if (freeRx.test(combined)) return 'free';
    if (paidRx.test(combined)) return 'paid';

    const metaTab = findTabElement([/^мета[-\s]?теги$/i, /^meta/i]);
    const instrTab = findTabElement([/^інструкц/i, /^инструкц/i]);
    if ((metaTab && isTabLocked(metaTab)) || (instrTab && isTabLocked(instrTab))) {
      return 'free';
    }
    if (metaTab || instrTab) {
      return 'paid';
    }
    return 'paid';
  }

  function detectAndClosePaywallModal() {
    const modals = queryAllDeep('.modal, [role="dialog"], .paywall, [class*="paywall"], [class*="upgrade"], [class*="tariff-modal"]').filter(isVisible);
    const paywallRx = /(оновіть\s*пакет|перейти\s*на\s*платн|доступно\s*в\s*(платном|пакеті|тарифі)|змінити\s*тариф|оплатіть\s*тариф|upgrade\s*plan|обновите\s*пакет)/i;
    for (const m of modals) {
      const txt = m.innerText || m.textContent || '';
      if (paywallRx.test(txt)) {
        const closeBtn = m.querySelector('button.close, .modal-close, [aria-label*="close" i], [data-dismiss], button');
        if (closeBtn) {
          try {
            closeBtn.click();
          } catch (_e) {}
        }
        try {
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        } catch (_e) {}
        return true;
      }
    }
    return false;
  }

  async function openTabIfAvailable(patterns, plan, isPaidOnlyTab) {
    const tabEl = findTabElement(patterns);
    if (!tabEl) return { opened: false, reason: 'not_found' };
    if (isPaidOnlyTab && plan === 'free') {
      return { opened: false, reason: 'locked_free_plan' };
    }
    clickLikeHuman(tabEl);
    await sleep(480);
    if (detectAndClosePaywallModal()) {
      await sleep(250);
      return { opened: false, reason: 'paywall_modal' };
    }
    return { opened: true, tabEl };
  }

  function getActiveTabPane() {
    const panes = queryAllDeep('.tab-pane.active, [role="tabpanel"]:not([hidden]), .tab-content > .active, [data-tab-panel].active').filter(isVisible);
    if (panes.length === 1) return panes[0];
    return null;
  }

  // =========================================================================
  // 2. INSPECT PAGE (Login check + Open "Add product" form)
  // =========================================================================

  function hasProductFormOpen() {
    const titleEl = findBestInput(
      (ctx) => /(name_uk|title_uk|product.?name|товар|назв|наимен|заголов|\bname\b|\btitle\b)/.test(ctx),
      (ctx) => /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|email|phone|тел|sku|артикул|login|парол|meta)/.test(ctx)
    );
    const priceEl = findBestInput(
      (ctx) => /(price|цін|цен|вартіст|стоимост)/.test(ctx),
      (ctx) => /(search|пошук|поиск|old|стар|discount|зниж|скид|опт|wholesale)/.test(ctx)
    );
    const textareas = queryAllDeep('textarea, [contenteditable="true"]').filter((el) => isVisible(el) && !el.disabled);
    const fileInputs = queryAllDeep('input[type="file"]').filter((el) => !el.disabled);
    return Boolean(titleEl || (priceEl && (textareas.length > 0 || fileInputs.length > 0)));
  }

  function buildDomDiagnostic() {
    const inputs = getVisibleTextInputs()
      .slice(0, 10)
      .map((el) => `[${el.tagName} name="${el.name || ''}" ph="${(el.placeholder || '').slice(0, 30)}" ctx="${getFieldContext(el).slice(0, 45)}"]`);
    const iframes = Array.from(document.querySelectorAll('iframe'))
      .filter(isVisible)
      .slice(0, 4)
      .map((f) => `[IFRAME src="${(f.src || '').slice(0, 60)}" id="${f.id || ''}"]`);
    const btns = queryAllDeep('a, button, [role="button"]')
      .filter((el) => isVisible(el) && /додат|добав|створ|созда|товар/i.test(el.innerText || ''))
      .slice(0, 6)
      .map((el) => `[${el.tagName} "${(el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 32)}" href="${el.href || ''}"]`);
    return `URL=${window.location.href} | INPUTS=${inputs.join('; ') || 'none'} | IFRAMES=${iframes.join('; ') || 'none'} | ADD_BTNS=${btns.join('; ') || 'none'}`;
  }

  async function inspectPage() {
    const urlL = (window.location.href || '').toLowerCase();
    const hasPassword = queryAllDeep('input[type="password"]').some(isVisible);
    const isAuthUrl = /\/(login|signin|auth|registration\/login|passport)/.test(urlL);

    if (hasPassword || isAuthUrl) {
      showHud(
        'Потрібен вхід у кабінет',
        'Увійдіть у свій акаунт у цій вкладці — CartoApp автоматично продовжить заповнення одразу після входу.',
        'warn'
      );
      return { needs_login: true };
    }

    if (hasProductFormOpen()) {
      return { needs_login: false, form_ready: true, current_url: window.location.href };
    }

    const clickables = queryAllDeep('a, button, [role="button"], [class*="step"], [class*="card"], [class*="btn"]').filter(isVisible);
    const excludeRx = /(як\s+додати|как\s+добавить|відео|видео|youtube|інструкц|инструкц)/i;
    const addPatterns = [
      /^\+?\s*додати\s+товар$/i,
      /^\+?\s*добавить\s+товар$/i,
      /додати\s+новий\s+товар/i,
      /добавить\s+новый\s+товар/i,
      /додати\s+товар/i,
      /добавить\s+товар/i,
      /додати\s+позиці/i,
      /створити\s+товар/i,
    ];

    const sortedClickables = [
      ...clickables.filter((el) => el.tagName === 'A' || el.tagName === 'BUTTON'),
      ...clickables.filter((el) => el.tagName !== 'A' && el.tagName !== 'BUTTON'),
    ];

    for (const rx of addPatterns) {
      const btn = sortedClickables.find((el) => {
        const txt = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
        if (!txt || txt.length > 60 || excludeRx.test(txt)) return false;
        return rx.test(txt);
      });
      if (btn) {
        const labelTxt = (btn.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 40);
        showHud('Відкриваю форму нового товару...', `Натискаю «${labelTxt}»`, 'info');
        if (btn.tagName === 'A' && btn.href && !btn.href.startsWith('javascript:') && btn.href !== window.location.href && !btn.href.endsWith('#')) {
          return { needs_login: false, add_button_href: btn.href };
        }
        clickLikeHuman(btn);
        return { needs_login: false, clicked_add_button: true, clicked_label: labelTxt };
      }
    }

    const hrefBtn = clickables.find(
      (el) =>
        el.tagName === 'A' &&
        el.href &&
        /\/(add|create|new)[\/?]?$/i.test(el.href) &&
        el.href.includes(window.location.host) &&
        !excludeRx.test(el.innerText || '')
    );
    if (hrefBtn) {
      showHud('Переходжу на форму створення товару...', hrefBtn.href, 'info');
      return { needs_login: false, add_button_href: hrefBtn.href };
    }

    return { needs_login: false, form_ready: false, dom_diag: buildDomDiagnostic() };
  }

  // =========================================================================
  // 3. FIELD-SPECIFIC FILLERS FOR «ОСНОВНЕ»
  // =========================================================================

  function fillProductType(card, coreElements) {
    const wantService = String(card.product_type || '').toLowerCase() === 'service';
    const targetRx = wantService ? /^\s*(послуга|услуга|service)\s*$/i : /^\s*(товар|product|goods)\s*$/i;
    const typeGroupRx = /(тип\s*(позиц|товар)?|product_type|item_type|kind|\btype\b)/i;

    // 1. Radio buttons
    const radios = queryAllDeep('input[type="radio"]').filter(
      (el) => !el.disabled && (isVisible(el) || (el.closest('label') && isVisible(el.closest('label'))))
    );
    for (const r of radios) {
      const ctx = getFieldContext(r);
      const val = String(r.value || '').toLowerCase();
      const parentTxt = ((r.closest('label') && r.closest('label').innerText) || '').trim();
      const isMatchGroup = typeGroupRx.test(ctx) || /^(товар|послуга|услуга)$/i.test(parentTxt);
      if (isMatchGroup && (targetRx.test(parentTxt) || targetRx.test(val) || (wantService ? /service|послуг|услуг/i : /product|товар/i).test(val))) {
        setRadioChecked(r);
        coreElements.add(r);
        return true;
      }
    }

    // 2. Toggle buttons inside a container labeled Тип (e.g. Zakupka segmented buttons Товар | Послуга)
    const containers = queryAllDeep('.field, .form-group, [class*="type"], [class*="radio"], [class*="toggle"], [class*="segmented"], [role="radiogroup"]').filter(isVisible);
    for (const box of containers) {
      const head = box.querySelector('label, .label, legend, [class*="label"]');
      const headOk = head && /^тип(\s+(позиції|позиции|товару|товара))?$/i.test((head.innerText || '').replace(/\*/g, '').trim());
      const btns = Array.from(box.querySelectorAll('button, a, [role="radio"], [role="button"], label')).filter(isVisible);
      const hasBothTypes =
        btns.some((b) => /^\s*товар\s*$/i.test((b.innerText || '').trim())) &&
        btns.some((b) => /^\s*(послуга|услуга)\s*$/i.test((b.innerText || '').trim()));
      if (!headOk && !hasBothTypes) continue;
      const hit = btns.find((b) => targetRx.test((b.innerText || '').trim()));
      if (hit) {
        clickLikeHuman(hit);
        coreElements.add(hit);
        return true;
      }
    }

    // 3. Select labeled Тип
    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
    const typeSel = selects.find((el) => {
      const ctx = getFieldContext(el);
      if (!typeGroupRx.test(ctx)) return false;
      const optTexts = Array.from(el.options).map((o) => (o.textContent || '').toLowerCase()).join(' ');
      return /товар/.test(optTexts) && /(послуг|услуг)/.test(optTexts);
    });
    if (typeSel) {
      const ok = selectBestOption(typeSel, wantService ? ['Послуга', 'Услуга', 'service'] : ['Товар', 'product']);
      if (ok) {
        coreElements.add(typeSel);
        return true;
      }
    }
    return false;
  }

  async function fillBilingualTitles(card, coreElements, filled) {
    const titleUk = String(card.title_uk || '').trim();
    const rawTitleRu = String(card.title_ru || '').trim();
    if (!titleUk && !rawTitleRu) return;

    const excludeTitleRx =
      /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|производ|email|phone|тел|\bsku\b|article|artikul|артикул|код\s*товар|код\s*позиц|\bcode\b|login|парол|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|seo|папк|folder|груп|group|упаков|характер|spec|price|цін|цен|націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн|min_order)/i;
    const includeTitleRx =
      /(name_uk|name_ua|title_uk|title_ua|name_ru|title_ru|product.?name|назв|наимен|заголов|(?:^|[\s_\-\[\(])(name|title|nazwa|titel|titre|t[ií]tulo|n[aá]zev|nume)(?:$|[\s_\-\]\)\d]))/i;

    const ukTitleRx =
      /(назва\s*\(\s*ua\s*\)|назва\s*\(\s*укр\s*\)|назва\s+товару\s*\(\s*(ua|укр)\s*\)|name_uk|name_ua|title_uk|title_ua|\[uk\]|\[ua\]|_uk\b|_ua\b|\(\s*ua\s*\)|\(\s*укр\s*\)|україн)/i;
    const ruTitleRx =
      /(назва\s*\(\s*ru\s*\)|назва\s*\(\s*рос\s*\)|название\s*\(\s*ru\s*\)|назва\s+товару\s*\(\s*(ru|рос)\s*\)|name_ru|title_ru|\[ru\]|_ru\b|\(\s*ru\s*\)|\(\s*рос\s*\)|\(\s*рус\s*\)|русск|російськ)/i;

    const candidateInputs = getVisibleTextInputs().filter((el) => {
      if (coreElements.has(el) || el.type === 'number') return false;
      const ctx = getTightFieldContext(el);
      if (excludeTitleRx.test(ctx)) return false;
      return includeTitleRx.test(ctx);
    });

    function getInputLangTag(el) {
      const dl = String(el.getAttribute('data-lang') || '').toLowerCase().trim();
      if (dl === 'uk' || dl === 'ua') return 'uk';
      if (dl === 'ru') return 'ru';
      const ctx = getTightFieldContext(el);
      const extra = detectExtraLanguage(ctx, el);
      if (extra) return extra;
      const isUk = ukTitleRx.test(ctx);
      const isRu = ruTitleRx.test(ctx);
      if (isUk && !isRu) return 'uk';
      if (isRu && !isUk) return 'ru';
      return '';
    }

    let ukEl = candidateInputs.find((el) => getInputLangTag(el) === 'uk') || null;
    let ruEl = candidateInputs.find((el) => el !== ukEl && getInputLangTag(el) === 'ru') || null;

    // Generic untagged title field (e.g. OLX single-language title) -> only assign to ukEl if not RU or extra lang
    if (!ukEl) {
      ukEl = candidateInputs.find((el) => el !== ruEl && getInputLangTag(el) === '') || null;
    }

    // Careful fallback for forms with unlabeled title inputs (strictly excluding SKU / Код товару / coreElements)
    if (!ukEl) {
      const fallbackCandidates = getVisibleTextInputs().filter((el) => {
        if (coreElements.has(el) || el.type === 'number') return false;
        const tightCtx = getTightFieldContext(el);
        if (excludeTitleRx.test(tightCtx)) return false;
        const lang = getInputLangTag(el);
        if (lang && lang !== 'uk') return false;
        const own = `${el.name || ''} ${el.id || ''} ${el.placeholder || ''} ${el.getAttribute('aria-label') || ''}`.toLowerCase();
        if (/(search|пошук|поиск|price|цін|цен|sku|артикул|код|code|mpn|gtin|length|width|height|weight|вага|довжин|ширин|висот|email|phone|тел|url|http|markup|націнк|залишок|stock)/i.test(own)) {
          return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width >= 180;
      });
      if (fallbackCandidates.length >= 1) ukEl = fallbackCandidates[0];
      if (!ruEl && fallbackCandidates.length >= 2) {
        const second = fallbackCandidates[1];
        if (getInputLangTag(second) !== 'uk') ruEl = second;
      }
    }

    // 1. Fill Ukrainian Title (NEVER put title_ru into ukEl!)
    if (ukEl && titleUk) {
      highlightEl(ukEl);
      setNativeValue(ukEl, titleUk);
      coreElements.add(ukEl);
      if (!filled.includes('title_uk')) filled.push('title_uk');
      await sleep(180);
    }

    // 2. Fill Russian Title (NEVER put Ukrainian characters into ruEl — auto-translate via TRANSLATE_TEXT!)
    if (ruEl) {
      const pureRuTitle = await ensureRussianText(rawTitleRu, titleUk, false);
      if (pureRuTitle) {
        highlightEl(ruEl);
        setNativeValue(ruEl, pureRuTitle);
        coreElements.add(ruEl);
        if (!filled.includes('title_ru')) filled.push('title_ru');
        await sleep(180);
      }
    }

    // 3. Fill any additional language-tagged title fields (en, pl, de, fr, es, cs, ro) on multilingual sites
    const extraTitleInputs = candidateInputs.filter((el) => el !== ukEl && el !== ruEl && !coreElements.has(el));
    for (const el of extraTitleInputs) {
      const lang = getInputLangTag(el);
      if (!lang || lang === 'uk' || lang === 'ru') continue;
      const translatedTitle = await requestTranslation(titleUk || rawTitleRu, lang, false);
      if (translatedTitle) {
        highlightEl(el);
        setNativeValue(el, translatedTitle);
        coreElements.add(el);
        const tag = `title_${lang}`;
        if (!filled.includes(tag)) filled.push(tag);
        await sleep(160);
      }
    }

    // 4. Language switcher tabs (УКР/РОС or UA/RU) right next to a single title input
    if (ukEl && !ruEl) {
      const block = ukEl.closest('.field, .form-group, .panel, .card, [class*="name"], [class*="title"]');
      if (block) {
        const langBtns = Array.from(block.querySelectorAll('button, a, [role="tab"], span')).filter(isVisible);
        const ruTab = langBtns.find((b) => /^(рос|рус|ru|російською|на русском)$/i.test((b.innerText || '').trim()));
        const ukTab = langBtns.find((b) => /^(укр|ua|українською)$/i.test((b.innerText || '').trim()));
        if (ruTab) {
          const pureRuTitle = await ensureRussianText(rawTitleRu, titleUk, false);
          if (pureRuTitle) {
            clickLikeHuman(ruTab);
            await sleep(350);
            const ruInputNow =
              getVisibleTextInputs(block).find((el) => el !== ukEl && !coreElements.has(el) && !excludeTitleRx.test(getTightFieldContext(el))) ||
              (isVisible(ukEl) ? ukEl : null);
            if (ruInputNow) {
              highlightEl(ruInputNow);
              setNativeValue(ruInputNow, pureRuTitle);
              coreElements.add(ruInputNow);
              if (!filled.includes('title_ru')) filled.push('title_ru');
            }
            if (ukTab) {
              clickLikeHuman(ukTab);
              await sleep(200);
            }
          }
        }
      }
    }
  }

  function setRichEditorContent(editorEl, htmlContent, plainContent) {
    if (!editorEl) return false;
    if (editorEl.tagName === 'IFRAME') {
      try {
        const doc = editorEl.contentDocument || (editorEl.contentWindow && editorEl.contentWindow.document);
        if (doc && doc.body) {
          highlightEl(editorEl);
          doc.body.innerHTML = htmlContent;
          doc.body.dispatchEvent(new Event('input', { bubbles: true }));
          doc.body.dispatchEvent(new Event('change', { bubbles: true }));
          try {
            if (window.tinymce && typeof window.tinymce.triggerSave === 'function') {
              window.tinymce.triggerSave();
            }
          } catch (_e) {}
          return true;
        }
      } catch (_e) {}
      return false;
    }
    if (editorEl.isContentEditable || editorEl.getAttribute('contenteditable') === 'true') {
      highlightEl(editorEl);
      editorEl.focus();
      editorEl.innerHTML = htmlContent;
      editorEl.dispatchEvent(new Event('input', { bubbles: true }));
      editorEl.dispatchEvent(new Event('change', { bubbles: true }));
      editorEl.dispatchEvent(new Event('blur', { bubbles: true }));
      return true;
    }
    if (editorEl.tagName === 'TEXTAREA') {
      highlightEl(editorEl);
      const isHtmlTa = /html/i.test(getFieldContext(editorEl));
      setNativeValue(editorEl, isHtmlTa ? htmlContent : plainContent);
      return true;
    }
    return false;
  }

  function findDescriptionEditors(excludeSet, root) {
    const results = [];
    const iframes = queryAllDeep('iframe', root).filter(isVisible);
    for (const ifr of iframes) {
      if (excludeSet && excludeSet.has(ifr)) continue;
      try {
        const doc = ifr.contentDocument || (ifr.contentWindow && ifr.contentWindow.document);
        if (
          doc &&
          doc.body &&
          (doc.designMode === 'on' ||
            doc.body.isContentEditable ||
            /mce|cke|editor|desc|опис/i.test((ifr.id || '') + ' ' + (ifr.className || '') + ' ' + getFieldContext(ifr)))
        ) {
          results.push(ifr);
        }
      } catch (_e) {}
    }

    const ces = queryAllDeep('[contenteditable="true"]', root).filter((el) => isVisible(el) && (!excludeSet || !excludeSet.has(el)));
    for (const ce of ces) {
      const ctx = getFieldContext(ce);
      if (/(meta|мета|інструкц|инструкц|keyword|ключ)/i.test(ctx)) continue;
      results.push(ce);
    }

    const tas = queryAllDeep('textarea', root).filter((el) => isVisible(el) && !el.disabled && (!excludeSet || !excludeSet.has(el)));
    for (const ta of tas) {
      const ctx = getFieldContext(ta);
      if (/(meta|мета|seo|keyword|ключ|тег|інструкц|инструкц)/i.test(ctx)) continue;
      if (/(desc|опис|opis|beschreibung|popis|descriere|текст|text|content|body)/i.test(ctx) || results.length === 0) {
        results.push(ta);
      }
    }
    return results;
  }

  async function fillBilingualDescriptions(card, coreElements, filled) {
    const descPlainUk = String(card.description_uk || '').trim();
    const descHtmlUk =
      String(card.description_html_uk || '').trim() ||
      (descPlainUk ? `<p>${descPlainUk.replace(/\n+/g, '</p><p>')}</p>` : '');

    const rawDescPlainRu = String(card.description_ru || '').trim();
    const rawDescHtmlRu =
      String(card.description_html_ru || '').trim() ||
      (rawDescPlainRu ? `<p>${rawDescPlainRu.replace(/\n+/g, '</p><p>')}</p>` : '');

    if (!descPlainUk && !descHtmlUk && !rawDescPlainRu && !rawDescHtmlRu) return;

    async function getPureRussianDesc() {
      const htmlRu = await ensureRussianText(rawDescHtmlRu, descHtmlUk || descPlainUk, true);
      let plainRu = '';
      if (rawDescPlainRu && !hasUkrainianChars(rawDescPlainRu)) {
        plainRu = rawDescPlainRu;
      } else if (htmlRu && !hasUkrainianChars(stripHtmlToPlain(htmlRu))) {
        plainRu = stripHtmlToPlain(htmlRu);
      } else {
        plainRu = await ensureRussianText(rawDescPlainRu, descPlainUk || stripHtmlToPlain(descHtmlUk), false);
      }
      return {
        html: htmlRu || (plainRu ? `<p>${plainRu.replace(/\n+/g, '</p><p>')}</p>` : ''),
        plain: plainRu || stripHtmlToPlain(htmlRu),
      };
    }

    const editors = findDescriptionEditors(null);
    const ruRx = /(_ru\b|\[ru\]|data-lang="ru"|\(\s*ru\s*\)|рос|рус|російськ|на русском)/i;
    function getEditorLang(el) {
      const dl = String(el.getAttribute('data-lang') || '').toLowerCase().trim();
      if (dl === 'uk' || dl === 'ua') return 'uk';
      if (dl === 'ru') return 'ru';
      const ctx = getTightFieldContext(el);
      const extra = detectExtraLanguage(ctx, el);
      if (extra) return extra;
      if (ruRx.test(ctx)) return 'ru';
      return 'uk';
    }

    const ukEditor = editors.find((el) => getEditorLang(el) === 'uk') || editors[0];
    let ruEditor = editors.find((el) => el !== ukEditor && getEditorLang(el) === 'ru');

    if (ukEditor && (descHtmlUk || descPlainUk)) {
      if (setRichEditorContent(ukEditor, descHtmlUk, descPlainUk)) {
        coreElements.add(ukEditor);
        if (!filled.includes('description_uk')) filled.push('description_uk');
        await sleep(220);
      }
    }

    // Fill Russian description if already visible
    if (ruEditor) {
      const pureRu = await getPureRussianDesc();
      if (pureRu.html || pureRu.plain) {
        if (setRichEditorContent(ruEditor, pureRu.html, pureRu.plain)) {
          coreElements.add(ruEditor);
          if (!filled.includes('description_ru')) filled.push('description_ru');
          await sleep(200);
        }
      }
    } else {
      // Look for checkbox `☐ Опис (російською мовою)` OR button/tab to reveal RU description editor
      const descContainer =
        (ukEditor && ukEditor.closest('.panel, .card, .field, .form-group, [class*="desc"], [class*="editor"]')) || document;

      const ruDescToggleRx =
        /(опис\s*\(?\s*російськ|описание\s*\(?\s*на\s*русск|додати\s*опис\s*російськ|російською\s*мовою|на\s*русском|опис\s*\(\s*ru\s*\)|описание\s*\(\s*ru\s*\))/i;
      const ruBtnPatterns = [
        ruDescToggleRx,
        /російською/i,
        /на\s*русском/i,
        /^русский$/i,
        /^рос$/i,
        /^рус$/i,
        /^ru$/i,
      ];

      // 1) Checkboxes FIRST (exact real Zakupka pattern: `☐ Опис (російською мовою)`)
      function findRuDescCheckbox(scope) {
        const cbs = queryAllDeep('input[type="checkbox"]', scope).filter(
          (cb) => !cb.disabled && (isVisible(cb) || (cb.closest('label') && isVisible(cb.closest('label'))))
        );
        return (
          cbs.find((cb) => {
            const lblText = ((cb.closest('label') && cb.closest('label').innerText) || '').trim();
            const parentText = ((cb.parentElement && cb.parentElement.innerText) || '').slice(0, 120);
            const combined = `${getTightFieldContext(cb)} ${lblText} ${parentText}`;
            return ruDescToggleRx.test(combined);
          }) || null
        );
      }

      let ruCb = findRuDescCheckbox(descContainer) || (descContainer !== document ? findRuDescCheckbox(document) : null);

      let triggered = false;
      if (ruCb) {
        setCheckboxState(ruCb, true);
        coreElements.add(ruCb);
        triggered = true;
      } else {
        // 2) Fallback: clickable label (pointing to checkbox), button, link, or tab
        let ruToggleBtn = null;
        const localBtns = queryAllDeep('button, a, [role="button"], [role="tab"], label', descContainer).filter(isVisible);
        for (const rx of ruBtnPatterns) {
          ruToggleBtn = localBtns.find((b) => rx.test((b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim()));
          if (ruToggleBtn) break;
        }
        if (!ruToggleBtn && descContainer !== document) {
          const pageBtns = queryAllDeep('button, a, [role="button"], label').filter(isVisible);
          ruToggleBtn = pageBtns.find((b) =>
            ruDescToggleRx.test((b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim())
          );
        }

        if (ruToggleBtn) {
          // If it's a <label> tied to a checkbox, check the checkbox directly
          let linkedCb = ruToggleBtn.tagName === 'LABEL' ? ruToggleBtn.querySelector('input[type="checkbox"]') : null;
          if (!linkedCb && ruToggleBtn.tagName === 'LABEL' && ruToggleBtn.htmlFor) {
            try {
              const targetEl = (ruToggleBtn.ownerDocument || document).getElementById(ruToggleBtn.htmlFor);
              if (targetEl && targetEl.type === 'checkbox') linkedCb = targetEl;
            } catch (_e) {}
          }
          if (linkedCb) {
            setCheckboxState(linkedCb, true);
            coreElements.add(linkedCb);
          } else {
            clickLikeHuman(ruToggleBtn);
          }
          triggered = true;
        }
      }

      if (triggered) {
        // Wait 750ms for Zakupka's second rich-text editor (TinyMCE/CKEditor/contenteditable/textarea) to mount
        await sleep(750);
        const usedSet = new Set(ukEditor ? [ukEditor] : []);
        const newEditors = findDescriptionEditors(usedSet);
        ruEditor = newEditors.find((el) => getEditorLang(el) === 'ru') || newEditors[0];
        if (ruEditor) {
          const pureRu = await getPureRussianDesc();
          if (pureRu.html || pureRu.plain) {
            if (setRichEditorContent(ruEditor, pureRu.html, pureRu.plain)) {
              coreElements.add(ruEditor);
              if (!filled.includes('description_ru')) filled.push('description_ru');
              await sleep(200);
            }
          }
        }
      }
    }

    // Fill any additional language-tagged description editors (en, pl, de, fr, es, cs, ro)
    const remainingEditors = findDescriptionEditors(coreElements);
    for (const ed of remainingEditors) {
      const lang = getEditorLang(ed);
      if (!lang || lang === 'uk' || lang === 'ru') continue;
      const isRich = ed.tagName !== 'TEXTAREA' || /html/i.test(getFieldContext(ed));
      const translated = await requestTranslation(
        isRich ? descHtmlUk || descPlainUk : descPlainUk || stripHtmlToPlain(descHtmlUk),
        lang,
        isRich
      );
      if (translated) {
        const htmlVal = isRich ? translated : `<p>${translated.replace(/\n+/g, '</p><p>')}</p>`;
        const plainVal = isRich ? stripHtmlToPlain(translated) : translated;
        if (setRichEditorContent(ed, htmlVal, plainVal)) {
          coreElements.add(ed);
          const tag = `description_${lang}`;
          if (!filled.includes(tag)) filled.push(tag);
          await sleep(180);
        }
      }
    }
  }

  async function fillPriceAndWholesale(card, coreElements, filled) {
    // Protect Націнка (markup) so we NEVER touch it
    const markupEl = findBestInput((ctx) => /(націнк|наценк|markup|margin)/i.test(ctx));
    if (markupEl) coreElements.add(markupEl);

    let mainPriceEl = null;
    if (card.price !== null && card.price !== undefined && String(card.price).trim() !== '') {
      mainPriceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx, el) =>
          coreElements.has(el) ||
          /(old|стар|discount|зниж|скид|опт|wholesale|from|від|от\b|до\b|max|min|пошук|поиск|кільк|колич|qty|шт|націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн)/i.test(ctx)
      );
      if (mainPriceEl) {
        highlightEl(mainPriceEl);
        setNativeValue(mainPriceEl, String(card.price));
        coreElements.add(mainPriceEl);
        if (!filled.includes('price')) filled.push('price');
        await sleep(200);
      }
    }

    // Wholesale tiers: card.wholesale_prices = [{ min_qty, price }, ...]
    if (Array.isArray(card.wholesale_prices) && card.wholesale_prices.length > 0) {
      const inputsBeforeWs = new Set(getVisibleTextInputs());
      const checkboxes = queryAllDeep('input[type="checkbox"]').filter(
        (el) => !el.disabled && (isVisible(el) || (el.closest('label') && isVisible(el.closest('label'))))
      );
      const wsCheck = checkboxes.find((cb) => {
        const lblTxt = ((cb.closest('label') && cb.closest('label').innerText) || '').trim();
        return /(оптов|wholesale)/i.test(`${getFieldContext(cb)} ${lblTxt}`);
      });
      if (wsCheck) {
        setCheckboxState(wsCheck, true);
        coreElements.add(wsCheck);
        await sleep(550);
      } else {
        const wsToggle = queryAllDeep('label, button, a').find(
          (el) => isVisible(el) && /(оптові\s*ціни|оптовые\s*цены)/i.test((el.innerText || '').trim())
        );
        if (wsToggle) {
          clickLikeHuman(wsToggle);
          await sleep(550);
        }
      }

      // Locate wholesale section container (strictly container elements, never input/label/button!)
      const wsContainer =
        queryAllDeep('[data-wholesale], div[id*="wholesale"], div[class*="wholesale"], section[id*="wholesale"], fieldset[id*="wholesale"], div[id*="opt_price"], div[class*="opt-price"]').find(
          (el) => isVisible(el) && !/^(INPUT|LABEL|BUTTON|A)$/.test(el.tagName)
        ) ||
        (wsCheck && wsCheck.closest('.panel, .card, .field, [class*="price"]')) ||
        document;

      const wsRowTextRx = /(при\s+мін\.\s*замовлен|при\s+мин\.\s*заказ|грн\s+при\s+мін|від\s+.*шт|от\s+.*шт)/i;

      function getWholesaleRows() {
        // Strategy A: exact Zakupka / marketplace row text pattern with 2 inputs per row
        // e.g. `[ <input> ] грн при мін. замовленні [ <input> ] шт.`
        const allRowCandidates = queryAllDeep('div, tr, li, p, .wholesale-row, [data-wholesale-row], .opt-row', wsContainer).filter(
          (r) => {
            if (!isVisible(r)) return false;
            const txt = (r.innerText || r.textContent || '').replace(/\s+/g, ' ').trim();
            if (!txt || txt.length > 160 || !wsRowTextRx.test(txt)) return false;
            const ins = getVisibleTextInputs(r).filter((el) => el !== mainPriceEl && el !== markupEl);
            return ins.length === 2;
          }
        );
        // Keep only innermost matching containers (avoid parent wrapper if a child also matched)
        const exactTextRows = allRowCandidates.filter(
          (r) => !allRowCandidates.some((other) => other !== r && r.contains(other))
        );
        if (exactTextRows.length > 0) return exactTextRows;

        // Strategy B: semantic wholesale row classes/attributes
        const semanticRows = queryAllDeep('.wholesale-row, [data-wholesale-row], .opt-row, tr', wsContainer).filter((r) => {
          if (!isVisible(r)) return false;
          const ins = getVisibleTextInputs(r).filter((el) => el !== mainPriceEl && el !== markupEl);
          return ins.length >= 2 && ins.length <= 3;
        });
        if (semanticRows.length > 0) return semanticRows;

        // Strategy C: newly revealed visible empty inputs after checking Оптові ціни, paired 2-by-2
        const newlyVisible = getVisibleTextInputs(wsContainer).filter((el) => {
          if (el === mainPriceEl || el === markupEl || coreElements.has(el)) return false;
          if (!inputsBeforeWs.has(el)) return true;
          return false;
        });
        const pool =
          newlyVisible.length >= 2
            ? newlyVisible
            : getVisibleTextInputs(wsContainer).filter((el) => {
                if (el === mainPriceEl || el === markupEl || coreElements.has(el)) return false;
                const ctx = getFieldContext(el);
                return !/(націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн|min_order)/i.test(ctx);
              });
        const syntheticRows = [];
        for (let i = 0; i + 1 < pool.length; i += 2) {
          syntheticRows.push({ _pair: [pool[i], pool[i + 1]], _text: (pool[i].parentElement && pool[i].parentElement.innerText) || '' });
        }
        return syntheticRows;
      }

      let tiersFilled = 0;
      for (let idx = 0; idx < card.wholesale_prices.length; idx++) {
        const tier = card.wholesale_prices[idx];
        if (!tier || (tier.price === undefined && tier.min_qty === undefined)) continue;

        let rows = getWholesaleRows();
        if (idx >= rows.length) {
          const addBtn = queryAllDeep('button, a, [role="button"]', wsContainer).find(
            (b) =>
              isVisible(b) &&
              /(додати\s*(оптов|ще|ціну|рядок)|добавить\s*(оптов|ещ|цену|строк)|\+\s*додати|\+\s*добавить)/i.test(
                (b.innerText || '').trim()
              )
          );
          if (addBtn) {
            clickLikeHuman(addBtn);
            await sleep(380);
            rows = getWholesaleRows();
          }
        }

        const row = rows[idx];
        if (!row) break;

        const rowInputs = row._pair
          ? row._pair
          : getVisibleTextInputs(row).filter((el) => el !== mainPriceEl && el !== markupEl);
        if (rowInputs.length < 2) continue;

        const rowText = (row._text || (row.innerText || row.textContent || '')).replace(/\s+/g, ' ').toLowerCase();
        const ownCtx = (el) =>
          `${el.name || ''} ${el.id || ''} ${el.placeholder || ''} ${el.getAttribute('aria-label') || ''}`.toLowerCase();
        const ctx0 = ownCtx(rowInputs[0]);
        const ctx1 = ownCtx(rowInputs[1]);

        let priceInp = null;
        let qtyInp = null;

        // 1. Explicit per-input attributes (name / id / placeholder / aria-label)
        const priceAttrRx = /(price|цін|цен)/i;
        const qtyAttrRx = /(qty|min|мін|мин|кільк|колич|від|от\b|шт|count)/i;
        const p0 = priceAttrRx.test(ctx0) && !qtyAttrRx.test(ctx0);
        const q0 = qtyAttrRx.test(ctx0) && !priceAttrRx.test(ctx0);
        const p1 = priceAttrRx.test(ctx1) && !qtyAttrRx.test(ctx1);
        const q1 = qtyAttrRx.test(ctx1) && !priceAttrRx.test(ctx1);

        if (p0 || q1) {
          priceInp = rowInputs[0];
          qtyInp = rowInputs[1];
        } else if (q0 || p1) {
          qtyInp = rowInputs[0];
          priceInp = rowInputs[1];
        } else {
          // 2. Detect order from inline row text:
          // Zakupka: `[price] грн при мін. замовленні [qty] шт.` -> грн comes before шт!
          // Alternate: `від [qty] шт — [price] грн` -> шт comes before грн!
          const idxGrn = rowText.search(/(грн|uah|₴|цін|цен)/i);
          const idxSht = rowText.search(/(шт|од\.|pcs)/i);
          if (/грн\s+при\s+мін|грн\s+при\s+мин/i.test(rowText)) {
            priceInp = rowInputs[0];
            qtyInp = rowInputs[1];
          } else if (idxSht >= 0 && idxGrn >= 0 && idxSht < idxGrn) {
            qtyInp = rowInputs[0];
            priceInp = rowInputs[1];
          } else {
            priceInp = rowInputs[0];
            qtyInp = rowInputs[1];
          }
        }

        if (priceInp && tier.price !== undefined && tier.price !== null) {
          highlightEl(priceInp);
          setNativeValue(priceInp, String(tier.price));
          coreElements.add(priceInp);
        }
        if (qtyInp && tier.min_qty !== undefined && tier.min_qty !== null) {
          highlightEl(qtyInp);
          setNativeValue(qtyInp, String(tier.min_qty));
          coreElements.add(qtyInp);
        }
        tiersFilled++;
        await sleep(160);
      }

      // Register any remaining empty wholesale inputs in coreElements so specs/heal never touch them
      const allWsRowsAfter = getWholesaleRows();
      for (const r of allWsRowsAfter) {
        const ins = r._pair ? r._pair : getVisibleTextInputs(r);
        for (const el of ins) coreElements.add(el);
      }

      if (tiersFilled > 0) {
        filled.push(`wholesale_prices:${tiersFilled}`);
      }
    }

    // Minimum Order Quantity (`Вказати розмір мінімального замовлення` -> default "1")
    const minOrderVal = String(
      card.min_order_qty !== undefined && card.min_order_qty !== null && String(card.min_order_qty).trim() !== ''
        ? card.min_order_qty
        : 1
    );
    const minOrderTriggerRx =
      /(вказати\s+розмір\s+мінімального\s+замовлення|указать\s+размер\s+минимального\s+заказа|мінімальне\s+замовлення|минимальный\s+заказ)/i;

    const inputsBeforeMin = new Set(getVisibleTextInputs());
    const minOrderLink = queryAllDeep('a, button, [role="button"], span').find((el) => {
      if (!isVisible(el)) return false;
      if (el.closest('label') && el.closest('label').querySelector('input[type="checkbox"]')) return false;
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return txt.length > 0 && txt.length <= 80 && minOrderTriggerRx.test(txt);
    });

    if (minOrderLink) {
      clickLikeHuman(minOrderLink);
      await sleep(350);
    }

    let minOrderInp =
      findBestInput(
        (ctx) => /(мінімальн|минимальн|min_order|minorder|min_qty)/i.test(ctx),
        (ctx, el) => coreElements.has(el) || /(оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
      ) ||
      getVisibleTextInputs().find((el) => !inputsBeforeMin.has(el) && !coreElements.has(el));

    if (minOrderInp) {
      highlightEl(minOrderInp);
      setNativeValue(minOrderInp, minOrderVal);
      coreElements.add(minOrderInp);
      if (!filled.includes('min_order_qty')) filled.push('min_order_qty');
      await sleep(160);
    }
  }

  // =========================================================================
  // 4. DEEP RUBRIC ENGINE (Автопідбір + Search + Multi-Level Tree) + DYNAMIC SPECS
  // =========================================================================

  async function pickBestOptionWithAI(card, optionLabels, marketplace) {
    if (!Array.isArray(optionLabels) || optionLabels.length === 0) return -1;

    // Ask background.js -> CartoApp AI /api/runner/pick-category
    const aiResp = await askBackground({
      type: 'PICK_CATEGORY',
      card,
      options: optionLabels,
      marketplace,
    });

    if (aiResp && aiResp.ok !== false) {
      if (typeof aiResp.best_index === 'number' && aiResp.best_index >= 0 && aiResp.best_index < optionLabels.length) {
        return aiResp.best_index;
      }
      if (aiResp.best_label) {
        const lblLow = String(aiResp.best_label).toLowerCase().trim();
        const exactIdx = optionLabels.findIndex((o) => o.toLowerCase().trim() === lblLow);
        if (exactIdx >= 0) return exactIdx;
        let bestIdx = -1;
        let bestScore = 0;
        optionLabels.forEach((o, i) => {
          const s = scoreTextMatch(o, lblLow);
          if (s > bestScore) {
            bestScore = s;
            bestIdx = i;
          }
        });
        if (bestIdx >= 0 && bestScore >= 15) return bestIdx;
      }
    }

    // Local deterministic fallback scoring using category_hint + title_uk
    const hintStr = [card.category_hint, card.category_id, card.title_uk].filter(Boolean).join(' ');
    let bestIdx = 0;
    let bestScore = -1;
    optionLabels.forEach((o, i) => {
      const s = scoreTextMatch(o, hintStr);
      if (s > bestScore) {
        bestScore = s;
        bestIdx = i;
      }
    });
    return bestIdx;
  }

  function isRubricAlreadySelected() {
    // 1. Check visible rubric <select>
    const catSel = queryAllDeep('select').find((el) => {
      if (!isVisible(el) || el.disabled) return false;
      const ctx = getFieldContext(el);
      if (/(папк|folder|наявніст|наличи|availab|presence|stock|упаков|packag|тип\s*позиц)/i.test(ctx)) return false;
      return /(categor|rubric|категор|рубрик|розділ|раздел)/i.test(ctx);
    });
    if (catSel && catSel.value && catSel.value.trim() !== '') {
      const optTxt = (catSel.options[catSel.selectedIndex] && catSel.options[catSel.selectedIndex].textContent) || '';
      if (!/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(optTxt.trim())) {
        return true;
      }
    }

    // 2. Check hidden rubric/category inputs
    const hiddenRubric = queryAllDeep(
      'input[type="hidden"][name*="rubric" i], input[type="hidden"][id*="rubric" i], input[type="hidden"][name*="category" i], input[type="hidden"][id*="category" i]'
    ).find((el) => String(el.value || '').trim() !== '');
    if (hiddenRubric) return true;

    // 3. Check selected rubric badge/chip/display
    const rubricDisplays = queryAllDeep(
      '[data-selected-rubric], .selected-rubric, .rubric-value, [id*="rubric_display"], [id*="selected_rubric"]'
    ).filter(isVisible);
    for (const d of rubricDisplays) {
      const txt = (d.innerText || d.textContent || '').trim();
      if (
        txt &&
        txt.length >= 3 &&
        !/^(не обрано|не выбрано|оберіть|виберіть|выберите|—|-)$/i.test(txt)
      ) {
        return true;
      }
    }
    return false;
  }

  function findOpenRubricModal() {
    const modals = queryAllDeep(
      '.modal.open, .modal.show, [role="dialog"], [data-rubric-modal], [id*="rubric-modal"], [id*="rubric_modal"], [id*="category-modal"], [id*="category_modal"], [class*="rubric-modal"], [class*="category-modal"], [class*="rubric-tree"], [class*="category-tree"]'
    ).filter(isVisible);
    return (
      modals.find((m) => {
        if (m.classList && m.classList.contains('paywall')) return false;
        const txt = (m.innerText || m.textContent || '').toLowerCase();
        if (/(оновіть\s*пакет|платном\s*пакет|папка\s*на\s*сайт|створити\s*папк)/i.test(txt) && !/(рубрик|категор)/i.test(txt)) {
          return false;
        }
        return true;
      }) || null
    );
  }

  function collectRubricTreeItems(modal) {
    if (!modal) return [];
    const actionBtnRx = /^(закрити|скасувати|відміна|отмена|закрыть|назад|вибрати|обрати|застосувати|готово|підтвердити|выбрать|применить|ok|ок|✕|×)$/i;

    // If the modal renders multi-column or stepped levels, pick the deepest visible active level that has clickable items
    const levelContainers = Array.from(
      modal.querySelectorAll('[data-tree-level], [data-rubric-level], .tree-level, .rubric-level, .category-column, .subcategories')
    ).filter(isVisible);

    function extractItemsFrom(root) {
      const raw = Array.from(
        root.querySelectorAll(
          '[data-rubric-node], [data-category-node], [data-rubric-item], [data-category-item], [data-tree-node], [role="treeitem"], [role="option"], .tree-item, .rubric-item, .category-item, li > button, li > a, ul > li'
        )
      ).filter(isVisible);

      const seenEls = new Set();
      const seenLabels = new Set();
      const out = [];
      for (const el of raw) {
        // Avoid grabbing an outer <li> when its inner <button>/<a> is already in raw
        const innerClick = el.tagName === 'LI' ? el.querySelector('button, a') : null;
        const target = innerClick && isVisible(innerClick) ? innerClick : el;
        if (seenEls.has(target)) continue;
        const txt = (target.innerText || target.textContent || '')
          .replace(/[›»→▸►📁📂]/g, '')
          .replace(/\s+/g, ' ')
          .trim();
        if (!txt || txt.length < 2 || txt.length > 140) continue;
        if (actionBtnRx.test(txt)) continue;
        if (/^(нічого не знайдено|не знайдено|ничего не найдено|оберіть)/i.test(txt)) continue;
        if (seenLabels.has(txt.toLowerCase())) continue;
        seenEls.add(target);
        seenLabels.add(txt.toLowerCase());
        out.push({
          el: target,
          label: txt,
          isLeaf: target.getAttribute('data-leaf') === 'true' || el.getAttribute('data-leaf') === 'true',
        });
      }
      return out;
    }

    if (levelContainers.length > 0) {
      for (let i = levelContainers.length - 1; i >= 0; i--) {
        const items = extractItemsFrom(levelContainers[i]);
        if (items.length > 0) return items;
      }
    }
    return extractItemsFrom(modal);
  }

  async function fillCategoryOrRubric(card, marketplace, coreElements, filled) {
    let selected = false;

    // Step A: Look for "Автопідбір" / "Автоподбор" / "Підібрати рубрику" / "Подобрать рубрику"
    const autoBtn = queryAllDeep('button, a, [role="button"]').find(
      (el) =>
        isVisible(el) &&
        /(автопідбір|автоподбор|підібрати\s*рубрик|подобрать\s*рубрик)/i.test((el.innerText || el.textContent || '').trim())
    );

    if (autoBtn) {
      showHud(card.title_uk || 'Товар', 'Запускаю автопідбір рубрики...', 'info');
      clickLikeHuman(autoBtn);
      await sleep(1400);

      const suggestionContainers = queryAllDeep(
        '.rubric-suggestions, .category-suggestions, [data-rubric-suggestions], [class*="rubric-list"], [class*="suggestion"], [role="listbox"]'
      ).filter(isVisible);

      const candidateEls = [];
      const seenLabels = new Set();
      for (const box of suggestionContainers) {
        const items = Array.from(
          box.querySelectorAll('button, a, li, label, [data-rubric-option], [role="option"]')
        ).filter(isVisible);
        for (const it of items) {
          const txt = (it.innerText || it.textContent || '').replace(/\s+/g, ' ').trim();
          if (
            !txt ||
            txt.length < 3 ||
            txt.length > 140 ||
            /(автопідбір|автоподбор|вибрати вручну|закрити|скасувати|не знайдено|не найдено|підібрані рубрики)/i.test(txt)
          ) {
            continue;
          }
          if (seenLabels.has(txt.toLowerCase())) continue;
          seenLabels.add(txt.toLowerCase());
          candidateEls.push({ el: it, label: txt });
        }
      }

      if (candidateEls.length > 0) {
        const labels = candidateEls.map((c) => c.label);
        const idx = await pickBestOptionWithAI(card, labels, marketplace);
        if (idx >= 0 && candidateEls[idx]) {
          clickLikeHuman(candidateEls[idx].el);
          await sleep(400);
          selected = true;
          showHud(card.title_uk || 'Товар', `✓ Обрано рубрику: ${candidateEls[idx].label}`, 'info');
        }
      } else if (isRubricAlreadySelected()) {
        selected = true;
      }
    }

    // Step B1: Check standard <select> rubric / category (Prom, Rozetka, OLX, Horoshop, etc.)
    if (!selected) {
      const catSelects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
      const catSel = catSelects.find((el) => {
        const ctx = getFieldContext(el);
        if (/(папк|folder|наявніст|наличи|availab|presence|stock|упаков|packag|тип\s*позиц)/i.test(ctx)) return false;
        return /(categor|rubric|категор|рубрик|розділ|раздел)/i.test(ctx);
      });

      if (catSel) {
        coreElements.add(catSel);
        const validOptions = Array.from(catSel.options).filter((opt) => {
          const val = (opt.value || '').trim();
          const txt = (opt.textContent || '').trim();
          return val !== '' && !/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(txt);
        });
        if (validOptions.length > 0) {
          const labels = validOptions.map((o) => (o.textContent || '').trim());
          const bestIdx = await pickBestOptionWithAI(card, labels, marketplace);
          if (bestIdx >= 0 && validOptions[bestIdx]) {
            highlightEl(catSel);
            setNativeValue(catSel, validOptions[bestIdx].value);
            selected = true;
            showHud(card.title_uk || 'Товар', `✓ Рубрика: ${labels[bestIdx]}`, 'info');
          }
        }
      }
    }

    // Step B2: Manual Multi-Level Category Tree / Search Modal (Zakupka `Вибрати вручну`, Prom/Rozetka modals, etc.)
    if (!selected && !isRubricAlreadySelected()) {
      const manualTriggerRx =
        /(вибрати\s*рубрик|обрати\s*рубрик|выбрать\s*рубрик|вибрати\s*вручн|выбрать\s*вручн|вибрати\s*категор|обрати\s*категор|выбрать\s*категор|змінити\s*рубрик|изменить\s*рубрик|каталог\s*рубрик)/i;
      const triggerEl =
        queryAllDeep('button, a, [role="button"]').find(
          (el) =>
            isVisible(el) &&
            el !== autoBtn &&
            manualTriggerRx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim())
        ) ||
        findBestInput(
          (ctx) => /(рубрик|rubric|категор|categor)/i.test(ctx),
          (ctx, el) => coreElements.has(el) || /(папк|folder|пошук\s*супутн)/i.test(ctx)
        );

      if (triggerEl) {
        showHud(card.title_uk || 'Товар', 'Відкриваю дерево рубрик...', 'info');
        clickLikeHuman(triggerEl);
        await sleep(700);

        const modal = findOpenRubricModal();
        if (modal) {
          // 1) If a search input exists inside the rubric picker, try searching first
          const searchInp = queryAllDeep('input[type="search"], input[type="text"], input:not([type])', modal).find(
            (el) => isVisible(el) && !el.disabled
          );
          if (searchInp) {
            const titleWords = String(card.title_uk || '')
              .replace(/[^\p{L}\p{N}\s]+/gu, ' ')
              .split(/\s+/)
              .filter((w) => w.length >= 3)
              .slice(0, 2)
              .join(' ');
            const query = String(card.category_hint || titleWords || '').trim();
            if (query) {
              setNativeValue(searchInp, query);
              await sleep(900);
              const searchItems = collectRubricTreeItems(modal);
              if (searchItems.length > 0 && searchItems.length <= 25) {
                const labels = searchItems.map((it) => it.label);
                const idx = await pickBestOptionWithAI(card, labels, marketplace);
                if (idx >= 0 && searchItems[idx]) {
                  clickLikeHuman(searchItems[idx].el);
                  await sleep(450);
                  const confirmBtn = queryAllDeep('button, input[type="button"]', modal).find(
                    (b) =>
                      isVisible(b) &&
                      !b.disabled &&
                      /^(вибрати|обрати|застосувати|готово|підтвердити|выбрать|применить)$/i.test(
                        (b.innerText || b.value || '').trim()
                      )
                  );
                  if (confirmBtn) {
                    clickLikeHuman(confirmBtn);
                    await sleep(350);
                  }
                  if (isRubricAlreadySelected() || !isVisible(modal)) {
                    selected = true;
                    showHud(card.title_uk || 'Товар', `✓ Рубрика (пошук): ${searchItems[idx].label}`, 'info');
                  }
                }
              }
              if (!selected && isVisible(searchInp)) {
                // Reset search to expose full category tree
                setNativeValue(searchInp, '');
                await sleep(400);
              }
            }
          }

          // 2) Multi-level category tree traversal (up to 5 levels deep!)
          if (!selected) {
            let lastSignature = '';
            for (let depth = 0; depth < 5; depth++) {
              const activeModal = findOpenRubricModal();
              if (!activeModal) {
                if (isRubricAlreadySelected()) selected = true;
                break;
              }
              const items = collectRubricTreeItems(activeModal);
              if (items.length === 0) break;

              const sig = items.map((x) => x.label).join('|');
              if (sig === lastSignature && depth > 0) {
                // No deeper level appeared — try confirm button if enabled
                const confirmBtn = queryAllDeep('button, input[type="button"]', activeModal).find(
                  (b) =>
                    isVisible(b) &&
                    !b.disabled &&
                    /^(вибрати|обрати|застосувати|готово|підтвердити|выбрать|применить)$/i.test(
                      (b.innerText || b.value || '').trim()
                    )
                );
                if (confirmBtn) {
                  clickLikeHuman(confirmBtn);
                  await sleep(350);
                  selected = true;
                }
                break;
              }
              lastSignature = sig;

              const labels = items.map((it) => it.label);
              showHud(card.title_uk || 'Товар', `Дерево рубрик · рівень ${depth + 1} (${labels.length})...`, 'info');
              const idx = await pickBestOptionWithAI(card, labels, marketplace);
              if (idx < 0 || !items[idx]) break;

              const chosen = items[idx];
              clickLikeHuman(chosen.el);
              await sleep(600);

              // Check if clicking the item auto-closed the modal or directly set the rubric
              const stillOpen = findOpenRubricModal();
              if (!stillOpen) {
                if (isRubricAlreadySelected()) {
                  selected = true;
                  showHud(card.title_uk || 'Товар', `✓ Рубрика: ${chosen.label}`, 'info');
                }
                break;
              }

              // Check if a confirm button is now enabled AND either this is a leaf or the tree didn't expand further
              const nextItems = collectRubricTreeItems(stillOpen);
              const nextSig = nextItems.map((x) => x.label).join('|');
              const confirmBtn = queryAllDeep('button, input[type="button"]', stillOpen).find(
                (b) =>
                  isVisible(b) &&
                  !b.disabled &&
                  /^(вибрати|обрати|застосувати|готово|підтвердити|выбрать|применить)$/i.test(
                    (b.innerText || b.value || '').trim()
                  )
              );
              if (confirmBtn && (chosen.isLeaf || nextSig === sig)) {
                clickLikeHuman(confirmBtn);
                await sleep(350);
                selected = true;
                showHud(card.title_uk || 'Товар', `✓ Рубрика: ${chosen.label}`, 'info');
                break;
              }
              if (isRubricAlreadySelected() && chosen.isLeaf) {
                selected = true;
                showHud(card.title_uk || 'Товар', `✓ Рубрика: ${chosen.label}`, 'info');
                break;
              }
            }

            // Close rubric modal cleanly if still left open
            const leftoverModal = findOpenRubricModal();
            if (leftoverModal) {
              const closeBtn = queryAllDeep('button.close, .modal-close, [aria-label*="close" i], button', leftoverModal).find(
                (b) => isVisible(b) && /^(закрити|скасувати|закрыть|отмена|✕|×)$/i.test((b.innerText || '').trim())
              );
              if (closeBtn) clickLikeHuman(closeBtn);
              else document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
              await sleep(250);
            }
          }
        }
      }
    }

    if (selected || isRubricAlreadySelected()) {
      selected = true;
      if (!filled.includes('category')) filled.push('category');
      // Step C: Wait 1400ms so the marketplace renders ALL dynamic category filters/characteristics!
      await sleep(1400);
    }
    return selected;
  }

  function findCharacteristicControls(coreElements) {
    const excludeCtxRx =
      /(search|пошук|поиск|\btitle\b|назв|наимен|\bprice\b|цін|цен|\bsku\b|артикул|код\s*товар|rubric|рубрик|категор|categor|папк|folder|наявніст|наличи|availab|presence|stock_qty|stock_quantity|залишок|остаток|кількіст|wholesale|оптов|націнк|наценк|markup|мінімальн|минимальн|min_order|keyword|ключ|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|\bseo\b|\bgtin\b|\bmpn\b|довжин|ширин|висот|вага|упаков|packag|тип\s*позиц|product_type)/i;

    const specSections = queryAllDeep(
      '[data-section="specs"], [id*="dynamic-spec"], [id*="specs-box"], [id*="specs-section"], [id*="params-section"], [id*="characteristics"], [id*="category-filters"], [class*="characteristic"], [class*="specs-list"], [class*="category-filter"]'
    ).filter(isVisible);

    const found = []; // array of descriptors: { kind: 'control'|'radio-group'|'custom-dropdown', el, elements?, label }
    const seen = new Set();
    const seenRadioGroups = new Set();

    function collectFromRoot(root, strictSpecMarker) {
      // 1. Standard inputs & selects
      const controls = queryAllDeep(
        'input:not([type="hidden"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]), select',
        root
      ).filter((el) => isVisible(el) && !el.disabled && !el.readOnly);

      for (const el of controls) {
        if (seen.has(el) || coreElements.has(el)) continue;
        const ctx = getFieldContext(el);
        if (excludeCtxRx.test(ctx)) continue;
        if (strictSpecMarker) {
          const hasMarker =
            el.hasAttribute('data-spec-label') ||
            /^(attr\[|spec_|param_|char_|filter_)/i.test(el.name || '') ||
            /(spec|param|attr|char|filter)/i.test(el.id || '');
          if (!hasMarker) continue;
        }

        if (el.type === 'radio') {
          const groupKey = el.name || getCleanFieldLabel(el);
          if (!groupKey || seenRadioGroups.has(groupKey)) continue;
          seenRadioGroups.add(groupKey);
          const groupEls = controls.filter((r) => r.type === 'radio' && (r.name === el.name || (!el.name && r === el)));
          groupEls.forEach((r) => seen.add(r));
          found.push({ kind: 'radio-group', el, elements: groupEls });
          continue;
        }

        seen.add(el);
        found.push({ kind: 'control', el });
      }

      // 2. Custom click-to-open dropdowns inside spec sections
      if (!strictSpecMarker) {
        const customDDs = queryAllDeep(
          '[role="combobox"], [aria-haspopup="listbox"], .custom-select, [data-custom-select]',
          root
        ).filter((el) => isVisible(el) && el.tagName !== 'SELECT' && !seen.has(el) && !coreElements.has(el));
        for (const dd of customDDs) {
          const ctx = getFieldContext(dd);
          if (excludeCtxRx.test(ctx)) continue;
          seen.add(dd);
          found.push({ kind: 'custom-dropdown', el: dd });
        }
      }
    }

    for (const sec of specSections) {
      collectFromRoot(sec, false);
    }
    collectFromRoot(document, true);
    return found;
  }

  function resolveLocalCharacteristicValue(field, card) {
    const labelL = String(field.label || '').toLowerCase();
    const specs = card.specs && typeof card.specs === 'object' ? card.specs : {};

    // 1. Direct or fuzzy match inside card.specs
    for (const [k, v] of Object.entries(specs)) {
      if (!k || v === undefined || v === null || String(v).trim() === '') continue;
      const kl = k.toLowerCase().trim();
      if (labelL === kl || labelL.includes(kl) || kl.includes(labelL)) {
        return String(v).trim();
      }
      const tokens = kl.split(/\s+/).filter((t) => t.length >= 3);
      if (tokens.length > 0 && tokens.every((t) => labelL.includes(t))) {
        return String(v).trim();
      }
    }

    // 2. Genuine card fields ONLY — NEVER invent fake data for unknown fields!
    if (/(виробник|бренд|марка|brand|manufacturer|vendor)/i.test(labelL) && !/(країн|стран|country)/i.test(labelL)) {
      return String(card.brand || '').trim();
    }
    if (/(країн|стран|country)/i.test(labelL)) {
      return String(card.country || '').trim();
    }
    if (/(стан|состоян|condition)/i.test(labelL) && card.condition) {
      return card.condition === 'used' ? 'Вживаний' : 'Новий';
    }
    if (/(гарант|warranty)/i.test(labelL)) {
      return String(specs['Гарантія'] || specs['Гарантия'] || '').trim();
    }
    if (/(колір|цвет|color)/i.test(labelL)) {
      const textBlob = `${card.title_uk || ''} ${card.description_uk || ''}`.toLowerCase();
      const colors = ['Чорний', 'Білий', 'Синій', 'Сірий', 'Червоний', 'Зелений', 'Рожевий', 'Золотий', 'Сріблястий', 'Бежевий'];
      for (const c of colors) {
        if (textBlob.includes(c.toLowerCase().slice(0, 4))) return c;
      }
    }
    return '';
  }

  async function fillDynamicCharacteristics(card, marketplace, coreElements, filled, onlyEmpty = false) {
    const entries = findCharacteristicControls(coreElements);
    if (entries.length === 0) return 0;

    const targetEntries = onlyEmpty
      ? entries.filter((entry) => {
          if (entry.kind === 'radio-group') {
            return !entry.elements.some((r) => r.checked);
          }
          if (entry.kind === 'custom-dropdown') {
            const v = (entry.el.getAttribute('data-value') || entry.el.innerText || '').trim();
            return !v || /^(оберіть|виберіть|выберите|не обрано|--)/i.test(v);
          }
          if (entry.el.type === 'checkbox') return false;
          return !String(entry.el.value || '').trim();
        })
      : entries;

    if (targetEntries.length === 0) return 0;

    // Build descriptor payload for AI endpoint /api/runner/fill-characteristics
    const fieldDescriptors = targetEntries.map((entry, idx) => {
      const el = entry.el;
      const label = getCleanFieldLabel(el) || el.name || el.id || `field_${idx}`;
      let options = [];
      let type = 'text';
      let required = Boolean(el.required || el.getAttribute('aria-required') === 'true');

      if (entry.kind === 'radio-group') {
        type = 'radio';
        options = entry.elements
          .map((r) => ((r.closest('label') && r.closest('label').innerText) || r.value || '').trim())
          .filter(Boolean);
        required = entry.elements.some((r) => r.required);
      } else if (entry.kind === 'custom-dropdown') {
        type = 'select';
        const ddBox = el.closest('.field, .form-group') || el.parentElement;
        if (ddBox) {
          options = Array.from(ddBox.querySelectorAll('[role="option"], .dropdown-item, .select-option, li'))
            .map((o) => (o.innerText || o.textContent || '').trim())
            .filter((t) => t && !/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(t));
        }
      } else if (el.tagName === 'SELECT') {
        type = 'select';
        options = Array.from(el.options)
          .filter((o) => o.value && !/^(--|—|оберіть|выберите|не обрано)/i.test((o.textContent || '').trim()))
          .map((o) => (o.textContent || '').trim());
      } else if (el.type === 'checkbox') {
        type = 'checkbox';
      } else if (el.type === 'number') {
        type = 'number';
      }

      return {
        key: label,
        id: el.id || el.name || `char_${idx}`,
        label,
        type,
        required,
        options,
      };
    });

    showHud(card.title_uk || 'Товар', `Заповнюю ${fieldDescriptors.length} характеристик рубрики...`, 'info');

    const aiResp = await askBackground({
      type: 'FILL_CHARACTERISTICS',
      card,
      fields: fieldDescriptors,
      marketplace,
    });
    const aiValues = (aiResp && aiResp.values && typeof aiResp.values === 'object' ? aiResp.values : {}) || {};

    const aiValuesLower = {};
    for (const [k, v] of Object.entries(aiValues)) {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        aiValuesLower[k.toLowerCase().trim()] = v;
      }
    }

    let filledCount = 0;
    for (let i = 0; i < targetEntries.length; i++) {
      const entry = targetEntries[i];
      const el = entry.el;
      const desc = fieldDescriptors[i];

      let val =
        aiValues[desc.key] ??
        aiValues[desc.id] ??
        aiValues[desc.label] ??
        aiValuesLower[desc.key.toLowerCase()] ??
        aiValuesLower[desc.id.toLowerCase()] ??
        aiValuesLower[desc.label.toLowerCase()] ??
        '';

      if (val === '' || val === null || val === undefined) {
        val = resolveLocalCharacteristicValue(desc, card);
      }

      // Strict No-Fake-Data: leave non-required unknown fields completely BLANK!
      // Only fallback for required select/radio fields during healing (onlyEmpty === true) or required fields with options
      if ((val === '' || val === null || val === undefined) && desc.required && onlyEmpty && desc.options.length > 0) {
        val = desc.options[0];
      }

      if (val === '' || val === null || val === undefined) continue;

      if (entry.kind === 'radio-group') {
        let bestR = null;
        let bestScore = 0;
        for (const r of entry.elements) {
          const rTxt = ((r.closest('label') && r.closest('label').innerText) || r.value || '').trim();
          const s = scoreTextMatch(rTxt, String(val));
          if (s > bestScore) {
            bestScore = s;
            bestR = r;
          }
        }
        if (bestR && bestScore >= 20) {
          setRadioChecked(bestR);
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        }
      } else if (entry.kind === 'custom-dropdown') {
        clickLikeHuman(el);
        await sleep(250);
        const ddBox = el.closest('.field, .form-group') || document;
        const optEls = Array.from(
          ddBox.querySelectorAll('[role="listbox"] [role="option"], .dropdown-menu li, .dropdown-menu a, .dropdown-menu button, .select-options li, .select-option')
        ).filter(isVisible);
        let bestOpt = null;
        let bestScore = 0;
        for (const o of optEls) {
          const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), String(val));
          if (s > bestScore) {
            bestScore = s;
            bestOpt = o;
          }
        }
        if (bestOpt && bestScore >= 20) {
          clickLikeHuman(bestOpt);
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        } else {
          // Close dropdown cleanly if nothing matched
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        }
      } else if (el.tagName === 'SELECT') {
        let ok = selectBestOption(el, String(val), 15);
        if (!ok && desc.required && onlyEmpty && desc.options.length > 0) {
          ok = selectBestOption(el, desc.options[0], 10);
        }
        if (ok) {
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        }
      } else if (el.type === 'checkbox') {
        const truthy = val === true || /^(true|1|yes|так|да)$/i.test(String(val).trim());
        setCheckboxState(el, truthy);
        filledCount++;
        const tag = `spec:${desc.label}`;
        if (!filled.includes(tag)) filled.push(tag);
      } else {
        highlightEl(el);
        setNativeValue(el, String(val));
        filledCount++;
        const tag = `spec:${desc.label}`;
        if (!filled.includes(tag)) filled.push(tag);
      }
      await sleep(80);
    }

    return filledCount;
  }

  // =========================================================================
  // 5. FOLDER / GROUP + AVAILABILITY + STOCK QUANTITY + PHOTOS
  // =========================================================================

  function findOpenFolderModal() {
    const modals = queryAllDeep(
      '.modal.open, .modal.show, [role="dialog"], [data-folder-modal], [id*="folder-modal"], [id*="folder_modal"], [class*="folder-modal"], [class*="folder-dropdown"]'
    ).filter(isVisible);
    return (
      modals.find((m) => {
        if (m.classList && m.classList.contains('paywall')) return false;
        const txt = (m.innerText || m.textContent || '').toLowerCase();
        if (/(оновіть\s*пакет|платном\s*пакет)/i.test(txt)) return false;
        return /(папк|folder|коренев|корнев|груп)/i.test(txt) || m.hasAttribute('data-folder-modal');
      }) || null
    );
  }

  function closeModalCleanly(modal) {
    if (!modal || !isVisible(modal)) return;
    const closeBtn = queryAllDeep('button.close, .modal-close, [aria-label*="close" i], button', modal).find(
      (b) => isVisible(b) && /^(закрити|скасувати|відміна|закрыть|отмена|✕|×)$/i.test((b.innerText || '').trim())
    );
    if (closeBtn) {
      clickLikeHuman(closeBtn);
    } else {
      try {
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      } catch (_e) {}
    }
  }

  async function fillFolderGroup(card, coreElements, filled) {
    const folderName = String(card.folder_group || '').trim();
    if (!folderName) return false;

    // Strategy 1: Standard <select> folder dropdown
    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
    const folderSel = selects.find((el) => {
      if (coreElements.has(el)) return false;
      const ctx = getFieldContext(el);
      if (/(рубрик|rubric|наявніст|availab|упаков)/i.test(ctx)) return false;
      return /(папк|груп|folder|group|категорія\s*сайт)/i.test(ctx);
    });

    if (folderSel) {
      coreElements.add(folderSel);
      if (selectBestOption(folderSel, folderName, 50)) {
        if (!filled.includes('folder_group')) filled.push('folder_group');
        return true;
      }

      const scope = folderSel.closest('.field, .form-group, .panel, .card') || document;
      const createBtn = queryAllDeep('button, a, [role="button"]', scope).find(
        (b) =>
          isVisible(b) &&
          /(створити\s*папк|додати\s*папк|нова\s*папк|нова\s*груп|створити\s*груп|создать\s*папк|добавить\s*папк)/i.test(
            (b.innerText || '').trim()
          )
      );

      if (createBtn) {
        clickLikeHuman(createBtn);
        await sleep(420);

        const folderInput =
          findBestInput((ctx) => /(нов.*папк|new.?folder|folder.?name|назв.*папк|назв.*груп|папк|folder|group)/i.test(ctx)) ||
          getVisibleTextInputs(scope).find((el) => !coreElements.has(el));

        if (folderInput) {
          highlightEl(folderInput);
          setNativeValue(folderInput, folderName);
          coreElements.add(folderInput);
          await sleep(220);

          const creatorBox =
            (folderInput.parentElement &&
              folderInput.parentElement.closest('.modal, [role="dialog"], [class*="folder"], [id*="folder"], .field, .form-group')) ||
            folderInput.parentElement ||
            scope;
          const saveFolderBtn = queryAllDeep('button, input[type="button"], input[type="submit"]', creatorBox).find(
            (b) =>
              b !== createBtn &&
              isVisible(b) &&
              /^(створити|зберегти|додати|ок|ok|создать|сохранить|добавить)$/i.test((b.innerText || b.value || '').trim())
          );
          if (saveFolderBtn) {
            clickLikeHuman(saveFolderBtn);
            await sleep(450);
          }
          if (selectBestOption(folderSel, folderName, 40)) {
            if (!filled.includes('folder_group')) filled.push('folder_group');
            return true;
          }
        }
      }
      return false;
    }

    // Strategy 2: Real Zakupka clickable trigger `📁 Коренева папка` / `Вибрати папку` opening a folder modal/dropdown
    let folderTrigger = null;
    const folderTriggerRx = /(коренева\s*папка|корневая\s*папка|вибрати\s*папку|обрати\s*папку|выбрать\s*папку|root\s*folder)/i;
    folderTrigger = queryAllDeep('a, button, [role="button"], span[data-folder-trigger], .folder-trigger').find((el) => {
      if (!isVisible(el)) return false;
      const txt = (el.innerText || el.textContent || '').replace(/[📁📂]/g, '').replace(/\s+/g, ' ').trim();
      return txt.length > 0 && txt.length <= 70 && folderTriggerRx.test(txt);
    });

    if (!folderTrigger) {
      // Look inside a container labeled "Папка на сайті"
      const folderContainers = queryAllDeep('.field, .form-group, [class*="folder"]').filter(isVisible);
      for (const box of folderContainers) {
        const lbl = box.querySelector('label, .label, [class*="label"]');
        if (lbl && /папка(\s+на\s+сайт|\s*\/\s*груп)?/i.test((lbl.innerText || '').trim())) {
          folderTrigger = Array.from(box.querySelectorAll('a, button, [role="button"]')).find(isVisible) || null;
          if (folderTrigger) break;
        }
      }
    }

    if (!folderTrigger) return false;

    clickLikeHuman(folderTrigger);
    await sleep(500);

    const modal = findOpenFolderModal();
    if (!modal) return false;

    const cleanFolderTxt = (el) =>
      (el.innerText || el.textContent || '')
        .replace(/[📁📂✓✔]/g, '')
        .replace(/\s+/g, ' ')
        .trim();

    function findMatchingFolderItem(rootModal) {
      const items = queryAllDeep(
        '[data-folder-item], [data-folder], [role="treeitem"], [role="option"], li > button, li > a, ul li, .folder-item',
        rootModal
      ).filter(isVisible);
      let bestEl = null;
      let bestScore = 0;
      for (const raw of items) {
        const inner = raw.tagName === 'LI' ? raw.querySelector('button, a') : null;
        const target = inner && isVisible(inner) ? inner : raw;
        const txt = cleanFolderTxt(target);
        if (!txt || /^(створити|додати|вибрати|обрати|застосувати|закрити|скасувати|зберегти)/i.test(txt)) continue;
        const s = scoreTextMatch(txt, folderName);
        if (s > bestScore) {
          bestScore = s;
          bestEl = target;
        }
      }
      return bestScore >= 70 ? bestEl : null;
    }

    function findFolderConfirmBtn(rootModal) {
      return queryAllDeep('button, input[type="button"], input[type="submit"]', rootModal).find(
        (b) =>
          isVisible(b) &&
          !b.disabled &&
          /^(вибрати|обрати|застосувати|готово|підтвердити|выбрать|применить|ok|ок)$/i.test(
            (b.innerText || b.value || '').trim()
          )
      );
    }

    // 1. Check if folder already exists in modal
    let existingItem = findMatchingFolderItem(modal);
    if (existingItem) {
      clickLikeHuman(existingItem);
      await sleep(250);
      const confirmBtn = findFolderConfirmBtn(modal);
      if (confirmBtn && isVisible(modal)) {
        clickLikeHuman(confirmBtn);
        await sleep(300);
      }
      if (isVisible(modal)) closeModalCleanly(modal);
      if (!filled.includes('folder_group')) filled.push('folder_group');
      return true;
    }

    // 2. Create folder inside modal if `Створити папку` / `Додати папку` exists
    const createInModalBtn = queryAllDeep('button, a, [role="button"]', modal).find(
      (b) =>
        isVisible(b) &&
        /(створити\s*папк|додати\s*папк|нова\s*папк|создать\s*папк|добавить\s*папк)/i.test(
          (b.innerText || b.textContent || '').trim()
        )
    );
    if (createInModalBtn) {
      clickLikeHuman(createInModalBtn);
      await sleep(350);

      const nameInput = getVisibleTextInputs(modal).find((el) => !coreElements.has(el));
      if (nameInput) {
        highlightEl(nameInput);
        setNativeValue(nameInput, folderName);
        coreElements.add(nameInput);
        await sleep(220);

        const saveNewBtn = queryAllDeep('button, input[type="button"], input[type="submit"]', modal).find(
          (b) =>
            b !== createInModalBtn &&
            isVisible(b) &&
            /^(створити|зберегти|додати|создать|сохранить|добавить|ок|ok)$/i.test(
              (b.innerText || b.value || '').trim()
            )
        );
        if (saveNewBtn) {
          clickLikeHuman(saveNewBtn);
          await sleep(450);
        }

        // Select the newly created folder and confirm if modal is still open
        if (isVisible(modal)) {
          const createdItem = findMatchingFolderItem(modal);
          if (createdItem) {
            clickLikeHuman(createdItem);
            await sleep(220);
          }
          const confirmBtn = findFolderConfirmBtn(modal);
          if (confirmBtn && isVisible(modal)) {
            clickLikeHuman(confirmBtn);
            await sleep(300);
          }
          if (isVisible(modal)) closeModalCleanly(modal);
        }

        if (!filled.includes('folder_group')) filled.push('folder_group');
        return true;
      }
    }

    // Cleanly close modal without breaking the form
    closeModalCleanly(modal);
    await sleep(220);
    return false;
  }

  function matchesAvailabilityStatus(text, rawStatus) {
    const t = String(text || '').replace(/\s+/g, ' ').trim().toLowerCase();
    if (!t) return false;
    const isOut = /(немає\s*в\s*наявност|нет\s*в\s*наличи|відсутн|отсутств|out_of_stock|not_available)/i.test(t);
    const isOrder = /(під\s*замовлен|под\s*заказ|на\s*замовлен|on_order|\border\b)/i.test(t);
    const isIn = !isOut && !isOrder && /(в\s*наявност|в\s*наличи|є\s*в\s*наявност|in_stock|\bavailable\b)/i.test(t);

    if (rawStatus === 'out_of_stock' || rawStatus === 'not_available') return isOut;
    if (rawStatus === 'on_order' || rawStatus === 'order') return isOrder;
    return isIn;
  }

  function fillAvailability(card, coreElements, filled) {
    const rawStatus = String(card.availability_status || (card.in_stock === false ? 'out_of_stock' : 'in_stock')).toLowerCase();

    // 1. Standard <select>
    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
    const availSel = selects.find((el) => {
      const ctx = getFieldContext(el);
      return /(наявніст|наличи|availab|presence|stock)/i.test(ctx);
    });

    if (availSel) {
      coreElements.add(availSel);
      const matchOpt = Array.from(availSel.options).find(
        (opt) => opt.value && (matchesAvailabilityStatus(opt.textContent, rawStatus) || matchesAvailabilityStatus(opt.value, rawStatus))
      );
      if (matchOpt) {
        highlightEl(availSel);
        setNativeValue(availSel, matchOpt.value);
        if (!filled.includes('availability')) filled.push('availability');
        return true;
      }
    }

    // 2. Segmented button bars (e.g. Zakupka `В наявності | Немає в наявності | Під замовлення`)
    const availContainers = queryAllDeep(
      '.field, .form-group, [class*="availab"], [class*="presence"], [class*="stock"], [class*="segmented"], [class*="btn-group"], [role="radiogroup"]'
    ).filter(isVisible);
    for (const box of availContainers) {
      const btns = Array.from(box.querySelectorAll('button, a, [role="radio"], [role="button"], label, span')).filter(
        (b) => isVisible(b) && (b.innerText || '').trim().length > 0 && (b.innerText || '').trim().length <= 36
      );
      const distinctStatuses = new Set();
      for (const b of btns) {
        const txt = (b.innerText || '').trim();
        if (matchesAvailabilityStatus(txt, 'in_stock')) distinctStatuses.add('in');
        if (matchesAvailabilityStatus(txt, 'out_of_stock')) distinctStatuses.add('out');
        if (matchesAvailabilityStatus(txt, 'on_order')) distinctStatuses.add('order');
      }
      if (distinctStatuses.size >= 2) {
        const hit = btns.find((b) => matchesAvailabilityStatus(b.innerText || b.textContent || '', rawStatus));
        if (hit) {
          const innerRadio = hit.tagName === 'LABEL' ? hit.querySelector('input[type="radio"]') : null;
          if (innerRadio) {
            setRadioChecked(innerRadio);
            coreElements.add(innerRadio);
          } else {
            clickLikeHuman(hit);
            coreElements.add(hit);
          }
          if (!filled.includes('availability')) filled.push('availability');
          return true;
        }
      }
    }

    // 3. Radio buttons for availability
    const radios = queryAllDeep('input[type="radio"]').filter((el) => !el.disabled);
    for (const r of radios) {
      const ctx = getFieldContext(r);
      const lblTxt = ((r.closest('label') && r.closest('label').innerText) || '').trim();
      if (!/(наявніст|наличи|availab|presence|stock)/i.test(ctx) && !/(наявност|наличи|замовлен|заказ)/i.test(lblTxt)) {
        continue;
      }
      if (matchesAvailabilityStatus(lblTxt, rawStatus) || matchesAvailabilityStatus(r.value, rawStatus)) {
        setRadioChecked(r);
        coreElements.add(r);
        if (!filled.includes('availability')) filled.push('availability');
        return true;
      }
    }
    return false;
  }

  function fillStockQuantity(card, coreElements, filled) {
    const stockEl = findBestInput(
      (ctx) => /(залишок|остаток|кількість\s*на\s*склад|количество\s*на\s*склад|stock_qty|stock_quantity|remainder)/i.test(ctx),
      (ctx) => /(мінімальн|минимальн|оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
    );
    if (!stockEl) return false;
    // ALWAYS register in coreElements so specs/heal NEVER invent a fake stock count!
    coreElements.add(stockEl);
    if (card.stock_quantity !== null && card.stock_quantity !== undefined && String(card.stock_quantity).trim() !== '') {
      highlightEl(stockEl);
      setNativeValue(stockEl, String(card.stock_quantity));
      if (!filled.includes('stock_quantity')) filled.push('stock_quantity');
      return true;
    }
    return false;
  }

  async function uploadPhotosOnce(card, photos, jobId, filled, warnings) {
    if (!photos || photos.length === 0) return;
    const cardSig = `${jobId || ''}_${card.sku || ''}_${card.title_uk || ''}`;
    if (window.__cartoAppPhotosUploadedSig === cardSig) {
      return; // Strictly prevent duplicate upload for same card
    }

    const fileInputs = queryAllDeep('input[type="file"]').filter((el) => !el.disabled);
    const photoInput =
      fileInputs.find((el) => /(image|photo|img|pic|foto|gallery|media)/i.test((el.accept || '') + ' ' + getFieldContext(el))) ||
      fileInputs[0];

    if (!photoInput) return;
    if (photoInput.files && photoInput.files.length > 0) {
      window.__cartoAppPhotosUploadedSig = cardSig;
      return;
    }

    try {
      const dt = new DataTransfer();
      const maxFiles = photoInput.multiple ? photos.length : 1;
      for (let i = 0; i < maxFiles; i++) {
        dt.items.add(base64ToFile(photos[i]));
      }
      photoInput.files = dt.files;
      photoInput.dispatchEvent(new Event('change', { bubbles: true }));
      photoInput.dispatchEvent(new Event('input', { bubbles: true }));
      window.__cartoAppPhotosUploadedSig = cardSig;
      filled.push(`photos:${maxFiles}`);
      showHud(card.title_uk || 'Товар', `✓ Завантажено ${maxFiles} фото`, 'info');
      await sleep(500);
    } catch (err) {
      warnings.push('Фото не вдалось прикріпити автоматично: ' + String(err));
    }
  }

  // =========================================================================
  // 6. TAB «ДОДАТКОВЕ» & PAID-PLAN TABS («МЕТА-ТЕГИ», «ІНСТРУКЦІЇ», «СУПУТНІ»)
  // =========================================================================

  async function fillAdditionalTab(card, plan, coreElements, filled) {
    // Strict No-Fake-Data: NEVER invent GTIN, MPN, dimensions, or packaging! NEVER fallback MPN to SKU!
    const mpnVal = String(card.mpn || '').trim();
    const gtinVal = String(card.gtin || '').trim();
    const dims = (card.dimensions && typeof card.dimensions === 'object' ? card.dimensions : {}) || {};
    const packVal = String(card.packaging_type || '').trim();

    const hasAnyDim = ['length_cm', 'width_cm', 'height_cm', 'weight_kg'].some(
      (k) => dims[k] !== undefined && dims[k] !== null && String(dims[k]).trim() !== ''
    );

    if (!mpnVal && !gtinVal && !hasAnyDim && !packVal) {
      return; // Nothing real to fill on «Додаткове» — leave every field clean & blank!
    }

    const tabRes = await openTabIfAvailable([/^додатков/i, /^дополнительн/i, /^additional$/i], plan, false);
    if (!tabRes.opened) return;

    const pane = getActiveTabPane() || document;
    showHud(card.title_uk || 'Товар', 'Заповнюю вкладку «Додаткове»...', 'info');

    // MPN / Код виробника товару -> ONLY if card.mpn is non-empty!
    const mpnEl = findBestInput((ctx) => /(\bmpn\b|код\s*виробник|код\s*производ)/i.test(ctx), null, pane);
    if (mpnEl) {
      coreElements.add(mpnEl);
      if (mpnVal) {
        highlightEl(mpnEl);
        setNativeValue(mpnEl, mpnVal);
        filled.push('mpn');
      }
    }

    // GTIN -> ONLY if card.gtin is explicitly non-empty!
    const gtinEl = findBestInput((ctx) => /(\bgtin\b|\bean\b|штрих\s*код|barcode)/i.test(ctx), null, pane);
    if (gtinEl) {
      coreElements.add(gtinEl);
      if (gtinVal) {
        highlightEl(gtinEl);
        setNativeValue(gtinEl, gtinVal);
        filled.push('gtin');
      }
    }

    // Dimensions: ONLY fill each individual number that is non-null & non-empty
    const dimFields = [
      { key: 'length_cm', val: dims.length_cm, rx: /(довжин|длин|length)/i },
      { key: 'width_cm', val: dims.width_cm, rx: /(ширин|width)/i },
      { key: 'height_cm', val: dims.height_cm, rx: /(висот|высот|height)/i },
      { key: 'weight_kg', val: dims.weight_kg, rx: /(вага|вес\b|weight)/i },
    ];
    for (const df of dimFields) {
      const el = findBestInput((ctx) => df.rx.test(ctx), null, pane);
      if (!el) continue;
      coreElements.add(el);
      if (df.val === undefined || df.val === null || String(df.val).trim() === '') continue;
      highlightEl(el);
      setNativeValue(el, String(df.val));
      filled.push(df.key);
    }

    // Спосіб упаковки -> ONLY if card.packaging_type is non-empty!
    if (packVal) {
      const packSel = queryAllDeep('select', pane).find((el) => isVisible(el) && !el.disabled && /(упаков|packag)/i.test(getFieldContext(el)));
      if (packSel) {
        coreElements.add(packSel);
        if (selectBestOption(packSel, packVal, 15)) {
          filled.push('packaging_type');
        }
      } else {
        const packInp = findBestInput((ctx) => /(упаков|packag)/i.test(ctx), null, pane);
        if (packInp) {
          highlightEl(packInp);
          setNativeValue(packInp, packVal);
          coreElements.add(packInp);
          filled.push('packaging_type');
        }
      }
    }
    await sleep(220);
  }

  async function fillPaidTabs(card, plan, coreElements, filled, warnings) {
    // 1. Мета-теги
    const metaTitle = String(card.meta_title || card.title_uk || '').trim();
    const metaDesc = String(card.meta_description || '').trim();
    const metaKeywords = Array.isArray(card.meta_keywords)
      ? card.meta_keywords.join(', ')
      : String(card.meta_keywords || (Array.isArray(card.keywords_uk) ? card.keywords_uk.join(', ') : '')).trim();

    if (metaTitle || metaDesc || metaKeywords) {
      const metaTab = await openTabIfAvailable([/^мета[-\s]?теги$/i, /^seo/i, /^meta/i], plan, true);
      if (metaTab.opened) {
        const pane = getActiveTabPane() || document;
        showHud(card.title_uk || 'Товар', 'Заповнюю вкладку «Мета-теги»...', 'info');
        if (metaTitle) {
          const mtEl = findBestInput((ctx) => /(meta.?title|мета.?заголов|seo.?title|заголовок\s*сторінк|\btitle\b)/i.test(ctx), null, pane);
          if (mtEl) {
            highlightEl(mtEl);
            setNativeValue(mtEl, metaTitle);
            coreElements.add(mtEl);
            filled.push('meta_title');
          }
        }
        if (metaDesc) {
          const mdEl =
            queryAllDeep('textarea', pane).find((el) => isVisible(el) && !el.disabled && /(meta.?desc|мета.?опис|seo.?desc|опис)/i.test(getFieldContext(el))) ||
            findBestInput((ctx) => /(meta.?desc|мета.?опис|seo.?desc)/i.test(ctx), null, pane);
          if (mdEl) {
            highlightEl(mdEl);
            setNativeValue(mdEl, metaDesc);
            coreElements.add(mdEl);
            filled.push('meta_description');
          }
        }
        if (metaKeywords) {
          const mkEl =
            findBestInput((ctx) => /(meta.?key|мета.?ключ|seo.?key|ключ|keyword)/i.test(ctx), null, pane) ||
            queryAllDeep('textarea', pane).find((el) => isVisible(el) && !el.disabled && /(meta.?key|ключ|keyword)/i.test(getFieldContext(el)));
          if (mkEl) {
            highlightEl(mkEl);
            setNativeValue(mkEl, metaKeywords);
            coreElements.add(mkEl);
            filled.push('meta_keywords');
          }
        }
        await sleep(200);
      } else if (metaTab.reason === 'locked_free_plan' || metaTab.reason === 'paywall_modal') {
        warnings.push('Вкладка «Мета-теги» недоступна на безкоштовному тарифі — пропущено.');
      }
    }

    // 2. Інструкції
    const instrText = String(card.instruction_text || '').trim();
    if (instrText) {
      const instrTab = await openTabIfAvailable([/^інструкц/i, /^инструкц/i, /^instructions?$/i], plan, true);
      if (instrTab.opened) {
        const pane = getActiveTabPane() || document;
        showHud(card.title_uk || 'Товар', 'Заповнюю вкладку «Інструкції»...', 'info');
        const instrHtml = `<p>${instrText.replace(/\n+/g, '</p><p>')}</p>`;
        const ce = queryAllDeep('[contenteditable="true"]', pane).find(isVisible);
        const ta = queryAllDeep('textarea', pane).find((el) => isVisible(el) && !el.disabled);
        const target = ce || ta;
        if (target && setRichEditorContent(target, instrHtml, instrText)) {
          coreElements.add(target);
          filled.push('instruction_text');
        }
        await sleep(200);
      } else if (instrTab.reason === 'locked_free_plan' || instrTab.reason === 'paywall_modal') {
        warnings.push('Вкладка «Інструкції» недоступна на безкоштовному тарифі — пропущено.');
      }
    }

    // 3. Супутні товари
    const relatedQuery = String(card.related_query || '').trim();
    if (relatedQuery) {
      const relTab = await openTabIfAvailable([/супутні\s*товар/i, /сопутствующ/i, /^related/i], plan, true);
      if (relTab.opened) {
        const pane = getActiveTabPane() || document;
        showHud(card.title_uk || 'Товар', 'Підбираю супутні товари...', 'info');
        const searchInp = queryAllDeep('input[type="text"], input[type="search"], input:not([type])', pane).find(
          (el) => isVisible(el) && !el.disabled && /(search|пошук|поиск|супутн|related|товар)/i.test(getFieldContext(el))
        );
        if (searchInp) {
          highlightEl(searchInp);
          setNativeValue(searchInp, relatedQuery);
          searchInp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
          await sleep(550);

          let picked = 0;
          const cbs = queryAllDeep('input[type="checkbox"]', pane).filter((cb) => isVisible(cb) && !cb.disabled && !cb.checked);
          for (const cb of cbs) {
            if (picked >= 3) break;
            setCheckboxState(cb, true);
            picked++;
          }
          if (picked === 0) {
            const addBtns = queryAllDeep('button, a', pane).filter(
              (b) => isVisible(b) && /(додати|вибрати|добавить|выбрать|\+)/i.test((b.innerText || '').trim())
            );
            for (const b of addBtns) {
              if (picked >= 3) break;
              clickLikeHuman(b);
              picked++;
              await sleep(150);
            }
          }
          if (picked > 0) filled.push(`related_items:${picked}`);
        }
        await sleep(200);
      } else if (relTab.reason === 'locked_free_plan' || relTab.reason === 'paywall_modal') {
        warnings.push('Вкладка «Супутні товари» недоступна на безкоштовному тарифі — пропущено.');
      }
    }
  }

  // =========================================================================
  // 7. ACTIVE ERROR DETECTION & 3-ATTEMPT SELF-HEALING SAVE LOOP
  // =========================================================================

  function collectValidationErrors() {
    const errors = [];
    const seen = new Set();

    const errNodes = queryAllDeep(
      '.error:not(.no-error), .has-error, .field-error, .error-banner, .error-box, .validation-error, .invalid-feedback, [role="alert"]'
    ).filter(isVisible);

    for (const node of errNodes) {
      if (node.id === 'save-success-banner' || node.closest('#save-success-banner')) continue;
      const txt = (node.innerText || node.textContent || '').replace(/\s+/g, ' ').trim();
      if (!txt || txt.length < 3) continue;
      // Exclude positive success alerts
      if (/(успішно|успешно|збережено|сохранено)/i.test(txt) && !/(помилк|ошибк|обов.?язков|не\s*заповн|обязательн)/i.test(txt)) {
        continue;
      }
      if (!seen.has(txt)) {
        seen.add(txt);
        errors.push(txt);
      }
    }

    const invalidInputs = queryAllDeep('[aria-invalid="true"], .is-invalid').filter((el) => {
      if (el.closest('#__cartoapp_live_hud')) return false;
      return isVisible(el) || el.tagName === 'INPUT' || el.tagName === 'SELECT';
    });

    for (const el of invalidInputs) {
      const lbl = getCleanFieldLabel(el) || el.name || el.id || 'Поле';
      const msg = `Невалідне поле: ${lbl}`;
      const alreadyMentioned = errors.some((e) => e.toLowerCase().includes(lbl.toLowerCase()));
      if (!alreadyMentioned && !seen.has(msg)) {
        seen.add(msg);
        errors.push(msg);
      }
    }

    return errors;
  }

  function checkSaveSuccess(initialUrl) {
    const errors = collectValidationErrors();
    if (errors.length > 0) return false;

    const currentUrl = window.location.href || '';
    const initNoHash = initialUrl.split('#')[0];
    const currNoHash = currentUrl.split('#')[0];

    // Never treat tariff/paywall/login/error redirects as a successful save!
    if (/\/(tariffs?|pricing|payment|billing|login|signin|auth|error)(\/|\?|$)/i.test(currNoHash)) {
      return false;
    }

    // 1. Real navigation away from /new, /create, /add, /adding
    if (
      initNoHash !== currNoHash &&
      /\/(new|create|add|adding)(\/|\?|$)/i.test(initNoHash) &&
      !/\/(new|create|add|adding)(\/|\?|$)/i.test(currNoHash)
    ) {
      return true;
    }

    // 2. Hash transition to #saved / #success (used in SPAs and sandbox)
    if (/#(saved|success)/i.test(window.location.hash || '')) {
      return true;
    }

    // 3. Visible success banner / toast with confirmation message
    const successNodes = queryAllDeep(
      '#save-success-banner, .success-banner, .toast-success, .alert-success, [class*="success"]'
    ).filter(isVisible);

    const successRx = /(збережено|додано|створено|опубліковано|сохранено|добавлено|успешно|успішно|saved)/i;
    for (const node of successNodes) {
      const txt = (node.innerText || node.textContent || '').trim();
      if (successRx.test(txt)) return true;
    }
    return false;
  }

  function findSubmitButton(saveMode) {
    const buttons = queryAllDeep('button, input[type="submit"], a.btn, [role="button"]').filter(isVisible);
    const savePatterns =
      saveMode === 'draft'
        ? [/чернетк/i, /черновик/i, /^зберегти$/i, /зберегти\s+та\s+закрити/i, /сохранить\s+и\s+закрыть/i, /зберегти/i, /сохранить/i]
        : [
            /зберегти\s+та\s+закрити/i,
            /сохранить\s+и\s+закрыть/i,
            /опублікувати/i,
            /опубликовать/i,
            /^зберегти$/i,
            /зберегти/i,
            /сохранить/i,
            /додати\s+товар/i,
            /добавить\s+товар/i,
          ];

    for (const rx of savePatterns) {
      const hit = buttons.find((b) => {
        const txt = (b.innerText || b.value || '').trim();
        if (!txt || txt.length > 50) return false;
        if (/(папк|folder|оптов|wholesale|характер)/i.test(txt)) return false;
        return rx.test(txt);
      });
      if (hit) return hit;
    }
    return buttons.find((b) => b.type === 'submit') || null;
  }

  async function healValidationErrors(errors, card, settings, marketplace, coreElements, filled, fixedLog) {
    // Switch back to Основне tab first so main required fields are visible
    await openTabIfAvailable([/^основн/i, /^main$/i], 'paid', false);
    await sleep(300);

    // 1. Re-ensure Тип = Товар
    if (fillProductType(card, coreElements)) {
      fixedLog.push('Повторно обрано Тип позиції');
    }

    // 2. Fix invalid Russian title/description (e.g. Zakupka strict Russian-only validation)
    const invalidRuInputs = queryAllDeep('input[aria-invalid="true"], input.is-invalid').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly) return false;
      const ctx = getTightFieldContext(el);
      return /(\(\s*ru\s*\)|name_ru|title_ru|\[ru\]|_ru\b|рос|рус)/i.test(ctx);
    });
    for (const ruEl of invalidRuInputs) {
      const pureRu = await ensureRussianText(card.title_ru, card.title_uk, false);
      if (pureRu) {
        setNativeValue(ruEl, pureRu);
        fixedLog.push('Перекладено і повторно заповнено Назву (ru)');
      }
    }

    // 3. Re-ensure Price
    if (card.price !== null && card.price !== undefined) {
      const priceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|from|від|до\b|max|min|пошук|поиск|націнк|наценк|markup|залишок|остаток)/i.test(ctx)
      );
      if (priceEl && !String(priceEl.value || '').trim()) {
        setNativeValue(priceEl, String(card.price));
        fixedLog.push('Повторно заповнено Ціну');
      }
    }

    // 4. Re-ensure Rubric/Category if invalid or empty
    if (!isRubricAlreadySelected()) {
      await fillCategoryOrRubric(card, marketplace, coreElements, filled);
      fixedLog.push('Повторно обрано Рубрику');
    }

    // 5. Re-ensure Availability
    const availSel = queryAllDeep('select').find(
      (el) => isVisible(el) && !el.disabled && /(наявніст|наличи|availab|presence|stock)/i.test(getFieldContext(el))
    );
    if (availSel && (!availSel.value || availSel.getAttribute('aria-invalid') === 'true')) {
      if (fillAvailability(card, coreElements, filled)) {
        fixedLog.push('Повторно обрано Наявність');
      }
    }

    // 6. Heal missing/invalid required characteristics via FILL_CHARACTERISTICS
    const repairedSpecs = await fillDynamicCharacteristics(card, marketplace, coreElements, filled, true);
    if (repairedSpecs > 0) {
      fixedLog.push(`Заповнено пропущені характеристики (${repairedSpecs})`);
    }

    // 7. Generic rescue for ANY remaining visible [aria-invalid="true"] or empty [required] input/select
    // STRICT NO-FAKE-DATA: skip optional fields (SKU, Stock, Markup, GTIN, MPN, non-required inputs)
    const remainingInvalid = queryAllDeep('[aria-invalid="true"], [required]').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly) return false;
      if (el.type === 'radio' || el.type === 'checkbox' || el.type === 'file') return false;
      const ctx = getTightFieldContext(el);
      if (/(sku|article|артикул|код\s*товар|залишок|остаток|stock_qty|stock_quantity|націнк|наценк|markup|\bgtin\b|\bmpn\b)/i.test(ctx)) {
        return false;
      }
      return !String(el.value || '').trim();
    });

    for (const el of remainingInvalid) {
      const lbl = getCleanFieldLabel(el);
      if (el.tagName === 'SELECT') {
        const firstValid = Array.from(el.options).find(
          (o) => o.value && !/^(--|—|оберіть|выберите|не обрано)/i.test((o.textContent || '').trim())
        );
        if (firstValid) {
          setNativeValue(el, firstValid.value);
          fixedLog.push(`Обрано значення для «${lbl}»: ${firstValid.textContent.trim()}`);
        }
      } else {
        const fallback = resolveLocalCharacteristicValue({ label: lbl }, card);
        if (fallback) {
          setNativeValue(el, fallback);
          fixedLog.push(`Заповнено обовʼязкове поле «${lbl}»`);
        }
      }
    }
  }

  // =========================================================================
  // 8. MAIN ORCHESTRATOR: fillCardForm()
  // =========================================================================

  async function fillCardForm(payload) {
    translationCache.clear();
    const card = payload.card || {};
    const settings = payload.settings || {};
    const marketplace = String(payload.marketplace || 'universal').toLowerCase();
    const photos = Array.isArray(payload.photos) ? payload.photos : [];
    const jobId = String(payload.job_id || '');
    const initialUrl = window.location.href || '';

    const filled = [];
    const warnings = [];
    const validationErrorsSeen = [];
    const validationErrorsFixed = [];
    const coreElements = new Set();
    const stepDelay = Math.max(150, Math.min(800, (Number(settings.human_delay_min_sec) || 0.5) * 320));

    showHud(card.title_uk || 'Товар', 'Очікую завантаження полів форми...', 'info');

    // Poll up to 8 seconds for SPA / iframe form fields to finish mounting
    for (let i = 0; i < 20; i++) {
      if (hasProductFormOpen()) break;
      await sleep(400);
    }

    if (!hasProductFormOpen()) {
      const diag = buildDomDiagnostic();
      showHud(card.title_uk || 'Товар', 'Не знайдено полів форми товару на цій сторінці.', 'err');
      return {
        success: false,
        saved_as: String(settings.save_mode || 'draft'),
        account_plan: 'unknown',
        product_url: window.location.href,
        filled_fields: [],
        warnings,
        validation_errors_seen: [],
        validation_errors_fixed: [],
        error: `Не знайдено полів форми товару. Діагностика DOM: ${diag}`,
      };
    }

    // Detect account plan (free vs paid)
    const accountPlan = detectAccountPlan();
    showHud(
      card.title_uk || 'Товар',
      `Тариф: ${accountPlan === 'paid' ? 'Платний (всі вкладки)' : 'Безкоштовний (Основне + Додаткове)'}`,
      'info'
    );

    // Ensure we start on «Основне» tab
    await openTabIfAvailable([/^основн/i, /^main$/i], accountPlan, false);

    // 1. Тип (Товар / Послуга)
    if (fillProductType(card, coreElements)) {
      filled.push('product_type');
      await sleep(stepDelay);
    }

    // 2. Код товару / Артикул (SKU) — ALWAYS locate & add to coreElements EVEN IF card.sku is empty!
    const skuEl = findBestInput(
      (ctx) => /(sku|article|artikul|артикул|код\s*товар|код\s*позиц|\bcode\b)/i.test(ctx),
      (ctx) => /(zip|пошт|promo|промо|sms|телефон|phone|пошук|поиск|mpn|виробник|производ|gtin|ean|barcode|штрих)/i.test(ctx)
    );
    if (skuEl) {
      coreElements.add(skuEl);
      const skuVal = String(card.sku || '').trim();
      if (settings.fill_sku !== false && skuVal) {
        highlightEl(skuEl);
        setNativeValue(skuEl, skuVal);
        filled.push('sku');
        await sleep(stepDelay);
      }
    }

    // Pre-protect Залишок & Націнка so title/wholesale/specs can NEVER touch them
    const earlyStockEl = findBestInput(
      (ctx) => /(залишок|остаток|кількість\s*на\s*склад|количество\s*на\s*склад|stock_qty|stock_quantity|remainder)/i.test(ctx),
      (ctx) => /(мінімальн|минимальн|оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
    );
    if (earlyStockEl) coreElements.add(earlyStockEl);

    const earlyMarkupEl = findBestInput((ctx) => /(націнк|наценк|markup|margin)/i.test(ctx));
    if (earlyMarkupEl) coreElements.add(earlyMarkupEl);

    // 3. Bilingual / Multilingual Titles (Назва UA + Назва RU + EN/PL/DE/FR/ES/CS/RO)
    if (settings.fill_title !== false) {
      await fillBilingualTitles(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', '✓ Заповнено назву товару (UA/RU)', 'info');
      await sleep(stepDelay);
    }

    // 4. Top-level Brand / Виробник (if outside dynamic specs)
    if (settings.fill_specs !== false && card.brand) {
      const brandEl = findBestInput(
        (ctx) => /(brand|vendor|manufacturer|бренд|виробник|производ|торгов)/i.test(ctx),
        (ctx, el) => coreElements.has(el) || /(country|країн|стран|пошук|поиск|mpn|код)/i.test(ctx)
      );
      if (brandEl && !brandEl.closest('[data-section="specs"], #zk-dynamic-specs, #rz-dynamic-specs')) {
        highlightEl(brandEl);
        setNativeValue(brandEl, card.brand);
        coreElements.add(brandEl);
        filled.push('brand');
        await sleep(stepDelay);
      }
    }

    // 5. Bilingual / Multilingual Description (Опис UA + ☐ Опис російською мовою + EN/PL/...)
    if (settings.fill_description !== false) {
      await fillBilingualDescriptions(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', '✓ Заповнено опис товару', 'info');
      await sleep(stepDelay);
    }

    // 6. Ціна + Оптові ціни + Мінімальне замовлення (skipping Націнка)
    if (settings.fill_price !== false) {
      await fillPriceAndWholesale(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', `✓ Ціна: ${card.price ?? '—'}`, 'info');
      await sleep(stepDelay);
    }

    // 7. Deep Rubric Engine (Автопідбір + Search + Multi-Level Tree) -> waits 1400ms for Category Filters
    if (settings.fill_category !== false) {
      await fillCategoryOrRubric(card, marketplace, coreElements, filled);
    }

    // 8. ALL Dynamic Category Filters / Characteristics (AI FILL_CHARACTERISTICS + strict no-fake-data)
    if (settings.fill_specs !== false) {
      await fillDynamicCharacteristics(card, marketplace, coreElements, filled, false);
      await sleep(stepDelay);
    }

    // 9. Папка на сайті / Група товарів (<select> OR `📁 Коренева папка` modal + creation)
    if (card.folder_group) {
      await fillFolderGroup(card, coreElements, filled);
      await sleep(stepDelay);
    }

    // 10. Наявність (segmented buttons / radio / select) + Залишок (ONLY if stock_quantity provided!)
    if (settings.fill_stock !== false) {
      fillAvailability(card, coreElements, filled);
      fillStockQuantity(card, coreElements, filled);
      await sleep(stepDelay);
    }

    // 11. Keywords / Ключові слова (main tab)
    if (settings.fill_keywords !== false && card.keywords_uk && card.keywords_uk.length) {
      const kwStr = Array.isArray(card.keywords_uk) ? card.keywords_uk.join(', ') : String(card.keywords_uk);
      const kwEl =
        findBestInput(
          (ctx) => /(keyword|пошуков|поисков|ключ|тег|\btags?\b)/i.test(ctx),
          (ctx) => /(meta|мета)/i.test(ctx)
        ) ||
        queryAllDeep('textarea').find(
          (el) => isVisible(el) && !el.disabled && /(keyword|пошуков|поисков|ключ|тег)/i.test(getFieldContext(el)) && !/(meta|мета)/i.test(getFieldContext(el))
        );
      if (kwEl) {
        highlightEl(kwEl);
        setNativeValue(kwEl, kwStr);
        coreElements.add(kwEl);
        filled.push('keywords');
        await sleep(stepDelay);
      }
    }

    // 12. Photos (STRICTLY ONCE per card)
    if (settings.fill_photos !== false && photos.length > 0) {
      await uploadPhotosOnce(card, photos, jobId, filled, warnings);
    }

    // 13. Tab «Додаткове» (MPN, conditional GTIN, Dimensions, Packaging)
    await fillAdditionalTab(card, accountPlan, coreElements, filled);

    // 14. Paid-Plan Tabs («Мета-теги», «Інструкції», «Супутні товари»)
    await fillPaidTabs(card, accountPlan, coreElements, filled, warnings);

    // Switch back to «Основне» tab before saving
    await openTabIfAvailable([/^основн/i, /^main$/i], accountPlan, false);
    await sleep(250);

    // 15. Active Error Detection & 3-Attempt Self-Healing Save Loop
    const saveMode = String(settings.save_mode || 'draft');
    let saveConfirmed = false;
    let saveAttempts = 0;

    if (saveMode !== 'fill_only_no_submit' && filled.length > 0) {
      for (let attempt = 1; attempt <= 3; attempt++) {
        saveAttempts = attempt;
        const submitBtn = findSubmitButton(saveMode);
        if (!submitBtn) {
          warnings.push('Кнопку збереження не знайдено на сторінці.');
          break;
        }

        showHud(
          card.title_uk || 'Товар',
          attempt === 1 ? `Зберігаю картку (${saveMode})...` : `Повторне збереження (спроба ${attempt}/3)...`,
          'info'
        );
        clickLikeHuman(submitBtn);
        await sleep(2200);

        const currentErrors = collectValidationErrors();
        const isSaved = checkSaveSuccess(initialUrl);

        if (isSaved && currentErrors.length === 0) {
          saveConfirmed = true;
          break;
        }

        for (const errTxt of currentErrors) {
          if (!validationErrorsSeen.includes(errTxt)) validationErrorsSeen.push(errTxt);
        }

        if (attempt < 3) {
          showHud(
            card.title_uk || 'Товар',
            `Виправляю помилки валідації (спроба ${attempt + 1}/3)...`,
            'warn'
          );
          await healValidationErrors(
            currentErrors,
            card,
            settings,
            marketplace,
            coreElements,
            filled,
            validationErrorsFixed
          );
          await sleep(500);
        }
      }
    }

    const ok = saveMode === 'fill_only_no_submit' ? filled.length > 0 : saveConfirmed;
    let errorMsg = '';
    if (!ok) {
      const diagShort = buildDomDiagnostic().slice(0, 320);
      if (validationErrorsSeen.length > 0) {
        errorMsg = `Форма не збереглась після ${saveAttempts} спроб. Помилки валідації: ${validationErrorsSeen.join(' | ')} [Заповнено: ${filled.join(', ')}]`;
      } else {
        errorMsg = `Форма не збереглась після ${saveAttempts} спроб [Заповнено: ${filled.join(', ')}]. ${diagShort}`;
      }
    }

    showHud(
      card.title_uk || 'Товар',
      ok ? `Готово! Збережено (${filled.length} полів)` : errorMsg.slice(0, 140),
      ok ? 'ok' : 'err'
    );

    return {
      success: ok,
      saved_as: saveMode,
      account_plan: accountPlan,
      product_url: window.location.href,
      filled_fields: filled,
      warnings,
      validation_errors_seen: validationErrorsSeen,
      validation_errors_fixed: validationErrorsFixed,
      save_attempts: saveAttempts,
      error: errorMsg,
    };
  }

  window.__cartoAppRunAutofill = async function (payload) {
    window.__cartoAppCancelled = false;
    try {
      if (payload && payload.phase === 'inspect') {
        return await inspectPage();
      }
      return await fillCardForm(payload || {});
    } catch (err) {
      const msg = String(err && err.message ? err.message : err);
      if (msg === 'CANCELLED_BY_USER') {
        showHud('CartoApp', 'Пауза — зупинено миттєво.', 'warn');
      }
      return {
        success: false,
        cancelled: msg === 'CANCELLED_BY_USER',
        filled_fields: [],
        validation_errors_seen: [],
        validation_errors_fixed: [],
        error: msg,
      };
    }
  };
})();
