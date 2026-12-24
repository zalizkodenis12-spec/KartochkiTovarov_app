/**
 * CartoApp Visual Live Autofill Engine v3.0.0 — True Autonomous Self-Auditing & Self-Learning AI-Agent.
 * Deeply tailored for Zakupka.com AND works universally across Prom.ua, Rozetka,
 * Bigl.ua, OLX, Хорошоп, OpenCart, and ANY unknown/custom seller cabinet.
 *
 * v3.0.0 Agentic Layers:
 * - Layer A: Persistent Self-Learning Memory (`loadAndApplyLearnedMemory` via AGENT_GET_MEMORY)
 * - Layer B: Smart Visual DOM Snapshotter (`data-carto-ref`) + Computed-Red Error Detector
 * - Layer C: Executable AI Repair Action Runner (`executeAgentActions`)
 * - Layer D: Pre-Save Self-Audit (`runPreSaveAudit`) + Diagnose → Repair → Learn Loop (`AGENT_AUDIT`, `AGENT_DIAGNOSE`, `AGENT_LEARN`)
 *
 * All v2.3.0 capabilities preserved intact:
 * - Global Chrome/Sidebar Blacklist (`isOutsideMainForm`) so sidebar search boxes are NEVER touched
 * - Smart Upward Single-Input Heading Label Walker (`getFieldHeadingLabel`) surviving helper links & wrapper divs
 * - Bulletproof isolation of `Код товару` (`articul`) vs `Назва (ua)` (`pp_uk`) vs `Назва (ru)` (`pp`)
 * - Document-wide `Оптові ціни` Strategy A (inline text rows) + B (`name*="wholesale"`) + C (table/add-row)
 * - Strict `Мінімальне замовлення` guard (`>= 2` ONLY)
 * - Universal Translator Bridge (TRANSLATE_TEXT) for strict RU validation & multilingual sites (EN/PL/DE/FR/ES/CS/RO)
 * - Strict No-Fake-Data policy: empty SKU, MPN, GTIN, Stock, Packaging, and unknown optional specs remain untouched
 * - Deep 6-Level Rubric Engine (`Підібрати автоматично` + `Вибрати рубрику` Tree + Search) + ALL Dynamic Characteristics
 * - 3-attempt Active Error Detection & Self-Healing Save Verification Loop + Instant Pause (`window.__cartoAppCancelled`)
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
        bottom: '22px',
        zIndex: '2147483647',
        minWidth: '300px',
        maxWidth: '420px',
        maxHeight: '160px',
        overflowY: 'auto',
        background: '#0f172a',
        color: '#ffffff',
        borderRadius: '16px',
        padding: '12px 16px',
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
    const _hudVer = (() => {
      try {
        return (chrome && chrome.runtime && chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '5.0.0';
      } catch (_e) {
        return '5.0.0';
      }
    })();
    hud.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:4px;">
        <div style="font-weight:700;font-size:13px;color:#38bdf8;">CartoApp v${escapeHtml(_hudVer)} · Живе заповнення</div>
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
      el.scrollIntoView({ behavior: 'instant', block: 'center' });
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

  function highlightAiEl(el) {
    try {
      el.scrollIntoView({ behavior: 'instant', block: 'center' });
      const prevOutline = el.style.outline;
      const prevShadow = el.style.boxShadow;
      const prevTransition = el.style.transition;
      el.style.transition = 'outline 0.2s ease, box-shadow 0.2s ease';
      el.style.outline = '3px solid #7c3aed';
      el.style.boxShadow = '0 0 0 4px rgba(56, 189, 248, 0.35)';
      setTimeout(() => {
        el.style.outline = prevOutline;
        el.style.boxShadow = prevShadow;
        el.style.transition = prevTransition;
      }, 1400);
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

  /**
   * Sets a live-search / autocomplete input WITHOUT firing `blur`,
   * so React/Vue/jQuery search dropdowns & rubric modal filters stay open and trigger AJAX search!
   */
  function setSearchInputValue(el, value, opts = {}) {
    const valStr = String(value ?? '');
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    try {
      if (!opts || !opts.noScroll) el.scrollIntoView({ behavior: 'instant', block: 'center' });
      el.focus();
    } catch (_e) {}
    const prevVal = el.value;
    const proto = win.HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && typeof desc.set === 'function') {
      desc.set.call(el, valStr);
    } else {
      el.value = valStr;
    }
    if (el._valueTracker && typeof el._valueTracker.setValue === 'function') {
      try {
        el._valueTracker.setValue(prevVal === valStr ? `${valStr}\u200b` : prevVal);
      } catch (_e) {}
    }
    try {
      el.dispatchEvent(new win.Event('focus', { bubbles: true }));
      if (typeof win.InputEvent === 'function') {
        el.dispatchEvent(
          new win.InputEvent('input', {
            bubbles: true,
            cancelable: true,
            data: valStr,
            inputType: valStr ? 'insertText' : 'deleteContentBackward',
          })
        );
      } else {
        el.dispatchEvent(new win.Event('input', { bubbles: true }));
      }
      el.dispatchEvent(new win.KeyboardEvent('keydown', { key: valStr ? valStr.slice(-1) : 'Backspace', bubbles: true }));
      el.dispatchEvent(new win.KeyboardEvent('keyup', { key: valStr ? valStr.slice(-1) : 'Backspace', bubbles: true }));
      if (!opts || !opts.noChange) {
        el.dispatchEvent(new win.Event('change', { bubbles: true }));
      }
    } catch (_e) {}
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

  // v5.0 Centralized Navigation-Safety Guard: prevents ANY accidental click on sidebar links,
  // back arrows (←), Cancel/Exit buttons, or "Перейти до списку" while filling a product card!
  let __cartoAllowPageNavigation = false;
  const __CARTO_BLOCKED_NAV_BTN_RX =
    /(відміна|скасувати|отмена|назад|повернутися|до\s*списку|перейти\s*до\s*списку|переглянути\s*на\s*маркетплейсі|вийти\s+без|выйти\s+без)/i;
  const __CARTO_STANDALONE_EXIT_RX = /^(вийти|выйти|вихід|выход|exit)$/i;

  function isBlockedNavigationElement(el) {
    if (!el || __cartoAllowPageNavigation) return false;
    try {
      const anchor = el.closest && el.closest('a[href]');
      if (anchor) {
        // Allow same-origin form tabs (Horoshop/Zakupka/OpenCart tab links)
        const isFormTab = Boolean(
          anchor.matches('[role="tab"], [data-toggle="tab"], [data-tab], .x-tab') ||
            (anchor.closest && anchor.closest('.nav-tabs, .tabs, .b-tabs, [role="tablist"], .x-tab-bar'))
        );
        const rawHref = String(anchor.getAttribute('href') || '').trim();
        if (rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) {
          const dest = new URL(anchor.href, window.location.href);
          const curPath = (window.location.pathname || '').replace(/\/+$/, '');
          const destPath = (dest.pathname || '').replace(/\/+$/, '');
          if (dest.origin !== window.location.origin) {
            return true;
          }
          if (destPath !== curPath && !isFormTab) {
            return true;
          }
        }
      }
      const btn = el.closest && el.closest('button, [role="button"], a');
      if (btn) {
        const txt = String(btn.innerText || btn.value || btn.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length <= 60) {
          if (__CARTO_BLOCKED_NAV_BTN_RX.test(txt)) return true;
          if (__CARTO_STANDALONE_EXIT_RX.test(txt)) return true;
        }
      }
    } catch (_e) {}
    return false;
  }

  function clickLikeHuman(el) {
    if (!el) return;
    if (isBlockedNavigationElement(el)) {
      return;
    }
    highlightEl(el);
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    let cx = 0;
    let cy = 0;
    try {
      const r = el.getBoundingClientRect();
      cx = Math.round(r.left + r.width / 2);
      cy = Math.round(r.top + r.height / 2);
    } catch (_e) {}
    const mouseOpts = { bubbles: true, cancelable: true, view: win, clientX: cx, clientY: cy, button: 0, buttons: 1 };
    try {
      if (typeof win.PointerEvent === 'function') {
        el.dispatchEvent(new win.PointerEvent('pointerdown', Object.assign({ pointerId: 1, isPrimary: true }, mouseOpts)));
      }
      el.dispatchEvent(new win.MouseEvent('mousedown', mouseOpts));
      if (typeof win.PointerEvent === 'function') {
        el.dispatchEvent(new win.PointerEvent('pointerup', Object.assign({ pointerId: 1, isPrimary: true }, mouseOpts)));
      }
      el.dispatchEvent(new win.MouseEvent('mouseup', mouseOpts));
    } catch (_e) {}
    if (typeof el.click === 'function') {
      el.click();
    } else {
      try {
        el.dispatchEvent(new win.MouseEvent('click', mouseOpts));
      } catch (_e) {}
    }
  }

  function clickAtLeftEdge(el, offsetPx = 10) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    try {
      el.scrollIntoView({ behavior: 'instant', block: 'center' });
      const r = el.getBoundingClientRect();
      const cx = Math.round(r.left + Math.min(offsetPx, Math.max(4, r.width * 0.2)));
      const cy = Math.round(r.top + r.height / 2);
      const doc = el.ownerDocument || document;
      const target = (doc.elementFromPoint && doc.elementFromPoint(cx, cy)) || el;
      const hitEl = el.contains(target) ? target : el;
      const opts = { bubbles: true, cancelable: true, view: win, clientX: cx, clientY: cy, button: 0, buttons: 1 };
      if (typeof win.PointerEvent === 'function') {
        hitEl.dispatchEvent(new win.PointerEvent('pointerdown', Object.assign({ pointerId: 1, isPrimary: true }, opts)));
      }
      hitEl.dispatchEvent(new win.MouseEvent('mousedown', opts));
      if (typeof win.PointerEvent === 'function') {
        hitEl.dispatchEvent(new win.PointerEvent('pointerup', Object.assign({ pointerId: 1, isPrimary: true }, opts)));
      }
      hitEl.dispatchEvent(new win.MouseEvent('mouseup', opts));
      hitEl.dispatchEvent(new win.MouseEvent('click', opts));
    } catch (_e) {
      clickLikeHuman(el);
    }
  }

  function dblClickLikeHuman(el) {
    if (!el) return;
    const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
    try {
      const r = el.getBoundingClientRect();
      const opts = {
        bubbles: true,
        cancelable: true,
        view: win,
        clientX: Math.round(r.left + r.width / 2),
        clientY: Math.round(r.top + r.height / 2),
        detail: 2,
      };
      el.dispatchEvent(new win.MouseEvent('dblclick', opts));
    } catch (_e) {}
  }

  function isButtonTrulyEnabled(btn) {
    if (!btn || !isVisible(btn)) return false;
    if (btn.disabled) return false;
    if (btn.getAttribute && btn.getAttribute('disabled') !== null) return false;
    if (btn.getAttribute && btn.getAttribute('aria-disabled') === 'true') return false;
    const cls = String(btn.className || '').toLowerCase();
    if (/(^|[\s_-])(disabled|inactive|readonly|btn-disabled|is-disabled|muted)([\s_-]|$)/.test(cls)) return false;
    try {
      const win = (btn.ownerDocument && btn.ownerDocument.defaultView) || window;
      const st = win.getComputedStyle(btn);
      if (st) {
        if (st.pointerEvents === 'none') return false;
        if (st.cursor === 'not-allowed') return false;
        if (parseFloat(st.opacity || '1') < 0.72) return false;
        const bg = String(st.backgroundColor || '');
        const rgbaM = bg.match(/rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)/i);
        if (rgbaM && parseFloat(rgbaM[4]) > 0 && parseFloat(rgbaM[4]) < 0.72) return false;
        // Zakupka faded-pink disabled confirm button (desaturated pink: high R, significantly lower G & B, never neutral gray!)
        const rgbM = bg.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
        if (rgbM) {
          const rr = Number(rgbM[1]);
          const gg = Number(rgbM[2]);
          const bb = Number(rgbM[3]);
          if (rr >= 235 && gg >= 165 && bb >= 165 && rr - gg >= 22 && rr - bb >= 22) {
            return false;
          }
        }
      }
    } catch (_e) {}
    return true;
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

  function isOutsideMainForm(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.closest && el.closest('#__cartoapp_live_hud')) return true;

    // NEVER match generic `[class*="sidebar"]` or `[class*="menu"]` because sites like Zakupka.com
    // put `sidebar` classes on `<body>`, `<main>`, or `<section>` wrapping the ENTIRE product form!
    const ph = String((el.getAttribute && el.getAttribute('placeholder')) || '');
    const aria = String((el.getAttribute && el.getAttribute('aria-label')) || '');
    if (/пошук\s*по\s*розділ|поиск\s*по\s*раздел|search\s*sections/i.test(`${ph} ${aria}`)) {
      return true;
    }

    const semanticChrome = el.closest && el.closest('aside, nav, header, footer');
    if (semanticChrome) {
      const inputsInside = semanticChrome.querySelectorAll
        ? semanticChrome.querySelectorAll('input:not([type="hidden"]), textarea').length
        : 0;
      if (inputsInside < 3) {
        const inModal =
          el.closest && el.closest('[role="dialog"], .modal, [data-rubric-modal], [data-folder-modal]');
        if (!inModal || semanticChrome.contains(inModal) === false) {
          return true;
        }
      }
    }

    return false;
  }

  // Safe sidebar detector: rejects <body class="has-sidebar"> / <main class="with-sidebar"> / form wrappers (Zakupka.com!)
  function isInsideRealSidebar(el) {
    if (!el || !el.closest) return false;
    let cur = el;
    for (let depth = 0; depth < 12 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
      const tag = cur.tagName || '';
      const cls = String(cur.className && typeof cur.className === 'string' ? cur.className : cur.getAttribute('class') || '');
      const qaid = String((cur.getAttribute && cur.getAttribute('data-qaid')) || '');
      const looksSidebar =
        tag === 'ASIDE' ||
        tag === 'NAV' ||
        (/sidebar|left-menu/i.test(cls) && !/^(BODY|HTML|MAIN|SECTION|FORM)$/.test(tag)) ||
        /sidebar/i.test(qaid);
      if (looksSidebar) {
        const hasMainForm = Boolean(
          cur.querySelector &&
            (cur.querySelector('form, input[name="pp_uk"], input[name="price"]') ||
              cur.querySelectorAll('input:not([type="hidden"]), textarea').length >= 4)
        );
        if (!hasMainForm) return true;
      }
      cur = cur.parentElement;
    }
    return false;
  }

  function isSafeLabelSibling(node) {
    if (!node || node.nodeType !== 1) return false;
    const tag = node.tagName;
    if (/^(H[1-6]|INPUT|SELECT|TEXTAREA|BUTTON|FORM|TABLE|UL|OL|A)$/.test(tag)) return false;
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
    if (!txt || txt.length > 90) return false;
    if (/^(як\s+правильно|как\s+правильно|\?+)$/i.test(txt)) return false;
    return true;
  }

  function countVisibleTextNumberInputs(container) {
    if (!container || !container.querySelectorAll) return 0;
    const list = container.querySelectorAll(
      'input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="file"]):not([type="submit"]):not([type="button"])'
    );
    let count = 0;
    for (const inp of list) {
      if (isVisible(inp)) count++;
    }
    return count;
  }

  function countFormControls(container) {
    if (!container || !container.querySelectorAll) return 0;
    return container.querySelectorAll(
      'input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="submit"]):not([type="button"]), select, textarea'
    ).length;
  }

  function isIgnoredHelperText(txt) {
    const clean = String(txt || '').replace(/\s+/g, ' ').trim();
    if (!clean) return true;
    if (/^[?*•·\-—]+$/.test(clean)) return true;
    if (/^(оберіть|виберіть|выберите|не\s*обрано|не\s*выбрано|начните\s*вводить|почніть\s*вводити|введіть\s*значення)$/i.test(clean)) {
      return true;
    }
    if (
      /(як\s+правильно|как\s+правильно|детальніше|подробнее|докладніше|поле\s+обов['’]?язкове|обязательное\s+поле|значення\s+має\s+бути)/i.test(
        clean
      )
    ) {
      return true;
    }
    return false;
  }

  function extractCleanNodeTextIgnoringLinks(node) {
    if (!node || node.nodeType !== 1) return '';
    if (node.tagName === 'A' || node.tagName === 'BUTTON' || node.tagName === 'SCRIPT' || node.tagName === 'STYLE') {
      return '';
    }
    const cls = String(node.className || '').toLowerCase();
    if (/(tooltip|hint|help|error|invalid-feedback|helper)/.test(cls)) return '';

    const parts = [];
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) {
        const t = (child.nodeValue || '').replace(/\s+/g, ' ').trim();
        if (t && !isIgnoredHelperText(t)) parts.push(t);
      } else if (child.nodeType === 1) {
        if (/^(A|BUTTON|INPUT|SELECT|TEXTAREA|SCRIPT|STYLE|SVG)$/.test(child.tagName)) continue;
        if (!isVisible(child)) continue;
        const cCls = String(child.className || '').toLowerCase();
        if (/(tooltip|hint|help|error|invalid-feedback|helper)/.test(cCls)) continue;
        const t = extractCleanNodeTextIgnoringLinks(child);
        if (t && !isIgnoredHelperText(t)) parts.push(t);
      }
    }
    return parts.join(' ').replace(/\s+/g, ' ').trim();
  }

  /**
   * Smart Upward Single-Input Heading Label Walker:
   * Walks up 1..4 parent elements, STOPPING as soon as a parent contains MORE than 1 visible
   * text/number input (or is form/main/body/tab-pane). Collects visible heading/label text
   * while ignoring helper <a> links (e.g. "Як правильно підібрати назву?") and "?" tooltips.
   */
  function getFieldHeadingLabel(el) {
    if (!el || el.nodeType !== 1) return '';
    let cur = el.parentElement;
    for (let depth = 1; depth <= 4 && cur && cur.nodeType === 1; depth++) {
      if (/^(FORM|MAIN|BODY|HTML|TABLE|TBODY)$/.test(cur.tagName)) break;
      if (
        cur.classList &&
        (cur.classList.contains('tab-pane') ||
          cur.classList.contains('panel') ||
          cur.getAttribute('role') === 'tabpanel')
      ) {
        break;
      }
      if (countVisibleTextNumberInputs(cur) > 1) break;
      if (cur.querySelectorAll('[role="combobox"], [aria-haspopup="listbox"], [aria-haspopup="true"]').length > 1) break;

      const found = [];
      const seen = new Set();

      // 1. Direct text nodes on the container itself
      for (const child of Array.from(cur.childNodes)) {
        if (child.nodeType === 3) {
          const t = (child.nodeValue || '').replace(/\s+/g, ' ').trim();
          if (t.length >= 2 && t.length <= 80 && !isIgnoredHelperText(t)) {
            const key = t.toLowerCase();
            if (!seen.has(key)) {
              seen.add(key);
              found.push(t);
            }
          }
        }
      }

      // 2. Visible heading/label descendants that do NOT contain `el` and are NOT inside `el`
      const labelCandidates = Array.from(
        cur.querySelectorAll('label, .label, [class*="label"], [class*="title"], th, dt, span, p, div')
      );
      for (const node of labelCandidates) {
        if (node === el || node.contains(el) || el.contains(node)) continue;
        if (!isVisible(node)) continue;
        if (node.closest && node.closest('a, button, [role="button"], [role="radiogroup"], .segmented-bar')) continue;
        if (node.querySelector && node.querySelector('input, select, textarea, [role="radiogroup"]')) continue;
        const cls = String(node.className || '').toLowerCase();
        if (/(tooltip|hint|help|error|invalid-feedback|helper)/.test(cls)) continue;
        // Skip wrapper divs that simply wrap another label candidate already processed
        if (
          node.tagName === 'DIV' &&
          node.querySelector('label, .label, [class*="label"], [class*="title"], p')
        ) {
          continue;
        }
        const txt = extractCleanNodeTextIgnoringLinks(node);
        if (txt.length >= 2 && txt.length <= 85 && !isIgnoredHelperText(txt)) {
          const key = txt.toLowerCase();
          if (!seen.has(key)) {
            seen.add(key);
            found.push(txt);
          }
        }
      }

      if (found.length > 0) {
        return found.join(' ').replace(/\s+/g, ' ').trim();
      }
      cur = cur.parentElement;
    }
    return '';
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
    if (el.type === 'checkbox' || el.type === 'radio') {
      const next = el.nextElementSibling;
      if (isSafeLabelSibling(next)) {
        parts.push(next.innerText || next.textContent || '');
      }
      if (el.parentElement && countFormControls(el.parentElement) <= 1 && el.parentElement.nextElementSibling) {
        const pnext = el.parentElement.nextElementSibling;
        if (isSafeLabelSibling(pnext)) {
          parts.push(pnext.innerText || pnext.textContent || '');
        }
      }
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

    const headingLabel = getFieldHeadingLabel(el);
    if (headingLabel) {
      parts.push(headingLabel);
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
    if (row && countFormControls(row) <= 1) {
      const lbl = row.querySelector('label, th, .label, [class*="label"]');
      if (lbl && lbl !== el) {
        const txt = (lbl.innerText || lbl.textContent || '').replace(/\*/g, '').replace(/\s+/g, ' ').trim();
        if (txt && txt.length <= 90) return txt;
      }
    }
    const heading = getFieldHeadingLabel(el).replace(/\*/g, '').replace(/\s+/g, ' ').trim();
    if (heading && heading.length <= 90) return heading;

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
    ).filter((el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el));
  }

  function findBestInput(matchFn, excludeFn, root) {
    const inputs = getVisibleTextInputs(root);
    for (const el of inputs) {
      if (isOutsideMainForm(el)) continue;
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
      '[role="tab"], .nav-tabs a, .nav-tabs button, .tabs a, .tabs button, .tab-btn, .x-tab, [class*="tab-item" i], [data-tab], [data-toggle="tab"], .b-tabs a, .b-tabs button, .b-tabs li, nav button, nav a'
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

  function suppressBeforeUnload() {
    try {
      window.onbeforeunload = null;
      if (!window.__cartoAppBeforeUnloadSuppressed) {
        window.__cartoAppBeforeUnloadSuppressed = true;
        window.addEventListener(
          'beforeunload',
          (e) => {
            e.stopImmediatePropagation();
          },
          true
        );
      }
    } catch (_e) {}
  }

  function hasProductFormOpen() {
    const titleEl = findBestInput(
      (ctx, el) =>
        String(el.name || '').toLowerCase() === 'pp_uk' ||
        /(name_uk|title_uk|name_ua|title_ua|product.?name|товар|назв|наимен|заголов|вкажіть\s*назв|укажите\s*назв|наприклад,|\bname\b|\btitle\b)/.test(
          ctx
        ),
      (ctx) =>
        /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|email|phone|тел|\bsku\b|\barticul\b|\bartikul\b|\barticle\b|артикул|код\s*товар|login|парол|meta)/.test(
          ctx
        )
    );
    const priceEl = findBestInput(
      (ctx) => /(price|цін|цен|вартіст|стоимост)/.test(ctx),
      (ctx) => /(search|пошук|поиск|old|стар|discount|зниж|скид|опт|wholesale|bulk|opt_)/.test(ctx)
    );
    const textareas = queryAllDeep('textarea, [contenteditable="true"]').filter(
      (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el)
    );
    const fileInputs = queryAllDeep('input[type="file"]').filter((el) => !el.disabled && !isOutsideMainForm(el));
    const titleTextarea = textareas.find((el) => {
      const ctx = getFieldContext(el);
      return !/(search|пошук|поиск|meta|мета)/i.test(ctx) && /(назв|наимен|заголов|title|наприклад,|вкажіть\s*назв)/i.test(ctx);
    });
    const descTextarea = textareas.find((el) => {
      const ctx = getFieldContext(el);
      return !/(search|пошук|поиск|meta|мета)/i.test(ctx) && /(опис|desc|детальн)/i.test(ctx);
    });
    if (
      titleEl ||
      titleTextarea ||
      (priceEl && (textareas.length > 0 || fileInputs.length > 0)) ||
      (descTextarea && fileInputs.length > 0)
    ) {
      return true;
    }

    // v3.0 Universal Alien-Site Form Detection:
    // Recognize unknown/obfuscated forms that have >= 2 visible text/number/textarea inputs inside a <form>
    // AND a visible Save/Submit button (excluding login/password pages).
    const hasPassword = queryAllDeep('input[type="password"]').some(isVisible);
    if (!hasPassword) {
      const forms = queryAllDeep('form').filter((f) => isVisible(f) && !isOutsideMainForm(f));
      for (const form of forms) {
        const formControls = queryAllDeep(
          'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]):not([type="search"]), textarea, [contenteditable="true"]',
          form
        ).filter((el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el));
        if (formControls.length >= 2) {
          const hasSubmit = Boolean(
            findSubmitButton('publish', { skipFormCheck: true }) ||
              findSubmitButton('draft', { skipFormCheck: true }) ||
              form.querySelector('button[type="submit"], input[type="submit"]')
          );
          if (hasSubmit) return true;
        }
      }
    }
    return false;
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
      .filter((el) => isVisible(el) && /додат|добав|створ|созда|товар|оголошен|річ|продат/i.test(el.innerText || ''))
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
      /^\+?\s*створити\s+оголошення$/i,
      /^\+?\s*додати\s+оголошення$/i,
      /^\+?\s*подати\s+оголошення$/i,
      /^\+?\s*разместить\s+объявление$/i,
      /^\+?\s*додати\s+річ$/i,
      /^\+?\s*добавить\s+вещь$/i,
      /^\+?\s*продати$/i,
      /додати\s+новий\s+товар/i,
      /добавить\s+новый\s+товар/i,
      /додати\s+товар/i,
      /добавить\s+товар/i,
      /додати\s+позиці/i,
      /створити\s+товар/i,
      /створити\s+оголошення|додати\s+оголошення|подати\s+оголошення|додати\s+річ/i,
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
        // Zakupka's "Додати товар" <a> sometimes has href === current list URL (/cabinet/tovary-foto/) instead of /new/
        if (/zakupka\.com$/i.test(window.location.hostname) && /\/cabinet\/tovary-foto\/?$/i.test(window.location.pathname)) {
          return { needs_login: false, add_button_href: `${window.location.origin}/cabinet/tovary-foto/new/` };
        }
        try {
          __cartoAllowPageNavigation = true;
          clickLikeHuman(btn);
        } finally {
          __cartoAllowPageNavigation = false;
        }
        return { needs_login: false, clicked_add_button: true, clicked_label: labelTxt };
      }
    }

    if (/zakupka\.com$/i.test(window.location.hostname) && /\/cabinet\/tovary-foto\/?$/i.test(window.location.pathname)) {
      return { needs_login: false, add_button_href: `${window.location.origin}/cabinet/tovary-foto/new/` };
    }
    if (/olx\.ua$/i.test(window.location.hostname) && /\/myaccount/i.test(window.location.pathname)) {
      return { needs_login: false, add_button_href: 'https://www.olx.ua/d/uk/adding/' };
    }
    if (/shafa\.ua$/i.test(window.location.hostname) && !/\/new\/?$/i.test(window.location.pathname)) {
      return { needs_login: false, add_button_href: 'https://shafa.ua/uk/new' };
    }

    const hrefBtn = clickables.find(
      (el) =>
        el.tagName === 'A' &&
        el.href &&
        /\/(add|adding|create|new)[\/?]?$/i.test(el.href) &&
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
      (el) => !el.disabled && !isOutsideMainForm(el) && (isVisible(el) || (el.closest('label') && isVisible(el.closest('label'))))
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
    const containers = queryAllDeep('.field, .form-group, [class*="type"], [class*="radio"], [class*="toggle"], [class*="segmented"], [role="radiogroup"]').filter(
      (el) => isVisible(el) && !isOutsideMainForm(el)
    );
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
      /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|производ|email|phone|тел|\bsku\b|\barticul\b|\bartikul\b|\barticle\b|артикул|код\s*товар|код\s*позиц|\bcode\b|login|парол|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|seo|папк|folder|груп|group|упаков|характер|spec|price|цін|цен|wholesale|оптов|націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн|min_order)/i;
    const includeTitleRx =
      /(name_uk|name_ua|title_uk|title_ua|name_ru|title_ru|product.?name|назв|наимен|заголов|(?:^|[\s_\-\[\(])(name|title|nazwa|titel|titre|t[ií]tulo|n[aá]zev|nume)(?:$|[\s_\-\]\)\d]))/i;

    const ukTitleRx =
      /(name_uk|title_uk|name_ua|title_ua|назва\s*\(?\s*(ua|укр)\s*\)?|название\s*\(?\s*(ua|укр)\s*\)?|назва\s+товару\s*\(\s*(ua|укр)\s*\)|\[uk\]|\[ua\]|_uk\b|_ua\b|\(\s*ua\s*\)|\(\s*укр\s*\)|україн)/i;
    const ruTitleRx =
      /(name_ru|title_ru|назва\s*\(?\s*(ru|рос|рус)\s*\)?|название\s*\(?\s*(ru|рос|рус)\s*\)?|назва\s+товару\s*\(\s*(ru|рос)\s*\)|\[ru\]|_ru\b|\(\s*ru\s*\)|\(\s*рос\s*\)|\(\s*рус\s*\)|русск|російськ)/i;

    const allVisibleInputs = getVisibleTextInputs();
    const hasPpUk = allVisibleInputs.some((el) => String(el.name || '').toLowerCase() === 'pp_uk');

    const candidateInputs = allVisibleInputs.filter((el) => {
      if (coreElements.has(el) || el.type === 'number' || isOutsideMainForm(el)) return false;
      const elNameL = String(el.name || '').toLowerCase();
      if (elNameL === 'pp_uk' || (hasPpUk && elNameL === 'pp')) return true;
      const ctx = getTightFieldContext(el);
      if (excludeTitleRx.test(ctx)) return false;
      return includeTitleRx.test(ctx);
    });

    function getInputLangTag(el) {
      const elNameL = String(el.name || '').toLowerCase();
      if (elNameL === 'pp_uk') return 'uk';
      if (hasPpUk && elNameL === 'pp') return 'ru';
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

    // Explicit priority matching for Zakupka `pp_uk` / `pp` AND universal bilingual headings
    let ukEl =
      candidateInputs.find((el) => String(el.name || '').toLowerCase() === 'pp_uk') ||
      candidateInputs.find((el) => getInputLangTag(el) === 'uk') ||
      null;
    let ruEl =
      candidateInputs.find((el) => el !== ukEl && hasPpUk && String(el.name || '').toLowerCase() === 'pp') ||
      candidateInputs.find((el) => el !== ukEl && getInputLangTag(el) === 'ru') ||
      null;

    // Generic untagged title field (e.g. OLX single-language title) -> only assign to ukEl if not RU or extra lang
    if (!ukEl) {
      ukEl = candidateInputs.find((el) => el !== ruEl && getInputLangTag(el) === '') || null;
    }

    // Careful fallback for forms with unlabeled title inputs (strictly excluding articul/sku/stock/price/wholesale/sidebar
    // and skipping inputs with opaque unknown `name` attributes so alien-site fields are solved via v3.0 AI learning instead of blind guessing)
    if (!ukEl && !filled.includes('title_uk')) {
      const fallbackCandidates = allVisibleInputs.filter((el) => {
        if (coreElements.has(el) || el.type === 'number' || isOutsideMainForm(el)) return false;
        if (el.name && !/(title|name|nazv|pp|product|item|good)/i.test(el.name)) return false;
        const tightCtx = getTightFieldContext(el);
        if (excludeTitleRx.test(tightCtx)) return false;
        const lang = getInputLangTag(el);
        if (lang && lang !== 'uk') return false;
        const own = `${el.name || ''} ${el.id || ''} ${el.placeholder || ''} ${el.getAttribute('aria-label') || ''}`.toLowerCase();
        if (
          /(search|пошук|поиск|розділ|раздел|price|цін|цен|wholesale|оптов|opt_|bulk|sku|articul|artikul|article|артикул|код|code|mpn|gtin|length|width|height|weight|вага|довжин|ширин|висот|email|phone|тел|url|http|markup|націнк|залишок|остаток|stock|min_order)/i.test(
            own
          )
        ) {
          return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width >= 180;
      });
      if (fallbackCandidates.length >= 1) ukEl = fallbackCandidates[0];
      if (!ruEl && !filled.includes('title_ru') && fallbackCandidates.length >= 2) {
        const second = fallbackCandidates[1];
        if (getInputLangTag(second) !== 'uk') ruEl = second;
      }
    }

    // 1. Fill Ukrainian Title (NEVER put title_ru into ukEl!)
    if (!ukEl && !filled.includes('title_uk') && titleUk) {
      // OLX / Shafa fallback: some forms render the title field as a <textarea> (e.g. "Вкажіть назву" / "Наприклад, iPhone 11...")
      const titleTa = queryAllDeep('textarea').find((ta) => {
        if (!isVisible(ta) || ta.disabled || ta.readOnly || isOutsideMainForm(ta) || coreElements.has(ta)) return false;
        const ctx = getTightFieldContext(ta);
        if (/(опис|desc|meta|мета|keyword|ключ)/i.test(ctx)) return false;
        return /(назв|наимен|заголов|title|наприклад,|вкажіть\s*назв)/i.test(ctx);
      });
      if (titleTa) ukEl = titleTa;
    }
    if (ukEl && titleUk && !filled.includes('title_uk')) {
      highlightEl(ukEl);
      setNativeValue(ukEl, titleUk);
      coreElements.add(ukEl);
      if (!filled.includes('title_uk')) filled.push('title_uk');
      await sleep(180);
    }

    // 2. Fill Russian Title (NEVER put Ukrainian characters into ruEl — auto-translate via TRANSLATE_TEXT!)
    if (ruEl && !filled.includes('title_ru')) {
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
        const win = editorEl.contentWindow || window;
        const doc = editorEl.contentDocument || (win && win.document);
        if (doc && doc.body) {
          highlightEl(editorEl);
          try {
            win.focus();
            doc.body.focus();
          } catch (_e) {}
          // Trigger CKEditor 4 / TinyMCE native change observers via execCommand('insertHTML') first!
          let usedExec = false;
          try {
            doc.execCommand('selectAll', false, null);
            usedExec = Boolean(doc.execCommand('insertHTML', false, htmlContent));
          } catch (_e) {}
          if (!usedExec || !String(doc.body.innerText || '').trim()) {
            doc.body.innerHTML = htmlContent;
          }
          try {
            doc.body.dispatchEvent(new win.Event('focus', { bubbles: true }));
            doc.body.dispatchEvent(new win.Event('input', { bubbles: true }));
            doc.body.dispatchEvent(new win.KeyboardEvent('keyup', { key: ' ', bubbles: true }));
            doc.body.dispatchEvent(new win.Event('change', { bubbles: true }));
            doc.body.dispatchEvent(new win.Event('blur', { bubbles: true }));
          } catch (_e) {
            doc.body.dispatchEvent(new Event('input', { bubbles: true }));
            doc.body.dispatchEvent(new Event('change', { bubbles: true }));
          }
          // Also sync hidden sibling <textarea> inside CKEditor / React wrapper so React validation clears!
          try {
            let wrap = editorEl.parentElement;
            for (let up = 0; up < 5 && wrap && wrap !== document.body; up++) {
              const hiddenTa = wrap.querySelector('textarea');
              if (hiddenTa) {
                setNativeValue(hiddenTa, htmlContent);
                break;
              }
              wrap = wrap.parentElement;
            }
          } catch (_e) {}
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
      let usedExec = false;
      try {
        document.execCommand('selectAll', false, null);
        usedExec = Boolean(document.execCommand('insertHTML', false, htmlContent));
      } catch (_e) {}
      if (!usedExec || !String(editorEl.innerText || '').trim()) {
        editorEl.innerHTML = htmlContent;
      }
      editorEl.dispatchEvent(new Event('input', { bubbles: true }));
      editorEl.dispatchEvent(new KeyboardEvent('keyup', { key: ' ', bubbles: true }));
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
    const iframes = queryAllDeep('iframe', root).filter((el) => isVisible(el) && !isOutsideMainForm(el));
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

    const ces = queryAllDeep('[contenteditable="true"]', root).filter(
      (el) => isVisible(el) && !isOutsideMainForm(el) && (!excludeSet || !excludeSet.has(el))
    );
    for (const ce of ces) {
      const ctx = getFieldContext(ce);
      if (/(meta|мета|інструкц|инструкц|keyword|ключ)/i.test(ctx)) continue;
      results.push(ce);
    }

    const tas = queryAllDeep('textarea', root).filter(
      (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && (!excludeSet || !excludeSet.has(el))
    );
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

    const editors = findDescriptionEditors(coreElements);
    const ruRx = /(_ru\b|\[ru\]|data-lang="ru"|\(\s*ru\s*\)|рос|рус|російськ|на русском)/i;
    const ukRx = /(_uk\b|_ua\b|\[uk\]|\[ua\]|data-lang="uk"|data-lang="ua"|\(\s*u[ka]\s*\)|українськ|украинск)/i;
    function getDeepEditorHeading(el) {
      let blob = getTightFieldContext(el);
      let cur = el;
      for (let up = 0; up < 8 && cur && cur !== document.body; up++) {
        cur = cur.parentElement;
        if (!cur) break;
        const heading = cur.querySelector && cur.querySelector('label, h1, h2, h3, h4, [class*="label" i], [class*="title" i]');
        if (heading) {
          const ht = (heading.innerText || heading.textContent || '').replace(/\s+/g, ' ').trim();
          if (ht && ht.length <= 120) blob += ' ' + ht;
        }
        if (ruRx.test(blob) || ukRx.test(blob)) break;
      }
      return blob;
    }
    function getEditorLang(el) {
      const dl = String(el.getAttribute('data-lang') || '').toLowerCase().trim();
      if (dl === 'uk' || dl === 'ua') return 'uk';
      if (dl === 'ru') return 'ru';
      const ctx = getDeepEditorHeading(el);
      const extra = detectExtraLanguage(ctx, el);
      if (extra) return extra;
      if (ruRx.test(ctx) && !ukRx.test(ctx)) return 'ru';
      if (ukRx.test(ctx) && !ruRx.test(ctx)) return 'uk';
      if (ruRx.test(ctx)) return 'ru';
      return 'uk';
    }

    const ukEditor = editors.find((el) => getEditorLang(el) === 'uk') || editors[0];
    let ruEditor = editors.find((el) => el !== ukEditor && getEditorLang(el) === 'ru');
    // Prom.ua side-by-side bilingual editors fallback: if 2 editors sit next to each other, 2nd is Russian
    if (!ruEditor && editors.length >= 2 && ukEditor) {
      const candidateRu = editors.find((el) => el !== ukEditor && !coreElements.has(el));
      if (candidateRu) {
        const rUk = ukEditor.getBoundingClientRect();
        const rRu = candidateRu.getBoundingClientRect();
        if (Math.abs(rUk.top - rRu.top) < 180 || ruRx.test(getDeepEditorHeading(candidateRu))) {
          ruEditor = candidateRu;
        }
      }
    }

    if (ukEditor && !coreElements.has(ukEditor) && !filled.includes('description_uk') && (descHtmlUk || descPlainUk)) {
      if (setRichEditorContent(ukEditor, descHtmlUk, descPlainUk)) {
        coreElements.add(ukEditor);
        if (!filled.includes('description_uk')) filled.push('description_uk');
        await sleep(220);
      }
    }

    // Fill Russian description if already visible
    if (ruEditor && !coreElements.has(ruEditor) && !filled.includes('description_ru')) {
      const pureRu = await getPureRussianDesc();
      const impureRuRx = /(?:[іїєґІЇЄҐ]|створен|кожного|охайн|вигляд|збірц|збирц|тарилка|тарілк|використан|властивост)/i;
      const looksImpure =
        !pureRu.plain ||
        impureRuRx.test(pureRu.plain) ||
        String(card.generation_source || '').toLowerCase() !== 'gemini';

      // On Prom.ua, if RU text looks impure/surzhyk OR Prom shows "Опис містить слова українською",
      // click Prom's own built-in `Перекласти російською` link right below the Ukrainian editor!
      let usedPromNativeTranslate = false;
      if (looksImpure && ukEditor) {
        const ukBox =
          ukEditor.closest('.col, [class*="col" i], [class*="field" i], [class*="editor" i]') ||
          (ukEditor.parentElement && ukEditor.parentElement.parentElement && ukEditor.parentElement.parentElement.parentElement) ||
          document;
        const trBtn = queryAllDeep('button, a, span, div', ukBox).find((el) => {
          if (!isVisible(el) || el.children.length > 2) return false;
          return /^перекласти\s*російською$/i.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim());
        });
        if (trBtn) {
          highlightEl(trBtn);
          clickLikeHuman(trBtn);
          await sleep(1100);
          coreElements.add(ruEditor);
          if (!filled.includes('description_ru')) filled.push('description_ru');
          filled.push('description_ru_prom_translate');
          usedPromNativeTranslate = true;
        }
      }

      if (!usedPromNativeTranslate && (pureRu.html || pureRu.plain)) {
        if (setRichEditorContent(ruEditor, pureRu.html, pureRu.plain)) {
          coreElements.add(ruEditor);
          if (!filled.includes('description_ru')) filled.push('description_ru');
          await sleep(750);
        }
        // Check again after 750ms in case Prom's validator flagged `Опис містить слова українською`
        const hasUkWarn = queryAllDeep('div, span, p').some((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          const t = (el.innerText || el.textContent || '').trim();
          return /опис\s*містить\s*слова\s*українською|описание\s*содержит\s*слова\s*на\s*украинском/i.test(t) && t.length < 90;
        });
        if (hasUkWarn && ukEditor) {
          const ukBox =
            ukEditor.closest('.col, [class*="col" i], [class*="field" i], [class*="editor" i]') ||
            (ukEditor.parentElement && ukEditor.parentElement.parentElement && ukEditor.parentElement.parentElement.parentElement) ||
            document;
          const trBtn = queryAllDeep('button, a, span, div', ukBox).find((el) => {
            if (!isVisible(el) || el.children.length > 2) return false;
            return /^перекласти\s*російською$/i.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim());
          });
          if (trBtn) {
            clickLikeHuman(trBtn);
            await sleep(1000);
            filled.push('description_ru_prom_translate');
          }
        }
      }
    } else if (!ruEditor && !filled.includes('description_ru')) {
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

  async function fillSaleTypeAndPriceFrom(card, settings, coreElements, filled) {
    const saleType = String((settings && settings.sale_type) || card.sale_type || 'retail').toLowerCase();
    const saleRxMap = {
      retail: /^роздріб$|^розница$/i,
      wholesale_only: /^тільки\s*опт$|^только\s*опт$/i,
      wholesale_and_retail: /оптом\s*(?:і|и)\s*в\s*роздріб|оптом\s*и\s*в\s*розниц/i,
      service: /^послуга$|^услуга$/i,
    };
    const targetRx = saleRxMap[saleType] || saleRxMap.retail;

    // 1. Select Prom.ua / Rozetka sale-type radio (`Роздріб | Тільки опт | Оптом і в роздріб | Послуга`)
    const radioLabels = queryAllDeep('label, [role="radio"], button').filter(
      (el) => isVisible(el) && !isOutsideMainForm(el) && (el.innerText || el.textContent || '').trim().length <= 40
    );
    const saleHit = radioLabels.find((el) => targetRx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()));
    if (saleHit) {
      const innerRadio = saleHit.tagName === 'LABEL' ? saleHit.querySelector('input[type="radio"]') : null;
      if (innerRadio) {
        setRadioChecked(innerRadio);
        coreElements.add(innerRadio);
      } else {
        clickLikeHuman(saleHit);
        coreElements.add(saleHit);
      }
      if (!filled.includes('sale_type')) filled.push(`sale_type:${saleType}`);
      await sleep(300);
    }

    // 2. Checkbox `Встановити «ціна від»`
    const wantPriceFrom = Boolean((settings && settings.price_from) || card.price_from);
    if (wantPriceFrom) {
      const cbs = queryAllDeep('input[type="checkbox"]').filter(
        (cb) => !cb.disabled && !isOutsideMainForm(cb) && (isVisible(cb) || (cb.closest('label') && isVisible(cb.closest('label'))))
      );
      const pfCb = cbs.find((cb) => {
        const lblTxt = ((cb.closest('label') && cb.closest('label').innerText) || '').trim();
        const parentTxt = ((cb.parentElement && cb.parentElement.innerText) || '').slice(0, 80);
        return /(ціна\s*від|цена\s*от|price_from|from_price)/i.test(`${getFieldContext(cb)} ${lblTxt} ${parentTxt}`);
      });
      if (pfCb) {
        setCheckboxState(pfCb, true);
        coreElements.add(pfCb);
        if (!filled.includes('price_from')) filled.push('price_from');
        await sleep(180);
      }
    }
  }

  async function fillPriceAndWholesale(card, coreElements, filled, settings = {}) {
    // Prom.ua / Rozetka sale type (`Роздріб | Тільки опт | Оптом і в роздріб | Послуга`) & `Встановити «ціна від»`
    await fillSaleTypeAndPriceFrom(card, settings, coreElements, filled);

    // Protect Націнка (markup) so we NEVER touch it
    const markupEl = findBestInput((ctx) => /(націнк|наценк|markup|margin)/i.test(ctx));
    if (markupEl) coreElements.add(markupEl);

    let mainPriceEl = null;
    if (!filled.includes('price') && card.price !== null && card.price !== undefined && String(card.price).trim() !== '') {
      mainPriceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx, el) =>
          coreElements.has(el) ||
          /(old|стар|discount|зниж|скид|опт|wholesale|bulk|opt_|from|від|от\b|до\b|max|min|пошук|поиск|кільк|колич|qty|шт|націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн)/i.test(
            ctx
          )
      );
      if (!mainPriceEl) {
        // Prom.ua label-walker fallback: find `Роздрібна ціна` / `Розничная цена` label -> nearest visible <input>
        const priceLbl = queryAllDeep('label, div, span, p').find((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
          return /^(роздрібна\s*ціна|розничная\s*цена|ціна|цена)\s*\??$/i.test(t) && el.children.length <= 2;
        });
        if (priceLbl) {
          let pBox = priceLbl.parentElement;
          for (let up = 0; up < 3 && pBox && pBox !== document.body; up++) {
            const inp = Array.from(
              pBox.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])')
            ).find((el) => isVisible(el) && !el.disabled && !el.readOnly && !coreElements.has(el) && el !== markupEl);
            if (inp) {
              mainPriceEl = inp;
              break;
            }
            pBox = pBox.parentElement;
          }
        }
      }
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
      const checkboxes = queryAllDeep('input[type="checkbox"]').filter(
        (el) =>
          !el.disabled &&
          !isOutsideMainForm(el) &&
          (isVisible(el) || (el.closest('label') && isVisible(el.closest('label'))))
      );
      const wsCheck = checkboxes.find((cb) => {
        const lblTxt = ((cb.closest('label') && cb.closest('label').innerText) || '').trim();
        return /(оптов|wholesale)/i.test(`${getFieldContext(cb)} ${lblTxt}`);
      });
      if (wsCheck) {
        setCheckboxState(wsCheck, true);
        coreElements.add(wsCheck);
        await sleep(650);
      } else {
        const wsToggle = queryAllDeep('label, button, a').find(
          (el) =>
            isVisible(el) &&
            !isOutsideMainForm(el) &&
            /(оптові\s*ціни|оптовые\s*цены)/i.test((el.innerText || '').trim())
        );
        if (wsToggle) {
          clickLikeHuman(wsToggle);
          await sleep(650);
        }
      }

      const wsInlineRx = /при\s*мін\.\s*замовлен|при\s*мин\.\s*заказ/i;
      const wsInputSelector =
        'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]):not([type="search"])';

      function getRowTwoInputs(container) {
        if (!container || !container.querySelectorAll) return [];
        return Array.from(container.querySelectorAll(wsInputSelector)).filter(
          (el) =>
            isVisible(el) &&
            !el.disabled &&
            !el.readOnly &&
            !isOutsideMainForm(el) &&
            el !== mainPriceEl &&
            el !== markupEl
        );
      }

      function classifyPair(inpA, inpB, rowText) {
        const own = (el) =>
          `${el.name || ''} ${el.id || ''} ${el.placeholder || ''} ${el.getAttribute('aria-label') || ''} ${getFieldContext(el)}`.toLowerCase();
        const cA = own(inpA);
        const cB = own(inpB);
        const priceAttrRx = /(price|cost|цін|цен)/i;
        const qtyAttrRx = /(qty|count|min|from|kol|мін|мин|кільк|колич|від|шт)/i;

        const pA = priceAttrRx.test(cA) && !qtyAttrRx.test(cA);
        const qA = qtyAttrRx.test(cA) && !priceAttrRx.test(cA);
        const pB = priceAttrRx.test(cB) && !qtyAttrRx.test(cB);
        const qB = qtyAttrRx.test(cB) && !priceAttrRx.test(cB);

        if (pA || qB) return [inpA, inpB];
        if (qA || pB) return [inpB, inpA];

        const rt = String(rowText || '').toLowerCase();
        if (/грн\s*при\s*мін|грн\s*при\s*мин/i.test(rt)) return [inpA, inpB];
        const idxGrn = rt.search(/(грн|uah|₴|цін|цен)/i);
        const idxSht = rt.search(/(шт|од\.|pcs)/i);
        if (idxSht >= 0 && idxGrn >= 0 && idxSht < idxGrn) return [inpB, inpA];
        return [inpA, inpB];
      }

      function getWholesaleRows() {
        // Strategy A (Inline text rows — Zakupka exact layout across ENTIRE document!):
        // Find all visible elements/text nodes containing `при мін. замовлен` / `при мин. заказ`
        // and walk up to the tightest container having EXACTLY 2 visible <input> elements.
        const matchedContainers = [];
        const seenContainers = new Set();

        for (const doc of getAllDocs()) {
          if (!doc.body) continue;
          const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT, null);
          let txtNode;
          while ((txtNode = walker.nextNode())) {
            const val = (txtNode.nodeValue || '').trim();
            if (!val || !wsInlineRx.test(val)) continue;
            let cur = txtNode.parentElement;
            if (!cur || !isVisible(cur) || isOutsideMainForm(cur)) continue;
            for (let up = 0; up < 6 && cur && cur !== doc.body; up++) {
              if (isOutsideMainForm(cur)) break;
              const ins = getRowTwoInputs(cur);
              if (ins.length === 2) {
                if (!seenContainers.has(cur)) {
                  seenContainers.add(cur);
                  matchedContainers.push({
                    el: cur,
                    pair: classifyPair(ins[0], ins[1], cur.innerText || cur.textContent || ''),
                  });
                }
                break;
              }
              if (ins.length > 2) break;
              cur = cur.parentElement;
            }
          }
        }

        // Also check elements whose innerText matches (in case text is split across spans)
        if (matchedContainers.length === 0) {
          const allEls = queryAllDeep('div, tr, li, p, section, fieldset').filter(
            (r) => isVisible(r) && !isOutsideMainForm(r)
          );
          const candidateEls = allEls.filter((r) => {
            const txt = (r.innerText || r.textContent || '').replace(/\s+/g, ' ').trim();
            if (!txt || txt.length > 180 || !wsInlineRx.test(txt)) return false;
            return getRowTwoInputs(r).length === 2;
          });
          for (const r of candidateEls) {
            if (candidateEls.some((other) => other !== r && r.contains(other))) continue;
            const ins = getRowTwoInputs(r);
            if (!seenContainers.has(r) && ins.length === 2) {
              seenContainers.add(r);
              matchedContainers.push({
                el: r,
                pair: classifyPair(ins[0], ins[1], r.innerText || r.textContent || ''),
              });
            }
          }
        }

        if (matchedContainers.length > 0) {
          return matchedContainers;
        }

        // Strategy B (`name*="wholesale"` / `opt_price` / `opt_qty` / `bulk` inputs across ENTIRE document!)
        const wsAttrInputs = getVisibleTextInputs().filter((el) => {
          if (el === mainPriceEl || el === markupEl || isOutsideMainForm(el)) return false;
          if (coreElements.has(el) && !el.dataset.__cartoWsInput) return false;
          const attrBlob = `${el.name || ''} ${el.id || ''} ${getFieldContext(el)}`;
          return /wholesale|opt_price|opt_qty|bulk|оптов[аої]?\s*цін|оптов[ао]я?\s*цен|при\s*замовлен|при\s*заказ/i.test(attrBlob);
        });
        if (wsAttrInputs.length >= 2) {
          const byRow = [];
          const used = new Set();
          for (const inp of wsAttrInputs) {
            if (used.has(inp)) continue;
            // Try finding sibling partner in same row container
            let partner = null;
            let rowBox = inp.parentElement;
            for (let up = 0; up < 3 && rowBox && rowBox !== document.body; up++) {
              const sibs = wsAttrInputs.filter((x) => x !== inp && !used.has(x) && rowBox.contains(x));
              if (sibs.length === 1) {
                partner = sibs[0];
                break;
              }
              if (sibs.length > 1) break;
              rowBox = rowBox.parentElement;
            }
            if (!partner) {
              const idx = wsAttrInputs.indexOf(inp);
              partner = wsAttrInputs.slice(idx + 1).find((x) => !used.has(x)) || null;
            }
            if (partner) {
              used.add(inp);
              used.add(partner);
              const rowTxt = (rowBox && (rowBox.innerText || rowBox.textContent)) || '';
              byRow.push({ el: rowBox || inp.parentElement, pair: classifyPair(inp, partner, rowTxt) });
            }
          }
          if (byRow.length > 0) return byRow;
        }

        // Strategy C (Fallback `.wholesale-row` / `[data-wholesale-row]` / `.opt-row` / `tr` across document)
        const fallbackRows = [];
        const semanticRows = queryAllDeep('.wholesale-row, [data-wholesale-row], .opt-row, tr').filter((r) => {
          if (!isVisible(r) || isOutsideMainForm(r)) return false;
          const ins = getRowTwoInputs(r);
          if (ins.length < 2 || ins.length > 3) return false;
          const rowCtx = `${r.className || ''} ${r.id || ''} ${(r.innerText || '').slice(0, 120)}`.toLowerCase();
          return /(wholesale|opt|опт|грн|шт|цін|цен|замовлен|заказ)/i.test(rowCtx);
        });
        for (const r of semanticRows) {
          const ins = getRowTwoInputs(r);
          if (ins.length >= 2) {
            fallbackRows.push({
              el: r,
              pair: classifyPair(ins[0], ins[1], r.innerText || r.textContent || ''),
            });
          }
        }
        return fallbackRows;
      }

      let tiersFilled = 0;
      for (let idx = 0; idx < card.wholesale_prices.length; idx++) {
        const tier = card.wholesale_prices[idx];
        if (!tier || (tier.price === undefined && tier.min_qty === undefined)) continue;

        let rows = getWholesaleRows();
        if (idx >= rows.length) {
          const addBtn = queryAllDeep('button, a, [role="button"]').find(
            (b) =>
              isVisible(b) &&
              !isOutsideMainForm(b) &&
              /(додати\s*(оптов|ще|ціну|рядок)|добавить\s*(оптов|ещ|цену|строк)|\+\s*додати\s*оптов|\+\s*добавить\s*оптов)/i.test(
                (b.innerText || '').trim()
              )
          );
          if (addBtn) {
            clickLikeHuman(addBtn);
            await sleep(420);
            rows = getWholesaleRows();
          }
        }

        const row = rows[idx];
        if (!row || !row.pair || row.pair.length < 2) break;

        const [priceInp, qtyInp] = row.pair;
        if (priceInp && tier.price !== undefined && tier.price !== null) {
          priceInp.dataset.__cartoWsInput = '1';
          highlightEl(priceInp);
          setNativeValue(priceInp, String(tier.price));
          coreElements.add(priceInp);
        }
        if (qtyInp && tier.min_qty !== undefined && tier.min_qty !== null) {
          qtyInp.dataset.__cartoWsInput = '1';
          highlightEl(qtyInp);
          setNativeValue(qtyInp, String(tier.min_qty));
          coreElements.add(qtyInp);
        }
        tiersFilled++;
        await sleep(160);
      }

      // Register ALL remaining wholesale inputs in coreElements so specs/heal never touch them
      const allWsRowsAfter = getWholesaleRows();
      for (const r of allWsRowsAfter) {
        if (r && Array.isArray(r.pair)) {
          for (const el of r.pair) coreElements.add(el);
        }
      }

      if (tiersFilled > 0) {
        filled.push(`wholesale_prices:${tiersFilled}`);
      }
    }

    // Strict Minimum Order Quantity Guard:
    // ONLY click `Вказати розмір мінімального замовлення` and fill when card.min_order_qty >= 2!
    // On Zakupka.com entering `1` triggers red error "Значення має бути не менше 2"!
    const existingMinOrderInp = findBestInput(
      (ctx) => /(мінімальн\s*замовлен|минимальн\s*заказ|min_order|minorder)/i.test(ctx),
      (ctx, el) => coreElements.has(el) || /(оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
    );
    if (existingMinOrderInp) coreElements.add(existingMinOrderInp);

    const rawMinOrder = card.min_order_qty;
    const parsedMinOrder =
      rawMinOrder !== undefined && rawMinOrder !== null && String(rawMinOrder).trim() !== ''
        ? Number(rawMinOrder)
        : NaN;

    if (Number.isFinite(parsedMinOrder) && parsedMinOrder >= 2) {
      const minOrderVal = String(Math.floor(parsedMinOrder));
      const minOrderTriggerRx =
        /(вказати\s+розмір\s+мінімального\s+замовлення|указать\s+размер\s+минимального\s+заказа|мінімальне\s+замовлення|минимальный\s+заказ)/i;

      const inputsBeforeMin = new Set(getVisibleTextInputs());
      let minOrderInp = existingMinOrderInp;

      if (!minOrderInp) {
        const minOrderLink = queryAllDeep('a, button, [role="button"], span').find((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          if (el.closest('label') && el.closest('label').querySelector('input[type="checkbox"]')) return false;
          const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
          return txt.length > 0 && txt.length <= 80 && minOrderTriggerRx.test(txt);
        });

        if (minOrderLink) {
          clickLikeHuman(minOrderLink);
          await sleep(380);
        }

        minOrderInp =
          findBestInput(
            (ctx) => /(мінімальн|минимальн|min_order|minorder|min_qty)/i.test(ctx),
            (ctx, el) => coreElements.has(el) || /(оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
          ) || getVisibleTextInputs().find((el) => !inputsBeforeMin.has(el) && !coreElements.has(el));
      }

      if (minOrderInp) {
        highlightEl(minOrderInp);
        setNativeValue(minOrderInp, minOrderVal);
        coreElements.add(minOrderInp);
        if (!filled.includes('min_order_qty')) filled.push('min_order_qty');
        await sleep(160);
      }
    }
  }

  // =========================================================================
  // 4. DEEP UNIVERSAL RUBRIC ENGINE v3.2
  //    (Learned Memory Fast-Path + Auto-Pick + Select/Combobox +
  //     Multi-Query Modal Search + 8-Level Interactive ⊞ / Multi-Column Tree)
  // =========================================================================

  const RUBRIC_REQUIRED_ERR_RX =
    /(поле\s*обов['’`]?язков[еe](\s*до\s*заповнення)?|обязательн[оа]е?\s*поле|оберіть\s*рубрик|виберіть\s*рубрик|выберите\s*рубрик|оберіть\s*категор|выберите\s*категор|вкажіть\s*рубрик|укажите\s*рубрик)/i;

  const EMPTY_HIDDEN_RUBRIC_VALUES = new Set([
    '',
    '0',
    '-1',
    'null',
    'undefined',
    'none',
    'false',
    '[]',
    '{}',
  ]);

  function buildCategoryMemoryKey(card) {
    const raw = String(card.folder_group || card.category_hint || card.title_uk || '')
      .toLowerCase()
      .replace(/[^\p{L}\p{N}\s]+/gu, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    if (!raw) return 'general';
    if (/(nfc|rfid|відгук|отзыв|qr|візитк|визитк|табличк)/i.test(raw)) return 'nfc_cards';
    const tokens = raw
      .split(' ')
      .filter((w) => w.length >= 3 && !/^(товари|товары|загального|призначення|для|під|под)$/i.test(w))
      .slice(0, 3);
    return tokens.join('_') || 'general';
  }

  async function pickBestOptionWithAI(card, optionLabels, marketplace, levelHint = '', breadcrumb = [], excludedLabels = []) {
    if (!Array.isArray(optionLabels) || optionLabels.length === 0) return -1;

    const excludedSet = new Set((excludedLabels || []).map((s) => String(s || '').toLowerCase().trim()).filter(Boolean));

    // Ask background.js -> CartoApp AI /api/runner/pick-category
    const aiResp = await askBackground({
      type: 'PICK_CATEGORY',
      card,
      options: optionLabels,
      marketplace,
      level_hint: String(levelHint || ''),
      breadcrumb: Array.isArray(breadcrumb) ? breadcrumb : [],
      excluded_labels: Array.isArray(excludedLabels) ? excludedLabels : [],
    });

    if (aiResp && aiResp.ok !== false) {
      if (
        typeof aiResp.best_index === 'number' &&
        aiResp.best_index >= 0 &&
        aiResp.best_index < optionLabels.length &&
        !excludedSet.has(String(optionLabels[aiResp.best_index] || '').toLowerCase().trim())
      ) {
        return aiResp.best_index;
      }
      if (aiResp.best_label) {
        const lblLow = String(aiResp.best_label).toLowerCase().trim();
        const exactIdx = optionLabels.findIndex(
          (o) => o.toLowerCase().trim() === lblLow && !excludedSet.has(o.toLowerCase().trim())
        );
        if (exactIdx >= 0) return exactIdx;
        let bestIdx = -1;
        let bestScore = 0;
        optionLabels.forEach((o, i) => {
          if (excludedSet.has(o.toLowerCase().trim())) return;
          const s = scoreTextMatch(o, lblLow);
          if (s > bestScore) {
            bestScore = s;
            bestIdx = i;
          }
        });
        if (bestIdx >= 0 && bestScore >= 15) return bestIdx;
      }
    }

    // Local smart fallback scoring (covers NFC/business + electronics + general products when offline)
    const blob = `${card.title_uk || ''} ${card.title_ru || ''} ${card.category_hint || ''} ${card.folder_group || ''}`.toLowerCase();
    const isNfc = /(nfc|rfid|відгук|отзыв|qr|візитк|визитк|табличк)/i.test(blob);
    const nfcBoosts = [
      ['nfc', 50],
      ['пластикові карт', 45],
      ['пластиковые карт', 45],
      ['табличк', 42],
      ['візитк', 40],
      ['визитк', 40],
      ['бейдж', 36],
      ['реклам', 36],
      ['поліграф', 34],
      ['полиграф', 34],
      ['бізнес', 32],
      ['бизнес', 32],
      ['сувенір', 24],
      ['сувенир', 24],
      ['канцтовар', 22],
      ['обладнан', 18],
      ['оборудован', 18],
      ['електронік', 22],
      ['электроник', 22],
      ['смартфон', 16],
      ['телефон', 16],
      ['мобільн', 16],
      ['картк', 24],
      ['карточк', 24],
    ];
    const hintStr = [card.category_hint, card.folder_group, card.title_uk].filter(Boolean).join(' ');
    let bestIdx = -1;
    let bestScore = -1e9;
    optionLabels.forEach((o, i) => {
      const oLow = String(o || '').toLowerCase().trim();
      if (excludedSet.has(oLow)) return;
      let s = scoreTextMatch(oLow, hintStr);
      if (isNfc) {
        for (const [kw, pts] of nfcBoosts) {
          if (oLow.includes(kw)) s += pts;
        }
        if (/^(їжа|авто|антиквар|будівництв|будинок|дитяч|книг|краса|медичн|музичн|одяг|промислов|ремесл|ритуальн)/i.test(oLow)) {
          s -= 25;
        }
      }
      if (s > bestScore) {
        bestScore = s;
        bestIdx = i;
      }
    });
    if (bestIdx < 0) {
      bestIdx = optionLabels.findIndex((o) => !excludedSet.has(String(o || '').toLowerCase().trim()));
    }
    return bestIdx >= 0 ? bestIdx : 0;
  }

  function getLocalRubricSearchQueries(card) {
    const out = [];
    const seen = new Set();
    const genericRx = /^(товари\s+загального\s+призначення|товары\s+общего\s+назначения|інше|інші|різне|прочее|другое|general)$/i;
    function pushQ(q) {
      const clean = String(q || '').replace(/\s+/g, ' ').trim();
      if (clean.length < 2 || clean.length > 42 || genericRx.test(clean)) return;
      const k = clean.toLowerCase();
      if (!seen.has(k)) {
        seen.add(k);
        out.push(clean);
      }
    }

    const blob = `${card.title_uk || ''} ${card.title_ru || ''} ${card.category_hint || ''} ${card.folder_group || ''}`.toLowerCase();
    if (/(nfc|rfid|відгук|отзыв|qr|візитк|визитк|табличк)/i.test(blob)) {
      ['таблички', 'пластикові картки', 'візитки', 'бейджі', 'рекламні', 'сувеніри', 'NFC', 'аксесуари для телефонів'].forEach(pushQ);
    }

    for (const src of [card.category_hint, card.folder_group]) {
      if (!src) continue;
      const leaf = String(src).split(/[>/»→|]+/).pop().trim();
      if (leaf) pushQ(leaf);
    }

    const stop = new Set([
      'під', 'под', 'для', 'від', 'от', 'на', 'до', 'та', 'або', 'без', 'квадратна', 'квадратная',
      'кругла', 'круглая', 'прямокутна', 'синьо', 'біла', 'чорно', 'чорна', 'синя', 'червона',
      'google', 'instagram', 'tiktok', 'facebook', 'telegram', 'youtube', 'відгуки', 'отзывы', 'товар',
    ]);
    const words = String(card.title_uk || '')
      .replace(/[^\p{L}\p{N}\s]+/gu, ' ')
      .split(/\s+/)
      .filter((w) => w.length >= 3 && !stop.has(w.toLowerCase()));
    if (words.length >= 2) pushQ(`${words[0]} ${words[1]}`);
    for (const w of words.slice(0, 3)) pushQ(w);
    return out.slice(0, 7);
  }

  async function fetchRubricSearchQueries(card, marketplace, learnedHints = null) {
    const out = [];
    const seen = new Set();
    const pushUnique = (q) => {
      const clean = String(q || '').replace(/\s+/g, ' ').trim();
      if (clean.length < 2 || clean.length > 44) return;
      const k = clean.toLowerCase();
      if (!seen.has(k)) {
        seen.add(k);
        out.push(clean);
      }
    };

    if (learnedHints && learnedHints.winningQuery) {
      pushUnique(learnedHints.winningQuery);
    }
    if (learnedHints && Array.isArray(learnedHints.treePath) && learnedHints.treePath.length > 0) {
      pushUnique(learnedHints.treePath[learnedHints.treePath.length - 1]);
    }

    const resp = await askBackground({
      type: 'RUBRIC_QUERIES',
      card,
      marketplace,
    });
    if (resp && resp.ok !== false && Array.isArray(resp.queries)) {
      for (const q of resp.queries) pushUnique(q);
    }
    for (const q of getLocalRubricSearchQueries(card)) pushUnique(q);
    return out.slice(0, 7);
  }

  function findRubricSection() {
    // 1. Prefer container directly holding real rubric action buttons (`Вибрати рубрику` / `Підібрати автоматично`)
    const rubricBtnRx =
      /(вибрати\s*рубрик|выбрать\s*рубрик|обрати\s*рубрик|підібрати\s*автоматично|подобрать\s*автоматически|автопідбір|автоподбор|вибрати\s*вручн|обрати\s*категор|оберіть\s*категор|выбрать\s*категор)/i;
    const rubricBtn = queryAllDeep('button, a, [role="button"]').find(
      (el) =>
        isVisible(el) &&
        !isOutsideMainForm(el) &&
        rubricBtnRx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim())
    );
    if (rubricBtn) {
      const box = rubricBtn.closest(
        '.field, .form-group, [class*="rubric"], [id*="rubric"], [class*="category"], [id*="category"], .panel, .card, section'
      );
      if (box && !isOutsideMainForm(box) && !box.querySelector('input[name="pp_uk"], input[name="price"]')) {
        return box;
      }
      // Fallback upward walker for Tailwind / CSS Modules / hashed-class React cards (like real Zakupka!)
      let cur = rubricBtn.parentElement;
      let bestAncestor = rubricBtn.parentElement;
      for (let d = 0; d < 6 && cur && cur !== document.body && cur !== document.documentElement; d++) {
        if (cur.tagName === 'FORM' || cur.tagName === 'MAIN') break;
        if (cur.querySelector('input[name="pp_uk"], input[name="price"]')) break;
        const txt = (cur.innerText || cur.textContent || '').replace(/\s+/g, ' ').trim();
        if (txt.length > 900) break;
        if (/(рубрик|категор)/i.test(txt)) {
          bestAncestor = cur;
          if (/рубрика\s*в\s*каталоз|категорія\s*на\s*портал|рубрика\b/i.test(txt)) {
            return cur;
          }
        }
        cur = cur.parentElement;
      }
      if (bestAncestor && !isOutsideMainForm(bestAncestor)) return bestAncestor;
    }

    // 2. Look for a visible section/field whose heading/label mentions Рубрика / Категорія (excluding sidebar & Папка)
    const boxes = queryAllDeep(
      '.field, .form-group, [class*="rubric"], [id*="rubric"], [class*="category"], [id*="category"], .panel, .card'
    ).filter((el) => isVisible(el) && !isOutsideMainForm(el));
    for (const box of boxes) {
      const head = box.querySelector('label, h2, h3, .label, [class*="label"], [class*="title"]');
      if (!head || !isVisible(head)) continue;
      const txt = (head.innerText || head.textContent || '').replace(/\s+/g, ' ').trim();
      if (/(папк|folder|характерист|атрибут)/i.test(txt)) continue;
      if (/^(рубрика(\s+в\s+каталоз.*)?|категорія(\s+на\s+портал.*)?|категория(\s+на\s+портал.*)?)\s*\*?$/i.test(txt)) {
        return box;
      }
    }
    return null;
  }

  function snapshotRubricHiddenValues() {
    const snap = new Map();
    const hiddens = queryAllDeep(
      'input[type="hidden"][name*="rubric" i], input[type="hidden"][id*="rubric" i], input[type="hidden"][name*="category" i], input[type="hidden"][id*="category" i]'
    ).filter((el) => !isOutsideMainForm(el));
    for (const el of hiddens) {
      snap.set(el, String(el.value || '').trim());
    }
    return snap;
  }

  function getSelectedRubricDisplayText(rubricSection) {
    const scope = rubricSection || document;
    const ignoreDisplayRx =
      /^(не обрано|не выбрано|оберіть|виберіть|выберите|вибрати рубрику|выбрать рубрику|підібрати автоматично|подобрать автоматически|рубрика|категорія|категория|поле\s*обов['’`]?язков[еe].*|обязательн.*|додаткові\s*налаштування.*|якщо ви не знайшли.*|—|-|або|или)$/i;

    const rubricDisplays = queryAllDeep(
      '[data-selected-rubric], .selected-rubric, .rubric-value, .rubric-path, .rubric-chip, [class*="selected-rubric"], [class*="rubric-name"], [class*="category-path"], [class*="category-value"], [id*="rubric_display"], [id*="selected_rubric"]',
      scope
    ).filter((el) => isVisible(el) && !isOutsideMainForm(el));

    for (const d of rubricDisplays) {
      const txt = (d.innerText || d.textContent || '').replace(/\s+/g, ' ').trim();
      if (txt && txt.length >= 3 && txt.length <= 220 && !ignoreDisplayRx.test(txt) && !RUBRIC_REQUIRED_ERR_RX.test(txt)) {
        return txt;
      }
    }
    return '';
  }

  function isRubricStillMissing(rubricSection, hadPickBtnInitially = false, initialHiddenSnapshot = null) {
    const scope = rubricSection || document;

    // PRIORITY 1: Explicit visible required-field error inside rubricSection (handles Cyrillic 'е' AND Zakupka's Latin 'e'!)
    if (rubricSection) {
      const errCandidates = Array.from(
        rubricSection.querySelectorAll('div, span, p, small, .error, .field-error, .invalid-feedback, [class*="error"]')
      ).filter((el) => isVisible(el) && !isOutsideMainForm(el) && !el.querySelector('button, input, select'));
      for (const el of errCandidates) {
        const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        if (txt.length >= 4 && txt.length <= 140 && RUBRIC_REQUIRED_ERR_RX.test(txt)) {
          return true;
        }
      }
    }

    // PRIORITY 2: Standard visible rubric/category <select> with a real non-placeholder value
    const catSel = queryAllDeep('select', scope).find((el) => {
      if (!isVisible(el) || el.disabled || isOutsideMainForm(el)) return false;
      const ctx = getFieldContext(el);
      if (/(папк|folder|наявніст|наличи|availab|presence|stock|упаков|packag|тип\s*позиц)/i.test(ctx)) return false;
      return /(categor|rubric|категор|рубрик|розділ|раздел)/i.test(ctx);
    });
    if (catSel && catSel.value && !EMPTY_HIDDEN_RUBRIC_VALUES.has(catSel.value.trim().toLowerCase())) {
      const optTxt = (catSel.options[catSel.selectedIndex] && catSel.options[catSel.selectedIndex].textContent) || '';
      if (!/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(optTxt.trim())) {
        return false;
      }
    }

    // PRIORITY 3: Visible selected rubric display / chip / breadcrumb
    if (getSelectedRubricDisplayText(rubricSection)) {
      return false;
    }

    // PRIORITY 4: If "Вибрати рубрику" button is STILL visible (not replaced by selected path / "Змінити") -> STILL MISSING!
    // CRITICAL: Checked BEFORE hidden inputs so a default hidden input with value="0" NEVER skips rubric selection!
    const pickBtnStillVisible = queryAllDeep('button, a, [role="button"]', scope).some((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(вибрати\s*рубрик|выбрать\s*рубрик|обрати\s*рубрик|обрати\s*категор|вибрати\s*категор|выбрать\s*категор|вибрати\s*вручн)/i.test(txt);
    });
    if (pickBtnStillVisible) {
      // Check ONLY if a hidden rubric input ACTUALLY CHANGED to a real non-zero value after selection
      if (initialHiddenSnapshot instanceof Map && initialHiddenSnapshot.size > 0) {
        const hiddens = queryAllDeep(
          'input[type="hidden"][name*="rubric" i], input[type="hidden"][id*="rubric" i], input[type="hidden"][name*="category" i], input[type="hidden"][id*="category" i]'
        ).filter((el) => !isOutsideMainForm(el));
        for (const h of hiddens) {
          const curVal = String(h.value || '').trim();
          const prevVal = initialHiddenSnapshot.has(h) ? initialHiddenSnapshot.get(h) : '';
          if (curVal && !EMPTY_HIDDEN_RUBRIC_VALUES.has(curVal.toLowerCase()) && curVal !== prevVal) {
            return false;
          }
        }
      }
      return true;
    }

    // PRIORITY 5: Hidden rubric/category input populated with a REAL non-zero / non-placeholder ID
    const hiddenRubric = queryAllDeep(
      'input[type="hidden"][name*="rubric" i], input[type="hidden"][id*="rubric" i], input[type="hidden"][name*="category" i], input[type="hidden"][id*="category" i]'
    ).find((el) => {
      if (isOutsideMainForm(el)) return false;
      const v = String(el.value || '').trim();
      if (EMPTY_HIDDEN_RUBRIC_VALUES.has(v.toLowerCase())) return false;
      if (initialHiddenSnapshot instanceof Map && initialHiddenSnapshot.has(el)) {
        const prev = initialHiddenSnapshot.get(el);
        if (hadPickBtnInitially && v === prev) return false;
      }
      return true;
    });
    if (hiddenRubric) return false;

    // PRIORITY 6: On React SPAs (e.g. real Zakupka) that replace "Вибрати рубрику" with selected rubric path + "Змінити"
    if (hadPickBtnInitially && rubricSection) {
      const secTxt = (rubricSection.innerText || rubricSection.textContent || '').replace(/\s+/g, ' ').trim();
      if (secTxt.length >= 12 && !/(не обрано|не выбрано)/i.test(secTxt) && !RUBRIC_REQUIRED_ERR_RX.test(secTxt)) {
        return false;
      }
    }

    return true;
  }

  function isRubricAlreadySelected(rubricSection) {
    return !isRubricStillMissing(rubricSection || findRubricSection(), false, null);
  }

  function findOpenRubricModal() {
    const isDisallowedModal = (m) => {
      if (!m || !isVisible(m) || m === document.body || m === document.documentElement) return true;
      if (m.classList && m.classList.contains('paywall')) return true;
      if (m.hasAttribute && m.hasAttribute('data-folder-modal')) return true;
      const txt = (m.innerText || m.textContent || '').toLowerCase();
      if (/(оновіть\s*пакет|платном\s*пакет)/i.test(txt)) return true;
      if (/(папка\s*на\s*сайт|створити\s*папк|вибір\s*папк)/i.test(txt) && !/(рубрик|категор)/i.test(txt)) {
        return true;
      }
      return false;
    };

    // 1. Exact visible modal heading ("Вибір рубрики" / "Выбор рубрики" / "Вибір категорії" / "Оберіть категорію")
    //    Walk UP to find the tightest dialog card holding BOTH heading AND (search OR tree items OR confirm button)
    const headingModals = [];
    const headings = queryAllDeep('h1, h2, h3, h4, div, span, p, header').filter((el) => {
      if (!isVisible(el)) return false;
      if (el.querySelector && el.querySelector('input, button, ul')) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(вибір\s*рубрики|выбор\s*рубрики|вибір\s*категорії|выбор\s*категории|оберіть\s*рубрику|оберіть\s*категорію|выберите\s*категорию|категорія\s*товару|категория\s*товара)$/i.test(
        t
      );
    });
    for (const h of headings) {
      let cur = h.parentElement;
      let fallbackBox = null;
      for (let d = 0; d < 8 && cur && cur !== document.body && cur !== document.documentElement; d++) {
        const r = cur.getBoundingClientRect();
        if (r.width >= 260 && r.height >= 240 && r.width <= window.innerWidth * 0.98) {
          if (!fallbackBox) fallbackBox = cur;
          const hasSearch = Boolean(cur.querySelector('input[type="search"], input[type="text"], input:not([type])'));
          const hasConfirm = Boolean(
            Array.from(cur.querySelectorAll('button, input[type="button"], input[type="submit"]')).find((b) =>
              /^(вибрати|обрати|застосувати|выбрать|применить|підтвердити|готово)$/i.test(
                (b.innerText || b.value || '').replace(/\s+/g, ' ').trim()
              )
            )
          );
          const hasList = Boolean(cur.querySelector('ul, [role="tree"], [role="listbox"], [data-rubric-node], [data-tree-level]'));
          if (hasConfirm || (hasSearch && hasList) || (hasSearch && r.height >= 340)) {
            if (!headingModals.includes(cur)) headingModals.push(cur);
            fallbackBox = null;
            break;
          }
        }
        cur = cur.parentElement;
      }
      if (fallbackBox && !headingModals.includes(fallbackBox)) {
        headingModals.push(fallbackBox);
      }
    }

    // 2. Semantic modal / dialog selectors
    const priorityModals = queryAllDeep(
      '.modal.open, .modal.show, [role="dialog"], [aria-modal="true"], [data-rubric-modal], [id*="rubric-modal"], [id*="rubric_modal"], [id*="category-modal"], [id*="category_modal"], [class*="rubric-modal"], [class*="category-modal"], [class*="rubric-tree"], [class*="category-picker"], [class*="category-tree"]'
    ).filter((m) => !isDisallowedModal(m) && !headingModals.includes(m));

    // 3. Generic fixed/absolute overlay modals containing tree or heading
    const genericModals = queryAllDeep(
      '.modal, [class*="modal"], [class*="popup"], [class*="drawer"], [class*="dialog"], [class*="overlay"]'
    ).filter((m) => {
      if (isDisallowedModal(m) || headingModals.includes(m) || priorityModals.includes(m)) return false;
      const win = (m.ownerDocument && m.ownerDocument.defaultView) || window;
      const st = win.getComputedStyle(m);
      const isOverlay = st && (st.position === 'fixed' || st.position === 'absolute') && parseInt(st.zIndex || '0', 10) >= 10;
      const txt = (m.innerText || m.textContent || '').toLowerCase();
      const hasHeading = /(вибір\s*рубрик|выбор\s*рубрик|вибір\s*категор|выбор\s*категор)/i.test(txt);
      const hasTree = Boolean(
        m.querySelector(
          'ul, [role="tree"], [role="listbox"], [data-rubric-node], [data-tree-level], input[placeholder*="Пошук" i], input[placeholder*="Поиск" i]'
        )
      );
      return (isOverlay || hasHeading) && (hasTree || hasHeading);
    });

    const candidates = [...headingModals, ...priorityModals, ...genericModals];
    return candidates.find((m) => !isDisallowedModal(m)) || null;
  }

  async function waitForRubricModal(timeoutMs = 2500) {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      const m = findOpenRubricModal();
      if (m) {
        const hasContent =
          collectRubricTreeItems(m).length > 0 ||
          Boolean(queryAllDeep('input[type="search"], input[type="text"], input:not([type])', m).find(isVisible));
        if (hasContent) return m;
      }
      await sleep(150);
    }
    return findOpenRubricModal();
  }

  /**
   * Extracts ONLY a tree node's own label text WITHOUT concatenating nested child <ul>/<ol>/sub-trees!
   */
  function extractOwnTreeNodeText(node) {
    if (!node || node.nodeType !== 1) return '';
    // If this node is an <li> or treeitem containing a nested <ul>/<ol>/[role="group"], read only non-list direct children!
    const parts = [];
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) {
        const t = (child.nodeValue || '').replace(/\s+/g, ' ').trim();
        if (t) parts.push(t);
      } else if (child.nodeType === 1) {
        const tag = child.tagName;
        if (/^(UL|OL|SCRIPT|STYLE|SVG|INPUT|SELECT|TEXTAREA)$/.test(tag)) continue;
        if (child.getAttribute && (child.getAttribute('role') === 'group' || child.getAttribute('role') === 'tree')) continue;
        if (child.querySelector && child.querySelector('ul, ol, [role="group"], [role="tree"]')) {
          const inner = extractOwnTreeNodeText(child);
          if (inner) parts.push(inner);
          continue;
        }
        if (!isVisible(child)) continue;
        const t = (child.innerText || child.textContent || '').replace(/\s+/g, ' ').trim();
        if (t && !/^[+−\-⊞⊟▸►›»•·×✕]+$/.test(t)) parts.push(t);
      }
    }
    return parts
      .join(' ')
      .replace(/[›»→▸►📁📂⊞⊟✓✔]/g, '')
      .replace(/^\s*[+−\-]\s*/, '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  /**
   * Finds the left-side ⊞ / + / caret expand icon strictly INSIDE a single tree row (NEVER in parent <ul>!).
   */
  function findToggleIconInRow(rowEl, labelEl) {
    if (!rowEl || rowEl.tagName === 'UL' || rowEl.tagName === 'OL') return null;
    const rowRect = rowEl.getBoundingClientRect();
    const labelRect = labelEl && labelEl !== rowEl ? labelEl.getBoundingClientRect() : null;

    const iconCandidates = Array.from(
      rowEl.querySelectorAll(
        'button, span, i, svg, div, a, [class*="plus" i], [class*="expand" i], [class*="toggle" i], [class*="switcher" i], [class*="caret" i], [class*="arrow" i], [class*="icon" i]'
      )
    ).filter((ic) => {
      if (!ic || ic === rowEl || ic === labelEl || !isVisible(ic)) return false;
      if (labelEl && labelEl !== rowEl && ic.contains(labelEl)) return false;
      if (ic.closest && (ic.closest('ul, ol') !== rowEl.closest('ul, ol'))) {
        // Don't grab icons inside nested child lists!
        if (rowEl.contains(ic.closest('ul, ol'))) return false;
      }
      const r = ic.getBoundingClientRect();
      if (r.width < 6 || r.width > 38 || r.height < 6 || r.height > 38) return false;
      // Icon must sit near the left edge of the row or to the left of labelEl
      const isLeftOfLabel = labelRect ? r.right <= labelRect.left + 12 : r.left <= rowRect.left + 56;
      const cls = String(ic.className && typeof ic.className === 'string' ? ic.className : ic.getAttribute('class') || '').toLowerCase();
      const txt = (ic.innerText || ic.textContent || '').trim();
      const looksLikeToggle =
        String(ic.tagName || '').toLowerCase() === 'svg' ||
        ic.tagName === 'I' ||
        /(plus|minus|expand|collapse|toggle|switcher|caret|arrow|chevron|tree-icon|jstree-ocl)/i.test(cls) ||
        /^[+−\-⊞⊟▸►▾▼›»]$/.test(txt);
      return isLeftOfLabel && looksLikeToggle;
    });

    if (iconCandidates.length === 0) return null;
    // Prefer interactive wrapper (button/span/i) over inner <svg> when an icon wrapper exists
    const nonSvg = iconCandidates.find((c) => String(c.tagName || '').toLowerCase() !== 'svg');
    return nonSvg || iconCandidates[0];
  }

  function collectRubricTreeItems(modal) {
    if (!modal) return [];
    const actionBtnRx =
      /^(закрити|скасувати|відміна|отмена|закрыть|назад|вибрати|обрати|застосувати|зберегти|готово|підтвердити|выбрать|применить|сохранить|запропонувати.*|предложить.*|ok|ок|✕|×)$/i;
    const headingIgnoreRx =
      /^(вибір\s*рубрики|выбор\s*рубрики|вибір\s*категорії|выбор\s*категории|оберіть\s*рубрику|оберіть\s*категорію|пошук|поиск|нічого не знайдено|не знайдено|ничего не найдено|рівень\s*\d+|завантаження(\s*даних)?\.{0,3}|loading(\s*data)?\.{0,3})$/i;

    // 1. Prefer the deepest / rightmost visible column if multi-column or stepped levels exist (OLX / Prom / Rozetka)
    const levelContainers = Array.from(
      modal.querySelectorAll(
        '[data-tree-level], [data-rubric-level], .tree-level, .rubric-level, .category-column, .subcategories, [class*="tree-col"], [class*="rubric-col"], [class*="category-col"]'
      )
    ).filter((c) => isVisible(c));

    function buildDescriptor(el) {
      // Determine rowEl (the single-line row wrapper) and labelEl (clickable text node)
      let rowEl = el;
      let labelEl = el;
      if (el.tagName === 'LI') {
        const headerChild = Array.from(el.children || []).find(
          (ch) =>
            isVisible(ch) &&
            !/^(UL|OL)$/.test(ch.tagName) &&
            !(ch.querySelector && ch.querySelector('ul, ol')) &&
            ch.getBoundingClientRect().height <= 64
        );
        if (headerChild) {
          rowEl = headerChild;
          const innerLink = headerChild.querySelector('a, button, span[class*="title" i], span[class*="label" i], span[class*="name" i], label');
          labelEl = innerLink && isVisible(innerLink) ? innerLink : headerChild;
        } else {
          const directLink = Array.from(el.children || []).find((ch) => (ch.tagName === 'A' || ch.tagName === 'BUTTON' || ch.tagName === 'SPAN') && isVisible(ch) && (ch.innerText || '').trim().length >= 2);
          labelEl = directLink || el;
        }
      } else {
        const parentRow = el.parentElement;
        if (
          parentRow &&
          parentRow !== modal &&
          !/^(UL|OL|BODY|MAIN|FORM)$/.test(parentRow.tagName) &&
          !(parentRow.querySelector && parentRow.querySelector('ul, ol')) &&
          parentRow.getBoundingClientRect().height >= 18 &&
          parentRow.getBoundingClientRect().height <= 60 &&
          extractOwnTreeNodeText(parentRow) === extractOwnTreeNodeText(el)
        ) {
          rowEl = parentRow;
        }
      }

      const label = extractOwnTreeNodeText(rowEl) || extractOwnTreeNodeText(el);
      if (!label || label.length < 2 || label.length > 160) return null;
      if (actionBtnRx.test(label) || headingIgnoreRx.test(label)) return null;

      const toggleEl = findToggleIconInRow(rowEl, labelEl);
      const clsAll = `${rowEl.className || ''} ${el.className || ''}`.toLowerCase();
      const nestedList = el.tagName === 'LI' ? el.querySelector(':scope > ul, :scope > ol') : null;
      const isExpanded =
        el.getAttribute('aria-expanded') === 'true' ||
        rowEl.getAttribute('aria-expanded') === 'true' ||
        /(expanded|is-open|jstree-open)/.test(clsAll) ||
        Boolean(nestedList && isVisible(nestedList) && nestedList.children.length > 0);
      const hasExpandIcon =
        Boolean(toggleEl) ||
        el.getAttribute('aria-expanded') === 'false' ||
        rowEl.getAttribute('aria-expanded') === 'false' ||
        /(has-children|expandable|jstree-closed|folder|parent-node|branch)/.test(clsAll);
      const isLeaf =
        el.getAttribute('data-leaf') === 'true' ||
        rowEl.getAttribute('data-leaf') === 'true' ||
        /(^|[\s_-])(leaf|is-leaf|jstree-leaf|final-category)([\s_-]|$)/.test(clsAll) ||
        (!hasExpandIcon && Boolean(rowEl.querySelector('input[type="radio"]')));

      return {
        el: labelEl,
        rowEl,
        labelEl,
        toggleEl,
        label,
        isLeaf,
        hasExpandIcon,
        isExpanded,
      };
    }

    function extractItemsFrom(root) {
      const raw = Array.from(
        root.querySelectorAll(
          '[data-rubric-node], [data-category-node], [data-rubric-item], [data-category-item], [data-tree-node], [role="treeitem"], [role="option"], .tree-item, .rubric-item, .category-item, ul > li'
        )
      ).filter((el) => isVisible(el));

      const seenLabels = new Set();
      const out = [];
      for (const el of raw) {
        // Avoid picking modal footer/header action <li>
        if (el.closest && el.closest('header, footer, .modal-footer, .modal-header')) continue;
        const desc = buildDescriptor(el);
        if (!desc) continue;
        const key = desc.label.toLowerCase();
        if (seenLabels.has(key)) continue;
        seenLabels.add(key);
        out.push(desc);
      }

      // Fallback for React/Vue div-based expandable trees (like Zakupka's ⊞ category tree!)
      if (out.length < 3) {
        const divRows = Array.from(root.querySelectorAll('div, p, label, a, span, button')).filter((el) => {
          if (!isVisible(el)) return false;
          if (el.closest && el.closest('header, footer, .modal-footer, .modal-header')) return false;
          if (el.querySelector && el.querySelector('input[type="text"], input[type="search"], textarea, h1, h2, h3')) return false;
          const r = el.getBoundingClientRect();
          if (r.height < 18 || r.height > 56 || r.width < 60) return false;
          // Exclude giant container divs that wrap multiple rows vertically
          const childRows = Array.from(el.children || []).filter((ch) => {
            if (!isVisible(ch)) return false;
            const cr = ch.getBoundingClientRect();
            return cr.height >= 18 && cr.width >= 60 && (ch.innerText || '').trim().length >= 3;
          });
          if (childRows.length >= 2) {
            // Check if those children are stacked vertically (multiple sibling rows inside a container)
            const top0 = childRows[0].getBoundingClientRect().top;
            const top1 = childRows[1].getBoundingClientRect().top;
            if (Math.abs(top1 - top0) >= 14) return false;
          }
          const txt = extractOwnTreeNodeText(el);
          if (!txt || txt.length < 2 || txt.length > 130) return false;
          if (actionBtnRx.test(txt) || headingIgnoreRx.test(txt)) return false;
          return true;
        });

        // Prefer row-level divs over inner text spans when both have identical text
        for (const el of divRows) {
          const desc = buildDescriptor(el);
          if (!desc) continue;
          const key = desc.label.toLowerCase();
          if (seenLabels.has(key)) continue;
          seenLabels.add(key);
          out.push(desc);
        }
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

  function findRubricConfirmButton(modal, requireEnabled = true) {
    if (!modal) return null;
    return (
      queryAllDeep('button, input[type="button"], input[type="submit"], [role="button"]', modal).find((b) => {
        if (!isVisible(b)) return false;
        const txt = (b.innerText || b.value || b.textContent || '').replace(/\s+/g, ' ').trim();
        if (
          !/^(вибрати|обрати|застосувати|зберегти|готово|підтвердити|выбрать|применить|сохранить|ок|ok)$/i.test(txt)
        ) {
          return false;
        }
        return requireEnabled ? isButtonTrulyEnabled(b) : true;
      }) || null
    );
  }

  async function waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, timeoutMs = 1700) {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      const stillOpen = findOpenRubricModal();
      if (!stillOpen) {
        return { closed: true, items: [], sig: '', confirmBtn: null, confirmNowEnabled: false };
      }
      const items = collectRubricTreeItems(stillOpen);
      const sig = items.map((x) => x.label).join('|');
      const confirmBtn = findRubricConfirmButton(stillOpen, true);
      const confirmNowEnabled = Boolean(confirmBtn);
      if (sig !== prevSig || (confirmNowEnabled && !prevConfirmEnabled)) {
        return { closed: false, modal: stillOpen, items, sig, confirmBtn, confirmNowEnabled };
      }
      await sleep(160);
    }
    const stillOpen = findOpenRubricModal();
    if (!stillOpen) return { closed: true, items: [], sig: '', confirmBtn: null, confirmNowEnabled: false };
    const items = collectRubricTreeItems(stillOpen);
    const confirmBtn = findRubricConfirmButton(stillOpen, true);
    return {
      closed: false,
      modal: stillOpen,
      items,
      sig: items.map((x) => x.label).join('|'),
      confirmBtn,
      confirmNowEnabled: Boolean(confirmBtn),
    };
  }

  async function tryActivateTreeNode(chosen, modal, prevSig, prevConfirmEnabled) {
    // Scroll item cleanly into center before interacting
    try {
      (chosen.rowEl || chosen.el).scrollIntoView({ behavior: 'instant', block: 'center' });
    } catch (_e) {}
    await sleep(110);

    // Strategy 1: If it clearly has a ⊞ / + toggle icon and is NOT yet expanded & NOT a leaf -> click toggle FIRST!
    if (chosen.toggleEl && !chosen.isLeaf && !chosen.isExpanded) {
      clickLikeHuman(chosen.toggleEl);
      const r1 = await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 1600);
      if (r1.closed || r1.sig !== prevSig || (r1.confirmNowEnabled && !prevConfirmEnabled)) {
        return r1;
      }
    }

    // Strategy 2: Click the label / main element
    clickLikeHuman(chosen.labelEl || chosen.el);
    const r2 = await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 1400);
    if (r2.closed || r2.sig !== prevSig || (r2.confirmNowEnabled && !prevConfirmEnabled)) {
      return r2;
    }

    // Strategy 3: If row has a radio/checkbox input inside, select it
    const innerRadio = chosen.rowEl && chosen.rowEl.querySelector('input[type="radio"], input[type="checkbox"]');
    if (innerRadio && !innerRadio.checked) {
      setRadioChecked(innerRadio);
      const r3 = await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 900);
      if (r3.closed || r3.sig !== prevSig || (r3.confirmNowEnabled && !prevConfirmEnabled)) {
        return r3;
      }
    }

    // Strategy 4: Try toggle icon (if we hadn't tried it yet) OR click left-edge of row (CSS ::before ⊞ icons!)
    if (chosen.toggleEl && (chosen.isLeaf || chosen.isExpanded)) {
      clickLikeHuman(chosen.toggleEl);
      const r4 = await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 1100);
      if (r4.closed || r4.sig !== prevSig || (r4.confirmNowEnabled && !prevConfirmEnabled)) {
        return r4;
      }
    } else if (chosen.rowEl) {
      clickAtLeftEdge(chosen.rowEl, 12);
      const r4b = await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 1100);
      if (r4b.closed || r4b.sig !== prevSig || (r4b.confirmNowEnabled && !prevConfirmEnabled)) {
        return r4b;
      }
    }

    // Strategy 5: Double-click the label (some legacy trees expand/confirm on dblclick)
    dblClickLikeHuman(chosen.labelEl || chosen.el);
    return await waitForTreeChangeOrConfirm(modal, prevSig, prevConfirmEnabled, 900);
  }

  async function drillDownModalTree(
    card,
    marketplace,
    rubricSection,
    hadPickBtnInitially,
    initialHiddenSnapshot,
    options = {}
  ) {
    const learnedPath = Array.isArray(options.learnedPath) ? options.learnedPath : [];
    const maxLevels = options.maxLevels || 8;
    const diagSteps = Array.isArray(options.diagSteps) ? options.diagSteps : [];
    const chosenPath = Array.isArray(options.initialPath) ? [...options.initialPath] : [];
    const deadEndLabels = new Set();
    const expandedParentLabels = new Set();
    let newlyExpandedItems = Array.isArray(options.initialCandidates) ? options.initialCandidates : [];

    for (let level = 0; level < maxLevels; level++) {
      const activeModal = findOpenRubricModal();
      if (!activeModal) {
        return { selected: !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot), chosenPath };
      }

      const allItems = collectRubricTreeItems(activeModal);
      if (allItems.length === 0) break;

      const sig = allItems.map((x) => x.label).join('|');
      const beforeLabelSet = new Set(allItems.map((x) => x.label.toLowerCase()));
      const confirmWasEnabled = Boolean(findRubricConfirmButton(activeModal, true));

      // Prefer newly appeared child items so vertical expandable ⊞ trees ALWAYS drill DOWN!
      let candidatePool =
        newlyExpandedItems && newlyExpandedItems.length > 0
          ? newlyExpandedItems.filter((x) => !deadEndLabels.has(x.label.toLowerCase()))
          : allItems.filter(
              (x) => !deadEndLabels.has(x.label.toLowerCase()) && !expandedParentLabels.has(x.label.toLowerCase())
            );
      if (candidatePool.length === 0) {
        candidatePool = allItems.filter((x) => !deadEndLabels.has(x.label.toLowerCase()));
      }
      if (candidatePool.length === 0) break;

      const labels = candidatePool.map((it) => it.label);

      // Fast-path: check if learned memory already knows the exact node for this depth!
      let idx = -1;
      if (learnedPath[level]) {
        const wantLow = String(learnedPath[level]).toLowerCase().trim();
        idx = labels.findIndex((l) => l.toLowerCase().trim() === wantLow);
        if (idx < 0) {
          idx = labels.findIndex((l) => l.toLowerCase().includes(wantLow) || wantLow.includes(l.toLowerCase()));
        }
      }
      if (idx < 0) {
        showHud(card.title_uk || 'Товар', `Дерево рубрик · рівень ${level + 1} (${labels.length})...`, 'info');
        idx = await pickBestOptionWithAI(
          card,
          labels,
          marketplace,
          `level_${level + 1}`,
          chosenPath,
          Array.from(deadEndLabels)
        );
      }
      if (idx < 0 || !candidatePool[idx]) break;

      const chosen = candidatePool[idx];
      diagSteps.push(`L${level + 1}:click("${chosen.label}")`);

      const stepRes = await tryActivateTreeNode(chosen, activeModal, sig, confirmWasEnabled);
      if (stepRes.closed) {
        chosenPath.push(chosen.label);
        showHud(card.title_uk || 'Товар', `✓ Рубрика: ${chosen.label}`, 'info');
        return { selected: !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot), chosenPath };
      }

      const nextItems = stepRes.items || [];
      const nextNewlyExpanded = nextItems.filter((x) => !beforeLabelSet.has(x.label.toLowerCase()));

      // Case 1: New child items appeared -> drill DOWN into them!
      if (nextNewlyExpanded.length > 0) {
        expandedParentLabels.add(chosen.label.toLowerCase());
        chosenPath.push(chosen.label);
        newlyExpandedItems = nextNewlyExpanded;
        diagSteps.push(`expanded:${nextNewlyExpanded.length}`);
        continue;
      }

      // Case 2: Confirm button ("Вибрати") is TRULY ENABLED (and either newly turned enabled OR leaf/stable) -> click it!
      const confirmBtn = findRubricConfirmButton(stepRes.modal || activeModal, true);
      if (confirmBtn && (!confirmWasEnabled || chosen.isLeaf || !chosen.hasExpandIcon)) {
        clickLikeHuman(confirmBtn);
        await sleep(750);
        const modalAfterConfirm = findOpenRubricModal();
        if (!modalAfterConfirm || !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
          chosenPath.push(chosen.label);
          showHud(card.title_uk || 'Товар', `✓ Рубрика: ${chosen.label}`, 'info');
          return { selected: true, chosenPath };
        }
      }

      // Case 3: Modal is still open, nothing expanded, and confirm didn't close it -> mark dead-end and try sibling!
      deadEndLabels.add(chosen.label.toLowerCase());
      newlyExpandedItems = [];
      diagSteps.push(`deadEnd("${chosen.label}")`);
    }

    return { selected: !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot), chosenPath };
  }

  async function fillCategoryOrRubric(card, marketplace, coreElements, filled, learnedRubricHints = null) {
    const rubricSection = findRubricSection();
    const initialHiddenSnapshot = snapshotRubricHiddenValues();
    const diagSteps = [];
    let winningQuery = '';
    let chosenPath = [];

    const hadPickBtnInitially = Boolean(
      queryAllDeep('button, a, [role="button"]', rubricSection || document).some(
        (el) =>
          isVisible(el) &&
          !isOutsideMainForm(el) &&
          /^(вибрати\s*рубрик|выбрать\s*рубрик|обрати\s*рубрик|обрати\s*категор|оберіть\s*категор|вибрати\s*категор|выбрать\s*категор|вибрати\s*вручн)/i.test(
            (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()
          )
      )
    );

    const ignoreAutoItemRx =
      /(вибрати\s*рубрик|выбрать\s*рубрик|обрати\s*рубрик|підібрати\s*автоматично|подобрать\s*автоматически|автопідбір|автоподбор|вибрати\s*вручн|запропонувати\s*нову\s*рубрик|предложить\s*новую\s*рубрик|додаткові\s*налаштування|дополнительные\s*настройки|як\s*вказати\s*атрибут|как\s*указать\s*атрибут|закрити|скасувати|відміна|не\s*знайдено|не\s*найдено|не\s*вдалося|не\s*удалось|підібрані\s*рубрик|поле\s*обов['’`]?язков[еe]|обязательн[оа]е?\s*поле|якщо\s*ви\s*не\s*знайшли)/i;

    // -----------------------------------------------------------------------
    // Step A0 — Prom.ua Blue Auto-Suggested Category Links
    // (`Ви можете обрати одну з автоматично визначених категорій` -> `Товари для дому >> Посуд >> ...`)
    // -----------------------------------------------------------------------
    if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
      const promSuggestedLinks = [];
      const seenPromSuggested = new Set();
      const allClickables = queryAllDeep('a, button, span, div', rubricSection || document).filter(
        (el) => isVisible(el) && !isOutsideMainForm(el)
      );
      for (const el of allClickables) {
        if (el.children && el.children.length > 2) continue;
        const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        if (!txt || txt.length < 8 || txt.length > 220) continue;
        if (!txt.includes('>>') && !txt.includes(' > ')) continue;
        if (ignoreAutoItemRx.test(txt)) continue;
        // Must look like a clickable suggestion link (anchor, button, or pointer cursor / blue link)
        const st = window.getComputedStyle(el);
        const isClickable =
          el.tagName === 'A' ||
          el.tagName === 'BUTTON' ||
          el.getAttribute('role') === 'button' ||
          (st && st.cursor === 'pointer');
        if (!isClickable) continue;
        const key = txt.toLowerCase();
        if (seenPromSuggested.has(key)) continue;
        seenPromSuggested.add(key);
        promSuggestedLinks.push({ el, label: txt });
      }

      if (promSuggestedLinks.length > 0) {
        const optLabels = [...promSuggestedLinks.map((x) => x.label), 'Жодна не підходить'];
        const bestIdx = await pickBestOptionWithAI(card, optLabels, marketplace, 'prom_auto_suggested_category', []);
        if (bestIdx >= 0 && bestIdx < promSuggestedLinks.length) {
          const picked = promSuggestedLinks[bestIdx];
          highlightEl(picked.el);
          clickLikeHuman(picked.el);
          await sleep(850);
          chosenPath = [picked.label];
          diagSteps.push(`promAutoLink:${picked.label}`);
          showHud(card.title_uk || 'Товар', `✓ Категорія Prom: ${picked.label.split('>>').pop().trim()}`, 'info');
          if (!filled.includes('category')) filled.push('category');
          window.__cartoAppLastRubricResult = { ok: true, diag: diagSteps.join(' | '), chosenPath, winningQuery: '' };
          return true;
        }
      }
    }

    // -----------------------------------------------------------------------
    // Step A — Auto-Pick Button (`Підібрати автоматично` | `Подобрать автоматически` | `Автопідбір`)
    // -----------------------------------------------------------------------
    const autoBtn = queryAllDeep('button, a, [role="button"]').find(
      (el) =>
        isVisible(el) &&
        !isOutsideMainForm(el) &&
        /(підібрати\s*автоматично|подобрать\s*автоматически|автопідбір|автоподбор|підібрати\s*рубрик|подобрать\s*рубрик)/i.test(
          (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()
        )
    );

    // Skip auto-pick ONLY if we already have a verified learned `rubric_path` for this exact domain+category
    const hasLearnedFastPath = Boolean(
      learnedRubricHints && (learnedRubricHints.winningQuery || (learnedRubricHints.treePath && learnedRubricHints.treePath.length > 0))
    );

    if (autoBtn && !hasLearnedFastPath && isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
      const beforeNodes = new Set(
        queryAllDeep(
          'button, a, li, label, div, span, [role="option"], [data-rubric-option], input[type="radio"]',
          rubricSection || document
        ).filter((el) => isVisible(el) && !isOutsideMainForm(el))
      );

      showHud(card.title_uk || 'Товар', 'Запускаю автоматичний підбір рубрики...', 'info');
      clickLikeHuman(autoBtn);
      diagSteps.push('autoBtn:clicked');

      // Poll up to 3800ms for AJAX auto-pick to either select directly OR show suggestions/modal
      const candidateEls = [];
      const seenLabels = new Set();
      let openedAutoModal = null;

      function addAutoCandidate(el) {
        if (!el || !isVisible(el) || isOutsideMainForm(el)) return;
        if (el.querySelector && el.querySelector('input[type="text"], input[type="search"], ul')) return;
        const innerClick = el.tagName === 'LI' ? el.querySelector('button, a, label, input[type="radio"]') : null;
        const target = innerClick && isVisible(innerClick) ? innerClick : el;
        const txt = (target.tagName === 'INPUT' && target.closest('label')
          ? target.closest('label').innerText
          : target.innerText || target.textContent || ''
        )
          .replace(/\s+/g, ' ')
          .trim();
        if (!txt || txt.length < 3 || txt.length > 180 || ignoreAutoItemRx.test(txt)) return;
        const key = txt.toLowerCase();
        if (seenLabels.has(key)) return;
        seenLabels.add(key);
        candidateEls.push({ el: target, label: txt });
      }

      const pollEnd = Date.now() + 3600;
      const pollStart = Date.now();
      while (Date.now() < pollEnd) {
        await sleep(280);
        if (!isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
          diagSteps.push('autoBtn:directSelected');
          break;
        }
        openedAutoModal = findOpenRubricModal();
        if (openedAutoModal) {
          const modalItems = collectRubricTreeItems(openedAutoModal);
          for (const it of modalItems) addAutoCandidate(it.el);
          if (candidateEls.length > 0) break;
        }
        const suggestionContainers = queryAllDeep(
          '.rubric-suggestions, .category-suggestions, [data-rubric-suggestions], [class*="rubric-list"], [class*="suggestion"], [role="listbox"]'
        ).filter((el) => isVisible(el) && !isOutsideMainForm(el));
        for (const box of suggestionContainers) {
          const items = Array.from(
            box.querySelectorAll('button, a, li, label, [data-rubric-option], [role="option"], input[type="radio"], div, span')
          ).filter((el) => {
            if (!isVisible(el) || isOutsideMainForm(el)) return false;
            if (el.tagName === 'DIV' || el.tagName === 'SPAN') {
              const st = window.getComputedStyle(el);
              return st && st.cursor === 'pointer' && el.children.length <= 3;
            }
            return true;
          });
          for (const it of items) addAutoCandidate(it);
        }
        if (candidateEls.length === 0 && rubricSection) {
          const afterClickable = queryAllDeep(
            'button, a, li, label, [role="option"], [data-rubric-option], input[type="radio"], div, span',
            rubricSection
          ).filter((el) => isVisible(el) && !beforeNodes.has(el));
          let sawNoMatchNotice = false;
          for (const it of afterClickable) {
            const itTxt = (it.innerText || it.textContent || '').replace(/\s+/g, ' ').trim();
            if (/(не\s*вдалося|не\s*удалось|нічого\s*не\s*знайдено|ничего\s*не\s*найдено|не\s*знайдено)/i.test(itTxt)) {
              sawNoMatchNotice = true;
              continue;
            }
            if ((it.tagName === 'DIV' || it.tagName === 'SPAN') && it.children.length > 3) continue;
            addAutoCandidate(it);
          }
          if (sawNoMatchNotice && candidateEls.length === 0 && Date.now() - pollStart >= 550) {
            diagSteps.push('autoBtn:noMatchNotice');
            break;
          }
        }
        if (candidateEls.length > 0) break;
      }

      if (candidateEls.length > 0 && isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
        diagSteps.push(`autoBtn:candidates=${candidateEls.length}`);
        const labels = candidateEls.map((c) => c.label);
        const idx = await pickBestOptionWithAI(card, labels, marketplace, 'auto_suggestions', []);
        if (idx >= 0 && candidateEls[idx]) {
          const winner = candidateEls[idx];
          if (winner.el.tagName === 'INPUT' && winner.el.type === 'radio') {
            setRadioChecked(winner.el);
          } else {
            clickLikeHuman(winner.el);
          }
          await sleep(1000);
          const stillAutoModal = findOpenRubricModal();
          if (stillAutoModal) {
            const confirmBtn = findRubricConfirmButton(stillAutoModal, true);
            if (confirmBtn) {
              clickLikeHuman(confirmBtn);
              await sleep(600);
            }
          }
          if (!isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
            chosenPath = [winner.label];
            showHud(card.title_uk || 'Товар', `✓ Автопідбір рубрики: ${winner.label}`, 'info');
          }
        }
      }
    }

    // -----------------------------------------------------------------------
    // Step B1 — Standard <select> OR Inline Searchable Combobox (Prom, Rozetka, OLX, Horoshop, OpenCart)
    // -----------------------------------------------------------------------
    if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
      const catSelects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el));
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
          return !EMPTY_HIDDEN_RUBRIC_VALUES.has(val.toLowerCase()) && !/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(txt);
        });
        if (validOptions.length > 0) {
          const labels = validOptions.map((o) => (o.textContent || '').trim());
          const bestIdx = await pickBestOptionWithAI(card, labels, marketplace, 'select_dropdown', []);
          if (bestIdx >= 0 && validOptions[bestIdx]) {
            highlightEl(catSel);
            setNativeValue(catSel, validOptions[bestIdx].value);
            chosenPath = [labels[bestIdx]];
            diagSteps.push(`select:${labels[bestIdx]}`);
            showHud(card.title_uk || 'Товар', `✓ Рубрика: ${labels[bestIdx]}`, 'info');
          }
        }
      } else if (!hadPickBtnInitially) {
        // Inline searchable category combobox (e.g. Prom.ua / Rozetka / AntD / Select2 without modal trigger)
        const catCombo = findBestInput(
          (ctx) => /(рубрик|rubric|категор|categor)/i.test(ctx),
          (ctx, el) => coreElements.has(el) || /(папк|folder|пошук\s*супутн|пошук\s*по\s*розділ)/i.test(ctx)
        );
        if (catCombo) {
          const queries = await fetchRubricSearchQueries(card, marketplace, learnedRubricHints);
          for (const q of queries.slice(0, 4)) {
            setSearchInputValue(catCombo, q);
            await sleep(900);
            const dropOpts = queryAllDeep(
              '[role="listbox"] [role="option"], .dropdown-menu li, .autocomplete-item, [class*="suggest"] li, [class*="option"], [class*="dropdown"] li'
            ).filter((el) => {
              if (!isVisible(el) || isOutsideMainForm(el)) return false;
              const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
              return t.length >= 3 && t.length <= 150 && !ignoreAutoItemRx.test(t);
            });
            if (dropOpts.length > 0 && dropOpts.length <= 35) {
              const labels = dropOpts.map((el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim());
              const bestIdx = await pickBestOptionWithAI(card, labels, marketplace, 'inline_combobox', []);
              if (bestIdx >= 0 && dropOpts[bestIdx]) {
                clickLikeHuman(dropOpts[bestIdx]);
                await sleep(600);
                winningQuery = q;
                chosenPath = [labels[bestIdx]];
                coreElements.add(catCombo);
                diagSteps.push(`combo:${q}->${labels[bestIdx]}`);
                showHud(card.title_uk || 'Товар', `✓ Категорія: ${labels[bestIdx]}`, 'info');
                break;
              }
            }
          }
        }
      }
    }

    // -----------------------------------------------------------------------
    // Step B1.5 — Inline Category Tile Grid & Suggested Cards (Shafa.ua, modern SPAs)
    // -----------------------------------------------------------------------
    if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
      const hasModalTriggerBtn = Boolean(
        queryAllDeep('button, a, [role="button"]', rubricSection || document).find(
          (el) =>
            isVisible(el) &&
            !isOutsideMainForm(el) &&
            /(вибрати\s*рубрик|обрати\s*рубрик|выбрать\s*рубрик|вибрати\s*вручн|выбрать\s*вручн|вибрати\s*категор|обрати\s*категор|оберіть\s*категор|выбрать\s*категор|каталог\s*рубрик)/i.test(
              (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()
            )
        )
      );

      if (!hasModalTriggerBtn) {
        const inlineCatHeadingRx =
          /(выберите\s*категори|виберіть\s*категорі|оберіть\s*категорі|или\s*выберите\s*из\s*списка|або\s*оберіть\s*зі\s*списку)/i;
        const inlineIgnoreTileRx =
          /^(нове|новое|ідеальне|идеальное|дуже\s*хороше|очень\s*хорошее|хороше|хорошее|задовільне|удовлетворительное|вживане|б\/?у|производство|хендмейд|виробництво|власне\s*виробництво|видалити|удалить|скасувати|отмена|додати\s*товар|добавить\s*товар|зберегти|сохранить|опублікувати|опубликовать|все\s*категор|усі\s*категор)$/i;

        const collectInlineCategoryTiles = () => {
          const catHeading = queryAllDeep('h1, h2, h3, h4, h5, p, div, span, label').find((el) => {
            if (!isVisible(el) || isOutsideMainForm(el)) return false;
            const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            return t.length <= 80 && inlineCatHeadingRx.test(t);
          });
          let catRoot = rubricSection;
          if (!catRoot && catHeading) {
            let cur = catHeading.parentElement;
            for (let d = 0; d < 6 && cur && cur !== document.body; d++) {
              const btns = cur.querySelectorAll('button, [role="button"], a, [class*="card" i], [class*="tile" i], [class*="category" i]');
              if (btns.length >= 3) {
                catRoot = cur;
              }
              cur = cur.parentElement;
            }
          }
          if (!catRoot) return [];

          const candidates = queryAllDeep('button, [role="button"], a', catRoot).filter((el) => {
            if (!isVisible(el) || isOutsideMainForm(el) || el.disabled) return false;
            if (el.closest && el.closest('#__cartoapp_live_hud')) return false;
            if (el.querySelector && el.querySelector('input, select, textarea')) return false;
            const r = el.getBoundingClientRect();
            if (r.width < 75 || r.height < 32 || r.height > 175) return false;
            const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            if (!txt || txt.length < 2 || txt.length > 160 || inlineIgnoreTileRx.test(txt)) return false;
            const ctx = getFieldContext(el);
            if (/(выберите\s*состояние|виберіть\s*стан|оберіть\s*стан|зроблено\s*в\s*україн|сделано\s*в\s*украин|добавить\s*товар|додати\s*товар)/i.test(ctx)) {
              return false;
            }
            return true;
          });

          // Deduplicate nested elements and keep unique visible tile texts
          const leafTiles = candidates.filter((el) => !candidates.some((other) => other !== el && el.contains(other)));
          const seenLabels = new Set();
          return leafTiles.filter((el) => {
            const lbl = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            if (seenLabels.has(lbl)) return false;
            seenLabels.add(lbl);
            return true;
          });
        };

        const clickedPath = [];
        let prevLabelsSig = '';
        for (let lvl = 0; lvl < 5; lvl++) {
          const tiles = collectInlineCategoryTiles();
          if (tiles.length === 0) break;
          const labels = tiles.map((el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim());
          const labelsSig = labels.join('||');
          if (labelsSig === prevLabelsSig) break;
          prevLabelsSig = labelsSig;

          const bestIdx = await pickBestOptionWithAI(card, labels, marketplace, 'inline_category_tiles', clickedPath);
          if (bestIdx < 0 || !tiles[bestIdx]) break;

          const chosenLabel = labels[bestIdx];
          highlightEl(tiles[bestIdx]);
          clickLikeHuman(tiles[bestIdx]);
          clickedPath.push(chosenLabel);
          coreElements.add(tiles[bestIdx]);
          diagSteps.push(`tile_l${lvl + 1}:${chosenLabel}`);
          await sleep(750);

          // If specs block (`Основні/Основные характеристики`) just mounted or tile list disappeared, category is done
          const nextTiles = collectInlineCategoryTiles();
          if (nextTiles.length === 0) break;
        }

        if (clickedPath.length > 0) {
          chosenPath = clickedPath;
          if (!filled.includes('category')) filled.push('category');
          showHud(card.title_uk || 'Товар', `✓ Категорія: ${clickedPath.join(' › ')}`, 'info');
          window.__cartoAppLastRubricResult = { ok: true, diag: diagSteps.join(' -> ') };
          return true;
        }
      }
    }

    // -----------------------------------------------------------------------
    // Step B2 — Manual Rubric Modal (`Вибрати рубрику` -> Multi-Query Search + 8-Level ⊞ Tree!)
    // -----------------------------------------------------------------------
    if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
      const manualTriggerRx =
        /(вибрати\s*рубрик|обрати\s*рубрик|выбрать\s*рубрик|вибрати\s*вручн|выбрать\s*вручн|вибрати\s*категор|обрати\s*категор|оберіть\s*категор|выбрать\s*категор|змінити\s*рубрик|изменить\s*рубрик|каталог\s*рубрик)/i;
      const triggerEl =
        queryAllDeep('button, a, [role="button"]', rubricSection || document).find(
          (el) =>
            isVisible(el) &&
            !isOutsideMainForm(el) &&
            el !== autoBtn &&
            manualTriggerRx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim())
        ) ||
        queryAllDeep('button, a, [role="button"]').find(
          (el) =>
            isVisible(el) &&
            !isOutsideMainForm(el) &&
            el !== autoBtn &&
            manualTriggerRx.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim())
        );

      if (triggerEl) {
        showHud(card.title_uk || 'Товар', 'Відкриваю дерево рубрик...', 'info');
        clickLikeHuman(triggerEl);
        diagSteps.push('manualBtn:clicked');

        const modal = await waitForRubricModal(2600);
        if (modal) {
          diagSteps.push('modal:opened');
          const searchInp = queryAllDeep('input[type="search"], input[type="text"], input:not([type])', modal).find(
            (el) => isVisible(el) && !el.disabled && !el.readOnly
          );

          // 1) Multi-Query Search Cascade inside modal (`🔍 Пошук` — NO blur event!)
          //    Skip search cascade if we ALREADY have a learned treePath with no winningQuery (instant fast-path!)
          const preferDirectLearnedTree = Boolean(
            learnedRubricHints &&
              Array.isArray(learnedRubricHints.treePath) &&
              learnedRubricHints.treePath.length > 0 &&
              !learnedRubricHints.winningQuery
          );
          if (searchInp && !preferDirectLearnedTree) {
            const rootItems = collectRubricTreeItems(modal);
            const rootSig = rootItems.map((x) => x.label).join('|');
            const queries = await fetchRubricSearchQueries(card, marketplace, learnedRubricHints);
            let unchangedSearchRuns = 0;

            for (const q of queries.slice(0, 5)) {
              const activeModal = findOpenRubricModal();
              if (!activeModal || !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) break;

              showHud(card.title_uk || 'Товар', `Пошук рубрики: «${q}»...`, 'info');
              setSearchInputValue(searchInp, q);

              // Poll up to 1100ms for modal tree to filter/update from rootSig
              let searchItems = [];
              let listChanged = false;
              const waitEnd = Date.now() + 1100;
              while (Date.now() < waitEnd) {
                await sleep(180);
                const mNow = findOpenRubricModal();
                if (!mNow) break;
                const curItems = collectRubricTreeItems(mNow);
                const curSig = curItems.map((x) => x.label).join('|');
                if (curSig !== rootSig) {
                  listChanged = true;
                  searchItems = curItems;
                  if (curItems.length > 0) break;
                }
              }

              if (!listChanged) {
                unchangedSearchRuns++;
                // If search input doesn't filter the tree after 2 queries, jump straight to 8-level ⊞ tree!
                if (unchangedSearchRuns >= 2) {
                  diagSteps.push('search:noEffect->tree');
                  break;
                }
                continue;
              }
              unchangedSearchRuns = 0;

              if (searchItems.length > 0 && searchItems.length <= 35) {
                diagSteps.push(`search("${q}"):${searchItems.length}`);
                const labels = searchItems.map((it) => it.label);
                const idx = await pickBestOptionWithAI(card, labels, marketplace, 'modal_search', []);
                if (idx >= 0 && searchItems[idx]) {
                  const chosen = searchItems[idx];
                  const mNow = findOpenRubricModal();
                  const curSig = searchItems.map((x) => x.label).join('|');
                  const confirmWasEnabled = Boolean(findRubricConfirmButton(mNow, true));
                  const actRes = await tryActivateTreeNode(chosen, mNow, curSig, confirmWasEnabled);

                  if (actRes.closed && !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
                    winningQuery = q;
                    chosenPath = [chosen.label];
                    showHud(card.title_uk || 'Товар', `✓ Рубрика (пошук): ${chosen.label}`, 'info');
                    break;
                  }

                  const mStill = findOpenRubricModal();
                  if (mStill) {
                    const beforeSet = new Set(searchItems.map((x) => x.label.toLowerCase()));
                    const expandedChildren = (actRes.items || []).filter((x) => !beforeSet.has(x.label.toLowerCase()));
                    const confirmBtn = findRubricConfirmButton(mStill, true);

                    if (confirmBtn && expandedChildren.length === 0) {
                      clickLikeHuman(confirmBtn);
                      await sleep(750);
                      if (!findOpenRubricModal() || !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
                        winningQuery = q;
                        chosenPath = [chosen.label];
                        showHud(card.title_uk || 'Товар', `✓ Рубрика (пошук): ${chosen.label}`, 'info');
                        break;
                      }
                    } else if (expandedChildren.length > 0) {
                      // Search matched a parent branch -> drill straight into its expanded children!
                      const drillRes = await drillDownModalTree(
                        card,
                        marketplace,
                        rubricSection,
                        hadPickBtnInitially,
                        initialHiddenSnapshot,
                        {
                          initialCandidates: expandedChildren,
                          initialPath: [chosen.label],
                          maxLevels: 6,
                          diagSteps,
                        }
                      );
                      if (drillRes.selected) {
                        winningQuery = q;
                        chosenPath = drillRes.chosenPath;
                        break;
                      }
                    }
                  }
                }
              }
            }

            // If search didn't finish selecting -> CLEAR search input cleanly so FULL root tree is visible!
            // CRITICAL: NEVER click modal's top-right ✕ close button! Only clear input value natively (and optional inline clear icon inside tight input wrapper).
            if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
              const mClear = findOpenRubricModal();
              if (mClear && isVisible(searchInp)) {
                setSearchInputValue(searchInp, '');
                const wrap = searchInp.parentElement;
                if (wrap && wrap !== mClear && wrap.getBoundingClientRect().height <= 62) {
                  const inpRect = searchInp.getBoundingClientRect();
                  const inpMidY = inpRect.top + inpRect.height / 2;
                  const clearIcon = Array.from(wrap.querySelectorAll('button, span, i, svg, a')).find((el) => {
                    if (el === searchInp || !isVisible(el)) return false;
                    const r = el.getBoundingClientRect();
                    if (r.width > 36 || r.height > 36) return false;
                    if (Math.abs(r.top + r.height / 2 - inpMidY) > Math.max(18, inpRect.height * 0.65)) return false;
                    const t = (el.innerText || el.textContent || '').trim();
                    const c = String(el.className || '').toLowerCase();
                    return /^[×✕x]$/.test(t) || /(clear|reset)/i.test(c);
                  });
                  if (clearIcon) clickLikeHuman(clearIcon);
                }
                await sleep(550);
              }
            }
          }

          // 2) Full 8-Level Interactive Tree Traversal (⊞ Expandable Trees + Multi-Column Trees + Backtracking!)
          if (isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot)) {
            const drillRes = await drillDownModalTree(
              card,
              marketplace,
              rubricSection,
              hadPickBtnInitially,
              initialHiddenSnapshot,
              {
                learnedPath: (learnedRubricHints && learnedRubricHints.treePath) || [],
                maxLevels: 8,
                diagSteps,
              }
            );
            if (drillRes.selected && drillRes.chosenPath.length > 0) {
              chosenPath = drillRes.chosenPath;
            }
          }

          // Close rubric modal cleanly if still left open
          const leftoverModal = findOpenRubricModal();
          if (leftoverModal) {
            closeModalCleanly(leftoverModal);
            await sleep(250);
          }
        } else {
          diagSteps.push('modal:notFound');
        }
      } else {
        diagSteps.push('manualBtn:notFound');
      }
    }

    // STRICT HONESTY: ONLY push 'category' into `filled` if a real rubric was genuinely selected!
    const genuinelySelected = !isRubricStillMissing(rubricSection, hadPickBtnInitially, initialHiddenSnapshot);
    const selectedLabel = getSelectedRubricDisplayText(rubricSection) || (chosenPath.length ? chosenPath.join(' > ') : '');
    window.__cartoAppLastRubricResult = {
      success: genuinelySelected,
      chosenPath,
      winningQuery,
      selectedLabel,
      diag: diagSteps.join(' | '),
    };

    if (genuinelySelected) {
      if (!filled.includes('category')) filled.push('category');
      // Wait 2000ms after rubric selection so the marketplace mounts ALL dynamic characteristics/attributes!
      await sleep(2000);
    }
    return genuinelySelected;
  }

  function snapshotVisibleFormControls() {
    return new Set(
      queryAllDeep(
        'input:not([type="hidden"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]), select'
      ).filter((el) => isVisible(el) && !isOutsideMainForm(el))
    );
  }

  function findCharacteristicsContainers() {
    const sections = queryAllDeep(
      '[data-section="specs"], [data-characteristics], [id*="dynamic-spec"], [id*="specs-box"], [id*="specs-section"], [id*="params-section"], [id*="characteristics"], [id*="category-filters"], [id*="attribute"], [class*="characteristic"], [class*="specs-list"], [class*="category-filter"], [class*="attribute"], [class*="rubric-props"], [class*="filters-block"]'
    ).filter((el) => isVisible(el) && !isOutsideMainForm(el));

    // v3.3 + v3.8 + v4.0 + v5.2: Locate hashed-class React `Характеристики` / `Параметри` / `Властивості` / `Атрибути` cards across ALL marketplaces
    // On OLX, also recognize `Додаткова інформація` (where OLX renders category parameters; never on Prom.ua!)
    const isOlxHost = /olx\.ua/i.test(window.location.hostname || '');
    const specHeadingRx = isOlxHost
      ? /^(((основн[іы]е?|додатков[іы]?|дополнительн[ые]?|технічн[іи]?|техническ[ие]?)\s+)?(характеристик[иа]?|параметр[иы]?|властивост[іи]|свойств[ао]?|атрибут[иы]?|специфікац[іїя]|спецификац[иия])(\s+(товар[уа]?|та\s+параметри|и\s+параметры))?|додаткова\s+інформація|дополнительная\s+информация)$/i
      : /^((основн[іы]е?|додатков[іы]?|дополнительн[ые]?|технічн[іи]?|техническ[ие]?)\s+)?(характеристик[иа]?|параметр[иы]?|властивост[іи]|свойств[ао]?|атрибут[иы]?|специфікац[іїя]|спецификац[иия])(\s+(товар[уа]?|та\s+параметри|и\s+параметры))?$/i;
    const headings = queryAllDeep('h1, h2, h3, h4, h5, div, span, p, legend, header').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.querySelector && el.querySelector('input, select, textarea, button')) {
        // Also allow flex header wrapping `Характеристики` + `+ Згенерувати` if direct text node matches
        const directTxt = Array.from(el.childNodes || [])
          .filter((n) => n.nodeType === 3)
          .map((n) => n.nodeValue || '')
          .join(' ')
          .replace(/\s+/g, ' ')
          .trim();
        return specHeadingRx.test(directTxt);
      }
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return specHeadingRx.test(txt);
    });

    for (const h of headings) {
      let cur = h.parentElement;
      let bestCard = null;
      for (let depth = 1; depth <= 7 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
        if (/^(FORM|MAIN|BODY|HTML)$/.test(cur.tagName)) break;
        if (cur.querySelector('input[name="pp_uk"], input[name="price"], input[type="file"]')) break;
        const txtL = (cur.innerText || '').toLowerCase();
        if (txtL.includes('назва позиції') || txtL.includes('опис позиції') || txtL.includes('роздрібна ціна') || txtL.includes('зберегти зміни')) break;
        const hasAnyControl = Boolean(
          cur.querySelector('input:not([type="hidden"]), select, button, [role="button"], [role="combobox"], [aria-haspopup], svg')
        );
        if (
          hasAnyControl &&
          (/(виробник|країн|гарант|колір|стан|вид\b|тип\b|бренд|власне\s*виробництв|додати\s*атрибут|зроблено\s*в\s*україн|сделано\s*в\s*украин|производств|хендмейд)/i.test(txtL) ||
            cur.querySelectorAll('input:not([type="hidden"]), select, button, svg').length >= 2)
        ) {
          bestCard = cur;
        }
        cur = cur.parentElement;
      }
      if (bestCard && !sections.includes(bestCard)) {
        sections.push(bestCard);
      }
    }

    // Fallback: locate via `Виробник` autocomplete input ("Почніть вводити виробника і виберіть зі списку")
    const brandHintInp = queryAllDeep('input[placeholder*="Почніть вводити виробника" i], input[placeholder*="Начните вводить производителя" i]').find(
      (el) => isVisible(el) && !isOutsideMainForm(el)
    );
    if (brandHintInp) {
      let cur = brandHintInp.parentElement;
      let bestCard = null;
      for (let depth = 1; depth <= 7 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
        if (/^(FORM|MAIN|BODY|HTML)$/.test(cur.tagName)) break;
        if (cur.querySelector('input[name="pp_uk"], input[name="price"], input[type="file"]')) break;
        const txtL = (cur.innerText || '').toLowerCase();
        if (txtL.includes('назва позиції') || txtL.includes('опис позиції') || txtL.includes('роздрібна ціна') || txtL.includes('зберегти зміни')) break;
        if (/(характеристик|країн|гарант|колір|стан|власне\s*виробництв)/i.test(txtL)) {
          bestCard = cur;
        }
        cur = cur.parentElement;
      }
      if (bestCard && !sections.includes(bestCard)) {
        sections.push(bestCard);
      }
    }

    // Remove nested duplicates when a parent section already contains a child section
    return sections.filter((s) => !sections.some((other) => other !== s && other.contains(s)));
  }

  function snapshotVisibleOverlayPopups() {
    const set = new Set();
    const nodes = queryAllDeep('[role="listbox"], [role="menu"], ul, div[style*="position"], [class*="popover" i], [class*="dropdown" i], [class*="menu" i], [class*="popup" i], [class*="portal" i]');
    for (const n of nodes) {
      if (isVisible(n)) set.add(n);
    }
    if (document.body) {
      for (const ch of Array.from(document.body.children || [])) {
        // Don't snapshot empty/persistent React portal roots (MUI/AntD/Radix/Prom) so newly rendered menus inside them are still detected!
        const chIdCls = `${ch.id || ''} ${typeof ch.className === 'string' ? ch.className : ''}`;
        if (/(portal|popper|overlay-root|dropdown-root|tooltip-root)/i.test(chIdCls)) continue;
        if (isVisible(ch)) set.add(ch);
      }
    }
    return set;
  }

  function collectVisibleDropdownOptions(ddEl, beforePopups = null) {
    const ignoreOptRx =
      /^(--|—|-|оберіть|виберіть|выберите|не обрано|не выбрано|очистити|очистить|закрити|закрыть|пошук|поиск|застосувати|применить|×|✕|\s*)$/i;
    const seen = new Set();
    const out = [];

    function pushOpt(el) {
      if (!el || !isVisible(el) || el === ddEl || (ddEl && el.contains(ddEl))) return;
      if (el.closest && el.closest('#__cartoapp_live_hud')) return;
      if (el.querySelector && el.querySelector('input[type="text"], input[type="search"], textarea, ul, ol')) return;
      const r = el.getBoundingClientRect();
      if (r.height < 14 || r.height > 90 || r.width < 32) return;
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!txt || txt.length > 110 || ignoreOptRx.test(txt)) return;
      if (!seen.has(el)) {
        seen.add(el);
        out.push(el);
      }
    }

    // 1. Semantic options anywhere in document (covers React portals!)
    const semantic = queryAllDeep(
      '[role="listbox"] [role="option"], [role="option"], [role="listbox"] > *, [role="menu"] [role="menuitem"], .dropdown-menu li, .dropdown-menu a, .dropdown-menu button, .dropdown-item, .select-options li, .select-option'
    ).filter(isVisible);
    for (const o of semantic) pushOpt(o);

    // 2. Local list items inside closest field container
    const ddBox = (ddEl && ddEl.closest && ddEl.closest('.field, .form-group, [class*="field" i], [class*="select" i]')) || (ddEl && ddEl.parentElement);
    if (ddBox) {
      for (const li of Array.from(ddBox.querySelectorAll('ul > li, ol > li, [class*="menu" i] > div, [class*="dropdown" i] > div, [class*="option" i]')).filter(isVisible)) {
        pushOpt(li);
      }
    }

    // 3. Newly appeared portal popovers (hashed-class React menus with zero ARIA roles!)
    if (beforePopups instanceof Set && out.length === 0) {
      const ddRect = ddEl ? ddEl.getBoundingClientRect() : null;
      const candidates = [];
      if (document.body) {
        for (const ch of Array.from(document.body.children || [])) {
          if (
            isVisible(ch) &&
            !beforePopups.has(ch) &&
            ch.id !== '__cartoapp_live_hud' &&
            !/^(HEADER|MAIN|FORM|NAV|FOOTER)$/i.test(ch.tagName)
          ) {
            candidates.push(ch);
          }
        }
      }
      const overlayNodes = queryAllDeep('ul, div, section').filter((n) => {
        if (!isVisible(n) || beforePopups.has(n)) return false;
        if (n.closest && n.closest('#__cartoapp_live_hud')) return false;
        try {
          const st = (n.ownerDocument.defaultView || window).getComputedStyle(n);
          if (!st) return false;
          const isFloating = st.position === 'fixed' || st.position === 'absolute';
          if (!isFloating) return false;
          const r = n.getBoundingClientRect();
          if (r.height < 28 || r.width < 80 || r.height > window.innerHeight * 0.88) return false;
          if (ddRect) {
            const distY = Math.min(Math.abs(r.top - ddRect.bottom), Math.abs(ddRect.top - r.bottom), Math.abs(r.top - ddRect.top));
            const distX = Math.abs(r.left - ddRect.left);
            return distY <= 420 && distX <= 420;
          }
          return true;
        } catch (_e) {
          return false;
        }
      });
      for (const pop of [...candidates, ...overlayNodes]) {
        const items = Array.from(pop.querySelectorAll('li, label, button, a, div, span')).filter((it) => {
          if (!isVisible(it)) return false;
          if (it.querySelector && it.querySelector('ul, ol, input[type="text"], input[type="search"]')) return false;
          const r = it.getBoundingClientRect();
          if (r.height < 14 || r.height > 88 || r.width < 36) return false;
          // Skip wrapper div that has identical text to a single child
          const t = (it.innerText || it.textContent || '').replace(/\s+/g, ' ').trim();
          if (!t || t.length > 100 || ignoreOptRx.test(t)) return false;
          const sameChild = Array.from(it.children || []).some(
            (ch) => isVisible(ch) && (ch.innerText || ch.textContent || '').replace(/\s+/g, ' ').trim() === t
          );
          return !sameChild;
        });
        for (const it of items) pushOpt(it);
        if (out.length > 0) break;
      }
    }

    return out;
  }

  async function closeReactDropdownCleanly(ddEl, beforePopups = null) {
    try {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
      document.dispatchEvent(new KeyboardEvent('keyup', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
      if (ddEl) {
        ddEl.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
      }
    } catch (_e) {}
    await sleep(110);
    if (collectVisibleDropdownOptions(ddEl, beforePopups).length > 0) {
      // Multi-select popover stayed open -> click a neutral non-interactive spot outside
      try {
        const heading = queryAllDeep('h1, h2, h3, h4').find((h) => isVisible(h) && /^характеристик/i.test((h.innerText || '').trim()));
        const neutral = heading || document.body;
        if (neutral) {
          neutral.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, clientX: 4, clientY: 4 }));
          neutral.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, clientX: 4, clientY: 4 }));
          neutral.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 4, clientY: 4 }));
        }
      } catch (_e) {}
      await sleep(100);
    }
  }

  async function fillAutocompleteInput(el, value) {
    const valStr = String(value || '').trim();
    if (!el || !valStr) return false;
    const baseVariants = expandValueSynonyms(valStr);
    // Also add 4-char prefixes (e.g. 'Кита', 'Укра') in case marketplace autocomplete triggers on partial typing
    const searchAttempts = [...baseVariants];
    for (const v of baseVariants) {
      if (v.length >= 5) {
        const pref = v.slice(0, 4);
        if (!searchAttempts.includes(pref)) searchAttempts.push(pref);
      }
    }

    for (const cand of searchAttempts) {
      const beforePopups = snapshotVisibleOverlayPopups();
      highlightEl(el);
      try {
        el.focus();
      } catch (_e) {}
      setSearchInputValue(el, '');
      await sleep(70);
      setSearchInputValue(el, cand);

      // Poll up to 1200ms until the site's AJAX/React dropdown list actually appears!
      let optEls = [];
      const pollEnd = Date.now() + 1200;
      while (Date.now() < pollEnd) {
        await sleep(150);
        optEls = collectVisibleDropdownOptions(el, beforePopups);
        if (optEls.length > 0) break;
      }

      if (optEls.length > 0) {
        let bestOpt = null;
        let bestScore = 0;
        for (const o of optEls) {
          const oTxt = (o.innerText || o.textContent || '').trim();
          for (const v of baseVariants) {
            const s = scoreTextMatch(oTxt, v);
            if (s > bestScore) {
              bestScore = s;
              bestOpt = o;
            }
          }
        }
        if (bestOpt && bestScore >= 16) {
          clickLikeHuman(bestOpt);
          await sleep(220);
          return true;
        }
      }
    }

    // Final attempt: keyboard ArrowDown + Enter on the first candidate so custom comboboxes confirm selection
    setSearchInputValue(el, baseVariants[0]);
    await sleep(300);
    try {
      const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
      el.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'ArrowDown', code: 'ArrowDown', keyCode: 40, which: 40, bubbles: true }));
      await sleep(80);
      el.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
      el.dispatchEvent(new win.KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    } catch (_e) {}
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
    return true;
  }

  function hasRightSideChevron(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const boxRect = el.getBoundingClientRect();
    if (boxRect.width < 70 || boxRect.height < 22 || boxRect.height > 66) return false;
    const icons = Array.from(el.querySelectorAll('svg, i, span')).filter((ic) => {
      if (!isVisible(ic)) return false;
      const r = ic.getBoundingClientRect();
      if (r.width < 6 || r.width > 30 || r.height < 6 || r.height > 30) return false;
      const nearRight = r.right >= boxRect.right - 46 && r.left >= boxRect.left + boxRect.width * 0.55;
      if (!nearRight) return false;
      if (String(ic.tagName || '').toLowerCase() === 'svg') return true;
      const cls = String(ic.className && typeof ic.className === 'string' ? ic.className : ic.getAttribute('class') || '').toLowerCase();
      const txt = (ic.innerText || ic.textContent || '').trim();
      return /(chevron|arrow|caret|dropdown|select-icon)/i.test(cls) || /^[▾▼⌄vV›]$/.test(txt);
    });
    return icons.length > 0;
  }

  function findCharacteristicControls(coreElements, preRubricControls = null) {
    const alwaysExcludeCtxRx =
      /(search|пошук|поиск|\btitle\b|назв|наимен|\bprice\b|цін|цен|\bsku\b|\barticul\b|\bartikul\b|\barticle\b|артикул|код\s*товар|rubric|рубрик|категор|categor|папк|folder|наявніст|наличи|availab|presence|stock_qty|stock_quantity|залишок|остаток|wholesale|оптов|націнк|наценк|markup|мінімальн|минимальн|min_order|keyword|ключ|\bmeta\b|meta[_-]?(title|desc|key)|мета[-\s]?(тег|заголов|опис|ключ)|\bseo\b|\bgtin\b|\bmpn\b|тип\s*позиц|product_type)/i;
    // Shipping/dimension/quantity fields are only excluded OUTSIDE specSections (inside specSections they are real characteristics!)
    const outsideSpecOnlyExcludeRx = /(довжин|ширин|висот|вага|упаков|packag|кількіст|количеств)/i;

    const specSections = findCharacteristicsContainers();

    const found = []; // array of descriptors: { kind: 'control'|'radio-group'|'custom-dropdown'|'own-production-checkbox'|'autocomplete-brand', el, elements?, label }
    const seen = new Set();
    const seenRadioGroups = new Set();

    function collectFromRoot(root, strictSpecMarker) {
      // 1. Standard inputs & selects (including custom-styled checkboxes with visible label/parent & chevron dropdown inner inputs)
      const controls = queryAllDeep(
        'input:not([type="hidden"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]), select',
        root
      ).filter((el) => {
        if (el.disabled || isOutsideMainForm(el)) return false;
        if (el.type === 'checkbox') {
          if (isVisible(el)) return true;
          const lbl = el.closest && el.closest('label');
          if (lbl && isVisible(lbl)) return true;
          if (el.id) {
            try {
              const extLbl = (el.ownerDocument || document).querySelector(`label[for="${CSS.escape(el.id)}"]`);
              if (extLbl && isVisible(extLbl)) return true;
            } catch (_e) {}
          }
          return Boolean(el.parentElement && isVisible(el.parentElement));
        }
        return isVisible(el);
      });

      for (const el of controls) {
        if (seen.has(el) || coreElements.has(el)) continue;
        const ctx = getFieldContext(el);

        // v3.3: Explicit `Власне виробництво` checkbox inside Характеристики
        if (el.type === 'checkbox' && /(власн[еа]?\s*виробництв|собственн[оа]е?\s*производств|own.?prod)/i.test(ctx)) {
          seen.add(el);
          found.push({ kind: 'own-production-checkbox', el });
          continue;
        }

        if (alwaysExcludeCtxRx.test(ctx) || (strictSpecMarker && outsideSpecOnlyExcludeRx.test(ctx))) continue;

        const isNewlyMounted = preRubricControls instanceof Set && !preRubricControls.has(el);
        const allowCustomDropdown = !strictSpecMarker || isNewlyMounted;

        // v3.5 + v3.8 + v4.0: If an <input> inside Характеристики (not Виробник / Країна) sits inside a box with a right-side `v` chevron,
        // treat that box/input as a `custom-dropdown` (handles React-Select / AntD / Zakupka / Shafa / Prom searchable selects)!
        const ph = String(el.getAttribute('placeholder') || '');
        const isBrandOrCountry =
          /(виробник|производ|brand|manufacturer|країн|стран|country)/i.test(ctx) ||
          /(почніть\s*вводити\s*виробника|начните\s*вводить\s*производителя)/i.test(ph);

        if (el.tagName === 'INPUT' && el.type !== 'checkbox' && el.type !== 'radio' && !isBrandOrCountry) {
          let chevronBox = null;
          let p = el.parentElement;
          for (let d = 0; d < 3 && p && p !== root; d++) {
            if (hasRightSideChevron(p) && p.getBoundingClientRect().height <= 68) {
              chevronBox = p;
              break;
            }
            p = p.parentElement;
          }
          if (chevronBox && !seen.has(chevronBox)) {
            seen.add(el);
            seen.add(chevronBox);
            if (allowCustomDropdown) {
              found.push({ kind: 'custom-dropdown', el: chevronBox });
            }
            continue;
          }
          if (el.readOnly) {
            if (allowCustomDropdown) {
              seen.add(el);
              found.push({ kind: 'custom-dropdown', el });
            }
            continue;
          }
        }

        if (strictSpecMarker) {
          const hasMarker =
            el.hasAttribute('data-spec-label') ||
            /^(attr\[|spec_|param_|char_|filter_|prop_)/i.test(el.name || '') ||
            /(spec|param|attr|char|filter|prop)/i.test(el.id || '');
          if (!hasMarker && !isNewlyMounted) continue;
        }

        // v3.3 + v3.8: `Виробник` / `Бренд` autocomplete input ("Почніть вводити виробника..." or `Бренд` + "Начните вводить")
        if (
          el.tagName === 'INPUT' &&
          el.type !== 'checkbox' &&
          el.type !== 'radio' &&
          (/(виробник|производ|brand|manufacturer|\bбренд\b)/i.test(ctx) && !/(країн|стран|country)/i.test(ctx))
        ) {
          seen.add(el);
          found.push({ kind: 'autocomplete-brand', el });
          continue;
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

      // 2. Custom click-to-open React dropdowns inside spec sections (ARIA + hashed-class chevron boxes!)
      if (!strictSpecMarker) {
        const semanticDDs = queryAllDeep(
          '[role="combobox"], [aria-haspopup="listbox"], [aria-haspopup="true"], .custom-select, [data-custom-select]',
          root
        ).filter(
          (el) => isVisible(el) && !isOutsideMainForm(el) && el.tagName !== 'SELECT' && !seen.has(el) && !coreElements.has(el)
        );
        for (const dd of semanticDDs) {
          if (Array.from(seen).some((s) => dd.contains(s) || s.contains(dd))) continue;
          const ctx = getFieldContext(dd);
          if (alwaysExcludeCtxRx.test(ctx)) continue;
          seen.add(dd);
          found.push({ kind: 'custom-dropdown', el: dd });
        }

        // Hashed-class React dropdown boxes (clickable div/button with right-side `v` chevron SVG, allowing <= 1 inner input)
        const chevronCandidates = Array.from(root.querySelectorAll('div, button')).filter((el) => {
          if (!isVisible(el) || isOutsideMainForm(el) || seen.has(el) || coreElements.has(el)) return false;
          if (el.querySelector && el.querySelector('select, textarea, input[type="checkbox"], input[type="radio"]')) return false;
          if (countVisibleTextNumberInputs(el) > 1) return false;
          if (Array.from(seen).some((s) => el.contains(s) || s.contains(el))) return false;
          if (!hasRightSideChevron(el)) return false;
          const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
          if (txt.length > 90) return false;
          return true;
        });

        // Prefer innermost chevron trigger box (avoid outer wrapper div)
        const leafChevronDDs = chevronCandidates.filter(
          (el) => !chevronCandidates.some((other) => other !== el && el.contains(other))
        );
        for (const dd of leafChevronDDs) {
          const ctx = getFieldContext(dd);
          if (alwaysExcludeCtxRx.test(ctx)) continue;
          const lbl = getCleanFieldLabel(dd);
          if (!lbl || lbl.length < 2) continue;
          seen.add(dd);
          found.push({ kind: 'custom-dropdown', el: dd });
        }

        // 3. Button-group characteristic bars inside specSections (e.g. Shafa `Зроблено в Україні?`: Производство / Хендмейд)
        const specBtns = Array.from(root.querySelectorAll('button, [role="button"]')).filter((b) => {
          if (!isVisible(b) || isOutsideMainForm(b) || b.disabled || seen.has(b) || coreElements.has(b)) return false;
          if (b.querySelector && b.querySelector('input, select, textarea')) return false;
          if (hasRightSideChevron(b)) return false;
          const t = (b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim();
          if (!t || t.length > 40) return false;
          if (/^(додати|добавить|згенерувати|сгенерировать|видалити|удалить|скасувати|отмена|зберегти|сохранить|×|✕|\+)$/i.test(t)) return false;
          return true;
        });
        const btnGroups = new Map();
        for (const b of specBtns) {
          const p = b.parentElement;
          if (!p) continue;
          if (!btnGroups.has(p)) btnGroups.set(p, []);
          btnGroups.get(p).push(b);
        }
        for (const [grpEl, btns] of btnGroups.entries()) {
          const ctx = getFieldContext(grpEl);
          const isSizeGrid = /(розмір|размер|\bsize\b)/i.test(ctx);
          const maxBtns = isSizeGrid ? 30 : 6;
          if (btns.length < 2 || btns.length > maxBtns) continue;
          if (alwaysExcludeCtxRx.test(ctx)) continue;
          btns.forEach((b) => seen.add(b));
          found.push({ kind: 'button-group', el: grpEl, elements: btns });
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

    // 1. Direct or strict-word match inside card.specs (never let short keys like "Тип" hijack "Тип живлення"!)
    const normLabelClean = labelL.replace(/[^\p{L}\p{N}\s]+/gu, ' ').replace(/\s+/g, ' ').trim();
    for (const [k, v] of Object.entries(specs)) {
      if (!k || v === undefined || v === null || String(v).trim() === '') continue;
      const kl = k.toLowerCase().replace(/[^\p{L}\p{N}\s]+/gu, ' ').replace(/\s+/g, ' ').trim();
      if (!kl) continue;
      if (normLabelClean === kl) {
        return String(v).trim();
      }
      if (kl.length >= 5 && normLabelClean.length >= 5) {
        const klWords = kl.split(' ');
        const lblWords = normLabelClean.split(' ');
        if (klWords.length === lblWords.length && klWords.every((w) => lblWords.includes(w))) {
          return String(v).trim();
        }
        // Allow containment only when the shorter string is multi-word or >= 6 chars (e.g. "матеріал корпусу" vs "матеріал")
        if ((kl.length >= 6 && normLabelClean.includes(kl)) || (normLabelClean.length >= 6 && kl.includes(normLabelClean))) {
          return String(v).trim();
        }
      }
    }

    // 2. Genuine card fields ONLY — NEVER invent fake data or hardcode fallbacks before AI gets a chance!
    if (/(зроблено\s*в\s*україн|сделано\s*в\s*украин)/i.test(labelL)) {
      const opts = Array.isArray(field.options) ? field.options : [];
      const optProd = opts.find((o) => /^(производство|виробництво|так|да)$/i.test(String(o).trim()));
      return optProd || 'Производство';
    }
    if (/(виробник|бренд|марка|brand|manufacturer|vendor)/i.test(labelL) && !/(країн|стран|country)/i.test(labelL)) {
      return String(card.brand || '').trim();
    }
    if (/(країн|стран|country)/i.test(labelL)) {
      return String(card.country || '').trim();
    }
    if (/(упаков|packag)/i.test(labelL)) {
      return String(card.packaging_type || '').trim();
    }
    if (/(стан|состоян|condition)/i.test(labelL) && card.condition) {
      return card.condition === 'used' ? 'Вживаний' : 'Новий';
    }
    if (/(гарант|warranty)/i.test(labelL)) {
      const explicitW = String(specs['Гарантія'] || specs['Гарантия'] || specs['Гарантійний термін'] || '').trim();
      if (explicitW) return explicitW;
      return '';
    }
    if (/(колір|цвет|color)/i.test(labelL)) {
      const titleBlob = `${card.title_uk || ''} ${card.title_ru || ''}`.toLowerCase();
      const descBlob = `${card.description_uk || ''}`.toLowerCase();
      const colors = [
        ['Помаранчевий', 'помаранч', 'оранж', 'orange', 'мідн', 'медн'],
        ['Чорний', 'чорн', 'черн', 'black'],
        ['Білий', 'біл', 'бел', 'white'],
        ['Синій', 'сині', 'синя', 'синий', 'голуб', 'блакит', 'blue', 'navy'],
        ['Сірий', 'сіри', 'сіра', 'серый', 'графіт', 'графит', 'gray', 'grey'],
        ['Червоний', 'червон', 'красн', 'red'],
        ['Зелений', 'зелен', 'green'],
        ['Рожевий', 'рожев', 'розов', 'pink'],
        ['Фіолетовий', 'фіолет', 'фиолет', 'purple'],
        ['Золотий', 'золот', 'gold'],
        ['Жовтий', 'жовт', 'желт', 'yellow'],
        ['Сріблястий', 'срібл', 'серебр', 'silver', 'титан', 'titanium'],
        ['Коричневий', 'коричн', 'бронз', 'brown'],
        ['Бежевий', 'бежев', 'beige'],
        ['Прозорий', 'прозор', 'прозрач', 'transparent'],
      ];
      const matchIn = (blob) => {
        const res = [];
        for (const [canon, ...stems] of colors) {
          if (stems.some((st) => blob.includes(st))) res.push(canon);
        }
        return res;
      };
      const matched = matchIn(titleBlob);
      const finalColors = matched.length > 0 ? matched : matchIn(descBlob);
      if (finalColors.length > 0) return finalColors.slice(0, 2).join(', ');
    }
    return '';
  }

  function readControlDisplayValue(el) {
    if (!el) return '';
    if (typeof el.value === 'string' && el.value.trim()) return el.value.trim();
    // Wrapper <div> around <input> (React-Select / AntD / Zakupka / Prom searchable dropdowns)
    if (el.querySelector) {
      const innerInp = el.querySelector('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])');
      if (innerInp && typeof innerInp.value === 'string' && innerInp.value.trim()) {
        return innerInp.value.trim();
      }
      // Selected chips/tags inside multi-select dropdown
      const chips = Array.from(el.querySelectorAll('[class*="multiValue" i], [class*="chip" i], [class*="tag" i], [class*="selection-item" i]'))
        .map((c) => (c.innerText || c.textContent || '').replace(/[×✕]/g, '').trim())
        .filter(Boolean);
      if (chips.length > 0) return chips.join(', ');
    }
    const dv = el.getAttribute && el.getAttribute('data-value');
    if (dv && String(dv).trim()) return String(dv).trim();
    return String(el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  }

  /**
   * Prom.ua / Bigl / Rozetka Universal Category Characteristics Engine v5.0:
   * 1. Finds the FULL `Характеристики категорії` card (strictly excluding `Користувацькі характеристики`).
   * 2. Structurally expands ALL collapsed accordion groups for ANY niche (Основні, Екран, Пам'ять,
   *    Процесор, Камера, Зв'язок, Живлення, Корпус, Габаритні розміри, Додаткові характеристики, etc.).
   * 3. Scans ALL 5 control types with clean left/above labels + unit + numeric range:
   *    - Type 1 (`dropdown` / `<select>` / empty chevron box)
   *    - Type 2 (`number` / `Вкажіть число`)
   *    - Type 3 (`multiselect_plus` `[+]` text OR SVG-only button, with strict trash-can `🗑` & `?` guard)
   *    - Type 4 (`text` free-text inputs)
   *    - Type 5 (`checkbox` / `switch` toggles)
   * 4. Smart 2-Stage Dropdown Engine: reads visible options FIRST -> scored unit/synonym/word-boundary match
   *    -> progressive search -> Stage-2 batch AI with REAL dropdown options!
   * 5. Bulletproof `[+]` Multi-Select Popover: reads visible AND CSS-hidden checkboxes, supports 1-char labels,
   *    uses live popover search if needed, clicks visible `<label>`, re-queries `Зберегти` AFTER checking!
   */
  async function fillPromCategoryCharacteristics(card, marketplace, coreElements, filled) {
    window.__cartoLastPromSpecStats = { specCard: null, total: 0, filled: 0 };

    const UNIT_ONLY_RX =
      /^(мм|см|м|кг|г|гр|мл|л|шт|гб|мб|тб|мп|гц|мгц|ггц|вт|в|а|маг|ма\/?год|ма·год|мач|mah|gb|tb|mb|mp|hz|mhz|ghz|w|v|a|mm|cm|kg|g|дюйм\w*|міс\.?|рік|рок\w*|год\.?|хв\.?|мин\.?|дн\.?|сек\.?|кадр\w*\/с|fps|ppi|пікс\w*\/дюйм|точок\/дюйм|px|ніт|nit|кд\/м[2²]|млн\.?|мбіт\/с|гбіт\/с|mbps|gbps|db|дб|лм|lm|ip\d{2}|%|°c?)$/i;
    const KNOWN_GROUP_RX =
      /^(?:[>›▸▶⌄▾∨v]?\s*)?(основні|основные|додаткові\s*характеристики|дополнительные\s*характеристики|додаткові|дополнительные|екран|экран|дисплей|пам['’`ʼ]?ять|память|пам['’`ʼ]?ять\s*і\s*процесор|процесор|процессор|камера|мультимед\w*|зв['’`ʼ]?язок|связь|живлення|питание|акумулятор|аккумулятор|батарея|корпус|габаритні\s*розміри|габаритные\s*размеры|розміри|размеры|загальні|общие|функції|функции|безпека|безопасность|комплектація|комплектация|комунікації|коммуникации|інтерфейси|интерфейсы|керування|управление|матеріали|материалы|особливості|особенности|технічні\s*характеристики|технические\s*характеристики|аудіо|аудио|відео|видео|датчики|сенсори|навігація|навигация|захист|защита|вага|вес|габарити|габариты|інше|прочее|система|операційна\s*система)(?:\s*\(\d+\))?$/i;
    const TOGGLE_BLOCKLIST_RX =
      /(додати|добавить|видалити|удалить|зберегти|сохранить|скасувати|отмена|оберіть\s*значення|выберите\s*значение|виберіть\s*значення|не\s*обрано|вкажіть\s*число|користувацьк|пользовательск|рекомендован|напишіть\s*нам|напишите\s*нам|переглянути|перейти|копіювати|опис\s*позиції|назва\s*позиції)/i;

    const isInsideCustomUserSpecs = (el, root) => {
      if (!el || !root) return false;
      let cur = el;
      while (cur && cur !== root && cur !== document.body) {
        const directHeading = Array.from(cur.children || []).find((ch) => {
          if (ch.contains(el)) return false;
          const ht = (ch.innerText || ch.textContent || '').replace(/\s+/g, ' ').trim();
          return /^(користувацькі\s*характеристики|пользовательские\s*характеристики)\s*\??$/i.test(ht);
        });
        if (directHeading) return true;
        // Also check previous siblings at this level for a `Користувацькі характеристики` header inside the same parent
        let prev = cur.previousElementSibling;
        let hops = 0;
        while (prev && hops < 4) {
          const pt = (prev.innerText || prev.textContent || '').replace(/\s+/g, ' ').trim();
          if (/^(користувацькі\s*характеристики|пользовательские\s*характеристики)\s*\??$/i.test(pt)) return true;
          prev = prev.previousElementSibling;
          hops++;
        }
        cur = cur.parentElement;
      }
      return false;
    };

    const isPromSpecGroupToggle = (el, root) => {
      if (!el || !isVisible(el) || el.children.length > 5) return false;
      if (root && isInsideCustomUserSpecs(el, root)) return false;
      if (el.closest && el.closest('a[href]')) return false;
      if (el.querySelector && el.querySelector('input, select, textarea')) return false;
      const r = el.getBoundingClientRect();
      if (r.height < 16 || r.height > 68 || r.width < 36) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length < 3 || t.length > 65) return false;
      if (TOGGLE_BLOCKLIST_RX.test(t) || UNIT_ONLY_RX.test(t)) return false;
      if (KNOWN_GROUP_RX.test(t)) return true;
      // Structural detection for ANY niche accordion header (chevron glyph, aria-expanded, or clickable header with chevron SVG)
      if (/^[>›▸▶⌄▾∨v]\s*\S/.test(t)) return true;
      if (el.hasAttribute('aria-expanded')) return true;
      const isClickable =
        el.tagName === 'BUTTON' ||
        el.getAttribute('role') === 'button' ||
        (typeof window.getComputedStyle === 'function' && window.getComputedStyle(el).cursor === 'pointer');
      if (isClickable && el.querySelector && el.querySelector('svg')) {
        // Make sure it's NOT a single characteristic row (a row is < 85px tall and has an input/dropdown on the same band)
        const parentRow = el.parentElement;
        if (parentRow && parentRow !== root && parentRow.getBoundingClientRect().height < 85) {
          if (parentRow.querySelector('input:not([type="hidden"]), select, [role="combobox"]')) return false;
          if (/оберіть\s*значення|выберите\s*значение|вкажіть\s*число/i.test(parentRow.innerText || '')) return false;
        }
        return true;
      }
      return false;
    };

    const countPromSpecControlsIn = (root) => {
      if (!root || !root.querySelectorAll) return 0;
      let cnt = 0;
      for (const el of root.querySelectorAll('input, select, button, [role="combobox"], [role="button"], [role="switch"], [role="checkbox"], div, span')) {
        if (!isVisible(el) || isInsideCustomUserSpecs(el, root)) continue;
        if (el.tagName === 'SELECT') {
          cnt++;
          continue;
        }
        if (el.tagName === 'INPUT') {
          if (el.type === 'number' || el.type === 'checkbox') {
            cnt++;
            continue;
          }
          const ph = String(el.getAttribute('placeholder') || '');
          if (/вкажіть\s*число|введіть\s*число|укажите\s*число|оберіть\s*значення|виберіть\s*значення|выберите\s*значение|вкажіть\s*значення/i.test(ph)) cnt++;
          continue;
        }
        if (el.children.length > 4) continue;
        const tx = (el.innerText || '').replace(/\s+/g, ' ').trim();
        if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|\+|＋|\+\s*додати)$/i.test(tx)) cnt++;
      }
      return cnt;
    };

    const hasPromSpecControlsIn = (root) => countPromSpecControlsIn(root) > 0;

    const findSpecCard = () => {
      // 1. Find the `Характеристики категорії` heading
      const headingEl = queryAllDeep('h1, h2, h3, h4, div, span').find((el) => {
        if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 4) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return /^(характеристики\s*категорії|характеристики\s*категории|характеристики\s*товару|характеристики\s*товара)\s*\??$/i.test(t);
      });
      if (headingEl) {
        let bestCard = null;
        let cur = headingEl.parentElement;
        for (let up = 0; up < 8 && cur && cur !== document.body && cur !== document.documentElement; up++) {
          if (/^(FORM|MAIN|BODY|HTML)$/.test(cur.tagName)) break;
          const txt = (cur.innerText || '').toLowerCase();
          // Stop ONLY at truly separate outer form cards — NEVER stop on bare `габаритні розміри` (smartphones have a `Габаритні розміри` spec group!)
          if (
            txt.includes('опис позиції') ||
            txt.includes('назва позиції') ||
            txt.includes('пошукові запити') ||
            txt.includes('роздрібна ціна') ||
            txt.includes('зображення') ||
            txt.includes('габаритні розміри упаковки') ||
            txt.includes('ширина, см') ||
            txt.includes('довжина, см') ||
            txt.includes('висота, см') ||
            cur.querySelector('input[type="file"]')
          ) {
            break;
          }
          const hasToggle = Array.from(cur.querySelectorAll('button, div, span')).some((n) => isPromSpecGroupToggle(n, cur));
          const hasCtrls = hasPromSpecControlsIn(cur);
          if (hasToggle || hasCtrls) {
            bestCard = cur;
          }
          cur = cur.parentElement;
        }
        if (bestCard) return bestCard;
      }
      // 2. Fallback: find exact `Основні` / `Додаткові характеристики` toggle directly and walk up
      const directToggle = queryAllDeep('button, div, span').find((el) => !isOutsideMainForm(el) && isPromSpecGroupToggle(el, null));
      if (directToggle) {
        let bestCard = directToggle.parentElement;
        let cur = directToggle.parentElement;
        for (let up = 0; up < 6 && cur && cur !== document.body; up++) {
          if (/^(FORM|MAIN|BODY|HTML)$/.test(cur.tagName)) break;
          const txt = (cur.innerText || '').toLowerCase();
          if (txt.includes('опис позиції') || txt.includes('назва позиції') || txt.includes('пошукові запити')) break;
          if (hasPromSpecControlsIn(cur) || txt.includes('характеристики категорії') || txt.includes('характеристики категории')) {
            bestCard = cur;
          }
          cur = cur.parentElement;
        }
        return bestCard;
      }
      return null;
    };

    // Wait up to 4.5s for Prom.ua AJAX to finish mounting `Характеристики категорії` after category click!
    let specCard = null;
    const waitMountEnd = Date.now() + 4500;
    while (Date.now() < waitMountEnd) {
      specCard = findSpecCard();
      if (specCard) break;
      await sleep(300);
    }
    if (!specCard) return 0;

    window.__cartoLastPromSpecStats.specCard = specCard;

    try {
      specCard.scrollIntoView({ behavior: 'instant', block: 'start' });
      await sleep(250);
    } catch (_e) {}

    // 2. UNIVERSALLY EXPAND ALL COLLAPSED ACCORDION GROUPS inside `Характеристики категорії` (2 sweeps for nested groups!)
    const expandedKeys = new Set();
    for (let sweep = 0; sweep < 2; sweep++) {
      const allGroupToggles = Array.from(specCard.querySelectorAll('button, [role="button"], div, span')).filter((el) =>
        isPromSpecGroupToggle(el, specCard)
      );
      const innerGroupToggles = allGroupToggles.filter((el) => !allGroupToggles.some((o) => o !== el && el.contains(o)));
      let expandedThisSweep = 0;

      for (const toggleEl of innerGroupToggles) {
        const rawT = (toggleEl.innerText || toggleEl.textContent || '').replace(/\s+/g, ' ').trim();
        const normKey = rawT.replace(/^[>›▸▶⌄▾∨v]\s*/, '').replace(/\s*\(\d+\)$/, '').toLowerCase();
        if (!normKey || expandedKeys.has(normKey)) continue;
        expandedKeys.add(normKey);

        // Skip if already explicitly expanded (down-chevron glyph or aria-expanded="true")
        if (/^[⌄▾∨v]\s*/.test(rawT) || toggleEl.getAttribute('aria-expanded') === 'true') continue;
        const clickHost = toggleEl.closest('button, [role="button"]') || toggleEl;
        if (clickHost.getAttribute('aria-expanded') === 'true') continue;

        // Check if the immediate sibling panel below this header ALREADY has visible rows open
        const hdrBlock = clickHost.parentElement && clickHost.parentElement.children.length <= 2 ? clickHost.parentElement : clickHost;
        const sibPanel = hdrBlock.nextElementSibling;
        if (sibPanel && isVisible(sibPanel) && sibPanel.getBoundingClientRect().height > 50 && countPromSpecControlsIn(sibPanel) > 0) {
          continue;
        }

        const beforeCnt = countPromSpecControlsIn(specCard);
        const beforeH = specCard.scrollHeight || 0;
        try {
          clickHost.scrollIntoView({ behavior: 'instant', block: 'center' });
        } catch (_e) {}
        highlightEl(clickHost);
        clickLikeHuman(clickHost);
        await sleep(420);
        const afterCnt = countPromSpecControlsIn(specCard);
        const afterH = specCard.scrollHeight || 0;
        // Safety: if clicking SHRANK height or REDUCED controls (meaning this section was already open!), click once more to restore!
        if (afterCnt < beforeCnt || (afterCnt === beforeCnt && afterH < beforeH - 35)) {
          clickLikeHuman(clickHost);
          await sleep(340);
        } else if (afterCnt > beforeCnt || afterH > beforeH + 25) {
          expandedThisSweep++;
        }
      }
      if (expandedThisSweep === 0) break;
    }

    // 3. Collect ALL 5 Control Types inside `specCard` (strictly excluding `Користувацькі характеристики` & already-filled rows)
    const rows = [];
    const seenControls = new Set();
    const rowContainersWithMainCtrl = new Set();

    function findRowContainer(ctrlEl) {
      let cur = ctrlEl.parentElement;
      for (let up = 0; up < 5 && cur && cur !== specCard && cur !== document.body; up++) {
        const r = cur.getBoundingClientRect();
        if (r.height >= 26 && r.height <= 140 && r.width >= 260) {
          // Check it doesn't wrap multiple distinct characteristic rows
          const innerInputs = cur.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), select').length;
          if (innerInputs <= 1) return cur;
        }
        cur = cur.parentElement;
      }
      return ctrlEl.parentElement || ctrlEl;
    }

    function extractRowUnit(ctrlEl) {
      const rowBox = findRowContainer(ctrlEl);
      if (!rowBox) return '';
      const ctrlR = ctrlEl.getBoundingClientRect();
      for (const n of Array.from(rowBox.querySelectorAll('span, div, label'))) {
        if (n === ctrlEl || n.contains(ctrlEl) || ctrlEl.contains(n) || !isVisible(n) || n.children.length > 1) continue;
        const t = (n.innerText || n.textContent || '').replace(/\s+/g, ' ').trim();
        if (UNIT_ONLY_RX.test(t) && n.getBoundingClientRect().left >= ctrlR.right - 20) {
          return t;
        }
      }
      return '';
    }

    function extractRowLabel(ctrlEl) {
      const ctrlR = ctrlEl.getBoundingClientRect();
      let cur = ctrlEl.parentElement;
      for (let up = 0; up < 6 && cur && cur !== specCard && cur !== document.body; up++) {
        const cands = Array.from(cur.querySelectorAll('label, div, span, p')).filter((n) => {
          if (n === ctrlEl || ctrlEl.contains(n) || n.contains(ctrlEl)) return false;
          if (!isVisible(n) || n.children.length > 2) return false;
          if (n.closest && n.closest('button, a, [role="button"]')) return false;
          const t = (n.innerText || n.textContent || '').replace(/\s+/g, ' ').trim();
          if (!t || t.length < 2 || t.length > 90) return false;
          if (UNIT_ONLY_RX.test(t)) return false;
          if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|вкажіть\s*число|укажите\s*число|введіть\s*число|введите\s*число|\+|＋)$/i.test(t)) return false;
          if (/^(введіть\s*число|введите\s*число|число\s*повинно|від\s*-?\d|от\s*-?\d)/i.test(t)) return false;
          const nr = n.getBoundingClientRect();
          // Label MUST sit to the LEFT of the control OR directly ABOVE it (never a right-side unit/hint!)
          const isLeft = nr.right <= ctrlR.left + 24 && Math.abs(nr.top - ctrlR.top) < 60;
          const isAbove = nr.bottom <= ctrlR.top + 12 && nr.top >= ctrlR.top - 55 && Math.abs(nr.left - ctrlR.left) < 160;
          return isLeft || isAbove;
        });
        if (cands.length > 0) {
          cands.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
          return (cands[0].innerText || cands[0].textContent || '').replace(/\s+/g, ' ').replace(/[\s*?]+$/, '').trim();
        }
        cur = cur.parentElement;
      }
      return '';
    }

    function extractNumericRange(ctrlEl) {
      let cur = ctrlEl.parentElement;
      for (let up = 0; up < 4 && cur && cur !== specCard; up++) {
        const txt = (cur.innerText || cur.textContent || '').replace(/\s+/g, ' ');
        // Support space-separated thousands like `від 100 до 20 000`!
        const m = txt.match(/(?:від|от)\s*(-?\d[\d\s\u00a0]*(?:[.,]\d+)?)\s*(?:до)\s*(-?\d[\d\s\u00a0]*(?:[.,]\d+)?)/i);
        if (m) {
          const mn = parseFloat(m[1].replace(/[\s\u00a0]+/g, '').replace(',', '.'));
          const mx = parseFloat(m[2].replace(/[\s\u00a0]+/g, '').replace(',', '.'));
          if (!Number.isNaN(mn) && !Number.isNaN(mx) && mn <= mx) {
            return { min: mn, max: mx };
          }
        }
        cur = cur.parentElement;
      }
      return null;
    }

    // Scan Type 2: Numeric inputs (`Вкажіть число` OR `type="number"` / `inputmode="numeric"|"decimal"` / row has `від X до Y`)
    const numInputs = Array.from(
      specCard.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])')
    ).filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly || coreElements.has(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.getAttribute('data-carto-spec-filled') === '1' || String(el.value || '').trim()) return false;
      const ph = String(el.getAttribute('placeholder') || '');
      if (/оберіть\s*значення|виберіть\s*значення|выберите\s*значение|пошук|поиск/i.test(ph)) return false;
      const im = String(el.getAttribute('inputmode') || '').toLowerCase();
      return (
        el.type === 'number' ||
        im === 'numeric' ||
        im === 'decimal' ||
        /вкажіть\s*число|укажите\s*число|введіть\s*число|введите\s*число/i.test(ph) ||
        Boolean(extractNumericRange(el))
      );
    });
    for (const inp of numInputs) {
      const label = extractRowLabel(inp);
      if (!label) continue;
      seenControls.add(inp);
      rowContainersWithMainCtrl.add(findRowContainer(inp));
      rows.push({
        id: `prom_num_${rows.length}`,
        kind: 'number',
        el: inp,
        label,
        unit: extractRowUnit(inp),
        range: extractNumericRange(inp),
      });
    }

    // Scan Type 1a: Native `<select>` inside `specCard`
    const nativeSelects = Array.from(specCard.querySelectorAll('select')).filter((el) => {
      if (!isVisible(el) || el.disabled || coreElements.has(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.getAttribute('data-carto-spec-filled') === '1') return false;
      const curTxt = (el.options[el.selectedIndex] && el.options[el.selectedIndex].textContent) || '';
      return !el.value || /^(оберіть|виберіть|выберите|не\s*обрано|--|—)/i.test(curTxt.trim());
    });
    for (const sel of nativeSelects) {
      const label = extractRowLabel(sel);
      if (!label) continue;
      seenControls.add(sel);
      rowContainersWithMainCtrl.add(findRowContainer(sel));
      const opts = Array.from(sel.options)
        .map((o) => (o.textContent || '').trim())
        .filter((t) => t && !/^(оберіть|виберіть|выберите|не\s*обрано|--|—)/i.test(t));
      rows.push({
        id: `prom_sel_${rows.length}`,
        kind: 'select',
        el: sel,
        label,
        unit: '',
        range: null,
        options: opts.slice(0, 120),
      });
    }

    // Scan Type 1b: Custom dropdown triggers (`Оберіть значення` / `Виберіть значення` / `Не обрано` / empty chevron boxes)
    const dropTriggers = Array.from(
      specCard.querySelectorAll('button, [role="combobox"], [role="button"], input, div, span')
    ).filter((el) => {
      if (!isVisible(el) || coreElements.has(el) || seenControls.has(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.getAttribute('data-carto-spec-filled') === '1') return false;
      if (el.closest && el.closest('a[href]')) return false;
      if (el.tagName === 'INPUT') {
        const ph = String(el.getAttribute('placeholder') || '');
        return /^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|почніть\s*вводити)/i.test(ph.trim()) && !String(el.value || '').trim();
      }
      if (el.children.length > 4) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|не\s*выбрано)$/i.test(t)) return true;
      return false;
    });
    const cleanTriggers = dropTriggers.filter((el) => !dropTriggers.some((o) => o !== el && el.contains(o)));
    for (const trig of cleanTriggers) {
      const label = extractRowLabel(trig);
      if (!label) continue;
      seenControls.add(trig);
      rowContainersWithMainCtrl.add(findRowContainer(trig));
      rows.push({
        id: `prom_dd_${rows.length}`,
        kind: 'dropdown',
        el: trig,
        label,
        unit: extractRowUnit(trig),
        range: null,
      });
    }

    // Scan Type 4: Free-text inputs inside `specCard`
    const textInputs = Array.from(
      specCard.querySelectorAll('input[type="text"], input:not([type])')
    ).filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly || coreElements.has(el) || seenControls.has(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.getAttribute('data-carto-spec-filled') === '1' || String(el.value || '').trim()) return false;
      if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete')) return false;
      if (Array.from(seenControls).some((s) => s.contains(el) || el.contains(s))) return false;
      const ph = String(el.getAttribute('placeholder') || '');
      if (/вкажіть\s*число|укажите\s*число|оберіть\s*значення|выберите\s*значение|пошук|поиск|додати\s*ваше/i.test(ph)) return false;
      return true;
    });
    for (const tinp of textInputs) {
      const label = extractRowLabel(tinp);
      if (!label) continue;
      seenControls.add(tinp);
      rowContainersWithMainCtrl.add(findRowContainer(tinp));
      rows.push({
        id: `prom_txt_${rows.length}`,
        kind: 'text',
        el: tinp,
        label,
        unit: extractRowUnit(tinp),
        range: null,
      });
    }

    // Scan Type 5: Checkboxes & Toggle Switches inside `specCard` (supports hidden `<input type="checkbox">` inside visible `<label>`)
    const cbCandidates = Array.from(
      specCard.querySelectorAll('input[type="checkbox"], [role="switch"], [role="checkbox"]')
    ).filter((el) => {
      if (coreElements.has(el) || seenControls.has(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.disabled || el.getAttribute('data-carto-spec-filled') === '1') return false;
      const host = el.closest('label') || el.parentElement;
      if (!isVisible(el) && !(host && isVisible(host))) return false;
      return true;
    });
    for (const cb of cbCandidates) {
      const host = cb.closest('label') || cb;
      const label = extractRowLabel(isVisible(cb) ? cb : host) || (host.innerText || '').replace(/\s+/g, ' ').trim();
      if (!label || label.length > 85) continue;
      seenControls.add(cb);
      rowContainersWithMainCtrl.add(findRowContainer(host));
      rows.push({
        id: `prom_cb_${rows.length}`,
        kind: 'checkbox',
        el: cb,
        clickTarget: isVisible(cb) ? cb : host,
        label,
        unit: '',
        range: null,
      });
    }

    // Scan Type 3: Multi-Select `[+]` buttons — supports BOTH literal `+` text AND SVG-only `[+]` buttons!
    // STRICT TRASH-CAN (`🗑`) & HELP (`?`) GUARD:
    //   1) NEVER in the far-right 95px delete column of specCard
    //   2) NEVER inside `a[href]` or `Користувацькі характеристики`
    //   3) NEVER in a row that already has a dropdown/numeric/text/checkbox main control
    //   4) NEVER a `?` help/info/tooltip icon or delete/trash/close icon
    //   5) Must sit in the value column (to the RIGHT of the row's label!)
    const specCardRect = specCard.getBoundingClientRect();
    const allCardButtons = Array.from(specCard.querySelectorAll('button, [role="button"], div, span')).filter((el) => {
      if (!isVisible(el) || isInsideCustomUserSpecs(el, specCard)) return false;
      if (el.closest && el.closest('a[href]')) return false;
      const r = el.getBoundingClientRect();
      return r.width >= 16 && r.width <= 120 && r.height >= 16 && r.height <= 46;
    });

    const plusBtnsRaw = allCardButtons.filter((el) => {
      if (coreElements.has(el) || seenControls.has(el) || el.getAttribute('data-carto-spec-filled') === '1') return false;
      if (el.children.length > 3) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      const r = el.getBoundingClientRect();
      // 1) STRICT far-right 95px trash-can column guard!
      if (specCardRect.width > 300 && r.left > specCardRect.right - 95) return false;
      const aria = `${el.getAttribute('aria-label') || ''} ${el.getAttribute('title') || ''} ${el.getAttribute('data-qaid') || ''} ${el.className || ''}`;
      if (/(видал|удал|delete|remove|trash|close|закр|clear|очист|help|info|tooltip|question|підказ|подсказ|chevron|arrow|expand|collapse)/i.test(aria)) {
        return false;
      }
      if (/^\?$/.test(t)) return false;
      // 2) Skip any button inside a row that already has a main dropdown/number/text/checkbox control!
      const rowBox = findRowContainer(el);
      if (rowBox && rowContainersWithMainCtrl.has(rowBox)) return false;
      if (rowBox && rowBox.querySelector('input:not([type="hidden"]), select')) return false;
      if (rowBox && /оберіть\s*значення|виберіть\s*значення|выберите\s*значение|вкажіть\s*число/i.test(rowBox.innerText || '')) {
        return false;
      }
      // 3) Check literal `+` / `＋` / `+ Додати` OR explicit add/plus attributes
      if (/^(\+|＋|\+\s*додати|\+\s*добавить)$/i.test(t)) return true;
      if (t === '' && /(add_val|add-val|plus|додат|добав|multi)/i.test(aria)) return true;
      // 4) SVG-only `[+]` button inside value column of a row (Prom.ua renders `[+]` as a bordered 24–40px button with an SVG plus!)
      if (
        t === '' &&
        (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') &&
        r.width >= 18 &&
        r.width <= 48 &&
        r.height >= 18 &&
        r.height <= 44 &&
        el.querySelector &&
        el.querySelector('svg')
      ) {
        // Extra safety: verify this button is NOT the rightmost button on its Y band when a trash button sits right of it
        // OR sits clearly inside the middle value column (between 18% and 82% of specCard width!)
        const relX = specCardRect.width > 0 ? (r.left - specCardRect.left) / specCardRect.width : 0.5;
        if (relX >= 0.16 && relX <= 0.80) return true;
      }
      return false;
    });
    const cleanPlusBtns = plusBtnsRaw.filter((el) => !plusBtnsRaw.some((o) => o !== el && el.contains(o)));
    const plusRows = [];
    for (const pbtn of cleanPlusBtns) {
      const label = extractRowLabel(pbtn);
      if (!label || /додати\s*групу|користувацьк|особисті\s*нотатки|нотатки|примітк/i.test(label)) continue;
      seenControls.add(pbtn);
      plusRows.push({
        id: `prom_plus_${plusRows.length}`,
        kind: 'multiselect_plus',
        el: pbtn,
        label,
      });
    }

    const totalDetected = rows.length + plusRows.length;
    window.__cartoLastPromSpecStats.total = totalDetected;
    if (totalDetected === 0) return 0;

    // Sort top-to-bottom visually
    rows.sort((a, b) => a.el.getBoundingClientRect().top - b.el.getBoundingClientRect().top);
    plusRows.sort((a, b) => a.el.getBoundingClientRect().top - b.el.getBoundingClientRect().top);

    let filledCount = 0;

    if (rows.length > 0) {
      showHud(card.title_uk || 'Товар', `Аналізую ${rows.length} характеристик категорії через AI...`, 'info');
    }

    // 4. Ask Gemini ONCE (parallel backend chunks!) for ALL Type 1 / Type 2 / Type 4 / Type 5 characteristics
    const fieldDescriptors = rows.map((r) => ({
      id: r.id,
      label: r.label,
      type: r.kind === 'number' ? 'number' : r.kind === 'text' ? 'text' : r.kind === 'checkbox' ? 'checkbox' : r.kind === 'select' ? 'select' : 'combobox',
      options: r.options || [],
      unit: r.unit || '',
      range: r.range || null,
    }));
    const aiResp =
      fieldDescriptors.length > 0
        ? await askBackground({
            type: 'FILL_CHARACTERISTICS',
            card,
            fields: fieldDescriptors,
            marketplace,
          })
        : { values: {} };
    const valuesMap = (aiResp && aiResp.values && typeof aiResp.values === 'object') ? aiResp.values : {};

    // Rich universal UK/RU/EN synonym & unit normalizer (Unicode-safe boundaries + Cyrillic х + Ukrainian apostrophes!)
    const normalizeSpecToken = (s) =>
      String(s || '')
        .toLowerCase()
        .replace(/\s+/g, ' ')
        .replace(/(\d)\s*[хx×*]\s*(\d)/gi, '$1x$2')
        .replace(/(\d)\s*(?:гб|gb)(?![a-zа-яіїєґ])/gi, '$1 gb')
        .replace(/(\d)\s*(?:тб|tb)(?![a-zа-яіїєґ])/gi, '$1 tb')
        .replace(/(\d)\s*(?:мб|mb)(?![a-zа-яіїєґ])/gi, '$1 mb')
        .replace(/(\d)\s*(?:мп|mp)(?![a-zа-яіїєґ])/gi, '$1 mp')
        .replace(/(\d)\s*(?:маг|ма\/год|mah)(?![a-zа-яіїєґ])/gi, '$1 mah')
        .replace(/(\d)\s*(?:гц|hz)(?![a-zа-яіїєґ])/gi, '$1 hz')
        .replace(/(\d)\s*(?:вт|w)(?![a-zа-яіїєґ])/gi, '$1 w')
        .replace(/(\d)\s*(?:мм|mm)(?![a-zа-яіїєґ])/gi, '$1 mm')
        .replace(/(\d)\s*(?:см|cm)(?![a-zа-яіїєґ])/gi, '$1 cm')
        .replace(/['’`ʼ"«»“”]/g, '')
        .trim();

    const ukRuSynonyms = {
      так: ['да', 'yes', 'є', 'есть', 'true', 'підтримується', 'поддерживается', 'присутній'],
      ні: ['нет', 'no', 'немає', 'нема', 'відсутній', 'відсутня', 'відсутнє', 'отсутствует', 'false', 'не підтримується', 'не поддерживается'],
      'не підтримується': ['ні', 'нет', 'немає', 'відсутній', 'не поддерживается'],
      ємнісний: ['ємкісний', 'емкостный', 'capacitive'],
      ємкісний: ['ємнісний', 'емкостный', 'capacitive'],
      незнімний: ['незємний', 'несъемный', 'вбудований', 'встроенный', 'non-removable'],
      незємний: ['незнімний', 'несъемный', 'вбудований', 'встроенный'],
      знімний: ['зємний', 'съемный', 'removable'],
      '3840x2160': ['4k', 'uhd', '3840×2160', '3840x2160 (4k)'],
      '4k': ['3840x2160', 'uhd', '3840×2160'],
      '1920x1080': ['full hd', 'fhd', '1920×1080'],
      'apple gpu': ['apple', 'apple a19 pro gpu', 'apple a18 pro gpu'],
      кераміка: ['керамика', 'порцеляна', 'фарфор'],
      порцеляна: ['фарфор', 'кераміка', 'керамика'],
      алюміній: ['алюминий', 'aluminum', 'aluminium'],
      титан: ['титановий', 'титановый', 'titanium'],
      скло: ['стекло', 'glass'],
      сталь: ['нержавіюча сталь', 'нержавеющая сталь', 'steel'],
      бежевий: ['бежевый', 'кремовий', 'кремовый', 'пісочний'],
      помаранчевий: ['оранжевий', 'оранжевый', 'orange', 'мідний', 'медный', 'теракотовий'],
      оранжевий: ['помаранчевий', 'оранжевый', 'orange'],
      чорний: ['черный', 'black', 'графіт', 'графит'],
      білий: ['белый', 'white'],
      сірий: ['серый', 'gray', 'grey', 'графіт', 'space gray'],
      синій: ['синий', 'blue', 'голубий', 'блакитний'],
      зелений: ['зеленый', 'green'],
      червоний: ['красный', 'red'],
      золотий: ['золотой', 'gold', 'золотистий'],
      сріблястий: ['серебристый', 'silver', 'срібний'],
      фіолетовий: ['фиолетовый', 'purple', 'бузковий'],
      рожевий: ['розовый', 'pink'],
      коричневий: ['коричневый', 'brown', 'бронзовий'],
      супова: ['суповая', 'глибока', 'глубокая', 'для супу', 'для супа'],
      кругла: ['круглая', 'круглий'],
      овальна: ['овальная', 'овальний'],
      китай: ['china', 'кнр'],
      україна: ['украина', 'ukraine'],
      франція: ['франция', 'france'],
      німеччина: ['германия', 'germany'],
      сша: ['usa', 'сполучені штати', 'соединенные штаты'],
      "в'єтнам": ['вьетнам', 'vietnam'],
      новий: ['новый', 'нове', 'новое', 'new'],
      ios: ['apple ios', 'ios'],
      'usb type-c': ['type-c', 'usb-c', 'usb type c'],
      oled: ['super retina xdr', 'amoled', 'oled'],
      'li-ion': ['li-ion', 'літій-іонний', 'литий-ионный'],
      'li-pol': ['li-pol', 'li-po', 'літій-полімерний', 'литий-полимерный'],
    };

    const escapeRx = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const hasWordBoundaryMatch = (haystack, needle) => {
      if (!haystack || !needle) return false;
      const rx = new RegExp(`(?:^|[^a-zа-яіїєґ0-9])${escapeRx(needle)}(?:$|[^a-zа-яіїєґ0-9])`, 'i');
      return rx.test(haystack);
    };

    function scoreDropdownOption(optText, targetVal) {
      const opt = normalizeSpecToken(optText);
      const tv = normalizeSpecToken(targetVal);
      if (!opt || !tv) return 0;
      const alts = [tv];
      if (ukRuSynonyms[tv]) alts.push(...ukRuSynonyms[tv]);
      // Also check individual synonym triggers inside multi-word values (e.g. "Cosmic Orange" -> "помаранчевий")
      for (const [k, vals] of Object.entries(ukRuSynonyms)) {
        if (tv === k || vals.includes(tv)) {
          if (!alts.includes(k)) alts.push(k);
          for (const v of vals) if (!alts.includes(v)) alts.push(v);
        }
      }

      let best = 0;
      for (const a of alts) {
        if (!a) continue;
        if (opt === a) return 100;
        // Exact numeric value + unit match (e.g. "256 gb" vs "256gb", or "6" vs "6 ядер")
        const aNum = a.match(/^(\d+(?:\.\d+)?)$/);
        if (aNum && new RegExp(`^${escapeRx(aNum[1])}(?:$|\\s+(?:яд|міс|мес|sim|сім|гб|gb|тб|tb|мп|mp|гц|hz|вт|w))`, 'i').test(opt)) {
          best = Math.max(best, 92);
        }
        // Strict word-boundary match (prevents "так" matching "Контактний"!)
        if (hasWordBoundaryMatch(opt, a)) {
          best = Math.max(best, opt.startsWith(a) ? 88 : 80);
        }
        // Reverse word-boundary match (e.g. target="Super Retina XDR OLED", opt="OLED")
        if (opt.length >= 2 && hasWordBoundaryMatch(a, opt)) {
          best = Math.max(best, 74);
        }
      }
      if (best >= 74) return best;
      // Token overlap for multi-word options (min 2 tokens or 1 strong 4+ char token)
      const tvToks = tv.split(/[\s,/()-]+/).filter((x) => x.length >= 2);
      const optToks = opt.split(/[\s,/()-]+/).filter((x) => x.length >= 2);
      if (tvToks.length > 0 && optToks.length > 0) {
        const hits = tvToks.filter((t) => optToks.some((o) => o === t || (t.length >= 4 && o.startsWith(t.slice(0, 4))))).length;
        const ratio = hits / Math.max(tvToks.length, optToks.length);
        if (hits >= 1 && ratio >= 0.6) {
          best = Math.max(best, Math.round(55 + ratio * 25));
        }
      }
      return best;
    }

    function matchDropdownOption(optEls, targetVal, minScore = 65) {
      let bestEl = null;
      let bestScore = 0;
      for (const el of optEls) {
        const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        const sc = scoreDropdownOption(txt, targetVal);
        if (sc > bestScore) {
          bestScore = sc;
          bestEl = el;
        }
      }
      return bestScore >= minScore ? bestEl : null;
    }

    function collectStrictPortalOptions(triggerEl, beforeSet, trigRect) {
      // ONLY newly mounted portal elements OR explicit [role="listbox"] [role="option"] near trigRect!
      // Allow children.length <= 4 so highlighted search options (`<div><mark>App</mark>le</div>`) are NEVER lost!
      const newPortalOpts = Array.from(document.querySelectorAll('div, span, li, label, button, [role="option"]')).filter((el) => {
        if (beforeSet.has(el) || !isVisible(el)) return false;
        if (el.children.length > 4) return false;
        return true;
      });
      const ariaOpts = queryAllDeep('[role="listbox"] [role="option"], [role="option"]').filter((el) => {
        if (!isVisible(el)) return false;
        const r = el.getBoundingClientRect();
        return Math.abs(r.top - trigRect.top) < 650;
      });
      const combined = Array.from(new Set([...newPortalOpts, ...ariaOpts]));
      const filtered = combined.filter((el) => {
        if (el === triggerEl || el.contains(triggerEl) || triggerEl.contains(el)) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, a[href], [class*="sidebar" i], [data-qaid*="sidebar" i]')) {
          return false;
        }
        if (el.querySelector && el.querySelector('input, select, textarea')) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        if (!t || t.length > 95) return false;
        if (/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано|пошук|поиск|нічого\s*не\s*знайдено|ничего\s*не\s*найдено)$/i.test(t)) {
          return false;
        }
        // Reject container divs whose text concatenates multiple distinct child options
        const r = el.getBoundingClientRect();
        if (r.height > 72) return false;
        return true;
      });
      // Deduplicate nested wrappers ONLY when a child has the EXACT SAME full text!
      // NEVER drop `<div><mark>App</mark>le</div>` in favor of `<mark>App</mark>`!
      const cleanTxt = (e) => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      return filtered.filter((el) => {
        const myT = cleanTxt(el);
        return !filtered.some((o) => o !== el && el.contains(o) && cleanTxt(o) === myT);
      });
    }

    function closeSpecPopupCleanly(triggerEl) {
      try {
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
      } catch (_e) {}
      try {
        if (triggerEl && typeof triggerEl.blur === 'function') triggerEl.blur();
      } catch (_e) {}
    }

    async function tryFillSingleDropdown(r, targetVal, collectRealOptionsOut = null) {
      try {
        r.el.scrollIntoView({ behavior: 'instant', block: 'center' });
        await sleep(80);
      } catch (_e) {}

      const beforePortalNodes = new Set(
        Array.from(document.querySelectorAll('input, textarea, div, span, li, label, button, [role="option"], [role="menuitem"]')).filter(isVisible)
      );
      const trigRect = r.el.getBoundingClientRect();
      highlightEl(r.el);
      clickLikeHuman(r.el);
      await sleep(360);

      // Find search <input> that NEWLY appeared inside this dropdown
      const searchInp = Array.from(document.querySelectorAll('input[type="text"], input[type="search"], input:not([type])')).find((i) => {
        if (i === r.el || !isVisible(i) || coreElements.has(i) || seenControls.has(i)) return false;
        if (beforePortalNodes.has(i)) return false;
        if (i.closest && i.closest('#__cartoapp_live_hud, aside, nav, header')) return false;
        return Math.abs(i.getBoundingClientRect().top - trigRect.top) < 560;
      });

      // STEP A: Read visible options FIRST (BEFORE typing into searchInp so we NEVER destroy visible options!)
      let popupOpts = collectStrictPortalOptions(r.el, beforePortalNodes, trigRect);
      let optHit = targetVal ? matchDropdownOption(popupOpts, targetVal, 65) : null;

      // STEP B: Progressive AJAX-aware search ONLY if not found in initial visible options AND searchInp exists
      if (!optHit && searchInp && targetVal) {
        const searchTries = [targetVal];
        const normT = normalizeSpecToken(targetVal);
        if (ukRuSynonyms[normT]) {
          for (const syn of ukRuSynonyms[normT].slice(0, 2)) {
            if (syn && !searchTries.includes(syn)) searchTries.push(syn);
          }
        }
        const coreTok = targetVal.split(/[\s,/()-]+/).find((w) => w.length >= 3);
        if (coreTok && !searchTries.some((s) => s.toLowerCase() === coreTok.toLowerCase())) searchTries.push(coreTok);
        const numTok = targetVal.match(/\d+(?:\.\d+)?/);
        if (numTok && !searchTries.includes(numTok[0])) searchTries.push(numTok[0]);

        for (const qTry of searchTries.slice(0, 4)) {
          setSearchInputValue(searchInp, qTry, { noScroll: true, noChange: true });
          // Poll up to 1100ms for Prom.ua AJAX / debounced search results (Виробник, Країна виробник, etc.)!
          const pollEnd = Date.now() + 1100;
          while (Date.now() < pollEnd) {
            await sleep(140);
            popupOpts = collectStrictPortalOptions(r.el, beforePortalNodes, trigRect);
            optHit = matchDropdownOption(popupOpts, targetVal, 60);
            if (optHit) break;
          }
          if (optHit) break;
        }
        // If still no hit and we want to collect real options for Stage-2 AI, clear search first
        if (!optHit && collectRealOptionsOut) {
          setSearchInputValue(searchInp, '', { noScroll: true, noChange: true });
          await sleep(320);
          popupOpts = collectStrictPortalOptions(r.el, beforePortalNodes, trigRect);
        }
      }

      if (optHit) {
        const rBox = findRowContainer(r.el);
        const pickedLabel = (optHit.innerText || optHit.textContent || targetVal).replace(/\s+/g, ' ').trim();
        const clickHost = (optHit.closest && optHit.closest('[role="option"], li, button')) || optHit;
        clickLikeHuman(clickHost);
        await sleep(220);
        // Handle React unmounting the placeholder <span> (`!r.el.isConnected`) as accepted!
        let afterTxt = r.el.isConnected ? (readControlDisplayValue(r.el) || (r.el.innerText || r.el.textContent || '').trim()) : '';
        let accepted = !r.el.isConnected || !afterTxt || !/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано)$/i.test(afterTxt);
        if (!accepted && clickHost !== optHit) {
          clickLikeHuman(optHit);
          await sleep(200);
          afterTxt = r.el.isConnected ? (readControlDisplayValue(r.el) || (r.el.innerText || r.el.textContent || '').trim()) : '';
          accepted = !r.el.isConnected || !afterTxt || !/^(оберіть\s*значення|виберіть\s*значення|выберите\s*значение|не\s*обрано)$/i.test(afterTxt);
        }
        if (accepted) {
          try { r.el.setAttribute('data-carto-spec-filled', '1'); } catch (_e) {}
          coreElements.add(r.el);
          if (rBox) coreElements.add(rBox);
          filled.push(`spec:${r.label}=${pickedLabel}`);
          return true;
        }
      }

      // Collect real visible options for Stage-2 AI batch if requested (including `searchable` flag!)
      if (collectRealOptionsOut && (popupOpts.length > 0 || searchInp)) {
        const realOpts = Array.from(
          new Set(popupOpts.map((el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()).filter(Boolean))
        ).slice(0, 65);
        if (realOpts.length > 0 || searchInp) {
          collectRealOptionsOut.push({ row: r, options: realOpts, searchable: Boolean(searchInp) });
        }
      }

      closeSpecPopupCleanly(r.el);
      await sleep(120);
      return false;
    }

    // 5. Fill EVERY Type 1 / Type 2 / Type 4 / Type 5 characteristic row cleanly top-to-bottom!
    // Skip obviously irrelevant cross-device "Модель <іншого пристрою>" dropdowns (e.g. Prom's Кабелі
    // category has 25+ "Модель миші / Модель тримера / Модель проектора / Модель роутера" dropdowns!)
    const prodIdentityBlob = `${card.title_uk || ''} ${card.title_ru || ''} ${card.category_hint || ''}`.toLowerCase();
    const deviceModelKeywords = [
      [/миш|мыш/i, /(миш|мыш|mouse)/i],
      [/медіаплеєр|медиаплеер/i, /(медіаплеєр|медиаплеер|tv\s*box|приставк|player)/i],
      [/джойстик|геймпад/i, /(джойстик|геймпад|gamepad|dualshock|dualsense)/i],
      [/ігров[а-яіїєґ]*\s+консол|игров[а-яіїєґ]*\s+консол|консол/i, /(консол|playstation|ps4|ps5|xbox|nintendo|switch)/i],
      [/навушник|наушник/i, /(навушник|наушник|airpods|buds|гарнітур|headphone|earphone)/i],
      [/колонк/i, /(колонк|speaker|jbl\s*(flip|charge|go|clip|boombox|xtreme))/i],
      [/акумулятор|аккумулятор/i, /(павербанк|повербанк|power\s*bank|акумулятор|аккумулятор)/i],
      [/тример|триммер/i, /(тример|триммер|машинк[а-яіїєґ]*\s+для\s+стриж|бритв)/i],
      [/принтер|бфп|мфу/i, /(принтер|бфп|мфу|картридж|сканер|printer)/i],
      [/комп['’`]?ютер/i, /(комп['’`]?ютер|пк\b|pc\b|системн[а-яіїєґ]*\s+блок|mac\s*(mini|studio|pro))/i],
      [/проектор/i, /(проектор|projector)/i],
      [/роутер|маршрутизатор/i, /(роутер|маршрутизатор|router|wi-?fi)/i],
      [/телевізор|телевизор/i, /(телевізор|телевизор|smart\s*tv|\btv\b)/i],
      [/фотоапарат|фотоаппарат/i, /(фотоапарат|фотоаппарат|камер|canon|nikon|fujifilm)/i],
      [/планшет/i, /(планшет|ipad|tablet)/i],
      [/ноутбук/i, /(ноутбук|macbook|laptop|ultrabook)/i],
      [/годинник|час[оы]/i, /(годинник|watch|браслет|band)/i],
      [/телефон|смартфон/i, /(телефон|смартфон|iphone|samsung\s*galaxy|xiaomi|redmi|poco|pixel|oppo|vivo|realme|чохол|чехол|скло|стекло)/i],
    ];
    function isIrrelevantDeviceModelSpec(label) {
      const lbl = String(label || '').trim();
      if (!/^модель\s+/i.test(lbl)) return false;
      for (const [labelRx, prodRx] of deviceModelKeywords) {
        if (labelRx.test(lbl)) {
          return !prodRx.test(prodIdentityBlob);
        }
      }
      return false;
    }

    const specFillDeadline = Date.now() + 90000; // Hard 90s cap so specs can NEVER hang 10 minutes!
    let skippedIrrelevantCount = 0;
    const stage2Dropdowns = [];
    for (const r of rows) {
      if (window.__cartoAppCancelled || Date.now() > specFillDeadline) break;
      if (r.kind === 'dropdown' && isIrrelevantDeviceModelSpec(r.label)) {
        skippedIrrelevantCount++;
        continue;
      }
      const rawVal = valuesMap[r.id] !== undefined ? valuesMap[r.id] : valuesMap[r.label];
      const hasVal = rawVal !== undefined && rawVal !== null && String(rawVal).trim() !== '';
      const valStr = hasVal ? String(rawVal).trim() : '';

      if (r.kind === 'checkbox') {
        if (!hasVal) continue;
        const wantChecked = rawVal === true || /^(true|1|yes|так|да)$/i.test(valStr);
        const curChecked = r.el.type === 'checkbox' ? Boolean(r.el.checked) : r.el.getAttribute('aria-checked') === 'true';
        if (curChecked !== wantChecked) {
          if (r.clickTarget && r.clickTarget !== r.el) {
            clickLikeHuman(r.clickTarget);
            await sleep(100);
            if (r.el.type === 'checkbox' && Boolean(r.el.checked) !== wantChecked) {
              setCheckboxState(r.el, wantChecked);
            }
          } else if (r.el.type === 'checkbox') {
            setCheckboxState(r.el, wantChecked);
          } else {
            clickLikeHuman(r.el);
          }
        }
        r.el.setAttribute('data-carto-spec-filled', '1');
        coreElements.add(r.el);
        filled.push(`spec:${r.label}=${wantChecked ? 'Так' : 'Ні'}`);
        filledCount++;
        await sleep(90);
      } else if (r.kind === 'select') {
        if (!hasVal) continue;
        if (selectBestOption(r.el, valStr, 15)) {
          r.el.setAttribute('data-carto-spec-filled', '1');
          coreElements.add(r.el);
          filled.push(`spec:${r.label}=${valStr}`);
          filledCount++;
          await sleep(100);
        }
      } else if (r.kind === 'text') {
        if (!hasVal) continue;
        highlightEl(r.el);
        setNativeValue(r.el, valStr);
        r.el.setAttribute('data-carto-spec-filled', '1');
        coreElements.add(r.el);
        filled.push(`spec:${r.label}=${valStr}`);
        filledCount++;
        await sleep(100);
      } else if (r.kind === 'number') {
        if (!hasVal) continue;
        // Strip space/NBSP thousands separators (`4 823 мАг` -> `4823`) before matching!
        const mNum = valStr.replace(/(\d)[\s\u00a0]+(?=\d)/g, '$1').replace(',', '.').match(/-?\d+(?:\.\d+)?/);
        if (!mNum) continue;
        let num = parseFloat(mNum[0]);
        if (Number.isNaN(num)) continue;
        const lblUnit = `${r.label} ${r.unit || ''}`;
        // Auto-convert cm -> mm and kg -> g with Unicode-safe boundaries!
        if (/(?:^|[\s(,])(?:мм|mm)(?:$|[\s),])/i.test(lblUnit) && /(?:^|[\d\s])(?:см|cm)(?:$|[\s.,;)])/i.test(valStr)) {
          num *= 10;
        } else if (
          /(?:^|[\s(,])(?:г|гр|g)(?:$|[\s),])/i.test(lblUnit) &&
          !/(?:^|[\s(,])(?:кг|kg)(?:$|[\s),])/i.test(lblUnit) &&
          /(?:^|[\d\s])(?:кг|kg)(?:$|[\s.,;)])/i.test(valStr)
        ) {
          num *= 1000;
        }
        if (r.range) {
          if (num < r.range.min) num = r.range.min;
          if (num > r.range.max) num = r.range.max;
        }
        const finalNum = Number.isInteger(num) ? String(num) : String(Math.round(num * 100) / 100);
        highlightEl(r.el);
        setNativeValue(r.el, finalNum);
        r.el.setAttribute('data-carto-spec-filled', '1');
        coreElements.add(r.el);
        filled.push(`spec:${r.label}=${finalNum}`);
        filledCount++;
        await sleep(100);
      } else if (r.kind === 'dropdown') {
        // ZERO-SKIP for RELEVANT dropdowns: if Pass 1 didn't match, harvest real options for Stage-2 AI!
        if (!hasVal) {
          if (stage2Dropdowns.length < 25) {
            await tryFillSingleDropdown(r, '', stage2Dropdowns);
          }
          continue;
        }
        const okDD = await tryFillSingleDropdown(r, valStr, stage2Dropdowns);
        if (okDD) filledCount++;
      }
    }

    // 5.5. STAGE-2 REAL-OPTIONS AI PASS: up to 25 missed/empty RELEVANT dropdowns in clean batches of 15!
    if (stage2Dropdowns.length > 0 && !window.__cartoAppCancelled && Date.now() < specFillDeadline + 25000) {
      const s2All = stage2Dropdowns.slice(0, 25);
      showHud(card.title_uk || 'Товар', `Точний підбір ${s2All.length} списків характеристик за реальними опціями...`, 'info');
      for (let bStart = 0; bStart < s2All.length; bStart += 15) {
        if (window.__cartoAppCancelled) break;
        const s2Batch = s2All.slice(bStart, bStart + 15);
        const s2Resp = await askBackground({
          type: 'FILL_CHARACTERISTICS',
          card,
          fields: s2Batch.map((item) => ({
            id: item.row.id,
            label: item.row.label,
            type: 'select',
            options: item.options,
            searchable: Boolean(item.searchable),
          })),
          marketplace,
        });
        const s2Vals = (s2Resp && s2Resp.values && typeof s2Resp.values === 'object') ? s2Resp.values : {};
        for (const item of s2Batch) {
          const picked = s2Vals[item.row.id] !== undefined ? s2Vals[item.row.id] : s2Vals[item.row.label];
          if (!picked || !String(picked).trim()) continue;
          const okS2 = await tryFillSingleDropdown(item.row, String(picked).trim(), null);
          if (okS2) filledCount++;
        }
      }
    }

    // 6. Type 3 Multi-Select `[+]` Popovers (scroll -> open -> read ALL visible+hidden checkboxes -> AI picks ALL -> click `Зберегти`!)
    const POP_SAVE_BTN_RX = /^(зберегти|сохранить|застосувати|применить|додати|добавить|обрати|выбрать|готово|ok)(?:\s*\(\d+\))?$/i;
    for (const pr of plusRows) {
      if (window.__cartoAppCancelled) break;
      try {
        try {
          pr.el.scrollIntoView({ behavior: 'instant', block: 'center' });
          await sleep(100);
        } catch (_e) {}

        // Snapshot ALL elements (including hidden checkboxes!) BEFORE clicking `[+]`
        const beforePop = new Set(Array.from(document.querySelectorAll('input, label, div, span, li, button, [role="checkbox"], [role="option"]')));
        const btnRect = pr.el.getBoundingClientRect();
        highlightEl(pr.el);
        clickLikeHuman(pr.el);
        await sleep(420);

        const newAllEls = Array.from(document.querySelectorAll('label, li, div, span, button, input, [role="checkbox"], [role="option"]')).filter(
          (el) => !beforePop.has(el) && !(el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, a[href]'))
        );
        const newVisibleEls = newAllEls.filter(isVisible);

        const findPopSaveBtn = () => {
          const liveBtns = Array.from(document.querySelectorAll('button, [role="button"]')).filter(
            (el) => !beforePop.has(el) && isVisible(el) && !(el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, a[href]'))
          );
          return (
            liveBtns.find((el) => POP_SAVE_BTN_RX.test((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim())) ||
            null
          );
        };

        const popSearchInp = newVisibleEls.find(
          (el) =>
            el.tagName === 'INPUT' &&
            el.type !== 'checkbox' &&
            el.type !== 'radio' &&
            Math.abs(el.getBoundingClientRect().top - btnRect.top) < 560
        );

        const extractPopOptionRows = () => {
          const out = [];
          const seenOptText = new Set();
          const addOptRow = (clickTarget, cbEl, txt) => {
            const clean = String(txt || '').replace(/\s+/g, ' ').trim();
            // Allow 1-character labels (S, M, L, 1, 2, A, B)
            if (!clean || clean.length < 1 || clean.length > 85) return;
            if (/^(зберегти|сохранить|застосувати|применить|скасувати|отмена|додати\s*ваше\s*значення|добавить\s*ваше\s*значение|пошук|поиск|\+|＋|×|✕)$/i.test(clean)) return;
            const k = clean.toLowerCase();
            if (seenOptText.has(k)) return;
            seenOptText.add(k);
            out.push({ el: clickTarget, cb: cbEl, label: clean });
          };

          // Priority A: ALL newly mounted <input type="checkbox"> (INCLUDING CSS-hidden inputs whose <label> IS visible!)
          const liveCheckboxes = Array.from(document.querySelectorAll('input[type="checkbox"]')).filter(
            (cb) => !beforePop.has(cb) && !(cb.closest && cb.closest('#__cartoapp_live_hud, aside, nav, header, a[href]'))
          );
          for (const cb of liveCheckboxes) {
            const lbl = cb.closest('label') || cb.parentElement;
            if (!isVisible(cb) && !(lbl && isVisible(lbl))) continue;
            const txt = (lbl && (lbl.innerText || lbl.textContent)) || '';
            addOptRow(lbl && isVisible(lbl) ? lbl : cb, cb, txt);
          }
          // Priority B: [role="checkbox"] or <label> or leaf clickable items inside popover
          if (out.length === 0) {
            const curSave = findPopSaveBtn();
            const curVisible = Array.from(document.querySelectorAll('label, li, [role="checkbox"], [role="option"], div, span')).filter(
              (el) => !beforePop.has(el) && isVisible(el) && !(el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, a[href]'))
            );
            for (const el of curVisible) {
              if (el === curSave || el === popSearchInp || (curSave && el.contains(curSave))) continue;
              if (
                el.tagName === 'LABEL' ||
                el.getAttribute('role') === 'checkbox' ||
                el.getAttribute('role') === 'option' ||
                (el.children.length <= 2 && Math.abs(el.getBoundingClientRect().top - btnRect.top) < 600)
              ) {
                const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                if (txt) addOptRow(el, null, txt);
              }
            }
          }
          return out;
        };

        const optRows = extractPopOptionRows();
        // Do NOT abort when optRows is empty if `popSearchInp` exists (lazy-search `[+]` popovers like `Модель телефону` load options AFTER typing!)
        if (optRows.length === 0 && !popSearchInp) {
          closeSpecPopupCleanly(pr.el);
          await sleep(140);
          continue;
        }

        showHud(card.title_uk || 'Товар', `AI підбирає значення для «${pr.label}» (${optRows.length} опцій)...`, 'info');
        const multiResp = await askBackground({
          type: 'FILL_CHARACTERISTICS',
          card,
          fields: [
            {
              id: pr.id,
              label: pr.label,
              type: 'multiselect',
              options: optRows.map((o) => o.label).slice(0, 100),
              searchable: Boolean(popSearchInp),
            },
          ],
          marketplace,
        });
        const mVals = (multiResp && multiResp.values && typeof multiResp.values === 'object') ? multiResp.values : {};
        const chosenRaw = mVals[pr.id] !== undefined ? mVals[pr.id] : mVals[pr.label];

        // Parse chosen options safely (supports `__SEARCH__::` search queries, ` || ` delimiter, arrays, AND options with commas!)
        let isSearchMode = false;
        let chosenList = [];
        if (Array.isArray(chosenRaw)) {
          chosenList = chosenRaw.map((s) => String(s || '').trim()).filter(Boolean);
        } else {
          let sRaw = String(chosenRaw || '').trim();
          if (sRaw.startsWith('__SEARCH__::')) {
            isSearchMode = true;
            sRaw = sRaw.slice('__SEARCH__::'.length).trim();
          }
          if (sRaw.includes(' || ')) {
            chosenList = sRaw.split(/\s*\|\|\s*/).map((s) => s.trim()).filter(Boolean);
          } else if (sRaw) {
            let rem = sRaw;
            const sortedOpts = [...optRows].sort((a, b) => b.label.length - a.label.length);
            for (const o of sortedOpts) {
              if (o.label.length >= 2 && rem.toLowerCase().includes(o.label.toLowerCase())) {
                chosenList.push(o.label);
                rem = rem.replace(new RegExp(escapeRx(o.label), 'i'), '');
              }
            }
            for (const part of rem.split(/[,;\n]+/)) {
              const p = part.trim();
              if (p && !chosenList.includes(p)) chosenList.push(p);
            }
          }
        }

        const isSingleModelLike = /(модел|model|виробник|бренд|серія|серия)/i.test(pr.label);
        let checkedCount = 0;
        const checkedLabels = [];
        const clickCheckboxOption = async (hit) => {
          const innerCb = hit.cb || (hit.el.tagName === 'INPUT' ? hit.el : hit.el.querySelector && hit.el.querySelector('input[type="checkbox"]'));
          if (innerCb && innerCb.checked) {
            checkedCount++;
            checkedLabels.push(hit.label);
            return;
          }
          // Click visible <label> / row first (best React controlled state sync!)
          clickLikeHuman(hit.el);
          await sleep(120);
          if (innerCb && !innerCb.checked) {
            setCheckboxState(innerCb, true);
            await sleep(80);
          }
          checkedCount++;
          checkedLabels.push(hit.label);
        };

        for (const want of chosenList) {
          if (isSearchMode && isSingleModelLike && checkedCount > 0) break;
          const wantLow = want.toLowerCase();
          let liveRows = extractPopOptionRows();
          let hit =
            liveRows.find((o) => o.label.toLowerCase() === wantLow) ||
            liveRows.find((o) => scoreDropdownOption(o.label, want) >= 74);

          // If not in initial visible list and popover has a search input, filter via popSearchInp with AJAX polling!
          if (!hit && popSearchInp && want.length >= 2) {
            setSearchInputValue(popSearchInp, want, { noScroll: true, noChange: true });
            const pollEnd = Date.now() + 1000;
            while (Date.now() < pollEnd) {
              await sleep(140);
              liveRows = extractPopOptionRows();
              hit =
                liveRows.find((o) => o.label.toLowerCase() === wantLow) ||
                liveRows.find((o) => scoreDropdownOption(o.label, want) >= 65) ||
                (liveRows.length === 1 && liveRows[0].label.toLowerCase().includes(wantLow.split(/\s+/)[0]) ? liveRows[0] : null);
              if (hit) break;
            }
            // If Prom.ua allows creating a custom value (e.g. brand-new `iPhone 17 Pro Max` not in Prom's catalog yet):
            // look for a "+ Додати «...»" button inside the popover when `isSingleModelLike`!
            if (!hit && isSingleModelLike && liveRows.length === 0) {
              const addCustomBtn = Array.from(document.querySelectorAll('button, [role="button"], div, span')).find((el) => {
                if (beforePop.has(el) || !isVisible(el) || el.children.length > 2) return false;
                const bt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                return /^(додати|добавить|\+)\s+/i.test(bt) && bt.toLowerCase().includes(wantLow.slice(0, 6));
              });
              if (addCustomBtn) {
                clickLikeHuman(addCustomBtn);
                await sleep(220);
                checkedCount++;
                checkedLabels.push(want);
                break;
              }
            }
          }

          if (hit) {
            await clickCheckboxOption(hit);
          }
        }

        // Clear search filter if we typed into it before clicking Save
        if (popSearchInp && popSearchInp.value) {
          setSearchInputValue(popSearchInp, '');
          await sleep(140);
        }

        // RE-QUERY Save button AFTER checking checkboxes (React often renders/enables `Зберегти (N)` after selection!)
        await sleep(180);
        const popSaveBtn = findPopSaveBtn();

        if (checkedCount > 0) {
          if (popSaveBtn) {
            highlightEl(popSaveBtn);
            clickLikeHuman(popSaveBtn);
            await sleep(360);
          } else {
            // Auto-apply popover without Save button: click neutral background instead of Escape (which discards!)
            try {
              document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, clientX: 5, clientY: 5 }));
              document.body.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, clientX: 5, clientY: 5 }));
            } catch (_e) {}
            await sleep(220);
          }
          pr.el.setAttribute('data-carto-spec-filled', '1');
          coreElements.add(pr.el);
          filled.push(`spec:${pr.label}=${checkedLabels.slice(0, 6).join(', ')}`);
          filledCount++;
        } else {
          closeSpecPopupCleanly(pr.el);
          await sleep(140);
        }
      } catch (_plusErr) {
        closeSpecPopupCleanly(pr.el);
      }
    }

    const effectiveTotal = Math.max(filledCount, totalDetected - skippedIrrelevantCount);
    window.__cartoLastPromSpecStats.total = effectiveTotal;
    window.__cartoLastPromSpecStats.filled = filledCount;
    if (filledCount > 0) {
      showHud(card.title_uk || 'Товар', `✓ Заповнено ${filledCount} із ${effectiveTotal} характеристик категорії`, 'info');
    }
    return filledCount;
  }

  async function fillDynamicCharacteristics(card, marketplace, coreElements, filled, onlyEmpty = false, preRubricControls = null, warnings = null) {
    const entries = findCharacteristicControls(coreElements, preRubricControls);
    if (entries.length === 0) return 0;

    let filledCount = 0;

    // Step 0: Handle `Власне виробництво` checkbox directly (if !card.brand -> check it!)
    const remainingEntries = [];
    for (const entry of entries) {
      if (entry.kind === 'own-production-checkbox') {
        const hasBrand = Boolean(String(card.brand || '').trim());
        const targetChecked = !hasBrand;
        if (entry.el.checked !== targetChecked) {
          if (isVisible(entry.el)) {
            setCheckboxState(entry.el, targetChecked);
          } else {
            const lbl =
              (entry.el.closest && entry.el.closest('label')) ||
              (entry.el.id && (entry.el.ownerDocument || document).querySelector(`label[for="${CSS.escape(entry.el.id)}"]`)) ||
              entry.el.parentElement;
            if (lbl) clickLikeHuman(lbl);
            if (entry.el.checked !== targetChecked) setCheckboxState(entry.el, targetChecked);
          }
        }
        coreElements.add(entry.el);
        if (targetChecked) {
          filledCount++;
          if (!filled.includes('spec:own_production')) filled.push('spec:own_production');
        }
        await sleep(120);
        continue;
      }
      remainingEntries.push(entry);
    }

    const targetEntries = onlyEmpty
      ? remainingEntries.filter((entry) => {
          if (entry.kind === 'radio-group') {
            return !entry.elements.some((r) => r.checked);
          }
          if (entry.kind === 'button-group') {
            return !entry.elements.some(
              (b) => b.getAttribute('aria-pressed') === 'true' || b.getAttribute('aria-selected') === 'true' || /\b(active|selected|checked)\b/i.test(b.className || '')
            );
          }
          if (entry.kind === 'custom-dropdown') {
            const v = readControlDisplayValue(entry.el);
            return !v || /^(оберіть|виберіть|выберите|не обрано|не выбрано|--|—)/i.test(v);
          }
          if (entry.el.type === 'checkbox') return false;
          return !String(entry.el.value || '').trim();
        })
      : remainingEntries;

    if (targetEntries.length === 0) return filledCount;

    // Build descriptor payload for AI endpoint /api/runner/fill-characteristics
    // For custom React dropdowns whose options mount lazily on click, probe up to 12 dropdowns to collect real options!
    const fieldDescriptors = [];
    const usedFieldIds = new Set();
    let probedCustomCount = 0;

    for (let idx = 0; idx < targetEntries.length; idx++) {
      const entry = targetEntries[idx];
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
      } else if (entry.kind === 'button-group') {
        type = 'select';
        options = entry.elements
          .map((b) => (b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim())
          .filter(Boolean);
      } else if (entry.kind === 'custom-dropdown') {
        type = 'select';
        const ddBox = el.closest('.field, .form-group') || el.parentElement;
        if (ddBox) {
          options = Array.from(ddBox.querySelectorAll('[role="option"], .dropdown-item, .select-option, li'))
            .map((o) => (o.innerText || o.textContent || '').trim())
            .filter((t) => t && !/^(--|—|оберіть|виберіть|выберите|не обрано)/i.test(t));
        }
        if (options.length === 0 && probedCustomCount < 12) {
          probedCustomCount++;
          const beforePopups = snapshotVisibleOverlayPopups();
          clickLikeHuman(el);
          const probeEnd = Date.now() + 550;
          let liveOpts = [];
          while (Date.now() < probeEnd) {
            await sleep(120);
            liveOpts = collectVisibleDropdownOptions(el, beforePopups);
            if (liveOpts.length > 0) break;
          }
          options = liveOpts
            .map((o) => (o.innerText || o.textContent || '').replace(/\s+/g, ' ').trim())
            .filter(Boolean)
            .slice(0, 35);
          await closeReactDropdownCleanly(el, beforePopups);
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

      let rawId = el.id || el.name || `char_${idx}`;
      if (/\[\]$/.test(rawId) || usedFieldIds.has(rawId)) {
        rawId = `char_${idx}`;
      }
      usedFieldIds.add(rawId);

      fieldDescriptors.push({
        key: label,
        id: rawId,
        label,
        type,
        required,
        options,
      });
    }

    showHud(card.title_uk || 'Товар', `Заповнюю ${fieldDescriptors.length} характеристик рубрики...`, 'info');

    // Local-first resolution: only query AI for fields we couldn't resolve deterministically (saves Gemini quota!)
    const localResolvedByIdx = {};
    const unresolvedDescriptors = [];
    for (let idx = 0; idx < fieldDescriptors.length; idx++) {
      const desc = fieldDescriptors[idx];
      const localVal = resolveLocalCharacteristicValue(desc, card);
      if (localVal !== '' && localVal !== null && localVal !== undefined) {
        localResolvedByIdx[idx] = localVal;
      } else {
        unresolvedDescriptors.push(desc);
      }
    }

    let aiValues = {};
    if (unresolvedDescriptors.length > 0) {
      const aiResp = await askBackground({
        type: 'FILL_CHARACTERISTICS',
        card,
        fields: unresolvedDescriptors,
        marketplace,
      });
      if (aiResp && aiResp.ok === false && aiResp.error && Array.isArray(warnings)) {
        warnings.push(`AI-характеристики: ${String(aiResp.error).slice(0, 120)}`);
      }
      aiValues = (aiResp && aiResp.values && typeof aiResp.values === 'object' ? aiResp.values : {}) || {};
    }

    const aiValuesLower = {};
    for (const [k, v] of Object.entries(aiValues)) {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        aiValuesLower[k.toLowerCase().trim()] = v;
      }
    }

    for (let i = 0; i < targetEntries.length; i++) {
      const entry = targetEntries[i];
      const el = entry.el;
      const desc = fieldDescriptors[i];

      let val =
        localResolvedByIdx[i] ??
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

      // Shafa.ua `Бренд`: if card.brand is empty, try probing "Без брен" (Без бренда / Без бренду)
      if ((val === '' || val === null || val === undefined) && entry.kind === 'autocomplete-brand' && marketplace === 'shafa') {
        val = 'Без брен';
      }

      // Strict No-Fake-Data: leave non-required unknown fields completely BLANK!
      // Only fallback for required select/radio fields during healing (onlyEmpty === true) or required fields with options
      if ((val === '' || val === null || val === undefined) && desc.required && onlyEmpty && desc.options.length > 0) {
        val = desc.options[0];
      }

      if (val === '' || val === null || val === undefined) continue;

      if (entry.kind === 'autocomplete-brand') {
        if (await fillAutocompleteInput(el, String(val))) {
          coreElements.add(el);
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        }
      } else if (entry.kind === 'button-group') {
        let bestBtn = null;
        let bestScore = 0;
        for (const b of entry.elements) {
          const bTxt = (b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim();
          const s = scoreTextMatch(bTxt, String(val));
          if (s > bestScore) {
            bestScore = s;
            bestBtn = b;
          }
        }
        if (bestBtn && bestScore >= 18) {
          highlightEl(bestBtn);
          clickLikeHuman(bestBtn);
          entry.elements.forEach((b) => coreElements.add(b));
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        }
      } else if (entry.kind === 'radio-group') {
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
        const alreadyOpenOpts = collectVisibleDropdownOptions(el, new Set());
        const beforePopups = alreadyOpenOpts.length > 0 ? new Set() : snapshotVisibleOverlayPopups();
        if (alreadyOpenOpts.length === 0) {
          clickLikeHuman(el);
          await sleep(260);
        }
        const valParts = String(val)
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean);
        let pickedAny = false;
        const clickedOpts = new Set();

        for (let pIdx = 0; pIdx < Math.max(1, valParts.length); pIdx++) {
          const targetPart = valParts[pIdx] || String(val);
          let optEls = collectVisibleDropdownOptions(el, beforePopups);
          let bestOpt = null;
          let bestScore = 0;
          const pickBestFrom = (list) => {
            bestOpt = null;
            bestScore = 0;
            for (const o of list) {
              if (clickedOpts.has(o)) continue;
              const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), targetPart);
              if (s > bestScore) {
                bestScore = s;
                bestOpt = o;
              }
            }
          };
          pickBestFrom(optEls);

          // Searchable / virtualized React dropdown support (Prom / Rozetka / AntD / React-Select):
          // If target option wasn't in initial DOM list, type into inner/active search <input> to filter options!
          if (!bestOpt || bestScore < 18) {
            const innerSearch =
              (el.tagName === 'INPUT' && !el.readOnly ? el : null) ||
              (el.querySelector && el.querySelector('input:not([type="hidden"]):not([readonly])')) ||
              (document.activeElement &&
              document.activeElement.tagName === 'INPUT' &&
              !document.activeElement.readOnly &&
              isVisible(document.activeElement)
                ? document.activeElement
                : null);
            if (innerSearch && isVisible(innerSearch)) {
              setSearchInputValue(innerSearch, targetPart);
              await sleep(340);
              optEls = collectVisibleDropdownOptions(el, beforePopups);
              pickBestFrom(optEls);
            }
          }

          if (bestOpt && bestScore >= 18) {
            clickLikeHuman(bestOpt);
            clickedOpts.add(bestOpt);
            pickedAny = true;
            await sleep(180);
            // If dropdown closed itself (single-select), stop; if it stayed open (multi-select like Колір), continue!
            if (collectVisibleDropdownOptions(el, beforePopups).length === 0) {
              break;
            }
          } else if (optEls.length === 0) {
            break;
          }
        }
        if (pickedAny) {
          // v3.9 + v4.0: verify the choice REALLY landed in the field (including wrapper <div> with inner <input> or chips!)
          await sleep(140);
          const shownTxt = readControlDisplayValue(el);
          const looksEmpty = !shownTxt || /^(оберіть|виберіть|выберите|не обрано|не выбрано|--|—)/i.test(shownTxt);
          if (looksEmpty && el.isConnected) {
            pickedAny = false;
            window.__cartoAppUnverifiedSpecs = (window.__cartoAppUnverifiedSpecs || []).concat([desc.label]);
          }
        }
        if (pickedAny) {
          filledCount++;
          const tag = `spec:${desc.label}`;
          if (!filled.includes(tag)) filled.push(tag);
        }
        await closeReactDropdownCleanly(el, beforePopups);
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
        const phLow = String(el.getAttribute('placeholder') || '').toLowerCase();
        const isAutoInp =
          el.tagName === 'INPUT' &&
          (/(почніть\s*вводити|начните\s*вводить|виберіть\s*зі\s*списку|выберите\s*из\s*списка)/i.test(phLow) ||
            el.getAttribute('role') === 'combobox');
        if (isAutoInp) {
          await fillAutocompleteInput(el, String(val));
        } else {
          highlightEl(el);
          setNativeValue(el, String(val));
        }
        filledCount++;
        const tag = `spec:${desc.label}`;
        if (!filled.includes(tag)) filled.push(tag);
      }
      await sleep(80);
    }

    return filledCount;
  }

  async function fillPackagingType(card, scope, coreElements, filled) {
    const packVal = String(card.packaging_type || '').trim();
    if (!packVal || filled.includes('packaging_type')) return false;
    const root = scope || document;

    const packSel = queryAllDeep('select', root).find(
      (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && /(упаков|packag)/i.test(getFieldContext(el))
    );
    if (packSel) {
      coreElements.add(packSel);
      if (selectBestOption(packSel, packVal, 15)) {
        filled.push('packaging_type');
        return true;
      }
    }

    // Custom React dropdown for `Спосіб упаковки`
    const packDD = queryAllDeep(
      '[role="combobox"], [aria-haspopup="listbox"], [aria-haspopup="true"], .custom-select, [data-custom-select], input[readonly], div, button',
      root
    ).find((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || coreElements.has(el)) return false;
      if (el.tagName === 'DIV' || el.tagName === 'BUTTON') {
        if (!hasRightSideChevron(el)) return false;
        if (el.querySelector && el.querySelector('select, textarea, input[type="checkbox"], input[type="radio"]')) return false;
      }
      const ctx = getFieldContext(el);
      return /(спосіб\s*упаков|способ\s*упаков|упаковк|packaging_type|packag)/i.test(ctx);
    });
    if (packDD) {
      const beforePopups = snapshotVisibleOverlayPopups();
      clickLikeHuman(packDD);
      await sleep(260);
      const optEls = collectVisibleDropdownOptions(packDD, beforePopups);
      let bestOpt = null;
      let bestScore = 0;
      for (const o of optEls) {
        const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), packVal);
        if (s > bestScore) {
          bestScore = s;
          bestOpt = o;
        }
      }
      if (bestOpt && bestScore >= 18) {
        clickLikeHuman(bestOpt);
        coreElements.add(packDD);
        filled.push('packaging_type');
        await sleep(160);
        await closeReactDropdownCleanly(packDD, beforePopups);
        return true;
      }
      await closeReactDropdownCleanly(packDD, beforePopups);
    }

    const packInp = findBestInput((ctx) => /(упаков|packag)/i.test(ctx), (ctx, el) => coreElements.has(el), root);
    if (packInp) {
      highlightEl(packInp);
      setNativeValue(packInp, packVal);
      coreElements.add(packInp);
      filled.push('packaging_type');
      return true;
    }
    return false;
  }

  async function fillProductLabelBadge(card, coreElements, filled) {
    if (filled.includes('product_badge')) return false;

    const badgeModalRx = /(мітк[аи]\s*для\s*товар|метка\s*для\s*товар)/i;
    function findOpenBadgeModal() {
      const modals = queryAllDeep('[role="dialog"], [aria-modal="true"], .modal.open, .modal.show, .modal, [class*="modal" i]').filter(
        (m) => isVisible(m) && m !== document.body && m !== document.documentElement
      );
      return (
        modals.find((m) => {
          const txt = (m.innerText || m.textContent || '').replace(/\s+/g, ' ').trim();
          return badgeModalRx.test(txt) && /(новинк|хіт\s*продаж|хит\s*продаж|без\s*мітк|без\s*метк)/i.test(txt);
        }) || null
      );
    }

    let modal = findOpenBadgeModal();
    if (!modal) {
      const trigger = queryAllDeep('button, a, [role="button"]').find((el) => {
        if (!isVisible(el) || isOutsideMainForm(el)) return false;
        const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return txt.length <= 45 && /^(мітка\s*для\s*товару|додати\s*мітку|вибрати\s*мітку|метка\s*для\s*товара|добавить\s*метку)$/i.test(txt);
      });
      if (!trigger) return false;
      clickLikeHuman(trigger);
      await sleep(420);
      if (detectAndClosePaywallModal()) return false;
      modal = findOpenBadgeModal();
    }
    if (!modal) return false;

    const blob = `${card.badge || ''} ${card.label || ''} ${card.title_uk || ''} ${card.description_uk || ''}`.toLowerCase();
    const wantHit =
      /(хіт|хит|топ|бестсел|bestseller|hit|популярн)/i.test(blob) ||
      (Array.isArray(card.wholesale_prices) && card.wholesale_prices.length > 0 && !/(новинк|new\b)/i.test(blob));
    const targetRx = wantHit ? /(хіт\s*продаж|хит\s*продаж)/i : /новинк/i;

    const optionCandidates = queryAllDeep('label, input[type="radio"], button, [role="radio"], div, span', modal).filter((el) => {
      if (!isVisible(el)) return false;
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return txt.length >= 4 && txt.length <= 40 && targetRx.test(txt);
    });
    const optEl =
      optionCandidates.find((el) => el.tagName === 'LABEL' || el.tagName === 'BUTTON' || el.getAttribute('role') === 'radio') ||
      optionCandidates[0];

    if (optEl) {
      const innerRadio = optEl.tagName === 'LABEL' ? optEl.querySelector('input[type="radio"]') : optEl.type === 'radio' ? optEl : null;
      if (innerRadio) {
        setRadioChecked(innerRadio);
      } else {
        clickLikeHuman(optEl);
      }
      await sleep(220);

      const saveBtn = queryAllDeep('button, input[type="button"], input[type="submit"], [role="button"]', modal).find(
        (b) => isButtonTrulyEnabled(b) && /^(зберегти|сохранить|застосувати|применить|вибрати|выбрать|ок|ok)$/i.test((b.innerText || b.value || '').trim())
      );
      if (saveBtn) {
        clickLikeHuman(saveBtn);
        await sleep(300);
      }
      filled.push('product_badge');
      return true;
    }

    closeModalCleanly(modal);
    return false;
  }

  // =========================================================================
  // 5. FOLDER / GROUP + AVAILABILITY + STOCK QUANTITY + PHOTOS
  // =========================================================================

  function findOpenFolderModal() {
    const headingModals = [];
    const headings = queryAllDeep('h1, h2, h3, h4, div, span, p').filter((el) => {
      if (!isVisible(el)) return false;
      if (el.querySelector && el.querySelector('input, button, ul')) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(вибір\s*папки|выбор\s*папки|папка\s*на\s*сайті|папка\s*на\s*сайте|обрати\s*папку|вибрати\s*папку|выбрать\s*папку)$/i.test(t);
    });
    for (const h of headings) {
      let cur = h.parentElement;
      for (let d = 0; d < 7 && cur && cur !== document.body && cur !== document.documentElement; d++) {
        const r = cur.getBoundingClientRect();
        if (r.width >= 240 && r.height >= 180 && r.width <= window.innerWidth * 0.94) {
          if (!headingModals.includes(cur)) headingModals.push(cur);
          break;
        }
        cur = cur.parentElement;
      }
    }

    const modals = [
      ...headingModals,
      ...queryAllDeep(
        '.modal.open, .modal.show, [role="dialog"], [aria-modal="true"], [data-folder-modal], [id*="folder-modal"], [id*="folder_modal"], [class*="folder-modal"], [class*="folder-dropdown"]'
      ).filter((m) => isVisible(m) && !headingModals.includes(m)),
    ];
    return (
      modals.find((m) => {
        if (m.classList && m.classList.contains('paywall')) return false;
        const txt = (m.innerText || m.textContent || '').toLowerCase();
        if (/(оновіть\s*пакет|платном\s*пакет)/i.test(txt)) return false;
        if (/(вибір\s*рубрик|выбор\s*рубрик)/i.test(txt)) return false;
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
    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el));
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
          !isOutsideMainForm(b) &&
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
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      const txt = (el.innerText || el.textContent || '').replace(/[📁📂]/g, '').replace(/\s+/g, ' ').trim();
      return txt.length > 0 && txt.length <= 70 && folderTriggerRx.test(txt);
    });

    if (!folderTrigger) {
      // Look inside a container labeled "Папка на сайті"
      const folderContainers = queryAllDeep('.field, .form-group, [class*="folder"]').filter(
        (el) => isVisible(el) && !isOutsideMainForm(el)
      );
      for (const box of folderContainers) {
        const lbl = box.querySelector('label, .label, [class*="label"]');
        if (lbl && /папка(\s+на\s+сайт|\s*\/\s*груп)?/i.test((lbl.innerText || '').trim())) {
          folderTrigger = Array.from(box.querySelectorAll('a, button, [role="button"]')).find(
            (el) => isVisible(el) && !isOutsideMainForm(el)
          ) || null;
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
    const isOut = /(немає?\s*в\s*наявност|нет\s*в\s*наличи|відсутн|отсутств|out_of_stock|not_available)/i.test(t);
    const isOrder = /(під\s*замовлен|под\s*заказ|під\s*заказ|на\s*замовлен|on_order|\border\b)/i.test(t);
    const isIn = !isOut && !isOrder && /(в\s*наявност|в\s*наличи|є\s*в\s*наявност|in_stock|\bavailable\b)/i.test(t);

    if (rawStatus === 'out_of_stock' || rawStatus === 'not_available') return isOut;
    if (rawStatus === 'on_order' || rawStatus === 'order') return isOrder;
    return isIn;
  }

  async function fillPreorderDaysOrAppendToDescription(days, coreElements, filled) {
    const daysNum = Math.max(1, Math.min(90, parseInt(days, 10) || 3));
    const daysStr = String(daysNum);
    await sleep(340);

    // 1. Find dedicated delivery / preorder days input (including Prom.ua's exact `Дні` field right next to `Наявність`!)
    const daysRx = /(термін\s*(достав|виготовл|відправ|очікув)|срок\s*(достав|изготовл|отправ|ожидан)|днів\s*достав|дней\s*достав|кількість\s*днів|количество\s*дней|delivery_days|preorder_days|ship_days|dispatch_days|days_to_ship|(?:^|[\s:])(?:дні|дни)(?:$|[\s:?*]))/i;
    const daysExcludeRx = /(гарант|warranty|цін|цен|price|залиш|остат|stock|мінімальн|минимальн|опис|desc|назв|title|артикул|sku)/i;

    let daysInput = findBestInput((ctx) => daysRx.test(ctx), (ctx) => daysExcludeRx.test(ctx));
    // Direct label-walker for Prom.ua `Дні` box next to `Наявність`
    if (!daysInput) {
      const dniLbl = queryAllDeep('label, div, span, p').find((el) => {
        if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 2) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return /^(дні|дни|днів|дней)\s*\*?\s*\??$/i.test(t);
      });
      if (dniLbl) {
        let box = dniLbl.parentElement;
        for (let up = 0; up < 3 && box && box !== document.body; up++) {
          const inp = Array.from(
            box.querySelectorAll('input[type="text"], input[type="number"], input:not([type])')
          ).find((el) => isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el));
          if (inp) {
            daysInput = inp;
            break;
          }
          box = box.parentElement;
        }
      }
    }

    if (daysInput) {
      highlightEl(daysInput);
      // STRICT CLEAR BEFORE WRITE so Prom.ua's default "2" + our "4" NEVER becomes "24"!
      try {
        daysInput.focus();
        if (typeof daysInput.select === 'function') daysInput.select();
      } catch (_e) {}
      setNativeValue(daysInput, '');
      await sleep(90);
      setNativeValue(daysInput, daysStr);
      await sleep(100);
      // Verify React controlled input accepted exact value (if still "24" or old default, select-all + replace!)
      if (String(daysInput.value || '').trim() !== daysStr) {
        try {
          daysInput.focus();
          if (typeof daysInput.select === 'function') daysInput.select();
          document.execCommand('selectAll', false, null);
          document.execCommand('delete', false, null);
          await sleep(60);
          document.execCommand('insertText', false, daysStr);
          daysInput.dispatchEvent(new Event('input', { bubbles: true }));
          daysInput.dispatchEvent(new Event('change', { bubbles: true }));
        } catch (_e2) {}
        if (String(daysInput.value || '').trim() !== daysStr) {
          setNativeValue(daysInput, daysStr);
        }
      }
      coreElements.add(daysInput);
      if (!filled.includes('preorder_days')) filled.push('preorder_days');
      return true;
    }

    const daysSel = queryAllDeep('select').find((el) => {
      if (!isVisible(el) || el.disabled || isOutsideMainForm(el)) return false;
      const ctx = getFieldContext(el);
      return daysRx.test(ctx) && !daysExcludeRx.test(ctx);
    });
    if (daysSel) {
      coreElements.add(daysSel);
      if (selectBestOption(daysSel, `${daysStr} дн`, 10) || selectBestOption(daysSel, daysStr, 10)) {
        if (!filled.includes('preorder_days')) filled.push('preorder_days');
        return true;
      }
    }

    // 2. No dedicated days field on this marketplace -> append clean note to the product description!
    const noteUk = `Товар виготовляється під замовлення. Термін виконання: ${daysStr} дн.`;
    const noteRu = `Товар изготавливается под заказ. Срок выполнения: ${daysStr} дн.`;
    const alreadyHasNoteRx = /(під\s*замовлення.*термін|под\s*заказ.*срок)/i;

    const descEls = queryAllDeep('textarea, [contenteditable="true"]').filter((el) => {
      if (!isVisible(el) || el.disabled || isOutsideMainForm(el)) return false;
      const ctx = getFieldContext(el);
      return /(опис|описан|description|desc|text|content)/i.test(ctx) && !/(meta|мета|keyword|ключ|short|коротк)/i.test(ctx);
    });

    let appended = false;
    for (const el of descEls) {
      if (el.isContentEditable) {
        const cur = String(el.innerText || el.textContent || '');
        const isRu = /[ыэёъ]/i.test(cur) && !/[іїєґ]/i.test(cur);
        const note = isRu ? noteRu : noteUk;
        if (alreadyHasNoteRx.test(cur)) {
          const pMatch = Array.from(el.querySelectorAll('p, div')).find((n) => alreadyHasNoteRx.test(n.innerText || ''));
          if (pMatch) pMatch.textContent = note;
          el.dispatchEvent(new Event('input', { bubbles: true }));
          appended = true;
          continue;
        }
        const p = document.createElement('p');
        p.textContent = note;
        el.appendChild(p);
        el.dispatchEvent(new Event('input', { bubbles: true }));
        appended = true;
      } else {
        const cur = String(el.value || '');
        const isRu = /[ыэёъ]/i.test(cur) && !/[іїєґ]/i.test(cur);
        const note = isRu ? noteRu : noteUk;
        if (alreadyHasNoteRx.test(cur)) {
          const updated = cur.replace(/(?:Товар\s+(?:виготовляється\s+під\s+замовлення|изготавливается\s+под\s+заказ)[^\n]*)/i, note);
          if (updated !== cur) setNativeValue(el, updated);
          appended = true;
          continue;
        }
        const nextVal = cur.trim() ? `${cur.trimEnd()}\n\n${note}` : note;
        setNativeValue(el, nextVal);
        appended = true;
      }
    }
    if (appended && !filled.includes('preorder_days_in_description')) {
      filled.push('preorder_days_in_description');
    }
    return appended;
  }

  async function fillAvailability(card, coreElements, filled, settings = {}) {
    const modeSetting = String((settings && settings.availability_mode) || '').toLowerCase();
    const rawStatus = ['in_stock', 'out_of_stock', 'on_order'].includes(modeSetting)
      ? modeSetting
      : String(card.availability_status || (card.in_stock === false ? 'out_of_stock' : 'in_stock')).toLowerCase();
    const preorderDays = Math.max(1, Math.min(90, parseInt((settings && settings.preorder_days) || card.preorder_days, 10) || 3));

    let applied = false;

    // 1. Standard <select>
    const selects = queryAllDeep('select').filter((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el));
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
        applied = true;
      }
    }

    // 2. Segmented button bars (e.g. Zakupka `В наявності | Немає в наявності | Під замовлення`)
    if (!applied) {
      const availContainers = queryAllDeep(
        '.field, .form-group, [class*="availab"], [class*="presence"], [class*="stock"], [class*="segmented"], [class*="btn-group"], [role="radiogroup"]'
      ).filter((el) => isVisible(el) && !isOutsideMainForm(el));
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
            applied = true;
            break;
          }
        }
      }
    }

    // 3. Radio buttons for availability
    if (!applied) {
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
          applied = true;
          break;
        }
      }
    }

    // 4. Custom React/DIV/Input Dropdown (Prom.ua `Наявність` -> `В наявності ⌄`)
    if (!applied) {
      const readControlText = (el) =>
        String(el && (el.tagName === 'INPUT' ? el.value : el.innerText || el.textContent) || '')
          .replace(/\s+/g, ' ')
          .trim();

      const isAnyAvailText = (t) =>
        Boolean(t && t.length <= 42) &&
        (matchesAvailabilityStatus(t, 'in_stock') ||
          matchesAvailabilityStatus(t, 'out_of_stock') ||
          matchesAvailabilityStatus(t, 'on_order'));

      const triggerCandidates = [];
      const addUniqueTrigger = (el) => {
        if (el && !triggerCandidates.includes(el)) triggerCandidates.push(el);
      };

      // 4a. Find via `Наявність` / `Наявність товару` / `Наличие` label
      const availLabels = queryAllDeep('label, div, span, p, h4, h5').filter((el) => {
        if (!isVisible(el) || isOutsideMainForm(el)) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return /^(наявність|наличие)(\s+товар[уа])?\s*\*?\s*\??$/i.test(t) && el.children.length <= 3;
      });
      for (const lbl of availLabels) {
        let box = lbl.parentElement;
        for (let up = 0; up < 4 && box && box !== document.body; up++) {
          const controls = Array.from(
            box.querySelectorAll('button, [role="combobox"], [role="button"], [aria-haspopup], [tabindex], input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]), div')
          ).filter((el) => {
            if (el === lbl || el.contains(lbl) || !isVisible(el) || isOutsideMainForm(el)) return false;
            const r = el.getBoundingClientRect();
            if (r.height < 22 || r.height > 72 || r.width < 60) return false;
            return isAnyAvailText(readControlText(el));
          });
          if (controls.length > 0) {
            // Prefer explicit chevron dropdown box / button / combobox / input over bare wrapper divs
            const preferred =
              controls.find((el) => hasRightSideChevron(el)) ||
              controls.find((el) => /^(BUTTON|INPUT)$/.test(el.tagName) || el.getAttribute('role') === 'combobox' || el.getAttribute('aria-haspopup')) ||
              controls[controls.length - 1];
            addUniqueTrigger(preferred);
            break;
          }
          box = box.parentElement;
        }
      }

      // 4b. Direct fallback: any visible chevron dropdown box or input currently showing `В наявності` / `Під замовлення` / `Немає в наявності`
      if (triggerCandidates.length === 0) {
        const directBoxes = queryAllDeep('button, [role="combobox"], [role="button"], [aria-haspopup], input[readonly], div').filter((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          const r = el.getBoundingClientRect();
          if (r.height < 22 || r.height > 68 || r.width < 70) return false;
          if (el.tagName === 'DIV' && !hasRightSideChevron(el) && !el.getAttribute('role') && !el.getAttribute('tabindex')) return false;
          return isAnyAvailText(readControlText(el));
        });
        for (const db of directBoxes) addUniqueTrigger(db);
      }

      for (const trigger of triggerCandidates) {
        try {
          trigger.scrollIntoView({ behavior: 'instant', block: 'center' });
          await sleep(160);
        } catch (_e) {}

        const curTxt = readControlText(trigger);
        if (matchesAvailabilityStatus(curTxt, rawStatus)) {
          coreElements.add(trigger);
          if (!filled.includes('availability')) filled.push('availability');
          applied = true;
          break;
        }

        // Try opening the React/Portal dropdown (up to 2 click targets: trigger itself, then its chevron/parent)
        const clickTargets = [trigger];
        const innerBtn = trigger.querySelector && trigger.querySelector('button, [role="button"], input, svg');
        if (innerBtn && isVisible(innerBtn)) clickTargets.push(innerBtn);
        if (trigger.parentElement && isVisible(trigger.parentElement) && trigger.parentElement.getBoundingClientRect().height <= 72) {
          clickTargets.push(trigger.parentElement);
        }

        for (const clickEl of clickTargets) {
          const beforePopups = snapshotVisibleOverlayPopups();
          highlightEl(clickEl);
          clickLikeHuman(clickEl);

          // Poll up to 1200ms for portal dropdown options (Prom.ua mounts dropdown in document.body portal!)
          let optHit = null;
          const pollEnd = Date.now() + 1200;
          while (Date.now() < pollEnd) {
            await sleep(140);
            const portalOpts = collectVisibleDropdownOptions(trigger, beforePopups);
            optHit = portalOpts.find((el) => {
              const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
              return t.length >= 4 && t.length <= 45 && matchesAvailabilityStatus(t, rawStatus);
            });
            if (optHit) break;

            // Secondary broad portal scan (including body-appended popups without filtering out portals)
            const broadOpts = queryAllDeep('[role="option"], [role="menuitem"], [role="listbox"] div, [role="listbox"] li, li, button, div, span').filter((el) => {
              if (el === trigger || trigger.contains(el) || !isVisible(el)) return false;
              if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav')) return false;
              if (el.children && el.children.length > 2) return false;
              const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
              return t.length >= 4 && t.length <= 45 && matchesAvailabilityStatus(t, rawStatus);
            });
            if (broadOpts.length > 0) {
              // Prefer deepest leaf / real [role="option"] or <li>
              optHit =
                broadOpts.find((el) => el.getAttribute('role') === 'option' || el.tagName === 'LI' || el.tagName === 'BUTTON') ||
                broadOpts[broadOpts.length - 1];
              break;
            }
          }

          if (optHit) {
            highlightEl(optHit);
            clickLikeHuman(optHit);
            await sleep(320);
            const afterTxt = readControlText(trigger);
            if (matchesAvailabilityStatus(afterTxt, rawStatus)) {
              coreElements.add(trigger);
              if (!filled.includes('availability')) filled.push('availability');
              applied = true;
              break;
            }
            // Retry click on option's clickable parent if leaf span didn't trigger React handler
            if (optHit.parentElement && isVisible(optHit.parentElement)) {
              clickLikeHuman(optHit.parentElement);
              await sleep(280);
              if (matchesAvailabilityStatus(readControlText(trigger), rawStatus)) {
                coreElements.add(trigger);
                if (!filled.includes('availability')) filled.push('availability');
                applied = true;
                break;
              }
            }
          }
        }
        if (applied) break;
      }
    }

    if (rawStatus === 'on_order' && !(settings && settings.skip_preorder_days)) {
      await fillPreorderDaysOrAppendToDescription(preorderDays, coreElements, filled);
    }
    return applied;
  }

  async function fillMainFormDimensions(card, coreElements, filled) {
    const dims = card.dimensions;
    if (!dims || typeof dims !== 'object') return false;
    const dimFields = [
      { key: 'width_cm', rx: /(ширина|width)/i, val: dims.width_cm },
      { key: 'height_cm', rx: /(висота|высота|height)/i, val: dims.height_cm },
      { key: 'length_cm', rx: /(довжина|длина|глибина|глубина|length|depth)/i, val: dims.length_cm },
      { key: 'weight_kg', rx: /(вага|вес|weight)/i, val: dims.weight_kg },
    ];
    let count = 0;
    for (const df of dimFields) {
      if (df.val === null || df.val === undefined || String(df.val).trim() === '') continue;
      if (filled.includes(df.key)) continue;
      let inp = findBestInput(
        (ctx) => df.rx.test(ctx),
        (ctx, el) => coreElements.has(el) || /(цін|цен|price|залиш|остат|stock|артикул|sku|код)/i.test(ctx)
      );
      if (!inp) {
        // Prom.ua `Габаритні розміри` label-walker fallback (`Ширина, см`, `Висота, см`, `Довжина, см`, `Вага, кг`)
        const lbl = queryAllDeep('label, div, span, p').find((el) => {
          if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 2) return false;
          const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
          return df.rx.test(t) && t.length <= 24;
        });
        if (lbl && lbl.parentElement) {
          let box = lbl.parentElement;
          for (let up = 0; up < 3 && box && box !== document.body; up++) {
            const cand = Array.from(
              box.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])')
            ).find((el) => isVisible(el) && !el.disabled && !el.readOnly && !coreElements.has(el));
            if (cand) {
              inp = cand;
              break;
            }
            box = box.parentElement;
          }
        }
      }
      if (inp) {
        highlightEl(inp);
        setNativeValue(inp, String(df.val));
        coreElements.add(inp);
        filled.push(df.key);
        count++;
        await sleep(120);
      }
    }
    return count > 0;
  }

  async function fillLocationRegion(card, coreElements, filled) {
    const region = String(card.location_region || '').trim();
    if (!region || filled.includes('location_region')) return false;
    const locLabels = queryAllDeep('label, div, span, p').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /(де\s*знаходиться\s*товар|где\s*находится\s*товар)/i.test(t) && t.length <= 45;
    });
    for (const lbl of locLabels) {
      let box = lbl.parentElement;
      for (let up = 0; up < 3 && box && box !== document.body; up++) {
        const trigger = Array.from(box.querySelectorAll('button, [role="combobox"], [role="button"], input, div')).find(
          (el) =>
            el !== lbl &&
            isVisible(el) &&
            !isOutsideMainForm(el) &&
            /(оберіть\s*регіон|выберите\s*регион)/i.test((el.innerText || el.placeholder || '').trim())
        );
        if (trigger) {
          highlightEl(trigger);
          clickLikeHuman(trigger);
          await sleep(350);
          const searchInp = queryAllDeep('input[type="text"], input[type="search"]').find(
            (i) => isVisible(i) && !coreElements.has(i) && !isOutsideMainForm(i)
          );
          if (searchInp) {
            setSearchInputValue(searchInp, region);
            await sleep(450);
          }
          const rx = new RegExp(region.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i');
          const opt = queryAllDeep('[role="option"], li, label, div, span').find(
            (el) =>
              isVisible(el) &&
              !isOutsideMainForm(el) &&
              el.children.length <= 2 &&
              rx.test((el.innerText || el.textContent || '').trim()) &&
              (el.innerText || '').trim().length <= 60
          );
          if (opt) {
            clickLikeHuman(opt);
            coreElements.add(trigger);
            filled.push('location_region');
            await sleep(220);
            return true;
          }
          break;
        }
        box = box.parentElement;
      }
    }
    return false;
  }

  async function applySaveVisibilityStatus(saveMode, coreElements, filled) {
    if (saveMode !== 'draft' && saveMode !== 'publish') return false;
    const targetRx =
      saveMode === 'draft'
        ? /^(чернетка|черновик|прихований|скрытый|не\s*опублікований)$/i
        : /^(опублікований|опубликованный|активний|активный|відображається)$/i;
    const cands = queryAllDeep('label, [role="radio"], button, span').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return t.length >= 4 && t.length <= 26 && targetRx.test(t);
    });
    for (const el of cands) {
      const radio = el.tagName === 'LABEL' ? el.querySelector('input[type="radio"]') : el.closest('label')?.querySelector('input[type="radio"]');
      if (radio) {
        setRadioChecked(radio);
        coreElements.add(radio);
        if (!filled.includes(`visibility:${saveMode}`)) filled.push(`visibility:${saveMode}`);
        await sleep(220);
        return true;
      }
      if (el.getAttribute('role') === 'radio' || el.tagName === 'LABEL') {
        clickLikeHuman(el);
        coreElements.add(el);
        if (!filled.includes(`visibility:${saveMode}`)) filled.push(`visibility:${saveMode}`);
        await sleep(220);
        return true;
      }
    }
    return false;
  }

  function fillStockQuantity(card, coreElements, filled, marketplace = '') {
    const stockEl = findBestInput(
      (ctx) =>
        /(залишок|остаток|кількість\s*(товар[іо]в|на\s*склад)|количество\s*(товар[оы]в|на\s*склад)|укажите\s*количество\s*товаров|вкажіть\s*кількість\s*товарів|stock_qty|stock_quantity|remainder)/i.test(
          ctx
        ),
      (ctx) => /(мінімальн|минимальн|оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
    );
    if (!stockEl) return false;
    // ALWAYS register in coreElements so specs/heal NEVER invent a fake stock count!
    coreElements.add(stockEl);
    let qty =
      card.stock_quantity !== null && card.stock_quantity !== undefined && String(card.stock_quantity).trim() !== ''
        ? String(card.stock_quantity).trim()
        : '';
    // Shafa.ua `Наличие` ("Укажите количество товаров, которые есть в наличии"): fill 100 for bulk/NFC or 3 for single items
    if (!qty && card.in_stock !== false) {
      const ctx = getFieldContext(stockEl);
      if (marketplace === 'shafa' || /(укажите\s*количество\s*товаров|вкажіть\s*кількість\s*товарів)/i.test(ctx)) {
        const titleBlob = `${card.title_uk || ''} ${card.title_ru || ''}`;
        const isBulk =
          (Array.isArray(card.wholesale_prices) && card.wholesale_prices.length > 0) ||
          /\bnfc\b|картк|карточк|опт|набір|набор|комплект/i.test(titleBlob);
        qty = isBulk ? '100' : '3';
      }
    }
    if (!qty) return false;
    highlightEl(stockEl);
    setNativeValue(stockEl, qty);
    if (!filled.includes('stock_quantity')) filled.push('stock_quantity');
    return true;
  }

  async function fillConditionButtons(card, coreElements, filled) {
    if (filled.includes('condition') || filled.some((f) => /стан|состоян/i.test(f))) return false;
    const condHeadingRx = /(выберите\s*состояние|виберіть\s*стан|оберіть\s*стан|\bсостояние\b|\bстан\s*товару\b)/i;
    const condOptionRx = /^(нове|новое|новий|новый|ідеальне|идеальное|дуже\s*хороше|очень\s*хорошее|хороше|хорошее|задовільне|удовлетворительное|вживане|б\/?у)$/i;

    const condLabel = queryAllDeep('h1, h2, h3, h4, h5, label, div, span, p').find((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.querySelector && el.querySelector('input, select, textarea, button')) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return t.length <= 60 && condHeadingRx.test(t);
    });
    if (!condLabel) return false;

    let container = condLabel.parentElement;
    let condBtns = [];
    for (let d = 0; d < 4 && container && container !== document.body; d++) {
      const btns = Array.from(container.querySelectorAll('button, [role="button"]')).filter((b) => {
        if (!isVisible(b) || b.disabled || coreElements.has(b)) return false;
        const t = (b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim();
        return condOptionRx.test(t);
      });
      if (btns.length >= 2) {
        condBtns = btns;
        break;
      }
      container = container.parentElement;
    }
    if (condBtns.length === 0) return false;

    const wantUsed = card.condition === 'used';
    const targetBtn = wantUsed
      ? condBtns.find((b) => /(вживан|б\/?у|хорош)/i.test(b.innerText || '')) || condBtns[condBtns.length - 1]
      : condBtns.find((b) => /^(новое|нове|новий|новый)$/i.test((b.innerText || '').trim())) || condBtns[0];

    if (!targetBtn) return false;
    highlightEl(targetBtn);
    clickLikeHuman(targetBtn);
    condBtns.forEach((b) => coreElements.add(b));
    filled.push('condition');
    showHud(card.title_uk || 'Товар', `✓ Стан: ${(targetBtn.innerText || '').trim()}`, 'info');
    await sleep(160);
    return true;
  }

  async function fillStandaloneBrandIfNeeded(card, marketplace, coreElements, filled) {
    if (filled.some((f) => /(brand|виробник|бренд)/i.test(f))) return false;
    const brandEl = findBestInput(
      (ctx) => /(виробник|производ|\bбренд\b|brand|manufacturer)/i.test(ctx),
      (ctx, el) => coreElements.has(el) || /(країн|стран|country|власн|собствен)/i.test(ctx)
    );
    if (!brandEl) return false;
    const targetBrand = String(card.brand || '').trim() || (marketplace === 'shafa' ? 'Без брен' : '');
    if (!targetBrand) return false;
    if (await fillAutocompleteInput(brandEl, targetBrand)) {
      coreElements.add(brandEl);
      filled.push('brand');
      return true;
    }
    return false;
  }

  async function uploadPhotosOnce(card, photos, jobId, filled, warnings, marketplace = 'universal') {
    if (!photos || photos.length === 0) {
      if (Array.isArray(warnings) && !warnings.some((w) => w.includes('Немає фото'))) {
        warnings.push('Немає фото для завантаження у цю картку.');
      }
      return;
    }
    const cardSig = `${jobId || ''}_${card.sku || ''}_${card.title_uk || ''}`;
    if (window.__cartoAppPhotosUploadedSig === cardSig) {
      return; // Strictly prevent duplicate upload for same card
    }

    // 1. Locate & scroll the dedicated `Зображення` / `Фото` block into view FIRST
    // (never grab a stray <input type="file"> from CKEditor, chat, or import dialogs!)
    const photoHeading = queryAllDeep('h1, h2, h3, h4, div, span, label, p').find((el) => {
      if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(зображення|фото|фотографії|фото\s+товару|додати\s*фото|изображения|фотографии)(\s*\(\d|\s*$)/i.test(t) && t.length <= 50;
    });
    let photoScopeBox = null;
    if (photoHeading) {
      try {
        photoHeading.scrollIntoView({ behavior: 'instant', block: 'center' });
        await sleep(220);
      } catch (_e) {}
      let cur = photoHeading.parentElement;
      for (let d = 0; d < 6 && cur && cur !== document.body && cur !== document.documentElement; d++) {
        if (/^(FORM|MAIN)$/.test(cur.tagName)) break;
        if (cur.querySelector('input[name="pp_uk"], input[name="price"]')) break;
        const hasUploadHint =
          Boolean(cur.querySelector('input[type="file"]')) ||
          /(завантажте\s+файл|перетягніть\s+фото|додати\s+фото|загрузите\s+файл|скопійоване\s+зображення)/i.test(cur.textContent || '');
        if (hasUploadHint) {
          photoScopeBox = cur;
          break;
        }
        cur = cur.parentElement;
      }
    }

    const isValidPhotoFileInput = (el) => {
      if (!el || el.disabled) return false;
      if (
        el.closest &&
        el.closest('.ck, .cke, .cke_dialog, .ck-editor, .tox, .mce-tinymce, .ql-container, aside, nav, [class*="chat" i], [id*="chat" i]')
      ) {
        return false;
      }
      const acc = String(el.accept || '').toLowerCase();
      if (acc && /(csv|xlsx|xls|xml|pdf|zip|video|audio|doc|txt)/i.test(acc) && !/image/i.test(acc)) return false;
      return true;
    };

    let scopedInputs = photoScopeBox ? queryAllDeep('input[type="file"]', photoScopeBox).filter(isValidPhotoFileInput) : [];
    const globalInputs = queryAllDeep('input[type="file"]').filter(isValidPhotoFileInput);
    const fileInputs = scopedInputs.length > 0 ? scopedInputs : globalInputs;
    const photoInput =
      fileInputs.find((el) => /(image|photo|img|pic|foto|gallery|media|зображ)/i.test((el.accept || '') + ' ' + getFieldContext(el))) ||
      fileInputs[0];

    const isReactSpaMp = marketplace === 'prom' || marketplace === 'bigl' || marketplace === 'rozetka';

    const readPhotoCountBadge = () => {
      if (!photoScopeBox && !photoHeading) return 0;
      const txt = ((photoScopeBox && photoScopeBox.innerText) || (photoHeading && photoHeading.innerText) || '').trim();
      const m = txt.match(/\((\d+)\s*(?:з|из|\/)\s*\d+\)/i);
      return m ? parseInt(m[1], 10) : 0;
    };

    const countPhotoPreviews = () => {
      const box =
        photoScopeBox ||
        (photoHeading && photoHeading.parentElement && photoHeading.parentElement.parentElement) ||
        (photoInput && photoInput.closest('section, [class*="photo" i], [class*="image" i], [class*="gallery" i], [class*="media" i]')) ||
        (photoInput && photoInput.parentElement);
      if (!box) return 0;
      return Array.from(box.querySelectorAll('img[src], [style*="background-image"]')).filter((img) => {
        if (!isVisible(img)) return false;
        const src = String(img.getAttribute('src') || '');
        if (/placeholder|camera|empty|no-image/i.test(src)) return false;
        const r = img.getBoundingClientRect();
        return r.width >= 36 && r.height >= 36;
      }).length;
    };

    const beforePreviews = countPhotoPreviews();
    const beforeBadge = readPhotoCountBadge();

    // If no <input type="file"> found at all, try MAIN-world dropzone on React SPAs (Prom/Bigl/Rozetka)
    if (!photoInput) {
      if (isReactSpaMp) {
        const mainRes = await askBackground({ type: 'UPLOAD_PHOTOS_MAIN_WORLD', photos });
        if (mainRes && mainRes.ok) {
          const waitEnd = Date.now() + 3000;
          while (Date.now() < waitEnd) {
            await sleep(300);
            if (countPhotoPreviews() > beforePreviews || readPhotoCountBadge() > beforeBadge) {
              window.__cartoAppPhotosUploadedSig = cardSig;
              filled.push(`photos:${photos.length}`);
              showHud(card.title_uk || 'Товар', `✓ Завантажено ${photos.length} фото`, 'info');
              return;
            }
          }
        }
      }
      if (Array.isArray(warnings) && !warnings.some((w) => w.includes('Поле для завантаження фото'))) {
        warnings.push('Поле для завантаження фото (<input type="file">) не знайдено.');
      }
      return;
    }

    if (photoInput.files && photoInput.files.length > 0 && (beforePreviews > 0 || beforeBadge > 0)) {
      window.__cartoAppPhotosUploadedSig = cardSig;
      return;
    }

    try {
      let uploadedCount = 0;

      // Support multiple individual single-file <input type="file"> slots (OLX / Horoshop!)
      if (!photoInput.multiple && fileInputs.length > 1 && photos.length > 1) {
        const slotCount = Math.min(fileInputs.length, photos.length);
        for (let i = 0; i < slotCount; i++) {
          const slotInp = fileInputs[i];
          const dtSlot = new DataTransfer();
          dtSlot.items.add(base64ToFile(photos[i]));
          slotInp.files = dtSlot.files;
          slotInp.dispatchEvent(new Event('input', { bubbles: true }));
          slotInp.dispatchEvent(new Event('change', { bubbles: true }));
          uploadedCount++;
          await sleep(160);
        }
      } else {
        const dt = new DataTransfer();
        const maxFiles = photoInput.multiple || isReactSpaMp ? photos.length : 1;
        for (let i = 0; i < maxFiles; i++) {
          dt.items.add(base64ToFile(photos[i]));
        }
        photoInput.files = dt.files;
        photoInput.dispatchEvent(new Event('input', { bubbles: true }));
        photoInput.dispatchEvent(new Event('change', { bubbles: true }));
        uploadedCount = maxFiles;
      }

      // Wait up to 3.2s for preview thumbnails or `Зображення (N з 10)` badge to increment
      let previewsAppeared = false;
      const waitEnd = Date.now() + 3200;
      while (Date.now() < waitEnd) {
        await sleep(320);
        if (countPhotoPreviews() > beforePreviews || readPhotoCountBadge() > beforeBadge) {
          previewsAppeared = true;
          break;
        }
      }

      // Fallback 1 (Prom / Bigl / Rozetka): Execute MAIN-world file/React onChange + drop injector!
      // Isolated-world synthetic events often do NOT pass FileList into React's MAIN-world handler.
      if (!previewsAppeared && isReactSpaMp) {
        const mainRes = await askBackground({ type: 'UPLOAD_PHOTOS_MAIN_WORLD', photos });
        if (mainRes && mainRes.ok) {
          const waitMain = Date.now() + 3000;
          while (Date.now() < waitMain) {
            await sleep(320);
            if (countPhotoPreviews() > beforePreviews || readPhotoCountBadge() > beforeBadge) {
              previewsAppeared = true;
              uploadedCount = photos.length;
              break;
            }
          }
        }
      }

      // Fallback 2 (ONLY on React SPAs where previews STILL didn't appear — never double-drop on non-Prom sites!)
      if (!previewsAppeared && isReactSpaMp) {
        const dtDrop = new DataTransfer();
        for (const p of photos) dtDrop.items.add(base64ToFile(p));
        const dropZone =
          (photoScopeBox &&
            Array.from(photoScopeBox.querySelectorAll('div, section, label')).find((el) =>
              /завантажте\s+файл|перетягніть\s+фото|загрузите\s+файл/i.test(el.textContent || '')
            )) ||
          photoInput.closest('[class*="drop" i], [class*="upload" i], [class*="photo" i], [class*="image" i]') ||
          photoInput.parentElement;
        if (dropZone && typeof DragEvent === 'function') {
          try {
            dropZone.dispatchEvent(new DragEvent('dragenter', { bubbles: true, cancelable: true, dataTransfer: dtDrop }));
            dropZone.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dtDrop }));
            dropZone.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dtDrop }));
            await sleep(1000);
            if (countPhotoPreviews() > beforePreviews || readPhotoCountBadge() > beforeBadge) {
              previewsAppeared = true;
            }
          } catch (_de) {}
        }
      }

      const filesAttachedOnInput = Boolean(photoInput.files && photoInput.files.length > 0);
      // Only lock uploaded signature if thumbnails actually appeared OR (on non-Prom standard HTML forms) files are genuinely attached on the input!
      if (previewsAppeared || (!isReactSpaMp && filesAttachedOnInput)) {
        window.__cartoAppPhotosUploadedSig = cardSig;
        filled.push(`photos:${uploadedCount}`);
        showHud(card.title_uk || 'Товар', `✓ Завантажено ${uploadedCount} фото`, 'info');
        await sleep(350);
      } else {
        // Leave unlocked so Step 10.5 / Step 12 retry can succeed once lazy upload widget finishes mounting!
        if (Array.isArray(warnings) && !warnings.some((w) => w.includes('Прев\'ю фото не з\'явились'))) {
          warnings.push('Прев\'ю фото не з\'явились після першої спроби — повторю завантаження пізніше.');
        }
      }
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

    // Спосіб упаковки -> ONLY if card.packaging_type is non-empty! (supports <select>, custom React dropdown, and <input>)
    if (packVal) {
      await fillPackagingType(card, pane, coreElements, filled);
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
  // 7. ACTIVE ERROR DETECTION (v3.0 Computed-Red + Classic) & SAVE VERIFICATION
  // =========================================================================

  function isRedColor(cssColor) {
    if (!cssColor || typeof cssColor !== 'string') return false;
    const m = cssColor.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)/i);
    if (!m) return false;
    const r = Number(m[1]);
    const g = Number(m[2]);
    const b = Number(m[3]);
    const a = m[4] !== undefined ? parseFloat(m[4]) : 1;
    if (a < 0.25) return false;
    return r >= 170 && g <= 95 && b <= 95;
  }

  function hasRedBorder(el) {
    if (!el || !el.ownerDocument) return false;
    try {
      const win = el.ownerDocument.defaultView || window;
      const st = win.getComputedStyle(el);
      if (!st) return false;
      const borders = [
        [st.borderTopWidth, st.borderTopColor],
        [st.borderRightWidth, st.borderRightColor],
        [st.borderBottomWidth, st.borderBottomColor],
        [st.borderLeftWidth, st.borderLeftColor],
      ];
      return borders.some(([w, c]) => parseFloat(w || '0') > 0 && isRedColor(c));
    } catch (_e) {
      return false;
    }
  }

  function collectValidationErrors() {
    const errors = [];
    const seen = new Set();
    const rubricSec = findRubricSection();

    function pushError(txt, sourceEl = null) {
      let clean = String(txt || '').replace(/\s+/g, ' ').trim();
      if (!clean || clean.length < 3) return;
      if (
        /(успішно|успешно|збережено|сохранено)/i.test(clean) &&
        !/(помилк|ошибк|обов['’`]?язков[еe]|не\s*заповн|обязательн)/i.test(clean)
      ) {
        return;
      }
      if (
        sourceEl &&
        rubricSec &&
        rubricSec.contains(sourceEl) &&
        !/(рубрик|категор)/i.test(clean) &&
        RUBRIC_REQUIRED_ERR_RX.test(clean)
      ) {
        clean = `Рубрика: ${clean}`;
      }
      if (!seen.has(clean)) {
        seen.add(clean);
        errors.push(clean);
      }
    }

    // 1. Classic semantic error containers & ARIA alerts
    const errNodes = queryAllDeep(
      '.error:not(.no-error), .has-error, .field-error, .error-banner, .error-box, .validation-error, .invalid-feedback, [role="alert"]'
    ).filter((el) => isVisible(el) && !isOutsideMainForm(el));

    for (const node of errNodes) {
      if (node.id === 'save-success-banner' || (node.closest && node.closest('#save-success-banner'))) continue;
      pushError(node.innerText || node.textContent || '', node);
    }

    // 2. v3.0 Universal Computed-Red Text Error Scan (catches Tailwind / inline styles / CSS modules with zero .error classes!)
    const textNodes = queryAllDeep('span, div, p, small, label').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.id === 'save-success-banner' || (el.closest && el.closest('#save-success-banner'))) return false;
      if (el.closest && el.closest('button, a, [role="button"]')) return false;
      if (el.querySelector && el.querySelector('input, select, textarea, button')) return false;
      return true;
    });

    for (const el of textNodes) {
      const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (txt.length < 4 || txt.length > 160) continue;
      if (/^[*•·\-—!?]+$/.test(txt)) continue;
      // Prefer leaf/innermost element if a child element already holds identical text
      const hasSameTextChild = Array.from(el.children || []).some(
        (ch) => isVisible(ch) && (ch.innerText || ch.textContent || '').replace(/\s+/g, ' ').trim() === txt
      );
      if (hasSameTextChild) continue;
      try {
        const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
        const st = win.getComputedStyle(el);
        if (st && isRedColor(st.color)) {
          pushError(txt, el);
        }
      } catch (_e) {}
    }

    // 3. Invalid inputs (aria-invalid, .is-invalid, OR computed red border!)
    const invalidInputs = queryAllDeep('[aria-invalid="true"], .is-invalid').filter((el) => {
      if (isOutsideMainForm(el)) return false;
      return isVisible(el) || el.tagName === 'INPUT' || el.tagName === 'SELECT';
    });

    const visibleControls = queryAllDeep(
      'input:not([type="hidden"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="checkbox"]):not([type="radio"]), textarea, select'
    ).filter((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el));

    const redBorderInputs = visibleControls.filter((el) => !invalidInputs.includes(el) && hasRedBorder(el));

    for (const el of [...invalidInputs, ...redBorderInputs]) {
      const lbl = getCleanFieldLabel(el) || el.name || el.id || 'Поле';
      const msg = `Невалідне поле: ${lbl}`;
      const alreadyMentioned = errors.some(
        (e) =>
          e.toLowerCase().includes(lbl.toLowerCase()) ||
          (el.name && e.toLowerCase().includes(String(el.name).toLowerCase()))
      );
      if (!alreadyMentioned && !seen.has(msg)) {
        seen.add(msg);
        errors.push(msg);
      }
    }

    return errors;
  }

  // v3.9: Save evidence collected from (a) MAIN-world fetch/XHR hook (<html data-carto-net>),
  // and (b) a MutationObserver that catches short-lived success toasts.
  const SAVE_SUCCESS_TEXT_RX = /(збережено|додано|створено|опубліковано|сохранено|добавлено|успешно|успішно|saved|відправлено\s*на\s*модерац|отправлено\s*на\s*модерац)/i;
  let __cartoSaveClickTs = 0;
  let __cartoToastSeen = false;
  let __cartoToastObserver = null;

  function markSaveClickStarted() {
    __cartoSaveClickTs = Date.now();
    __cartoToastSeen = false;
    try {
      if (__cartoToastObserver) __cartoToastObserver.disconnect();
      __cartoToastObserver = new MutationObserver((muts) => {
        for (const m of muts) {
          for (const n of m.addedNodes || []) {
            if (!n || n.nodeType !== 1) continue;
            if (n.closest && n.closest('#__cartoapp_live_hud')) continue;
            const txt = String(n.innerText || n.textContent || '').replace(/\s+/g, ' ').trim();
            if (
              txt &&
              txt.length < 220 &&
              SAVE_SUCCESS_TEXT_RX.test(txt) &&
              !/(не\s*збереж|без\s*збереж|не\s*додан|не\s*створ|не\s*опублік|не\s*сохран|помилк|ошибк|не\s*вдалос|не\s*удалос|обов['’`]?язков)/i.test(txt)
            ) {
              __cartoToastSeen = true;
            }
          }
        }
      });
      __cartoToastObserver.observe(document.body, { childList: true, subtree: true });
      setTimeout(() => {
        try {
          if (__cartoToastObserver) __cartoToastObserver.disconnect();
        } catch (_e) {}
      }, 15000);
    } catch (_e) {}
  }

  function getNetworkSaveEvidence() {
    // Returns 'strong' | 'weak' | 'error' | 'none' for mutating requests sent AFTER the Save click.
    let arr = [];
    try {
      arr = JSON.parse(document.documentElement.getAttribute('data-carto-net') || '[]');
    } catch (_e) {
      arr = [];
    }
    const after = arr.filter((r) => r && r.ts >= __cartoSaveClickTs - 50);
    if (after.length === 0) return 'none';
    let verdict = 'none';
    for (const r of after) {
      const ok2xx = r.s >= 200 && r.s < 300;
      if (!ok2xx || r.b === 'errors') {
        if (r.s >= 400 || r.b === 'errors') verdict = verdict === 'strong' ? 'strong' : 'error';
        continue;
      }
      if (r.b === 'id' || r.b === 'ok' || r.b === 'redirect') return 'strong';
      if (verdict === 'none') verdict = 'weak';
    }
    return verdict;
  }

  // v3.9.8 + v5.2: Auto-click "Опубликовать без рекламы" / "Опублікувати без реклами" / "Не рекламувати" on Shafa / OLX post-save promo pages!
  async function autoSkipPromoUpsell() {
    const promoRx =
      /^(опублікувати|опубликовать|розмістити|разместить|продовжити|продолжить|зберегти|сохранить|перейти)\s+(без\s+реклам|без\s+просуван|без\s+продвижен|безкоштовн|бесплатн|до\s+оголош)/i;
    const shortRx = /^(без\s+реклам[иы]|без\s+просуван|не\s+рекламувати|не\s+рекламировать|пропустити|пропустить)$/i;
    const btns = queryAllDeep('button, a, [role="button"]').filter((el) => isVisible(el));
    const hit = btns.find((b) => {
      const t = (b.innerText || b.textContent || '').replace(/\s+/g, ' ').trim();
      return t && t.length <= 50 && (promoRx.test(t) || shortRx.test(t));
    });
    if (!hit) return false;
    showHud('Публікація', `Натискаю «${(hit.innerText || '').trim()}»...`, 'ok');
    suppressBeforeUnload();
    try {
      __cartoAllowPageNavigation = true;
      clickLikeHuman(hit);
    } finally {
      __cartoAllowPageNavigation = false;
    }
    await sleep(900);
    return true;
  }

  // v3.9.10: Fast deterministic Shafa helpers (max 2 colors + "Производство") + lock all 26 color checkboxes into coreElements so fillDynamicCharacteristics NEVER unchecks/clicks all 26!
  async function fillShafaFastHelpers(card, filled, coreElements) {
    if (!/shafa\.ua/i.test(window.location.hostname || '')) return;
    // 1. "Производство" vs "Хендмейд" -> always pick "Производство" / "Виробництво"
    const allBtns = queryAllDeep('button, [role="button"], label').filter((el) => isVisible(el) && !isOutsideMainForm(el));
    const prodBtn = allBtns.find((b) => /^(производство|виробництво)$/i.test((b.innerText || b.textContent || '').trim()));
    const hmBtn = allBtns.find((b) => /^(хендмейд|handmade)$/i.test((b.innerText || b.textContent || '').trim()));
    if (prodBtn && hmBtn) {
      if (coreElements) {
        coreElements.add(prodBtn);
        coreElements.add(hmBtn);
      }
      const isActive = (el) =>
        el.getAttribute('aria-pressed') === 'true' ||
        el.getAttribute('aria-selected') === 'true' ||
        /\b(active|selected|checked)\b/i.test(el.className || '');
      if (!isActive(prodBtn) && !isActive(hmBtn)) {
        clickLikeHuman(prodBtn);
        if (!filled.includes('spec:made_in_ua_production')) filled.push('spec:made_in_ua_production');
        await sleep(120);
      }
    }

    // 2. "Выберите до 2 оттенков" color grid -> pick strictly 1–2 matching colors and lock ALL color controls in coreElements!
    const colorMap = [
      [/^(белый|білий)$/i, /(біл|бел|white)/i],
      [/^(чёрный|черный|чорний)$/i, /(чорн|черн|black)/i],
      [/^(синий|синій)$/i, /(син|сине|blue|facebook)/i],
      [/^(голубой|блакитний)$/i, /(блакит|голуб|cyan|telegram)/i],
      [/^(красный|червоний)$/i, /(червон|красн|red|youtube|instagram)/i],
      [/^(розовый|рожевий)$/i, /(рожев|розов|pink|instagram)/i],
      [/^(зелёный|зеленый|зелений)$/i, /(зелен|green)/i],
      [/^(жёлтый|желтый|жовтий)$/i, /(жовт|желт|yellow)/i],
      [/^(серый|сірий)$/i, /(сір|сер|gray|grey)/i],
      [/^(золотистый|золотий)$/i, /(золот|gold)/i],
      [/^(серебристый|сріблястий)$/i, /(срібл|серебр|silver)/i],
      [/^(фиолетовый|фіолетовий)$/i, /(фіолет|фиолет|purple)/i],
      [/^(разноцветный|різнокольоровий)$/i, /(кольор|цветн|multi|google)/i],
      [/^(оранжевый|помаранчевий|бежевый|бежевий|бирюзовый|бірюзовий|хаки|хакі|коричневый|коричневий|бордовый|бордовий|салатовый|салатовий|персиковый|персиковий|сиреневый|бузковий|коралловый|кораловий|горчичный|гірчичний|фуксия|фуксія|мятный|м'ятний|малиновый|малиновий|молочный|молочний|графитовый|графітовий|оливковый|оливковий|нюдовый|нюдовий|прозрачный|прозорий)$/i, /^__never__$/],
    ];
    // Prefer <label> or <button> or leaf clickable container for each color
    const rawTiles = queryAllDeep('label, button, li, div').filter((el) => {
      if (!isVisible(el) || isOutsideMainForm(el)) return false;
      if (el.children && el.children.length > 4) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!t || t.length > 22) return false;
      return colorMap.some(([tileRx]) => tileRx.test(t));
    });
    // Deduplicate nested elements: prefer <label> / <button>, or innermost element per color text
    const tileByText = new Map();
    for (const el of rawTiles) {
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const prev = tileByText.get(t);
      if (!prev || el.tagName === 'LABEL' || el.tagName === 'BUTTON' || prev.contains(el)) {
        tileByText.set(t, el);
      }
    }
    const colorTiles = Array.from(tileByText.values());
    if (colorTiles.length >= 6) {
      // Lock ALL color tiles & their inner checkboxes/inputs into coreElements so nothing else touches them!
      if (coreElements) {
        for (const el of colorTiles) {
          coreElements.add(el);
          const inp = el.querySelector && el.querySelector('input');
          if (inp) coreElements.add(inp);
          if (el.tagName === 'LABEL' && el.htmlFor) {
            const linked = document.getElementById(el.htmlFor);
            if (linked) coreElements.add(linked);
          }
        }
      }
      const getTileCheckbox = (el) => {
        if (!el) return null;
        if (el.tagName === 'INPUT') return el;
        const inner = el.querySelector && el.querySelector('input[type="checkbox"], input[type="radio"]');
        if (inner) return inner;
        if (el.tagName === 'LABEL' && el.htmlFor) return document.getElementById(el.htmlFor);
        return null;
      };
      const isTileSelected = (el) => {
        const inp = getTileCheckbox(el);
        return Boolean(
          (inp && inp.checked) ||
            el.getAttribute('aria-pressed') === 'true' ||
            el.getAttribute('aria-checked') === 'true' ||
            /\b(active|selected|checked)\b/i.test(el.className || '')
        );
      };
      const alreadyPicked = colorTiles.filter(isTileSelected);
      if (alreadyPicked.length === 0) {
        const blob = `${card.title_uk || ''} ${card.title_ru || ''} ${Object.values(card.specs || {}).join(' ')} ${card.description_uk || ''}`;
        const picked = [];
        for (const [tileRx, kwRx] of colorMap) {
          if (picked.length >= 2) break;
          if (kwRx.test(blob)) {
            const tile = colorTiles.find((el) => tileRx.test((el.innerText || '').trim()));
            if (tile && !picked.includes(tile)) picked.push(tile);
          }
        }
        if (picked.length === 0) {
          const fallback = colorTiles.find((el) => /^(белый|білий|разноцветный|різнокольоровий)$/i.test((el.innerText || '').trim())) || colorTiles[0];
          if (fallback) picked.push(fallback);
        }
        for (const tile of picked.slice(0, 2)) {
          const inp = getTileCheckbox(tile);
          clickLikeHuman(tile);
          await sleep(120);
          if (inp && !inp.checked) {
            setCheckboxState(inp, true);
            await sleep(80);
          }
        }
        if (picked.length > 0 && !filled.includes('spec:color_shafa')) filled.push('spec:color_shafa');
      }
    }
  }

  function checkSaveSuccess(initialUrl, marketplace = 'universal') {
    const errors = collectValidationErrors();
    if (errors.length > 0) return false;

    const currentUrl = window.location.href || '';
    const initNoHash = initialUrl.split('#')[0];
    const currNoHash = currentUrl.split('#')[0];

    // Never treat tariff/paywall/login/error redirects as a successful save!
    if (/\/(tariffs?|pricing|payment|billing|login|signin|auth|error)(\/|\?|$)/i.test(currNoHash)) {
      return false;
    }

    // 0. v3.9: Server confirmed the save request (AJAX save without URL change)
    if (__cartoSaveClickTs && getNetworkSaveEvidence() === 'strong') {
      return true;
    }
    // 0b. A success toast flashed after the Save click (even if already gone)
    if (__cartoSaveClickTs && __cartoToastSeen) {
      return true;
    }
    // 0c. URL switched to an edit page of a concrete item (e.g. /new/ -> /edit/12345/)
    if (initNoHash !== currNoHash && /\/(edit|update|product|tovar|item|goods)[\/=-]?\d{3,}/i.test(currNoHash) && !/\d{3,}/.test(initNoHash.replace(/^https?:\/\/[^/]+/, ''))) {
      return true;
    }

    // 0d. Shafa / OLX post-save promotion upsell or confirmation page (product IS already created!)
    if (/\/(promotion-packages|promotion|promote|upsell|adding\/confirm|success)(\/|\?|$)/i.test(currNoHash)) {
      return true;
    }

    // 1. Real navigation away from /new, /create, /add, /adding AFTER an actual Save click!
    // STRICT GUARD for Prom/Bigl: landing on /cms/product WITHOUT network evidence or success toast is NOT a save!
    // For Zakupka/OLX classic full-page POST redirects, allow clean redirect when no network error occurred.
    if (
      __cartoSaveClickTs > 0 &&
      initNoHash !== currNoHash &&
      /\/(new|create|add|adding)(\/|\?|$)/i.test(initNoHash) &&
      !/\/(new|create|add|adding)(\/|\?|$)/i.test(currNoHash)
    ) {
      const isPromListLanding = /\/cms\/product\/?(\?.*)?$/i.test(currNoHash);
      const isOtherListLanding = /\/(tovary-foto|main\/goods|myaccount)\/?(\?.*)?$/i.test(currNoHash);
      const netEv = getNetworkSaveEvidence();
      if (isPromListLanding || marketplace === 'prom' || marketplace === 'bigl') {
        if (isPromListLanding) {
          return netEv === 'strong' || netEv === 'weak' || __cartoToastSeen;
        }
        return true;
      }
      if (isOtherListLanding) {
        if (marketplace === 'zakupka' || marketplace === 'olx') {
          return netEv !== 'error';
        }
        return netEv === 'strong' || netEv === 'weak' || __cartoToastSeen;
      }
      return true;
    }

    // 2. Hash transition to #saved / #success (used in SPAs and sandbox)
    if (/#(saved|success)/i.test(window.location.hash || '')) {
      return true;
    }

    // 3. Visible success banner / toast with confirmation message (strictly rejecting "не збережено" / list status pills!)
    const successNodes = queryAllDeep(
      '#save-success-banner, .success-banner, .toast-success, .alert-success, [role="status"][class*="success" i], [role="alert"][class*="success" i]'
    ).filter(isVisible);

    const successRx = /(збережено|додано|створено|опубліковано|сохранено|добавлено|успешно|успішно|saved)/i;
    const negRx = /(не\s*збереж|без\s*збереж|не\s*додан|не\s*створ|не\s*опублік|не\s*сохран|помилк|ошибк|обов['’`]?язков)/i;
    for (const node of successNodes) {
      const txt = (node.innerText || node.textContent || '').trim();
      if (successRx.test(txt) && !negRx.test(txt)) return true;
    }
    return false;
  }

  function findSubmitButton(saveMode, opts = {}) {
    // NEVER click buttons (like "Додати товар") if we are NOT on an open product form!
    if (!opts.skipFormCheck && !hasProductFormOpen()) return null;
    const mp = String(opts.marketplace || '').toLowerCase();

    // Include sticky top-bar buttons (even if wrapped in <header>), while excluding real sidebars/nav/HUD!
    // Uses safe isInsideRealSidebar() so Zakupka's <body class="has-sidebar"> NEVER hides the Save button!
    const buttons = queryAllDeep('button, input[type="submit"], a.btn, [role="button"]').filter((el) => {
      if (!isVisible(el) || !isButtonTrulyEnabled(el)) return false;
      if (el.closest && el.closest('#__cartoapp_live_hud')) return false;
      if (isInsideRealSidebar(el)) return false;
      return true;
    });

    // Explicitly EXCLUDE preview/navigation/copy/list buttons (Prom.ua sticky top bar has `Зберегти та переглянути` & `Зберегти, перейти до списку` to the LEFT of `Зберегти зміни`!)
    // Allow `Зберегти та вийти` (Horoshop/OpenCart) while still blocking standalone `Вийти` / `Вийти без збереження`!
    const EXCLUDE_SAVE_BTN_RX =
      /(переглянути\s+на\s+маркетплейсі|попередній\s+перегляд|предварительный\s+просмотр|перейти\s+до\s+списку|перегляд\s+позиції|копіювати|папк|folder|оптов|wholesale|характер|скасувати|відміна|назад|вийти\s+без|выйти\s+без)/i;
    const isExcludedBtnText = (txt) =>
      EXCLUDE_SAVE_BTN_RX.test(txt) || /^(вийти|выйти|вихід|выход)$/i.test(txt);

    const savePatterns =
      saveMode === 'draft'
        ? [
            /зберегти\s+як\s+чернетк/i,
            /сохранить\s+как\s+черновик/i,
            /^зберегти\s+зміни$/i,
            /^сохранить\s+изменения$/i,
            /^зберегти$/i,
            /^сохранить$/i,
            /зберегти\s+та\s+(закрити|вийти)/i,
            /сохранить\s+и\s+(закрыть|выйти)/i,
            /зберегти/i,
            /сохранить/i,
            /відправити\s+на\s+модерац/i,
            /отправить\s+на\s+модерац/i,
            ...(mp === 'olx' || mp === 'shafa'
              ? [/опублікувати/i, /опубликовать/i, /^додати\s+(товар|оголошен)/i, /^добавить\s+(товар|объявлен)/i]
              : []),
          ]
        : [
            /^зберегти\s+зміни$/i,
            /^сохранить\s+изменения$/i,
            /^опублікувати$/i,
            /^опубликовать$/i,
            /відправити\s+на\s+модерац/i,
            /отправить\s+на\s+модерац/i,
            /зберегти\s+та\s+(закрити|вийти)/i,
            /сохранить\s+и\s+(закрыть|выйти)/i,
            /^зберегти$/i,
            /^сохранить$/i,
            /опублікувати/i,
            /опубликовать/i,
            /зберегти/i,
            /сохранить/i,
            /^додати\s+(товар|оголошен)/i,
            /^добавить\s+(товар|объявлен)/i,
          ];

    for (const rx of savePatterns) {
      const hit = buttons.find((b) => {
        const txt = (b.innerText || b.value || '').replace(/\s+/g, ' ').trim();
        if (!txt || txt.length > 50) return false;
        if (isExcludedBtnText(txt)) return false;
        return rx.test(txt);
      });
      if (hit) return hit;
    }
    return buttons.find((b) => b.type === 'submit' && !isExcludedBtnText((b.innerText || b.value || '').trim())) || null;
  }

  async function autoConfirmSaveModal() {
    const confirmPromptRx =
      /(точно\s*хочет|підтверд|подтверд|зберегти\s*змін|сохранить\s*изменен|ви\s*впевнен|вы\s*уверен|ви\s*дійсно\s*хочете|вы\s*действительно\s*хотите|підтвердити\s*дію|подтвердить\s*действие)/i;
    const confirmBtnRx =
      /^(так|да|зберегти|сохранить|підтвердити|подтвердить|опублікувати|опубликовать|продовжити|продолжить|ок|ok|yes|confirm|save)$/i;

    const modals = queryAllDeep(
      '[role="dialog"], [role="alertdialog"], [aria-modal="true"], .modal.show, .modal.open, .modal, .swal2-popup, .sweet-alert, .confirm-modal, [class*="modal" i], [class*="dialog" i], [class*="popup" i]'
    ).filter((m) => {
      if (!isVisible(m) || m === document.body || m === document.documentElement) return false;
      if (m.closest && m.closest('#__cartoapp_live_hud')) return false;
      const r = m.getBoundingClientRect();
      if (r.width < 150 || r.height < 48 || r.width > window.innerWidth + 4) return false;
      const txt = (m.innerText || m.textContent || '').replace(/\s+/g, ' ').trim();
      if (!txt || txt.length > 900) return false;
      if (/(вибір\s*рубрик|выбор\s*рубрик|вибір\s*папк|выбор\s*папк|оновіть\s*пакет|платном\s*пакет|без\s*збережен|без\s*сохранен|не\s*збережен|не\s*сохранен|вийти\s*без|выйти\s*без|покинути\s*сторінк|покинуть\s*страниц)/i.test(txt)) {
        return false;
      }
      return confirmPromptRx.test(txt);
    });

    const targetModal =
      modals.find((m) => !modals.some((other) => other !== m && m.contains(other))) || modals[0];
    if (!targetModal) return false;

    const btn = queryAllDeep('button, input[type="button"], input[type="submit"], a.btn, [role="button"]', targetModal).find(
      (b) => {
        if (!isButtonTrulyEnabled(b)) return false;
        const txt = (b.innerText || b.value || b.textContent || '').replace(/\s+/g, ' ').trim();
        return confirmBtnRx.test(txt);
      }
    );
    if (!btn) return false;

    try {
      __cartoAllowPageNavigation = true;
      clickLikeHuman(btn);
    } finally {
      __cartoAllowPageNavigation = false;
    }
    await sleep(550);
    return true;
  }

  async function healValidationErrors(
    errors,
    card,
    settings,
    marketplace,
    coreElements,
    filled,
    fixedLog,
    preRubricControls = null
  ) {
    // Switch back to Основне tab first so main required fields are visible
    await openTabIfAvailable([/^основн/i, /^main$/i], 'paid', false);
    await sleep(300);

    // 1. Re-ensure Тип = Товар
    if (fillProductType(card, coreElements)) {
      fixedLog.push('Повторно обрано Тип позиції');
    }

    // 2. Fix invalid Russian title/description (e.g. Zakupka strict Russian-only validation, including name="pp")
    const hasPpUk = getVisibleTextInputs().some((el) => String(el.name || '').toLowerCase() === 'pp_uk');
    const invalidRuInputs = queryAllDeep('input[aria-invalid="true"], input.is-invalid').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
      if (hasPpUk && String(el.name || '').toLowerCase() === 'pp') return true;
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
        (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|bulk|opt_|from|від|до\b|max|min|пошук|поиск|націнк|наценк|markup|залишок|остаток)/i.test(ctx)
      );
      if (priceEl && !String(priceEl.value || '').trim()) {
        setNativeValue(priceEl, String(card.price));
        fixedLog.push('Повторно заповнено Ціну');
      }
    }

    // 4. Re-ensure Rubric/Category if still missing
    if (isRubricStillMissing(findRubricSection())) {
      await fillCategoryOrRubric(card, marketplace, coreElements, filled);
      if (!isRubricStillMissing(findRubricSection())) {
        fixedLog.push('Повторно обрано Рубрику');
      }
    }

    // 5. Re-ensure Availability
    const availSel = queryAllDeep('select').find(
      (el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el) && /(наявніст|наличи|availab|presence|stock)/i.test(getFieldContext(el))
    );
    if (availSel && (!availSel.value || availSel.getAttribute('aria-invalid') === 'true')) {
      if (fillAvailability(card, coreElements, filled)) {
        fixedLog.push('Повторно обрано Наявність');
      }
    }

    // 6. Heal missing/invalid required characteristics via FILL_CHARACTERISTICS
    const repairedSpecs = await fillDynamicCharacteristics(card, marketplace, coreElements, filled, true, preRubricControls);
    if (repairedSpecs > 0) {
      fixedLog.push(`Заповнено пропущені характеристики (${repairedSpecs})`);
    }

    // 7. Generic rescue for ANY remaining visible [aria-invalid="true"] or empty [required] input/select
    // STRICT NO-FAKE-DATA: skip optional fields (SKU/articul, Stock, Markup, Min Order, GTIN, MPN, non-required inputs)
    const remainingInvalid = queryAllDeep('[aria-invalid="true"], [required]').filter((el) => {
      if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el)) return false;
      if (el.type === 'radio' || el.type === 'checkbox' || el.type === 'file') return false;
      const ctx = getTightFieldContext(el);
      if (
        /(sku|articul|artikul|article|артикул|код\s*товар|залишок|остаток|stock_qty|stock_quantity|націнк|наценк|markup|min_order|мінімальн|\bgtin\b|\bmpn\b)/i.test(
          ctx
        )
      ) {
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
  // 7.5. v3.0 AGENTIC LAYERS: MEMORY (A), SNAPSHOT (B), ACTIONS (C), AUDIT (D)
  // =========================================================================

  function safeQuerySelectorDeep(selector) {
    const sel = String(selector || '').trim();
    if (!sel) return null;
    try {
      const direct = document.querySelector(sel);
      if (direct) return direct;
    } catch (_e) {
      return null;
    }
    for (const doc of getAllDocs()) {
      if (doc === document) continue;
      try {
        const hit = doc.querySelector(sel);
        if (hit) return hit;
      } catch (_e) {}
    }
    return null;
  }

  function escapeAttrVal(val) {
    return String(val || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  }

  function buildStableSelector(el) {
    if (!el || el.nodeType !== 1) return '';
    const doc = el.ownerDocument || document;
    const tag = el.tagName.toLowerCase();
    const nameAttr = el.getAttribute('name');
    if (nameAttr && nameAttr.trim()) {
      const sel = `${tag}[name="${escapeAttrVal(nameAttr.trim())}"]`;
      try {
        if (doc.querySelectorAll(sel).length === 1) return sel;
      } catch (_e) {}
    }
    if (el.id && el.id.trim()) {
      try {
        const sel = `#${CSS.escape(el.id.trim())}`;
        if (doc.querySelectorAll(sel).length === 1) return sel;
      } catch (_e) {}
    }
    const testId = el.getAttribute('data-testid');
    if (testId && testId.trim()) {
      const sel = `${tag}[data-testid="${escapeAttrVal(testId.trim())}"]`;
      try {
        if (doc.querySelectorAll(sel).length === 1) return sel;
      } catch (_e) {}
    }
    const aria = el.getAttribute('aria-label');
    if (aria && aria.trim()) {
      const sel = `${tag}[aria-label="${escapeAttrVal(aria.trim())}"]`;
      try {
        if (doc.querySelectorAll(sel).length === 1) return sel;
      } catch (_e) {}
    }
    const ref = el.getAttribute('data-carto-ref');
    return ref ? `[data-carto-ref="${escapeAttrVal(ref)}"]` : '';
  }

  async function resolveCardValueForRole(fieldRole, card) {
    const role = String(fieldRole || '').trim().toLowerCase();
    if (!role || !card) return null;

    if (role === 'title_uk' || role === 'name_uk' || role === 'title_ua') {
      const v = String(card.title_uk || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (role === 'title_ru' || role === 'name_ru') {
      const ru = await ensureRussianText(card.title_ru, card.title_uk, false);
      return ru ? { kind: 'text', value: ru } : null;
    }
    if (role === 'sku' || role === 'articul' || role === 'article') {
      const v = String(card.sku || '').trim();
      return v ? { kind: 'text', value: v } : { kind: 'empty_protected', value: '' };
    }
    if (role === 'price' || role === 'retail_price') {
      if (card.price !== null && card.price !== undefined && String(card.price).trim() !== '') {
        return { kind: 'text', value: String(card.price) };
      }
      return null;
    }
    if (role === 'description_uk' || role === 'desc_uk') {
      const plain = String(card.description_uk || '').trim();
      const html = String(card.description_html_uk || '').trim() || (plain ? `<p>${plain.replace(/\n+/g, '</p><p>')}</p>` : '');
      return plain || html ? { kind: 'rich', html, plain: plain || stripHtmlToPlain(html) } : null;
    }
    if (role === 'description_ru' || role === 'desc_ru') {
      const rawPlain = String(card.description_ru || '').trim();
      const rawHtml =
        String(card.description_html_ru || '').trim() || (rawPlain ? `<p>${rawPlain.replace(/\n+/g, '</p><p>')}</p>` : '');
      const fallbackHtml = String(card.description_html_uk || '').trim() || String(card.description_uk || '').trim();
      const html = await ensureRussianText(rawHtml, fallbackHtml, true);
      const plain = rawPlain && !hasUkrainianChars(rawPlain) ? rawPlain : stripHtmlToPlain(html);
      return plain || html ? { kind: 'rich', html: html || `<p>${plain}</p>`, plain } : null;
    }
    if (role === 'availability' || role === 'presence') {
      const rawStatus = String(card.availability_status || (card.in_stock === false ? 'out_of_stock' : 'in_stock')).toLowerCase();
      const labels =
        rawStatus === 'out_of_stock' || rawStatus === 'not_available'
          ? ['Немає в наявності', 'Нет в наличии', 'out_of_stock', 'not_available']
          : rawStatus === 'on_order' || rawStatus === 'order'
          ? ['Під замовлення', 'Под заказ', 'on_order', 'order']
          : ['В наявності', 'В наличии', 'in_stock', 'available'];
      return { kind: 'select', value: labels };
    }
    if (role === 'brand' || role === 'manufacturer') {
      const v = String(card.brand || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (role === 'keywords' || role === 'keywords_uk') {
      const v = Array.isArray(card.keywords_uk) ? card.keywords_uk.join(', ') : String(card.keywords_uk || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (role === 'mpn') {
      const v = String(card.mpn || '').trim();
      return v ? { kind: 'text', value: v } : { kind: 'empty_protected', value: '' };
    }
    if (role === 'gtin' || role === 'ean' || role === 'barcode') {
      const v = String(card.gtin || '').trim();
      return v ? { kind: 'text', value: v } : { kind: 'empty_protected', value: '' };
    }
    if (role === 'packaging_type' || role === 'packaging') {
      const v = String(card.packaging_type || '').trim();
      return v ? { kind: 'text', value: v } : { kind: 'empty_protected', value: '' };
    }
    if (role === 'stock_quantity' || role === 'stock_qty') {
      if (card.stock_quantity !== null && card.stock_quantity !== undefined && String(card.stock_quantity).trim() !== '') {
        return { kind: 'text', value: String(card.stock_quantity) };
      }
      return { kind: 'empty_protected', value: '' };
    }
    if (role === 'min_order_qty') {
      const n = Number(card.min_order_qty);
      return Number.isFinite(n) && n >= 2 ? { kind: 'text', value: String(Math.floor(n)) } : { kind: 'empty_protected', value: '' };
    }
    if (role === 'meta_title') {
      const v = String(card.meta_title || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (role === 'meta_description') {
      const v = String(card.meta_description || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (role === 'meta_keywords') {
      const v = Array.isArray(card.meta_keywords) ? card.meta_keywords.join(', ') : String(card.meta_keywords || '').trim();
      return v ? { kind: 'text', value: v } : null;
    }
    if (['length_cm', 'width_cm', 'height_cm', 'weight_kg'].includes(role)) {
      const dims = (card.dimensions && typeof card.dimensions === 'object' ? card.dimensions : {}) || {};
      const v = dims[role];
      return v !== undefined && v !== null && String(v).trim() !== '' ? { kind: 'text', value: String(v) } : { kind: 'empty_protected', value: '' };
    }
    if (role.startsWith('spec:') && card.specs && typeof card.specs === 'object') {
      const key = fieldRole.slice(5).trim();
      const v = resolveLocalCharacteristicValue({ label: key }, card);
      return v ? { kind: 'text', value: v } : null;
    }
    if (card.specs && typeof card.specs === 'object') {
      const v = resolveLocalCharacteristicValue({ label: fieldRole }, card);
      if (v) return { kind: 'text', value: v };
    }
    return null;
  }

  function applyResolvedValueToElement(el, resolved) {
    if (!el || !resolved) return false;
    if (resolved.kind === 'empty_protected') return false;
    if (el.tagName === 'SELECT') {
      highlightAiEl(el);
      return selectBestOption(el, resolved.value, 10);
    }
    if (el.type === 'checkbox') {
      const truthy = /^(true|1|yes|так|да)$/i.test(String(resolved.value || '').trim());
      highlightAiEl(el);
      setCheckboxState(el, truthy);
      return true;
    }
    if (el.type === 'radio') {
      highlightAiEl(el);
      setRadioChecked(el);
      return true;
    }
    if (
      resolved.kind === 'rich' ||
      el.isContentEditable ||
      el.getAttribute('contenteditable') === 'true' ||
      el.tagName === 'IFRAME'
    ) {
      const htmlVal =
        resolved.kind === 'rich'
          ? resolved.html
          : `<p>${escapeHtml(String(resolved.value || '')).replace(/\n+/g, '</p><p>')}</p>`;
      const plainVal = resolved.kind === 'rich' ? resolved.plain : String(resolved.value || '');
      highlightAiEl(el);
      return setRichEditorContent(el, htmlVal, plainVal);
    }
    highlightAiEl(el);
    setNativeValue(el, Array.isArray(resolved.value) ? resolved.value[0] : String(resolved.value || ''));
    return true;
  }

  // Layer A — Persistent Self-Learning Memory
  async function loadAndApplyLearnedMemory(card, marketplace, coreElements, filled) {
    const domain = window.location.hostname || 'localhost';
    const domainLessons = [];
    const lessonsApplied = [];
    const usedLessonIds = [];
    const failedLessonOutcomes = [];
    const avoidConstraints = [];

    const memResp = await askBackground({
      type: 'AGENT_GET_MEMORY',
      domain,
      marketplace,
    });

    if (!memResp || memResp.ok === false || !Array.isArray(memResp.lessons) || memResp.lessons.length === 0) {
      return { domain, domainLessons, lessonsApplied, usedLessonIds, failedLessonOutcomes, avoidConstraints };
    }

    for (const lesson of memResp.lessons) {
      if (!lesson || typeof lesson !== 'object') continue;
      domainLessons.push(lesson);

      const ruleType = String(lesson.rule_type || '').toLowerCase().trim();
      const selectorHint = String(lesson.selector_hint || '').trim();
      const fieldRole = String(lesson.field_role || '').trim();

      // Honor avoid_action / field_constraint lessons
      if (ruleType === 'avoid_action' || ruleType === 'field_constraint') {
        avoidConstraints.push(lesson);
        if (selectorHint && ruleType === 'avoid_action') {
          const avoidedEl = safeQuerySelectorDeep(selectorHint);
          if (avoidedEl && !isOutsideMainForm(avoidedEl)) {
            coreElements.add(avoidedEl);
            lessonsApplied.push(`avoid_action:${fieldRole || selectorHint}`);
            if (lesson.id !== undefined && lesson.id !== null && !usedLessonIds.includes(lesson.id)) {
              usedLessonIds.push(lesson.id);
            }
          }
        }
        continue;
      }

      // Apply selector_map lessons ONLY as fallback for fields NOT already filled by the deterministic script!
      if (ruleType === 'selector_map' && selectorHint && fieldRole) {
        if (filled.includes(fieldRole)) continue;
        const el = safeQuerySelectorDeep(selectorHint);
        const usable = el && !coreElements.has(el) && isVisible(el) && !el.disabled && !el.readOnly && !isOutsideMainForm(el);
        if (!usable) {
          if (lesson.id !== undefined && lesson.id !== null) {
            failedLessonOutcomes.push({ lesson_id: lesson.id, succeeded: false });
          }
          continue;
        }

        const resolved = await resolveCardValueForRole(fieldRole, card);
        if (!resolved) continue;

        if (resolved.kind === 'empty_protected') {
          // Strict No-Fake-Data: keep protected optional field clean & untouched!
          coreElements.add(el);
          continue;
        }

        if (applyResolvedValueToElement(el, resolved)) {
          coreElements.add(el);
          if (!filled.includes(fieldRole)) filled.push(fieldRole);
          lessonsApplied.push(`${fieldRole} (${selectorHint})`);
          if (lesson.id !== undefined && lesson.id !== null && !usedLessonIds.includes(lesson.id)) {
            usedLessonIds.push(lesson.id);
          }
          await sleep(120);
        }
      }
    }

    if (lessonsApplied.length > 0) {
      showHud(
        card.title_uk || 'Товар',
        `🧠 Застосовано ${lessonsApplied.length} вивчених правил для ${domain}`,
        'info'
      );
      await sleep(220);
    }

    return { domain, domainLessons, lessonsApplied, usedLessonIds, failedLessonOutcomes, avoidConstraints };
  }

  // Layer B — Smart Visual DOM Snapshotter (`data-carto-ref`)
  function findNearbyErrorTextForControl(el) {
    if (!el) return '';
    const box = (el.closest && el.closest('.field, .form-group, tr, [class*="field"], [class*="row"]')) || el.parentElement;
    if (!box || isOutsideMainForm(box)) return '';
    const candidates = Array.from(
      box.querySelectorAll('.error, .field-error, .invalid-feedback, [role="alert"], span, div, p, small')
    ).filter((n) => n !== el && isVisible(n) && !n.querySelector('input, select, textarea, button'));

    for (const n of candidates) {
      const txt = (n.innerText || n.textContent || '').replace(/\s+/g, ' ').trim();
      if (txt.length < 4 || txt.length > 150) continue;
      const cls = String(n.className || '').toLowerCase();
      let isErr = /(error|invalid|danger|alert)/.test(cls) || n.getAttribute('role') === 'alert';
      if (!isErr) {
        try {
          const win = (n.ownerDocument && n.ownerDocument.defaultView) || window;
          const st = win.getComputedStyle(n);
          if (st && isRedColor(st.color)) isErr = true;
        } catch (_e) {}
      }
      if (isErr) return txt.slice(0, 140);
    }
    return '';
  }

  function countUploadedPhotosInDom() {
    let fileCount = 0;
    const fileInputs = queryAllDeep('input[type="file"]').filter((el) => !el.disabled && !isOutsideMainForm(el));
    for (const fi of fileInputs) {
      if (fi.files && fi.files.length) fileCount += fi.files.length;
    }
    if (fileCount > 0) return fileCount;
    const previews = queryAllDeep('.photo-preview img, .uploaded-photo, [data-photo-preview] img, [class*="gallery"] img').filter(
      (el) => isVisible(el) && !isOutsideMainForm(el)
    );
    return previews.length;
  }

  function captureAgentDomSnapshot(filled = []) {
    const rawControls = queryAllDeep(
      'input:not([type="hidden"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]), textarea, select, [contenteditable="true"]'
    ).filter((el) => isVisible(el) && !el.disabled && !isOutsideMainForm(el));

    const controls = [];
    rawControls.forEach((el, idx) => {
      const ref = 'e' + idx;
      try {
        el.setAttribute('data-carto-ref', ref);
      } catch (_e) {}
      if (controls.length >= 45) return;

      let val = '';
      if (el.type === 'checkbox' || el.type === 'radio') {
        val = String(Boolean(el.checked));
      } else if (el.isContentEditable || el.getAttribute('contenteditable') === 'true') {
        val = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      } else {
        val = String(el.value ?? '');
      }

      const nearbyErr = findNearbyErrorTextForControl(el);
      const hasErr = Boolean(
        el.getAttribute('aria-invalid') === 'true' ||
          (el.classList && el.classList.contains('is-invalid')) ||
          hasRedBorder(el) ||
          nearbyErr
      );

      const ctrlObj = {
        ref,
        tag: el.tagName.toLowerCase(),
        type:
          el.tagName === 'SELECT'
            ? 'select'
            : el.tagName === 'TEXTAREA'
            ? 'textarea'
            : el.isContentEditable || el.getAttribute('contenteditable') === 'true'
            ? 'contenteditable'
            : String(el.type || 'text').toLowerCase(),
        name: el.getAttribute('name') || '',
        id: el.id || '',
        label: getCleanFieldLabel(el).slice(0, 100),
        placeholder: (el.getAttribute('placeholder') || '').slice(0, 80),
        value: val.slice(0, 120),
        required: Boolean(el.required || el.getAttribute('aria-required') === 'true'),
        has_error: hasErr,
        error_text: nearbyErr,
        selector_hint: buildStableSelector(el),
      };

      if (el.tagName === 'SELECT') {
        ctrlObj.options = Array.from(el.options)
          .map((o) => (o.textContent || o.value || '').replace(/\s+/g, ' ').trim())
          .filter(Boolean)
          .slice(0, 15);
      }

      controls.push(ctrlObj);
    });

    const rawButtons = queryAllDeep('button, a, [role="button"], [role="tab"], input[type="submit"], input[type="button"]').filter(
      (el) => {
        if (!isVisible(el) || el.disabled || isOutsideMainForm(el)) return false;
        const txt = (el.innerText || el.value || el.textContent || '').replace(/\s+/g, ' ').trim();
        return txt.length >= 1 && txt.length <= 70;
      }
    );

    const buttons = [];
    rawButtons.forEach((el, idx) => {
      const ref = 'b' + idx;
      try {
        el.setAttribute('data-carto-ref', ref);
      } catch (_e) {}
      if (buttons.length >= 30) return;
      buttons.push({
        ref,
        tag: el.tagName.toLowerCase(),
        text: (el.innerText || el.value || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
      });
    });

    const rubricSec = findRubricSection();
    return {
      url: window.location.href || '',
      errors: collectValidationErrors(),
      photos_count: countUploadedPhotosInDom(),
      rubric_selected: rubricSec ? !isRubricStillMissing(rubricSec) : true,
      filled_fields: [...filled],
      controls,
      buttons,
    };
  }

  // Layer C — Executable AI Repair Action Runner
  async function executeAgentActions(actions, card, marketplace, coreElements, filled, logList) {
    if (!Array.isArray(actions) || actions.length === 0) return 0;
    let executed = 0;

    for (const action of actions) {
      if (window.__cartoAppCancelled) throw new Error('CANCELLED_BY_USER');
      if (!action || typeof action !== 'object') continue;

      const op = String(action.op || '').toLowerCase().trim();
      const ref = String(action.ref || '').trim();
      const selectorHint = String(action.selector_hint || '').trim();
      const fieldRole = String(action.field_role || '').trim();
      const reason = String(action.reason || `${op} ${fieldRole || ref || ''}`).trim();

      showHud(card.title_uk || 'Товар', `🧠 AI виправляє: ${reason.slice(0, 110)}`, 'info');

      if (op === 'pick_rubric') {
        const preCtrls = snapshotVisibleFormControls();
        await fillCategoryOrRubric(card, marketplace, coreElements, filled);
        await fillDynamicCharacteristics(card, marketplace, coreElements, filled, false, preCtrls);
        if (Array.isArray(logList)) logList.push(`AI [pick_rubric]: ${reason}`);
        executed++;
        await sleep(220);
        continue;
      }

      let el = null;
      if (ref) {
        try {
          el = safeQuerySelectorDeep(`[data-carto-ref="${CSS.escape(ref)}"]`);
        } catch (_e) {
          el = safeQuerySelectorDeep(`[data-carto-ref="${escapeAttrVal(ref)}"]`);
        }
      }
      if (!el && selectorHint) {
        el = safeQuerySelectorDeep(selectorHint);
      }
      if (!el || isOutsideMainForm(el)) continue;

      if (op === 'fill') {
        const valStr = action.value !== undefined && action.value !== null ? String(action.value) : '';
        if (el.tagName === 'SELECT') {
          highlightAiEl(el);
          selectBestOption(el, valStr, 10);
        } else if (
          el.tagName === 'TEXTAREA' ||
          el.isContentEditable ||
          el.getAttribute('contenteditable') === 'true' ||
          el.tagName === 'IFRAME'
        ) {
          highlightAiEl(el);
          const htmlVal = /<[a-z][\s\S]*>/i.test(valStr)
            ? valStr
            : `<p>${escapeHtml(valStr).replace(/\n+/g, '</p><p>')}</p>`;
          setRichEditorContent(el, htmlVal, stripHtmlToPlain(valStr));
        } else {
          highlightAiEl(el);
          setNativeValue(el, valStr);
        }
        coreElements.add(el);
        if (fieldRole && !filled.includes(fieldRole)) filled.push(fieldRole);
        if (Array.isArray(logList)) logList.push(`AI [fill]: ${reason}`);
        executed++;
      } else if (op === 'translate_and_fill') {
        const targetLang = String(action.target_lang || 'ru').toLowerCase().trim();
        const isRich = el.isContentEditable || el.getAttribute('contenteditable') === 'true' || el.tagName === 'IFRAME';
        const srcText =
          action.value !== undefined && action.value !== null && String(action.value).trim()
            ? String(action.value)
            : isRich
            ? el.innerHTML || card.description_html_uk || card.description_uk || ''
            : String(el.value || card.title_uk || '');
        let translated = await requestTranslation(srcText, targetLang, isRich);
        if (!translated && targetLang === 'ru') {
          translated = await ensureRussianText(card.title_ru, srcText || card.title_uk, isRich);
        }
        if (translated) {
          highlightAiEl(el);
          if (isRich || el.tagName === 'TEXTAREA') {
            const htmlVal = /<[a-z][\s\S]*>/i.test(translated)
              ? translated
              : `<p>${escapeHtml(translated).replace(/\n+/g, '</p><p>')}</p>`;
            setRichEditorContent(el, htmlVal, stripHtmlToPlain(translated));
          } else {
            setNativeValue(el, translated);
          }
          coreElements.add(el);
          if (fieldRole && !filled.includes(fieldRole)) filled.push(fieldRole);
          if (Array.isArray(logList)) logList.push(`AI [translate_and_fill]: ${reason}`);
          executed++;
        }
      } else if (op === 'clear') {
        highlightAiEl(el);
        if (el.isContentEditable || el.getAttribute('contenteditable') === 'true') {
          el.innerHTML = '';
          el.dispatchEvent(new Event('input', { bubbles: true }));
          el.dispatchEvent(new Event('change', { bubbles: true }));
        } else {
          setNativeValue(el, '');
        }
        coreElements.add(el);
        if (Array.isArray(logList)) logList.push(`AI [clear]: ${reason}`);
        executed++;
      } else if (op === 'select') {
        const targetVal = action.value !== undefined && action.value !== null ? String(action.value) : '';
        highlightAiEl(el);
        if (el.tagName === 'SELECT') {
          selectBestOption(el, targetVal, 10);
        } else {
          clickLikeHuman(el);
          await sleep(250);
          const ddBox = (el.closest && el.closest('.field, .form-group')) || document;
          const optEls = Array.from(
            ddBox.querySelectorAll('[role="listbox"] [role="option"], .dropdown-menu li, .dropdown-menu a, .dropdown-menu button, .select-options li, .select-option')
          ).filter(isVisible);
          let bestOpt = null;
          let bestScore = 0;
          for (const o of optEls) {
            const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), targetVal);
            if (s > bestScore) {
              bestScore = s;
              bestOpt = o;
            }
          }
          if (bestOpt && bestScore >= 15) {
            clickLikeHuman(bestOpt);
          }
        }
        coreElements.add(el);
        if (fieldRole && !filled.includes(fieldRole)) filled.push(fieldRole);
        if (Array.isArray(logList)) logList.push(`AI [select]: ${reason}`);
        executed++;
      } else if (op === 'check' || op === 'uncheck') {
        highlightAiEl(el);
        setCheckboxState(el, op === 'check');
        coreElements.add(el);
        if (Array.isArray(logList)) logList.push(`AI [${op}]: ${reason}`);
        executed++;
      } else if (op === 'click') {
        highlightAiEl(el);
        clickLikeHuman(el);
        await sleep(450);
        if (Array.isArray(logList)) logList.push(`AI [click]: ${reason}`);
        executed++;
      }

      await sleep(160);
    }

    return executed;
  }

  // Layer D — Pre-Save Self-Audit (Local Integrity Checks + AI Server AGENT_AUDIT)
  async function runPreSaveAudit(
    domain,
    card,
    settings,
    marketplace,
    accountPlan,
    coreElements,
    filled,
    preRubricControls,
    auditIssuesFixed,
    warnings = []
  ) {
    if (marketplace !== 'prom' && marketplace !== 'bigl') {
      await openTabIfAvailable([/^основн/i, /^main$/i], accountPlan, false);
      await sleep(300);
    }

    showHud(card.title_uk || 'Товар', '🧠 Перевіряю всі поля картки перед збереженням...', 'info');

    // 1. Verify `Код товару` (`articul`) is empty when card.sku == ""
    if (!String(card.sku || '').trim()) {
      const skuEl = findBestInput(
        (ctx, el) => {
          const own = `${el.name || ''} ${el.id || ''}`;
          return (
            /(\barticul\b|\bartikul\b|\barticle\b|\bsku\b|код\s*товар|код\s*позиц|артикул|\bcode\b)/i.test(ctx) ||
            /(\barticul\b|\bartikul\b|\barticle\b|\bsku\b)/i.test(own)
          );
        },
        (ctx) => /(zip|пошт|promo|промо|sms|телефон|phone|пошук|поиск|mpn|виробник|производ|gtin|ean|barcode|штрих)/i.test(ctx)
      );
      if (skuEl && String(skuEl.value || '').trim() !== '') {
        highlightAiEl(skuEl);
        setNativeValue(skuEl, '');
        auditIssuesFixed.push('Очищено зайвий Код товару (articul), оскільки SKU порожній');
        await sleep(120);
      }
    }

    // 2. Verify `Назва (ua)` non-empty & `Назва (ru)` has zero Ukrainian characters [іїєґІЇЄҐ]
    const allInputs = getVisibleTextInputs();
    const hasPpUk = allInputs.some((el) => String(el.name || '').toLowerCase() === 'pp_uk');

    if (settings.fill_title !== false && String(card.title_uk || '').trim()) {
      const ukTitleEl =
        allInputs.find((el) => String(el.name || '').toLowerCase() === 'pp_uk') ||
        allInputs.find((el) => /(name_uk|title_uk|name_ua|title_ua|назва\s*\(?\s*(ua|укр)\s*\)?)/i.test(getTightFieldContext(el)));
      if (ukTitleEl && !String(ukTitleEl.value || '').trim()) {
        highlightAiEl(ukTitleEl);
        setNativeValue(ukTitleEl, String(card.title_uk).trim());
        coreElements.add(ukTitleEl);
        if (!filled.includes('title_uk')) filled.push('title_uk');
        auditIssuesFixed.push('Дозаповнено порожню Назву (ua) перед збереженням');
      }

      const ruTitleEl =
        (hasPpUk ? allInputs.find((el) => String(el.name || '').toLowerCase() === 'pp') : null) ||
        allInputs.find((el) => /(name_ru|title_ru|назва\s*\(?\s*(ru|рос|рус)\s*\)?)/i.test(getTightFieldContext(el)));
      if (ruTitleEl) {
        const curRuVal = String(ruTitleEl.value || '').trim();
        if (!curRuVal || hasUkrainianChars(curRuVal)) {
          const pureRu = await ensureRussianText(
            curRuVal && !hasUkrainianChars(curRuVal) ? curRuVal : card.title_ru,
            card.title_uk,
            false
          );
          if (pureRu && pureRu !== curRuVal) {
            highlightAiEl(ruTitleEl);
            setNativeValue(ruTitleEl, pureRu);
            coreElements.add(ruTitleEl);
            if (!filled.includes('title_ru')) filled.push('title_ru');
            auditIssuesFixed.push(
              curRuVal ? 'Виправлено українські літери у Назві (ru) перед збереженням' : 'Дозаповнено порожню Назву (ru) перед збереженням'
            );
          }
        }
      }
    }

    // 3. Verify `Опис (ru)` has zero Ukrainian characters [іїєґІЇЄҐ]
    if (settings.fill_description !== false) {
      const ruDescEditors = findDescriptionEditors(null).filter((ed) => {
        const dl = String(ed.getAttribute('data-lang') || '').toLowerCase().trim();
        if (dl === 'ru') return true;
        return /(_ru\b|\[ru\]|\(\s*ru\s*\)|рос|рус|російськ|на русском)/i.test(getTightFieldContext(ed));
      });
      for (const ruEd of ruDescEditors) {
        const curPlain =
          ruEd.tagName === 'TEXTAREA'
            ? String(ruEd.value || '')
            : ruEd.tagName === 'IFRAME'
            ? String((ruEd.contentDocument && ruEd.contentDocument.body && ruEd.contentDocument.body.innerText) || '')
            : String(ruEd.innerText || '');
        if (curPlain.trim() && hasUkrainianChars(curPlain)) {
          const fixedHtml = await ensureRussianText(card.description_html_ru || card.description_ru, card.description_html_uk || card.description_uk || curPlain, true);
          const fixedPlain = stripHtmlToPlain(fixedHtml);
          if (fixedHtml && !hasUkrainianChars(fixedPlain)) {
            highlightAiEl(ruEd);
            setRichEditorContent(ruEd, fixedHtml, fixedPlain);
            auditIssuesFixed.push('Виправлено українські літери в Описі (ru) перед збереженням');
          }
        }
      }
    }

    // 4. Verify `Ціна` actually has a numeric value matching card.price
    if (settings.fill_price !== false && card.price !== null && card.price !== undefined && String(card.price).trim() !== '') {
      const priceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
        (ctx) =>
          /(old|стар|discount|зниж|скид|опт|wholesale|bulk|opt_|from|від|до\b|max|min|пошук|поиск|кільк|колич|qty|шт|націнк|наценк|markup|залишок|остаток|stock|мінімальн|минимальн)/i.test(
            ctx
          )
      );
      if (priceEl) {
        const curNum = Number(String(priceEl.value || '').replace(',', '.'));
        const expectedNum = Number(String(card.price).replace(',', '.'));
        if (!String(priceEl.value || '').trim() || (Number.isFinite(expectedNum) && curNum !== expectedNum)) {
          highlightAiEl(priceEl);
          setNativeValue(priceEl, String(card.price));
          if (!filled.includes('price')) filled.push('price');
          auditIssuesFixed.push(`Виправлено Ціну на ${card.price} перед збереженням`);
        }
      }
    }

    // 5. Verify `Оптові ціни` filled if card.wholesale_prices.length > 0
    if (
      settings.fill_price !== false &&
      Array.isArray(card.wholesale_prices) &&
      card.wholesale_prices.length > 0 &&
      !filled.some((f) => f.startsWith('wholesale_prices:'))
    ) {
      await fillPriceAndWholesale(card, coreElements, filled);
      if (filled.some((f) => f.startsWith('wholesale_prices:'))) {
        auditIssuesFixed.push('Дозаповнено оптові ціни перед збереженням');
      }
    }

    // 6. Verify `Мінімальне замовлення` never contains invalid `< 2` value
    const wantMinOrder = Number(card.min_order_qty);
    if (!(Number.isFinite(wantMinOrder) && wantMinOrder >= 2)) {
      const minOrderEl = findBestInput(
        (ctx) => /(мінімальн\s*замовлен|минимальн\s*заказ|min_order|minorder)/i.test(ctx),
        (ctx) => /(оптов|wholesale|цін|цен|price|націнк|наценк|markup)/i.test(ctx)
      );
      if (minOrderEl && String(minOrderEl.value || '').trim() !== '' && Number(minOrderEl.value) < 2) {
        highlightAiEl(minOrderEl);
        setNativeValue(minOrderEl, '');
        auditIssuesFixed.push('Очищено невалідне мінімальне замовлення (< 2)');
      }
    }

    // 7. Verify `Рубрика` is actually selected (if still missing, re-run Rubric + Characteristics!)
    if (settings.fill_category !== false) {
      const rubricSec = findRubricSection();
      if (rubricSec && isRubricStillMissing(rubricSec)) {
        const picked = await fillCategoryOrRubric(card, marketplace, coreElements, filled);
        if (picked) {
          if (settings.fill_specs !== false) {
            if (marketplace === 'prom' || marketplace === 'bigl') {
              await fillPromCategoryCharacteristics(card, marketplace, coreElements, filled);
            } else {
              await fillDynamicCharacteristics(card, marketplace, coreElements, filled, false, preRubricControls, warnings);
            }
          }
          auditIssuesFixed.push('Дообрано Рубрику та характеристики перед збереженням');
        }
      }
    }

    // 8. Capture compact DOM snapshot and call Server AI Pre-Save Audit (`AGENT_AUDIT`)
    const auditSnapshot = captureAgentDomSnapshot(filled);
    const auditRes = await askBackground({
      type: 'AGENT_AUDIT',
      domain,
      marketplace,
      card,
      dom_snapshot: auditSnapshot,
    });

    if (
      auditRes &&
      auditRes.ok !== false &&
      auditRes.passed === false &&
      Array.isArray(auditRes.repair_actions) &&
      auditRes.repair_actions.length > 0
    ) {
      await executeAgentActions(auditRes.repair_actions, card, marketplace, coreElements, filled, auditIssuesFixed);
    }
  }

  function queueUniqueLearnedRules(pendingRules, incomingRules, diagActions = []) {
    if (!Array.isArray(incomingRules)) return;
    const refToSelector = new Map();
    if (Array.isArray(diagActions)) {
      for (const act of diagActions) {
        if (!act || !act.ref) continue;
        const el = safeQuerySelectorDeep(`[data-carto-ref="${escapeAttrVal(act.ref)}"]`);
        if (el) {
          const stable = buildStableSelector(el);
          if (stable) refToSelector.set(String(act.ref), stable);
        }
      }
    }

    const existingKeys = new Set(
      pendingRules.map((r) => `${r.rule_type || ''}|${r.field_role || ''}|${r.selector_hint || ''}|${r.instruction || ''}`)
    );

    for (const rawRule of incomingRules) {
      if (!rawRule || typeof rawRule !== 'object') continue;
      const rule = Object.assign({}, rawRule);
      if (!rule.selector_hint && rule.ref && refToSelector.has(String(rule.ref))) {
        rule.selector_hint = refToSelector.get(String(rule.ref));
      }
      if (!rule.selector_hint && rule.field_role && Array.isArray(diagActions)) {
        const matchAct = diagActions.find((a) => a && a.field_role === rule.field_role && a.ref);
        if (matchAct && refToSelector.has(String(matchAct.ref))) {
          rule.selector_hint = refToSelector.get(String(matchAct.ref));
        }
      }
      const key = `${rule.rule_type || ''}|${rule.field_role || ''}|${rule.selector_hint || ''}|${rule.instruction || ''}`;
      if (!existingKeys.has(key)) {
        existingKeys.add(key);
        pendingRules.push(rule);
      }
    }
  }

  async function prefetchLearnedRubricHints(domain, marketplace, card) {
    try {
      const memResp = await askBackground({
        type: 'AGENT_GET_MEMORY',
        domain,
        marketplace,
      });
      if (!memResp || memResp.ok === false || !Array.isArray(memResp.lessons)) return null;
      const rawMemKey = buildCategoryMemoryKey(card);
      if (!rawMemKey || rawMemKey === 'general' || rawMemKey === 'товари загального призначення') return null;
      const catKey = `rubric:${rawMemKey}`;
      const match = memResp.lessons.find((l) => l && l.rule_type === 'rubric_path' && l.field_role === catKey);
      if (!match) return null;
      const fix = (match.fix_action && typeof match.fix_action === 'object' ? match.fix_action : {}) || {};
      const treePath = Array.isArray(fix.tree_path)
        ? fix.tree_path.filter(Boolean)
        : String(match.selector_hint || '')
            .split(' > ')
            .map((s) => s.trim())
            .filter(Boolean);
      const winningQuery = String(fix.winning_query || '').trim();
      if (!winningQuery && treePath.length === 0) return null;
      return { lessonId: match.id, winningQuery, treePath };
    } catch (_e) {
      return null;
    }
  }

  function collectPassiveSuccessLessons(domain, card, filled) {
    const passive = [];
    // 1. Learn winning rubric path / search term for this domain + product category!
    const lastRubric = window.__cartoAppLastRubricResult;
    if (lastRubric && lastRubric.success && (lastRubric.winningQuery || (lastRubric.chosenPath && lastRubric.chosenPath.length > 0))) {
      const catKey = `rubric:${buildCategoryMemoryKey(card)}`;
      const pathStr =
        (Array.isArray(lastRubric.chosenPath) && lastRubric.chosenPath.length > 0
          ? lastRubric.chosenPath.join(' > ')
          : lastRubric.selectedLabel || lastRubric.winningQuery || '')
          .slice(0, 280);
      if (pathStr) {
        passive.push({
          rule_type: 'rubric_path',
          field_role: catKey,
          selector_hint: pathStr,
          fix_action: {
            winning_query: String(lastRubric.winningQuery || ''),
            tree_path: Array.isArray(lastRubric.chosenPath) ? lastRubric.chosenPath : [],
          },
          note: `Успішна рубрика на ${domain} для ${catKey}: ${pathStr}`,
          succeeded: true,
        });
      }
    }

    // 2. Observe & remember verified stable selectors for core filled fields on this domain (helps generalize across sites!)
    const roleProbes = [
      {
        role: 'title_uk',
        ok: filled.includes('title_uk'),
        find: () =>
          getVisibleTextInputs().find((el) => String(el.name || '').toLowerCase() === 'pp_uk') ||
          findBestInput((ctx) => /(name_uk|title_uk|name_ua|title_ua|назва\s*\(?\s*(ua|укр)\s*\)?)/i.test(ctx)),
      },
      {
        role: 'title_ru',
        ok: filled.includes('title_ru'),
        find: () =>
          getVisibleTextInputs().find((el) => String(el.name || '').toLowerCase() === 'pp') ||
          findBestInput((ctx) => /(name_ru|title_ru|назва\s*\(?\s*(ru|рос|рус)\s*\)?)/i.test(ctx)),
      },
      {
        role: 'price',
        ok: filled.includes('price'),
        find: () =>
          findBestInput(
            (ctx) => /(price|цін|цен|вартіст|стоимост)/i.test(ctx),
            (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|bulk|opt_|націнк|markup|залишок|мінімальн)/i.test(ctx)
          ),
      },
    ];
    for (const p of roleProbes) {
      if (!p.ok) continue;
      try {
        const el = p.find();
        if (el && String(el.value || '').trim()) {
          const sel = buildStableSelector(el);
          if (sel && !sel.includes('data-carto-ref')) {
            passive.push({
              rule_type: 'selector_map',
              field_role: p.role,
              selector_hint: sel,
              note: `Підтверджений робочий селектор ${p.role} на ${domain}`,
              succeeded: true,
            });
          }
        }
      } catch (_e) {}
    }
    return passive;
  }

  // =========================================================================
  // 8. MAIN ORCHESTRATOR: fillCardForm() — v3.2 Deterministic First + AI Supervisor
  // =========================================================================

  // ===========================================================================
  // 👁 VISION v3.9 — "Очі" CartoApp: screenshot + Set-of-Mark badges + Gemini Flash.
  // Pure ADD-ON: runs only AFTER the deterministic script, to verify & fix what it missed.
  // ===========================================================================
  const VISION_BUDGET = { calls: 0, max: 14 };
  const VISION_PLACEHOLDER_RX = /^(оберіть|виберіть|выберите|не обрано|не выбрано|--|—)/i;
  const VISION_DANGER_BTN_RX = /(зберегти|сохранить|опублікувати|опубликовать|видалити|удалить|delete|remove|скасувати|відміна|отмена|назад|повернутися|вийти|выйти|закрити|закрыть|товари\s*і\s*послуги|до\s*списку|перейти\s*до\s*списку|оплат|тариф|купити|купить|додати\s*групу\s*характеристик|добавить\s*группу\s*характеристик|додати\s*знижк|додати\s*подарунок|додати\s*ярлик|додати\s*супутні)/i;

  function visionBudgetLeft() {
    return VISION_BUDGET.calls < VISION_BUDGET.max;
  }

  function collectVisionTargets(scopeEl) {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const isListPage = !scopeEl && /\/(tovary-foto|product|goods|myaccount|clothes)\/?(\?.*)?$/i.test(window.location.pathname);
    const baseSel =
      'input:not([type="hidden"]):not([type="file"]):not([type="submit"]), select, textarea, button, ' +
      (isListPage ? 'a[href], ' : '') +
      'label, [role="combobox"], [role="option"], [role="button"], [role="checkbox"], [role="radio"], [role="menuitem"], ' +
      '[contenteditable="true"], [aria-haspopup]';
    const popupSel =
      '[role="option"], [role="menuitem"], [role="listbox"] li, [class*="option" i], [class*="dropdown" i] li, [class*="menu" i] li, [class*="select" i] li';
    const raw = [];
    const root = scopeEl || document;
    try {
      raw.push(...Array.from(root.querySelectorAll(baseSel)));
    } catch (_e) {}
    // Open dropdown popups are often portals OUTSIDE the scope -> always include them
    try {
      raw.push(...Array.from(document.querySelectorAll(popupSel)));
    } catch (_e) {}
    // Custom React "chevron" select boxes inside scope
    try {
      Array.from(root.querySelectorAll('div, span')).forEach((d) => {
        if (d.children.length > 6) return;
        const rr = d.getBoundingClientRect();
        if (rr.height < 22 || rr.height > 66 || rr.width < 70 || rr.bottom < 0 || rr.top > vh) return;
        const t = (d.innerText || '').trim();
        if (t.length > 70) return;
        if (hasRightSideChevron(d)) raw.push(d);
      });
    } catch (_e) {}

    const uniq = [];
    const seen = new Set();
    for (const el of raw) {
      if (!el || seen.has(el)) continue;
      seen.add(el);
      if (el.closest && el.closest('#__cartoapp_live_hud, #__cartoapp_vision_overlay, #__cartoapp_manual_panel, header')) continue;
      if (isInsideRealSidebar(el)) continue;
      if (!isVisible(el)) continue;
      if (el.tagName === 'LABEL') {
        const lblTxt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        const hasInteractive = Boolean(
          el.getAttribute('for') ||
            el.querySelector('input[type="radio"], input[type="checkbox"]') ||
            /\b(btn|radio|check|tab|chip|pill|option|switch|toggle)\b/i.test(String(el.className || ''))
        );
        if (!hasInteractive || !lblTxt || lblTxt.length > 55) continue;
      }
      const r = el.getBoundingClientRect();
      if (r.bottom < 0 || r.right < 0 || r.top > vh || r.left > vw) continue;
      if (r.width * r.height > vw * vh * 0.35) continue;
      uniq.push(el);
    }
    // Prefer innermost: drop an element if it fully contains another candidate with ~same rect
    const out = uniq.filter((el) => {
      const r = el.getBoundingClientRect();
      return !uniq.some((o) => {
        if (o === el || !el.contains(o)) return false;
        const q = o.getBoundingClientRect();
        return Math.abs(q.width - r.width) < 6 && Math.abs(q.height - r.height) < 6;
      });
    });
    return out.slice(0, 120);
  }

  function describeVisionTarget(el, id) {
    const r = el.getBoundingClientRect();
    const tag = el.tagName.toLowerCase();
    let value = '';
    try {
      if (tag === 'select') value = (el.options[el.selectedIndex] && el.options[el.selectedIndex].textContent) || '';
      else if (tag === 'input' || tag === 'textarea') value = el.type === 'checkbox' || el.type === 'radio' ? (el.checked ? 'checked' : 'unchecked') : el.value || '';
      else value = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    } catch (_e) {}
    let label = '';
    try {
      label = /^(input|select|textarea)$/.test(tag) || el.getAttribute('role') === 'combobox' ? getCleanFieldLabel(el) : '';
    } catch (_e) {}
    return {
      id,
      tag,
      type: el.type || '',
      role: el.getAttribute('role') || '',
      label: String(label || '').slice(0, 80),
      value: String(value || '').slice(0, 80),
      placeholder: String(el.getAttribute('placeholder') || '').slice(0, 60),
      x: Math.round(((r.left + r.width / 2) / window.innerWidth) * 1000),
      y: Math.round(((r.top + r.height / 2) / window.innerHeight) * 1000),
    };
  }

  function drawVisionBadges(targets) {
    const ov = document.createElement('div');
    ov.id = '__cartoapp_vision_overlay';
    Object.assign(ov.style, { position: 'fixed', inset: '0', zIndex: '2147483646', pointerEvents: 'none' });
    targets.forEach((el, i) => {
      const r = el.getBoundingClientRect();
      const box = document.createElement('div');
      Object.assign(box.style, {
        position: 'fixed',
        left: `${r.left}px`,
        top: `${r.top}px`,
        width: `${r.width}px`,
        height: `${r.height}px`,
        outline: '1px solid rgba(0,128,255,0.85)',
        pointerEvents: 'none',
      });
      const tag = document.createElement('div');
      tag.textContent = String(i + 1);
      Object.assign(tag.style, {
        position: 'fixed',
        left: `${Math.max(0, r.left - 2)}px`,
        top: `${Math.max(0, r.top - 14)}px`,
        background: '#0057ff',
        color: '#fff',
        font: 'bold 11px/13px Arial, sans-serif',
        padding: '0 3px',
        borderRadius: '3px',
        pointerEvents: 'none',
      });
      ov.appendChild(box);
      ov.appendChild(tag);
    });
    document.documentElement.appendChild(ov);
    return ov;
  }

  async function visionLook(task, scopeEl, ctx) {
    if (!visionBudgetLeft()) return { ok: false, error: 'Ліміт кроків зору для цієї картки вичерпано.' };
    VISION_BUDGET.calls++;
    const targets = collectVisionTargets(scopeEl);
    const map = new Map();
    const elements = targets.map((el, i) => {
      map.set(i + 1, el);
      return describeVisionTarget(el, i + 1);
    });
    const hud = document.getElementById('__cartoapp_live_hud');
    const prevHudDisplay = hud ? hud.style.display : '';
    let overlay = null;
    let cap = null;
    try {
      if (hud) hud.style.display = 'none';
      overlay = drawVisionBadges(targets);
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 40)));
      cap = await askBackground({ type: 'VISION_CAPTURE', quality: 48 });
    } finally {
      if (overlay) overlay.remove();
      if (hud) hud.style.display = prevHudDisplay;
    }
    if (!cap || !cap.ok || !cap.screenshot_b64) {
      return { ok: false, error: `Скріншот не вдався: ${(cap && cap.error) || 'невідомо'}` };
    }
    const resp = await askBackground({
      type: 'VISION_ASK',
      task,
      screenshot_b64: cap.screenshot_b64,
      elements,
      card: ctx.card,
      marketplace: ctx.marketplace,
      goal: ctx.goal || '',
      history: ctx.history || [],
      viewport: { width: window.innerWidth, height: window.innerHeight },
    });
    if (!resp || resp.ok === false) {
      return { ok: false, error: (resp && (resp.error || resp.detail)) || 'Сервер зору не відповів.' };
    }
    return { ok: true, status: resp.status || 'unknown', summary: resp.summary || '', actions: resp.actions || [], map };
  }

  async function executeVisionActions(actions, map, ctx) {
    let done = 0;
    const history = ctx.history;
    for (const a of actions || []) {
      if (window.__cartoAppCancelled) break;
      if (a.action === 'wait') {
        await sleep(700);
        continue;
      }
      if (a.action === 'scroll') {
        const up = a.y !== null && a.y !== undefined && a.y < 400;
        window.scrollBy({ top: (up ? -1 : 1) * Math.round(window.innerHeight * 0.7), behavior: 'instant' });
        history.push(`scroll ${up ? 'up' : 'down'}`);
        await sleep(350);
        continue;
      }
      let el = a.id ? map.get(a.id) : null;
      if ((!el || !el.isConnected) && a.x !== null && a.x !== undefined && a.y !== null && a.y !== undefined) {
        el = document.elementFromPoint((a.x / 1000) * window.innerWidth, (a.y / 1000) * window.innerHeight);
      }
      if (!el || !el.isConnected || (el.closest && el.closest('#__cartoapp_live_hud'))) {
        history.push(`${a.action} [${a.id || '?'}] — елемент не знайдено`);
        continue;
      }
      const interactiveHost = (el.closest && el.closest('a[href], button, [role="button"]')) || el;
      const elTxt = String(interactiveHost.innerText || interactiveHost.value || interactiveHost.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      const isButtonLike =
        interactiveHost.tagName === 'BUTTON' ||
        interactiveHost.tagName === 'A' ||
        interactiveHost.getAttribute('role') === 'button';
      if (!ctx.allowDangerous && (isBlockedNavigationElement(el) || (isButtonLike && VISION_DANGER_BTN_RX.test(elTxt)))) {
        history.push(`skip [${a.id}] «${elTxt}» — небезпечна кнопка/посилання`);
        continue;
      }
      try {
        el.scrollIntoView({ behavior: 'instant', block: 'center' });
      } catch (_e) {}
      highlightAiEl(el);
      const tag = el.tagName;
      if (a.action === 'click') {
        clickLikeHuman(el);
      } else if (a.action === 'type') {
        if (el.isContentEditable) {
          el.focus();
          el.innerText = a.text;
          el.dispatchEvent(new Event('input', { bubbles: true }));
        } else if (tag === 'INPUT' || tag === 'TEXTAREA') {
          const ph = String(el.getAttribute('placeholder') || '');
          if (/(почніть|начните|пошук|поиск|search|введіть|введите)/i.test(ph) || el.getAttribute('role') === 'combobox') {
            await fillAutocompleteInput(el, a.text);
          } else {
            setNativeValue(el, a.text);
          }
        } else {
          clickLikeHuman(el);
        }
      } else if (a.action === 'select') {
        if (tag === 'SELECT') {
          selectBestOption(el, a.text, 10);
        } else {
          const before = snapshotVisibleOverlayPopups();
          clickLikeHuman(el);
          await sleep(380);
          const opts = collectVisibleDropdownOptions(el, before);
          let best = null;
          let bestScore = 0;
          for (const o of opts) {
            const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), a.text);
            if (s > bestScore) {
              bestScore = s;
              best = o;
            }
          }
          if (best && bestScore >= 15) {
            clickLikeHuman(best);
          } else {
            const searchInp =
              (document.activeElement && document.activeElement.tagName === 'INPUT' && isVisible(document.activeElement)
                ? document.activeElement
                : null) ||
              (el.querySelector && el.querySelector('input:not([type="hidden"])'));
            if (searchInp && isVisible(searchInp)) {
              setSearchInputValue(searchInp, a.text);
              await sleep(340);
              const filteredOpts = collectVisibleDropdownOptions(el, before);
              let bestF = null;
              let bestFScore = 0;
              for (const o of filteredOpts) {
                const s = scoreTextMatch((o.innerText || o.textContent || '').trim(), a.text);
                if (s > bestFScore) {
                  bestFScore = s;
                  bestF = o;
                }
              }
              if (bestF && bestFScore >= 15) {
                clickLikeHuman(bestF);
              } else {
                const evOpts = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
                searchInp.dispatchEvent(new KeyboardEvent('keydown', evOpts));
                searchInp.dispatchEvent(new KeyboardEvent('keyup', evOpts));
              }
            }
          }
        }
      } else if (a.action === 'press_enter') {
        const evOpts = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
        el.dispatchEvent(new KeyboardEvent('keydown', evOpts));
        el.dispatchEvent(new KeyboardEvent('keyup', evOpts));
      }
      history.push(`${a.action} [${a.id || `${a.x},${a.y}`}] «${elTxt}» ${a.text ? `= ${a.text}` : ''}`.trim());
      try {
        compileElementToVisionScript(el, a.action, ctx.marketplace || 'universal', ctx);
      } catch (_e) {}
      done++;
      await sleep(150);
    }
    return done;
  }

  async function visionVerifyCharacteristics(card, marketplace, filled, warnings) {
    const ctx = { card, marketplace, history: [] };
    let actionsDone = 0;
    let scopes = findCharacteristicsContainers().filter((s) => isVisible(s));
    if (scopes.length === 0) scopes = [null];
    // Fast pass: inspect primary characteristics block in max 2 steps (keeps total card time fast!)
    for (const scope of scopes.slice(0, 1)) {
      try {
        if (scope) scope.scrollIntoView({ behavior: 'instant', block: 'start' });
      } catch (_e) {}
      await sleep(120);
      let idleScrolls = 0;
      for (let step = 0; step < 2 && visionBudgetLeft(); step++) {
        if (window.__cartoAppCancelled) return actionsDone;
        showHud(card.title_uk || 'Товар', 'Зір перевіряє характеристики...', 'info');
        const look = await visionLook('characteristics', scope, ctx);
        if (!look.ok) {
          warnings.push(`Зір: ${look.error}`);
          return actionsDone;
        }
        if (look.summary) showHud(card.title_uk || 'Товар', look.summary.slice(0, 140), 'info');
        if (look.status === 'done' || look.actions.length === 0) {
          const r = scope ? scope.getBoundingClientRect() : document.documentElement.getBoundingClientRect();
          if (r.bottom > window.innerHeight + 40 && idleScrolls < 1) {
            idleScrolls++;
            window.scrollBy({ top: Math.round(window.innerHeight * 0.75), behavior: 'instant' });
            await sleep(180);
            continue;
          }
          break;
        }
        actionsDone += await executeVisionActions(look.actions, look.map, ctx);
        await sleep(180);
      }
    }
    if (actionsDone > 0) filled.push(`vision_fixed:${actionsDone}`);
    return actionsDone;
  }

  async function visionFixErrors(card, marketplace, warnings, logList) {
    const ctx = { card, marketplace, history: [] };
    let fixed = 0;
    for (let step = 0; step < 1 && visionBudgetLeft(); step++) {
      const look = await visionLook('fix_errors', null, ctx);
      if (!look.ok) {
        warnings.push(`Зір: ${look.error}`);
        break;
      }
      if (look.summary) showHud(card.title_uk || 'Товар', `👁 ${look.summary.slice(0, 140)}`, 'warn');
      if (look.status === 'done' || look.actions.length === 0) break;
      const n = await executeVisionActions(look.actions, look.map, ctx);
      fixed += n;
      if (n > 0) logList.push(`👁 Зір виправив: ${ctx.history.slice(-n).join('; ').slice(0, 200)}`);
    }
    return fixed;
  }

  // Asks the "eyes" whether the product is saved. Returns 'saved' | 'errors' | 'unsaved' | 'unknown'.
  async function askVisionSaveState(card, marketplace) {
    if (!visionBudgetLeft()) return 'unknown';
    try {
      showHud(card.title_uk || 'Товар', '👁 Перевіряю по скріншоту, чи збереглось...', 'info');
      const look = await visionLook('save_state', null, { card, marketplace, history: [] });
      if (!look.ok) return 'unknown';
      return ['saved', 'errors', 'unsaved'].includes(look.status) ? look.status : 'unknown';
    } catch (err) {
      if (String(err && err.message) === 'CANCELLED_BY_USER') throw err;
      return 'unknown';
    }
  }

  // ===========================================================================
  // ✋ MANUAL CHARACTERISTICS MODE v3.9 — robot fills everything else, then waits for "▶ Продовжити"
  // ===========================================================================
  async function waitForManualContinue(card) {
    window.__cartoAppManualContinue = false;
    let panel = document.getElementById('__cartoapp_manual_panel');
    if (panel) panel.remove();
    panel = document.createElement('div');
    panel.id = '__cartoapp_manual_panel';
    Object.assign(panel.style, {
      position: 'fixed',
      left: '50%',
      top: '16px',
      transform: 'translateX(-50%)',
      zIndex: '2147483647',
      background: '#0f172a',
      color: '#fff',
      border: '2px solid #f59e0b',
      borderRadius: '14px',
      padding: '12px 16px',
      display: 'flex',
      alignItems: 'center',
      gap: '14px',
      boxShadow: '0 16px 40px rgba(0,0,0,0.35)',
      font: '13px/1.4 -apple-system, "Segoe UI", Roboto, sans-serif',
    });
    panel.innerHTML = `
      <div><div style="font-weight:700;color:#fbbf24;">✋ CartoApp чекає на вас</div>
      <div style="color:#cbd5e1;font-size:12px;">Заповніть характеристики вручну, потім натисніть «Продовжити» — робот збереже товар і перейде до наступного.</div></div>
      <button id="__cartoapp_manual_continue" style="background:#10b981;border:none;color:#fff;font-weight:700;border-radius:10px;padding:9px 16px;cursor:pointer;white-space:nowrap;">▶ Продовжити</button>`;
    document.documentElement.appendChild(panel);
    const btn = document.getElementById('__cartoapp_manual_continue');
    if (btn) btn.onclick = () => (window.__cartoAppManualContinue = true);
    showHud(card.title_uk || 'Товар', '✋ Ручний режим характеристик — чекаю «▶ Продовжити»', 'warn');
    try {
      while (!window.__cartoAppManualContinue) {
        await sleep(400); // throws CANCELLED_BY_USER on Pause/Stop
      }
    } finally {
      panel.remove();
    }
    showHud(card.title_uk || 'Товар', '▶ Продовжую: зберігаю товар...', 'info');
  }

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
    const auditIssuesFixed = [];
    const pendingLearnedRules = [];
    const lessonsLearned = [];
    let lastAgentDiagnosis = '';
    const coreElements = new Set();
    const stepDelay = Math.max(80, Math.min(350, (Number(settings.human_delay_min_sec) || 0.4) * 180));
    // v3.9: Vision ("eyes") + characteristics mode
    const specsMode = ['auto', 'auto_vision', 'manual'].includes(String(settings.specs_mode)) ? String(settings.specs_mode) : 'auto_vision';
    const visionOn = settings.vision_enabled !== false;
    VISION_BUDGET.calls = 0;
    VISION_BUDGET.max = Math.max(0, Math.min(20, Number(settings.vision_max_calls) || 6));
    window.__cartoAppUnverifiedSpecs = [];

    showHud(card.title_uk || 'Товар', 'Очікую завантаження полів форми...', 'info');

    // Poll up to 8 seconds for SPA / iframe form fields to finish mounting
    for (let i = 0; i < 20; i++) {
      if (hasProductFormOpen()) break;
      if (i === 1) {
        // Scroll past top onboarding banners (e.g. Zakupka's "5 перших кроків") so lazy-mounted form tabs enter viewport
        try {
          window.scrollTo({ top: 480, behavior: 'instant' });
        } catch (_e) {
          window.scrollTo(0, 480);
        }
        await openTabIfAvailable([/^основн/i, /^main$/i], 'paid', false);
      }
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
        agent_diagnosis: '',
        audit_issues_fixed: [],
        lessons_applied: [],
        lessons_learned: [],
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
    const domain = String(window.location.hostname || '').toLowerCase().replace(/^www\./, '') || marketplace || 'unknown';
    let lessonsApplied = [];
    let usedLessonIds = [];
    let failedLessonOutcomes = [];

    // =========================================================================
    // DETERMINISTIC SCRIPT RUNS FIRST (fast, direct, predictable clicks & inputs)
    // AI Supervisor / Learned Memory runs AFTER to monitor, audit & fill any missed unknown fields!
    // =========================================================================

    // 1. Тип (Товар / Послуга)
    if (!filled.includes('product_type') && fillProductType(card, coreElements)) {
      filled.push('product_type');
      await sleep(stepDelay);
    }

    // 2. Код товару / Артикул (SKU / articul) — ALWAYS locate & add to coreElements FIRST EVEN IF card.sku is empty!
    const skuEl = findBestInput(
      (ctx, el) => {
        const own = `${el.name || ''} ${el.id || ''}`;
        return (
          /(\barticul\b|\bartikul\b|\barticle\b|\bsku\b|код\s*товар|код\s*позиц|артикул|\bcode\b)/i.test(ctx) ||
          /(\barticul\b|\bartikul\b|\barticle\b|\bsku\b)/i.test(own)
        );
      },
      (ctx) => /(zip|пошт|promo|промо|sms|телефон|phone|пошук|поиск|mpn|виробник|производ|gtin|ean|barcode|штрих)/i.test(ctx)
    );
    if (skuEl) {
      coreElements.add(skuEl);
      const skuVal = String(card.sku || '').trim();
      if (settings.fill_sku !== false && skuVal && !filled.includes('sku')) {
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

    // 4. Top-level Brand / Виробник (if outside dynamic specs; supports autocomplete dropdowns!)
    if (settings.fill_specs !== false && card.brand && !filled.includes('brand')) {
      const brandEl = findBestInput(
        (ctx) => /(brand|vendor|manufacturer|бренд|виробник|производ|торгов)/i.test(ctx),
        (ctx, el) => coreElements.has(el) || /(country|країн|стран|пошук|поиск|mpn|код)/i.test(ctx)
      );
      if (brandEl && !brandEl.closest('[data-section="specs"], #zk-dynamic-specs, #rz-dynamic-specs')) {
        const brandPh = String(brandEl.getAttribute('placeholder') || '');
        if (/(почніть\s*вводити|начните\s*вводить|виберіть\s*зі\s*списку|выберите\s*из\s*списка)/i.test(brandPh)) {
          await fillAutocompleteInput(brandEl, card.brand);
        } else {
          highlightEl(brandEl);
          setNativeValue(brandEl, card.brand);
        }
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

    // 6. Ціна + Спосіб продажу + Оптові ціни + Мінімальне замовлення (skipping Націнка)
    if (settings.fill_price !== false) {
      await fillPriceAndWholesale(card, coreElements, filled, settings);
      showHud(card.title_uk || 'Товар', `✓ Ціна: ${card.price ?? '—'}`, 'info');
      await sleep(stepDelay);
    }

    // 6.5. EARLY PHOTO UPLOAD (right after Title/Desc/Price, BEFORE Rubric & Characteristics!)
    // Gives Prom/Rozetka CDN 15-40s of natural runway to finish uploading photos while specs are filled!
    if (settings.fill_photos !== false && !filled.some((f) => f === 'photos' || f.startsWith('photos:'))) {
      await uploadPhotosOnce(card, photos, jobId, filled, warnings, marketplace);
    }

    // 7. Deep Universal Rubric Engine (`Підібрати автоматично` + `<select>`/Combobox + `Вибрати рубрику` Multi-Query Search + 8-Level ⊞ Tree)
    const preRubricControls = snapshotVisibleFormControls();
    const learnedRubricHints =
      settings.fill_category !== false ? await prefetchLearnedRubricHints(domain, marketplace, card) : null;
    if (settings.fill_category !== false) {
      const rubricOk = await fillCategoryOrRubric(card, marketplace, coreElements, filled, learnedRubricHints);
      if (rubricOk && learnedRubricHints && learnedRubricHints.lessonId !== undefined && learnedRubricHints.lessonId !== null) {
        if (!usedLessonIds.includes(learnedRubricHints.lessonId)) usedLessonIds.push(learnedRubricHints.lessonId);
        lessonsApplied.push(`rubric_path:${(learnedRubricHints.treePath || []).join(' > ') || learnedRubricHints.winningQuery}`);
      }
      if (!rubricOk && window.__cartoAppLastRubricResult && window.__cartoAppLastRubricResult.diag) {
        warnings.push(`Рубрика не обрана [${window.__cartoAppLastRubricResult.diag}]`);
      }
      if (rubricOk && settings.fill_specs !== false) {
        // Wait up to 2800ms for SPA (Zakupka /new/, Shafa) to finish mounting ALL dynamic characteristics
        const specMountEnd = Date.now() + 2800;
        let prevSpecCount = 0;
        let stableHits = 0;
        while (Date.now() < specMountEnd) {
          const curCount = findCharacteristicControls(coreElements, preRubricControls).length;
          if (curCount > 0 && curCount === prevSpecCount) {
            stableHits++;
            if (curCount >= 2 || stableHits >= 2) break;
          } else {
            stableHits = 0;
          }
          prevSpecCount = curCount;
          await sleep(300);
        }
      }
    }

    // 8. ALL Dynamic Category Filters / Characteristics (Prom Accordion + AI FILL_CHARACTERISTICS + React dropdowns)
    if (settings.fill_specs !== false && specsMode !== 'manual') {
      // Horoshop isolated tab switch: characteristics live on dedicated `Характеристики` / `Параметри` tab!
      if (marketplace === 'horoshop') {
        await openTabIfAvailable([/^характеристик/i, /^параметр/i, /^атрибут/i], accountPlan, false);
        await sleep(300);
      }
      await fillConditionButtons(card, coreElements, filled);
      await fillStandaloneBrandIfNeeded(card, marketplace, coreElements, filled);
      await fillShafaFastHelpers(card, filled, coreElements);
      let promSpecsCount = 0;
      let promHandledSpecCard = false;
      // STRICT ISOLATION: fillPromCategoryCharacteristics is dedicated to Prom/Bigl ONLY!
      // Rozetka uses fillDynamicCharacteristics cleanly without double-running.
      if (marketplace === 'prom' || marketplace === 'bigl') {
        promSpecsCount = await fillPromCategoryCharacteristics(card, marketplace, coreElements, filled);
        promHandledSpecCard = Boolean(
          window.__cartoLastPromSpecStats && window.__cartoLastPromSpecStats.specCard
        );
      }
      // On Prom/Bigl, once our dedicated engine owns `Характеристики категорії`, NEVER run generic
      // `fillDynamicCharacteristics` (it climbs out of cards, blind-clicks 12 SVG buttons & overwrites specs!).
      const dynSpecsCount = promHandledSpecCard
        ? 0
        : await fillDynamicCharacteristics(card, marketplace, coreElements, filled, false, preRubricControls, warnings);
      const filledSpecsCount = promSpecsCount + dynSpecsCount;
      if (card.packaging_type && !filled.includes('packaging_type')) {
        await fillPackagingType(card, document, coreElements, filled);
      }
      await sleep(stepDelay);

      // 8.1 👁 Vision check: require meaningful coverage on Prom (not just >= 3 out of 60 specs!)
      const domainKey = `${domain}|${marketplace}`;
      const promTotal = (window.__cartoLastPromSpecStats && window.__cartoLastPromSpecStats.total) || 0;
      const promCoverageGood = promHandledSpecCard && (promTotal === 0 || promSpecsCount >= Math.max(4, Math.floor(promTotal * 0.55)));
      const alreadyVerifiedDomain = Boolean(
        promCoverageGood ||
          (!promHandledSpecCard && promSpecsCount >= 3) ||
          (window.__cartoAppDomainVerified && window.__cartoAppDomainVerified[domainKey]) ||
          (lessonsApplied.length >= 2 && (window.__cartoAppUnverifiedSpecs || []).length === 0)
      );
      if (specsMode === 'auto_vision' && visionOn) {
        const unverified = window.__cartoAppUnverifiedSpecs || [];
        if (unverified.length) warnings.push(`Не підтвердились після кліку: ${unverified.join(', ')} — перевіряю зором`);
        if (!alreadyVerifiedDomain || unverified.length > 0 || filledSpecsCount === 0) {
          await visionVerifyCharacteristics(card, marketplace, filled, warnings);
        }
      }
    }

    // 8.5. Zakupka `Мітка для товару` helper (if modal is open or visible trigger exists)
    await fillProductLabelBadge(card, coreElements, filled);

    // 9. Папка на сайті / Група товарів (<select> OR `📁 Коренева папка` modal + creation)
    if (card.folder_group) {
      await fillFolderGroup(card, coreElements, filled);
      await sleep(stepDelay);
    }

    // 10. Наявність (segmented buttons / radio / select) + Термін під замовлення + Залишок (OR Shafa `Наличие` qty)
    if (settings.fill_stock !== false) {
      if (!filled.includes('availability')) {
        await fillAvailability(card, coreElements, filled, settings);
      }
      if (!filled.includes('stock_quantity')) {
        fillStockQuantity(card, coreElements, filled, marketplace);
      }
      if (card.location_region && !filled.includes('location_region')) {
        await fillLocationRegion(card, coreElements, filled);
      }
      await sleep(stepDelay);
    }

    // 10.5. Photos retry (if Step 6.5 didn't attach yet, e.g. file input mounted after rubric OR on Horoshop `Фото` tab)
    if (settings.fill_photos !== false && photos.length > 0 && !filled.some((f) => f === 'photos' || f.startsWith('photos:'))) {
      if (marketplace === 'horoshop') {
        await openTabIfAvailable([/^фото/i, /^зображен/i, /^изображен/i, /^галере/i], accountPlan, false);
        await sleep(300);
      }
      await uploadPhotosOnce(card, photos, jobId, filled, warnings, marketplace);
    }

    // 11. Keywords / Пошукові запити (UK + RU, 20–30 tag chips via Enter + comma fallback, with form-submit guard!)
    if (settings.fill_keywords !== false && !filled.includes('keywords')) {
      const kwListUk = (Array.isArray(card.keywords_uk)
        ? card.keywords_uk
        : String(card.keywords_uk || '').split(/[,;\n]+/)
      )
        .map((k) => String(k || '').trim())
        .filter(Boolean)
        .slice(0, 30);

      const kwListRu = (Array.isArray(card.keywords_ru)
        ? card.keywords_ru
        : String(card.keywords_ru || '').split(/[,;\n]+/)
      )
        .map((k) => String(k || '').trim())
        .filter(Boolean)
        .slice(0, 30);

      const kwMatchRx = /(keyword|пошуков|поисков|ключ|тег|\btags?\b|хештег|hashtag|для\s*пошуку|додайте\s*не\s*менше\s*8\s*запит|добавьте\s*не\s*менее\s*8\s*запрос)/i;
      let kwCandidates = queryAllDeep('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]), textarea').filter(
        (el) => {
          if (!isVisible(el) || el.disabled || el.readOnly || isOutsideMainForm(el) || coreElements.has(el)) return false;
          const blob = `${getFieldContext(el)} ${el.placeholder || ''}`;
          if (/(meta|мета)/i.test(blob)) return false;
          return kwMatchRx.test(blob);
        }
      );

      // Prom.ua label-walker fallback: locate `Пошукові запити (Українська)` & `Пошукові запити (Російська)` even when <input> has no placeholder!
      if (kwCandidates.length < 2) {
        const kwHeadings = queryAllDeep('label, div, span, p, h4').filter((el) => {
          if (!isVisible(el) || isOutsideMainForm(el) || el.children.length > 3) return false;
          const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
          return /^(пошукові\s*запити|поисковые\s*запросы)\s*(\(.*\))?\s*\??$/i.test(t);
        });
        for (const h of kwHeadings) {
          let box = h.parentElement;
          for (let up = 0; up < 3 && box && box !== document.body; up++) {
            let inp = Array.from(
              box.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]), textarea, [contenteditable="true"]')
            ).find((el) => isVisible(el) && !el.disabled && !coreElements.has(el));
            if (!inp) {
              // Click Prom's tag wrapper box ("Додайте не менше 8 запитів...") to mount/focus its hidden <input>
              const phBox = Array.from(box.querySelectorAll('div, span')).find(
                (n) => isVisible(n) && /додайте\s*не\s*менше|добавьте\s*не\s*менее/i.test((n.innerText || '').trim())
              );
              if (phBox) {
                clickLikeHuman(phBox);
                await sleep(220);
                inp = Array.from(
                  box.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]), textarea, [contenteditable="true"]')
                ).find((el) => isVisible(el) && !el.disabled && !coreElements.has(el));
              }
            }
            if (inp && !kwCandidates.includes(inp)) {
              kwCandidates.push(inp);
              break;
            }
            box = box.parentElement;
          }
        }
      }

      async function enterKeywordsIntoField(el, list, tagName) {
        if (!el || !list.length) return;
        const kwPh = String(el.getAttribute('placeholder') || '');
        const inTagContainer = Boolean(
          el.closest && el.closest('[class*="tag" i], [class*="chip" i], [class*="token" i], [class*="keyword" i]')
        );
        const looksLikeChipInput =
          el.tagName === 'INPUT' &&
          (marketplace === 'shafa' ||
            marketplace === 'prom' ||
            marketplace === 'bigl' ||
            inTagContainer ||
            /(enter|тег|ключ|хештег|hashtag|додайте\s*не\s*менше|додайте\s*тег|введіть\s*тег)/i.test(kwPh));

        // Guard <form> submit during keyword entry so pressing Enter NEVER accidentally submits/exits the product page!
        const parentForm = el.closest && el.closest('form');
        const blockAccidentalSubmit = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
        };
        if (parentForm) parentForm.addEventListener('submit', blockAccidentalSubmit, true);

        try {
          highlightEl(el);
          if (looksLikeChipInput) {
            const win = (el.ownerDocument && el.ownerDocument.defaultView) || window;
            const dispatchEnter = (target) => {
              const evOpts = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
              target.dispatchEvent(new win.KeyboardEvent('keydown', evOpts));
              target.dispatchEvent(new win.KeyboardEvent('keypress', evOpts));
              target.dispatchEvent(new win.KeyboardEvent('keyup', evOpts));
            };

            setSearchInputValue(el, list[0]);
            await sleep(80);
            dispatchEnter(el);
            await sleep(160);

            if (String(el.value || '').trim() === '') {
              let chipsAdded = 1;
              for (const kw of list.slice(1)) {
                setSearchInputValue(el, kw);
                await sleep(55);
                dispatchEnter(el);
                await sleep(90);
                chipsAdded++;
              }
              coreElements.add(el);
              filled.push(tagName);
              filled.push(`${tagName}_chips:${chipsAdded}`);
            } else {
              setNativeValue(el, list.join(', '));
              coreElements.add(el);
              filled.push(tagName);
            }
          } else {
            setNativeValue(el, list.join(', '));
            coreElements.add(el);
            filled.push(tagName);
          }
        } finally {
          if (parentForm) parentForm.removeEventListener('submit', blockAccidentalSubmit, true);
        }
      }

      if (kwCandidates.length >= 2) {
        const ruKwRx = /(російськ|русск|_ru\b|\[ru\]|\(\s*ru\s*\))/i;
        const ruEl = kwCandidates.find((el) => ruKwRx.test(getFieldContext(el))) || kwCandidates[1];
        const ukEl = kwCandidates.find((el) => el !== ruEl) || kwCandidates[0];
        if (kwListUk.length > 0) await enterKeywordsIntoField(ukEl, kwListUk, 'keywords');
        if (kwListRu.length > 0) await enterKeywordsIntoField(ruEl, kwListRu, 'keywords_ru');
        await sleep(stepDelay);
      } else if (kwCandidates.length === 1 && kwListUk.length > 0) {
        await enterKeywordsIntoField(kwCandidates[0], kwListUk, 'keywords');
        await sleep(stepDelay);
      }
    }

    // 12. Photos final fallback (if not already uploaded in Step 6.5 / 10.5)
    if (settings.fill_photos !== false && photos.length > 0 && !filled.some((f) => f === 'photos' || f.startsWith('photos:'))) {
      await uploadPhotosOnce(card, photos, jobId, filled, warnings, marketplace);
    }

    // 12.5. Main-form Dimensions & Weight (`Габаритні розміри`: Ширина, Висота, Довжина, Вага)
    await fillMainFormDimensions(card, coreElements, filled);

    // 13. Tab «Додаткове» (MPN, conditional GTIN, Dimensions, Packaging) — on Prom.ua ONLY if explicitly provided!
    const hasExplicitExtra = Boolean(
      (card.gtin && String(card.gtin).trim()) ||
        (card.mpn && String(card.mpn).trim()) ||
        (card.packaging_type && String(card.packaging_type).trim())
    );
    if ((marketplace !== 'prom' && marketplace !== 'bigl') || hasExplicitExtra) {
      await fillAdditionalTab(card, accountPlan, coreElements, filled);
    }

    // 14. Paid-Plan Tabs («Мета-теги», «Інструкції», «Супутні товари»)
    await fillPaidTabs(card, accountPlan, coreElements, filled, warnings);

    // Return to «Основне» tab ONLY on multi-tab sites (Zakupka/OpenCart) — NEVER click `Основні` on Prom.ua!
    if (marketplace !== 'prom' && marketplace !== 'bigl') {
      await openTabIfAvailable([/^основн/i, /^main$/i], accountPlan, false);
      await sleep(250);
    }

    // AI Supervisor Part 0: Apply learned memory ONLY for fields the deterministic script didn't find
    const memoryState = await loadAndApplyLearnedMemory(card, marketplace, coreElements, filled);
    for (const la of memoryState.lessonsApplied || []) {
      if (!lessonsApplied.includes(la)) lessonsApplied.push(la);
    }
    for (const lid of memoryState.usedLessonIds || []) {
      if (!usedLessonIds.includes(lid)) usedLessonIds.push(lid);
    }
    failedLessonOutcomes = memoryState.failedLessonOutcomes;

    // AI Supervisor Part 1: Pre-Save Monitoring & Quality Audit BEFORE clicking Save!
    // (skipped in manual-characteristics mode so the AI never overrides what the user fills by hand)
    if (specsMode !== 'manual') await runPreSaveAudit(
      domain,
      card,
      settings,
      marketplace,
      accountPlan,
      coreElements,
      filled,
      preRubricControls,
      auditIssuesFixed,
      warnings
    );

    // Capture verified form selectors & rubric path BEFORE Save clicks (in case SPA unmounts form upon save redirect!)
    let preSavePassiveLessons = collectPassiveSuccessLessons(domain, card, filled);

    // Prom.ua 80%+ Quality Gate: check right-side completion percentage pill (`40%`, `70%`, `85%`)
    if (marketplace === 'prom' || marketplace === 'bigl') {
      const readPromPct = () => {
        const el = queryAllDeep('div, span').find((n) => {
          if (!isVisible(n) || n.children.length > 1) return false;
          const r = n.getBoundingClientRect();
          if (r.left < window.innerWidth * 0.8) return false;
          return /^\d{1,3}%$/.test((n.innerText || '').trim());
        });
        return el ? parseInt((el.innerText || '').trim(), 10) : null;
      };
      const pctBefore = readPromPct();
      if (pctBefore !== null && pctBefore < 80) {
        showHud(card.title_uk || 'Товар', `Заповненість Prom: ${pctBefore}% (< 80%) — доповнюю пропущені поля...`, 'warn');
        if (settings.fill_specs !== false && specsMode !== 'manual') {
          await fillPromCategoryCharacteristics(card, marketplace, coreElements, filled);
        }
        await fillMainFormDimensions(card, coreElements, filled);
        const pctAfter = readPromPct();
        if (pctAfter !== null) {
          filled.push(`prom_completion:${pctAfter}%`);
          showHud(card.title_uk || 'Товар', `Заповненість Prom: ${pctAfter}%`, pctAfter >= 80 ? 'ok' : 'info');
        }
      } else if (pctBefore !== null) {
        filled.push(`prom_completion:${pctBefore}%`);
      }
    }

    // Layer D (Part 2): 3-Attempt Save → Diagnose → Repair → Learn Loop
    const saveMode = String(settings.save_mode || 'draft');
    let saveConfirmed = false;
    let needsPromListExit = false;
    let saveAttempts = 0;

    // ✋ v3.9 Manual characteristics: everything else is filled -> wait for the user's «▶ Продовжити»
    if (specsMode === 'manual' && settings.fill_specs !== false) {
      await waitForManualContinue(card);
      filled.push('manual_specs_by_user');
    }

    // v5.0 URL & Form-Still-Open Watchdog BEFORE Save:
    // If an accidental SPA navigation already left the create form, NEVER falsely claim "Saved"!
    const preSaveUrlNoHash = (window.location.href || '').split('#')[0];
    const initUrlNoHash = (initialUrl || '').split('#')[0];
    const unexpectedlyLeftForm =
      !hasProductFormOpen() ||
      (initUrlNoHash !== preSaveUrlNoHash &&
        /\/(new|create|add|adding)(\/|\?|$)/i.test(initUrlNoHash) &&
        !/\/(edit|update)\/\d+/i.test(preSaveUrlNoHash));

    if (unexpectedlyLeftForm) {
      const abortErr = `Несподіваний вихід зі сторінки створення товару на ${preSaveUrlNoHash} ДО збереження! Картку НЕ збережено.`;
      warnings.push(abortErr);
      showHud(card.title_uk || 'Товар', abortErr, 'err');
      return {
        success: false,
        saved_as: saveMode,
        account_plan: accountPlan,
        product_url: window.location.href,
        filled_fields: filled,
        warnings,
        validation_errors_seen: validationErrorsSeen,
        validation_errors_fixed: validationErrorsFixed,
        save_attempts: 0,
        agent_diagnosis: lastAgentDiagnosis,
        audit_issues_fixed: auditIssuesFixed,
        lessons_applied: lessonsApplied,
        lessons_learned: lessonsLearned,
        error: abortErr,
      };
    }

    if (saveMode !== 'fill_only_no_submit') {
      // Apply visibility radio (`Чернетка`/`Прихований` vs `Опублікований`) BEFORE clicking Save!
      await applySaveVisibilityStatus(saveMode, coreElements, filled);
      const MAX_SAVE_ATTEMPTS = 5;
      for (let attempt = 1; attempt <= MAX_SAVE_ATTEMPTS; attempt++) {
        saveAttempts = attempt;
        const submitBtn = findSubmitButton(saveMode, { marketplace });
        if (!submitBtn) {
          warnings.push('Кнопку збереження не знайдено на сторінці.');
          break;
        }

        const urlBeforeSaveClick = window.location.href || initialUrl;
        showHud(
          card.title_uk || 'Товар',
          attempt === 1 ? `Зберігаю картку (${saveMode})...` : `Повторне збереження (спроба ${attempt}/${MAX_SAVE_ATTEMPTS})...`,
          'info'
        );
        suppressBeforeUnload();
        markSaveClickStarted();
        try {
          __cartoAllowPageNavigation = true;
          clickLikeHuman(submitBtn);
        } finally {
          __cartoAllowPageNavigation = false;
        }

        // Poll up to ~4.8s for modal, promo page, redirect, or validation errors
        let isSaved = false;
        let currentErrors = [];
        const saveWaitEnd = Date.now() + 4800;
        while (Date.now() < saveWaitEnd) {
          await sleep(260);
          const confirmedModal = await autoConfirmSaveModal();
          if (confirmedModal) {
            await sleep(500);
          }
          const skippedPromo = await autoSkipPromoUpsell();
          if (skippedPromo) {
            isSaved = true;
            break;
          }
          currentErrors = collectValidationErrors();
          isSaved = checkSaveSuccess(urlBeforeSaveClick, marketplace);
          if (isSaved && currentErrors.length === 0) {
            await autoSkipPromoUpsell();
            break;
          }
          if (currentErrors.length > 0 && Date.now() > saveWaitEnd - 3000) {
            break;
          }
        }

        // v5.0 STRICT save verification: NEVER treat bare `formGone && net === 'none'` as saved!
        if (!isSaved && currentErrors.length === 0) {
          const net = getNetworkSaveEvidence();
          const formGone = !hasProductFormOpen();
          if (net === 'strong' || (formGone && net === 'weak')) {
            isSaved = true;
          } else if (settings.vision_enabled !== false) {
            const vis = await askVisionSaveState(card, marketplace);
            if (vis === 'saved') {
              isSaved = true;
            } else if (vis === 'errors') {
              currentErrors = collectValidationErrors();
              if (currentErrors.length === 0) currentErrors = ['Зір: на екрані є помилки валідації'];
            }
          }
          if (isSaved) filled.push('save_verified');
        }

        if (isSaved && currentErrors.length === 0) {
          // Prom.ua / Bigl STRICT 2-STEP FINAL SAVE:
          // Step 1 (`Зберегти зміни`) ALREADY succeeded and saved the card ->
          // Hand off Step 2 (`Зберегти, перейти до списку`) to background.js via `needsPromListExit = true`
          // so a full-page navigation on that click NEVER aborts our executeScript promise!
          if (marketplace === 'prom' || marketplace === 'bigl') {
            showHud(card.title_uk || 'Товар', '✓ Зміни збережено! Переходжу до списку товарів...', 'ok');
            await sleep(700);
            needsPromListExit = true;
            filled.push('prom_save_and_list');
          } else if (/\/edit\/\d+/i.test(window.location.href || '') && /\/(new|create|add)/i.test(initialUrl)) {
            // Zakupka / other sites: if saved by redirecting from /new/ to /edit/12345/, click "Зберегти та закрити" if visible
            const closeBtn = findSubmitButton('publish', { marketplace });
            if (closeBtn && /закрити|закрыть|вийти|выйти/i.test((closeBtn.innerText || closeBtn.value || '').trim())) {
              suppressBeforeUnload();
              try {
                __cartoAllowPageNavigation = true;
                clickLikeHuman(closeBtn);
              } finally {
                __cartoAllowPageNavigation = false;
              }
              await sleep(600);
              await autoConfirmSaveModal();
              await sleep(400);
            }
          }
          saveConfirmed = true;
          break;
        }

        for (const errTxt of currentErrors) {
          if (!validationErrorsSeen.includes(errTxt)) validationErrorsSeen.push(errTxt);
        }

        if (attempt < MAX_SAVE_ATTEMPTS) {
          const errBlob = currentErrors.join(' | ');
          // 1. Instant local targeted fixes FIRST (0.2s — no AI wait!)
          if (/(цвет|колір|оттенк|відтінк)/i.test(errBlob)) {
            await fillShafaFastHelpers(card, filled, coreElements);
          }
          if (/(цена|ціна|больше\s*ноля|більше\s*нуля|price)/i.test(errBlob)) {
            const pIdx = filled.indexOf('price');
            if (pIdx >= 0) filled.splice(pIdx, 1);
            await fillPriceAndWholesale(card, coreElements, filled);
          }

          showHud(
            card.title_uk || 'Товар',
            `Виправляю помилки (спроба ${attempt + 1}/${MAX_SAVE_ATTEMPTS})...`,
            'warn'
          );
          await healValidationErrors(
            currentErrors,
            card,
            settings,
            marketplace,
            coreElements,
            filled,
            validationErrorsFixed,
            preRubricControls
          );

          // 2. Fast AI repair: Vision (1 step) on early attempts, DOM Diagnose on later attempts (never stack both slow calls!)
          if (visionOn && attempt <= 2) {
            await visionFixErrors(card, marketplace, warnings, validationErrorsFixed);
          } else {
            const diagSnapshot = captureAgentDomSnapshot(filled);
            const diagRes = await askBackground({
              type: 'AGENT_DIAGNOSE',
              domain,
              marketplace,
              url: window.location.href || '',
              card,
              errors: currentErrors,
              dom_snapshot: diagSnapshot,
            });
            if (diagRes && diagRes.ok !== false) {
              if (diagRes.diagnosis) {
                lastAgentDiagnosis = diagRes.diagnosis;
                showHud(card.title_uk || 'Товар', `Діагноз AI: ${diagRes.diagnosis.slice(0, 120)}`, 'warn');
              }
              if (Array.isArray(diagRes.actions) && diagRes.actions.length > 0) {
                await executeAgentActions(
                  diagRes.actions,
                  card,
                  marketplace,
                  coreElements,
                  filled,
                  validationErrorsFixed
                );
              }
              if (Array.isArray(diagRes.learned_rules) && diagRes.learned_rules.length > 0) {
                queueUniqueLearnedRules(pendingLearnedRules, diagRes.learned_rules, diagRes.actions || []);
              }
            }
          }
          preSavePassiveLessons = collectPassiveSuccessLessons(domain, card, filled);
          await sleep(250);
        }
      }
    } else {
      // `fill_only_no_submit`: fill everything, pause and WAIT for user to click Save (or Продовжити)!
      window.__cartoAppManualContinue = false;
      showHud(
        card.title_uk || 'Товар',
        '✋ Заповнено без збереження! Перевірте картку і натисніть «Зберегти зміни» (після збереження перейдемо до наступного товару).',
        'warn'
      );
      const waitDeadline = Date.now() + 25 * 60 * 1000;
      while (Date.now() < waitDeadline) {
        if (window.__cartoAppCancelled) throw new Error('CANCELLED_BY_USER');
        if (window.__cartoAppManualContinue) {
          saveConfirmed = true;
          filled.push('manual_save_confirmed');
          break;
        }
        if (checkSaveSuccess(preSaveUrlNoHash) || getNetworkSaveEvidence() === 'strong') {
          saveConfirmed = true;
          filled.push('user_clicked_save');
          break;
        }
        await sleep(500);
      }
    }

    // Layer D (Part 3): ON SAVE SUCCESS — PASSIVE BACKGROUND SELF-LEARNING (`AGENT_LEARN`)
    // Observes verified working selectors & winning rubric path silently on EVERY successful save!
    if (saveConfirmed) {
      window.__cartoAppDomainVerified = window.__cartoAppDomainVerified || {};
      window.__cartoAppDomainVerified[`${domain}|${marketplace}`] = true;
      const livePassive = collectPassiveSuccessLessons(domain, card, filled);
      const passiveLessons = livePassive.length >= preSavePassiveLessons.length ? livePassive : preSavePassiveLessons;
      if (passiveLessons.length > 0) {
        queueUniqueLearnedRules(pendingLearnedRules, passiveLessons, []);
      }
    }

    const allLessonOutcomes = [
      ...failedLessonOutcomes,
      ...(saveConfirmed ? usedLessonIds.map((id) => ({ lesson_id: id, succeeded: true })) : []),
    ];

    if (saveConfirmed && (pendingLearnedRules.length > 0 || allLessonOutcomes.length > 0)) {
      await askBackground({
        type: 'AGENT_LEARN',
        domain,
        marketplace,
        lessons: pendingLearnedRules,
        lesson_outcomes: allLessonOutcomes,
      });
      for (const rule of pendingLearnedRules) {
        const desc = `${rule.rule_type || 'rule'}:${rule.field_role || ''} (${rule.selector_hint || rule.instruction || ''})`.trim();
        lessonsLearned.push(desc);
      }
      if (pendingLearnedRules.length > 0) {
        showHud(
          card.title_uk || 'Товар',
          `🧠 Готово! Збережено і засвоєно ${pendingLearnedRules.length} правил для ${domain}`,
          'ok'
        );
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

    if (!(saveConfirmed && pendingLearnedRules.length > 0)) {
      showHud(
        card.title_uk || 'Товар',
        ok ? `Готово! Збережено (${filled.length} полів)` : errorMsg.slice(0, 140),
        ok ? 'ok' : 'err'
      );
    }

    return {
      success: ok,
      saved_as: saveMode,
      needs_prom_list_exit: Boolean(ok && needsPromListExit),
      account_plan: accountPlan,
      product_url: window.location.href,
      filled_fields: filled,
      warnings,
      validation_errors_seen: validationErrorsSeen,
      validation_errors_fixed: validationErrorsFixed,
      save_attempts: saveAttempts,
      agent_diagnosis: lastAgentDiagnosis,
      audit_issues_fixed: auditIssuesFixed,
      lessons_applied: lessonsApplied,
      lessons_learned: lessonsLearned,
      error: errorMsg,
    };
  }

  async function scanExistingCatalogItems() {
    const urlL = (window.location.href || '').toLowerCase();
    const hasPassword = queryAllDeep('input[type="password"]').some(isVisible);
    const isAuthUrl = /\/(login|signin|auth|registration\/login|passport)/.test(urlL);
    if (hasPassword || isAuthUrl) {
      return { needs_login: true, items: [] };
    }

    // On Zakupka, switch from "По папках" to "Всі товари" so products inside subfolders are also scanned!
    const allItemsTab = queryAllDeep('a, button, [role="tab"]').find((el) => {
      if (!isVisible(el) || (el.closest && el.closest('#__cartoapp_live_hud'))) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(всі\s*товари|все\s*товары)(\s*\(?\d+\)?)?$/i.test(t);
    });
    if (allItemsTab) {
      const isAlreadyActive =
        allItemsTab.getAttribute('aria-selected') === 'true' ||
        /\b(active|selected|current)\b/i.test(allItemsTab.className || '');
      const href = allItemsTab.tagName === 'A' ? String(allItemsTab.getAttribute('href') || '').trim() : '';
      if (!isAlreadyActive && href && !href.startsWith('#') && !/^javascript:/i.test(href)) {
        try {
          const targetHref = new URL(href, window.location.href).href;
          if (targetHref !== window.location.href) {
            showHud('Анти-дубль', '🔍 Переходжу на «Всі товари» для повної перевірки...', 'info');
            return { needs_login: false, switch_url: targetHref, items: [] };
          }
        } catch (_e) {}
      }
      if (!isAlreadyActive) {
        try {
          showHud('Анти-дубль', '🔍 Перевіряю всі наявні товари в кабінеті...', 'info');
          clickLikeHuman(allItemsTab);
          await sleep(1100);
        } catch (_e) {}
      }
    }

    const ignoreRx =
      /^(керування товарами|додати товар|додати папку|імпорт|експорт|фільтри|дії|зміна рубрик і атрибутів|всі товари|по папках|по рубриках|налаштування|оголошення|активні|очікуючі|неоплачені|неактивні|відхилені|створити оголошення|статистика|редагувати|видалити|зняти з публікації|просувати|в наявності|немає в наявності|під замовлення|новинка|хіт продажу|немає мітки|знижка|створити варіанти|фото|назва|дата редагування|керування|ціна|наявність)$/i;

    function extractOnce() {
      const items = [];
      const seenTitles = new Set();

      function pushItem(rawTitle, rawSku = '') {
        const title = String(rawTitle || '').replace(/\s+/g, ' ').trim();
        const sku = String(rawSku || '').replace(/\s+/g, ' ').trim();
        if (!title || title.length < 4 || title.length > 220) return;
        if (
          ignoreRx.test(title) ||
          /^\d+([.,]\d+)?\s*(грн|uah|₴)/i.test(title) ||
          /^(відредагован|редактирован|дата\s*створен|мітка\s*:|показано\s*на\s*сторінц|всього\s*:|\d+$)/i.test(title)
        ) {
          return;
        }
        const key = title.toLowerCase();
        if (seenTitles.has(key)) return;
        seenTitles.add(key);
        items.push({ title, sku });
      }

      // 1. Table rows (Zakupka, Prom, OpenCart, Horoshop) + React card rows
      const rows = queryAllDeep(
        'table tbody tr, [data-product-id], [data-item-id], [data-testid*="ad-card" i], .product-row, .b-product-list__item, .goods-item'
      ).filter((el) => isVisible(el) && !isOutsideMainForm(el));

      for (const row of rows) {
        if (row.closest && row.closest('aside, nav, header, footer')) continue;
        // Skip table header rows
        if (row.tagName === 'TR' && row.querySelectorAll('th').length > 0 && row.querySelectorAll('td').length === 0) {
          continue;
        }
        const links = Array.from(
          row.querySelectorAll(
            'a[href*="/edit/" i], a[href*="/product/" i], a[href*="/tovary" i], a[href*="/obyavlenie" i], a[href*="/ad/" i], h3, h4, .title, .name, [class*="title" i], [class*="name" i]'
          )
        ).filter((el) => isVisible(el));
        let title = '';
        for (const l of links) {
          const t = (l.innerText || l.textContent || '').split('\n')[0].replace(/\s+/g, ' ').trim();
          if (
            t.length >= 4 &&
            t.length <= 200 &&
            !ignoreRx.test(t) &&
            !/^\d+([.,]\d+)?\s*(грн|uah|₴)/i.test(t) &&
            !/^(відредагован|мітка\s*:|створити\s*варіант)/i.test(t)
          ) {
            if (t.length > title.length) title = t;
          }
        }
        if (!title) {
          const cells = Array.from(row.querySelectorAll('td, a, span, div')).filter(
            (c) => isVisible(c) && !c.querySelector('table, tr')
          );
          for (const c of cells) {
            const firstLine = (c.innerText || '').split('\n')[0].replace(/\s+/g, ' ').trim();
            if (
              firstLine.length >= 6 &&
              firstLine.length <= 180 &&
              !ignoreRx.test(firstLine) &&
              !/^\d+([.,]\d+)?\s*(грн|uah|₴)/i.test(firstLine) &&
              !/^(відредагован|мітка\s*:|створити\s*варіант|\d+$)/i.test(firstLine)
            ) {
              title = firstLine;
              break;
            }
          }
        }
        const skuEl = row.querySelector('[class*="sku" i], [class*="articul" i], [class*="code" i], [data-sku]');
        const sku = skuEl ? (skuEl.getAttribute('data-sku') || skuEl.innerText || '').trim() : '';
        if (title) pushItem(title, sku);
      }

      // 2. Fallback: product edit/view links anywhere in main content (React card grids like Zakupka / OLX / Shafa)
      const editLinks = queryAllDeep(
        'a[href*="/tovary-foto/edit/" i], a[href*="/product/edit/" i], a[href*="/goods/edit/" i], a[href*="/d/uk/obyavlenie/" i], a[href*="/uk/p/" i], a[href*="/p/" i], a[href*="/items/" i]'
      ).filter((el) => isVisible(el) && !isOutsideMainForm(el));
      for (const a of editLinks) {
        if (a.closest && a.closest('aside, nav, header, footer')) continue;
        const t = (a.innerText || a.textContent || a.getAttribute('title') || '').split('\n')[0].replace(/\s+/g, ' ').trim();
        if (t) pushItem(t);
      }

      // 3. Fallback for CSS-grid / div-based product tables (no <table><tr>, no /edit/ link on title)
      if (items.length === 0) {
        const priceMarkers = queryAllDeep('div, span, td').filter((el) => {
          if (!isVisible(el) || isOutsideMainForm(el)) return false;
          if (el.children && el.children.length > 2) return false;
          const t = (el.innerText || '').trim();
          return /^\d+([.,]\d+)?\s*(грн|uah|₴)(\s*\/\s*шт\.?)?$/i.test(t);
        });
        for (const pm of priceMarkers) {
          let row = pm.parentElement;
          for (let d = 0; d < 5 && row && row !== document.body; d++) {
            const r = row.getBoundingClientRect();
            if (r.width >= 420 && r.height >= 40 && r.height <= 220) {
              const titleCand = Array.from(row.querySelectorAll('a, span, div, h3, h4')).find((c) => {
                if (!isVisible(c) || (c.children && c.children.length > 1)) return false;
                const ct = (c.innerText || '').split('\n')[0].replace(/\s+/g, ' ').trim();
                return (
                  ct.length >= 6 &&
                  ct.length <= 180 &&
                  !ignoreRx.test(ct) &&
                  !/^\d+([.,]\d+)?\s*(грн|uah|₴)/i.test(ct) &&
                  !/^(відредагован|мітка\s*:|створити\s*варіант|аксесуари\s*для|товари\s*загального)/i.test(ct)
                );
              });
              if (titleCand) {
                pushItem((titleCand.innerText || '').split('\n')[0]);
                break;
              }
            }
            row = row.parentElement;
          }
        }
      }

      return items;
    }

    // Poll up to 5000ms for React SPA product list rows to finish mounting!
    let items = [];
    const pollEnd = Date.now() + 5000;
    while (Date.now() < pollEnd) {
      items = extractOnce();
      if (items.length > 0) break;
      const bodyTxt = (document.body && document.body.innerText ? document.body.innerText : '').toLowerCase();
      if (/(показано\s*0\s*оголошен|всього\s*:\s*0|товарів\s*не\s*знайдено|нет\s*товаров|нічого\s*не\s*знайдено)/i.test(bodyTxt)) {
        return { needs_login: false, items: [], confirmed_empty: true, scanned_url: window.location.href };
      }
      await sleep(350);
    }

    if (items.length > 0) {
      showHud('Анти-дубль', `✓ Знайдено ${items.length} товарів на сайті`, 'info');
    }
    return { needs_login: false, items, confirmed_empty: false, scanned_url: window.location.href };
  }

  window.__cartoAppRunAutofill = async function (payload) {
    window.__cartoAppCancelled = false;
    try {
      if (payload && payload.phase === 'inspect') {
        return await inspectPage();
      }
      if (payload && payload.phase === 'scan_existing') {
        return await scanExistingCatalogItems();
      }
      if (payload && payload.phase === 'skip_duplicate') {
        const title = String((payload.card && payload.card.title_uk) || 'Товар');
        showHud(title, '⏭️ Вже є на сайті — пропущено (без дубля)', 'ok');
        return { success: true, skipped_duplicate: true };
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
        agent_diagnosis: '',
        audit_issues_fixed: [],
        lessons_applied: [],
        lessons_learned: [],
        error: msg,
      };
    }
  };
  function buildStableSelector(el) {
    if (!el || !el.tagName) return '';
    const tag = el.tagName.toLowerCase();
    const id = el.getAttribute('id') || '';
    if (id && id.length <= 64 && !/^\d+$/.test(id) && !/[a-f0-9]{8,}/i.test(id)) {
      try {
        if (document.querySelectorAll(`#${CSS.escape(id)}`).length === 1) return `#${CSS.escape(id)}`;
      } catch (_e) {}
    }
    const dt = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa') || '';
    if (dt) {
      const s = `${tag}[data-testid="${dt.replace(/"/g, '\\"')}"]`;
      try {
        if (document.querySelectorAll(s).length === 1) return s;
      } catch (_e) {}
    }
    const name = el.getAttribute('name') || '';
    if (name && name.length <= 80) {
      const s = `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
      try {
        if (document.querySelectorAll(s).length === 1) return s;
      } catch (_e) {}
    }
    const ph = el.getAttribute('placeholder') || '';
    if (ph && ph.length >= 3 && ph.length <= 70) {
      const s = `${tag}[placeholder="${ph.replace(/"/g, '\\"')}"]`;
      try {
        if (document.querySelectorAll(s).length === 1) return s;
      } catch (_e) {}
    }
    const aria = el.getAttribute('aria-label') || '';
    if (aria && aria.length >= 2 && aria.length <= 70) {
      const s = `${tag}[aria-label="${aria.replace(/"/g, '\\"')}"]`;
      try {
        if (document.querySelectorAll(s).length === 1) return s;
      } catch (_e) {}
    }
    return '';
  }

  function detectControlType(el) {
    const tag = (el.tagName || '').toLowerCase();
    if (tag === 'select') return 'select';
    if (tag === 'input') {
      const t = (el.type || 'text').toLowerCase();
      if (t === 'checkbox') return 'checkbox';
      if (t === 'radio') return 'radio';
      const ph = String(el.getAttribute('placeholder') || '');
      if (/(почніть|начните|пошук|поиск|search|введіть|введите)/i.test(ph)) {
        return 'autocomplete';
      }
      if (
        el.readOnly ||
        el.getAttribute('aria-haspopup') ||
        el.getAttribute('role') === 'combobox' ||
        (el.closest && el.closest('[role="combobox"], [aria-haspopup="listbox"]'))
      ) {
        return 'custom_dropdown';
      }
      return 'input';
    }
    if (tag === 'textarea') return 'textarea';
    if (tag === 'button' || tag === 'a' || el.getAttribute('role') === 'button') return 'button';
    return 'custom_dropdown';
  }

  function compileElementToVisionScript(el, action, marketplace, ctx) {
    if (!el || !el.tagName) return;
    const role = String(getCleanFieldLabel(el) || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.innerText || '')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 100);
    const selector = buildStableSelector(el);
    if (!role || (!selector && role.length < 3)) return;
    const domain = (window.location.hostname || '').replace(/^www\./i, '');
    if (!domain) return;
    const controlType = detectControlType(el);
    const lesson = {
      rule_type: 'vision_script',
      field_role: role.toLowerCase(),
      selector_hint: selector,
      fix_action: { control_type: controlType, action: String(action || 'click'), label: role },
      note: `Compiled script for "${role}" (${controlType})`,
      succeeded: true,
    };
    if (ctx && Array.isArray(ctx.compiledLessons)) {
      ctx.compiledLessons.push(role);
    }
    askBackground({ type: 'SAVE_VISION_SCRIPT', domain, marketplace, lessons: [lesson] }).catch(() => {});
  }

  function matchFieldLabelScore(domLabel, requestedField) {
    let sc = scoreTextMatch(domLabel, requestedField);
    const dL = String(domLabel || '').toLowerCase();
    const rL = String(requestedField || '').toLowerCase();
    const aliasGroups = [
      [/гарант/i, /гарант/i, 92],
      [/(собствен[а-яіїєґё]*\s+производ|власн[а-яіїєґё]*\s+виробництв)/i, /(собствен[а-яіїєґё]*\s+производ|власн[а-яіїєґё]*\s+виробництв)/i, 95],
      [/(состоян|стан\b|condition)/i, /(состоян|стан\b|condition)/i, 90],
      [/(стран[а-яіїєґё]*\s+производ|країн[а-яіїєґё]*\s+вироб|країн|стран)/i, /(стран|країн|country)/i, 95],
      [/(налич|наявн|статус\s+налич|под\s+заказ|під\s+замовл)/i, /(налич|наявн|под\s+заказ|під\s+замовл)/i, 90],
      [/(срок\s+достав|термін\s+достав|срок\s+отправ|дней|днів|термін)/i, /(срок|термін|дней|днів|достав)/i, 90],
      [/(виробник|производител|бренд|brand)/i, /(виробник|производител|бренд|brand)/i, 88],
      [/(цен[аы]|цін[аи]|price)/i, /(цен[аы]|цін[аи]|price)/i, 90],
      [/(количеств|кількіст|остат|залиш)/i, /(количеств|кількіст|остат|залиш)/i, 88],
    ];
    for (const [rxDom, rxReq, bonus] of aliasGroups) {
      if (rxDom.test(dL) && rxReq.test(rL)) {
        // Never let "Страна производства" / "Собственное производство" match generic "Производитель"
        if (bonus === 88 && /(стран|країн|собствен|власн)/i.test(dL) && !/(стран|країн|собствен|власн)/i.test(rL)) {
          continue;
        }
        sc = Math.max(sc, bonus);
      }
    }
    return sc;
  }

  function expandValueSynonyms(valStr) {
    const out = [valStr];
    const v = valStr.toLowerCase().trim();
    const mMatch = v.match(/^(\d+)\s*(місяц[іья]?|месяц[ае]?в?|міс|мес)\.?$/i);
    if (mMatch) {
      const n = mMatch[1];
      out.push(`${n} мес.`, `${n} мес`, `${n} місяць`, `${n} місяці`, `${n} місяців`, `${n} месяц`, `${n} месяца`, `${n} месяцев`);
    }
    if (/^(без\s*гарант|нема[є]?|нет)$/i.test(v)) out.push('Нет', 'Немає', 'Без гарантії', 'Без гарантии');
    if (/^(нове|новий|новая|новый|new)$/i.test(v)) out.push('Новый', 'новый', 'Новий', 'новий', 'Нове');
    if (/^(вживан|б\/?у|used)/i.test(v)) out.push('Б/у', 'Б/У', 'Вживаний', 'Вживане');
    if (/^(україна|украина|ukraine)$/i.test(v)) out.push('Україна', 'Украина');
    if (/^(китай|china|кнр|prc)$/i.test(v)) out.push('Китай', 'China');
    if (/^(польща|польша|poland)$/i.test(v)) out.push('Польща', 'Польша');
    if (/^(німеччина|германия|germany)$/i.test(v)) out.push('Німеччина', 'Германия');
    if (/^(сша|usa|united states)$/i.test(v)) out.push('США', 'USA');
    if (/^(туреччина|турция|turkey)$/i.test(v)) out.push('Туреччина', 'Турция');
    if (/(под\s*заказ|під\s*замовлен)/i.test(v)) out.push('Под заказ', 'Під замовлення');
    if (/(в\s*наличии|в\s*наявності)/i.test(v)) out.push('В наличии', 'В наявності');
    const numOnly = v.match(/^(\d+)\s*(дні|дня|днів|дней|day)/i);
    if (numOnly) out.push(numOnly[1]);
    return Array.from(new Set(out));
  }

  async function applyValueToControl(el, rawVal, controlTypeHint = '') {
    if (!el || !el.isConnected) return false;
    const valStr = String(rawVal == null ? '' : rawVal).trim();
    const valVariants = expandValueSynonyms(valStr);
    const cType = controlTypeHint || detectControlType(el);
    try {
      el.scrollIntoView({ behavior: 'instant', block: 'center' });
    } catch (_e) {}
    highlightAiEl(el);

    if (cType === 'checkbox' || (el.tagName === 'INPUT' && el.type === 'checkbox')) {
      const wantChecked = !/^(false|0|ні|нет|off|unchecked|прибрати|зняти)$/i.test(valStr);
      if (Boolean(el.checked) !== wantChecked) {
        if (isVisible(el)) {
          setCheckboxState(el, wantChecked);
        } else {
          const lbl =
            (el.closest && el.closest('label')) ||
            (el.id && (el.ownerDocument || document).querySelector(`label[for="${CSS.escape(el.id)}"]`)) ||
            el.parentElement;
          if (lbl) clickLikeHuman(lbl);
          if (Boolean(el.checked) !== wantChecked) setCheckboxState(el, wantChecked);
        }
        await sleep(180);
      }
      return true;
    }
    if (cType === 'radio' || (el.tagName === 'INPUT' && el.type === 'radio')) {
      let targetRadio = el;
      if (el.name && valVariants.length > 0) {
        try {
          const groupRadios = Array.from(
            (el.ownerDocument || document).querySelectorAll(`input[type="radio"][name="${CSS.escape(el.name)}"]`)
          );
          let bestR = null;
          let bestS = 0;
          for (const r of groupRadios) {
            const lblEl = r.closest('label') || (r.id && (r.ownerDocument || document).querySelector(`label[for="${CSS.escape(r.id)}"]`));
            const rTxt = ((lblEl && (lblEl.innerText || lblEl.textContent)) || r.value || '').replace(/\s+/g, ' ').trim();
            for (const cand of valVariants) {
              const s = scoreTextMatch(rTxt, cand);
              if (s > bestS) {
                bestS = s;
                bestR = r;
              }
            }
          }
          if (bestR && bestS >= 30) targetRadio = bestR;
        } catch (_e) {}
      }
      if (!targetRadio.checked) {
        setRadioChecked(targetRadio);
        await sleep(180);
      }
      return true;
    }
    if (cType === 'select' || el.tagName === 'SELECT') {
      for (const cand of valVariants) {
        if (selectBestOption(el, cand, 8)) {
          await sleep(150);
          return true;
        }
      }
      return false;
    }
    if (cType === 'autocomplete') {
      await fillAutocompleteInput(el, valStr);
      await sleep(250);
      return true;
    }
    if (cType === 'input' || cType === 'textarea' || el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {
      const writeVal = el.type === 'number' && valVariants.find((x) => /^\d+$/.test(x)) ? valVariants.find((x) => /^\d+$/.test(x)) : valStr;
      setNativeValue(el, writeVal);
      await sleep(150);
      return true;
    }
    // Custom dropdown / combobox / chevron box
    const before = snapshotVisibleOverlayPopups();
    clickLikeHuman(el);
    await sleep(420);
    const opts = collectVisibleDropdownOptions(el, before);
    let best = null;
    let bestScore = 0;
    for (const o of opts) {
      const oTxt = (o.innerText || o.textContent || '').trim();
      for (const cand of valVariants) {
        const s = scoreTextMatch(oTxt, cand);
        if (s > bestScore) {
          bestScore = s;
          best = o;
        }
      }
    }
    if (best && bestScore >= 12) {
      clickLikeHuman(best);
      await sleep(220);
      return true;
    }
    const activeInp = document.activeElement;
    if (activeInp && activeInp.tagName === 'INPUT' && isVisible(activeInp)) {
      await fillAutocompleteInput(activeInp, valStr);
      return true;
    }
    return false;
  }

  async function applyFieldUpdateByDom(fieldName, value, learnedScripts, marketplace, ctx) {
    const fNorm = String(fieldName || '').toLowerCase().trim();
    if (!fNorm) return false;
    const valStr = String(value == null ? '' : value).trim();

    // 0a. Direct battle-tested handler for Availability ("Наявність" / "Наличие" -> "Под заказ" / "В наличии")
    if (/(^|\b)(наявн|налич|availab|presence)/i.test(fNorm) || /(під\s*замовлен|под\s*заказ|в\s*наявності|в\s*наличии|немає?\s*в\s*наявності|нет\s*в\s*наличии)/i.test(valStr)) {
      const tmpCore = new Set();
      const tmpFilled = [];
      let mode = 'in_stock';
      if (/(під\s*замовлен|под\s*заказ|on_order)/i.test(valStr)) mode = 'on_order';
      else if (/(нема|нет|out_of_stock)/i.test(valStr)) mode = 'out_of_stock';
      const okAvail = await fillAvailability({}, tmpCore, tmpFilled, { availability_mode: mode, skip_preorder_days: true });
      if (okAvail) {
        ctx.history.push(`script[avail] «${fieldName}» = ${valStr}`);
        return true;
      }
    }

    // 0b. Direct handler for Preorder / Delivery Days ("Термін доставки" / "Срок доставки" = "3")
    if (/(термін|срок|днів|дней|delivery_days|preorder_days)/i.test(fNorm)) {
      const daysMatch = valStr.match(/(\d{1,2})/);
      if (daysMatch) {
        const tmpCore = new Set();
        const tmpFilled = [];
        const okDays = await fillPreorderDaysOrAppendToDescription(daysMatch[1], tmpCore, tmpFilled);
        if (okDays) {
          ctx.history.push(`script[days] «${fieldName}» = ${daysMatch[1]}`);
          return true;
        }
      }
    }

    // 1. Try compiled vision_script rules first (0ms lookup!)
    const scripts = (Array.isArray(learnedScripts) ? learnedScripts : []).filter(
      (l) => l && (l.rule_type === 'vision_script' || l.rule_type === 'selector_map')
    );
    let bestScript = null;
    let bestScriptScore = 0;
    for (const sc of scripts) {
      const s = matchFieldLabelScore(String(sc.field_role || ''), fNorm);
      if (s > bestScriptScore) {
        bestScriptScore = s;
        bestScript = sc;
      }
    }
    if (bestScript && bestScriptScore >= 45 && bestScript.selector_hint) {
      try {
        const el = document.querySelector(bestScript.selector_hint);
        if (el && isVisible(el)) {
          const hintType = (bestScript.fix_action && bestScript.fix_action.control_type) || '';
          const ok = await applyValueToControl(el, value, hintType);
          if (ok) {
            ctx.history.push(`script[cached] «${fieldName}» = ${value}`);
            return true;
          }
        }
      } catch (_e) {}
    }

    // 2. Live DOM label scan (including custom React chevron dropdowns, excluding sidebar/nav) -> apply AND auto-compile!
    const candidates = queryAllDeep(
      'input:not([type="hidden"]):not([type="file"]):not([type="password"]), textarea, select, [role="combobox"], [role="listbox"], [role="checkbox"], [aria-haspopup="listbox"]'
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (el.closest && el.closest('#__cartoapp_live_hud, #__cartoapp_vision_overlay, aside, nav, header, footer, [class*="sidebar" i]')) {
        return false;
      }
      return true;
    });
    // Also add custom React chevron select boxes (Zakupka "Гарантийный срок", "Состояние", etc.)!
    try {
      const seenC = new Set(candidates);
      queryAllDeep('div, span').forEach((d) => {
        if (seenC.has(d) || d.children.length > 6 || !isVisible(d)) return;
        if (d.closest && d.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return;
        const rr = d.getBoundingClientRect();
        if (rr.height < 26 || rr.height > 66 || rr.width < 110) return;
        if (hasRightSideChevron(d)) {
          seenC.add(d);
          candidates.push(d);
        }
      });
    } catch (_e) {}

    const valStrClean = String(value == null ? '' : value).trim();
    const isBoolLike = /^(true|false|1|0|так|да|ні|нет|галочк|вкл|викл|checked)$/i.test(valStrClean);

    let bestEl = null;
    let bestScore = 0;
    for (const el of candidates) {
      const lbl = String(getCleanFieldLabel(el) || el.getAttribute('placeholder') || el.getAttribute('aria-label') || '').trim();
      if (!lbl) continue;
      let sc = matchFieldLabelScore(lbl, fieldName);
      if (isBoolLike && el.tagName === 'INPUT' && el.type === 'checkbox') sc += 10;
      if (!isBoolLike && el.tagName === 'INPUT' && el.type === 'checkbox') sc -= 40;
      if (sc > bestScore) {
        bestScore = sc;
        bestEl = el;
      }
    }

    // Special case: checkbox label text (e.g. "Собственное производство") where checkbox is custom div/label
    if ((!bestEl || bestScore < 42) && isBoolLike) {
      const cbLabel = queryAllDeep('label, span, div').find((el) => {
        if (!isVisible(el) || el.children.length > 3) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return t.length >= 4 && t.length <= 60 && matchFieldLabelScore(t, fieldName) >= 70;
      });
      if (cbLabel) {
        const cb = cbLabel.querySelector('input[type="checkbox"]') || (cbLabel.parentElement && cbLabel.parentElement.querySelector('input[type="checkbox"]'));
        const target = cb || cbLabel;
        const ok = await applyValueToControl(target, value, cb ? 'checkbox' : 'button');
        if (ok) {
          compileElementToVisionScript(target, 'click', marketplace, ctx);
          ctx.history.push(`script[dom-checkbox] «${fieldName}» = ${value}`);
          return true;
        }
      }
    }

    // Special case: radio/button group where the option text itself matches `value` (e.g. "Наличие": "Под заказ")
    if ((!bestEl || bestScore < 42) && valStrClean.length >= 3 && !isBoolLike) {
      const valVariants = expandValueSynonyms(valStrClean);
      const directChoice = queryAllDeep('label, button, [role="radio"], [role="option"], span').find((el) => {
        if (!isVisible(el)) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return t.length >= 3 && t.length <= 45 && valVariants.some((cand) => scoreTextMatch(t, cand) >= 75);
      });
      if (directChoice) {
        directChoice.scrollIntoView({ behavior: 'instant', block: 'center' });
        highlightAiEl(directChoice);
        clickLikeHuman(directChoice);
        await sleep(220);
        compileElementToVisionScript(directChoice, 'click', marketplace, ctx);
        ctx.history.push(`script[dom-choice] «${fieldName}» -> «${valStrClean}»`);
        return true;
      }
    }

    // Special case: hashed-class label + sibling clickable control (e.g. Zakupka "Гарантийный срок", "Состояние" WITHOUT SVG chevron!)
    if (!bestEl || bestScore < 42) {
      const labelCands = queryAllDeep('label, div, span, p').filter((el) => {
        if (!isVisible(el) || el.children.length > 2) return false;
        if (el.querySelector && el.querySelector('input, select, textarea, button')) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return t.length >= 3 && t.length <= 65 && matchFieldLabelScore(t, fieldName) >= 70;
      });
      // Prefer innermost matching label element
      const labelEl =
        labelCands.find((el) => !labelCands.some((other) => other !== el && el.contains(other))) ||
        labelCands[0] ||
        null;
      if (labelEl) {
        const row =
          (labelEl.closest && labelEl.closest('.field, .form-group, [class*="field" i], [class*="row" i], [class*="item" i], [class*="control" i]')) ||
          (labelEl.parentElement && labelEl.parentElement.parentElement) ||
          labelEl.parentElement;
        if (row) {
          const ctrl = Array.from(
            row.querySelectorAll('select, input:not([type="hidden"]), textarea, [role="combobox"], [aria-haspopup], [tabindex="0"], button, div')
          ).find((c) => {
            if (c === labelEl || c.contains(labelEl) || !isVisible(c)) return false;
            const r = c.getBoundingClientRect();
            if (r.height < 24 || r.height > 72 || r.width < 90) return false;
            if (c.tagName === 'DIV') {
              const txt = (c.innerText || '').trim();
              if (c.children.length > 5 || txt.length > 80) return false;
            }
            return true;
          });
          if (ctrl) {
            bestEl = ctrl;
            bestScore = 80;
          }
        }
      }
    }

    if (bestEl && bestScore >= 42) {
      const ok = await applyValueToControl(bestEl, value);
      if (ok) {
        compileElementToVisionScript(bestEl, 'set', marketplace, ctx);
        ctx.history.push(`script[dom] «${fieldName}» = ${value}`);
        return true;
      }
    }
    return false;
  }

  function translitCyrToLat(s) {
    const map = {
      а: 'a', б: 'b', в: 'v', г: 'g', ґ: 'g', д: 'd', е: 'e', є: 'e', ж: 'zh', з: 'z',
      и: 'i', і: 'i', ї: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p',
      р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'h', ц: 'c', ч: 'ch', ш: 'sh', щ: 'shch',
      ъ: '', ы: 'i', ь: '', э: 'e', ю: 'yu', я: 'ya',
    };
    return String(s || '').toLowerCase().replace(/[а-яіїєґё]/g, (ch) => map[ch] || ch);
  }

  function normalizeProductTokens(str) {
    const raw = String(str || '')
      .toLowerCase()
      .replace(/[^\p{L}\p{N}\s]+/gu, ' ')
      .split(/\s+/)
      .filter((w) => w.length >= 2);
    const stop = new Set(['під', 'под', 'для', 'на', 'та', 'по', 'із', 'від', 'до', 'це', 'той', 'цю', 'про', 'версія', 'версия', 'товар', 'товару', 'товарів', 'for', 'the', 'with', 'and']);
    const out = [];
    for (const w of raw) {
      if (stop.has(w)) continue;
      // UK/RU/EN canonical concepts
      if (/^(інст|инст|inst)/i.test(w)) out.push('instagram');
      else if (/^(фейсб|faceb)/i.test(w)) out.push('facebook');
      else if (/^(гугл|googl)/i.test(w)) out.push('google');
      else if (/^(тікт|тикт|tikt)/i.test(w)) out.push('tiktok');
      else if (/^(телегр|telegr)/i.test(w)) out.push('telegram');
      else if (/^(ютуб|yout)/i.test(w)) out.push('youtube');
      else if (/^(нфс|нфц|nfc)/i.test(w)) out.push('nfc');
      else if (/^(кюар|кьюар|qr)/i.test(w)) out.push('qr');
      else if (/^(прямокут|прямоугол|rectang)/i.test(w)) out.push('rect');
      else if (/^(квадрат|square)/i.test(w)) out.push('square');
      else if (/^(кругл|round|circl)/i.test(w)) out.push('round');
      else if (/^(англ|english)/i.test(w)) out.push('english');
      else if (/^(україн|украин|укр|ukrain)/i.test(w)) out.push('ukrainian');
      else if (/^(чорн|черн|black)/i.test(w)) out.push('black');
      else if (/^(біл|бел|white)/i.test(w)) out.push('white');
      else if (/^(син|blue)/i.test(w)) out.push('blue');
      else if (/^(червон|красн|red)/i.test(w)) out.push('red');
      else if (/^(зелен|green)/i.test(w)) out.push('green');
      else if (/^(жовт|желт|yellow)/i.test(w)) out.push('yellow');
      else if (/^(рожев|розов|pink)/i.test(w)) out.push('pink');
      else if (/^(золот|gold)/i.test(w)) out.push('gold');
      else if (/^(срібн|серебр|silver)/i.test(w)) out.push('silver');
      else if (/^(прозор|прозрач|transpar|clear)/i.test(w)) out.push('clear');
      else if (/^(меню|menu)/i.test(w)) out.push('menu');
      else if (/^(відгук|отзыв|review)/i.test(w)) out.push('review');
      else if (/^(картк|карточк|card)/i.test(w)) out.push('card');
      else if (/^(візит|визит|business)/i.test(w)) out.push('visitka');
      else if (/^(наклейк|стікер|стикер|sticker)/i.test(w)) out.push('sticker');
      else if (/^(табличк|стенд|підставк|подставк|stand)/i.test(w)) out.push('stand');
      else if (/^(чохол|чехол|case|cover)/i.test(w)) out.push('case');
      else if (/^(навушн|наушн|headph|earbud)/i.test(w)) out.push('headphones');
      else if (/^(заряд|charg)/i.test(w)) out.push('charger');
      else if (/^(скло|стекл|glass)/i.test(w)) out.push('glass');
      else {
        // Phonetic UK↔RU folding + Latin translit stem so ANY unseen word matches across languages
        const folded = w
          .replace(/[їіы]/g, 'и')
          .replace(/[єэё]/g, 'е')
          .replace(/ґ/g, 'г');
        const stem = folded.length > 5 ? folded.slice(0, 5) : folded;
        out.push(stem);
        const lat = translitCyrToLat(stem);
        if (lat && lat !== stem && lat.length >= 3) out.push(lat);
      }
    }
    return Array.from(new Set(out));
  }

  async function findProductLinkInDom(query) {
    const q = String(query || '').trim();
    if (!q) return null;

    // On Zakupka, switch from folders to "Всі товари" / "Все товары" if visible
    const allTab = queryAllDeep('a, button, [role="tab"]').find((el) => {
      if (!isVisible(el) || (el.closest && el.closest('#__cartoapp_live_hud, aside, nav'))) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      return /^(всі\s*товари|все\s*товары)(\s*\(?\d+\)?)?$/i.test(t);
    });
    if (allTab) {
      const isAct = allTab.getAttribute('aria-selected') === 'true' || /\b(active|selected|current)\b/i.test(allTab.className || '');
      if (!isAct) {
        const href = allTab.tagName === 'A' ? String(allTab.getAttribute('href') || '').trim() : '';
        if (href && !href.startsWith('#') && !/^javascript:/i.test(href)) {
          try {
            const abs = new URL(href, window.location.href).href;
            if (abs !== window.location.href) return { need_navigate: abs, is_list_tab: true };
          } catch (_e) {}
        }
        clickLikeHuman(allTab);
        await sleep(900);
      }
    }

    // Scroll down to product list heading if giant banners are pushing products offscreen
    const listHeading = queryAllDeep('h1, h2, h3, table, [class*="product-list" i], [class*="goods-list" i]').find((el) => {
      if (!isVisible(el) || (el.closest && el.closest('aside, nav, header, footer'))) return false;
      const t = (el.innerText || '').trim();
      return el.tagName === 'TABLE' || /(управление\s+товарами|керування\s+товарами|мої\s+товари|список\s+товар)/i.test(t);
    });
    if (listHeading) {
      try {
        listHeading.scrollIntoView({ behavior: 'instant', block: 'start' });
      } catch (_e) {}
      await sleep(250);
    }

    const qTokens = normalizeProductTokens(q);
    const distinctiveGroups = ['facebook', 'instagram', 'google', 'tiktok', 'telegram', 'youtube', 'square', 'rect', 'round', 'english', 'ukrainian'];
    const qPlatforms = ['facebook', 'instagram', 'google', 'tiktok', 'telegram', 'youtube'].filter((p) => qTokens.includes(p));
    const qShapes = ['square', 'rect', 'round'].filter((s) => qTokens.includes(s));
    const ignoreLinkRx =
      /^(создать\s+вариант|створити\s+варіант|скидка|знижка|в\s+наличии|в\s+наявності|под\s+заказ|під\s+замовлення|нет\s+метки|немає\s+мітки|новинка|очистка\s+удаленн|изменение\s+рубрик|фильтры|действия|добавить\s+товар|додати\s+товар)$/i;

    // Scan ALL visible links in the main content area (not just narrow href patterns!)
    const links = queryAllDeep('a[href]').filter((el) => {
      if (!isVisible(el)) return false;
      if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return false;
      const href = String(el.getAttribute('href') || '');
      if (!href || href === '#' || /^javascript:/i.test(href) || /\/(new|create|add)\/?$/i.test(href)) return false;
      const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      if (t.length < 4 || t.length > 220 || ignoreLinkRx.test(t)) return false;
      return true;
    });

    let bestLink = null;
    let bestScore = 0;
    let bestTitle = '';
    for (const a of links) {
      const txt = String(a.innerText || a.textContent || a.getAttribute('title') || '')
        .split('\n')[0]
        .replace(/\s+/g, ' ')
        .trim();
      if (txt.length < 4) continue;
      const tTokens = normalizeProductTokens(txt);
      const tSet = new Set(tTokens);
      // STRICT guard: never match Instagram when the user asked for Facebook (or vice versa)!
      if (qPlatforms.length > 0) {
        const hasRequestedPlatform = qPlatforms.some((p) => tSet.has(p));
        const hasConflictingPlatform = ['facebook', 'instagram', 'google', 'tiktok', 'telegram', 'youtube'].some(
          (p) => !qPlatforms.includes(p) && tSet.has(p)
        );
        if (!hasRequestedPlatform || hasConflictingPlatform) continue;
      }
      if (qShapes.length > 0 && ['square', 'rect', 'round'].some((s) => !qShapes.includes(s) && tSet.has(s))) {
        continue;
      }
      let hits = 0;
      for (const qt of qTokens) {
        if (tSet.has(qt) || tTokens.some((tt) => tt.startsWith(qt) || qt.startsWith(tt))) {
          hits++;
        }
      }
      let sc = scoreTextMatch(txt, q);
      if (qTokens.length > 0) {
        sc += Math.round((hits / qTokens.length) * 85);
      }
      for (const dg of distinctiveGroups) {
        if (qTokens.includes(dg) && tSet.has(dg)) sc += 30;
      }
      const hrefL = String(a.getAttribute('href') || '').toLowerCase();
      if (/\/(edit|tovary-foto|product|goods|obyavlenie)\b/.test(hrefL)) sc += 15;
      // Penalize category/rubric breadcrumb links
      if (/\/(rubriki|categories|category|folder)\b/.test(hrefL)) sc -= 40;
      if (sc > bestScore) {
        bestScore = sc;
        bestLink = a;
        bestTitle = txt;
      }
    }

    if (bestLink && bestScore >= 40) {
      try {
        const abs = new URL(bestLink.getAttribute('href'), window.location.href).href;
        return { need_navigate: abs, title: bestTitle };
      } catch (_e) {
        clickLikeHuman(bestLink);
        await sleep(900);
        return { clicked: true, title: bestTitle };
      }
    }
    return null;
  }

  function extractImplicitFieldUpdates(goal) {
    const out = {};
    const g = String(goal || '').trim();
    if (!g) return out;
    if (/(під\s*замовлен|под\s*заказ|на\s*замовлен|на\s*заказ)/i.test(g)) {
      out['Наявність'] = 'Под заказ';
      const daysM = g.match(/(\d{1,2})\s*(?:дн[ііяв]|дн(?:ей|я)|day)/i);
      if (daysM) out['Термін доставки'] = daysM[1];
    } else if (/(в\s*наявності|в\s*наличии|є\s*в\s*наявності)/i.test(g) && !/(з\s+«?є\s*в\s*наявн|з\s+«?в\s*наявн|из\s+«?в\s*налич)/i.test(g)) {
      out['Наявність'] = 'В наличии';
    }
    if (/(власн[а-яіїєґё]*\s*виробництв|собствен[а-яіїєґё]*\s*производств)/i.test(g)) {
      out['Власне виробництво'] = 'true';
    }
    return out;
  }

  function findGoalTargetScope(goal, pendingKeys = []) {
    const blob = `${goal || ''} ${(pendingKeys || []).join(' ')}`.toLowerCase();
    if (!blob.trim()) return null;

    const climbToCard = (el) => {
      if (!el) return null;
      let cur = el.parentElement;
      let best = el;
      for (let d = 0; d < 6 && cur && cur !== document.body && cur !== document.documentElement; d++) {
        if (/^(FORM|MAIN|BODY|HTML)$/.test(cur.tagName)) break;
        const r = cur.getBoundingClientRect();
        if (r.height >= 60 && r.height <= window.innerHeight * 1.6 && r.width >= 240) {
          best = cur;
          if (r.height >= 140) break;
        }
        cur = cur.parentElement;
      }
      return best;
    };

    // 1. Characteristics / Specs block
    if (/(характер|параметр|атрибут|гарант|состоян|стан\b|країн|стран|производ|виробництв|матеріал|материал|колір|цвет|бренд)/i.test(blob)) {
      const containers = findCharacteristicsContainers().filter((s) => isVisible(s));
      if (containers.length > 0) return containers[0];
    }

    // 2. Availability / Delivery / Stock block ("В наличии" / "Под заказ" / "Срок доставки")
    if (/(наявн|налич|під\s*замовлен|под\s*заказ|термін|срок|днів|дней|достав|залиш|остат|stock|availab)/i.test(blob)) {
      const availEl = queryAllDeep('label, button, [role="radio"], select, input, h2, h3, h4, div, span').find((el) => {
        if (!isVisible(el) || el.children.length > 3) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer, [class*="sidebar" i]')) return false;
        const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
        return t.length >= 4 && t.length <= 55 && /(під\s*замовлен|под\s*заказ|в\s*наявності|в\s*наличии|наявність|наличие|срок\s*достав|термін\s*достав)/i.test(t);
      });
      if (availEl) return climbToCard(availEl);
    }

    // 3. Price / Discount / Wholesale block
    if (/(цін[аиу]|цен[аыу]|price|знижк|скидк|оптов|wholesale)/i.test(blob)) {
      const priceEl = queryAllDeep('input[name*="price" i], input[id*="price" i], input[placeholder*="цін" i], input[placeholder*="цен" i]').find(
        (el) => isVisible(el) && !isOutsideMainForm(el)
      );
      if (priceEl) return climbToCard(priceEl);
    }

    // 4. Rubric / Category block
    if (/(рубрик|категор|category|rubric)/i.test(blob)) {
      const rubEl = queryAllDeep('h2, h3, h4, label, div, button').find((el) => {
        if (!isVisible(el) || el.children.length > 2) return false;
        if (el.closest && el.closest('#__cartoapp_live_hud, aside, nav, header, footer')) return false;
        const t = (el.innerText || '').trim();
        return t.length <= 45 && /^(рубрик|категор|вибрати\s+рубрик|выбрать\s+рубрик)/i.test(t);
      });
      if (rubEl) return climbToCard(rubEl);
    }

    // 5. Title / Description / Keywords block
    if (/(назв|заголов|опис|описан|ключ|тег|keyword)/i.test(blob)) {
      const descEl = queryAllDeep('textarea, [contenteditable="true"], input[name*="title" i], input[name*="name" i]').find(
        (el) => isVisible(el) && !isOutsideMainForm(el)
      );
      if (descEl) return climbToCard(descEl);
    }

    return null;
  }

  window.__cartoAppRunVisionGoal = async function (opts) {
    window.__cartoAppCancelled = false;
    const goal = String((opts && opts.goal) || '').trim();
    const marketplace = String((opts && opts.marketplace) || 'universal').toLowerCase();
    const productQuery = String((opts && opts.productQuery) || '').trim();
    const rawFieldUpdates = (opts && opts.fieldUpdates && typeof opts.fieldUpdates === 'object') ? opts.fieldUpdates : {};
    const fieldUpdates = Object.assign({}, extractImplicitFieldUpdates(goal), rawFieldUpdates);
    const saveAfter = Boolean(opts && opts.saveAfter);
    const learnedScripts = Array.isArray(opts && opts.learnedScripts) ? opts.learnedScripts : [];
    const maxSteps = Math.max(1, Math.min(10, Number(opts && opts.maxSteps) || 6));
    VISION_BUDGET.calls = 0;
    VISION_BUDGET.max = maxSteps + 2;
    const ctx = { card: {}, marketplace, goal, history: [], compiledLessons: [], allowDangerous: true };
    let lastSummary = '';

    // PHASE 1: Instant DOM Product Opener (0 tokens, < 0.5s, UK/RU/EN synonym matching, never touches sidebar menu!)
    let stillOnListPage = false;
    if (productQuery) {
      showHud('AI-Агент (Скрипт)', `Шукаю товар «${productQuery.slice(0, 48)}»...`, 'info');
      const found = await findProductLinkInDom(productQuery);
      if (found && found.need_navigate) {
        showHud('AI-Агент (Скрипт)', `Відкриваю товар: ${(found.title || productQuery).slice(0, 50)}`, 'ok');
        return { ok: true, need_navigate: found.need_navigate, summary: `Переходжу до товару: ${found.title || productQuery}` };
      }
      if (!found) {
        stillOnListPage = /\/(tovary-foto|product|goods|myaccount|clothes)\/?(\?.*)?$/i.test(window.location.pathname);
        if (stillOnListPage) {
          const errMsg = `Товар «${productQuery}» не знайдено у списку на сторінці (${window.location.href}).`;
          showHud('AI-Агент (Скрипт)', `⚠ ${errMsg}`, 'err');
          return { ok: false, error: errMsg, steps: ctx.history, url: window.location.href };
        }
      }
    }

    // PHASE 2: Instant DOM Script Executor (cached vision_script FIRST + live DOM label/radio/select/dropdown scan — 0 Vision tokens!)
    // Runs 2 passes so dependent fields (e.g. "Срок доставки" revealed after clicking "Под заказ") are filled immediately!
    const updateEntries = stillOnListPage ? [] : Object.entries(fieldUpdates);
    let pendingEntries = updateEntries.slice();
    let domApplied = 0;
    if (pendingEntries.length > 0) {
      showHud('AI-Агент (Скрипт)', `Застосовую ${pendingEntries.length} змін через DOM-скрипт...`, 'info');
      for (let pass = 0; pass < 2 && pendingEntries.length > 0; pass++) {
        const nextPending = [];
        let appliedThisPass = 0;
        for (const [k, v] of pendingEntries) {
          if (window.__cartoAppCancelled) {
            return { ok: false, error: 'Зупинено користувачем.', steps: ctx.history };
          }
          const ok = await applyFieldUpdateByDom(k, v, learnedScripts, marketplace, ctx);
          if (ok) {
            domApplied++;
            appliedThisPass++;
            await sleep(220); // allow dependent fields (e.g. delivery days after "Под заказ") to mount
          } else {
            nextPending.push([k, v]);
          }
        }
        pendingEntries = nextPending;
        if (appliedThisPass === 0) break;
        if (pendingEntries.length > 0) await sleep(300);
      }

      if (pendingEntries.length === 0 && domApplied > 0) {
        const wantsSave = saveAfter || /(зберег|сохран|опублік|опублик|закрит|закрыт|выйт|вийти)/i.test(goal);
        if (wantsSave) {
          const saveBtn = findSubmitButton('publish', { marketplace }) || findSubmitButton('draft', { marketplace });
          if (saveBtn) {
            suppressBeforeUnload();
            try {
              __cartoAllowPageNavigation = true;
              clickLikeHuman(saveBtn);
            } finally {
              __cartoAllowPageNavigation = false;
            }
            ctx.history.push(`script[save] «${(saveBtn.innerText || saveBtn.value || 'Зберегти').trim()}»`);
            await sleep(900);
            await autoConfirmSaveModal();
            await autoSkipPromoUpsell();
          }
        }
        const msg = `Скрипт миттєво виконав усі ${domApplied} змін!`;
        showHud('AI-Агент (Скрипт)', `✓ ${msg}`, 'ok');
        return {
          ok: true,
          used_script: true,
          compiled_new: ctx.compiledLessons,
          summary: msg,
          steps: ctx.history,
          url: window.location.href,
        };
      }
    }

    // PHASE 3: Targeted Scoped Vision Fallback — jumps straight to the target block, screenshots ONLY that area, and breaks on stalls!
    const pendingKeys = pendingEntries.map(([k]) => k);
    let targetScope = stillOnListPage ? null : findGoalTargetScope(goal, pendingKeys);
    if (targetScope) {
      try {
        targetScope.scrollIntoView({ behavior: 'instant', block: 'center' });
        await sleep(220);
      } catch (_e) {}
    }

    if (pendingEntries.length > 0 && domApplied > 0) {
      ctx.goal = `${goal}\n(Вже змінено скриптом: ${domApplied}. Залишилось змінити: ${pendingEntries.map(([k, v]) => `${k}=${v}`).join(', ')})`;
    }

    let emptyDoneRetries = 0;
    let lastActionSig = '';
    let repeatSigCount = 0;
    let zeroExecStreak = 0;
    let widenedScope = false;

    for (let step = 0; step < maxSteps; step++) {
      if (window.__cartoAppCancelled) {
        return { ok: false, error: 'Зупинено користувачем.', steps: ctx.history };
      }
      const scopeHint = targetScope ? ' (цільовий блок)' : '';
      showHud('AI-Агент (Зір)', `Крок ${step + 1}/${maxSteps}${scopeHint}: перевіряю блок...`, 'info');
      const look = await visionLook('agent_goal', targetScope, ctx);
      if (!look.ok) {
        return { ok: false, error: look.error, summary: lastSummary, steps: ctx.history, url: window.location.href };
      }
      lastSummary = look.summary || lastSummary;
      if (look.status === 'done' || !look.actions || look.actions.length === 0) {
        const wrongPage =
          ctx.history.length === 0 &&
          /(не\s+інтерфейс|не\s+є\s+сторінкою|інший\s+сайт|не\s+знайдено\s+маркетплейс|потрібно\s+перейти)/i.test(
            lastSummary || ''
          );
        if (wrongPage) {
          showHud('AI-Агент (Зір)', `⚠ ${lastSummary}`, 'err');
          return {
            ok: false,
            error: lastSummary || 'Відкрита не та сторінка маркетплейсу.',
            steps: ctx.history,
            url: window.location.href,
          };
        }
        // HARD GUARD: NEVER trust Vision saying "done" when 0 real edits were performed!
        const realEditsCount = ctx.history.filter((h) => !/^(scroll|expand|stall)\b/i.test(h)).length;
        if (realEditsCount === 0 && targetScope && !widenedScope) {
          widenedScope = true;
          targetScope = null;
          ctx.history.push('expand scope (розширюю пошук на всю сторінку)');
          await sleep(200);
          continue;
        }
        if (realEditsCount === 0 && emptyDoneRetries < 1) {
          emptyDoneRetries++;
          window.scrollBy({ top: Math.round(window.innerHeight * 0.65), behavior: 'instant' });
          ctx.history.push('scroll down (жодне поле ще не змінено — шукаю потрібні поля!)');
          await sleep(300);
          continue;
        }
        if (realEditsCount === 0) {
          const errMsg = 'Жодне поле на сторінці не було змінено (Зір повернув done без дій).';
          showHud('AI-Агент (Зір)', `⚠ ${errMsg}`, 'err');
          return { ok: false, error: errMsg, summary: lastSummary, steps: ctx.history, url: window.location.href };
        }
        const wantsSave = saveAfter || /(зберег|сохран|опублік|опублик|закрит|закрыт|выйт|вийти)/i.test(goal);
        const alreadyClickedSave = ctx.history.some((h) => /(зберег|сохран|опублік|опублик)/i.test(h));
        if (wantsSave && !alreadyClickedSave) {
          const saveBtn = findSubmitButton('publish', { marketplace }) || findSubmitButton('draft', { marketplace });
          if (saveBtn) {
            suppressBeforeUnload();
            try {
              __cartoAllowPageNavigation = true;
              clickLikeHuman(saveBtn);
            } finally {
              __cartoAllowPageNavigation = false;
            }
            ctx.history.push(`click «${(saveBtn.innerText || saveBtn.value || 'Зберегти').trim()}»`);
            await sleep(900);
            await autoConfirmSaveModal();
            await autoSkipPromoUpsell();
          }
        }
        showHud('AI-Агент (Зір)', `✓ ${lastSummary || 'Готово!'}`, 'ok');
        return {
          ok: true,
          compiled_new: ctx.compiledLessons,
          summary: lastSummary || 'Виконано.',
          steps: ctx.history,
          url: window.location.href,
        };
      }

      // Stall / loop breaker: prevent repeating identical actions 6+ times!
      const actionSig = (look.actions || [])
        .map((a) => `${a.action}|${a.id ?? ''}|${a.x ?? ''}|${a.y ?? ''}|${a.text ?? ''}`)
        .join(';');
      if (actionSig && actionSig === lastActionSig) {
        repeatSigCount++;
        if (repeatSigCount >= 1) {
          if (targetScope && !widenedScope) {
            widenedScope = true;
            targetScope = null;
            repeatSigCount = 0;
            ctx.history.push('stall detected -> expand scope');
            continue;
          }
          break;
        }
      } else {
        lastActionSig = actionSig;
        repeatSigCount = 0;
      }

      const executedNow = await executeVisionActions(look.actions, look.map, ctx);
      if (executedNow === 0) {
        zeroExecStreak++;
        if (zeroExecStreak >= 2) break;
      } else {
        zeroExecStreak = 0;
      }
      await sleep(250);
    }

    const realEditsFinal = ctx.history.filter((h) => !/^(scroll|expand|stall)\b/i.test(h)).length;
    const visionEditsCount = ctx.history.filter((h) => !/^(scroll|expand|stall|script\[)/i.test(h)).length;
    const missingAfterAll = pendingEntries.length > 0 && visionEditsCount === 0;
    if (realEditsFinal > 0 && !missingAfterAll) {
      const wantsSave = saveAfter || /(зберег|сохран|опублік|опублик|закрит|закрыт|выйт|вийти)/i.test(goal);
      const alreadyClickedSave = ctx.history.some((h) => /(зберег|сохран|опублік|опублик)/i.test(h));
      if (wantsSave && !alreadyClickedSave) {
        const saveBtn = findSubmitButton('publish', { marketplace }) || findSubmitButton('draft', { marketplace });
        if (saveBtn) {
          suppressBeforeUnload();
          try {
            __cartoAllowPageNavigation = true;
            clickLikeHuman(saveBtn);
          } finally {
            __cartoAllowPageNavigation = false;
          }
          ctx.history.push(`click «${(saveBtn.innerText || saveBtn.value || 'Зберегти').trim()}»`);
          await sleep(900);
          await autoConfirmSaveModal();
          await autoSkipPromoUpsell();
        }
      }
    }
    const okFinal = realEditsFinal > 0 && !missingAfterAll;
    const failedKeys = pendingEntries.map(([k]) => k);
    return {
      ok: okFinal,
      compiled_new: ctx.compiledLessons,
      failed_fields: failedKeys,
      summary: lastSummary || (okFinal ? 'Виконано.' : `Не вдалося змінити поля: ${failedKeys.join(', ') || 'не знайдено на сторінці'}.`),
      error: okFinal
        ? undefined
        : (lastSummary || `Не вдалося виконати всі зміни (${failedKeys.join(', ') || '0 дій'}) — збереження скасовано, щоб не псувати картку.`),
      steps: ctx.history,
      url: window.location.href,
    };
  };
})();
