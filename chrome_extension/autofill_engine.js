/**
 * CartoApp Visual Live Autofill Engine v1.1 — injected directly into the user's
 * active Chrome marketplace tab (Zakupka.com, Prom.ua, Rozetka, Bigl.ua, OLX, Хорошоп).
 * Supports standard forms, React/Vue SPA modals, and same-origin iframes.
 */
(function () {
  'use strict';

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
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

  function queryAllDeep(selector) {
    const out = [];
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
    const win = el.ownerDocument.defaultView || window;
    const style = win.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 4 && rect.height > 4;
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
        minWidth: '300px',
        maxWidth: '420px',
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
    const borderColor = tone === 'ok' ? '#10b981' : tone === 'warn' ? '#f59e0b' : tone === 'err' ? '#ef4444' : '#0080ff';
    hud.style.borderColor = borderColor;
    hud.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:4px;">
        <div style="font-weight:700;font-size:13px;color:#38bdf8;">CartoApp · Живе заповнення</div>
        <button id="__cartoapp_hud_close" style="background:none;border:none;color:#94a3b8;cursor:pointer;font-size:15px;padding:0 4px;">✕</button>
      </div>
      <div style="font-weight:600;color:#fff;margin-bottom:2px;">${String(title || '').replace(/</g, '&lt;')}</div>
      <div style="color:#cbd5e1;font-size:12px;">${String(subtitle || '').replace(/</g, '&lt;')}</div>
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

  function getFieldContext(el) {
    const doc = el.ownerDocument || document;
    const parts = [
      el.getAttribute('name') || '',
      el.getAttribute('id') || '',
      el.getAttribute('placeholder') || '',
      el.getAttribute('aria-label') || '',
      el.getAttribute('data-testid') || '',
      el.getAttribute('data-name') || '',
      el.getAttribute('title') || '',
    ];
    if (el.id) {
      try {
        const lbl = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl) parts.push(lbl.innerText || '');
      } catch (_e) {}
    }
    const parentLabel = el.closest('label');
    if (parentLabel) parts.push(parentLabel.innerText || '');

    // Check immediate previous sibling label/span/div (very common in Zakupka / React forms)
    const prev = el.previousElementSibling;
    if (prev && (prev.innerText || '').length <= 80) {
      parts.push(prev.innerText || '');
    }
    if (el.parentElement && el.parentElement.previousElementSibling) {
      const pprev = el.parentElement.previousElementSibling;
      if ((pprev.innerText || '').length <= 80) parts.push(pprev.innerText || '');
    }

    const row = el.closest('tr, .form-group, .field, .row, .b-input, [class*="field"], [class*="row"], [class*="item"], [class*="input"]');
    if (row) {
      const lblEl = row.querySelector('label, th, .label, [class*="label"], [class*="title"], [class*="caption"]');
      if (lblEl && lblEl !== el) parts.push((lblEl.innerText || '').slice(0, 100));
    }
    return parts.join(' ').replace(/\s+/g, ' ').trim().toLowerCase();
  }

  function getVisibleTextInputs() {
    return queryAllDeep(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]):not([type="password"]):not([type="search"])'
    ).filter((el) => isVisible(el) && !el.disabled && !el.readOnly);
  }

  function findBestInput(matchFn, excludeFn) {
    const inputs = getVisibleTextInputs();
    for (const el of inputs) {
      const ctx = getFieldContext(el);
      if (excludeFn && excludeFn(ctx, el)) continue;
      if (matchFn(ctx, el)) return el;
    }
    return null;
  }

  function selectBestOption(selEl, targetText) {
    if (!selEl || selEl.tagName !== 'SELECT' || !selEl.options.length) return false;
    const target = String(targetText || '').toLowerCase().trim();
    const tokens = target.split(/\s+/).filter((t) => t.length >= 2);
    let bestOpt = null;
    let bestScore = 0;

    for (const opt of Array.from(selEl.options)) {
      const val = (opt.value || '').trim();
      const txt = (opt.textContent || '').toLowerCase().trim();
      if (!val || txt.includes('оберіть') || txt.includes('выберите') || txt === '---') continue;
      if (txt === target || val.toLowerCase() === target) {
        bestOpt = opt;
        bestScore = 100;
        break;
      }
      let score = 0;
      if (txt.includes(target) || target.includes(txt)) score += 60;
      for (const tk of tokens) {
        if (txt.includes(tk)) score += 15;
      }
      if (score > bestScore) {
        bestScore = score;
        bestOpt = opt;
      }
    }
    if (!bestOpt || bestScore < 15) return false;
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

  function hasProductFormOpen() {
    const titleEl = findBestInput(
      (ctx) => /(name_uk|title_uk|product.?name|товар|назв|наимен|заголов|\bname\b|\btitle\b)/.test(ctx),
      (ctx) => /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|email|phone|тел|sku|артикул|login|парол)/.test(ctx)
    );
    const priceEl = findBestInput(
      (ctx) => /(price|цін|цен|вартіст|стоимост)/.test(ctx),
      (ctx) => /(search|пошук|поиск|old|стар|discount|зниж|скид)/.test(ctx)
    );
    const textareas = queryAllDeep('textarea').filter((el) => isVisible(el) && !el.disabled);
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

    // Find "Додати товар" / "Добавить товар" — explicitly EXCLUDE help videos ("Як додати товар")!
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

    // Prefer genuine <a> / <button> elements first, then step cards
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
        highlightEl(btn);
        btn.click();
        return { needs_login: false, clicked_add_button: true, clicked_label: labelTxt };
      }
    }

    // Fallback link href matching /add or /create inside cabinet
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

  async function fillCardForm(payload) {
    const card = payload.card || {};
    const settings = payload.settings || {};
    const photos = Array.isArray(payload.photos) ? payload.photos : [];
    const filled = [];
    const warnings = [];
    const stepDelay = Math.max(250, Math.min(1000, (Number(settings.human_delay_min_sec) || 0.6) * 400));

    showHud(card.title_uk || 'Товар', 'Очікую завантаження полів форми...', 'info');

    // Poll up to 8 seconds for SPA modal / iframe form fields to finish mounting
    for (let i = 0; i < 20; i++) {
      if (hasProductFormOpen()) break;
      await sleep(400);
    }

    // 1. Category select
    if (settings.fill_category !== false && (card.category_hint || card.category_id)) {
      const catSelects = queryAllDeep('select').filter(isVisible);
      const catSel = catSelects.find((el) => /(categor|rubric|group|категор|рубрик|груп)/i.test(getFieldContext(el)));
      if (catSel && selectBestOption(catSel, card.category_hint || card.category_id)) {
        filled.push('category');
        showHud(card.title_uk, '✓ Обрано категорію', 'info');
        await sleep(stepDelay + 400);
      }
    }

    // 2. Title (UK / primary)
    if (settings.fill_title !== false && card.title_uk) {
      const titleEl = findBestInput(
        (ctx) => /(name_uk|title_uk|product.?name|товар|назв|наимен|заголов|\bname\b|\btitle\b)/.test(ctx),
        (ctx) => /(search|пошук|поиск|розділ|раздел|brand|бренд|виробник|производ|email|phone|тел|sku|артикул|login|парол|_ru\b|рус|росій)/.test(ctx)
      );
      if (titleEl) {
        highlightEl(titleEl);
        setNativeValue(titleEl, card.title_uk);
        filled.push('title');
        showHud(card.title_uk, '✓ Заповнено назву товару', 'info');
        await sleep(stepDelay);
      }
    }

    // 3. SKU / Артикул / Код
    if (settings.fill_sku !== false && card.sku) {
      const skuEl = findBestInput(
        (ctx) => /(sku|article|artikul|артикул|код\s*товар|\bcode\b)/.test(ctx),
        (ctx) => /(zip|пошт|promo|промо|sms|телефон|phone|пошук|поиск)/.test(ctx)
      );
      if (skuEl) {
        highlightEl(skuEl);
        setNativeValue(skuEl, card.sku);
        filled.push('sku');
        showHud(card.title_uk, `✓ Артикул: ${card.sku}`, 'info');
        await sleep(stepDelay);
      }
    }

    // 4. Brand / Виробник
    if (settings.fill_specs !== false && card.brand) {
      const brandEl = findBestInput(
        (ctx) => /(brand|vendor|manufacturer|бренд|виробник|производ|торгов)/.test(ctx),
        (ctx) => /(country|країн|стран|пошук|поиск)/.test(ctx)
      );
      if (brandEl) {
        highlightEl(brandEl);
        setNativeValue(brandEl, card.brand);
        filled.push('brand');
        await sleep(stepDelay);
      }
    }

    // 5. Price / Ціна
    if (settings.fill_price !== false && card.price !== null && card.price !== undefined) {
      const priceEl = findBestInput(
        (ctx) => /(price|цін|цен|вартіст|стоимост)/.test(ctx),
        (ctx) => /(old|стар|discount|зниж|скид|опт|wholesale|from|від|до\b|max|min|пошук|поиск)/.test(ctx)
      );
      if (priceEl) {
        highlightEl(priceEl);
        setNativeValue(priceEl, String(card.price));
        filled.push('price');
        showHud(card.title_uk, `✓ Ціна: ${card.price} ${card.currency || 'грн'}`, 'info');
        await sleep(stepDelay);
      }
    }

    // 6. Keywords / Ключові слова
    if (settings.fill_keywords !== false && card.keywords_uk && card.keywords_uk.length) {
      const kwStr = Array.isArray(card.keywords_uk) ? card.keywords_uk.join(', ') : String(card.keywords_uk);
      const kwEl =
        findBestInput((ctx) => /(keyword|пошуков|поисков|ключ|тег|\btags?\b)/.test(ctx)) ||
        queryAllDeep('textarea').find(
          (el) => isVisible(el) && /(keyword|пошуков|поисков|ключ|тег|\btags?\b)/.test(getFieldContext(el))
        );
      if (kwEl) {
        highlightEl(kwEl);
        setNativeValue(kwEl, kwStr);
        filled.push('keywords');
        await sleep(stepDelay);
      }
    }

    // 7. Description (TinyMCE / CKEditor iframe -> contenteditable -> textarea)
    if (settings.fill_description !== false && (card.description_uk || card.description_html_uk)) {
      const descPlain = card.description_uk || '';
      const descHtml = card.description_html_uk || `<p>${descPlain.replace(/\n+/g, '</p><p>')}</p>`;
      let descDone = false;

      const iframes = queryAllDeep('iframe').filter(isVisible);
      for (const ifr of iframes) {
        try {
          const doc = ifr.contentDocument || (ifr.contentWindow && ifr.contentWindow.document);
          if (doc && doc.body && (doc.designMode === 'on' || doc.body.isContentEditable || /mce|cke|editor|desc/i.test(ifr.id + ' ' + ifr.className))) {
            highlightEl(ifr);
            doc.body.innerHTML = descHtml;
            doc.body.dispatchEvent(new Event('input', { bubbles: true }));
            descDone = true;
            filled.push('description');
            showHud(card.title_uk, '✓ Заповнено опис товару (редактор)', 'info');
            await sleep(stepDelay);
            break;
          }
        } catch (_e) {}
      }

      if (!descDone) {
        const ce = queryAllDeep('[contenteditable="true"]').find(isVisible);
        if (ce) {
          highlightEl(ce);
          ce.focus();
          ce.innerHTML = descHtml;
          ce.dispatchEvent(new Event('input', { bubbles: true }));
          ce.dispatchEvent(new Event('change', { bubbles: true }));
          descDone = true;
          filled.push('description');
          showHud(card.title_uk, '✓ Заповнено опис товару', 'info');
          await sleep(stepDelay);
        }
      }

      if (!descDone) {
        const tas = queryAllDeep('textarea').filter((el) => isVisible(el) && !el.disabled);
        const descTa =
          tas.find((el) => /(desc|опис|текст|text|content|body)/i.test(getFieldContext(el))) ||
          tas.find((el) => !/(keyword|ключ|тег)/i.test(getFieldContext(el)));
        if (descTa) {
          highlightEl(descTa);
          setNativeValue(descTa, descPlain);
          descDone = true;
          filled.push('description');
          showHud(card.title_uk, '✓ Заповнено опис товару', 'info');
          await sleep(stepDelay);
        }
      }
    }

    // 8. Dynamic Specs / Characteristics
    if (settings.fill_specs !== false && card.specs && typeof card.specs === 'object') {
      const specMap = Object.assign({}, card.specs);
      if (card.country && !specMap['Країна виробник']) {
        specMap['Країна виробник'] = String(card.country);
      }
      const allControls = queryAllDeep('input:not([type="hidden"]):not([type="file"]), select').filter(
        (el) => isVisible(el) && !el.disabled
      );
      for (const [k, v] of Object.entries(specMap)) {
        if (!k || !v) continue;
        const kl = k.toLowerCase().trim();
        const match = allControls.find((el) => {
          const ctx = getFieldContext(el);
          return ctx.includes(kl) || (kl.length > 4 && kl.split(/\s+/).every((tok) => tok.length < 3 || ctx.includes(tok)));
        });
        if (match) {
          if (match.tagName === 'SELECT') {
            if (selectBestOption(match, String(v))) filled.push(`spec:${k}`);
          } else if (!match.value) {
            highlightEl(match);
            setNativeValue(match, String(v));
            filled.push(`spec:${k}`);
          }
        }
      }
    }

    // 9. Photos upload via DataTransfer into <input type="file">
    if (settings.fill_photos !== false && photos.length > 0) {
      const fileInputs = queryAllDeep('input[type="file"]').filter((el) => !el.disabled);
      const photoInput =
        fileInputs.find((el) => /(image|photo|img|pic|foto|gallery|media)/i.test((el.accept || '') + ' ' + getFieldContext(el))) ||
        fileInputs[0];

      if (photoInput) {
        try {
          const dt = new DataTransfer();
          const maxFiles = photoInput.multiple ? photos.length : 1;
          for (let i = 0; i < maxFiles; i++) {
            dt.items.add(base64ToFile(photos[i]));
          }
          photoInput.files = dt.files;
          photoInput.dispatchEvent(new Event('change', { bubbles: true }));
          photoInput.dispatchEvent(new Event('input', { bubbles: true }));
          filled.push(`photos:${maxFiles}`);
          showHud(card.title_uk, `✓ Завантажено ${maxFiles} фото`, 'info');
          await sleep(stepDelay + 500);
        } catch (err) {
          warnings.push('Фото не вдалось прикріпити автоматично: ' + String(err));
        }
      }
    }

    // 10. Save / Draft / Publish
    const saveMode = String(settings.save_mode || 'draft');
    if (saveMode !== 'fill_only_no_submit' && filled.length > 0) {
      const buttons = queryAllDeep('button, input[type="submit"], a.btn, [role="button"]').filter(isVisible);
      const savePatterns =
        saveMode === 'draft'
          ? [/чернетк/i, /черновик/i, /зберегти/i, /сохранить/i]
          : [/опублікувати/i, /опубликовать/i, /зберегти/i, /сохранить/i, /додати\s+товар/i, /добавить\s+товар/i];

      let submitBtn = null;
      for (const rx of savePatterns) {
        submitBtn = buttons.find((b) => rx.test((b.innerText || b.value || '').trim()));
        if (submitBtn) break;
      }
      if (!submitBtn) {
        submitBtn = buttons.find((b) => b.type === 'submit');
      }
      if (submitBtn) {
        highlightEl(submitBtn);
        showHud(card.title_uk, `✓ Зберігаю картку (${saveMode})...`, 'ok');
        submitBtn.click();
        await sleep(stepDelay + 900);
      }
    }

    const ok = filled.length > 0;
    const diag = ok ? '' : buildDomDiagnostic();
    showHud(
      card.title_uk || 'Товар',
      ok ? `Готово! Заповнено: ${filled.join(', ')}` : 'Не знайдено полів форми товару на цій сторінці.',
      ok ? 'ok' : 'err'
    );

    return {
      success: ok,
      saved_as: saveMode,
      product_url: window.location.href,
      filled_fields: filled,
      warnings,
      validation_errors_fixed: [],
      error: ok
        ? ''
        : `Не знайдено полів форми товару. Діагностика DOM: ${diag}`,
    };
  }

  window.__cartoAppRunAutofill = async function (payload) {
    try {
      if (payload && payload.phase === 'inspect') {
        return await inspectPage();
      }
      return await fillCardForm(payload || {});
    } catch (err) {
      return {
        success: false,
        filled_fields: [],
        error: String(err && err.message ? err.message : err),
      };
    }
  };
})();
