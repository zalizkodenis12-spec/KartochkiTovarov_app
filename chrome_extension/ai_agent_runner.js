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
  if (window.__cartoAiAgentLoaded && typeof window.__cartoAiAgentExecute === 'function') return;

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
    if (/пошук\s*(?:по|за)\s*розділ|поиск\s*по\s*раздел|пошук\s*по\s*кабінет|поиск\s*по\s*кабинет/i.test(ph)) return true;
    const hf = el.closest && el.closest('header, footer');
    if (hf && hf.querySelectorAll('input:not([type="hidden"]), textarea').length < 3) return true;
    return isInsideRealSidebar(el);
  }

  function isButtonEnabled(btn) {
    if (!btn || !isVisible(btn)) return false;
    if (btn.disabled) return false;
    if (btn.getAttribute('disabled') !== null) return false;
    if (btn.getAttribute('aria-disabled') === 'true') return false;
    const cls = String(btn.getAttribute('class') || '');
    if (/(?:^|\s)(?:disabled|inactive|btn-disabled|is-disabled|muted)(?:\s|$)/i.test(cls)) return false;
    try {
      const win = (btn.ownerDocument && btn.ownerDocument.defaultView) || window;
      const cs = win.getComputedStyle(btn);
      if (cs && (cs.pointerEvents === 'none' || cs.cursor === 'not-allowed' || parseFloat(cs.opacity || '1') < 0.5)) return false;
    } catch (_e) {}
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

  const BLOCKED_EDIT_NAV_RX = /(відміна|скасувати|отмена|назад|повернутися|вийти\s+без|выйти\s+без|переглянути\s+на\s+маркетплейсі|перейти\s+до\s+списку|перейти\s+к\s+списку|до\s+списку)/i;
  const STANDALONE_EXIT_RX = /^(вийти|выйти|вихід|выход|exit)$/i;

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
            const p1 = dest.pathname.replace(/\/+$/, '');
            const p2 = window.location.pathname.replace(/\/+$/, '');
            if (dest.origin !== window.location.origin || p1 !== p2) return;
          } catch (_e) {}
        }
      }
      const b = el.closest && el.closest('button, [role="button"], a');
      if (b) {
        const txt = String(b.innerText || b.value || '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length <= 55 && (BLOCKED_EDIT_NAV_RX.test(txt) || STANDALONE_EXIT_RX.test(txt))) return;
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
    const mOpts = { bubbles: true, cancelable: true, view: win, clientX: cx, clientY: cy, button: 0, buttons: 1 };
    try { if (typeof win.PointerEvent === 'function') el.dispatchEvent(new win.PointerEvent('pointerdown', Object.assign({ pointerId: 1, isPrimary: true }, mOpts))); } catch (_e) {}
    try { el.dispatchEvent(new win.MouseEvent('mouseover', mOpts)); } catch (_e) {}
    try { el.dispatchEvent(new win.MouseEvent('mousedown', mOpts)); } catch (_e) {}
    try { if (typeof el.focus === 'function') el.focus({ preventScroll: true }); } catch (_e) {}
    try { if (typeof win.PointerEvent === 'function') el.dispatchEvent(new win.PointerEvent('pointerup', Object.assign({ pointerId: 1, isPrimary: true }, mOpts))); } catch (_e) {}
    try { el.dispatchEvent(new win.MouseEvent('mouseup', mOpts)); } catch (_e) {}
    try { el.click(); } catch (_e) {
      try { el.dispatchEvent(new win.MouseEvent('click', mOpts)); } catch (_e2) {}
    }
  }

  function _resetReactValueTracker(el, prevVal, nextVal) {
    try {
      const tracker = el._valueTracker;
      if (tracker && typeof tracker.setValue === 'function') {
        tracker.setValue(prevVal === nextVal ? nextVal + '\u200b' : prevVal);
      }
    } catch (_e) {}
  }

  function setNativeValue(el, value) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const strVal = String(value ?? '');
    const prevVal = String(el.value ?? '');
    try { el.focus({ preventScroll: true }); } catch (_e) {}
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
    _resetReactValueTracker(el, prevVal, strVal);
    try {
      el.dispatchEvent(new win.InputEvent('input', { bubbles: true, data: strVal, inputType: 'insertText' }));
    } catch (_ie) {
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
    }
    el.dispatchEvent(new win.Event('change', { bubbles: true }));
    el.dispatchEvent(new win.Event('blur', { bubbles: true }));
  }

  function setSearchValue(el, value) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    const strVal = String(value ?? '');
    const prevVal = String(el.value ?? '');
    const proto = el.tagName === 'TEXTAREA' ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, 'value');
    try { el.focus({ preventScroll: true }); } catch (_e) {}
    if (desc && typeof desc.set === 'function') desc.set.call(el, strVal);
    else el.value = strVal;
    _resetReactValueTracker(el, prevVal, strVal);
    try {
      el.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Unidentified', bubbles: true }));
    } catch (_ke) {}
    try {
      el.dispatchEvent(new win.InputEvent('input', { bubbles: true, data: strVal, inputType: 'insertText' }));
    } catch (_ie) {
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
    }
    try {
      el.dispatchEvent(new win.KeyboardEvent('keyup', { key: 'Unidentified', bubbles: true }));
    } catch (_ke2) {}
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
    const rawStr = String(text || '');
    const isHtmlInput = /<[a-z][\s\S]*>/i.test(rawStr);
    const html = isHtmlInput
      ? rawStr
      : rawStr
          .split(/\n{2,}/)
          .map((p) => `<p>${escapeHtml(p.trim()).replace(/\n/g, '<br>')}</p>`)
          .join('');
    // Preserve paragraphs & line breaks for plain textareas (OLX, Shafa, Rozetka)!
    const plainPreserved = rawStr
      .replace(/<\s*br\s*\/?>/gi, '\n')
      .replace(/<\/\s*(?:p|div|li|h[1-6])\s*>/gi, '\n')
      .replace(/<[^>]+>/g, '')
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim();

    highlightAgentEl(el);
    if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
      setNativeValue(el, isHtmlInput ? plainPreserved : rawStr.trim());
      return true;
    }
    if (el.tagName === 'IFRAME') {
      try {
        const doc = el.contentDocument;
        const win = el.contentWindow || window;
        if (doc && doc.body) {
          try { win.focus(); doc.body.focus(); } catch (_fe) {}
          let okExec = false;
          try {
            doc.execCommand('selectAll', false, null);
            okExec = doc.execCommand('insertHTML', false, html);
          } catch (_ee) {}
          if (!okExec || (doc.body.innerText || '').trim().length < Math.min(8, plainPreserved.length)) {
            doc.body.innerHTML = html;
          }
          try {
            doc.body.dispatchEvent(new win.Event('input', { bubbles: true }));
            doc.body.dispatchEvent(new win.Event('change', { bubbles: true }));
            doc.body.dispatchEvent(new win.KeyboardEvent('keyup', { key: ' ', bubbles: true }));
            doc.body.dispatchEvent(new win.Event('blur', { bubbles: true }));
          } catch (_ev) {}
          // CRITICAL: Sync hidden backing <textarea> used by CKEditor 4 / TinyMCE on Prom/Zakupka/Horoshop!
          try {
            const ckeWrap = el.closest && el.closest('.cke, .tox-tinymce, .mce-tinymce, [class*="editor" i]');
            const parentBox = (ckeWrap && ckeWrap.parentElement) || el.parentElement;
            if (parentBox) {
              const hiddenTa = Array.from(parentBox.querySelectorAll('textarea')).find((t) => t !== el);
              if (hiddenTa) setNativeValue(hiddenTa, html);
            }
            if (window.tinymce && typeof window.tinymce.triggerSave === 'function') {
              window.tinymce.triggerSave();
            }
          } catch (_sync) {}
          return true;
        }
      } catch (_e) {}
      return false;
    }
    if (el.isContentEditable) {
      const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
      try { el.focus(); } catch (_e) {}
      let okExec = false;
      try {
        document.execCommand('selectAll', false, null);
        okExec = document.execCommand('insertHTML', false, html);
      } catch (_ee) {}
      if (!okExec || (el.innerText || '').trim().length < Math.min(8, plainPreserved.length)) {
        el.innerHTML = html;
      }
      el.dispatchEvent(new win.Event('input', { bubbles: true }));
      el.dispatchEvent(new win.Event('change', { bubbles: true }));
      try { el.dispatchEvent(new win.KeyboardEvent('keyup', { key: ' ', bubbles: true })); } catch (_k) {}
      el.dispatchEvent(new win.Event('blur', { bubbles: true }));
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
    for (let up = 0; up < 5 && cur && cur !== document.body; up++) {
      // STOP climbing once container wraps multiple visible text/number/combobox inputs (prevents sibling label smear!)
      const peerInputs = Array.from(
        cur.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]), textarea, select, [role="combobox"]')
      ).filter((x) => isVisible(x));
      if (peerInputs.length > 1) break;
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
    parts.push(
      el.getAttribute('aria-label') || '',
      el.getAttribute('placeholder') || '',
      el.getAttribute('data-spec-label') || '',
      el.getAttribute('data-lang') || '',
      el.getAttribute('data-qaid') || '',
      el.getAttribute('data-testid') || '',
      el.name || '',
      el.id || ''
    );
    return parts.join(' ').replace(/\s+/g, ' ').trim();
  }

  function hasRightChevron(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const br = el.getBoundingClientRect();
    if (br.width < 60 || br.height < 22 || br.height > 72) return false;
    return Array.from(el.querySelectorAll('svg, i, span')).some((ic) => {
      if (!isVisible(ic)) return false;
      const r = ic.getBoundingClientRect();
      if (!(r.width >= 5 && r.width <= 30 && r.height >= 5 && r.height <= 30 && r.right >= br.right - 48 && r.left >= br.left + br.width * 0.55)) return false;
      const tag = ic.tagName.toLowerCase();
      if (tag === 'svg') return true;
      const cls = String(ic.getAttribute('class') || '');
      if (/(chevron|arrow|caret|dropdown|select-icon)/i.test(cls)) return true;
      const txt = (ic.innerText || ic.textContent || '').trim();
      return /^[▾▼⌄vV›]$/.test(txt);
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

  // CRITICAL: Include `input, textarea` so dropdown search detection NEVER mistakes existing Product Title `<input>` for a newly mounted popup search!
  function snapshotPopups() {
    return new Set(
      Array.from(
        document.querySelectorAll('input, textarea, div, span, li, label, button, [role="option"], [role="menuitem"]')
      ).filter(isVisible)
    );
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
      const role = String((el.getAttribute && el.getAttribute('role')) || '').toLowerCase();
      if (role === 'listbox' || role === 'menu' || role === 'dialog' || el.tagName === 'UL' || el.tagName === 'OL') return false;
      if (el.closest && el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud, aside, nav, header')) return false;
      if (el.querySelector && el.querySelector('input, select, textarea')) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 100) return false;
      if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|пошук|поиск|нічого\s*не\s*знайдено|ничего\s*не\s*найдено)$/i.test(t)) return false;
      return el.getBoundingClientRect().height <= 74;
    });
    // Preserve `<mark>App</mark>le` parents: only drop outer wrapper when child has the EXACT SAME full text OR child is an explicit option!
    const cleanTxt = (e) => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
    return combined.filter((el) => {
      const mt = cleanTxt(el);
      return !combined.some((o) => o !== el && el.contains(o) && (cleanTxt(o) === mt || o.getAttribute('role') === 'option' || o.tagName === 'LI'));
    });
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
      if (/пошук\s*(?:по|за)\s*кабінет|поиск\s*по\s*кабинет|пошук\s*(?:по|за)\s*розділ|поиск\s*по\s*раздел/i.test(blob)) return false;
      return /(пошук\s*(?:по|за)\s*назв|поиск\s*по\s*назв|пошук\s*(?:позиц|товар)|поиск\s*(?:позиц|товар)|кодом\s*або\s*id|артикул|код\s*товар|search|найти\s*товар|знайти\s*товар|фільтр|фильтр)/i.test(blob);
    }) || null;
  }

  async function applyCatalogSearch(query) {
    const q = String(query || '').trim();
    if (!q) return false;
    const inp = findCatalogSearchInput();
    if (!inp) return false;
    const searchTerm = q.split(/\s+/).slice(0, 5).join(' ');
    const beforeSig = extractCatalogRowsFromDom().map((r) => r.title).slice(0, 3).join('|');
    // Use React-safe setSearchValue (NO blur before Enter!)
    setSearchValue(inp, '');
    await sleep(60);
    setSearchValue(inp, searchTerm);
    await sleep(120);
    const win = (inp.ownerDocument && inp.ownerDocument.defaultView) || window;
    const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
    inp.dispatchEvent(new win.KeyboardEvent('keydown', ev));
    inp.dispatchEvent(new win.KeyboardEvent('keypress', ev));
    inp.dispatchEvent(new win.KeyboardEvent('keyup', ev));
    // Also click sibling search button if present
    const wrap = inp.parentElement && inp.parentElement.parentElement ? inp.parentElement.parentElement : inp.parentElement;
    if (wrap) {
      const sBtn = Array.from(wrap.querySelectorAll('button, [role="button"]')).find(
        (b) => isButtonEnabled(b) && /(знайти|найти|пошук|поиск|search)/i.test(`${b.innerText || ''} ${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''}`)
      );
      if (sBtn) agentClick(sBtn, { allowNavigation: false });
    }
    const waitEnd = Date.now() + 2400;
    while (Date.now() < waitEnd) {
      await sleep(250);
      const afterSig = extractCatalogRowsFromDom().map((r) => r.title).slice(0, 3).join('|');
      if (afterSig !== beforeSig) break;
    }
    return true;
  }

  async function waitForCatalogHydration(maxMs = 4500) {
    const end = Date.now() + maxMs;
    while (Date.now() < end) {
      if (extractCatalogRowsFromDom().length > 0) return true;
      const bodyTxt = (document.body && document.body.innerText) || '';
      if (/(нічого\s+не\s+знайдено|ничего\s+не\s+найдено|список\s+порожн|товарів\s+немає|у\s+вас\s+ще\s+немає\s+товар)/i.test(bodyTxt)) {
        return false;
      }
      await sleep(300);
    }
    return extractCatalogRowsFromDom().length > 0;
  }

  async function ensureZakupkaAllProductsTab() {
    const allTab = queryAllDeep('a, button, [role="tab"]').find(
      (el) => isVisible(el) && !isInsideRealSidebar(el) && /^(всі\s*товари|все\s*товары|усі\s*товари)(?:\s*\(?\d+\)?)?$/i.test((el.innerText || '').replace(/\s+/g, ' ').trim())
    );
    if (!allTab) return null;
    const cls = String(allTab.getAttribute('class') || '') + ' ' + String((allTab.parentElement && allTab.parentElement.getAttribute('class')) || '');
    const isAlreadyActive =
      allTab.getAttribute('aria-selected') === 'true' ||
      allTab.getAttribute('aria-current') === 'page' ||
      /(?:^|\s)(?:active|selected|current|is-active)(?:\s|$)/i.test(cls);
    if (isAlreadyActive) return null;
    const rawHref = String(allTab.getAttribute('href') || '').trim();
    if (allTab.tagName === 'A' && rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) {
      try {
        const dest = new URL(allTab.href, window.location.href);
        if (dest.href !== window.location.href && !window.location.search.includes('tab=all') && !/\/all(?:\/|\?|$)/i.test(window.location.pathname)) {
          return { need_navigate: dest.href, is_list_tab: true, note: 'Переходжу на вкладку «Всі товари»' };
        }
      } catch (_e) {}
    } else if (allTab.tagName !== 'A' || rawHref.startsWith('#')) {
      agentClick(allTab, { allowNavigation: false });
      await sleep(1000);
    }
    return null;
  }

  function extractCatalogRowsFromDom() {
    const items = [];
    const seenKeys = new Set();

    // Strategy 1: Targeted table/card rows across Prom, Zakupka, Rozetka, OLX, Shafa, Horoshop (no generic <li> noise!)
    const rowEls = queryAllDeep(
      'table tbody tr, tr[data-product-id], [data-qaid="product_row"], [data-qaid="product_item"], [data-product-id], [data-item-id], [data-testid*="ad-card" i], .x-grid-row, .x-grid-data-row, .b-product-list__item, [class*="product-row" i], [class*="goods-item" i], [class*="advert-card" i], [class*="item-card" i]'
    ).filter((el) => isVisible(el) && !isInsideRealSidebar(el) && !(el.closest && el.closest('thead')));

    const editLinkRx = /\/(?:edit|update|cms\/product\/edit|tovary-foto\/(?:edit\/)?\d+|main\/goods\/(?:edit\/)?\d+|obyavlenie|my\/clothes|clothes\/\d+|p\/\d+|advert|product\/\d+|tovar\/\d+|item\/\d+)/i;
    const badLinkRx = /\/(?:copy|clone|delete|remove|stats|analytics|comments|reviews)(?:\/|\?|$)|[?&]group=\d+/i;
    const ignoreLinkRx = /(додати\s*товар|добавить\s*товар|створити\s*варіант|створити|експорт|імпорт|категор|групи|видалені|замовлен|налаштуван|допомог|профіль|вихід|вийти|головна|в\s+наявност|під\s+замовлен|немає\s+мітки|новинка|знижка|відредаговано|редагувати|видалити)/i;

    for (const row of rowEls) {
      if (row.querySelectorAll && row.querySelectorAll('tr').length > 1) continue;
      if (row.tagName === 'TR' && row.querySelectorAll('th').length > 0 && row.querySelectorAll('td').length === 0) continue;

      const links = Array.from(row.querySelectorAll('a[href]')).filter((a) => isVisible(a));
      const titleLink =
        links.find((a) => {
          const h = a.getAttribute('href') || '';
          const t = (a.innerText || '').replace(/\s+/g, ' ').trim();
          return editLinkRx.test(h) && !badLinkRx.test(h) && t.length >= 3 && !ignoreLinkRx.test(t);
        }) ||
        links.find((a) => {
          const h = a.getAttribute('href') || '';
          const t = (a.innerText || '').replace(/\s+/g, ' ').trim();
          return !badLinkRx.test(h) && t.length >= 5 && t.length <= 220 && !ignoreLinkRx.test(t);
        });
      if (!titleLink) continue;

      const title = (titleLink.innerText || titleLink.textContent || '').replace(/\s+/g, ' ').trim();
      if (!title || title.length < 3 || ignoreLinkRx.test(title)) continue;
      const href = titleLink.getAttribute('href') || '';
      let absUrl = '';
      try { absUrl = new URL(href, window.location.href).href; } catch (_e) { absUrl = href; }

      // Extract ID strictly from data-product-id OR pathname segment (never IP/port!)
      let itemId = String(row.getAttribute('data-product-id') || row.getAttribute('data-item-id') || '').trim();
      if (!itemId) {
        try {
          const pn = new URL(absUrl, window.location.href).pathname + new URL(absUrl, window.location.href).search;
          const idMatch = pn.match(/(?:edit|product|tovar(?:y-foto)?|goods|obyavlenie|clothes|p|item|id)[\/=-]?(\d{3,14})/i);
          if (idMatch) itemId = idMatch[1];
        } catch (_e) {}
      }

      const rowTxt = (row.innerText || row.textContent || '').replace(/\s+/g, ' ').trim();
      let price = '';
      const priceM = rowTxt.match(/(\d[\d\s\u00a0]{0,10}(?:[.,]\d{1,2})?\s*(?:₴|грн|uah|\$|€))/i);
      if (priceM) price = priceM[1].trim();
      if (!price) {
        const pInp = row.querySelector('input[name*="price" i], input[data-qaid*="price" i]');
        if (pInp && pInp.value) price = String(pInp.value).trim();
      }

      let sku = '';
      const skuEl = row.querySelector('[data-qaid*="sku" i], [data-qaid*="code" i], [class*="sku" i], [class*="articul" i], [class*="code" i]');
      if (skuEl) sku = (skuEl.tagName === 'INPUT' ? skuEl.value : skuEl.innerText || '').replace(/^(код|арт\.?|sku)[:\s]*/i, '').trim();
      if (!sku) {
        const skuM = rowTxt.match(/(?:SKU|Арт\.?|Код)[:\s]+([A-Za-z0-9][A-Za-z0-9._/\-]{2,28})/i);
        if (skuM) sku = skuM[1].trim();
      }
      if (!sku) {
        const tds = Array.from(row.querySelectorAll('td'));
        if (tds.length >= 4) {
          for (const td of tds) {
            const tt = (td.innerText || '').trim();
            if (/^[A-Za-z0-9][A-Za-z0-9._/\-]{2,24}$/.test(tt) && !/^\d{2}\.\d{2}\.\d{4}$/.test(tt) && tt !== price && tt !== itemId) {
              sku = tt;
              break;
            }
          }
        }
      }

      const statusTokens = [];
      if (/немає?\s+в\s+наявност|нет\s+в\s+наличи|відсутн/i.test(rowTxt)) statusTokens.push('Немає в наявності');
      else if (/під\s+замовлен|под\s+заказ/i.test(rowTxt)) statusTokens.push('Під замовлення');
      else if (/в\s+наявност|в\s+наличи/i.test(rowTxt)) statusTokens.push('В наявності');
      if (/чернетк|черновик/i.test(rowTxt)) statusTokens.push('Чернетка');
      else if (/прихован|скрыт/i.test(rowTxt)) statusTokens.push('Прихований');
      else if (/неактивн/i.test(rowTxt)) statusTokens.push('Неактивний');
      else if (/опублік|активн/i.test(rowTxt)) statusTokens.push('Опубліковано');

      const hasPhoto = Boolean(
        Array.from(row.querySelectorAll('img[src]')).some((im) => {
          const src = String(im.getAttribute('src') || '');
          return src && !/no-?photo|placeholder|empty|camera/i.test(src);
        })
      );

      // Keep distinct DOM rows even if they share the same title (needed for duplicate detection!)
      const dedupKey = itemId ? `id:${itemId}` : absUrl ? `url:${absUrl}` : `row:${items.length}|${title.toLowerCase()}`;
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
        if (!editLinkRx.test(href) || badLinkRx.test(href)) continue;
        let absUrl = '';
        try { absUrl = new URL(href, window.location.href).href; } catch (_e) { absUrl = href; }
        const dedupKey = `url:${absUrl}`;
        if (seenKeys.has(dedupKey)) continue;
        seenKeys.add(dedupKey);
        let itemId = '';
        try {
          const pn = new URL(absUrl, window.location.href).pathname + new URL(absUrl, window.location.href).search;
          const idM = pn.match(/(?:edit|product|tovar|goods|obyavlenie|clothes|p|item|id)[\/=-]?(\d{3,14})/i);
          if (idM) itemId = idM[1];
        } catch (_e) {}
        items.push({ id: itemId, title, sku: '', price: '', status: '', url: absUrl, has_photo: true, _rowEl: a.parentElement, _linkEl: a });
      }
    }
    return items;
  }

  function findNextPaginationControl() {
    const cands = queryAllDeep('a[href], button, [role="button"]').filter((el) => isButtonEnabled(el) && !isInsideRealSidebar(el));
    return (
      cands.find((el) => {
        if (el.getAttribute('rel') === 'next') return true;
        const qaid = String(el.getAttribute('data-qaid') || '').toLowerCase();
        if (/next_?page|pagination_?next/i.test(qaid)) return true;
        const t = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').replace(/\s+/g, ' ').trim();
        return /^(наступн[а-яіїєґ]*(?:\s+сторінк[а-яіїєґ]*)?|следующ[а-я]*(?:\s+страниц[а-я]*)?|далі|далее|next(?:\s+page)?|›|»|→|>)$/i.test(t);
      }) || null
    );
  }

  function hasConflictingVariant(candTitle, queryTitle) {
    const c = String(candTitle || '').toLowerCase();
    const q = String(queryTitle || '').toLowerCase();
    const platforms = ['facebook', 'instagram', 'google', 'tiktok', 'telegram', 'youtube', 'viber', 'whatsapp'];
    const qPlats = platforms.filter((p) => q.includes(p));
    if (qPlats.length > 0 && !qPlats.some((p) => c.includes(p))) {
      if (platforms.some((p) => !qPlats.includes(p) && c.includes(p))) return true;
    }
    const shapes = [
      ['квадрат', 'square'],
      ['прямокут', 'прямоугол', 'rect'],
      ['кругл', 'round'],
    ];
    for (const grp of shapes) {
      if (grp.some((w) => q.includes(w))) {
        const otherShape = shapes.filter((g) => g !== grp).some((g) => g.some((w) => c.includes(w)));
        if (otherShape && !grp.some((w) => c.includes(w))) return true;
      }
    }
    return false;
  }

  async function findAndOpenProduct(productQuery) {
    // Zakupka folder-view -> switch to «Всі товари» tab first (safe against active-tab loop!)
    const tabSwitch = await ensureZakupkaAllProductsTab();
    if (tabSwitch && tabSwitch.need_navigate) return tabSwitch;

    await waitForCatalogHydration(4000);

    const pickBest = (rows) => {
      let best = null;
      let bestScore = 0;
      for (const r of rows) {
        if (hasConflictingVariant(r.title, productQuery)) continue;
        const sTitle = scoreMatch(r.title, productQuery);
        const sSku = r.sku && scoreMatch(r.sku, productQuery) >= 90 ? 100 : 0;
        const sc = Math.max(sTitle, sSku);
        if (sc > bestScore) {
          bestScore = sc;
          best = r;
        }
      }
      return bestScore >= 60 ? best : null;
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
      const rawHref = String(nextBtn.getAttribute('href') || '').trim();
      if (nextBtn.tagName === 'A' && rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:') && nextBtn.href !== window.location.href) {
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

  function findPromSpecCard() {
    const headings = queryAllDeep('h2, h3, h4, div, span, p');
    for (const h of headings) {
      if (!isVisible(h) || isOutsideMainForm(h) || h.children.length > 3) continue;
      const t = (h.innerText || h.textContent || '').replace(/\s+/g, ' ').trim();
      if (/^характеристики\s+категор/i.test(t) && t.length <= 50) {
        let cur = h.parentElement;
        for (let d = 0; d < 5 && cur && cur !== document.body; d++) {
          if (cur.getBoundingClientRect().height >= 120) return cur;
          cur = cur.parentElement;
        }
      }
    }
    return null;
  }

  function countVisibleSpecControls(root) {
    if (!root) return 0;
    return Array.from(root.querySelectorAll('input:not([type="hidden"]), select, [role="combobox"], [role="button"], button')).filter(
      (x) => isVisible(x)
    ).length;
  }

  async function expandPromSpecAccordions() {
    const specCard = findPromSpecCard();
    const scope = specCard || document;
    const hdrRx = /^(основні|основные|додаткові\s+характеристики|дополнительные\s+характеристики|рекомендовані\s+характеристики|екран|дисплей|пам['ʼ’]ять|память|процесор|процессор|камера|зв['ʼ’]язок|связь|живлення|питание|корпус|габаритні\s+розміри|комплектація|матеріали|додаткові\s+функції|загальні|общие|фізичні|інтерфейси|бездротові|підключення|сумісність)$/i;
    const triggers = Array.from(scope.querySelectorAll('button, div, span, h3, h4, a')).filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
      if (el.closest && el.closest('[class*="custom" i]') && /користувацьк/i.test((el.closest('section, div') && el.closest('section, div').textContent) || '')) return false;
      const rawT = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!rawT || rawT.length > 55) return false;
      const t = rawT.replace(/^[›>v▾▼▸►▶⌄⌃‹<\-\+\s]+/, '').trim();
      return hdrRx.test(t);
    });
    for (const tr of triggers) {
      const ariaExp = tr.getAttribute('aria-expanded');
      if (ariaExp === 'true') continue;
      // Check BOTH parent AND nextElementSibling for already-visible controls (so open `Основні` is NEVER collapsed!)
      const parent = tr.parentElement;
      const nextSib = tr.nextElementSibling;
      const visInNext = nextSib && isVisible(nextSib) ? countVisibleSpecControls(nextSib) : 0;
      const visInParent = parent
        ? Array.from(parent.querySelectorAll('input:not([type="hidden"]), select, button, [role="combobox"], [role="button"]')).filter(
            (x) => x !== tr && !tr.contains(x) && isVisible(x)
          ).length
        : 0;
      if (visInNext >= 1 || visInParent >= 2) continue;

      const beforeH = specCard ? specCard.getBoundingClientRect().height : document.documentElement.scrollHeight;
      const beforeCtrl = countVisibleSpecControls(specCard || document.body);
      agentClick(tr, { allowNavigation: false });
      await sleep(280);
      const afterH = specCard ? specCard.getBoundingClientRect().height : document.documentElement.scrollHeight;
      const afterCtrl = countVisibleSpecControls(specCard || document.body);
      // Shrink-revert guard: if clicking accidentally COLLAPSED a previously open section, re-click to restore it!
      if (afterCtrl < beforeCtrl || afterH < beforeH - 40) {
        agentClick(tr, { allowNavigation: false });
        await sleep(220);
      }
    }
  }

  function findTitleInput(lang = 'uk') {
    const inputs = queryAllDeep('input[type="text"], input:not([type]), textarea').filter(
      (el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el)
    );
    const excludeTitleRx = /(meta|мета|seo|sku|артикул|brand|бренд|виробник|производитель|пошук|поиск|search|ціна|цена|price|опт|wholesale|залиш|stock|опис|описан|desc|груп|папк|характер|категор|коментар)/i;
    if (lang === 'uk') {
      const ppUk = inputs.find((el) => String(el.name || '').toLowerCase() === 'pp_uk');
      if (ppUk) return ppUk;
      return (
        inputs.find((el) => /(назва.*україн|назва\s*\(ua\)|name_uk|title_uk|name_ua|title_ua)/i.test(getFieldLabel(el)) && !excludeTitleRx.test(getFieldLabel(el))) ||
        inputs.find((el) => /(назва\s*позиц|назва\s*товар|вкажіть\s*назву|наприклад,|\bназва\b|\btitle\b|\bname\b)/i.test(getFieldLabel(el)) && !/(російськ|русск|_ru\b|\[ru\]|\(ru\)|\(рос\)|\(рус\))/i.test(getFieldLabel(el)) && !excludeTitleRx.test(getFieldLabel(el))) ||
        null
      );
    }
    const hasPpUk = inputs.some((el) => String(el.name || '').toLowerCase() === 'pp_uk');
    if (hasPpUk) {
      const ppRu = inputs.find((el) => String(el.name || '').toLowerCase() === 'pp');
      if (ppRu) return ppRu;
    }
    return (
      inputs.find((el) => /(назва.*російськ|название.*рус|наименование|назва\s*\(ru\)|назва\s*\(рос\)|name_ru|title_ru|data-lang="ru")/i.test(getFieldLabel(el)) && !excludeTitleRx.test(getFieldLabel(el))) || null
    );
  }

  function getDeepEditorHeading(el) {
    let cur = el;
    for (let d = 0; d < 8 && cur && cur !== document.body; d++) {
      const prev = cur.previousElementSibling;
      if (prev && !prev.querySelector('iframe, textarea')) {
        const pt = (prev.innerText || prev.textContent || '').replace(/\s+/g, ' ').trim();
        if (pt && pt.length <= 90 && /(опис|описан|україн|російськ|русск|description)/i.test(pt)) return pt;
      }
      const lbl = cur.querySelector && cur.querySelector('label, h3, h4, h5, [class*="label" i]');
      if (lbl && !lbl.contains(el)) {
        const lt = (lbl.innerText || lbl.textContent || '').replace(/\s+/g, ' ').trim();
        if (lt && lt.length <= 90 && /(опис|описан|україн|російськ|русск|description)/i.test(lt)) return lt;
      }
      cur = cur.parentElement;
    }
    return getFieldLabel(el);
  }

  async function revealZakupkaRuDescriptionIfHidden() {
    const ruToggle = queryAllDeep('label, input[type="checkbox"]').find((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      const txt = el.tagName === 'INPUT' ? getFieldLabel(el) : (el.innerText || el.textContent || '');
      return /опис\s*\(російськ|описание\s*\(русск/i.test(txt);
    });
    if (ruToggle) {
      const cb = ruToggle.tagName === 'INPUT' ? ruToggle : ruToggle.querySelector('input[type="checkbox"]');
      if (cb && !cb.checked) {
        setCheckboxState(cb, true);
        await sleep(300);
      }
    }
  }

  function findDescriptionEditor(lang = 'uk') {
    const titleUk = findTitleInput('uk');
    const titleRu = findTitleInput('ru');
    const cands = queryAllDeep('textarea, [contenteditable="true"], iframe').filter((el) => {
      if (el === titleUk || el === titleRu || !isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.tagName === 'IFRAME') {
        try { return Boolean(el.contentDocument && el.contentDocument.body && (el.contentDocument.body.isContentEditable || el.contentDocument.designMode === 'on' || /cke|tiny|editor/i.test((el.getAttribute('class') || '') + ' ' + (el.id || '')))); } catch (_e) { return false; }
      }
      return !el.disabled && !el.readOnly;
    });
    const descOnly = cands.filter((el) => {
      const lbl = getDeepEditorHeading(el) + ' ' + getFieldLabel(el);
      if (/(meta|мета|пошуков|keyword|ключ|нотатк|note|інструкц|инструкц|seo|тег)/i.test(lbl)) return false;
      return el.tagName === 'IFRAME' || el.isContentEditable || /(опис|описан|description|desc)/i.test(lbl) || el.getBoundingClientRect().height >= 70;
    });
    const ruRx = /(російськ|русск|_ru\b|\[ru\]|\(\s*ru\s*\)|\(\s*рос\s*\)|data-lang="ru"|-ru\b)/i;
    const ukRx = /(українськ|украинск|_uk\b|_ua\b|\[uk\]|\[ua\]|\(\s*u[ka]\s*\)|data-lang="uk"|-uk\b)/i;
    if (lang === 'ru') {
      return descOnly.find((el) => ruRx.test(getDeepEditorHeading(el) + ' ' + getFieldLabel(el) + ' ' + (el.id || '') + ' ' + (el.name || ''))) || (descOnly.length >= 2 ? descOnly[1] : null);
    }
    return descOnly.find((el) => ukRx.test(getDeepEditorHeading(el) + ' ' + getFieldLabel(el) + ' ' + (el.id || '') + ' ' + (el.name || ''))) || descOnly[0] || null;
  }

  function findPriceInput() {
    const inputs = queryAllDeep('input[type="text"], input[type="number"], input:not([type])').filter(
      (el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el)
    );
    const exRx = /(опт|wholesale|стар|old|зниж|скид|націнк|мінімальн|from|від\b|от\b|кільк|колич|qty|залиш|остат|stock|пошук|поиск)/i;
    const direct = inputs.find((el) => {
      const lbl = getFieldLabel(el);
      return /(роздрібна\s*ціна|ціна|цена|\bprice\b|вартість)/i.test(lbl) && !exRx.test(lbl);
    });
    if (direct) return direct;
    // Prom.ua `Роздрібна ціна` label-walker fallback
    const pLbl = queryAllDeep('label, div, span').find(
      (el) => isVisible(el) && !isOutsideMainForm(el) && el.children.length <= 2 && /^роздрібна\s*ціна/i.test((el.innerText || '').trim())
    );
    if (pLbl && pLbl.parentElement) {
      const near = pLbl.parentElement.querySelector('input[type="text"], input[type="number"], input:not([type])');
      if (near && isVisible(near) && !near.disabled) return near;
    }
    return null;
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
    let availOk = false;

    // 1. Native <select>
    const sel = queryAllDeep('select').find((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && /(наявніст|наличи|avail|presence|stock)/i.test(getFieldLabel(el)));
    if (sel) {
      const opt = Array.from(sel.options).find((o) => matchesAvail(o.textContent, targetStatus) || matchesAvail(o.value, targetStatus));
      if (opt) { setNativeValue(sel, opt.value); availOk = true; }
    }
    // 2. Segmented buttons / radio buttons (ONLY if >=2 distinct availability statuses exist on page — prevents hijacking Prom dropdown!)
    if (!availOk) {
      const btns = queryAllDeep('button, label, [role="radio"], [role="button"]').filter(
        (el) => isVisible(el) && !isOutsideMainForm(el) && !hasRightChevron(el) && (el.innerText || '').trim().length <= 36
      );
      const distinctStatuses = new Set();
      for (const b of btns) {
        if (matchesAvail(b.innerText, 'in_stock')) distinctStatuses.add('in_stock');
        if (matchesAvail(b.innerText, 'on_order')) distinctStatuses.add('on_order');
        if (matchesAvail(b.innerText, 'out_of_stock')) distinctStatuses.add('out_of_stock');
      }
      if (distinctStatuses.size >= 2) {
        const hit = btns.find((el) => matchesAvail(el.innerText, targetStatus));
        if (hit) {
          const r = hit.tagName === 'LABEL' ? hit.querySelector('input[type="radio"]') : null;
          if (r) setRadioChecked(r);
          else agentClick(hit, { allowNavigation: false });
          availOk = true;
        }
      }
    }
    // 3. Prom.ua / React Portal Dropdown (`Наявність` label-walker FIRST, then general dropdown scan!)
    if (!availOk) {
      const readTxt = (el) => String(el.tagName === 'INPUT' ? el.value : el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      let dd = null;
      const avLbl = queryAllDeep('label, div, span').find(
        (el) => isVisible(el) && !isOutsideMainForm(el) && el.children.length <= 2 && /^(наявність|наличие)\s*[?*]?$/i.test((el.innerText || '').replace(/\s+/g, ' ').trim())
      );
      if (avLbl && avLbl.parentElement) {
        dd = Array.from(avLbl.parentElement.querySelectorAll('button, [role="combobox"], [role="button"], [tabindex], input[readonly], div')).find((el) => {
          if (el === avLbl || avLbl.contains(el) || !isVisible(el)) return false;
          const r = el.getBoundingClientRect();
          if (r.height < 22 || r.height > 72 || r.width < 60) return false;
          const t = readTxt(el);
          return t.length <= 42 && (matchesAvail(t, 'in_stock') || matchesAvail(t, 'on_order') || matchesAvail(t, 'out_of_stock'));
        }) || null;
      }
      if (!dd) {
        dd = queryAllDeep('button, [role="combobox"], [role="button"], [tabindex], input[readonly], div').find((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          const r = el.getBoundingClientRect();
          if (r.height < 22 || r.height > 72 || r.width < 60) return false;
          if (el.tagName === 'DIV' && !hasRightChevron(el) && !el.getAttribute('role') && !el.getAttribute('tabindex')) return false;
          const t = readTxt(el);
          return t.length <= 40 && (matchesAvail(t, 'in_stock') || matchesAvail(t, 'on_order') || matchesAvail(t, 'out_of_stock'));
        });
      }
      if (dd) {
        try { dd.scrollIntoView({ behavior: 'instant', block: 'center' }); } catch (_s) {}
        if (matchesAvail(readTxt(dd), targetStatus)) {
          availOk = true;
        } else {
          const before = snapshotPopups();
          agentClick(dd, { allowNavigation: false });
          let optHit = null;
          const end = Date.now() + 1400;
          while (Date.now() < end) {
            await sleep(140);
            const opts = collectPortalOptions(dd, before);
            optHit = opts.find((o) => matchesAvail(o.innerText || o.textContent, targetStatus));
            if (optHit) break;
          }
          if (!optHit) {
            // Retry clicking inner button/svg if outer div didn't open React portal
            const inner = dd.querySelector('button, input, svg');
            if (inner) {
              agentClick(inner, { allowNavigation: false });
              await sleep(320);
              optHit = collectPortalOptions(dd, before).find((o) => matchesAvail(o.innerText || o.textContent, targetStatus));
            }
          }
          if (optHit) {
            agentClick(optHit, { allowNavigation: false });
            await sleep(280);
            if (!matchesAvail(readTxt(dd), targetStatus) && optHit.parentElement) {
              agentClick(optHit.parentElement, { allowNavigation: false });
              await sleep(250);
            }
            availOk = matchesAvail(readTxt(dd), targetStatus);
          }
        }
      }
    }

    // Fill preorder days (`Дні` / `Термін доставки`) with strict clear-before-write & honest `days_ok` reporting!
    let daysOk = preorderDays === undefined || preorderDays === null;
    if (targetStatus === 'on_order' && preorderDays !== undefined && preorderDays !== null) {
      await sleep(350);
      const daysStr = String(Math.max(1, Math.min(90, parseInt(preorderDays, 10) || 3)));
      let dniInp =
        queryAllDeep('input[type="text"], input[type="number"], input:not([type])').find((el) => {
          if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
          const lbl = getFieldLabel(el);
          return /(термін\s*(достав|виготовл)|срок\s*(достав|изготовл)|delivery_days|preorder_days|(?:^|[\s:])(?:дні|дни|днів|дней)(?:$|[\s:?*]))/i.test(lbl) && !/(гарант|цін|цен|price|залиш|stock)/i.test(lbl);
        }) || null;
      // Direct Prom.ua `Дні` label-walker fallback
      if (!dniInp) {
        const dLbl = queryAllDeep('label, div, span').find(
          (el) => isVisible(el) && !isOutsideMainForm(el) && el.children.length <= 2 && /^(дні|дни|термін\s*достав)/i.test((el.innerText || '').replace(/\s+/g, ' ').trim())
        );
        if (dLbl && dLbl.parentElement) {
          const near = dLbl.parentElement.querySelector('input[type="text"], input[type="number"], input:not([type])');
          if (near && isVisible(near) && !near.disabled) dniInp = near;
        }
      }
      if (dniInp) {
        await clearAndSetText(dniInp, daysStr);
        daysOk = String(dniInp.value || '').trim() === daysStr;
      } else {
        daysOk = false;
      }
    }
    return { availability_ok: availOk, days_ok: daysOk };
  }

  async function applyVisibility(vis) {
    const v = String(vis || '').toLowerCase();
    const rx = /draft|чернет|чернов/.test(v)
      ? /^(чернетка|черновик|не\s*опублікований|draft)$/i
      : /hid|прихов|скрит|скрыт/.test(v)
      ? /^(прихований|скрытый|hidden)$/i
      : /^(опубліковано|опублікований|опубликовано|активний|активный|відображається|published)$/i;
    const el = queryAllDeep('label, span, [role="radio"], button').find((n) => isVisible(n) && !isOutsideMainForm(n) && n.children.length <= 2 && rx.test((n.innerText || '').trim()));
    if (!el) return false;
    const r = (el.querySelector && el.querySelector('input[type="radio"]')) || (el.closest && el.closest('label') && el.closest('label').querySelector('input[type="radio"]'));
    if (r) setRadioChecked(r);
    else agentClick(el, { allowNavigation: false });
    await sleep(160);
    return true;
  }

  async function applyKeywords(lang, spec) {
    const mode = typeof spec === 'object' && !Array.isArray(spec) ? String(spec.mode || 'add').toLowerCase() : 'add';
    const items = Array.isArray(spec) ? spec : Array.isArray(spec && spec.items) ? spec.items : String(spec || '').split(/[,;\n]+/).map((s) => s.trim()).filter(Boolean);

    const findKwInputs = () =>
      queryAllDeep('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]), textarea').filter((el) => {
        if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
        const lbl = getFieldLabel(el);
        return !/(meta|мета)/i.test(lbl) && /(пошуков[а-яіїєґё]*\s*запит|поисков[а-яіїєґё]*\s*запрос|ключов[а-яіїєґё]*\s*слов|ключев[а-яіїєґё]*\s*слов|keyword|тег|\btags?\b|додайте\s*не\s*менше)/i.test(lbl);
      });

    let kwInputs = findKwInputs();
    // Prom.ua lazy tag boxes: click placeholder `<div>` ("Додайте не менше 8 запитів...") to mount `<input>`!
    if (!kwInputs.length) {
      const lazyBox = queryAllDeep('div, span').find(
        (el) => isVisible(el) && !isOutsideMainForm(el) && /додайте\s+не\s+менше|додайте\s+пошуков/i.test((el.innerText || '').trim())
      );
      if (lazyBox) {
        agentClick(lazyBox, { allowNavigation: false });
        await sleep(250);
        kwInputs = findKwInputs();
      }
    }
    if (!kwInputs.length) return false;
    const ruRx = /(російськ|русск|_ru\b|\(\s*ru\s*\)|\(\s*рос\s*\))/i;
    const target = lang === 'ru' ? (kwInputs.find((e) => ruRx.test(getFieldLabel(e))) || kwInputs[1]) : (kwInputs.find((e) => !ruRx.test(getFieldLabel(e))) || kwInputs[0]);
    if (!target) return false;

    const parentBox = target.closest('[class*="tag" i], [class*="chip" i], [class*="keyword" i]') || (target.parentElement && target.parentElement.parentElement) || target.parentElement;
    if ((mode === 'replace' || mode === 'clear') && parentBox) {
      const closeBtns = Array.from(parentBox.querySelectorAll('button, span, svg')).filter((b) => {
        if (!isVisible(b) || b === target) return false;
        const t = (b.innerText || b.getAttribute('aria-label') || '').trim();
        const cls = String(b.getAttribute('class') || '');
        return /^[×✕xX]$/.test(t) || /remove|delete|close/i.test(`${b.getAttribute('aria-label') || ''} ${cls}`);
      });
      for (const cb of closeBtns) {
        agentClick(cb, { allowNavigation: false });
        await sleep(50);
      }
      if (target.tagName === 'TEXTAREA' || target.tagName === 'INPUT') await clearAndSetText(target, '');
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
      const list = items.slice(0, 30);
      // Probe first keyword with Enter: if input clears, it's a chip box (Prom/Shafa); if NOT, it's a plain comma-separated input (Zakupka/Horoshop)!
      setSearchValue(target, list[0]);
      await sleep(60);
      const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
      target.dispatchEvent(new win.KeyboardEvent('keydown', ev));
      target.dispatchEvent(new win.KeyboardEvent('keypress', ev));
      target.dispatchEvent(new win.KeyboardEvent('keyup', ev));
      await sleep(110);
      if (String(target.value || '').trim() !== '') {
        // Plain text input (did not convert to chip on Enter) -> join with commas!
        await clearAndSetText(target, list.join(', '));
        return true;
      }
      for (const kw of list.slice(1)) {
        setSearchValue(target, kw);
        await sleep(50);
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
    const candidates = queryAllDeep('label, div, span, td, p, dt').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
      if (el.tagName !== 'LABEL' && el.querySelector && el.querySelector('input:not([type="hidden"]), select, textarea, button, [role="combobox"], [role="button"]')) {
        return false;
      }
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 90) return false;
      const sc = scoreMatch(t, targetNorm);
      return sc >= 75;
    });
    // Prefer exact matches and closer length over partial substrings ("Тип" vs "Тип живлення")
    const rankLbl = (el) => {
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      if (t === targetNorm) return 200;
      const sc = scoreMatch(t, targetNorm);
      const lenPen = Math.min(20, Math.abs(t.length - targetNorm.length));
      return sc - lenPen;
    };
    candidates.sort((a, b) => rankLbl(b) - rankLbl(a));
    for (const lblEl of candidates) {
      if (lblEl.tagName === 'LABEL' && lblEl.querySelector('input[type="checkbox"], input[type="radio"]')) {
        return { labelEl: lblEl, rowEl: lblEl };
      }
      let row = lblEl.parentElement;
      for (let d = 0; d < 4 && row && row !== document.body; d++) {
        if (/^(FORM|MAIN|SECTION|TABLE|TBODY)$/.test(row.tagName)) break;
        const stdCtrl = row.querySelector('input:not([type="hidden"]), select, [role="combobox"], [role="button"], button');
        // ALSO recognize Prom.ua hashed-class custom dropdown <div> (no role attribute!)
        const promDdCtrl = !stdCtrl
          ? Array.from(row.querySelectorAll('div')).find(
              (dv) => dv !== lblEl && !lblEl.contains(dv) && isVisible(dv) && (hasRightChevron(dv) || /^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано)/i.test((dv.innerText || '').trim()))
            )
          : null;
        const ctrl = stdCtrl || promDdCtrl;
        if (ctrl && !lblEl.contains(ctrl)) {
          const r = row.getBoundingClientRect();
          if (r.height <= 260) return { labelEl: lblEl, rowEl: row };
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
      const trashBtn = Array.from(rowEl.querySelectorAll('button, [role="button"], span, svg')).find((el) => {
        if (!isVisible(el) || labelEl.contains(el)) return false;
        const r = el.getBoundingClientRect();
        const rr = rowEl.getBoundingClientRect();
        const cls = String(el.getAttribute('class') || '');
        const aria = `${el.getAttribute('aria-label') || ''} ${el.getAttribute('title') || ''} ${el.getAttribute('data-qaid') || ''} ${cls}`;
        if (/chevron|arrow|caret|help|info|question|plus/i.test(aria)) return false;
        if (el.closest && el.closest('[role="combobox"]')) return false;
        return /trash|delete|remove|clear|видал|очист/i.test(aria) || (r.right >= rr.right - 44 && r.width <= 38 && r.height <= 38 && (el.tagName.toLowerCase() === 'svg' || el.querySelector('svg')));
      });
      if (trashBtn) {
        agentClick(trashBtn.closest('button, [role="button"]') || trashBtn, { allowNavigation: false });
        await sleep(240);
        return true;
      }
      const chipXs = Array.from(rowEl.querySelectorAll('button, span')).filter((b) => isVisible(b) && /^[×✕]$/.test((b.innerText || '').trim()));
      if (chipXs.length > 0) {
        for (const x of chipXs) { agentClick(x, { allowNavigation: false }); await sleep(80); }
        return true;
      }
      const cb = rowEl.querySelector('input[type="checkbox"]');
      if (cb) { setCheckboxState(cb, false); return true; }
      const inp = rowEl.querySelector('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])');
      if (inp && isVisible(inp)) { await clearAndSetText(inp, ''); return true; }
      const sel = rowEl.querySelector('select');
      if (sel && isVisible(sel)) { setNativeValue(sel, ''); return true; }
      return false;
    }

    // B. Checkbox (`Власне виробництво`, `[role="switch"]`, CSS-hidden checkbox inside `<label>`)
    const cb = rowEl.querySelector('input[type="checkbox"]');
    if (cb && !rowEl.querySelector('select') && !hasRightChevron(rowEl)) {
      const want = rawValue === true || /^(true|1|yes|так|да|включити|увімкнути|поставити)$/i.test(String(rawValue).trim());
      if (Boolean(cb.checked) !== want && labelEl.tagName === 'LABEL' && !isVisible(cb)) {
        agentClick(labelEl, { allowNavigation: false });
        await sleep(100);
      }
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

    // D. Prom `[+]` Multiselect Popover (supports BOTH text `+` AND SVG-only `+` buttons!)
    const plusBtn = Array.from(rowEl.querySelectorAll('button, [role="button"], div, span')).find((el) => {
      if (!isVisible(el) || labelEl.contains(el)) return false;
      const t = (el.innerText || el.textContent || '').trim();
      const r = el.getBoundingClientRect();
      if (r.width > 48 || r.height > 48) return false;
      if (t === '+' || t === '＋') return true;
      const aria = `${el.getAttribute('aria-label') || ''} ${el.getAttribute('title') || ''} ${el.getAttribute('data-qaid') || ''}`;
      return /add|plus|додат/i.test(aria) && Boolean(el.querySelector('svg'));
    });
    if (plusBtn) {
      const wantedList = Array.isArray(rawValue)
        ? rawValue.map((x) => String(x || '').trim()).filter(Boolean)
        : String(rawValue).split(/\s*(?:\|\||,|;)\s*/).map((s) => s.trim()).filter(Boolean);
      const beforePop = new Set(Array.from(document.querySelectorAll('input, label, div, span, li, button, [role="checkbox"], [role="option"]')));
      agentClick(plusBtn, { allowNavigation: false });
      await sleep(380);
      const popSearch = Array.from(document.querySelectorAll('input[type="text"], input[type="search"], input:not([type])')).find(
        (i) => !beforePop.has(i) && isVisible(i)
      );
      let pickedAny = 0;
      for (const want of wantedList) {
        const findCbOption = () => {
          const cbs = Array.from(document.querySelectorAll('input[type="checkbox"], [role="checkbox"], [role="option"]')).filter((c) => !beforePop.has(c));
          for (const c of cbs) {
            const lbl = c.tagName === 'INPUT' ? (c.closest('label') || c.parentElement) : c;
            const txt = (lbl && (lbl.innerText || lbl.textContent) || '').replace(/\s+/g, ' ').trim();
            if (scoreMatch(txt, want) >= 75) return { el: lbl && isVisible(lbl) ? lbl : c, cb: c.tagName === 'INPUT' ? c : null };
          }
          return null;
        };
        let hit = findCbOption();
        if (!hit && popSearch) {
          setSearchValue(popSearch, want);
          const pollEnd = Date.now() + 1000;
          while (Date.now() < pollEnd && !hit) {
            await sleep(160);
            hit = findCbOption();
          }
        }
        if (hit) {
          if (hit.cb) {
            if (!hit.cb.checked) {
              agentClick(hit.el, { allowNavigation: false });
              await sleep(100);
              if (!hit.cb.checked) setCheckboxState(hit.cb, true);
            }
          } else {
            agentClick(hit.el, { allowNavigation: false });
            await sleep(100);
          }
          pickedAny++;
        }
      }
      if (popSearch && popSearch.value) {
        setSearchValue(popSearch, '');
        await sleep(120);
      }
      const savePopBtn = Array.from(document.querySelectorAll('button, [role="button"]')).find(
        (b) => !beforePop.has(b) && isVisible(b) && /^(зберегти|сохранить|застосувати|применить|додати|добавить|обрати|выбрать|готово|ok)/i.test((b.innerText || '').trim())
      );
      if (pickedAny > 0 && savePopBtn) {
        agentClick(savePopBtn, { allowNavigation: false });
        await sleep(300);
        return true;
      }
      // If auto-apply popover (no Save button), click neutral corner instead of Escape so selections aren't discarded!
      if (pickedAny > 0) {
        try { document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, clientX: 5, clientY: 5 })); } catch (_e) {}
        await sleep(180);
        return true;
      }
      closePopup(plusBtn);
      return false;
    }

    // E. Custom React/Portal Dropdown (`Оберіть значення ⌄`)
    const ddTrigger = Array.from(rowEl.querySelectorAll('[role="combobox"], [role="button"], button, div')).find((el) => {
      if (!isVisible(el) || labelEl.contains(el)) return false;
      const r = el.getBoundingClientRect();
      return r.width >= 70 && r.height >= 24 && r.height <= 68 && (hasRightChevron(el) || el.getAttribute('role') === 'combobox' || el.getAttribute('role') === 'button');
    });
    if (ddTrigger) {
      const targetStr = String(Array.isArray(rawValue) ? rawValue[0] : rawValue).trim();
      const trigRect = ddTrigger.getBoundingClientRect();
      const before = snapshotPopups();
      agentClick(ddTrigger, { allowNavigation: false });
      await sleep(320);
      // Proximity-checked popup search input (NEVER touches Product Title or faraway inputs!)
      const searchInp = Array.from(document.querySelectorAll('input[type="text"], input[type="search"], input:not([type])')).find(
        (i) => !before.has(i) && i !== ddTrigger && isVisible(i) && !i.closest('#__cartoapp_agent_hud, aside, nav, header') && Math.abs(i.getBoundingClientRect().top - trigRect.top) < 560
      );
      let opts = collectPortalOptions(ddTrigger, before);
      let best = null, bestSc = 0;
      for (const o of opts) {
        const sc = scoreMatch(o.innerText || o.textContent, targetStr);
        if (sc > bestSc) { bestSc = sc; best = o; }
      }
      if ((!best || bestSc < 65) && searchInp) {
        setSearchValue(searchInp, targetStr);
        const pollEnd = Date.now() + 1200;
        while (Date.now() < pollEnd) {
          await sleep(160);
          opts = collectPortalOptions(ddTrigger, before);
          for (const o of opts) {
            const sc = scoreMatch(o.innerText || o.textContent, targetStr);
            if (sc > bestSc) { bestSc = sc; best = o; }
          }
          if (best && bestSc >= 65) break;
        }
      }
      if (best && bestSc >= 60) {
        const clickTarget = best.closest('[role="option"], li, button') || best;
        agentClick(clickTarget, { allowNavigation: false });
        await sleep(250);
        return true;
      }
      closePopup(ddTrigger);
      return false;
    }

    // F. Plain Text / Number <input> (incl. Autocomplete like Zakupka `Країна виробник` — NO blur before picking!)
    const inp = Array.from(rowEl.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), textarea')).find(
      (i) => isVisible(i) && !i.disabled && !i.readOnly
    );
    if (inp) {
      const targetStr = String(Array.isArray(rawValue) ? rawValue[0] : rawValue).trim();
      const before = snapshotPopups();
      // Type with setSearchValue FIRST (keeps focus so Zakupka autocomplete popup stays open!)
      setSearchValue(inp, '');
      await sleep(60);
      setSearchValue(inp, targetStr);
      let acHit = null;
      const pollEnd = Date.now() + 900;
      while (Date.now() < pollEnd) {
        await sleep(160);
        const acOpts = collectPortalOptions(inp, before);
        let bestSc = 0;
        for (const o of acOpts) {
          const sc = scoreMatch(o.innerText || o.textContent, targetStr);
          if (sc > bestSc) { bestSc = sc; acHit = o; }
        }
        if (acHit && bestSc >= 65) break;
        acHit = null;
      }
      if (acHit) {
        agentClick(acHit, { allowNavigation: false });
        await sleep(180);
      } else {
        // Plain text/number field (no autocomplete appeared): commit with full clearAndSetText
        await clearAndSetText(inp, targetStr);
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
    const excludeRx = /(переглянути|предварительный\s+просмотр|перейти\s+до\s+списку|перейти\s+к\s+списку|перегляд\s+позиції|копіювати|скасувати|відміна|отмена|назад|вийти\s+без|выйти\s+без|папк|folder|оптов|wholesale|характер)/i;
    const patterns =
      marketplace === 'prom' || marketplace === 'bigl'
        ? [/^зберегти\s+зміни$/i, /^сохранить\s+изменения$/i, /^зберегти$/i, /^сохранить$/i, /зберегти|сохранить/i]
        : marketplace === 'rozetka'
        ? [/відправити\s+на\s+модерац/i, /отправить\s+на\s+модерац/i, /^зберегти$/i, /^сохранить$/i, /зберегти|сохранить/i]
        : marketplace === 'horoshop'
        ? [/зберегти\s+та\s+вийти/i, /сохранить\s+и\s+выйти/i, /^зберегти$/i, /^сохранить$/i, /зберегти|сохранить/i]
        : [/^зберегти\s+зміни$/i, /^зберегти$/i, /^сохранить$/i, /зберегти\s+та\s+(закрити|вийти)/i, /^опублікувати$/i, /^опубликовать$/i, /^додати\s+(товар|оголошення)$/i, /^добавить\s+(товар|объявление)$/i, /зберегти|сохранить|опублікувати|опубликовать/i];
    for (const rx of patterns) {
      const hit = btns.find((b) => {
        const t = (b.innerText || b.value || '').replace(/\s+/g, ' ').trim();
        return t && t.length <= 50 && !excludeRx.test(t) && !STANDALONE_EXIT_RX.test(t) && rx.test(t);
      });
      if (hit) return hit;
    }
    return btns.find((b) => b.type === 'submit' && !excludeRx.test((b.innerText || b.value || '').trim())) || null;
  }

  async function confirmModalIfOpen(allowDeleteVerb = false) {
    const dangerModalRx = /(без\s+збереження|без\s+сохранения|вийти\s+без|выйти\s+без|покинути\s+сторінк|покинуть\s+страниц|оновіть\s+пакет|оплат[аи]|тариф|вибір\s+рубрик|вибір\s+папк|выбор\s+рубрик)/i;
    const btnRx = allowDeleteVerb
      ? /^(видалити|удалить|delete|так|да|підтвердити|подтвердить|ок|ok|yes|confirm)$/i
      : /^(так|да|зберегти|сохранить|опублікувати|опубликовать|продовжити|продолжить|підтвердити|подтвердить|ок|ok|yes|confirm|save)$/i;
    const modals = queryAllDeep('[role="dialog"], [role="alertdialog"], [aria-modal="true"], .modal.show, .swal2-popup').filter(
      (m) => isVisible(m) && m !== document.body && !m.closest('#__cartoapp_agent_hud')
    );
    for (const m of modals) {
      const mTxt = (m.innerText || m.textContent || '').replace(/\s+/g, ' ').trim();
      if (!mTxt || mTxt.length > 900 || dangerModalRx.test(mTxt)) continue;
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

  function getNetworkSaveEvidence(sinceTs) {
    try {
      const arr = JSON.parse(document.documentElement.getAttribute('data-carto-net') || '[]');
      const recent = arr.filter((r) => r && Number(r.ts) >= sinceTs - 80);
      if (!recent.length) return 'none';
      const hasErr = recent.some((r) => Number(r.s || r.status) >= 400 || r.b === 'errors');
      const hasStrongOk = recent.some((r) => {
        const st = Number(r.s || r.status || 0);
        return st >= 200 && st < 300 && (r.b === 'id' || r.b === 'ok' || r.b === 'redirect' || r.b === undefined);
      });
      if (hasStrongOk && !hasErr) return 'strong';
      if (hasErr) return 'error';
      if (recent.some((r) => { const st = Number(r.s || r.status || 0); return st >= 200 && st < 300; })) return 'weak';
      return 'none';
    } catch (_e) {
      return 'none';
    }
  }

  function collectValidationErrors() {
    const errs = [];
    const seen = new Set();
    const sel = '[role="alert"], .error, .error-message, .invalid-feedback, .field-error, [class*="error" i], [aria-invalid="true"]';
    for (const el of queryAllDeep(sel)) {
      if (!isVisible(el) || isOutsideMainForm(el)) continue;
      if (el.getAttribute('aria-invalid') === 'true') {
        const lbl = getFieldLabel(el).slice(0, 60);
        if (lbl && !seen.has(lbl)) { seen.add(lbl); errs.push(`Поле з помилкою: ${lbl}`); }
        continue;
      }
      if (el.children.length > 3) continue;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length < 4 || t.length > 180) continue;
      if (/(обов['ʼ’]?язков|обязательн|невірн|неверн|помилк|ошибк|заповн|заполн|має\s+бути|должн|містить\s+слова|некоректн|некорректн|перевищ|превыш)/i.test(t)) {
        if (!seen.has(t)) { seen.add(t); errs.push(t); }
      }
    }
    return errs.slice(0, 6);
  }

  // =========================================================================
  // 6. Scoped Vision Fallback (with Set-of-Mark [N] Badges) + Isolated Self-Learning
  // =========================================================================

  function drawVisionBadges(targets) {
    removeVisionBadges();
    const layer = document.createElement('div');
    layer.id = '__carto_agent_som_layer';
    Object.assign(layer.style, { position: 'fixed', inset: '0', pointerEvents: 'none', zIndex: '2147483645' });
    targets.forEach((el, idx) => {
      try {
        const r = el.getBoundingClientRect();
        const badge = document.createElement('div');
        badge.textContent = String(idx + 1);
        Object.assign(badge.style, {
          position: 'fixed',
          left: `${Math.max(2, Math.round(r.left))}px`,
          top: `${Math.max(2, Math.round(r.top))}px`,
          background: '#2563eb',
          color: '#ffffff',
          fontSize: '11px',
          fontWeight: '700',
          padding: '1px 4px',
          borderRadius: '4px',
          lineHeight: '1.2',
          boxShadow: '0 1px 3px rgba(0,0,0,0.45)',
        });
        layer.appendChild(badge);
      } catch (_e) {}
    });
    document.documentElement.appendChild(layer);
  }

  function removeVisionBadges() {
    const old = document.getElementById('__carto_agent_som_layer');
    if (old) old.remove();
  }

  async function runScopedVisionFallback(goal, marketplace, maxSteps, pendingDesc, compiledLessons) {
    const history = [];
    let lastSig = '';
    for (let step = 0; step < Math.min(maxSteps, 6); step++) {
      if (window.__cartoAppCancelled) break;
      const vh = window.innerHeight || 900;
      const vw = window.innerWidth || 1366;
      const targets = queryAllDeep('input:not([type="hidden"]), select, textarea, button, label, [role="button"], [role="combobox"], [role="option"], [role="checkbox"], [role="radio"], [aria-haspopup], [contenteditable="true"]')
        .filter((el) => {
          if (!isVisible(el) || el.closest('#__cartoapp_agent_hud, #__cartoapp_live_hud, #__carto_agent_som_layer') || isInsideRealSidebar(el)) return false;
          const r = el.getBoundingClientRect();
          return r.bottom >= 0 && r.top <= vh && r.right >= 0 && r.left <= vw;
        })
        .slice(0, 85);
      const map = new Map();
      const elements = targets.map((el, i) => {
        const id = i + 1;
        map.set(id, el);
        const r = el.getBoundingClientRect();
        const val =
          el.tagName === 'SELECT'
            ? ((el.options[el.selectedIndex] && el.options[el.selectedIndex].textContent) || '')
            : el.type === 'checkbox' || el.type === 'radio'
            ? (el.checked ? 'checked' : 'unchecked')
            : String(el.value || el.innerText || '');
        return {
          id,
          tag: el.tagName.toLowerCase(),
          role: el.getAttribute('role') || '',
          type: el.type || '',
          placeholder: String(el.getAttribute('placeholder') || '').slice(0, 50),
          label: getFieldLabel(el).slice(0, 70),
          value: val.replace(/\s+/g, ' ').trim().slice(0, 70),
          x: Math.round(((r.left + r.width / 2) / vw) * 1000),
          y: Math.round(((r.top + r.height / 2) / vh) * 1000),
        };
      });

      // Draw blue Set-of-Mark [N] badges AND hide our HUD so screenshot is 100% unobstructed!
      const hud = document.getElementById('__cartoapp_agent_hud');
      if (hud) hud.style.visibility = 'hidden';
      drawVisionBadges(targets);
      await sleep(60);
      let cap = null;
      try {
        cap = await askBackground({ type: 'VISION_CAPTURE' });
      } finally {
        removeVisionBadges();
        if (hud) hud.style.visibility = '';
      }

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
        viewport: { width: vw, height: vh },
      });
      if (!ask || !ask.ok || ask.status === 'done' || !Array.isArray(ask.actions) || ask.actions.length === 0) break;

      const sig = JSON.stringify(ask.actions.map((a) => [a.action, a.id, a.text, a.x, a.y]));
      if (sig === lastSig) break; // stall breaker
      lastSig = sig;

      let did = 0;
      for (const a of ask.actions.slice(0, 5)) {
        const act = String(a.action || '').toLowerCase();
        if (act === 'wait') {
          await sleep(800);
          history.push('wait');
          did++;
          continue;
        }
        if (act === 'scroll') {
          const isUp = a.direction === 'up' || (a.direction !== 'down' && a.y !== null && a.y !== undefined && Number(a.y) < 450);
          window.scrollBy({ top: isUp ? -460 : 460, behavior: 'instant' });
          history.push(`scroll ${isUp ? 'up' : 'down'}`);
          did++;
          await sleep(250);
          continue;
        }
        if (act === 'press_enter') {
          const ae = document.activeElement || document.body;
          const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
          ae.dispatchEvent(new KeyboardEvent('keydown', ev));
          ae.dispatchEvent(new KeyboardEvent('keyup', ev));
          history.push('press_enter');
          did++;
          await sleep(220);
          continue;
        }
        let el = a.id !== null && a.id !== undefined ? map.get(Number(a.id)) : null;
        if (!el && a.x !== null && a.x !== undefined && a.y !== null && a.y !== undefined) {
          el = document.elementFromPoint(Math.round((Number(a.x) / 1000) * vw), Math.round((Number(a.y) / 1000) * vh));
        }
        if (!el) continue;
        if (act === 'type') {
          if (el.isContentEditable) setRichEditorText(el, a.text || '');
          else await clearAndSetText(el, a.text || '');
          history.push(`type "${String(a.text || '').slice(0, 40)}"`);
          const sel = buildStableSelector(el);
          if (sel) compiledLessons.push({ task_kind: 'edit_field', field_role: getFieldLabel(el).slice(0, 80), selector_hint: sel, action: { op: 'type' }, note: `Vision learned ${sel}` });
          did++;
        } else if (act === 'select') {
          if (el.tagName === 'SELECT') {
            const opt = Array.from(el.options).find((o) => scoreMatch(o.textContent, a.text || '') >= 65);
            if (opt) setNativeValue(el, opt.value);
          } else {
            const before = snapshotPopups();
            agentClick(el, { allowNavigation: false });
            await sleep(320);
            const opt = collectPortalOptions(el, before).find((o) => scoreMatch(o.innerText || o.textContent, a.text || '') >= 65);
            if (opt) agentClick(opt, { allowNavigation: false });
          }
          history.push(`select "${String(a.text || '').slice(0, 40)}"`);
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
    if (!payload._already_searched) {
      const tabSwitch = await ensureZakupkaAllProductsTab();
      if (tabSwitch && tabSwitch.need_navigate) {
        return { ok: true, need_navigate: tabSwitch.need_navigate, is_list_tab: true, items: [], has_next_page: false };
      }
    }
    await waitForCatalogHydration(4500);
    if (payload.search_query && !payload._already_searched) {
      await applyCatalogSearch(payload.search_query);
    }
    const rawRows = extractCatalogRowsFromDom();
    const items = rawRows.map(({ _rowEl, _linkEl, ...clean }) => clean);
    const nextBtn = findNextPaginationControl();
    let nextHref = '';
    if (nextBtn && nextBtn.tagName === 'A') {
      const rawH = String(nextBtn.getAttribute('href') || '').trim();
      if (rawH && !rawH.startsWith('#') && !rawH.toLowerCase().startsWith('javascript:') && nextBtn.href && nextBtn.href.startsWith('http') && nextBtn.href !== window.location.href) {
        nextHref = nextBtn.href;
      }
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
    const beforeSig = extractCatalogRowsFromDom().map((r) => r.id || r.title).slice(0, 3).join('|');
    agentClick(nextBtn, { allowNavigation: true });
    // Poll up to 4.5s for SPA page content to actually mutate
    const end = Date.now() + 4500;
    while (Date.now() < end) {
      await sleep(300);
      const afterSig = extractCatalogRowsFromDom().map((r) => r.id || r.title).slice(0, 3).join('|');
      if (afterSig && afterSig !== beforeSig) break;
    }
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
          if (/^(FORM|MAIN)$/.test(anc.tagName) || anc.querySelector('input[name="pp_uk"], input[name="price"]')) break;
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
      const cls = String(b.getAttribute('class') || '');
      const meta = `${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''} ${b.getAttribute('data-qaid') || ''} ${cls}`;
      return /delete.?all|clear.?all|remove.?all|видалити\s+всі|удалить\s+все/i.test(meta);
    });
    if (headerTrash) {
      agentClick(headerTrash, { allowNavigation: false });
      await sleep(350);
      await confirmModalIfOpen(true);
      await sleep(300);
      return 1;
    }
    // 2. Per-thumbnail remove/×/trash buttons (dispatch mouseover to reveal hover-hidden Prom/Rozetka buttons!)
    for (let pass = 0; pass < 12; pass++) {
      const imgs = getUploadedPhotoImages();
      if (!imgs.length) break;
      let clickedOne = false;
      for (const im of imgs) {
        const card = (im.parentElement && im.parentElement.parentElement && im.parentElement.parentElement.querySelectorAll('img').length === 1)
          ? im.parentElement.parentElement
          : (im.parentElement || im);
        try {
          card.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true }));
          card.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
        } catch (_e) {}
        await sleep(60);
        const delBtn = Array.from(card.querySelectorAll('button, [role="button"], a, span')).find((b) => {
          if (b === im || !isVisible(b)) return false;
          const t = (b.innerText || '').trim();
          const cls = String(b.getAttribute('class') || '');
          const meta = `${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''} ${cls}`;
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

    if (marketplace === 'horoshop') {
      openTabByPatterns([/^фото/i, /^зображен/i, /^изображен/i]);
      await sleep(300);
    }

    const photosBefore = countUploadedPhotos();
    if (String(photoMode || 'add').toLowerCase() === 'replace') {
      showAgentHud('Заміна фото', 'Очищаю старі зображення...', 'info');
      await clearExistingPhotos();
      await sleep(300);
    }

    const baseCount = countUploadedPhotos();
    showAgentHud('Завантаження фото', `Додаю ${list.length} верифікованих фото товару...`, 'info');

    // Check if marketplace uses multiple single-file slot inputs (OLX/Shafa) — skip MAIN_WORLD single-input if so!
    const scopePre = findPhotoSectionRoot();
    const preInputs = (scopePre ? Array.from(scopePre.querySelectorAll('input[type="file"]')) : queryAllDeep('input[type="file"]')).filter((i) => !i.disabled);
    const hasMultiSingleSlots = preInputs.length > 1 && !preInputs.some((i) => i.multiple);

    // Method 1: MAIN-world React/Prom uploader via background.js (wait up to 2.8s for real async thumbnails so we NEVER double-upload!)
    let mainOk = false;
    if (!hasMultiSingleSlots) {
      try {
        const mResp = await askBackground({
          type: 'UPLOAD_PHOTOS_MAIN_WORLD',
          photos: list,
        });
        if (mResp && mResp.ok && Number(mResp.count || 0) > 0) {
          mainOk = true;
          const mEnd = Date.now() + 2800;
          while (Date.now() < mEnd) {
            await sleep(300);
            if (countUploadedPhotos() > baseCount) break;
          }
        }
      } catch (_e) {}
    }

    // Method 2: Direct DOM <input type="file"> DataTransfer + Dropzone fallback (ONLY if Method 1 did not succeed!)
    if (!mainOk || countUploadedPhotos() <= baseCount) {
      const files = [];
      for (let i = 0; i < list.length; i++) {
        const p = list[i];
        try {
          const rawB64 = String(p.b64 || '').replace(/^data:[^;]+;base64,/i, '');
          const bin = atob(rawB64);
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
            try { multiInp.files = dt.files; } catch (_e) {
              try { Object.defineProperty(multiInp, 'files', { value: dt.files, configurable: true }); } catch (_e2) {}
            }
            multiInp.dispatchEvent(new Event('input', { bubbles: true }));
            multiInp.dispatchEvent(new Event('change', { bubbles: true }));
            mainOk = true;
          } else {
            for (let k = 0; k < Math.min(files.length, inputs.length); k++) {
              const dt = new DataTransfer();
              dt.items.add(files[k]);
              try { inputs[k].files = dt.files; } catch (_e) {
                try { Object.defineProperty(inputs[k], 'files', { value: dt.files, configurable: true }); } catch (_e2) {}
              }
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
    // Honest success check: NEVER return ok=true on 3->3 when adding photos!
    const ok = addedDelta > 0 || (String(photoMode).toLowerCase() === 'replace' && photosAfter > 0);
    return {
      ok,
      photos_before: photosBefore,
      photos_after: photosAfter,
      uploaded_count: addedDelta || (ok ? photosAfter : 0),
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
      if (mp === 'zakupka') await revealZakupkaRuDescriptionIfHidden();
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

    // 4. Availability + Preorder Days (honest separate verification of `availability_ok` & `days_ok`!)
    if (ops.availability !== undefined) {
      const avRes = await applyAvailabilityAndDays(ops.availability, ops.preorder_days);
      if (avRes.availability_ok) applied.push(`availability=${ops.availability}`);
      else failed.push('availability');
      if (ops.preorder_days !== undefined && ops.preorder_days !== null) {
        if (avRes.days_ok) applied.push(`preorder_days=${ops.preorder_days}`);
        else failed.push('preorder_days');
      }
    } else if (ops.preorder_days !== undefined) {
      const avRes = await applyAvailabilityAndDays('on_order', ops.preorder_days);
      if (avRes.days_ok) applied.push(`preorder_days=${ops.preorder_days}`);
      else failed.push('preorder_days');
    }

    // 5. Stock Quantity (exclude min_order_qty, wholesale, and specs like "Кількість ядер"!)
    if (ops.stock_quantity !== undefined) {
      const stInp = queryAllDeep('input[type="text"], input[type="number"], input:not([type])').find((el) => {
        if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
        const lbl = getFieldLabel(el);
        if (/(мінімальн|минимальн|опт|wholesale|ядер|sim|камер|порт|роз['ʼ’]?єм|слот|кноп|днів|дней|місяц)/i.test(lbl)) return false;
        return /(залиш|остат|stock_qty|\bstock\b|кількість\s+на\s+склад|количество\s+на\s+склад)/i.test(lbl);
      });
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

    // Persist newly learned agent-only lessons into isolated `chat_agent_lessons` BEFORE save navigation!
    if (compiledLessons.length > 0) {
      await askBackground({
        type: 'SAVE_CHAT_AGENT_LESSON',
        domain: window.location.hostname.replace(/^www\./i, ''),
        marketplace: mp,
        lessons: compiledLessons,
      }).catch(() => {});
    }

    const realVisionEdits = visionHistory.filter((h) => !/^(scroll|wait|stall)\b/i.test(String(h || '')));
    const hadAnyMutation = applied.length > 0 || realVisionEdits.length > 0;

    // 11. Save card cleanly with REAL validation & network error checking (NEVER lie `saved=true` on 4xx/5xx or red errors!)
    let saved = false;
    let needsPromListExit = false;
    let validationErrors = [];
    if (payload.save_after !== false && hadAnyMutation) {
      const saveBtn = findSaveButton(mp);
      if (saveBtn) {
        const clickTs = Date.now();
        const urlBefore = window.location.href;
        suppressBeforeUnload();
        agentClick(saveBtn, { allowNavigation: true });
        let netEv = 'none';
        const waitEnd = Date.now() + 4500;
        while (Date.now() < waitEnd) {
          await sleep(280);
          await confirmModalIfOpen(false);
          netEv = getNetworkSaveEvidence(clickTs);
          if (netEv === 'strong' || netEv === 'error') break;
          if (window.location.href !== urlBefore) { saved = true; break; }
        }
        validationErrors = collectValidationErrors();
        if (netEv === 'error' || validationErrors.length > 0) {
          saved = false;
        } else if (netEv === 'strong' || netEv === 'weak' || window.location.href !== urlBefore) {
          saved = true;
        } else {
          // Classic non-AJAX form with 0 validation errors & 0 HTTP errors
          saved = true;
        }
        if (saved && (mp === 'prom' || mp === 'bigl')) {
          needsPromListExit = true;
        }
      }
    }

    const ok = hadAnyMutation && (payload.save_after === false || saved);
    showAgentHud(
      ok ? 'Правки застосовано!' : validationErrors.length ? 'Помилка валідації при збереженні' : 'Не вдалося застосувати правки',
      validationErrors.length
        ? validationErrors[0]
        : `Змінено: ${applied.length}, пропущено: ${failed.length}${saved ? ' · Збережено' : ''}`,
      ok ? 'ok' : 'warn'
    );
    return {
      ok,
      saved,
      needs_prom_list_exit: Boolean(saved && needsPromListExit),
      url: window.location.href,
      applied,
      failed,
      validation_errors: validationErrors,
      error: validationErrors.length ? `Помилка збереження: ${validationErrors.join('; ')}` : '',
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

      // Method 2: Prom.ua `Дії ⌄` / SVG kebab row action menu -> `Видалити`
      if (!clickedDelete) {
        const actBtn = Array.from(row.querySelectorAll('button, [role="button"], select')).find((b) => {
          if (!isButtonEnabled(b)) return false;
          const meta = `${b.innerText || ''} ${b.getAttribute('aria-label') || ''} ${b.getAttribute('title') || ''} ${b.getAttribute('data-qaid') || ''}`.replace(/\s+/g, ' ').trim();
          return /(дії|действ|action|меню|⋮|\.\.\.)/i.test(meta);
        });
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

      // Wait up to 1.2s for DOM row removal to settle
      let stillThere = true;
      const delEnd = Date.now() + 1200;
      while (Date.now() < delEnd) {
        await sleep(250);
        stillThere = row.isConnected && isVisible(row) && Boolean(findRow());
        if (!stillThere) break;
      }
      if (clickedDelete && !stillThere) {
        deleted.push({ id: hit.id, title: hit.title, url: hit.url });
      } else if (clickedDelete) {
        failed.push({ id: hit.id, title: hit.title, reason: 'Кнопку видалення натиснуто, але товар досі залишився у списку' });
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
  window.__cartoAiAgentLoaded = true;
})();
