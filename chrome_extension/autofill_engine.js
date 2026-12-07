/**
 * CartoApp Visual Live Autofill Engine v2.0.0 — Full-Form & Self-Healing Automation.
 * Deeply tailored for Zakupka.com AND works universally across Prom.ua, Rozetka,
 * Bigl.ua, OLX, Хорошоп, OpenCart, and custom seller cabinets.
 *
 * Features:
 * - Account tariff/plan detection (Free vs Paid) + automatic paywall modal safety
 * - Full «Основне» coverage: Тип, Код товару, Bilingual UK+RU Title & Description,
 *   Price + Wholesale tiers, Автопідбір + AI Rubric Selection, AI Dynamic Characteristics,
 *   Folder / Group selection + inline creation, Availability, Single-upload Photos
 * - Full «Додаткове» tab: MPN, conditional GTIN, Dimensions (L/W/H/Weight), Packaging
 * - Paid-plan tabs: «Мета-теги», «Інструкції», «Супутні товари»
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
        <div style="font-weight:700;font-size:13px;color:#38bdf8;">CartoApp v2.0 · Живе заповнення</div>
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

  function getFieldContext(el) {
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

    function isSafeLabelSibling(node) {
      if (!node || node.nodeType !== 1) return false;
      const tag = node.tagName;
      if (/^(H[1-6]|INPUT|SELECT|TEXTAREA|BUTTON|FORM|TABLE|UL|OL)$/.test(tag)) return false;
      if (node.classList && (node.classList.contains('field') || node.classList.contains('form-group') || node.classList.contains('panel') || node.classList.contains('card'))) {
        return false;
      }
      if (node.querySelector && node.querySelector('input, select, textarea')) return false;
      const txt = (node.innerText || node.textContent || '').trim();
      return txt.length > 0 && txt.length <= 90;
    }

    const prev = el.previousElementSibling;
    if (isSafeLabelSibling(prev)) {
      parts.push(prev.innerText || prev.textContent || '');
    }
    if (el.parentElement && el.parentElement.previousElementSibling) {
      const pprev = el.parentElement.previousElementSibling;
      if (isSafeLabelSibling(pprev)) {
        parts.push(pprev.innerText || pprev.textContent || '');
      }
    }

    const row =
      el.closest &&
      el.closest('tr, .form-group, .field, .b-input, [class*="field"]');
    if (row) {
      const lblEl = row.querySelector('label, th, .label, [class*="label"], [class*="caption"]');
      if (lblEl && lblEl !== el && !lblEl.contains(el)) {
        parts.push((lblEl.innerText || lblEl.textContent || '').slice(0, 120));
      }
    }
    return parts.join(' ').replace(/\s+/g, ' ').trim().toLowerCase();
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
    const targetRx = wantService ? /(послуг|услуг|service)/i : /(^|\b)(товар|product|goods)(\b|$)/i;
    const typeGroupRx = /(тип\s*(позиц|товар)?|product_type|item_type|kind|\btype\b)/i;

    // 1. Radio buttons
    const radios = queryAllDeep('input[type="radio"]').filter((el) => !el.disabled && (isVisible(el) || (el.closest('label') && isVisible(el.closest('label')))));
    for (const r of radios) {
      const ctx = getFieldContext(r);
      const val = String(r.value || '').toLowerCase();
      const parentTxt = (r.closest('label') && r.closest('label').innerText) || '';
      const isMatchGroup = typeGroupRx.test(ctx) || /(товар|послуг|услуг)/i.test(parentTxt);
      if (isMatchGroup && (targetRx.test(parentTxt) || targetRx.test(val) || targetRx.test(ctx))) {
        setRadioChecked(r);
        coreElements.add(r);
        return true;
      }
    }

    // 2. Toggle buttons inside a container labeled Тип
    const containers = queryAllDeep('.field, .form-group, [class*="type"], [class*="radio"], [class*="toggle"]').filter(isVisible);
    for (const box of containers) {
      const head = box.querySelector('label, .label, legend, [class*="label"]');
      if (!head || !/тип(\s+позиц|\s+товар)?$/i.test((head.innerText || '').replace(/\*/g, '').trim())) continue;
      const btns = Array.from(box.querySelectorAll('button, [role="radio"], label')).filter(isVisible);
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
    const titleRu = String(card.title_ru || card.title_uk || '').trim();
    if (!titleUk && !titleRu) return;

    const excludeTitleRx =
      /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|производ|email|phone|тел|sku|артикул|код|login|парол|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|seo|папк|folder|груп|group|упаков|характер|spec)/i;
    const includeTitleRx = /(name_uk|title_uk|name_ru|title_ru|product.?name|назв|наимен|заголов|\bname\b|\btitle\b)/i;

    const allTitleInputs = getVisibleTextInputs().filter((el) => {
      const ctx = getFieldContext(el);
      return includeTitleRx.test(ctx) && !excludeTitleRx.test(ctx);
    });

    const ukRx = /(_uk\b|_ua\b|\[uk\]|\[ua\]|укр|\(ua\)|\(укр\)|україн)/i;
    const ruRx = /(_ru\b|\[ru\]|рос|рус|\(ru\)|\(рос\)|\(рус\)|русск|російськ)/i;

    let ukEl = allTitleInputs.find((el) => ukRx.test(getFieldContext(el)));
    let ruEl = allTitleInputs.find((el) => ruRx.test(getFieldContext(el)) && el !== ukEl);

    if (!ukEl && allTitleInputs.length >= 1) {
      ukEl = allTitleInputs.find((el) => el !== ruEl) || allTitleInputs[0];
    }
    if (!ruEl && allTitleInputs.length >= 2) {
      ruEl = allTitleInputs.find((el) => el !== ukEl);
    }

    // Fallback for forms (e.g. Zakupka) where title inputs have generic names/placeholders or sit inside a shared panel
    if (!ukEl) {
      const fallbackCandidates = getVisibleTextInputs().filter((el) => {
        if (coreElements.has(el) || el.type === 'number') return false;
        const own = `${el.name || ''} ${el.id || ''} ${el.placeholder || ''} ${el.getAttribute('aria-label') || ''}`.toLowerCase();
        if (/(search|пошук|поиск|price|цін|цен|sku|артикул|код|code|mpn|gtin|length|width|height|weight|вага|довжин|ширин|висот|email|phone|тел|url|http)/i.test(own)) {
          return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width >= 180;
      });
      if (fallbackCandidates.length >= 1) ukEl = fallbackCandidates[0];
      if (!ruEl && fallbackCandidates.length >= 2) ruEl = fallbackCandidates[1];
    }

    if (ukEl && titleUk) {
      highlightEl(ukEl);
      setNativeValue(ukEl, titleUk);
      coreElements.add(ukEl);
      if (!filled.includes('title_uk')) filled.push('title_uk');
      await sleep(180);
    }

    if (ruEl && titleRu) {
      highlightEl(ruEl);
      setNativeValue(ruEl, titleRu);
      coreElements.add(ruEl);
      if (!filled.includes('title_ru')) filled.push('title_ru');
      await sleep(180);
      return;
    }

    // Check if there is a language switcher (УКР/РОС or UA/RU) right next to the title input
    if (ukEl && titleRu && !ruEl) {
      const block = ukEl.closest('.field, .form-group, .panel, .card, [class*="name"], [class*="title"]');
      if (block) {
        const langBtns = Array.from(block.querySelectorAll('button, a, [role="tab"], span')).filter(isVisible);
        const ruTab = langBtns.find((b) => /^(рос|рус|ru|російською|на русском)$/i.test((b.innerText || '').trim()));
        const ukTab = langBtns.find((b) => /^(укр|ua|українською)$/i.test((b.innerText || '').trim()));
        if (ruTab) {
          clickLikeHuman(ruTab);
          await sleep(350);
          const ruInputNow =
            getVisibleTextInputs(block).find((el) => el !== ukEl && !excludeTitleRx.test(getFieldContext(el))) ||
            (isVisible(ukEl) ? ukEl : null);
          if (ruInputNow) {
            highlightEl(ruInputNow);
            setNativeValue(ruInputNow, titleRu);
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
          // Sync TinyMCE if available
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
      if (/(desc|опис|текст|text|content|body)/i.test(ctx) || results.length === 0) {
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

    const descPlainRu = String(card.description_ru || descPlainUk || '').trim();
    const descHtmlRu =
      String(card.description_html_ru || '').trim() ||
      (card.description_ru ? `<p>${String(card.description_ru).replace(/\n+/g, '</p><p>')}</p>` : descHtmlUk);

    if (!descPlainUk && !descHtmlUk) return;

    const editors = findDescriptionEditors(null);
    const ruRx = /(_ru\b|\[ru\]|data-lang="ru"|рос|рус|російськ|на русском)/i;
    const ukEditor = editors.find((el) => !ruRx.test(getFieldContext(el))) || editors[0];
    let ruEditor = editors.find((el) => el !== ukEditor && ruRx.test(getFieldContext(el)));

    if (ukEditor) {
      if (setRichEditorContent(ukEditor, descHtmlUk, descPlainUk)) {
        coreElements.add(ukEditor);
        if (!filled.includes('description_uk')) filled.push('description_uk');
        await sleep(220);
      }
    }

    // If RU editor is already visible, fill it directly
    if (ruEditor && (descHtmlRu || descPlainRu)) {
      if (setRichEditorContent(ruEditor, descHtmlRu, descPlainRu)) {
        coreElements.add(ruEditor);
        if (!filled.includes('description_ru')) filled.push('description_ru');
        await sleep(200);
        return;
      }
    }

    // Otherwise look for "Опис російською" / "Описание на русском" / "Російською" / "RU" button near description block
    if (descHtmlRu || descPlainRu) {
      const descContainer =
        (ukEditor && ukEditor.closest('.panel, .card, .field, .form-group, [class*="desc"], [class*="editor"]')) || document;
      const ruBtnPatterns = [
        /опис\s*російськ/i,
        /описание\s*на\s*русск/i,
        /додати\s*опис\s*російськ/i,
        /російською/i,
        /на\s*русском/i,
        /^русский$/i,
        /^рос$/i,
        /^рус$/i,
        /^ru$/i,
      ];

      let ruToggleBtn = null;
      const localBtns = queryAllDeep('button, a, [role="button"], [role="tab"], label', descContainer).filter(isVisible);
      for (const rx of ruBtnPatterns) {
        ruToggleBtn = localBtns.find((b) => rx.test((b.innerText || b.textContent || '').trim()));
        if (ruToggleBtn) break;
      }
      if (!ruToggleBtn && descContainer !== document) {
        // Fallback: search page-wide specifically for "Опис російською" / "Описание на русском"
        const pageBtns = queryAllDeep('button, a, [role="button"]').filter(isVisible);
        ruToggleBtn = pageBtns.find((b) =>
          /(опис\s*російськ|описание\s*на\s*русск|додати\s*опис\s*російськ)/i.test((b.innerText || '').trim())
        );
      }

      if (ruToggleBtn) {
        clickLikeHuman(ruToggleBtn);
        await sleep(450);
        const usedSet = new Set(ukEditor ? [ukEditor] : []);
        const newEditors = findDescriptionEditors(usedSet);
        ruEditor = newEditors.find((el) => ruRx.test(getFieldContext(el))) || newEditors[0];
        if (ruEditor) {
          if (setRichEditorContent(ruEditor, descHtmlRu, descPlainRu)) {
            coreElements.add(ruEditor);
            if (!filled.includes('description_ru')) filled.push('description_ru');
            await sleep(200);
          }
        }
      }
    }
  }

  async function fillPriceAndWholesale(card, coreElements, filled) {
    if (card.price !== null && card.price !== undefined && String(card.price).trim() !== '') {
      const priceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|from|від|от\b|до\b|max|min|пошук|поиск|кільк|колич|qty|шт)/i.test(ctx)
      );
      if (priceEl) {
        highlightEl(priceEl);
        setNativeValue(priceEl, String(card.price));
        coreElements.add(priceEl);
        if (!filled.includes('price')) filled.push('price');
        await sleep(200);
      }
    }

    // Wholesale tiers: card.wholesale_prices = [{ min_qty, price }, ...]
    if (Array.isArray(card.wholesale_prices) && card.wholesale_prices.length > 0) {
      const checkboxes = queryAllDeep('input[type="checkbox"]').filter(
        (el) => !el.disabled && (isVisible(el) || (el.closest('label') && isVisible(el.closest('label'))))
      );
      const wsCheck = checkboxes.find((cb) => /(оптов|wholesale)/i.test(getFieldContext(cb)));
      if (wsCheck) {
        setCheckboxState(wsCheck, true);
        coreElements.add(wsCheck);
        await sleep(500);
      } else {
        // Fallback: clickable label/button "Оптові ціни"
        const wsToggle = queryAllDeep('label, button, a').find(
          (el) => isVisible(el) && /(оптові\s*ціни|оптовые\s*цены)/i.test((el.innerText || '').trim())
        );
        if (wsToggle) {
          clickLikeHuman(wsToggle);
          await sleep(500);
        }
      }

      // Locate wholesale section container (strictly container elements, never input/label/button!)
      const wsContainer =
        queryAllDeep('[data-wholesale], div[id*="wholesale"], div[class*="wholesale"], section[id*="wholesale"], fieldset[id*="wholesale"], div[id*="opt_price"]').find(
          (el) => isVisible(el) && !/^(INPUT|LABEL|BUTTON|A)$/.test(el.tagName)
        ) ||
        (wsCheck && wsCheck.closest('.panel, .card, .field, [class*="price"]')) ||
        document;

      function getWholesaleRows() {
        const rows = queryAllDeep('.wholesale-row, [data-wholesale-row], .opt-row, tr', wsContainer).filter((r) => {
          if (!isVisible(r)) return false;
          const ins = getVisibleTextInputs(r);
          return ins.length >= 2;
        });
        if (rows.length > 0) return rows;

        // Fallback: pair up inputs inside wsContainer whose context mentions wholesale/opt
        const wsInputs = getVisibleTextInputs(wsContainer).filter((el) => !coreElements.has(el));
        const syntheticRows = [];
        for (let i = 0; i + 1 < wsInputs.length; i += 2) {
          syntheticRows.push({ _pair: [wsInputs[i], wsInputs[i + 1]] });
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

        const rowInputs = row._pair ? row._pair : getVisibleTextInputs(row);
        if (rowInputs.length < 2) continue;

        let priceInp = rowInputs.find((el) => /(price|цін|цен)/i.test(getFieldContext(el)));
        let qtyInp = rowInputs.find((el) => el !== priceInp && /(qty|min|кільк|колич|від|от\b|шт|count)/i.test(getFieldContext(el)));
        if (!priceInp) priceInp = rowInputs[0];
        if (!qtyInp) qtyInp = rowInputs.find((el) => el !== priceInp) || rowInputs[1];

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

      if (tiersFilled > 0) {
        filled.push(`wholesale_prices:${tiersFilled}`);
      }
    }
  }

  // =========================================================================
  // 4. SMART AI RUBRIC / CATEGORY SELECTION + DYNAMIC CHARACTERISTICS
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

  async function fillCategoryOrRubric(card, marketplace, coreElements, filled) {
    let selected = false;

    // Step A: Look for "Автопідбір" / "Підібрати рубрику" / "Автоподбор" button
    const autoBtn = queryAllDeep('button, a, [role="button"]').find(
      (el) =>
        isVisible(el) &&
        /(автопідбір|підібрати\s*рубрик|автоподбор|подобрать\s*рубрик)/i.test((el.innerText || el.textContent || '').trim())
    );

    if (autoBtn) {
      showHud(card.title_uk || 'Товар', 'Запускаю автопідбір рубрики...', 'info');
      clickLikeHuman(autoBtn);
      await sleep(1200);

      // Check if candidate rubric buttons / radios / list items appeared
      const suggestionContainers = queryAllDeep(
        '.rubric-suggestions, .category-suggestions, [data-rubric-suggestions], [class*="rubric-list"], [class*="suggestion"]'
      ).filter(isVisible);

      let candidateEls = [];
      for (const box of suggestionContainers) {
        const items = Array.from(box.querySelectorAll('button, a, li, label, [data-rubric-option], [role="option"]')).filter(isVisible);
        for (const it of items) {
          const txt = (it.innerText || it.textContent || '').replace(/\s+/g, ' ').trim();
          if (txt && txt.length >= 3 && txt.length <= 140) {
            candidateEls.push({ el: it, label: txt });
          }
        }
      }

      if (candidateEls.length > 0) {
        const labels = candidateEls.map((c) => c.label);
        const idx = await pickBestOptionWithAI(card, labels, marketplace);
        if (idx >= 0 && candidateEls[idx]) {
          clickLikeHuman(candidateEls[idx].el);
          selected = true;
          showHud(card.title_uk || 'Товар', `✓ Обрано рубрику: ${candidateEls[idx].label}`, 'info');
        }
      }
    }

    // Step B: Check <select> rubric / category (excluding folder / availability / packaging)
    const catSelects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
    const catSel = catSelects.find((el) => {
      const ctx = getFieldContext(el);
      if (/(папк|folder|наявніст|наличи|availab|presence|stock|упаков|packag|тип\s*позиц)/i.test(ctx)) return false;
      return /(categor|rubric|категор|рубрик|розділ|раздел)/i.test(ctx);
    });

    if (catSel) {
      coreElements.add(catSel);
      const alreadyHasValidVal =
        catSel.value &&
        catSel.value.trim() !== '' &&
        !/^(--|—|оберіть|выберите)/i.test((catSel.options[catSel.selectedIndex] && catSel.options[catSel.selectedIndex].textContent) || '');

      if (!selected || !alreadyHasValidVal) {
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

    if (selected) {
      if (!filled.includes('category')) filled.push('category');
      // Wait 1200ms for dynamic characteristics of the selected rubric to render
      await sleep(1200);
    }
    return selected;
  }

  function findCharacteristicControls(coreElements) {
    const excludeCtxRx =
      /(search|пошук|поиск|\btitle\b|назв|наимен|\bprice\b|цін|цен|\bsku\b|артикул|код\s*товар|rubric|рубрик|категор|categor|папк|folder|наявніст|наличи|availab|presence|stock_qty|кількіст|wholesale|оптов|keyword|ключ|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|\bseo\b|\bgtin\b|\bmpn\b|довжин|ширин|висот|вага|упаков|packag|тип\s*позиц|product_type)/i;

    const specSections = queryAllDeep(
      '[data-section="specs"], [id*="dynamic-spec"], [id*="specs-box"], [id*="specs-section"], [id*="params-section"], [id*="characteristics"], [class*="characteristic"], [class*="specs-list"]'
    ).filter(isVisible);

    const found = [];
    const seen = new Set();

    function collectFromRoot(root, strictSpecMarker) {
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
            /^(attr\[|spec_|param_|char_)/i.test(el.name || '') ||
            /(spec|param|attr|char)/i.test(el.id || '');
          if (!hasMarker) continue;
        }
        seen.add(el);
        found.push(el);
      }
    }

    for (const sec of specSections) {
      collectFromRoot(sec, false);
    }
    // Also pick up any stray visible [data-spec-label] / attr[...] controls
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

    // 2. Standard known card fields
    if (/(виробник|бренд|марка|brand|manufacturer|vendor)/i.test(labelL) && !/(країн|стран|country)/i.test(labelL)) {
      return String(card.brand || '').trim();
    }
    if (/(країн|стран|country)/i.test(labelL)) {
      return String(card.country || 'Україна').trim();
    }
    if (/(стан|состоян|condition)/i.test(labelL)) {
      return card.condition === 'used' ? 'Вживаний' : 'Новий';
    }
    if (/(гарант|warranty)/i.test(labelL)) {
      return String(specs['Гарантія'] || specs['Гарантия'] || '12 місяців');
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
    const controls = findCharacteristicControls(coreElements);
    if (controls.length === 0) return 0;

    const targetControls = onlyEmpty
      ? controls.filter((el) => {
          if (el.type === 'checkbox') return false;
          return !String(el.value || '').trim();
        })
      : controls;

    if (targetControls.length === 0) return 0;

    // Build descriptor payload for AI endpoint /api/runner/fill-characteristics
    const fieldDescriptors = targetControls.map((el, idx) => {
      const label = getCleanFieldLabel(el) || el.name || el.id || `field_${idx}`;
      const options =
        el.tagName === 'SELECT'
          ? Array.from(el.options)
              .filter((o) => o.value && !/^(--|—|оберіть|выберите|не обрано)/i.test((o.textContent || '').trim()))
              .map((o) => (o.textContent || '').trim())
          : [];
      return {
        key: label,
        id: el.id || el.name || `char_${idx}`,
        label,
        type: el.tagName === 'SELECT' ? 'select' : el.type === 'checkbox' ? 'checkbox' : el.type === 'number' ? 'number' : 'text',
        required: Boolean(el.required || el.getAttribute('aria-required') === 'true'),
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

    // Normalize AI map keys for flexible lookup
    const aiValuesLower = {};
    for (const [k, v] of Object.entries(aiValues)) {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        aiValuesLower[k.toLowerCase().trim()] = v;
      }
    }

    let filledCount = 0;
    for (let i = 0; i < targetControls.length; i++) {
      const el = targetControls[i];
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

      // If still empty and field is required on a <select>, pick best reasonable option
      if ((val === '' || val === null || val === undefined) && desc.required && el.tagName === 'SELECT' && desc.options.length > 0) {
        val = desc.options[0];
      }

      if (val === '' || val === null || val === undefined) continue;

      if (el.tagName === 'SELECT') {
        let ok = selectBestOption(el, String(val), 15);
        if (!ok && desc.required && desc.options.length > 0) {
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
  // 5. FOLDER / GROUP + AVAILABILITY + PHOTOS
  // =========================================================================

  async function fillFolderGroup(card, coreElements, filled) {
    const folderName = String(card.folder_group || '').trim();
    if (!folderName) return false;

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

      // Folder doesn't exist yet -> try clicking "Створити папку" / "Додати папку" / "+ Нова група"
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
    }
    return false;
  }

  function fillAvailability(card, coreElements, filled) {
    const rawStatus = String(card.availability_status || (card.in_stock === false ? 'out_of_stock' : 'in_stock')).toLowerCase();
    const targets =
      rawStatus === 'on_order' || rawStatus === 'order'
        ? ['Під замовлення', 'Под заказ', 'on_order', 'order', 'На замовлення']
        : rawStatus === 'out_of_stock' || rawStatus === 'not_available'
        ? ['Немає в наявності', 'Нет в наличии', 'out_of_stock', 'not_available']
        : ['В наявності', 'В наличии', 'in_stock', 'available', 'Є в наявності'];

    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled);
    const availSel = selects.find((el) => {
      const ctx = getFieldContext(el);
      return /(наявніст|наличи|availab|presence|stock)/i.test(ctx);
    });

    if (availSel) {
      coreElements.add(availSel);
      if (selectBestOption(availSel, targets, 15)) {
        if (!filled.includes('availability')) filled.push('availability');
        return true;
      }
    }

    // Fallback: radio buttons for availability
    const radios = queryAllDeep('input[type="radio"]').filter((el) => !el.disabled);
    for (const r of radios) {
      const ctx = getFieldContext(r);
      if (!/(наявніст|наличи|availab|presence|stock)/i.test(ctx)) continue;
      const lblTxt = ((r.closest('label') && r.closest('label').innerText) || ctx).toLowerCase();
      if (targets.some((t) => lblTxt.includes(t.toLowerCase()) || String(r.value || '').toLowerCase() === t.toLowerCase())) {
        setRadioChecked(r);
        coreElements.add(r);
        if (!filled.includes('availability')) filled.push('availability');
        return true;
      }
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
      // Already populated on this form instance — do not duplicate!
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
    const tabRes = await openTabIfAvailable([/^додатков/i, /^дополнительн/i, /^additional$/i], plan, false);
    if (!tabRes.opened) return;

    const pane = getActiveTabPane() || document;
    showHud(card.title_uk || 'Товар', 'Заповнюю вкладку «Додаткове»...', 'info');

    // MPN / Код виробника товару -> card.mpn || card.sku
    const mpnVal = String(card.mpn || card.sku || '').trim();
    if (mpnVal) {
      const mpnEl = findBestInput((ctx) => /(\bmpn\b|код\s*виробник|код\s*производ)/i.test(ctx), null, pane);
      if (mpnEl) {
        highlightEl(mpnEl);
        setNativeValue(mpnEl, mpnVal);
        coreElements.add(mpnEl);
        filled.push('mpn');
      }
    }

    // GTIN -> ONLY if card.gtin is explicitly non-empty!
    const gtinVal = String(card.gtin || '').trim();
    if (gtinVal) {
      const gtinEl = findBestInput((ctx) => /(\bgtin\b|\bean\b|штрих\s*код|barcode)/i.test(ctx), null, pane);
      if (gtinEl) {
        highlightEl(gtinEl);
        setNativeValue(gtinEl, gtinVal);
        coreElements.add(gtinEl);
        filled.push('gtin');
      }
    }

    // Dimensions: length_cm, width_cm, height_cm, weight_kg
    const dims = (card.dimensions && typeof card.dimensions === 'object' ? card.dimensions : {}) || {};
    const dimFields = [
      { key: 'length_cm', val: dims.length_cm, rx: /(довжин|длин|length)/i },
      { key: 'width_cm', val: dims.width_cm, rx: /(ширин|width)/i },
      { key: 'height_cm', val: dims.height_cm, rx: /(висот|высот|height)/i },
      { key: 'weight_kg', val: dims.weight_kg, rx: /(вага|вес\b|weight)/i },
    ];
    for (const df of dimFields) {
      if (df.val === undefined || df.val === null || String(df.val).trim() === '') continue;
      const el = findBestInput((ctx) => df.rx.test(ctx), null, pane);
      if (el) {
        highlightEl(el);
        setNativeValue(el, String(df.val));
        coreElements.add(el);
        filled.push(df.key);
      }
    }

    // Спосіб упаковки
    const packVal = String(card.packaging_type || '').trim();
    if (packVal) {
      const packSel = queryAllDeep('select', pane).find((el) => isVisible(el) && !el.disabled && /(упаков|packag)/i.test(getFieldContext(el)));
      if (packSel) {
        if (selectBestOption(packSel, packVal, 15)) {
          coreElements.add(packSel);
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
        ? [/чернетк/i, /черновик/i, /^зберегти$/i, /зберегти/i, /сохранить/i]
        : [/опублікувати/i, /опубликовать/i, /^зберегти$/i, /зберегти/i, /сохранить/i, /додати\s+товар/i, /добавить\s+товар/i];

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

    // 2. Re-ensure UK & RU Titles
    await fillBilingualTitles(card, coreElements, filled);

    // 3. Re-ensure Price
    if (card.price !== null && card.price !== undefined) {
      const priceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|from|від|до\b|max|min|пошук|поиск)/i.test(ctx)
      );
      if (priceEl && !String(priceEl.value || '').trim()) {
        setNativeValue(priceEl, String(card.price));
        fixedLog.push('Повторно заповнено Ціну');
      }
    }

    // 4. Re-ensure Rubric/Category if invalid or empty
    const catSel = queryAllDeep('select').find(
      (el) =>
        isVisible(el) &&
        !el.disabled &&
        /(categor|rubric|категор|рубрик)/i.test(getFieldContext(el)) &&
        !/(папк|folder|наявніст|availab)/i.test(getFieldContext(el))
    );
    if (catSel && (!catSel.value || catSel.getAttribute('aria-invalid') === 'true')) {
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
    const remainingInvalid = queryAllDeep('[aria-invalid="true"], [required]').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly) return false;
      if (el.type === 'radio' || el.type === 'checkbox' || el.type === 'file') return false;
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
        const fallback =
          resolveLocalCharacteristicValue({ label: lbl }, card) ||
          (el.type === 'number' ? String(card.price || 1) : String(card.brand || card.title_uk || 'Стандарт'));
        setNativeValue(el, fallback);
        fixedLog.push(`Заповнено обовʼязкове поле «${lbl}»`);
      }
    }
  }

  // =========================================================================
  // 8. MAIN ORCHESTRATOR: fillCardForm()
  // =========================================================================

  async function fillCardForm(payload) {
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

    // 2. Код товару / Артикул (SKU)
    if (settings.fill_sku !== false && card.sku) {
      const skuEl = findBestInput(
        (ctx) => /(sku|article|artikul|артикул|код\s*товар|код\s*позиц|\bcode\b)/i.test(ctx),
        (ctx) => /(zip|пошт|promo|промо|sms|телефон|phone|пошук|поиск|mpn|виробник|производ|gtin|ean|barcode|штрих)/i.test(ctx)
      );
      if (skuEl) {
        highlightEl(skuEl);
        setNativeValue(skuEl, card.sku);
        coreElements.add(skuEl);
        filled.push('sku');
        await sleep(stepDelay);
      }
    }

    // 3. Bilingual Titles (Назва УКР + Назва РОС)
    if (settings.fill_title !== false) {
      await fillBilingualTitles(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', '✓ Заповнено назву товару (УКР/РОС)', 'info');
      await sleep(stepDelay);
    }

    // 4. Top-level Brand / Виробник (if outside dynamic specs)
    if (settings.fill_specs !== false && card.brand) {
      const brandEl = findBestInput(
        (ctx) => /(brand|vendor|manufacturer|бренд|виробник|производ|торгов)/i.test(ctx),
        (ctx) => /(country|країн|стран|пошук|поиск|mpn|код)/i.test(ctx)
      );
      if (brandEl && !brandEl.closest('[data-section="specs"], #zk-dynamic-specs, #rz-dynamic-specs')) {
        highlightEl(brandEl);
        setNativeValue(brandEl, card.brand);
        coreElements.add(brandEl);
        filled.push('brand');
        await sleep(stepDelay);
      }
    }

    // 5. Bilingual Description (Опис УКР + Опис російською)
    if (settings.fill_description !== false) {
      await fillBilingualDescriptions(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', '✓ Заповнено опис товару', 'info');
      await sleep(stepDelay);
    }

    // 6. Ціна + Оптові ціни
    if (settings.fill_price !== false) {
      await fillPriceAndWholesale(card, coreElements, filled);
      showHud(card.title_uk || 'Товар', `✓ Ціна: ${card.price ?? '—'}`, 'info');
      await sleep(stepDelay);
    }

    // 7. Рубрика (Автопідбір + AI PICK_CATEGORY) -> waits 1200ms for Characteristics
    if (settings.fill_category !== false) {
      await fillCategoryOrRubric(card, marketplace, coreElements, filled);
    }

    // 8. ALL Dynamic Characteristics (AI FILL_CHARACTERISTICS + local fallback)
    if (settings.fill_specs !== false) {
      await fillDynamicCharacteristics(card, marketplace, coreElements, filled, false);
      await sleep(stepDelay);
    }

    // 9. Папка / Група товарів (select existing or create inline)
    if (card.folder_group) {
      await fillFolderGroup(card, coreElements, filled);
      await sleep(stepDelay);
    }

    // 10. Наявність (in_stock / on_order / out_of_stock)
    if (settings.fill_stock !== false) {
      fillAvailability(card, coreElements, filled);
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
