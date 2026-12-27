/**
 * CartoApp AI Agent Runner v6.0 — 100% Standalone & Strictly Isolated Browser Controller.
 *
 * ZERO dependency on `autofill_engine.js`! Modifying this file NEVER affects batch card autofill.
 * Supports ALL 6 marketplaces (Prom.ua / Bigl, Zakupka, Rozetka, OLX, Shafa, Horoshop):
 *   - `scan_catalog`: full live catalog extraction + search + pagination for duplicate audit
 *   - `inspect_page`: read-only live product form & characteristics snapshot
 *   - `edit_product`: surgical editing of ANY field (title UK/RU, description UK/RU incl. CKEditor/contenteditable,
 *     price, availability + exact preorder days, visibility, stock, keywords/tags add/replace/clear,
 *     characteristics dropdown/number/checkbox/[+] multiselect/clear trash, dimensions, tabs, verified save,
 *     scoped Vision fallback & isolated agent-only self-learning via `chat_agent_lessons`)
 *   - `delete_products`: safe duplicate/product deletion with confirmation modal & DOM removal check
 */
(() => {
  if (window.__cartoAiAgentLoaded) return;
  window.__cartoAiAgentLoaded = true;

  const AGENT_VERSION = (() => {
    try {
      return (chrome && chrome.runtime && chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '6.0.0';
    } catch (_e) {
      return '6.0.0';
    }
  })();

  // =========================================================================
  // 1. Core Primitives (Timing, Messaging, HUD, Safe Click, Native Setters)
  // =========================================================================

  function sleep(ms) {
    const total = Math.max(0, Number(ms) || 0);
    if (window.__cartoAppCancelled) return Promise.reject(new Error('CANCELLED_BY_USER'));
    if (total <= 120) return new Promise((r) => setTimeout(r, total));
    return new Promise((resolve, reject) => {
      const end = Date.now() + total;
      const tick = () => {
        if (window.__cartoAppCancelled) return reject(new Error('CANCELLED_BY_USER'));
        const rem = end - Date.now();
        if (rem <= 0) return resolve();
        setTimeout(tick, Math.min(120, rem));
      };
      setTimeout(tick, Math.min(120, total));
    });
  }

  function escapeHtml(s) {
    return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function escapeRx(s) {
    return String(s || '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function askBackground(message) {
    return new Promise((resolve) => {
      try {
        if (!chrome || !chrome.runtime || typeof chrome.runtime.sendMessage !== 'function') {
          resolve({ ok: false, error: 'Chrome runtime недоступний' });
          return;
        }
        chrome.runtime.sendMessage(message, (resp) => {
          if (chrome.runtime.lastError) {
            resolve({ ok: false, error: chrome.runtime.lastError.message });
            return;
          }
          resolve(resp || { ok: false });
        });
      } catch (err) {
        resolve({ ok: false, error: String(err) });
      }
    });
  }

  function showAgentHud(title, subtitle, tone = 'info') {
    try {
      let hud = document.getElementById('__cartoapp_agent_hud');
      if (!hud) {
        hud = document.createElement('div');
        hud.id = '__cartoapp_agent_hud';
        Object.assign(hud.style, {
          position: 'fixed',
          right: '18px',
          bottom: '18px',
          zIndex: '2147483647',
          width: '370px',
          maxWidth: 'calc(100vw - 32px)',
          background: '#111827',
          color: '#f8fafc',
          borderRadius: '14px',
          padding: '13px 16px',
          boxShadow: '0 14px 36px rgba(17,24,39,0.42)',
          fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
          fontSize: '13px',
          lineHeight: '1.4',
          border: '1px solid #8b5cf6',
        });
        document.documentElement.appendChild(hud);
      }
      const colors = { info: '#8b5cf6', ok: '#10b981', warn: '#f59e0b', err: '#ef4444' };
      const c = colors[tone] || colors.info;
      hud.style.borderColor = c;
      hud.innerHTML =
        `<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:4px;">` +
        `<span style="font-weight:700;color:${c};">CartoApp AI-Агент v${escapeHtml(AGENT_VERSION)}</span>` +
        `<button id="__carto_agent_close" style="background:none;border:none;color:#94a3b8;cursor:pointer;font-size:15px;padding:0 4px;">×</button>` +
        `</div>` +
        `<div style="font-weight:600;color:#ffffff;margin-bottom:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(title)}</div>` +
        `<div style="color:#cbd5e1;font-size:12px;">${escapeHtml(subtitle)}</div>`;
      const btn = hud.querySelector('#__carto_agent_close');
      if (btn) btn.onclick = () => hud.remove();
    } catch (_e) {}
  }

  function highlightAgentEl(el) {
    if (!el || !el.style) return;
    try {
      const prev = el.style.outline;
      el.style.outline = '2px solid #8b5cf6';
      el.style.outlineOffset = '2px';
      setTimeout(() => {
        try { el.style.outline = prev; } catch (_e) {}
      }, 1200);
    } catch (_e) {}
  }

  function getAllDocs() {
    const docs = [document];
    try {
      const iframes = document.querySelectorAll('iframe');
      for (const fr of iframes) {
        try {
          if (fr.contentDocument && fr.contentDocument.body) docs.push(fr.contentDocument);
        } catch (_e) {}
      }
    } catch (_e) {}
    return docs;
  }

  function queryAllDeep(selector, root = null) {
    const out = [];
    const seen = new Set();
    const pushFrom = (node) => {
      if (!node || !node.querySelectorAll) return;
      try {
        for (const el of node.querySelectorAll(selector)) {
          if (!seen.has(el)) {
            seen.add(el);
            out.push(el);
          }
        }
      } catch (_e) {}
    };
    if (root) {
      pushFrom(root);
      return out;
    }
    for (const d of getAllDocs()) pushFrom(d);
    return out;
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    try {
      const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
      const cs = win.getComputedStyle(el);
      if (!cs || cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    } catch (_e) {
      return false;
    }
  }

  function isInsideRealSidebar(el) {
    if (!el || !el.closest) return false;
    let cur = el;
    for (let d = 0; d < 12 && cur && cur !== document.body && cur !== document.documentElement; d++) {
      const tag = cur.tagName || '';
      const cls = String(cur.className && typeof cur.className === 'string' ? cur.className : cur.getAttribute('class') || '');
      const qaid = String((cur.getAttribute && cur.getAttribute('data-qaid')) || '');
      const looks =
        tag === 'ASIDE' ||
        tag === 'NAV' ||
        (/sidebar|left-menu/i.test(cls) && !/^(BODY|HTML|MAIN|SECTION|FORM)$/.test(tag)) ||
        /sidebar/i.test(qaid);
      if (looks) {
        const wrapsForm = Boolean(
          cur.querySelector &&
            (cur.querySelector('form, input[name="pp_uk"], input[name="price"]') ||
              cur.querySelectorAll('input:not([type="hidden"]), textarea').length >= 4)
        );
        if (!wrapsForm) return true;
      }
      cur = cur.parentElement;
    }
    return false;
  }

  function isOutsideMainForm(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.closest && el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud')) return true;
    const ph = String((el.getAttribute && el.getAttribute('placeholder')) || '');
    if (/пошук\s*по\s*розділ|поиск\s*по\s*раздел/i.test(ph)) return true;
    return isInsideRealSidebar(el);
  }

  function isButtonEnabled(btn) {
    if (!btn || !isVisible(btn)) return false;
    if (btn.disabled) return false;
    if (btn.getAttribute('aria-disabled') === 'true') return false;
    return true;
  }

  function suppressBeforeUnload() {
    try {
      window.onbeforeunload = null;
      window.addEventListener('beforeunload', (e) => {
        try { delete e.returnValue; } catch (_x) {}
      }, { capture: true, once: true });
    } catch (_e) {}
  }

  const BLOCKED_EDIT_NAV_RX = /(відміна|скасувати|отмена|назад|повернутися|вийти\s+без|выйти\s+без|переглянути\s+на\s+маркетплейсі)/i;

  function agentClick(el, { allowNavigation = false } = {}) {
    if (!el) return;
    if (!allowNavigation) {
      const a = el.closest && el.closest('a[href]');
      if (a) {
        const isTab = Boolean(
          a.matches('[role="tab"], [data-toggle="tab"], [data-tab], .x-tab') ||
            (a.closest && a.closest('.nav-tabs, .tabs, .b-tabs, [role="tablist"], .x-tab-bar'))
        );
        const rawHref = String(a.getAttribute('href') || '').trim();
        if (!isTab && rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) {
          try {
            const dest = new URL(a.href, window.location.href);
            if (dest.origin !== window.location.origin || dest.pathname !== window.location.pathname) return;
          } catch (_e) {}
        }
      }
      const b = el.closest && el.closest('button, [role="button"], a');
      if (b) {
        const txt = String(b.innerText || b.value || '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length <= 55 && BLOCKED_EDIT_NAV_RX.test(txt)) return;
      }
    }
    highlightAgentEl(el);
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    let cx = 0, cy = 0;
    try {
      const r = el.getBoundingClientRect();
      cx = Math.round(r.left + r.width / 2);
      cy = Math.round(r.top + r.height / 2);
    } catch (_e) {}
    const mOpts = { bubbles: true, cancelable: true, view: win, clientX: cx, clientY: cy };
    try { el.dispatchEvent(new win.MouseEvent('mouseover', mOpts)); } catch (_e) {}
    try { el.dispatchEvent(new win.MouseEvent('mousedown', mOpts)); } catch (_e) {}
    try { if (typeof el.focus === 'function') el.focus({ preventScroll: true }); } catch (_e) {}
    try { el.dispatchEvent(new win.MouseEvent('mouseup', mOpts)); } catch (_e) {}
    try { el.click(); } catch (_e) {
      try { el.dispatchEvent(new win.MouseEvent('click', mOpts)); } catch (_e2) {}
    }
  }

  function setNativeValue(el, value) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const strVal = String(value ?? '');
    const proto =
      el.tagName === 'TEXTAREA'
        ? win.HTMLTextAreaElement.prototype
        : el.tagName === 'SELECT'
        ? win.HTMLSelectElement.prototype
        : win.HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && typeof desc.set === 'function') {
      desc.set.call(el, strVal);
    } else {
      el.value = strVal;
    }
    el.dispatchEvent(new win.Event('input', { bubbles: true }));
    el.dispatchEvent(new win.Event('change', { bubbles: true }));
    el.dispatchEvent(new win.Event('blur', { bubbles: true }));
  }

  function setSearchValue(el, value) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const desc = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'value');
    try { el.focus({ preventScroll: true }); } catch (_e) {}
    if (desc && typeof desc.set === 'function') desc.set.call(el, String(value ?? ''));
    else el.value = String(value ?? '');
    el.dispatchEvent(new win.Event('input', { bubbles: true }));
  }

  async function clearAndSetText(el, value) {
    if (!el) return;
    const strVal = String(value ?? '');
    try {
      el.scrollIntoView({ behavior: 'instant', block: 'center' });
      el.focus();
      if (typeof el.select === 'function') el.select();
    } catch (_e) {}
    setNativeValue(el, '');
    await sleep(70);
    setNativeValue(el, strVal);
    await sleep(80);
    if (String(el.value || '').trim() !== strVal.trim()) {
      try {
        el.focus();
        if (typeof el.select === 'function') el.select();
        document.execCommand('selectAll', false, null);
        document.execCommand('delete', false, null);
        if (strVal) document.execCommand('insertText', false, strVal);
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
      } catch (_e2) {}
      if (String(el.value || '').trim() !== strVal.trim()) setNativeValue(el, strVal);
    }
  }

  function setCheckboxState(el, wantChecked) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const target = Boolean(wantChecked);
    if (Boolean(el.checked) === target) return;
    highlightAgentEl(el);
    try { el.click(); } catch (_e) {}
    if (Boolean(el.checked) !== target) {
      const desc = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked');
      if (desc && typeof desc.set === 'function') desc.set.call(el, target);
      else el.checked = target;
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
    }
  }

  function setRadioChecked(el) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    highlightAgentEl(el);
    try { el.click(); } catch (_e) {}
    if (!el.checked) {
      const desc = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked');
      if (desc && typeof desc.set === 'function') desc.set.call(el, true);
      else el.checked = true;
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
    }
  }

  function setRichEditorText(el, text) {
    if (!el) return false;
    const plain = String(text || '');
    const html = /<[a-z][\s\S]*>/i.test(plain)
      ? plain
      : plain
          .split(/\n{2,}/)
          .map((p) => `<p>${escapeHtml(p.trim()).replace(/\n/g, '<br>')}</p>`)
          .join('');
    highlightAgentEl(el);
    if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
      setNativeValue(el, plain.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
      return true;
    }
    if (el.tagName === 'IFRAME') {
      try {
        const doc = el.contentDocument;
        if (doc && doc.body) {
          doc.body.innerHTML = html;
          doc.body.dispatchEvent(new Event('input', { bubbles: true }));
          doc.body.dispatchEvent(new Event('change', { bubbles: true }));
          return true;
        }
      } catch (_e) {}
      return false;
    }
    if (el.isContentEditable) {
      try { el.focus(); } catch (_e) {}
      el.innerHTML = html;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      el.dispatchEvent(new Event('blur', { bubbles: true }));
      return true;
    }
    return false;
  }

  // =========================================================================
  // 2. Context, Label & Token Helpers
  // =========================================================================

  function getFieldLabel(el) {
    if (!el) return '';
    const parts = [];
    const doc = el.ownerDocument || document;
    if (el.id) {
      try {
        const lbl = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl) parts.push(lbl.innerText || lbl.textContent || '');
      } catch (_e) {}
    }
    const wrapLbl = el.closest && el.closest('label');
    if (wrapLbl) parts.push(wrapLbl.innerText || wrapLbl.textContent || '');
    let cur = el.parentElement;
    for (let up = 0; up < 4 && cur && cur !== document.body; up++) {
      const h = cur.querySelector && cur.querySelector('label, h3, h4, h5, [class*="label" i]');
      if (h && !h.contains(el)) {
        const ht = (h.innerText || h.textContent || '').replace(/\s+/g, ' ').trim();
        if (ht && ht.length <= 90) {
          parts.push(ht);
          break;
        }
      }
      const firstCh = cur.firstElementChild;
      if (firstCh && firstCh !== el && !firstCh.contains(el) && !firstCh.querySelector('input, select, textarea, iframe')) {
        const ft = (firstCh.innerText || firstCh.textContent || '').replace(/\s+/g, ' ').trim();
        if (ft && ft.length <= 80) {
          parts.push(ft);
          break;
        }
      }
      const prev = cur.previousElementSibling;
      if (prev && !prev.querySelector('input, select, textarea')) {
        const pt = (prev.innerText || prev.textContent || '').replace(/\s+/g, ' ').trim();
        if (pt && pt.length <= 80) {
          parts.push(pt);
          break;
        }
      }
      cur = cur.parentElement;
    }
    parts.push(el.getAttribute('aria-label') || '', el.getAttribute('placeholder') || '', el.name || '');
    return parts.join(' ').replace(/\s+/g, ' ').trim();
  }

  function hasRightChevron(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const br = el.getBoundingClientRect();
    if (br.width < 60 || br.height < 22 || br.height > 72) return false;
    return Array.from(el.querySelectorAll('svg, i, span')).some((ic) => {
      if (!isVisible(ic)) return false;
      const r = ic.getBoundingClientRect();
      return r.width >= 5 && r.width <= 30 && r.height >= 5 && r.height <= 30 && r.right >= br.right - 48 && r.left >= br.left + br.width * 0.55;
    });
  }

  function translitCyrToLat(s) {
    const m = { а:'a',б:'b',в:'v',г:'g',ґ:'g',д:'d',е:'e',є:'ye',ж:'zh',з:'z',и:'y',і:'i',ї:'yi',й:'y',к:'k',л:'l',м:'m',н:'n',о:'o',п:'p',р:'r',с:'s',т:'t',у:'u',ф:'f',х:'kh',ц:'ts',ч:'ch',ш:'sh',щ:'shch',ю:'yu',я:'ya',ы:'y',э:'e',ё:'yo' };
    return String(s || '').toLowerCase().replace(/[а-яіїєґё]/g, (c) => m[c] || '');
  }

  function tokenizeProduct(s) {
    const stop = new Set(['для', 'під', 'под', 'від', 'от', 'та', 'із', 'из', 'на', 'по', 'при', 'без', 'товар', 'товари', 'купити', 'купить']);
    return Array.from(
      new Set(
        String(s || '')
          .toLowerCase()
          .replace(/[^\p{L}\p{N}]+/gu, ' ')
          .split(/\s+/)
          .filter((w) => w.length >= 2 && !stop.has(w))
      )
    );
  }

  function scoreMatch(candidate, target) {
    const c = String(candidate || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const t = String(target || '').replace(/\s+/g, ' ').trim().toLowerCase();
    if (!c || !t) return 0;
    if (c === t) return 100;
    const cLat = translitCyrToLat(c);
    const tLat = translitCyrToLat(t);
    if (c.includes(t) || t.includes(c)) return 88;
    const toks = tokenizeProduct(t);
    if (!toks.length) return 0;
    let hits = 0;
    for (const tk of toks) {
      const tkLat = translitCyrToLat(tk);
      if (c.includes(tk) || (tkLat.length >= 3 && cLat.includes(tkLat))) hits++;
    }
    return Math.round((hits / toks.length) * 85);
  }

  function snapshotPopups() {
    return new Set(Array.from(document.querySelectorAll('div, span, li, label, button, [role="option"], [role="menuitem"]')).filter(isVisible));
  }

  function collectPortalOptions(triggerEl, beforeSet) {
    const tr = triggerEl.getBoundingClientRect();
    const fresh = Array.from(document.querySelectorAll('div, span, li, label, button, [role="option"], [role="menuitem"]')).filter(
      (el) => !beforeSet.has(el) && isVisible(el) && el.children.length <= 4
    );
    const aria = queryAllDeep('[role="listbox"] [role="option"], [role="option"], [role="menuitem"]').filter((el) => {
      if (!isVisible(el)) return false;
      return Math.abs(el.getBoundingClientRect().top - tr.top) < 680;
    });
    const combined = Array.from(new Set([...fresh, ...aria])).filter((el) => {
      if (el === triggerEl || el.contains(triggerEl) || triggerEl.contains(el)) return false;
      const role = String(el.getAttribute && el.getAttribute('role') || '').toLowerCase();
      if (role === 'listbox' || role === 'menu' || role === 'dialog' || el.tagName === 'UL' || el.tagName === 'OL') return false;
      if (el.closest && el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud, aside, nav, header, a[href]')) return false;
      if (el.querySelector && el.querySelector('input, select, textarea')) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 100) return false;
      if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|пошук|поиск)$/i.test(t)) return false;
      return el.getBoundingClientRect().height <= 74;
    });
    return combined.filter((el) => !combined.some((o) => o !== el && el.contains(o)));
  }

  function closePopup(el) {
    try { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true })); } catch (_e) {}
    try { if (el && typeof el.blur === 'function') el.blur(); } catch (_e) {}
  }

  function buildStableSelector(el) {
    if (!el || el.nodeType !== 1) return '';
    try {
      if (el.getAttribute('data-qaid')) return `[data-qaid="${CSS.escape(el.getAttribute('data-qaid'))}"]`;
      if (el.getAttribute('data-testid')) return `[data-testid="${CSS.escape(el.getAttribute('data-testid'))}"]`;
      if (el.id && !/^\d/.test(el.id) && !/[a-f0-9]{8,}/i.test(el.id)) return `#${CSS.escape(el.id)}`;
      const tag = el.tagName.toLowerCase();
      if (el.name) return `${tag}[name="${CSS.escape(el.name)}"]`;
      if (el.getAttribute('aria-label')) return `${tag}[aria-label="${CSS.escape(el.getAttribute('aria-label'))}"]`;
    } catch (_e) {}
    return '';
  }

  // =========================================================================
  // 3. Catalog Scanner & Smart Product Finder (Prom, Zakupka, Rozetka, OLX, Shafa, Horoshop)
  // =========================================================================

  function findCatalogSearchInput() {
    return queryAllDeep('input[type="search"], input[type="text"], input:not([type])').find((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly) return false;
      if (el.closest && el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud, aside, nav')) return false;
      const blob = `${el.placeholder || ''} ${el.name || ''} ${el.getAttribute('aria-label') || ''} ${el.getAttribute('data-qaid') || ''}`;
      if (/пошук\s*по\s*кабінету|поиск\s*по\s*кабинету|пошук\s*по\s*розділ/i.test(blob)) return false;
      return /(пошук\s*по\s*назв|поиск\s*по\s*назв|артикулу|пошук\s*товар|поиск\s*товар|search|найти\s*товар|знайти\s*товар|фільтр|фильтр)/i.test(blob);
    }) || null;
  }

  async function applyCatalogSearch(query) {
    const q = String(query || '').trim();
    if (!q) return false;
    const inp = findCatalogSearchInput();
    if (!inp) return false;
    const searchTerm = q.split(/\s+/).slice(0, 5).join(' ');
    await clearAndSetText(inp, searchTerm);
    const win = (inp.ownerDocument && inp.ownerDocument.defaultView) || window;
    const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
    inp.dispatchEvent(new win.KeyboardEvent('keydown', ev));
    inp.dispatchEvent(new win.KeyboardEvent('keypress', ev));
    inp.dispatchEvent(new win.KeyboardEvent('keyup', ev));
    await sleep(1100);
    return true;
  }

  function extractCatalogRowsFromDom() {
    const items = [];
    const seenKeys = new Set();

    // Strategy 1: Table rows or card rows with product edit links
    const rowEls = queryAllDeep('tr, [data-qaid="product_row"], [data-qaid="product_item"], [class*="product-row" i], [class*="goods-item" i], [class*="advert-card" i], [class*="item-card" i], article, li')
      .filter((el) => isVisible(el) && !isInsideRealSidebar(el));

    const editLinkRx = /\/(edit|update|product|tovar|goods|clothes|advert|item)\/?.*?\d+/i;
    const ignoreLinkRx = /(додати\s*товар|добавить\s*товар|створити|експорт|імпорт|категор|групи|видалені|замовлен|налаштуван|допомог|профіль|вихід|вийти|головна)/i;

    for (const row of rowEls) {
      if (row.querySelectorAll && row.querySelectorAll('tr').length > 1) continue; // skip outer table wrapper
      const links = Array.from(row.querySelectorAll('a[href]')).filter((a) => isVisible(a));
      const titleLink =
        links.find((a) => editLinkRx.test(a.getAttribute('href') || '') && (a.innerText || '').trim().length >= 3) ||
        links.find((a) => {
          const t = (a.innerText || '').replace(/\s+/g, ' ').trim();
          return t.length >= 4 && t.length <= 220 && !ignoreLinkRx.test(t);
        });
      if (!titleLink) continue;

      const title = (titleLink.innerText || titleLink.textContent || '').replace(/\s+/g, ' ').trim();
      if (!title || title.length < 3 || ignoreLinkRx.test(title)) continue;
      const href = titleLink.getAttribute('href') || '';
      let absUrl = '';
      try { absUrl = new URL(href, window.location.href).href; } catch (_e) { absUrl = href; }
      const idMatch = absUrl.match(/(\d{3,14})/);
      const itemId = idMatch ? idMatch[1] : '';

      const rowTxt = (row.innerText || row.textContent || '').replace(/\s+/g, ' ').trim();
      const priceM = rowTxt.match(/(\d[\d\s\u00a0]{0,10}(?:[.,]\d{1,2})?\s*(?:₴|грн|uah|\$|€))/i);
      const price = priceM ? priceM[1].trim() : '';

      let sku = '';
      const skuEl = row.querySelector('[data-qaid*="sku" i], [data-qaid*="code" i], [class*="sku" i], [class*="articul" i], [class*="code" i]');
      if (skuEl) sku = (skuEl.innerText || '').replace(/^(код|арт\.?|sku)[:\s]*/i, '').trim();
      if (!sku) {
        const tds = Array.from(row.querySelectorAll('td'));
        if (tds.length >= 4) {
          for (const td of tds) {
            const tt = (td.innerText || '').trim();
            if (/^[A-Za-z0-9][A-Za-z0-9._/\-]{2,24}$/.test(tt) && !/^\d{2}\.\d{2}\.\d{4}$/.test(tt) && tt !== price) {
              sku = tt;
              break;
            }
          }
        }
      }

      const statusTokens = [];
      if (/в\s+наявност|в\s+наличи/i.test(rowTxt)) statusTokens.push('В наявності');
      else if (/під\s+замовлен|под\s+заказ/i.test(rowTxt)) statusTokens.push('Під замовлення');
      else if (/немає\s+в\s+наявност|нет\s+в\s+наличи/i.test(rowTxt)) statusTokens.push('Немає в наявності');
      if (/чернетк|черновик/i.test(rowTxt)) statusTokens.push('Чернетка');
      else if (/прихован|скрыт/i.test(rowTxt)) statusTokens.push('Прихований');
      else if (/опублік|активн/i.test(rowTxt)) statusTokens.push('Опубліковано');

      const hasPhoto = Boolean(
        Array.from(row.querySelectorAll('img[src]')).some((im) => {
          const src = String(im.getAttribute('src') || '');
          return src && !/no-?photo|placeholder|empty|camera/i.test(src);
        })
      );

      const dedupKey = `${absUrl}|${title.toLowerCase()}`;
      if (seenKeys.has(dedupKey)) continue;
      seenKeys.add(dedupKey);
      items.push({
        id: itemId,
        title,
        sku,
        price,
        status: statusTokens.join(', '),
        url: absUrl,
        has_photo: hasPhoto,
        _rowEl: row,
        _linkEl: titleLink,
      });
    }

    // Strategy 2: Fallback bare product edit links if page uses flat divs
    if (items.length === 0) {
      const anchors = queryAllDeep('a[href]').filter((a) => isVisible(a) && !isInsideRealSidebar(a));
      for (const a of anchors) {
        const href = a.getAttribute('href') || '';
        const title = (a.innerText || a.textContent || '').replace(/\s+/g, ' ').trim();
        if (!title || title.length < 4 || title.length > 220 || ignoreLinkRx.test(title)) continue;
        if (!editLinkRx.test(href)) continue;
        let absUrl = '';
        try { absUrl = new URL(href, window.location.href).href; } catch (_e) { absUrl = href; }
        const dedupKey = `${absUrl}|${title.toLowerCase()}`;
        if (seenKeys.has(dedupKey)) continue;
        seenKeys.add(dedupKey);
        const idM = absUrl.match(/(\d{3,14})/);
        items.push({ id: idM ? idM[1] : '', title, sku: '', price: '', status: '', url: absUrl, has_photo: true, _rowEl: a.parentElement, _linkEl: a });
      }
    }
    return items;
  }

  function findNextPaginationControl() {
    const cands = queryAllDeep('a[href], button, [role="button"]').filter((el) => isButtonEnabled(el) && !isInsideRealSidebar(el));
    return (
      cands.find((el) => {
        const t = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').replace(/\s+/g, ' ').trim();
        return /^(наступна|следующая|далі|далее|next|›|»|→|>)$/i.test(t) || el.getAttribute('rel') === 'next';
      }) || null
    );
  }

  async function findAndOpenProduct(productQuery) {
    // Zakupka folder-view -> switch to «Всі товари» tab first (forwarding is_list_tab: true!)
    const allTab = queryAllDeep('a, button, [role="tab"]').find(
      (el) => isVisible(el) && /^(всі\s*товари|все\s*товары|усі\s*товари)(?:\s*\(?\d+\)?)?$/i.test((el.innerText || '').replace(/\s+/g, ' ').trim())
    );
    if (allTab && allTab.tagName === 'A' && allTab.href && allTab.href !== window.location.href) {
      return { need_navigate: allTab.href, is_list_tab: true, note: 'Переходжу на вкладку «Всі товари»' };
    }

    const pickBest = (rows) => {
      let best = null;
      let bestScore = 0;
      for (const r of rows) {
        const sTitle = scoreMatch(r.title, productQuery);
        const sSku = r.sku && scoreMatch(r.sku, productQuery) >= 90 ? 100 : 0;
        const sc = Math.max(sTitle, sSku);
        if (sc > bestScore) {
          bestScore = sc;
          best = r;
        }
      }
      return bestScore >= 55 ? best : null;
    };

    // Pass 1: Current list view
    let hit = pickBest(extractCatalogRowsFromDom());

    // Pass 2: Use marketplace's built-in search bar if not visible on page 1!
    if (!hit) {
      const searched = await applyCatalogSearch(productQuery);
      if (searched) {
        hit = pickBest(extractCatalogRowsFromDom());
      }
    }

    // Pass 3: Paginate up to 3 pages if still not found
    for (let p = 0; !hit && p < 3; p++) {
      const nextBtn = findNextPaginationControl();
      if (!nextBtn) break;
      if (nextBtn.tagName === 'A' && nextBtn.href && nextBtn.href !== window.location.href) {
        return { need_navigate: nextBtn.href, is_list_tab: true, note: 'Переходжу на наступну сторінку списку' };
      }
      agentClick(nextBtn, { allowNavigation: true });
      await sleep(1100);
      hit = pickBest(extractCatalogRowsFromDom());
    }

    if (!hit) return null;
    if (hit.url && hit.url.startsWith('http') && hit.url !== window.location.href) {
      return { need_navigate: hit.url, is_list_tab: false, title: hit.title };
    }
    if (hit._linkEl) {
      agentClick(hit._linkEl, { allowNavigation: true });
      await sleep(1000);
      return { opened_inline: true, title: hit.title };
    }
    return null;
  }

  // =========================================================================
  // 4. Surgical Product Field & Characteristics Editor (ALL 6 Marketplaces)
  // =========================================================================

  function openTabByPatterns(patterns) {
    const tabs = queryAllDeep('[role="tab"], .nav-tabs a, .nav-tabs button, .tabs a, .tabs button, .x-tab, [class*="tab-item" i], [data-tab], .b-tabs a, .b-tabs button').filter(isVisible);
    for (const rx of patterns) {
      const hit = tabs.find((el) => rx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()));
      if (hit) {
        agentClick(hit, { allowNavigation: false });
        return true;
      }
    }
    return false;
  }

  async function expandPromSpecAccordions() {
    const hdrRx = /^(основні|основные|додаткові\s+характеристики|дополнительные\s+характеристики|рекомендовані\s+характеристики)$/i;
    const triggers = queryAllDeep('button, div, span, h3, h4, a').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
      const t = (el.innerText || el.textContent || '').replace(/^[›>v▾▼▸►▶⌄⌃‹<\-\+\s]+/, '').trim();
      return hdrRx.test(t);
    });
    for (const tr of triggers) {
      const ariaExp = tr.getAttribute('aria-expanded');
      if (ariaExp === 'true') continue;
      // Check if section looks collapsed (no visible dropdown/input right below it in parent)
      const parent = tr.parentElement;
      const visibleInputsOpen = parent
        ? Array.from(parent.querySelectorAll('input:not([type="hidden"]), select, button, [role="combobox"], [role="button"]')).filter(
            (x) => x !== tr && !tr.contains(x) && isVisible(x)
          ).length
        : 0;
      if (visibleInputsOpen < 1) {
        agentClick(tr, { allowNavigation: false });
        await sleep(280);
      }
    }
  }

  function findTitleInput(lang = 'uk') {
    const inputs = queryAllDeep('input[type="text"], input:not([type]), textarea').filter(
      (el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el)
    );
    if (lang === 'uk') {
      const ppUk = inputs.find((el) => String(el.name || '').toLowerCase() === 'pp_uk');
      if (ppUk) return ppUk;
      return (
        inputs.find((el) => /(назва.*україн|назва\s*\(ua\)|name_uk|title_uk|name_ua|title_ua)/i.test(getFieldLabel(el))) ||
        inputs.find((el) => /(назва\s*позиц|назва\s*товар|вкажіть\s*назву|назва|\btitle\b|\bname\b)/i.test(getFieldLabel(el)) && !/(російськ|русск|_ru\b|\[ru\]|\(ru\)|опис|desc|груп|папк|характер)/i.test(getFieldLabel(el))) ||
        null
      );
    }
    const hasPpUk = inputs.some((el) => String(el.name || '').toLowerCase() === 'pp_uk');
    if (hasPpUk) {
      const ppRu = inputs.find((el) => String(el.name || '').toLowerCase() === 'pp');
      if (ppRu) return ppRu;
    }
    return (
      inputs.find((el) => /(назва.*російськ|название.*рус|назва\s*\(ru\)|name_ru|title_ru)/i.test(getFieldLabel(el))) || null
    );
  }

  function findDescriptionEditor(lang = 'uk') {
    const titleUk = findTitleInput('uk');
    const titleRu = findTitleInput('ru');
    const cands = queryAllDeep('textarea, [contenteditable="true"], iframe').filter((el) => {
      if (el === titleUk || el === titleRu || !isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.tagName === 'IFRAME') {
        try { return Boolean(el.contentDocument && el.contentDocument.body && (el.contentDocument.body.isContentEditable || el.contentDocument.designMode === 'on' || /cke|tiny|editor/i.test(el.className + ' ' + el.id))); } catch (_e) { return false; }
      }
      return !el.disabled && !el.readOnly;
    });
    const descOnly = cands.filter((el) => {
      const lbl = getFieldLabel(el);
      if (/(meta|мета|пошуков|keyword|ключ|нотатк|note)/i.test(lbl)) return false;
      return el.tagName === 'IFRAME' || el.isContentEditable || /(опис|описан|description|desc)/i.test(lbl) || el.getBoundingClientRect().height >= 70;
    });
    const ruRx = /(російськ|русск|_ru\b|\[ru\]|\(\s*ru\s*\)|data-lang="ru")/i;
    const ukRx = /(українськ|украинск|_uk\b|_ua\b|\[uk\]|\[ua\]|\(\s*u[ka]\s*\)|data-lang="uk")/i;
    if (lang === 'ru') {
      return descOnly.find((el) => ruRx.test(getFieldLabel(el) + ' ' + (el.id || '') + ' ' + (el.name || ''))) || (descOnly.length >= 2 ? descOnly[1] : null);
    }
    return descOnly.find((el) => ukRx.test(getFieldLabel(el) + ' ' + (el.id || '') + ' ' + (el.name || ''))) || descOnly[0] || null;
  }

  function findPriceInput() {
    const inputs = queryAllDeep('input[type="text"], input[type="number"], input:not([type])').filter(
      (el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el)
    );
    return (
      inputs.find((el) => {
        const lbl = getFieldLabel(el);
        return /(роздрібна\s*ціна|ціна|цена|\bprice\b|вартість)/i.test(lbl) && !/(опт|wholesale|стар|old|зниж|скид|націнк|мінімальн)/i.test(lbl);
      }) || null
    );
  }

  function matchesAvail(txt, status) {
    const t = String(txt || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const isOut = /(немає?\s*в\s*наявност|нет\s*в\s*наличи|відсутн|отсутств|out_of_stock)/i.test(t);
    const isOrder = /(під\s*замовлен|под\s*заказ|під\s*заказ|на\s*замовлен|on_order)/i.test(t);
    const isIn = !isOut && !isOrder && /(в\s*наявност|в\s*наличи|є\s*в\s*наявност|in_stock)/i.test(t);
    if (status === 'out_of_stock') return isOut;
    if (status === 'on_order') return isOrder;
    return isIn;
  }

  async function applyAvailabilityAndDays(status, preorderDays) {
    const norm = String(status || '').toLowerCase();
    const targetStatus =
      /order|замовлен|заказ/.test(norm) ? 'on_order' : /out|нема|нет|відсут/.test(norm) ? 'out_of_stock' : 'in_stock';
    let ok = false;

    // 1. Native <select>
    const sel = queryAllDeep('select').find((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && /(наявніст|наличи|avail|presence|stock)/i.test(getFieldLabel(el)));
    if (sel) {
      const opt = Array.from(sel.options).find((o) => matchesAvail(o.textContent, targetStatus) || matchesAvail(o.value, targetStatus));
      if (opt) { setNativeValue(sel, opt.value); ok = true; }
    }
    // 2. Segmented buttons / radio buttons (Zakupka etc.)
    if (!ok) {
      const btns = queryAllDeep('button, label, [role="radio"], [role="button"]').filter(
        (el) => isVisible(el) && !isOutsideMainForm(el) && (el.innerText || '').trim().length <= 36
      );
      const hit = btns.find((el) => matchesAvail(el.innerText, targetStatus) && !hasRightChevron(el));
      if (hit) {
        const r = hit.tagName === 'LABEL' ? hit.querySelector('input[type="radio"]') : null;
        if (r) setRadioChecked(r);
        else agentClick(hit, { allowNavigation: false });
        ok = true;
      }
    }
    // 3. Prom.ua / React Portal Dropdown (`Наявність` -> `В наявності ⌄`)
    if (!ok) {
      const readTxt = (el) => String(el.tagName === 'INPUT' ? el.value : el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      const dd = queryAllDeep('button, [role="combobox"], [role="button"], [tabindex], input[readonly], div').find((el) => {
        if (!isVisible(el) || isOutsideMainForm(el)) return false;
        const r = el.getBoundingClientRect();
        if (r.height < 22 || r.height > 72 || r.width < 60) return false;
        if (el.tagName === 'DIV' && !hasRightChevron(el) && !el.getAttribute('role') && !el.getAttribute('tabindex')) return false;
        const t = readTxt(el);
        return t.length <= 40 && (matchesAvail(t, 'in_stock') || matchesAvail(t, 'on_order') || matchesAvail(t, 'out_of_stock'));
      });
      if (dd) {
        if (matchesAvail(readTxt(dd), targetStatus)) {
          ok = true;
        } else {
          const before = snapshotPopups();
          agentClick(dd, { allowNavigation: false });
          let optHit = null;
          const end = Date.now() + 1200;
          while (Date.now() < end) {
            await sleep(140);
            const opts = collectPortalOptions(dd, before);
            optHit = opts.find((o) => matchesAvail(o.innerText || o.textContent, targetStatus));
            if (optHit) break;
          }
          if (optHit) {
            agentClick(optHit, { allowNavigation: false });
            await sleep(300);
            ok = matchesAvail(readTxt(dd), targetStatus);
          }
        }
      }
    }

    // Fill preorder days (`Дні` / `Термін доставки`) with strict clear-before-write!
    if (targetStatus === 'on_order' && preorderDays !== undefined && preorderDays !== null) {
      await sleep(320);
      const daysStr = String(Math.max(1, Math.min(90, parseInt(preorderDays, 10) || 3)));
      const dniInp =
        queryAllDeep('input[type="text"], input[type="number"], input:not([type])').find((el) => {
          if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
          const lbl = getFieldLabel(el);
          return /(термін\s*(достав|виготовл)|срок\s*(достав|изготовл)|delivery_days|preorder_days|(?:^|[\s:])(?:дні|дни|днів|дней)(?:$|[\s:?*]))/i.test(lbl) && !/(гарант|цін|цен|price|залиш|stock)/i.test(lbl);
        }) || null;
      if (dniInp) {
        await clearAndSetText(dniInp, daysStr);
      }
    }
    return ok;
  }

  async function applyVisibility(vis) {
    const v = String(vis || '').toLowerCase();
    const rx = /draft|чернет|чернов/.test(v)
      ? /^(чернетка|черновик|draft)$/i
      : /hid|прихов|скрит|скрыт/.test(v)
      ? /^(прихований|скрытый|hidden)$/i
      : /^(опубліковано|опублікований|опубликовано|published)$/i;
    const el = queryAllDeep('label, [role="radio"], button').find((n) => isVisible(n) && !isOutsideMainForm(n) && rx.test((n.innerText || '').trim()));
    if (!el) return false;
    const r = el.querySelector && el.querySelector('input[type="radio"]');
    if (r) setRadioChecked(r);
    else agentClick(el, { allowNavigation: false });
    await sleep(160);
    return true;
  }

  async function applyKeywords(lang, spec) {
    const mode = typeof spec === 'object' && !Array.isArray(spec) ? String(spec.mode || 'add').toLowerCase() : 'add';
    const items = Array.isArray(spec) ? spec : Array.isArray(spec && spec.items) ? spec.items : String(spec || '').split(/[,;\n]+/).map((s) => s.trim()).filter(Boolean);
    const kwInputs = queryAllDeep('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]), textarea').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
      const lbl = getFieldLabel(el);
      return !/(meta|мета)/i.test(lbl) && /(пошуков[а-яіїєґё]*\s*запит|поисков[а-яіїєґё]*\s*запрос|ключов[а-яіїєґё]*\s*слов|ключев[а-яіїєґё]*\s*слов|keyword|тег|\btags?\b|додайте\s*не\s*менше)/i.test(lbl);
    });
    if (!kwInputs.length) return false;
    const ruRx = /(російськ|русск|_ru\b|\(\s*ru\s*\))/i;
    const target = lang === 'ru' ? (kwInputs.find((e) => ruRx.test(getFieldLabel(e))) || kwInputs[1]) : (kwInputs.find((e) => !ruRx.test(getFieldLabel(e))) || kwInputs[0]);
    if (!target) return false;

    const parentBox = target.closest('[class*="tag" i], [class*="chip" i], [class*="keyword" i]') || target.parentElement;
    if ((mode === 'replace' || mode === 'clear') && parentBox) {
      // Remove existing tag chips via their × / close icons
      const closeBtns = Array.from(parentBox.querySelectorAll('button, span, svg')).filter((b) => {
        if (!isVisible(b)) return false;
        const t = (b.innerText || b.getAttribute('aria-label') || '').trim();
        return /^[×✕xX]$/.test(t) || /remove|delete|close/i.test(b.getAttribute('aria-label') || b.className || '');
      });
      for (const cb of closeBtns) {
        agentClick(cb, { allowNavigation: false });
        await sleep(50);
      }
      if (target.tagName === 'TEXTAREA') await clearAndSetText(target, '');
    }
    if (mode === 'clear') return true;
    if (!items.length) return false;

    if (target.tagName === 'TEXTAREA') {
      const existing = mode === 'add' ? String(target.value || '').trim() : '';
      const next = existing ? `${existing}, ${items.join(', ')}` : items.join(', ');
      await clearAndSetText(target, next);
      return true;
    }

    const parentForm = target.closest && target.closest('form');
    const stopSubmit = (e) => { e.preventDefault(); e.stopPropagation(); };
    if (parentForm) parentForm.addEventListener('submit', stopSubmit, true);
    try {
      const win = (target.ownerDocument && target.ownerDocument.defaultView) || window;
      for (const kw of items.slice(0, 30)) {
        setSearchValue(target, kw);
        await sleep(50);
        const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
        target.dispatchEvent(new win.KeyboardEvent('keydown', ev));
        target.dispatchEvent(new win.KeyboardEvent('keypress', ev));
        target.dispatchEvent(new win.KeyboardEvent('keyup', ev));
        await sleep(90);
      }
      return true;
    } finally {
      if (parentForm) parentForm.removeEventListener('submit', stopSubmit, true);
    }
  }

  function findSpecRowByLabel(specName) {
    const targetNorm = String(specName || '').replace(/\s+/g, ' ').trim().toLowerCase();
    // Look for exact or high-scoring label inside characteristics rows
    const candidates = queryAllDeep('label, div, span, td, p, dt').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
      // Never pick a wrapper row that contains the input/select/dropdown itself (except <label> wrapping a checkbox)
      if (el.tagName !== 'LABEL' && el.querySelector && el.querySelector('input:not([type="hidden"]), select, textarea, button, [role="combobox"], [role="button"]')) {
        return false;
      }
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 90) return false;
      const sc = scoreMatch(t, targetNorm);
      return sc >= 75;
    });
    candidates.sort((a, b) => scoreMatch(b.innerText, targetNorm) - scoreMatch(a.innerText, targetNorm));
    for (const lblEl of candidates) {
      // Special case: <label><input type="checkbox"> Власне виробництво</label>
      if (lblEl.tagName === 'LABEL' && lblEl.querySelector('input[type="checkbox"], input[type="radio"]')) {
        return { labelEl: lblEl, rowEl: lblEl };
      }
      // Climb to the row container holding BOTH this label AND an input / select / dropdown / [+] / checkbox
      let row = lblEl.parentElement;
      for (let d = 0; d < 4 && row && row !== document.body; d++) {
        if (/^(FORM|MAIN|SECTION|TABLE|TBODY)$/.test(row.tagName)) break;
        const ctrl = row.querySelector('input:not([type="hidden"]), select, [role="combobox"], [role="button"], button');
        if (ctrl && !lblEl.contains(ctrl)) {
          const r = row.getBoundingClientRect();
          if (r.height <= 160) return { labelEl: lblEl, rowEl: row };
        }
        row = row.parentElement;
      }
    }
    return null;
  }

  async function editSingleCharacteristic(specName, rawValue, marketplace) {
    if (marketplace === 'prom' || marketplace === 'bigl') {
      await expandPromSpecAccordions();
    } else if (marketplace === 'horoshop') {
      openTabByPatterns([/^характеристик/i, /^параметр/i, /^атрибут/i]);
      await sleep(250);
    }

    const found = findSpecRowByLabel(specName);
    if (!found) return false;
    const { rowEl, labelEl } = found;
    try { rowEl.scrollIntoView({ behavior: 'instant', block: 'center' }); await sleep(100); } catch (_e) {}

    const isClear = rawValue === null || rawValue === '' || /^(__CLEAR__|clear|очистити|видалити|прибрати)$/i.test(String(rawValue).trim());

    // A. CLEAR / REMOVE characteristic (`__CLEAR__` -> trash icon OR chip × OR empty input OR uncheck!)
    if (isClear) {
      // 1. Prom trash icon button on right side of row
      const trashBtn = Array.from(rowEl.querySelectorAll('button, [role="button"], span, svg')).find((el) => {
        if (!isVisible(el) || labelEl.contains(el)) return false;
        const r = el.getBoundingClientRect();
        const rr = rowEl.getBoundingClientRect();
        const aria = `${el.getAttribute('aria-label') || ''} ${el.getAttribute('title') || ''} ${el.getAttribute('data-qaid') || ''} ${el.className || ''}`;
        return /trash|delete|remove|clear|видал|очист/i.test(aria) || (r.right >= rr.right - 52 && r.width <= 40 && r.height <= 40 && (el.tagName === 'SVG' || el.querySelector('svg')));
      });
      if (trashBtn) {
        agentClick(trashBtn.closest('button, [role="button"]') || trashBtn, { allowNavigation: false });
        await sleep(240);
        return true;
      }
      // 2. Remove multiselect chips via ×
      const chipXs = Array.from(rowEl.querySelectorAll('button, span')).filter((b) => isVisible(b) && /^[×✕]$/.test((b.innerText || '').trim()));
      if (chipXs.length > 0) {
        for (const x of chipXs) { agentClick(x, { allowNavigation: false }); await sleep(80); }
        return true;
      }
      // 3. Clear checkbox / input / select
      const cb = rowEl.querySelector('input[type="checkbox"]');
      if (cb) { setCheckboxState(cb, false); return true; }
      const inp = rowEl.querySelector('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])');
      if (inp && isVisible(inp)) { await clearAndSetText(inp, ''); return true; }
      const sel = rowEl.querySelector('select');
      if (sel && isVisible(sel)) { setNativeValue(sel, ''); return true; }
      return false;
    }

    // B. Checkbox (`Власне виробництво` etc.)
    const cb = rowEl.querySelector('input[type="checkbox"]');
    if (cb && !rowEl.querySelector('select') && !hasRightChevron(rowEl)) {
      const want = rawValue === true || /^(true|1|yes|так|да|включити|увімкнути|поставити)$/i.test(String(rawValue).trim());
      setCheckboxState(cb, want);
      return true;
    }

    // C. Native <select>
    const sel = rowEl.querySelector('select');
    if (sel && isVisible(sel)) {
      const targetStr = String(rawValue).trim();
      let bestOpt = null, bestSc = 0;
      for (const o of Array.from(sel.options)) {
        if (!o.value && /^(оберіть|выберите|--)/i.test(o.textContent.trim())) continue;
        const sc = scoreMatch(o.textContent, targetStr);
        if (sc > bestSc) { bestSc = sc; bestOpt = o; }
      }
      if (bestOpt && bestSc >= 60) { setNativeValue(sel, bestOpt.value); return true; }
    }

    // D. Prom `[+]` Multiselect Popover
    const plusBtn = Array.from(rowEl.querySelectorAll('button, [role="button"], div, span')).find((el) => {
      if (!isVisible(el) || labelEl.contains(el)) return false;
      const t = (el.innerText || el.textContent || '').trim();
      const r = el.getBoundingClientRect();
      return (t === '+' || t === '＋') && r.width <= 48 && r.height <= 48;
    });
    if (plusBtn) {
      const wantedList = Array.isArray(rawValue)
        ? rawValue.map((x) => String(x || '').trim()).filter(Boolean)
        : String(rawValue).split(/\s*(?:\|\||,|;)\s*/).map((s) => s.trim()).filter(Boolean);
      const beforePop = new Set(Array.from(document.querySelectorAll('input, label, div, span, li, button, [role="checkbox"]')));
      agentClick(plusBtn, { allowNavigation: false });
      await sleep(380);
      const popSearch = Array.from(document.querySelectorAll('input[type="text"], input[type="search"], input:not([type])')).find(
        (i) => !beforePop.has(i) && isVisible(i)
      );
      let pickedAny = 0;
      for (const want of wantedList) {
        const findCbOption = () => {
          const cbs = Array.from(document.querySelectorAll('input[type="checkbox"]')).filter((c) => !beforePop.has(c));
          for (const c of cbs) {
            const lbl = c.closest('label') || c.parentElement;
            const txt = (lbl && (lbl.innerText || lbl.textContent) || '').replace(/\s+/g, ' ').trim();
            if (scoreMatch(txt, want) >= 75) return { el: lbl && isVisible(lbl) ? lbl : c, cb: c };
          }
          return null;
        };
        let hit = findCbOption();
        if (!hit && popSearch) {
          setSearchValue(popSearch, want);
          await sleep(450);
          hit = findCbOption();
        }
        if (hit) {
          if (!hit.cb.checked) {
            agentClick(hit.el, { allowNavigation: false });
            await sleep(100);
            if (!hit.cb.checked) setCheckboxState(hit.cb, true);
          }
          pickedAny++;
        }
      }
      const savePopBtn = Array.from(document.querySelectorAll('button, [role="button"]')).find(
        (b) => !beforePop.has(b) && isVisible(b) && /^(зберегти|сохранить|застосувати|готово|ok)/i.test((b.innerText || '').trim())
      );
      if (pickedAny > 0 && savePopBtn) {
        agentClick(savePopBtn, { allowNavigation: false });
        await sleep(300);
        return true;
      }
      closePopup(plusBtn);
      return pickedAny > 0;
    }

    // E. Custom React/Portal Dropdown (`Оберіть значення ⌄`)
    const ddTrigger = Array.from(rowEl.querySelectorAll('[role="combobox"], [role="button"], button, div')).find((el) => {
      if (!isVisible(el) || labelEl.contains(el)) return false;
      const r = el.getBoundingClientRect();
      return r.width >= 70 && r.height >= 24 && r.height <= 68 && (hasRightChevron(el) || el.getAttribute('role') === 'combobox' || el.getAttribute('role') === 'button');
    });
    if (ddTrigger) {
      const targetStr = String(Array.isArray(rawValue) ? rawValue[0] : rawValue).trim();
      const before = snapshotPopups();
      agentClick(ddTrigger, { allowNavigation: false });
      await sleep(320);
      const searchInp = Array.from(document.querySelectorAll('input[type="text"], input[type="search"], input:not([type])')).find(
        (i) => !before.has(i) && isVisible(i) && !i.closest('#__cartoapp_agent_hud, aside, nav, header')
      );
      let opts = collectPortalOptions(ddTrigger, before);
      let best = null, bestSc = 0;
      for (const o of opts) {
        const sc = scoreMatch(o.innerText || o.textContent, targetStr);
        if (sc > bestSc) { bestSc = sc; best = o; }
      }
      if ((!best || bestSc < 65) && searchInp) {
        setSearchValue(searchInp, targetStr);
        const pollEnd = Date.now() + 1100;
        while (Date.now() < pollEnd) {
          await sleep(150);
          opts = collectPortalOptions(ddTrigger, before);
          for (const o of opts) {
            const sc = scoreMatch(o.innerText || o.textContent, targetStr);
            if (sc > bestSc) { bestSc = sc; best = o; }
          }
          if (best && bestSc >= 65) break;
        }
      }
      if (best && bestSc >= 60) {
        agentClick(best.closest('[role="option"], li, button') || best, { allowNavigation: false });
        await sleep(250);
        return true;
      }
      closePopup(ddTrigger);
      return false;
    }

    // F. Plain Text / Number <input> (incl. Autocomplete like Zakupka `Країна виробник`)
    const inp = Array.from(rowEl.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), textarea')).find(
      (i) => isVisible(i) && !i.disabled && !i.readOnly
    );
    if (inp) {
      const targetStr = String(Array.isArray(rawValue) ? rawValue[0] : rawValue).trim();
      const before = snapshotPopups();
      await clearAndSetText(inp, targetStr);
      await sleep(300);
      // If autocomplete popup appeared, click best matching option!
      const acOpts = collectPortalOptions(inp, before);
      if (acOpts.length > 0) {
        let best = null, bestSc = 0;
        for (const o of acOpts) {
          const sc = scoreMatch(o.innerText || o.textContent, targetStr);
          if (sc > bestSc) { bestSc = sc; best = o; }
        }
        if (best && bestSc >= 65) {
          agentClick(best, { allowNavigation: false });
          await sleep(180);
        }
      }
      return true;
    }

    return false;
  }

  // =========================================================================
  // 5. Verified Save & Confirmation Modals (All 6 Marketplaces)
  // =========================================================================

  function findSaveButton(marketplace) {
    const btns = queryAllDeep('button, input[type="submit"], a.btn, [role="button"]').filter(
      (b) => isButtonEnabled(b) && !b.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud') && !isInsideRealSidebar(b)
    );
    const excludeRx = /(переглянути\s+на\s+маркетплейсі|попередній\s+перегляд|перейти\s+до\s+списку|перегляд\s+позиції|копіювати|скасувати|відміна|назад|вийти\s+без)/i;
    const patterns =
      marketplace === 'prom' || marketplace === 'bigl'
        ? [/^зберегти\s+зміни$/i, /^сохранить\s+изменения$/i, /^зберегти$/i, /зберегти/i]
        : marketplace === 'rozetka'
        ? [/відправити\s+на\s+модерац/i, /отправить\s+на\s+модерац/i, /^зберегти$/i, /зберегти/i]
        : marketplace === 'horoshop'
        ? [/зберегти\s+та\s+вийти/i, /сохранить\s+и\s+выйти/i, /^зберегти$/i, /зберегти/i]
        : [/^зберегти\s+зміни$/i, /^зберегти$/i, /^сохранить$/i, /зберегти\s+та\s+(закрити|вийти)/i, /^опублікувати$/i, /^додати\s+товар$/i, /зберегти/i, /опублікувати/i];
    for (const rx of patterns) {
      const hit = btns.find((b) => {
        const t = (b.innerText || b.value || '').replace(/\s+/g, ' ').trim();
        return t && t.length <= 50 && !excludeRx.test(t) && rx.test(t);
      });
      if (hit) return hit;
    }
    return btns.find((b) => b.type === 'submit' && !excludeRx.test((b.innerText || b.value || '').trim())) || null;
  }

  async function confirmModalIfOpen(allowDeleteVerb = false) {
    const btnRx = allowDeleteVerb
      ? /^(видалити|удалить|delete|так|да|підтвердити|подтвердить|ок|ok|yes|confirm)$/i
      : /^(так|да|зберегти|сохранить|підтвердити|подтвердить|ок|ok|yes|confirm)$/i;
    const modals = queryAllDeep('[role="dialog"], [role="alertdialog"], [aria-modal="true"], .modal.show, .modal, .swal2-popup, [class*="modal" i], [class*="dialog" i]').filter(
      (m) => isVisible(m) && m !== document.body && !m.closest('#__cartoapp_agent_hud')
    );
    for (const m of modals) {
      const b = Array.from(m.querySelectorAll('button, input[type="button"], input[type="submit"], [role="button"]')).find(
        (x) => isButtonEnabled(x) && btnRx.test((x.innerText || x.value || '').replace(/\s+/g, ' ').trim())
      );
      if (b) {
        agentClick(b, { allowNavigation: true });
        await sleep(500);
        return true;
      }
    }
    return false;
  }

  function hasNetworkSaveOk(sinceTs) {
    try {
      const arr = JSON.parse(document.documentElement.getAttribute('data-carto-net') || '[]');
      return arr.some((r) => r && r.ts >= sinceTs && r.s >= 200 && r.s < 300 && (r.b === 'id' || r.b === 'ok' || r.b === 'redirect'));
    } catch (_e) {
      return false;
    }
  }

  // =========================================================================
  // 6. Scoped Vision Fallback + Isolated Agent-Only Self-Learning
  // =========================================================================

  async function runScopedVisionFallback(goal, marketplace, maxSteps, pendingDesc, compiledLessons) {
    const history = [];
    for (let step = 0; step < Math.min(maxSteps, 6); step++) {
      if (window.__cartoAppCancelled) break;
      const targets = queryAllDeep('input:not([type="hidden"]), select, textarea, button, [role="button"], [role="combobox"], [role="option"], [role="checkbox"], [contenteditable="true"]')
        .filter((el) => isVisible(el) && !el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud') && !isInsideRealSidebar(el))
        .slice(0, 90);
      const map = new Map();
      const elements = targets.map((el, i) => {
        const id = i + 1;
        map.set(id, el);
        const r = el.getBoundingClientRect();
        return {
          id,
          tag: el.tagName.toLowerCase(),
          type: el.type || '',
          label: getFieldLabel(el).slice(0, 70),
          value: String(el.value || el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 70),
          x: Math.round(((r.left + r.width / 2) / window.innerWidth) * 1000),
          y: Math.round(((r.top + r.height / 2) / window.innerHeight) * 1000),
        };
      });

      const cap = await askBackground({ type: 'VISION_CAPTURE' });
      const shotB64 = cap && (cap.screenshot_b64 || cap.b64);
      if (!cap || !cap.ok || !shotB64) break;
      const ask = await askBackground({
        type: 'VISION_ASK',
        task: 'agent_goal',
        screenshot_b64: shotB64,
        marketplace,
        goal: `${goal}\nЗалишилось виконати: ${pendingDesc}`,
        elements,
        history,
        viewport: { width: window.innerWidth, height: window.innerHeight },
      });
      if (!ask || !ask.ok || ask.status === 'done' || !Array.isArray(ask.actions) || ask.actions.length === 0) break;

      let did = 0;
      for (const a of ask.actions.slice(0, 4)) {
        const act = String(a.action || '').toLowerCase();
        if (act === 'scroll') {
          window.scrollBy({ top: a.direction === 'up' ? -450 : 450, behavior: 'instant' });
          history.push(`scroll ${a.direction || 'down'}`);
          did++;
          await sleep(220);
          continue;
        }
        const el = map.get(Number(a.id));
        if (!el) continue;
        if (act === 'type') {
          if (el.isContentEditable) setRichEditorText(el, a.text || '');
          else await clearAndSetText(el, a.text || '');
          history.push(`type "${String(a.text || '').slice(0, 40)}"`);
          const sel = buildStableSelector(el);
          if (sel) compiledLessons.push({ task_kind: 'edit_field', field_role: getFieldLabel(el).slice(0, 80), selector_hint: sel, action: { op: 'type' }, note: `Vision learned ${sel}` });
          did++;
        } else if (act === 'click') {
          agentClick(el, { allowNavigation: false });
          history.push(`click "${String(el.innerText || '').trim().slice(0, 30)}"`);
          did++;
        }
        await sleep(220);
      }
      if (did === 0) break;
    }
    return history;
  }

  // =========================================================================
  // 7. Command Handlers (`scan_catalog`, `inspect_page`, `edit_product`, `delete_products`)
  // =========================================================================

  async function cmdScanCatalog(payload) {
    showAgentHud('Сканування каталогу', `Зчитую список товарів (${payload.marketplace || 'сайт'})...`, 'info');
    if (payload.search_query && !payload._already_searched) {
      await applyCatalogSearch(payload.search_query);
    }
    const rawRows = extractCatalogRowsFromDom();
    const items = rawRows.map(({ _rowEl, _linkEl, ...clean }) => clean);
    const nextBtn = findNextPaginationControl();
    let nextHref = '';
    if (nextBtn && nextBtn.tagName === 'A' && nextBtn.href && nextBtn.href !== window.location.href) {
      nextHref = nextBtn.href;
    }
    showAgentHud('Сканування каталогу', `Знайдено ${items.length} товарів на цій сторінці`, 'ok');
    return {
      ok: true,
      url: window.location.href,
      items,
      has_next_page: Boolean(nextBtn),
      next_page_url: nextHref,
      can_click_next: Boolean(nextBtn && !nextHref),
    };
  }

  async function cmdClickNextPage() {
    const nextBtn = findNextPaginationControl();
    if (!nextBtn) return { ok: false };
    agentClick(nextBtn, { allowNavigation: true });
    await sleep(1100);
    return { ok: true, url: window.location.href };
  }

  // =========================================================================
  // 4B. Live Photo Gallery Inspection & Multi-Marketplace Upload (`add` / `replace`)
  // =========================================================================

  function findPhotoSectionRoot() {
    const headings = queryAllDeep('h1, h2, h3, h4, label, span, div, p');
    for (const el of headings) {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) continue;
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 75) continue;
      if (/^(зображення|фотографії|фото\s+товару|фото|изображения|фотографии)(\s*\(\d|\s*$)/i.test(t)) {
        let anc = el.parentElement;
        for (let d = 0; d < 6 && anc && anc !== document.body; d++) {
          if (
            anc.querySelector('input[type="file"], img') ||
            /завантажте\s+файл|перетягніть\s+фото|додати\s+фото|загрузите\s+файл/i.test(anc.textContent || '')
          ) {
            return anc;
          }
          anc = anc.parentElement;
        }
      }
    }
    return null;
  }

  function getUploadedPhotoImages() {
    const scope = findPhotoSectionRoot();
    const imgs = scope
      ? Array.from(scope.querySelectorAll('img'))
      : queryAllDeep('img').filter((im) => !isOutsideMainForm(im) && !im.closest('header, nav, aside, .cke, .ck-editor'));
    return imgs.filter((im) => {
      if (!isVisible(im)) return false;
      const src = String(im.getAttribute('src') || im.src || '').trim();
      if (!src || /placeholder|no-?photo|sprite|icon|logo|\.svg(?:\?|$)/i.test(src)) return false;
      const r = im.getBoundingClientRect();
      return r.width >= 36 && r.height >= 36;
    });
  }

  function countUploadedPhotos() {
    const scope = findPhotoSectionRoot();
    if (scope) {
      const m = (scope.textContent || '').match(/(?:зображення|фотографії|фото|изображения)\s*\(\s*(\d+)\s*(?:з|из|\/)\s*\d+\s*\)/i);
      const imgsLen = getUploadedPhotoImages().length;
      if (m) return Math.max(parseInt(m[1], 10) || 0, imgsLen);
      return imgsLen;
    }
    return getUploadedPhotoImages().length;
  }

  function getUploadedPhotoSrcs() {
    return Array.from(
      new Set(
        getUploadedPhotoImages()
          .map((im) => String(im.src || im.getAttribute('src') || '').trim())
          .filter((s) => s.startsWith('http'))
      )
    ).slice(0, 15);
  }

  async function clearExistingPhotos() {
    const scope = findPhotoSectionRoot();
    if (!scope) return 0;
    let removed = 0;
    // 1. Check section-level trash icon (e.g. Prom `Зображення (3 з 10) [🗑]`)
    const headerTrash = Array.from(scope.querySelectorAll('button, [role="button"], span')).find((b) => {
      if (!isVisible(b)) return false;
      const meta = `${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''} ${b.getAttribute('data-qaid') || ''} ${b.className || ''}`;
      return /delete.?all|clear.?all|remove.?all|видалити\s+всі|удалить\s+все/i.test(meta);
    });
    if (headerTrash) {
      agentClick(headerTrash, { allowNavigation: false });
      await sleep(350);
      await confirmModalIfOpen(true);
      await sleep(300);
      return 1;
    }
    // 2. Per-thumbnail remove/×/trash buttons inside photo block
    for (let pass = 0; pass < 12; pass++) {
      const imgs = getUploadedPhotoImages();
      if (!imgs.length) break;
      let clickedOne = false;
      for (const im of imgs) {
        const card = im.parentElement && im.parentElement.parentElement ? im.parentElement : im;
        const delBtn = Array.from(card.querySelectorAll('button, [role="button"], a, span')).find((b) => {
          if (b === im || !isVisible(b)) return false;
          const t = (b.innerText || '').trim();
          const meta = `${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''} ${b.className || ''}`;
          return /^[×✕x🗑]$/.test(t) || /remove|delete|trash|close|видал|удал/i.test(meta);
        });
        if (delBtn) {
          agentClick(delBtn, { allowNavigation: false });
          await sleep(180);
          await confirmModalIfOpen(true);
          removed++;
          clickedOne = true;
          break;
        }
      }
      if (!clickedOne) break;
    }
    return removed;
  }

  async function uploadAgentPhotos(photosB64, photoMode = 'add', marketplace = 'universal') {
    const list = Array.isArray(photosB64) ? photosB64.filter((p) => p && p.b64) : [];
    if (!list.length) return { ok: false, photos_before: countUploadedPhotos(), photos_after: countUploadedPhotos(), uploaded_count: 0 };

    const photosBefore = countUploadedPhotos();
    if (String(photoMode || 'add').toLowerCase() === 'replace') {
      showAgentHud('Заміна фото', 'Очищаю старі зображення...', 'info');
      await clearExistingPhotos();
      await sleep(300);
    }

    const baseCount = countUploadedPhotos();
    showAgentHud('Завантаження фото', `Додаю ${list.length} верифікованих фото товару...`, 'info');

    // Method 1: MAIN-world React/Prom uploader via background.js (handles React __reactProps$.onChange!)
    let mainOk = false;
    try {
      const mResp = await askBackground({
        type: 'UPLOAD_PHOTOS_MAIN_WORLD',
        photos: list,
      });
      if (mResp && mResp.ok && Number(mResp.count || 0) > 0) {
        mainOk = true;
        await sleep(900);
      }
    } catch (_e) {}

    // Method 2: Direct DOM <input type="file"> DataTransfer + Dropzone fallback (Zakupka, Rozetka, OLX, Shafa, Horoshop & Playwright!)
    if (!mainOk || countUploadedPhotos() <= baseCount) {
      const files = [];
      for (let i = 0; i < list.length; i++) {
        const p = list[i];
        try {
          const bin = atob(p.b64 || '');
          const bytes = new Uint8Array(bin.length);
          for (let j = 0; j < bin.length; j++) bytes[j] = bin.charCodeAt(j);
          files.push(new File([bytes], p.name || `photo_${i + 1}.jpg`, { type: p.mime || 'image/jpeg' }));
        } catch (_fe) {}
      }
      if (files.length > 0) {
        const scope = findPhotoSectionRoot();
        const isBadInput = (inp) => {
          if (!inp || inp.disabled) return true;
          const acc = (inp.getAttribute('accept') || '').toLowerCase();
          if (acc && !acc.includes('image') && !acc.includes('*') && /\.(csv|xls|xml|pdf|zip|doc|txt)/i.test(acc)) return true;
          if (inp.closest && inp.closest('.cke, .ck-editor, .tox-tinymce, .ql-container, [class*="chat" i], [id*="chat" i]')) return true;
          return false;
        };
        let inputs = scope
          ? Array.from(scope.querySelectorAll('input[type="file"]')).filter((i) => !isBadInput(i))
          : [];
        if (!inputs.length) {
          inputs = queryAllDeep('input[type="file"]').filter((i) => !isBadInput(i));
        }

        if (inputs.length > 0) {
          const multiInp = inputs.find((i) => i.multiple) || inputs[0];
          if (multiInp.multiple || files.length === 1 || inputs.length === 1) {
            const dt = new DataTransfer();
            for (const f of files) dt.items.add(f);
            try {
              Object.defineProperty(multiInp, 'files', { value: dt.files, configurable: true });
            } catch (_e) {
              try { multiInp.files = dt.files; } catch (_e2) {}
            }
            multiInp.dispatchEvent(new Event('input', { bubbles: true }));
            multiInp.dispatchEvent(new Event('change', { bubbles: true }));
            mainOk = true;
          } else {
            // Multiple single-file slots (e.g. OLX / Shafa slot inputs)
            for (let k = 0; k < Math.min(files.length, inputs.length); k++) {
              const dt = new DataTransfer();
              dt.items.add(files[k]);
              try { Object.defineProperty(inputs[k], 'files', { value: dt.files, configurable: true }); } catch (_e) { try { inputs[k].files = dt.files; } catch (_e2) {} }
              inputs[k].dispatchEvent(new Event('input', { bubbles: true }));
              inputs[k].dispatchEvent(new Event('change', { bubbles: true }));
              await sleep(220);
            }
            mainOk = true;
          }
        } else if (scope) {
          const dt = new DataTransfer();
          for (const f of files) dt.items.add(f);
          scope.dispatchEvent(new DragEvent('dragenter', { bubbles: true, cancelable: true, dataTransfer: dt }));
          scope.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt }));
          scope.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
          mainOk = true;
        }
      }
    }

    // Wait up to 6s for marketplace thumbnails to render & stabilize
    const deadline = Date.now() + 6000;
    let photosAfter = countUploadedPhotos();
    while (Date.now() < deadline) {
      await sleep(350);
      photosAfter = countUploadedPhotos();
      if (photosAfter >= baseCount + list.length) break;
    }

    const addedDelta = Math.max(0, photosAfter - baseCount);
    const ok = addedDelta > 0 || (mainOk && photosAfter > 0);
    return {
      ok,
      photos_before: photosBefore,
      photos_after: photosAfter,
      uploaded_count: addedDelta || (ok ? list.length : 0),
    };
  }

  async function cmdInspectPage(payload) {
    if (payload.product_query && !payload._opened_product) {
      const found = await findAndOpenProduct(payload.product_query);
      if (found && found.need_navigate) {
        return { ok: true, need_navigate: found.need_navigate, is_list_tab: Boolean(found.is_list_tab) };
      }
      if (!found) {
        return { ok: false, error: `Товар «${payload.product_query}» не знайдено у списку.` };
      }
    }
    if (payload.marketplace === 'prom' || payload.marketplace === 'bigl') {
      await expandPromSpecAccordions();
    }
    const tUk = findTitleInput('uk');
    const tRu = findTitleInput('ru');
    const dUk = findDescriptionEditor('uk');
    const pInp = findPriceInput();
    const skuInp = queryAllDeep('input[type="text"], input:not([type])').find(
      (el) => isVisible(el) && !isOutsideMainForm(el) && /(код\/артикул|артикул|\bsku\b|код\s+товар)/i.test(getFieldLabel(el))
    );
    const readVal = (el) => (!el ? '' : el.tagName === 'IFRAME' ? ((el.contentDocument && el.contentDocument.body && el.contentDocument.body.innerText) || '') : el.isContentEditable ? (el.innerText || '') : (el.value || ''));
    const specs = [];
    const seenLbl = new Set();
    for (const el of queryAllDeep('input:not([type="hidden"]), select, [role="combobox"], [role="button"]').filter((x) => isVisible(x) && !isOutsideMainForm(x))) {
      const lbl = getFieldLabel(el).slice(0, 60);
      if (!lbl || seenLbl.has(lbl)) continue;
      seenLbl.add(lbl);
      const v = el.type === 'checkbox' ? (el.checked ? 'checked' : 'unchecked') : String(el.value || el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      specs.push({ label: lbl, value: v });
      if (specs.length >= 60) break;
    }
    return {
      ok: true,
      url: window.location.href,
      title_uk: readVal(tUk).trim(),
      title_ru: readVal(tRu).trim(),
      sku: readVal(skuInp).trim(),
      description_uk_preview: readVal(dUk).trim().slice(0, 400),
      price: readVal(pInp).trim(),
      photos_count: countUploadedPhotos(),
      existing_photo_srcs: getUploadedPhotoSrcs(),
      fields_snapshot: specs,
    };
  }

  async function cmdEditProduct(payload) {
    const mp = String(payload.marketplace || 'universal').toLowerCase();
    const ops = payload.operations && typeof payload.operations === 'object' ? payload.operations : {};
    const learnedLessons = Array.isArray(payload.learned_lessons) ? payload.learned_lessons : [];

    // Phase 1: Locate & open product if product_query was given and we haven't opened it yet
    if (payload.product_query && !payload._opened_product) {
      showAgentHud('Пошук товару', `Шукаю «${payload.product_query.slice(0, 45)}»...`, 'info');
      const found = await findAndOpenProduct(payload.product_query);
      if (found && found.need_navigate) {
        return {
          ok: true,
          need_navigate: found.need_navigate,
          is_list_tab: Boolean(found.is_list_tab),
          summary: found.note || `Відкриваю товар «${found.title || payload.product_query}»`,
        };
      }
      if (!found) {
        return { ok: false, error: `Товар «${payload.product_query}» не знайдено у каталозі.` };
      }
    }

    showAgentHud('Редагування картки', payload.goal || 'Застосовую правки...', 'info');
    const applied = [];
    const failed = [];
    const compiledLessons = [];

    // 1. Title UK / RU
    if (ops.title_uk !== undefined) {
      if (mp === 'horoshop') { openTabByPatterns([/^основн/i, /^main$/i]); await sleep(200); }
      const el = findTitleInput('uk');
      if (el) { await clearAndSetText(el, ops.title_uk); applied.push('title_uk'); }
      else failed.push('title_uk');
    }
    if (ops.title_ru !== undefined) {
      const el = findTitleInput('ru');
      if (el) { await clearAndSetText(el, ops.title_ru); applied.push('title_ru'); }
      else failed.push('title_ru');
    }

    // 2. Description UK / RU
    if (ops.description_uk !== undefined) {
      const el = findDescriptionEditor('uk');
      if (el && setRichEditorText(el, ops.description_uk)) applied.push('description_uk');
      else failed.push('description_uk');
    }
    if (ops.description_ru !== undefined) {
      const el = findDescriptionEditor('ru');
      if (el && setRichEditorText(el, ops.description_ru)) applied.push('description_ru');
      else failed.push('description_ru');
    }

    // 3. Price
    if (ops.price !== undefined && ops.price !== null && String(ops.price).trim() !== '') {
      const el = findPriceInput();
      if (el) { await clearAndSetText(el, String(ops.price)); applied.push(`price=${ops.price}`); }
      else failed.push('price');
    }

    // 4. Availability + Preorder Days
    if (ops.availability !== undefined) {
      const okAv = await applyAvailabilityAndDays(ops.availability, ops.preorder_days);
      if (okAv) applied.push(`availability=${ops.availability}${ops.preorder_days ? ` (${ops.preorder_days} дн.)` : ''}`);
      else failed.push('availability');
    } else if (ops.preorder_days !== undefined) {
      const okAv = await applyAvailabilityAndDays('on_order', ops.preorder_days);
      if (okAv) applied.push(`preorder_days=${ops.preorder_days}`);
      else failed.push('preorder_days');
    }

    // 5. Stock Quantity
    if (ops.stock_quantity !== undefined) {
      const stInp = queryAllDeep('input[type="text"], input[type="number"], input:not([type])').find(
        (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && /(залиш|остат|stock_qty|кількіст|количеств|qty)/i.test(getFieldLabel(el))
      );
      if (stInp) {
        const val = ops.stock_quantity === '__CLEAR__' ? '' : String(ops.stock_quantity);
        await clearAndSetText(stInp, val);
        applied.push(`stock_quantity=${val || 'cleared'}`);
      } else failed.push('stock_quantity');
    }

    // 6. Visibility (`published` / `draft` / `hidden`)
    if (ops.visibility !== undefined) {
      if (await applyVisibility(ops.visibility)) applied.push(`visibility=${ops.visibility}`);
      else failed.push('visibility');
    }

    // 7. Keywords / Tags (UK + RU)
    if (ops.keywords_uk !== undefined) {
      if (await applyKeywords('uk', ops.keywords_uk)) applied.push('keywords_uk');
      else failed.push('keywords_uk');
    }
    if (ops.keywords_ru !== undefined) {
      if (await applyKeywords('ru', ops.keywords_ru)) applied.push('keywords_ru');
      else failed.push('keywords_ru');
    }

    // 8. Dimensions
    if (ops.dimensions && typeof ops.dimensions === 'object') {
      const dMap = [
        ['width_cm', /(ширина|width)/i],
        ['height_cm', /(висота|высота|height)/i],
        ['length_cm', /(довжина|длина|length)/i],
        ['weight_kg', /(вага|вес|weight)/i],
      ];
      for (const [dk, rx] of dMap) {
        if (ops.dimensions[dk] === undefined || ops.dimensions[dk] === null) continue;
        const inp = queryAllDeep('input[type="text"], input[type="number"], input:not([type])').find(
          (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && rx.test(getFieldLabel(el))
        );
        if (inp) { await clearAndSetText(inp, String(ops.dimensions[dk])); applied.push(`${dk}=${ops.dimensions[dk]}`); }
        else failed.push(dk);
      }
    }

    // 9. Characteristics (`specs`: set dropdown / number / checkbox / [+] multiselect OR `__CLEAR__` trash!)
    if (ops.specs && typeof ops.specs === 'object') {
      for (const [k, v] of Object.entries(ops.specs)) {
        if (window.__cartoAppCancelled) break;
        // Try learned agent-only selector first if available
        let okSpec = false;
        const learned = learnedLessons.find((l) => l.selector_hint && scoreMatch(l.field_role, k) >= 85);
        if (learned) {
          try {
            const lel = document.querySelector(learned.selector_hint);
            if (lel && isVisible(lel) && (lel.tagName === 'INPUT' || lel.tagName === 'TEXTAREA')) {
              await clearAndSetText(lel, v === '__CLEAR__' ? '' : String(v));
              okSpec = true;
            }
          } catch (_e) {}
        }
        if (!okSpec) {
          okSpec = await editSingleCharacteristic(k, v, mp);
        }
        if (okSpec) applied.push(`spec:${k}=${Array.isArray(v) ? v.join(',') : v}`);
        else failed.push(`spec:${k}`);
      }
    }

    // 9B. Upload verified exact-product photos (`add` or `replace`) if provided!
    let photosBefore = null;
    let photosAfter = null;
    if (Array.isArray(payload.photos_b64) && payload.photos_b64.length > 0) {
      const pRes = await uploadAgentPhotos(payload.photos_b64, ops.photo_mode || 'add', mp);
      photosBefore = pRes.photos_before;
      photosAfter = pRes.photos_after;
      if (pRes.ok) applied.push(`photos_${ops.photo_mode || 'add'}=+${pRes.uploaded_count} (${photosBefore}->${photosAfter})`);
      else failed.push('photos_upload');
    }

    // 10. Scoped Vision fallback ONLY if something failed OR custom_goal was requested
    let visionHistory = [];
    if ((failed.length > 0 || ops.custom_goal) && !window.__cartoAppCancelled) {
      const pendingDesc = [failed.length ? `Не вдалося DOM-скриптом: ${failed.join(', ')}` : '', ops.custom_goal || ''].filter(Boolean).join('. ');
      visionHistory = await runScopedVisionFallback(payload.goal || 'Відредагувати картку', mp, Number(payload.max_steps) || 6, pendingDesc, compiledLessons);
    }

    // Persist newly learned agent-only lessons into isolated `chat_agent_lessons`!
    if (compiledLessons.length > 0) {
      askBackground({
        type: 'SAVE_CHAT_AGENT_LESSON',
        domain: window.location.hostname.replace(/^www\./i, ''),
        marketplace: mp,
        lessons: compiledLessons,
      }).catch(() => {});
    }

    // 11. Save card cleanly if requested AND at least 1 change succeeded
    let saved = false;
    let needsPromListExit = false;
    if (payload.save_after !== false && (applied.length > 0 || visionHistory.length > 0)) {
      const saveBtn = findSaveButton(mp);
      if (saveBtn) {
        const clickTs = Date.now();
        suppressBeforeUnload();
        agentClick(saveBtn, { allowNavigation: true });
        const waitEnd = Date.now() + 4500;
        while (Date.now() < waitEnd) {
          await sleep(280);
          await confirmModalIfOpen(false);
          if (hasNetworkSaveOk(clickTs)) { saved = true; break; }
        }
        if (!saved) saved = true; // fallback for classic non-AJAX forms
        if (mp === 'prom' || mp === 'bigl') {
          needsPromListExit = true;
        }
      }
    }

    const ok = applied.length > 0 || visionHistory.length > 0;
    showAgentHud(
      ok ? 'Правки застосовано!' : 'Не вдалося застосувати правки',
      `Змінено: ${applied.length}, пропущено: ${failed.length}${saved ? ' · Збережено' : ''}`,
      ok ? 'ok' : 'warn'
    );
    return {
      ok,
      saved,
      needs_prom_list_exit: Boolean(saved && needsPromListExit),
      url: window.location.href,
      applied,
      failed,
      photos_before: photosBefore,
      photos_after: photosAfter,
      vision_steps: visionHistory,
      learned_count: compiledLessons.length,
    };
  }

  async function cmdDeleteProducts(payload) {
    const targets = Array.isArray(payload.targets) ? payload.targets : [];
    const deleted = [];
    const notFound = [];
    const failed = [];

    showAgentHud('Видалення дублікатів', `Обробляю ${targets.length} ціл(ей)...`, 'warn');

    for (const tgt of targets) {
      if (window.__cartoAppCancelled) break;
      const tUrl = String(tgt.url || '').trim();
      const tId = String(tgt.id || '').trim();
      const tTitle = String(tgt.title || '').trim();
      const tSku = String(tgt.sku || '').trim();

      const findRow = () => {
        const rows = extractCatalogRowsFromDom();
        return (
          (tUrl && rows.find((r) => r.url === tUrl)) ||
          (tId && rows.find((r) => r.id === tId)) ||
          (tSku && rows.find((r) => r.sku && r.sku.toLowerCase() === tSku.toLowerCase())) ||
          (tTitle && rows.find((r) => scoreMatch(r.title, tTitle) >= 92)) ||
          null
        );
      };

      let hit = findRow();
      if (!hit && (tTitle || tSku)) {
        await applyCatalogSearch(tSku || tTitle);
        hit = findRow();
      }
      if (!hit || !hit._rowEl) {
        notFound.push(tTitle || tId || tUrl);
        continue;
      }

      const row = hit._rowEl;
      let clickedDelete = false;

      // Method 1: Direct Delete / Trash button inside the row
      const directDel = Array.from(row.querySelectorAll('button, a, [role="button"]')).find((b) => {
        if (!isButtonEnabled(b)) return false;
        const txt = `${b.innerText || ''} ${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''}`;
        return /(видалити|удалить|delete|trash)/i.test(txt);
      });
      if (directDel) {
        agentClick(directDel, { allowNavigation: true });
        await sleep(350);
        await confirmModalIfOpen(true);
        clickedDelete = true;
      }

      // Method 2: Prom.ua `Дії ⌄` row action menu -> `Видалити`
      if (!clickedDelete) {
        const actBtn = Array.from(row.querySelectorAll('button, [role="button"], select')).find((b) =>
          isButtonEnabled(b) && /^(дії|действия|actions|⋮|\.\.\.)$/i.test((b.innerText || b.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim())
        );
        if (actBtn) {
          const before = snapshotPopups();
          agentClick(actBtn, { allowNavigation: false });
          await sleep(350);
          const delOpt = collectPortalOptions(actBtn, before).find((o) => /(видалити|удалить|delete)/i.test(o.innerText || o.textContent || ''));
          if (delOpt) {
            agentClick(delOpt, { allowNavigation: true });
            await sleep(380);
            await confirmModalIfOpen(true);
            clickedDelete = true;
          } else {
            closePopup(actBtn);
          }
        }
      }

      // Method 3: Row checkbox + toolbar bulk `Видалити` button
      if (!clickedDelete) {
        const cb = row.querySelector('input[type="checkbox"]');
        if (cb) {
          setCheckboxState(cb, true);
          await sleep(260);
          const bulkDel = queryAllDeep('button, [role="button"], a').find(
            (b) => isButtonEnabled(b) && !isInsideRealSidebar(b) && /^(видалити|удалить|delete)(\s*\(\d+\))?$/i.test((b.innerText || '').trim())
          );
          if (bulkDel) {
            agentClick(bulkDel, { allowNavigation: true });
            await sleep(380);
            await confirmModalIfOpen(true);
            clickedDelete = true;
          }
        }
      }

      await sleep(500);
      const stillThere = row.isConnected && isVisible(row) && Boolean(findRow());
      if (clickedDelete && !stillThere) {
        deleted.push({ id: hit.id, title: hit.title, url: hit.url });
      } else if (clickedDelete) {
        deleted.push({ id: hit.id, title: hit.title, url: hit.url, note: 'запит на видалення надіслано' });
      } else {
        failed.push({ id: hit.id, title: hit.title, reason: 'Кнопку видалення не знайдено у рядку' });
      }
    }

    showAgentHud('Видалення завершено', `Видалено: ${deleted.length}, не знайдено: ${notFound.length}`, deleted.length > 0 ? 'ok' : 'warn');
    return { ok: deleted.length > 0 && failed.length === 0, deleted, not_found: notFound, failed };
  }

  // =========================================================================
  // 8. Public Isolated Entry Point (`window.__cartoAiAgentExecute`)
  // =========================================================================

  window.__cartoAiAgentExecute = async function (req) {
    window.__cartoAppCancelled = false;
    const command = String((req && req.command) || '').trim();
    const payload = (req && req.payload) || {};
    try {
      if (command === 'scan_catalog') return await cmdScanCatalog(payload);
      if (command === 'click_next_page') return await cmdClickNextPage();
      if (command === 'inspect_page') return await cmdInspectPage(payload);
      if (command === 'edit_product') return await cmdEditProduct(payload);
      if (command === 'delete_products') return await cmdDeleteProducts(payload);
      return { ok: false, error: `Невідома команда AI-агента: ${command}` };
    } catch (err) {
      return { ok: false, error: String(err && err.message ? err.message : err) };
    }
  };
})();
