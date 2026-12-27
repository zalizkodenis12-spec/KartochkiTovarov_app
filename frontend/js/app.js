/**
 * DWS Cards — Main Studio Frontend Controller
 * DenisWeb Studio · Clean Modular UX · Blue & Pure Black/White Themes
 */
(function () {
  'use strict';

  const api = window.DwsApi;
  const THEME_STORAGE_KEY = 'dws_cards_theme';

  const MARKETPLACE_LABELS = {
    prom: 'Prom.ua',
    rozetka: 'Rozetka',
    olx: 'OLX',
    shafa: 'Shafa.ua (Шафа)',
    horoshop: 'Хорошоп',
    zakupka: 'Zakupka.com',
    bigl: 'Bigl.ua',
    opencart: 'OpenCart',
    universal: 'Універсальний',
  };

  const MARKETPLACE_DEFAULT_URLS = {
    prom: 'https://my.prom.ua/cms/product/create',
    rozetka: 'https://seller.rozetka.com.ua/main/goods/add',
    olx: 'https://www.olx.ua/d/uk/adding/',
    shafa: 'https://shafa.ua/uk/new',
    horoshop: 'https://admin.horoshop.ua/',
    zakupka: 'https://zakupka.com/cabinet/tovary-foto/new/',
    bigl: 'https://my.prom.ua/cms/product/create',
    opencart: '',
    universal: '',
  };

  const MODE_LABELS = {
    browser_cdp: 'Живий Chrome',
    export_file: 'Таблиця імпорту',
    hybrid_both: 'Гібрид (Обидва)',
  };

  const BATCH_STATUS_META = {
    draft: { label: 'Чернетка', cls: '' },
    running: { label: 'В роботі', cls: 'state-pill--running' },
    paused: { label: 'Пауза', cls: 'state-pill--paused' },
    completed: { label: 'Готово', cls: 'state-pill--done' },
    stopped: { label: 'Зупинено', cls: 'state-pill--paused' },
    failed: { label: 'Помилка', cls: 'state-pill--error' },
  };

  const PRODUCT_STATUS_META = {
    queued: { label: 'В черзі', cls: '' },
    scraping: { label: 'Збір донора', cls: 'state-pill--running' },
    generating: { label: 'AI Генерація', cls: 'state-pill--running' },
    filling: { label: 'Заповнення', cls: 'state-pill--running' },
    done: { label: 'Готово', cls: 'state-pill--done' },
    review_needed: { label: 'Перевірка', cls: 'state-pill--paused' },
    error: { label: 'Помилка', cls: 'state-pill--error' },
  };

  const DEMO_PRODUCTS_UK = [
    'Акумуляторний шуруповерт Makita DF333DWYE 12V (2 АКБ + кейс) | MK-DF333 | 3890',
    'Перфоратор мережевий Bosch GBH 2-26 DRE Professional 800 Вт | BSH-226 | 5450',
    'Лазерний рівень самовирівнюючий DeWalt DW088K зелений промінь | DW-088K | 4990',
    'Кутова шліфмашина Metabo WEV 15-125 Quick 1550 Вт з регулюванням обертів | MTB-15125 | 4620',
    'Набір інструментів у валізі Intertool ET-7119 професійний 119 предметів | IT-7119 | 3280',
  ];

  // Application State
  const state = {
    theme: 'blue',
    user: null,
    activeTab: 'create',

    // Create Tab
    ingestSource: 'list', // 'list' | 'file' | 'urls'
    parsedListItems: null,
    uploadedItems: null,
    uploadedFilename: '',
    parsedUrlItems: null,
    selectedMarketplace: 'prom',
    selectedMode: 'browser_cdp',
    siteCrawlMode: 'all',
    siteCrawledItems: [],

    // Queue Tab
    batches: [],
    selectedBatchId: null,
    selectedBatch: null,
    selectedProducts: [],
    selectedLogs: [],
    productFilter: 'all',
    productSearch: '',
    modalProduct: null,

    // Browser & Runner Tab
    chromeStatus: { connected: false, browser: '', tabs: [], cdp_url: 'http://127.0.0.1:9222' },
    connectedRunners: [],
    runnerTokenVisible: false,

    // Finance Tab
    financeSummary: null,
    financeBatches: [],
    financeFilter: 'all',

    // Vault Tab
    licenses: [],
    apiKeys: [],
    lastPlainLicenseCode: '',

    // Polling timer
    pollTimer: null,
    pollBusy: false,
  };

  // ==========================================================================
  // DOM & ESCAPING HELPERS
  // ==========================================================================
  function $(sel, root = document) {
    return root.querySelector(sel);
  }

  function $$(sel, root = document) {
    return Array.from(root.querySelectorAll(sel));
  }

  function esc(val) {
    if (val === null || val === undefined) return '';
    return String(val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function clampInt(val, min, max, fallback) {
    const n = parseInt(val, 10);
    if (Number.isNaN(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  }

  function formatMoney(num) {
    const val = Number(num || 0);
    return val.toLocaleString('uk-UA', {
      minimumFractionDigits: Number.isInteger(val) ? 0 : 2,
      maximumFractionDigits: 2,
    });
  }

  function formatTime(unixSec) {
    if (!unixSec) return '—';
    const d = new Date(Number(unixSec) * 1000);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleTimeString('uk-UA', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function formatDateShort(unixSec) {
    if (!unixSec) return '—';
    const d = new Date(Number(unixSec) * 1000);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleDateString('uk-UA', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function formatParagraphsHtml(rawText) {
    const cleaned = String(rawText || '').trim();
    if (!cleaned) {
      return '<p class="muted-note">Опис ще не згенеровано.</p>';
    }
    const blocks = cleaned
      .split(/\n{2,}/)
      .flatMap((chunk) => chunk.split(/\n/))
      .map((s) => s.trim())
      .filter(Boolean);

    return blocks.map((p) => `<p class="card-paragraph">${esc(p)}</p>`).join('');
  }

  function showToast(message, type = 'ok') {
    const container = $('#toastContainer');
    if (!container) return;
    const el = document.createElement('div');
    el.className = `toast-item ${type === 'err' ? 'toast-item--err' : 'toast-item--ok'}`;
    el.textContent = String(message || '');
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transition = 'opacity 0.2s ease';
      setTimeout(() => el.remove(), 220);
    }, 3600);
  }

  async function copyText(text, successMsg = 'Скопійовано в буфер обміну') {
    const str = String(text || '');
    if (!str) return;
    try {
      await navigator.clipboard.writeText(str);
      showToast(successMsg, 'ok');
    } catch (_) {
      const ta = document.createElement('textarea');
      ta.value = str;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand('copy');
        showToast(successMsg, 'ok');
      } catch (e) {
        showToast('Не вдалося скопіювати текст', 'err');
      }
      ta.remove();
    }
  }

  // ==========================================================================
  // THEME ENGINE (BLUE <-> PURE BLACK & WHITE)
  // ==========================================================================
  function applyTheme(theme) {
    const next = theme === 'black' ? 'black' : 'blue';
    state.theme = next;
    document.documentElement.setAttribute('data-theme', next);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch (_) {}

    const blueIcon = $('.icon-theme-blue');
    const blackIcon = $('.icon-theme-black');
    const toggleLbl = $('#themeToggleLabel');
    const gkThemeBtnLbl = $('#gatekeeperThemeBtn .theme-btn-label');

    if (next === 'black') {
      if (blueIcon) blueIcon.style.display = 'none';
      if (blackIcon) blackIcon.style.display = 'block';
      if (toggleLbl) toggleLbl.textContent = 'Синя';
      if (gkThemeBtnLbl) gkThemeBtnLbl.textContent = 'Чорно-біла тема';
    } else {
      if (blueIcon) blueIcon.style.display = 'block';
      if (blackIcon) blackIcon.style.display = 'none';
      if (toggleLbl) toggleLbl.textContent = 'Чорна';
      if (gkThemeBtnLbl) gkThemeBtnLbl.textContent = 'Синя тема';
    }
  }

  function toggleTheme() {
    applyTheme(state.theme === 'blue' ? 'black' : 'blue');
  }

  // ==========================================================================
  // GATEKEEPER & AUTHENTICATION
  // ==========================================================================
  function showGatekeeper(errorMessage = '') {
    stopPolling();
    state.user = null;
    const overlay = $('#gatekeeperOverlay');
    const shell = $('#appShell');
    if (shell) shell.style.display = 'none';
    if (overlay) overlay.style.display = 'flex';

    const errBox = $('#gatekeeperError');
    const okBox = $('#gatekeeperSuccess');
    if (okBox) okBox.style.display = 'none';
    if (errBox) {
      if (errorMessage) {
        errBox.textContent = errorMessage;
        errBox.style.display = 'block';
      } else {
        errBox.style.display = 'none';
      }
    }
  }

  function unlockWorkspace(user, chromeStatus, activeRunners) {
    state.user = user || {};
    if (chromeStatus && typeof chromeStatus === 'object') {
      state.chromeStatus = Object.assign(state.chromeStatus, chromeStatus);
    }
    if (Array.isArray(activeRunners)) {
      state.connectedRunners = activeRunners;
    }

    const overlay = $('#gatekeeperOverlay');
    const shell = $('#appShell');
    if (overlay) overlay.style.display = 'none';
    if (shell) shell.style.display = 'flex';

    renderUserRoleUI();
    renderHeaderChromeStatus();
    renderRunnerTokenUI();
    syncChromeExtensionRunner();
    startPolling();
  }

  let _extSyncDone = false;
  let _lastExtSyncPostTs = 0;
  function syncChromeExtensionRunner(force = false) {
    const tok = state.user && state.user.runner_token;
    if (!tok) return;
    const now = Date.now();
    if (!force && now - _lastExtSyncPostTs < 15000) return;
    _lastExtSyncPostTs = now;
    try {
      window.postMessage(
        {
          source: 'CARTOAPP_WEB',
          type: 'SYNC_RUNNER',
          serverHttpUrl: window.location.origin,
          runnerToken: tok,
          displayName: (state.user && state.user.display_name) || '',
        },
        window.location.origin
      );
    } catch (_e) {}
  }

  window.addEventListener('message', (ev) => {
    if (ev.source !== window || !ev.data || ev.data.source !== 'CARTOAPP_EXT') return;
    if (ev.data.type === 'EXT_STATUS') {
      if (!ev.data.connected) {
        _extSyncDone = false;
        if (!ev.data.connecting && state.user && state.user.runner_token) {
          syncChromeExtensionRunner(false);
        }
      } else if (ev.data.connected && !_extSyncDone) {
        _extSyncDone = true;
        refreshBrowserAndRunners();
      }
    }
  });

  function renderUserRoleUI() {
    const u = state.user || {};
    const isOwner = u.role === 'owner';

    const roleTxt = $('#headerUserRoleText');
    const nameTxt = $('#headerUserNameText');
    if (roleTxt) roleTxt.textContent = isOwner ? 'Власник' : 'Партнер';
    if (nameTxt) nameTxt.textContent = u.display_name ? `· ${u.display_name}` : '';

    const navVaultLabel = $('#navVaultLabel');
    if (navVaultLabel) {
      navVaultLabel.textContent = isOwner ? 'Захист & API' : 'Профіль & Захист';
    }

    const ownerWrap = $('#ownerVaultContainer');
    const partnerWrap = $('#partnerVaultContainer');
    if (ownerWrap) ownerWrap.style.display = isOwner ? 'block' : 'none';
    if (partnerWrap) partnerWrap.style.display = isOwner ? 'none' : 'block';

    if (!isOwner) {
      const initials = (u.display_name || 'П')
        .split(/\s+/)
        .map((w) => w[0])
        .join('')
        .slice(0, 2)
        .toUpperCase();
      if ($('#partnerAvatarInitials')) $('#partnerAvatarInitials').textContent = initials || 'П';
      if ($('#partnerProfileName')) $('#partnerProfileName').textContent = u.display_name || 'Партнер';
      if ($('#partnerProfileUsername')) {
        $('#partnerProfileUsername').textContent = u.username || 'Персональний партнерський ключ';
      }
      if ($('#partnerCommissionVal')) {
        $('#partnerCommissionVal').textContent = `${Number(u.commission_percent ?? 50)}%`;
      }
      if ($('#partnerCardsDoneVal')) {
        $('#partnerCardsDoneVal').textContent = String(u.cards_completed_total || 0);
      }
      if ($('#partnerHwidStatusVal')) {
        $('#partnerHwidStatusVal').textContent = u.hwid_lock_enabled ? 'Захищено HWID' : 'Вільний вхід';
      }
      if ($('#partnerHwidCodeSub')) {
        $('#partnerHwidCodeSub').textContent = u.bound_hwid
          ? `Пристрій: ${u.bound_hwid}`
          : `Поточний ID: ${api.getDeviceHwid()}`;
      }
    }
  }

  function handleLogout(reason = '') {
    try {
      stopAgentCurrentRun();
      agentQueuedPrompts.length = 0;
      agentPendingAttachments.length = 0;
      currentAgentSessionId = 0;
      const chatBox = $('#agentChatMessages');
      if (chatBox) chatBox.innerHTML = '';
    } catch (_e) {}
    api.setToken('');
    closeProductModal();
    showGatekeeper(reason);
  }

  // ==========================================================================
  // NAVIGATION TABS
  // ==========================================================================
  function switchTab(tabId) {
    state.activeTab = tabId;
    $$('.seg-tab, .mob-tab').forEach((btn) => {
      const active = btn.dataset.tab === tabId;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    $$('.tab-panel').forEach((panel) => {
      panel.classList.toggle('active', panel.id === `tab-${tabId}`);
    });
    if (window.innerWidth <= 768) {
      try {
        window.scrollTo({ top: 0, behavior: 'instant' });
      } catch (_e) {
        window.scrollTo(0, 0);
      }
    }

    if (tabId === 'queue') {
      loadBatchesAndSelection();
    } else if (tabId === 'browser') {
      refreshBrowserAndRunners();
    } else if (tabId === 'agent') {
      if (!agentChatBusy) loadAgentChatHistory();
    } else if (tabId === 'finance') {
      loadFinanceData();
    } else if (tabId === 'vault') {
      loadVaultData();
    }
  }

  // ==========================================================================
  // TAB 1: CREATE & LAUNCH BATCH
  // ==========================================================================
  function setIngestSource(source) {
    state.ingestSource = source;
    $$('#ingestSourceTabs .sub-seg-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.source === source);
    });
    $$('.ingest-pane').forEach((p) => {
      p.classList.toggle('active', p.id === `ingestPane-${source}`);
    });
    refreshIngestCounterAndSummary();
  }

  function countNonEmptyLines(text) {
    return String(text || '')
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith('#')).length;
  }

  function getEstimatedCreateCount() {
    if (state.ingestSource === 'file') {
      return Array.isArray(state.uploadedItems) ? state.uploadedItems.length : 0;
    }
    if (state.ingestSource === 'site') {
      return Array.isArray(state.siteCrawledItems) ? state.siteCrawledItems.length : 0;
    }
    if (state.ingestSource === 'urls') {
      if (Array.isArray(state.parsedUrlItems) && state.parsedUrlItems.length > 0) {
        return state.parsedUrlItems.length;
      }
      return countNonEmptyLines($('#donorUrlsTextarea')?.value);
    }
    if (Array.isArray(state.parsedListItems) && state.parsedListItems.length > 0) {
      return state.parsedListItems.length;
    }
    return countNonEmptyLines($('#rawListTextarea')?.value);
  }

  function renderIngestPreview(items, totalCount) {
    const box = $('#ingestPreviewBox');
    const title = $('#ingestPreviewTitle');
    const list = $('#ingestPreviewList');
    if (!box || !title || !list) return;

    if (!Array.isArray(items) || items.length === 0) {
      box.style.display = 'none';
      list.innerHTML = '';
      refreshIngestCounterAndSummary();
      return;
    }

    const count = totalCount ?? items.length;
    title.textContent = `Розпізнано позицій: ${count}`;
    list.innerHTML = items
      .map((it, idx) => {
        const name = it.raw_title || it.donor_url || `Товар #${idx + 1}`;
        const metaParts = [];
        if (it.sku) metaParts.push(`SKU: ${it.sku}`);
        if (it.raw_price !== null && it.raw_price !== undefined && it.raw_price !== '') {
          metaParts.push(`${it.raw_price} ${it.currency || '₴'}`);
        }
        if (Array.isArray(it.raw_images) && it.raw_images.length > 0) {
          metaParts.push(`${it.raw_images.length} фото`);
        }
        return `
          <div class="preview-item-row">
            <span class="preview-item-title">${idx + 1}. ${esc(name)}</span>
            <span class="preview-item-meta">${esc(metaParts.join(' · ') || 'Готово')}</span>
          </div>
        `;
      })
      .join('');

    box.style.display = 'block';
    refreshIngestCounterAndSummary();
  }

  function refreshIngestCounterAndSummary() {
    const count = getEstimatedCreateCount();
    const pill = $('#ingestCountPill');
    if (pill) pill.textContent = `Позицій: ${count}`;

    const mpName = MARKETPLACE_LABELS[state.selectedMarketplace] || state.selectedMarketplace;
    const modeName = MODE_LABELS[state.selectedMode] || state.selectedMode;
    const summaryEl = $('#launchSummaryText');
    if (summaryEl) {
      summaryEl.textContent = `Позицій: ${count} · ${mpName} · ${modeName}`;
    }
  }

  function collectFieldSettings() {
    const lang = $('#setLanguage')?.value || 'uk';
    const fillPhotos = Boolean($('#sw_fill_photos')?.checked);
    const fillPrice = Boolean($('#sw_fill_price')?.checked);

    return {
      fill_title: Boolean($('#sw_fill_title')?.checked),
      fill_Title_ru: lang === 'uk_ru',
      fill_description: Boolean($('#sw_fill_description')?.checked),
      fill_specs: Boolean($('#sw_fill_specs')?.checked),
      fill_keywords: Boolean($('#sw_fill_keywords')?.checked),
      fill_price: fillPrice,
      fill_stock: fillPrice,
      fill_photos: fillPhotos,
      fill_category: Boolean($('#sw_fill_category')?.checked),
      fill_sku: Boolean($('#sw_fill_sku')?.checked),
      language: lang,
      description_style: $('#setDescStyle')?.value || 'clean_selling',
      paragraphs_count: clampInt($('#setParagraphsCount')?.value, 1, 6, 3),
      include_bullets: true,
      strip_stop_words: Boolean($('#sw_strip_stop_words')?.checked),
      custom_stop_words: [],
      custom_prompt_rules: String($('#setCustomPromptRules')?.value || '').trim(),
      price_markup_percent: parseFloat($('#setMarkupPercent')?.value) || 0,
      price_markup_fixed_uah: parseFloat($('#setMarkupFixed')?.value) || 0,
      round_price_to_int: true,
      default_currency: 'UAH',
      default_in_stock: ($('#setAvailabilityMode')?.value || 'in_stock') !== 'out_of_stock',
      availability_mode: $('#setAvailabilityMode')?.value || 'in_stock',
      preorder_days: clampInt($('#setPreorderDays')?.value, 1, 90, 3),
      sale_type: $('#setSaleType')?.value || 'retail',
      price_from: Boolean($('#sw_price_from')?.checked),
      max_photos: clampInt($('#setMaxPhotos')?.value, 1, 10, 4),
      white_background_normalize: true,
      auto_search_photos_if_missing: fillPhotos,
      research_source: $('#setResearchSource')?.value || 'auto',
      check_duplicates: Boolean($('#sw_check_duplicates')?.checked ?? true),
      save_mode: $('#setSaveMode')?.value || 'draft',
      specs_mode: $('#setSpecsMode')?.value || 'auto_vision',
      vision_enabled: Boolean($('#sw_vision_enabled')?.checked ?? true),
      enable_rescue_agent: Boolean($('#sw_enable_rescue_agent')?.checked),
      target_admin_url: String($('#batchTargetUrlInput')?.value || '').trim(),
    };
  }

  const activeStepLoops = new Set();

  async function driveStepMode(batchId) {
    const id = Number(batchId);
    if (!id || activeStepLoops.has(id)) return;
    activeStepLoops.add(id);
    try {
      while (activeStepLoops.has(id)) {
        const stepRes = await api.stepBatch(id);
        await loadSelectedBatchDetail(id);
        await loadBatchesAndSelection();
        if (!stepRes || stepRes.done) {
          break;
        }
        await new Promise((r) => setTimeout(r, 150));
      }
    } catch (err) {
      if (activeStepLoops.has(id)) {
        showToast(err.message || 'Помилка виконання кроку партії', 'err');
      }
    } finally {
      activeStepLoops.delete(id);
      if (state.selectedBatchId === id) {
        await loadSelectedBatchDetail(id);
      }
    }
  }

  async function submitNewBatch(startImmediately) {
    const createBtn = $('#createAndStartBatchBtn');
    const draftBtn = $('#saveDraftBatchBtn');

    let rawText = '';
    let items = null;

    if (state.ingestSource === 'site') {
      if (!Array.isArray(state.siteCrawledItems) || state.siteCrawledItems.length === 0) {
        showToast('Спочатку вкажіть посилання на сайт і натисніть «ВИТЯГНУТИ ТОВАРИ»', 'err');
        return;
      }
      items = state.siteCrawledItems;
    } else if (state.ingestSource === 'file') {
      if (!Array.isArray(state.uploadedItems) || state.uploadedItems.length === 0) {
        showToast('Спочатку оберіть та завантажте файл прайсу', 'err');
        return;
      }
      items = state.uploadedItems;
    } else if (state.ingestSource === 'urls') {
      const urlsRaw = String($('#donorUrlsTextarea')?.value || '').trim();
      if (!urlsRaw) {
        showToast('Вставте хоча б одне посилання на товар донора', 'err');
        return;
      }
      rawText = urlsRaw;
      if (Array.isArray(state.parsedUrlItems) && state.parsedUrlItems.length > 0) {
        items = state.parsedUrlItems;
      } else {
        const lines = urlsRaw
          .split(/\r?\n/)
          .map((u) => u.trim())
          .filter(Boolean);
        items = lines.map((url) => ({
          raw_title: url,
          donor_url: url,
        }));
      }
    } else {
      rawText = String($('#rawListTextarea')?.value || '').trim();
      if (!rawText && (!Array.isArray(state.parsedListItems) || state.parsedListItems.length === 0)) {
        showToast('Введіть список товарів або натисніть «ДЕМО-СПИСОК»', 'err');
        return;
      }
      if (Array.isArray(state.parsedListItems) && state.parsedListItems.length > 0) {
        items = state.parsedListItems;
      }
    }

    const mpLabel = MARKETPLACE_LABELS[state.selectedMarketplace] || state.selectedMarketplace;
    const defaultTitle = `${mpLabel} · ${new Date().toLocaleDateString('uk-UA')}`;
    const title = String($('#batchTitleInput')?.value || '').trim() || defaultTitle;
    const clientName = String($('#batchClientInput')?.value || '').trim();
    const pricePerCard = Math.max(0, parseFloat($('#batchPriceInput')?.value) || 0);
    const settings = collectFieldSettings();

    if (createBtn) createBtn.disabled = true;
    if (draftBtn) draftBtn.disabled = true;

    try {
      const payload = {
        title,
        client_name: clientName,
        marketplace: state.selectedMarketplace,
        mode: state.selectedMode,
        price_per_card_uah: pricePerCard,
        settings,
        raw_text: rawText,
      };
      if (Array.isArray(items) && items.length > 0) {
        payload.items = items;
      }

      const created = await api.createBatch(payload);
      const batch = created.batch || created;
      if (!batch || !batch.id) {
        throw new Error('Сервер не повернув ID нової партії');
      }

      if (startImmediately) {
        const startRes = await api.startBatch(batch.id);
        showToast(`Партію «${batch.title}» створено і запущено!`, 'ok');
        state.selectedBatchId = batch.id;
        switchTab('queue');
        if (startRes && startRes.step_mode) {
          driveStepMode(batch.id);
        }
      } else {
        showToast(`Чернетку партії «${batch.title}» збережено`, 'ok');
        state.selectedBatchId = batch.id;
        switchTab('queue');
      }
    } catch (err) {
      showToast(err.message || 'Не вдалося створити партію', 'err');
    } finally {
      if (createBtn) createBtn.disabled = false;
      if (draftBtn) draftBtn.disabled = false;
    }
  }

  // ==========================================================================
  // TAB 2: QUEUE, LIVE LOGS, PRODUCTS & MODAL
  // ==========================================================================
  async function loadBatchesAndSelection() {
    try {
      const res = await api.listBatches();
      state.batches = Array.isArray(res.batches) ? res.batches : [];
      updateNavQueueBadge();

      if (state.batches.length === 0) {
        state.selectedBatchId = null;
        state.selectedBatch = null;
        state.selectedProducts = [];
        state.selectedLogs = [];
        renderBatchesSidebar();
        renderActiveBatchWorkspace();
        return;
      }

      const stillExists = state.batches.some((b) => b.id === state.selectedBatchId);
      if (!stillExists) {
        state.selectedBatchId = state.batches[0].id;
      }

      renderBatchesSidebar();
      await loadSelectedBatchDetail(state.selectedBatchId);
    } catch (err) {
      showToast(err.message || 'Помилка завантаження черги партій', 'err');
    }
  }

  async function loadSelectedBatchDetail(batchId) {
    if (!batchId) return;
    try {
      const res = await api.getBatch(batchId);
      if (res.batch) {
        state.selectedBatch = res.batch;
        const idx = state.batches.findIndex((b) => b.id === res.batch.id);
        if (idx >= 0) state.batches[idx] = res.batch;
      }
      state.selectedProducts = Array.isArray(res.products) ? res.products : [];
      state.selectedLogs = Array.isArray(res.logs) ? res.logs : [];

      renderBatchesSidebar();
      renderActiveBatchWorkspace();
      updateNavQueueBadge();
    } catch (err) {
      showToast(err.message || 'Не вдалося завантажити деталі партії', 'err');
    }
  }

  function updateNavQueueBadge() {
    const badges = [$('#navQueueBadge'), $('#mobNavQueueBadge')].filter(Boolean);
    if (!badges.length) return;
    const runningCount = state.batches.filter((b) => b.status === 'running').length;
    const total = state.batches.length;
    badges.forEach((badge) => {
      if (total === 0) {
        badge.style.display = 'none';
      } else {
        badge.style.display = 'inline-flex';
        badge.textContent = runningCount > 0 ? `${runningCount}▶` : String(total);
      }
    });
  }

  function renderBatchesSidebar() {
    const countPill = $('#batchesTotalCountPill');
    if (countPill) countPill.textContent = String(state.batches.length);

    const listEl = $('#batchesSidebarList');
    if (!listEl) return;

    if (state.batches.length === 0) {
      listEl.innerHTML = `<div class="muted-note">Список порожній.</div>`;
      return;
    }

    listEl.innerHTML = state.batches
      .map((b) => {
        const isSel = b.id === state.selectedBatchId;
        const st = BATCH_STATUS_META[b.status] || { label: b.status, cls: '' };
        const mp = MARKETPLACE_LABELS[b.marketplace] || b.marketplace;
        const total = Math.max(0, Number(b.total_items || 0));
        const done = Math.max(0, Number(b.done_items || 0));
        const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;

        return `
          <div class="batch-nav-card ${isSel ? 'active' : ''}" data-batch-id="${b.id}">
            <div class="batch-nav-top">
              <span class="batch-nav-title">${esc(b.title)}</span>
            </div>
            <div class="batch-nav-sub">
              <span>${esc(mp)}${b.client_name ? ' · ' + esc(b.client_name) : ''}</span>
              <span>${done}/${total} (${pct}%)</span>
            </div>
            <div class="mini-progress">
              <div class="mini-progress-bar" style="width:${pct}%;"></div>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function renderActiveBatchWorkspace() {
    const emptyEl = $('#queueEmptyState');
    const wrapEl = $('#batchWorkspaceWrap');
    const b = state.selectedBatch;

    if (!b) {
      if (emptyEl) emptyEl.style.display = 'block';
      if (wrapEl) wrapEl.style.display = 'none';
      return;
    }

    if (emptyEl) emptyEl.style.display = 'none';
    if (wrapEl) wrapEl.style.display = 'block';

    const st = BATCH_STATUS_META[b.status] || { label: b.status, cls: '' };
    const statusPill = $('#activeBatchStatusPill');
    if (statusPill) {
      statusPill.className = 'batch-spec-cell';
      statusPill.textContent = st.label;
    }

    if ($('#activeBatchMarketPill')) {
      $('#activeBatchMarketPill').textContent = MARKETPLACE_LABELS[b.marketplace] || b.marketplace;
    }
    if ($('#activeBatchModePill')) {
      $('#activeBatchModePill').textContent = MODE_LABELS[b.mode] || b.mode;
    }
    if ($('#activeBatchTitle')) {
      $('#activeBatchTitle').textContent = b.title || `Партія #${b.id}`;
    }
    if ($('#activeBatchMeta')) {
      const clientStr = b.client_name ? `Клієнт: ${b.client_name}` : 'Без клієнта';
      $('#activeBatchMeta').textContent = `${clientStr} · Тариф: ${formatMoney(b.price_per_card_uah)} ₴/картка · Оновлено: ${formatDateShort(b.updated_at)}`;
    }

    const total = Math.max(0, Number(b.total_items || 0));
    const done = Math.max(0, Number(b.done_items || 0));
    const failed = Math.max(0, Number(b.failed_items || 0));
    const queued = Math.max(0, total - done - failed);
    const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;

    if ($('#activeBatchProgressLabel')) {
      $('#activeBatchProgressLabel').textContent = `Виконано ${done} з ${total} карток (${pct}%)`;
    }
    if ($('#activeBatchDoneStat')) $('#activeBatchDoneStat').textContent = `Готово: ${done}`;
    if ($('#activeBatchQueuedStat')) $('#activeBatchQueuedStat').textContent = `В черзі: ${queued}`;
    if ($('#activeBatchFailedStat')) $('#activeBatchFailedStat').textContent = `Помилки: ${failed}`;
    if ($('#activeBatchProgressBar')) $('#activeBatchProgressBar').style.width = `${pct}%`;

    // Action button visibility/disabled states
    const isRunning = b.status === 'running';
    if ($('#batchStartBtn')) $('#batchStartBtn').disabled = isRunning;
    if ($('#batchPauseBtn')) $('#batchPauseBtn').disabled = !isRunning;
    if ($('#batchStopBtn')) $('#batchStopBtn').disabled = !(isRunning || b.status === 'paused');
    if ($('#batchRetryBtn')) $('#batchRetryBtn').disabled = failed === 0 || isRunning;

    const liveInd = $('#liveLogIndicator');
    if (liveInd) {
      liveInd.className = isRunning ? 'meta-pill meta-pill--accent' : 'meta-pill';
      liveInd.textContent = isRunning ? 'LIVE ОНОВЛЕННЯ' : st.label;
    }

    renderBatchLogs();
    renderBatchProducts();
  }

  function renderBatchLogs() {
    const box = $('#batchLogsConsole');
    if (!box) return;
    if (!Array.isArray(state.selectedLogs) || state.selectedLogs.length === 0) {
      box.innerHTML = `<div class="log-empty">Логи виконання з'являться тут після старту партії.</div>`;
      return;
    }

    const wasNearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    box.innerHTML = state.selectedLogs
      .map((lg) => {
        const lvl = String(lg.level || 'info').toLowerCase();
        let lvlCls = 'log-lvl--info';
        let lvlTxt = 'INFO';
        if (lvl.includes('err')) {
          lvlCls = 'log-lvl--error';
          lvlTxt = 'ERR';
        } else if (lvl.includes('warn')) {
          lvlCls = 'log-lvl--warn';
          lvlTxt = 'WARN';
        } else if (lvl.includes('ok') || lvl.includes('succ') || lvl.includes('done')) {
          lvlCls = 'log-lvl--ok';
          lvlTxt = 'OK';
        }
        return `
          <div class="log-row">
            <span class="log-time">${esc(formatTime(lg.created_at))}</span>
            <span class="log-lvl ${lvlCls}">${lvlTxt}</span>
            <span class="log-msg">${esc(lg.message)}</span>
          </div>
        `;
      })
      .join('');

    if (wasNearBottom) {
      box.scrollTop = box.scrollHeight;
    }
  }

  function renderBatchProducts() {
    const container = $('#batchProductsContainer');
    if (!container) return;

    const query = state.productSearch.trim().toLowerCase();
    const filter = state.productFilter;

    const filtered = state.selectedProducts.filter((p) => {
      if (filter === 'done' && p.status !== 'done') return false;
      if (filter === 'error' && p.status !== 'error' && p.status !== 'review_needed') return false;
      if (filter === 'queued' && !['queued', 'scraping', 'generating', 'filling'].includes(p.status)) {
        return false;
      }
      if (query) {
        const gen = p.generated || {};
        const hay = `${gen.title_uk || ''} ${p.raw_title || ''} ${gen.sku || ''} ${p.sku || ''}`.toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });

    if (filtered.length === 0) {
      container.innerHTML = `<div class="muted-note" style="padding:18px 4px;">Товарів за обраним фільтром немає.</div>`;
      return;
    }

    container.innerHTML = filtered
      .map((p) => {
        const gen = p.generated || {};
        const title = gen.title_uk || p.raw_title || `Товар #${p.seq_num}`;
        const sku = gen.sku || p.sku || '';
        const priceVal = gen.price ?? p.raw_price;
        const priceStr =
          priceVal !== null && priceVal !== undefined && priceVal !== ''
            ? `${formatMoney(priceVal)} ${gen.currency || p.currency || '₴'}`
            : 'Без ціни';
        const st = PRODUCT_STATUS_META[p.status] || { label: p.status, cls: '' };

        return `
          <div class="product-row">
            <div class="product-row-left">
              <span class="product-seq">#${esc(p.seq_num)}</span>
              <div class="product-main">
                <div class="product-title">${esc(title)}</div>
                <div class="product-sub">
                  ${sku ? `<span>SKU: ${esc(sku)}</span>` : ''}
                  <span>${esc(priceStr)}</span>
                  ${gen.category_hint ? `<span>${esc(gen.category_hint)}</span>` : ''}
                  ${p.error_message ? `<span style="color:var(--err);">${esc(p.error_message)}</span>` : ''}
                </div>
              </div>
            </div>
            <div class="product-row-right">
              <span class="state-pill ${st.cls}">${esc(st.label)}</span>
              <button type="button" class="btn btn--out btn--sm" data-open-product="${p.id}">ПЕРЕГЛЯНУТИ</button>
            </div>
          </div>
        `;
      })
      .join('');
  }

  // ==========================================================================
  // CARD DETAIL MODAL (PARAGRAPHS, BULLETS, SPECS, CHIPS, LOCAL PHOTOS)
  // ==========================================================================
  function openProductModal(productId) {
    const prod = state.selectedProducts.find((p) => Number(p.id) === Number(productId));
    if (!prod) return;
    state.modalProduct = prod;

    const gen = prod.generated || {};
    const auto = prod.autofill_result || {};
    const st = PRODUCT_STATUS_META[prod.status] || { label: prod.status, cls: '' };

    if ($('#modalProductSeq')) $('#modalProductSeq').textContent = `#${prod.seq_num}`;
    if ($('#modalProductStatus')) {
      const el = $('#modalProductStatus');
      el.className = `state-pill ${st.cls}`;
      el.textContent = st.label;
    }

    const titleUk = gen.title_uk || prod.raw_title || `Товар #${prod.seq_num}`;
    const sku = gen.sku || prod.sku || '—';
    const price = gen.price ?? prod.raw_price;
    const priceLabel =
      price !== null && price !== undefined && price !== ''
        ? `${formatMoney(price)} ${gen.currency || prod.currency || '₴'}`
        : 'Не вказано';

    // Collect images: local cached via /api/media/file first, fallback to remote/raw
    const localImgs = Array.isArray(gen.local_images) ? gen.local_images : [];
    const remoteImgs = Array.isArray(gen.remote_images) && gen.remote_images.length > 0
      ? gen.remote_images
      : Array.isArray(prod.raw_images) ? prod.raw_images : [];

    let photosHtml = '';
    if (localImgs.length > 0) {
      photosHtml = `
        <div class="modal-block">
          <span class="modal-block-label">Фотографії товару (${localImgs.length})</span>
          <div class="photo-thumb-grid">
            ${localImgs
              .map((lp, idx) => {
                const src = api.mediaFileUrl(lp);
                return `
                  <a href="${esc(src)}" target="_blank" rel="noopener" class="photo-thumb-item" title="Відкрити оригінал фото #${idx + 1}">
                    <img src="${esc(src)}" alt="Фото ${idx + 1}" loading="lazy" />
                  </a>
                `;
              })
              .join('')}
          </div>
        </div>
      `;
    } else if (remoteImgs.length > 0) {
      photosHtml = `
        <div class="modal-block">
          <span class="modal-block-label">Фотографії донора (${remoteImgs.length})</span>
          <div class="photo-thumb-grid">
            ${remoteImgs
              .map(
                (url, idx) => `
                  <a href="${esc(url)}" target="_blank" rel="noopener" class="photo-thumb-item" title="Відкрити фото #${idx + 1}">
                    <img src="${esc(url)}" alt="Фото ${idx + 1}" loading="lazy" />
                  </a>
                `
              )
              .join('')}
          </div>
        </div>
      `;
    }

    // Bullets
    const bullets = Array.isArray(gen.bullets_uk) ? gen.bullets_uk.filter(Boolean) : [];
    const bulletsHtml = bullets.length
      ? `
        <div class="modal-block">
          <span class="modal-block-label">Ключові переваги</span>
          <ul class="bullets-clean-list">
            ${bullets.map((b) => `<li>${esc(b)}</li>`).join('')}
          </ul>
        </div>
      `
      : '';

    // Specs Table
    const specsObj =
      gen.specs && Object.keys(gen.specs).length > 0
        ? gen.specs
        : prod.raw_specs && Object.keys(prod.raw_specs).length > 0
        ? prod.raw_specs
        : {};
    const specEntries = Object.entries(specsObj);
    const specsHtml = specEntries.length
      ? `
        <div class="modal-block">
          <span class="modal-block-label">Характеристики під категорію (${specEntries.length})</span>
          <table class="specs-table">
            <tbody>
              ${specEntries
                .map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`)
                .join('')}
            </tbody>
          </table>
        </div>
      `
      : '';

    // Keywords Chips
    const keywords = Array.isArray(gen.keywords_uk) ? gen.keywords_uk.filter(Boolean) : [];
    const keywordsHtml = keywords.length
      ? `
        <div class="modal-block">
          <div class="field-label-row" style="margin-bottom:10px;">
            <span class="modal-block-label mb-0">Пошукові ключові слова (${keywords.length})</span>
            <button type="button" id="modalCopyKeywordsBtn" class="text-link-btn">Скопіювати ключі</button>
          </div>
          <div class="kw-chips-wrap">
            ${keywords.map((kw) => `<span class="kw-chip">${esc(kw)}</span>`).join('')}
          </div>
        </div>
      `
      : '';

    // Error / Rescue diagnostics
    const errText = prod.error_message || auto.error || '';
    const errHtml = errText
      ? `<div class="status-alert status-alert--error">Помилка: ${esc(errText)}</div>`
      : '';

    // Autofill result block
    const autofillHtml =
      auto && (auto.saved_as || (Array.isArray(auto.filled_fields) && auto.filled_fields.length > 0))
        ? `
          <div class="modal-block">
            <span class="modal-block-label">Звіт автозаповнення браузера</span>
            <p class="card-paragraph">
              Режим: <strong>${esc(auto.saved_as || 'draft')}</strong> ·
              Час: <strong>${esc(auto.duration_sec || 0)} с</strong>
              ${auto.product_url ? ` · <a href="${esc(auto.product_url)}" target="_blank" rel="noopener" style="color:var(--accent);text-decoration:underline;">Відкрити картку</a>` : ''}
            </p>
            ${
              Array.isArray(auto.filled_fields) && auto.filled_fields.length > 0
                ? `<div class="kw-chips-wrap">${auto.filled_fields.map((f) => `<span class="kw-chip">✓ ${esc(f)}</span>`).join('')}</div>`
                : ''
            }
          </div>
        `
        : '';

    const bodyEl = $('#productModalBody');
    if (bodyEl) {
      bodyEl.innerHTML = `
        <div>
          <h2 class="modal-card-title">${esc(titleUk)}</h2>
          ${gen.title_ru ? `<div class="modal-card-subtitle">RU: ${esc(gen.title_ru)}</div>` : ''}
          <div class="modal-meta-strip">
            <span class="meta-pill meta-pill--accent">Ціна: ${esc(priceLabel)}</span>
            <span class="meta-pill">SKU: ${esc(sku)}</span>
            ${gen.category_hint ? `<span class="meta-pill">Категорія: ${esc(gen.category_hint)}</span>` : ''}
            ${gen.brand ? `<span class="meta-pill">Бренд: ${esc(gen.brand)}</span>` : ''}
            ${gen.country ? `<span class="meta-pill">Країна: ${esc(gen.country)}</span>` : ''}
            ${prod.donor_url ? `<a href="${esc(prod.donor_url)}" target="_blank" rel="noopener" class="meta-pill" style="color:var(--accent);">Джерело ↗</a>` : ''}
          </div>
        </div>
        ${errHtml}
        ${photosHtml}
        <div class="modal-block">
          <span class="modal-block-label">Опис товару (по абзацах)</span>
          ${formatParagraphsHtml(gen.description_uk || prod.raw_description)}
        </div>
        ${
          gen.description_ru
            ? `
              <div class="modal-block">
                <span class="modal-block-label">Опис російською</span>
                ${formatParagraphsHtml(gen.description_ru)}
              </div>
            `
            : ''
        }
        ${bulletsHtml}
        ${specsHtml}
        ${keywordsHtml}
        ${autofillHtml}
      `;

      const copyKwBtn = $('#modalCopyKeywordsBtn', bodyEl);
      if (copyKwBtn) {
        copyKwBtn.addEventListener('click', () => {
          copyText(keywords.join(', '), 'Ключові слова скопійовано');
        });
      }
    }

    const modal = $('#productDetailModal');
    if (modal) modal.style.display = 'flex';
  }

  function closeProductModal() {
    state.modalProduct = null;
    const modal = $('#productDetailModal');
    if (modal) modal.style.display = 'none';
  }

  function copyCurrentModalCardText() {
    const p = state.modalProduct;
    if (!p) return;
    const gen = p.generated || {};
    const lines = [];
    lines.push(gen.title_uk || p.raw_title || '');
    if (gen.sku || p.sku) lines.push(`Артикул: ${gen.sku || p.sku}`);
    if (gen.price ?? p.raw_price) lines.push(`Ціна: ${gen.price ?? p.raw_price} ₴`);
    lines.push('');
    if (gen.description_uk || p.raw_description) {
      lines.push(gen.description_uk || p.raw_description);
      lines.push('');
    }
    if (Array.isArray(gen.bullets_uk) && gen.bullets_uk.length > 0) {
      lines.push('Переваги:');
      gen.bullets_uk.forEach((b) => lines.push(`• ${b}`));
      lines.push('');
    }
    const specs = gen.specs || p.raw_specs || {};
    const specKeys = Object.keys(specs);
    if (specKeys.length > 0) {
      lines.push('Характеристики:');
      specKeys.forEach((k) => lines.push(`- ${k}: ${specs[k]}`));
    }
    copyText(lines.join('\n').trim(), 'Повний текст картки скопійовано');
  }

  // ==========================================================================
  // TAB 3: BROWSER CDP, SANDBOX & WINDOWS RUNNER
  // ==========================================================================
  function renderHeaderChromeStatus() {
    const dot = $('#headerChromeDot');
    const txt = $('#headerChromeText');
    const cdpOnline = Boolean(state.chromeStatus && state.chromeStatus.connected);
    const remoteOnline = Array.isArray(state.connectedRunners) && state.connectedRunners.length > 0;
    const anyOnline = cdpOnline || remoteOnline;

    if (dot) dot.classList.toggle('online', anyOnline);
    if (txt) {
      if (cdpOnline) {
        txt.textContent = 'Chrome: Підключено';
      } else if (remoteOnline) {
        txt.textContent = `Конектор: ${state.connectedRunners.length} онлайн`;
      } else {
        txt.textContent = 'Chrome: Офлайн';
      }
    }
  }

  function renderBrowserTabUI() {
    const cs = state.chromeStatus || {};
    const pill = $('#cdpStatusPill');
    if (pill) {
      pill.className = cs.connected ? 'state-pill state-pill--done' : 'state-pill';
      pill.textContent = cs.connected ? 'Підключено' : 'Не запущено';
    }
    if ($('#cdpEndpointVal')) $('#cdpEndpointVal').textContent = cs.cdp_url || 'http://127.0.0.1:9222';
    if ($('#cdpBrowserVersionVal')) {
      $('#cdpBrowserVersionVal').textContent = cs.connected
        ? cs.browser || 'Google Chrome (CDP)'
        : 'Очікує запуску';
    }
    const tabs = Array.isArray(cs.tabs) ? cs.tabs : [];
    if ($('#cdpTabsCountVal')) $('#cdpTabsCountVal').textContent = String(tabs.length);

    const tabsBox = $('#cdpOpenTabsList');
    if (tabsBox) {
      if (tabs.length > 0) {
        tabsBox.style.display = 'flex';
        tabsBox.innerHTML = tabs
          .slice(0, 8)
          .map((t, i) => {
            const label = typeof t === 'string' ? t : `${t.title || 'Вкладка'} — ${t.url || ''}`;
            return `<div class="open-tab-item">${i + 1}. ${esc(label)}</div>`;
          })
          .join('');
      } else {
        tabsBox.style.display = 'none';
        tabsBox.innerHTML = '';
      }
    }

    renderConnectedRunnersUI();
    renderRunnerTokenUI();
  }

  function renderRunnerTokenUI() {
    const tok = (state.user && state.user.runner_token) || '';
    const codeEl = $('#runnerTokenDisplay');
    const toggleBtn = $('#toggleRunnerTokenBtn');
    if (!codeEl) return;

    if (!tok) {
      codeEl.textContent = 'Токен доступний після авторизації';
      return;
    }
    if (state.runnerTokenVisible) {
      codeEl.textContent = tok;
      if (toggleBtn) toggleBtn.textContent = 'Приховати';
    } else {
      const prefix = tok.slice(0, 6);
      const suffix = tok.slice(-4);
      codeEl.textContent = `${prefix}••••••••••••••••${suffix}`;
      if (toggleBtn) toggleBtn.textContent = 'Показати';
    }
  }

  function renderConnectedRunnersUI() {
    const box = $('#connectedRunnersList');
    if (!box) return;
    const list = Array.isArray(state.connectedRunners) ? state.connectedRunners : [];
    if (list.length === 0) {
      box.innerHTML = `<span class="muted-note">Наразі віддалених конекторів онлайн немає.</span>`;
      return;
    }
    box.innerHTML = list
      .map((r) => {
        const name = r.display_name || r.partner_name || r.hostname || 'Windows Runner';
        const hwid = r.hwid || r.device_id || '';
        const chromeOk = r.chrome_connected !== false;
        return `
          <div class="runner-item">
            <div>
              <strong>${esc(name)}</strong>
              ${hwid ? `<span class="muted-note"> · ${esc(hwid)}</span>` : ''}
            </div>
            <span class="state-pill ${chromeOk ? 'state-pill--done' : 'state-pill--paused'}">
              ${chromeOk ? 'Chrome Live' : 'Підключено'}
            </span>
          </div>
        `;
      })
      .join('');
  }

  async function refreshBrowserAndRunners() {
    try {
      const [bRes, rRes] = await Promise.allSettled([
        api.getBrowserStatus(),
        api.getConnectedRunners(),
      ]);
      if (bRes.status === 'fulfilled' && bRes.value) {
        state.chromeStatus = bRes.value;
      }
      if (rRes.status === 'fulfilled' && rRes.value) {
        state.connectedRunners = Array.isArray(rRes.value.runners) ? rRes.value.runners : [];
      }
      renderHeaderChromeStatus();
      renderBrowserTabUI();
    } catch (_) {}
  }

  // ==========================================================================
  // TAB 4: FINANCE SUMMARY & LEDGER
  // ==========================================================================
  async function loadFinanceData() {
    try {
      const res = await api.getFinanceSummary();
      state.financeSummary = res.summary || {};
      state.financeBatches = Array.isArray(res.batches) ? res.batches : [];
      renderFinanceUI();
    } catch (err) {
      showToast(err.message || 'Не вдалося оновити фінанси', 'err');
    }
  }

  function renderFinanceUI() {
    const s = state.financeSummary || {};
    if ($('#finCardsDone')) $('#finCardsDone').textContent = String(s.cards_done_total || 0);
    if ($('#finBatchesSub')) $('#finBatchesSub').textContent = `Усього партій: ${s.batches_total || 0}`;
    if ($('#finGrossTotal')) $('#finGrossTotal').textContent = `${formatMoney(s.gross_total_uah)} ₴`;
    if ($('#finPaidPendingSub')) {
      $('#finPaidPendingSub').textContent = `Оплачено: ${formatMoney(s.paid_uah)} ₴ · Очікує: ${formatMoney(s.pending_uah)} ₴`;
    }
    if ($('#finOwnerShare')) $('#finOwnerShare').textContent = `${formatMoney(s.owner_share_uah)} ₴`;
    if ($('#finPartnerShare')) $('#finPartnerShare').textContent = `${formatMoney(s.partner_share_uah)} ₴`;

    const tbody = $('#financeTableBody');
    if (!tbody) return;

    const filtered = state.financeBatches.filter((b) => {
      if (state.financeFilter === 'paid') return Boolean(b.is_paid);
      if (state.financeFilter === 'unpaid') return !b.is_paid;
      return true;
    });

    if (filtered.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" class="muted-note" style="text-align:center;padding:24px;">
            Партій у цій категорії ще немає.
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = filtered
      .map((b) => {
        const done = Number(b.done_items || 0);
        const rate = Number(b.price_per_card_uah || 0);
        const gross = Math.round(done * rate * 100) / 100;
        const commPct = Number(b.commission_percent ?? 100);
        let ownerCut = gross;
        let partnerCut = 0;
        if (b.license_id !== 1 && commPct < 99.9) {
          partnerCut = Math.round(gross * (commPct / 100) * 100) / 100;
          ownerCut = Math.round((gross - partnerCut) * 100) / 100;
        }
        const mp = MARKETPLACE_LABELS[b.marketplace] || b.marketplace;
        const paid = Boolean(b.is_paid);

        return `
          <tr>
            <td>
              <strong>${esc(b.title)}</strong>
              <div class="muted-note">${esc(mp)} · ${done}/${b.total_items || 0} карток</div>
            </td>
            <td>
              <div>${esc(b.client_name || '—')}</div>
              <div class="muted-note">${esc(b.owner_name || 'Власник')}</div>
            </td>
            <td>${done} × ${formatMoney(rate)} ₴</td>
            <td><strong>${formatMoney(gross)} ₴</strong></td>
            <td>
              <span>Власник: ${formatMoney(ownerCut)} ₴</span>
              <div class="muted-note">Партнер: ${formatMoney(partnerCut)} ₴</div>
            </td>
            <td>
              <button
                type="button"
                class="btn ${paid ? 'btn--soft' : 'btn--out'} btn--sm"
                data-toggle-paid="${b.id}"
                data-paid-state="${paid ? '1' : '0'}"
              >
                ${paid ? 'ОПЛАЧЕНО ✓' : 'ОЧІКУЄ ОПЛАТИ'}
              </button>
            </td>
          </tr>
        `;
      })
      .join('');
  }

  // ==========================================================================
  // TAB 5: OWNER CONTROL VAULT (LICENSES, GEMINI POOL, MASTER CODE)
  // ==========================================================================
  async function loadVaultData() {
    if (!state.user) return;
    if (state.user.role !== 'owner') {
      try {
        const meRes = await api.me();
        if (meRes.user) {
          state.user = meRes.user;
          renderUserRoleUI();
          renderRunnerTokenUI();
        }
      } catch (_) {}
      return;
    }

    try {
      const [licRes, keyRes] = await Promise.all([api.listLicenses(), api.listApiKeys()]);
      state.licenses = Array.isArray(licRes.licenses) ? licRes.licenses : [];
      state.apiKeys = Array.isArray(keyRes.api_keys) ? keyRes.api_keys : [];
      renderLicensesList();
      renderApiKeysList();
    } catch (err) {
      showToast(err.message || 'Помилка завантаження даних захисту', 'err');
    }
  }

  function renderLicensesList() {
    const pill = $('#licensesCountPill');
    if (pill) pill.textContent = `Акаунтів: ${state.licenses.length}`;

    const box = $('#licensesListContainer');
    if (!box) return;

    if (state.licenses.length === 0) {
      box.innerHTML = `<div class="muted-note">Ключів ще немає.</div>`;
      return;
    }

    box.innerHTML = state.licenses
      .map((lic) => {
        const isOwner = lic.role === 'owner';
        const active = Boolean(lic.is_active);
        const hwidText = lic.bound_hwid
          ? `HWID: ${lic.bound_hwid}`
          : lic.hwid_lock_enabled
          ? 'HWID: очікує 1-го входу'
          : 'Без HWID ліміту';

        return `
          <div class="vault-row-card">
            <div class="vault-row-main">
              <div class="vault-row-title">
                <span>${esc(lic.display_name)}</span>
                ${lic.username ? `<span class="muted-note">${esc(lic.username)}</span>` : ''}
                <span class="meta-pill meta-pill--accent">
                  ${isOwner ? 'Власник' : `Партнер · ${Number(lic.commission_percent || 0)}%`}
                </span>
              </div>
              <div class="vault-row-meta">
                <span>Код: <code>${esc(lic.code_preview || '••••')}</code></span>
                <span>Карток: <strong>${Number(lic.cards_completed_total || 0)}</strong></span>
                <span>Сума: <strong>${formatMoney(lic.gross_uah || 0)} ₴</strong></span>
                <span>${esc(hwidText)}</span>
              </div>
            </div>
            ${
              isOwner
                ? ''
                : `
                  <div class="vault-row-actions">
                    <button type="button" class="btn btn--fill btn--sm" data-lic-comm="${lic.id}" data-curr-comm="${lic.commission_percent}">% КОМІСІЇ</button>
                    <button type="button" class="btn btn--fill btn--sm" data-lic-reset-hwid="${lic.id}">СКИНУТИ HWID</button>
                    <button type="button" class="btn btn--fill btn--sm" data-lic-toggle="${lic.id}" data-lic-active="${active ? '1' : '0'}">
                      ${active ? 'ЗАБЛОКУВАТИ' : 'УВІМКНУТИ'}
                    </button>
                    <button type="button" class="btn btn--fill btn--sm" data-lic-delete="${lic.id}">ВИДАЛИТИ</button>
                  </div>
                `
            }
          </div>
        `;
      })
      .join('');
  }

  let apiKeysExpanded = false;

  function renderApiKeysList() {
    const box = $('#apiKeysListContainer');
    const toggleBtn = $('#toggleApiKeysBtn');
    if (!box) return;

    if (state.apiKeys.length === 0) {
      box.innerHTML = '';
      box.style.display = 'none';
      if (toggleBtn) toggleBtn.style.display = 'none';
      return;
    }
    if (toggleBtn) {
      toggleBtn.style.display = 'flex';
      toggleBtn.classList.toggle('open', apiKeysExpanded);
      if (!toggleBtn.dataset.bound) {
        toggleBtn.dataset.bound = '1';
        toggleBtn.onclick = () => {
          apiKeysExpanded = !apiKeysExpanded;
          toggleBtn.classList.toggle('open', apiKeysExpanded);
          box.style.display = apiKeysExpanded ? '' : 'none';
        };
      }
    }
    box.style.display = apiKeysExpanded ? '' : 'none';

    const nowSec = Date.now() / 1000;
    box.innerHTML = state.apiKeys
      .map((k) => {
        const active = Boolean(k.is_active);
        const onCooldown = active && Number(k.cooldown_until || 0) > nowSec;
        const waitSec = onCooldown ? Math.ceil(Number(k.cooldown_until) - nowSec) : 0;

        let stCls = 'state-pill--done';
        let stLbl = 'Активний';
        if (!active) {
          stCls = '';
          stLbl = 'Вимкнено';
        } else if (onCooldown) {
          stCls = 'state-pill--paused';
          stLbl = `Кулдаун (${waitSec}с)`;
        }

        return `
          <div class="vault-row-card">
            <div class="vault-row-main">
              <div class="vault-row-title">
                <span>${esc(k.label || 'Gemini Key')}</span>
                <code>${esc(k.key_masked)}</code>
                <span class="meta-pill">${esc(k.model_name)}</span>
                <span class="state-pill ${stCls}">${esc(stLbl)}</span>
              </div>
              <div class="vault-row-meta">
                <span>Сьогодні: <strong>${Number(k.requests_today || 0)} / ${Number(k.rpd_limit || 1400)}</strong></span>
                <span>Всього: ${Number(k.requests_total || 0)}</span>
                ${k.last_error ? `<span style="color:var(--err);">${esc(k.last_error)}</span>` : ''}
              </div>
            </div>
            <div class="vault-row-actions">
              <button type="button" class="btn btn--out btn--sm" data-key-toggle="${k.id}" data-key-active="${active ? '1' : '0'}">
                ${active ? 'ВИМКНУТИ' : 'УВІМКНУТИ'}
              </button>
              <button type="button" class="btn btn--danger btn--sm" data-key-delete="${k.id}">ВИДАЛИТИ</button>
            </div>
          </div>
        `;
      })
      .join('');
  }

  // ==========================================================================
  // LIVE BACKGROUND POLLING WHEN BATCHES ARE RUNNING
  // ==========================================================================
  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(async () => {
      if (state.pollBusy || !state.user) return;
      const anyRunning = state.batches.some((b) => b.status === 'running');
      if (!anyRunning && state.activeTab !== 'queue') return;

      state.pollBusy = true;
      try {
        if (anyRunning && state.selectedBatchId) {
          const detail = await api.getBatch(state.selectedBatchId);
          if (detail.batch) {
            state.selectedBatch = detail.batch;
            const idx = state.batches.findIndex((x) => x.id === detail.batch.id);
            if (idx >= 0) state.batches[idx] = detail.batch;
          }
          if (Array.isArray(detail.products)) state.selectedProducts = detail.products;
          if (Array.isArray(detail.logs)) state.selectedLogs = detail.logs;

          if (state.activeTab === 'queue') {
            renderBatchesSidebar();
            renderActiveBatchWorkspace();
          }
          updateNavQueueBadge();
        }
      } catch (_) {
      } finally {
        state.pollBusy = false;
      }
    }, 2500);
  }

  function stopPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  // ==========================================================================
  // EVENT LISTENERS BINDING
  // ==========================================================================
  function bindEvents() {
    // Unauthorized callback from API client
    api.onUnauthorized((msg) => {
      handleLogout(msg || 'Сесію завершено або ключ доступу вимкнено.');
    });

    // Theme toggles
    $('#themeToggleBtn')?.addEventListener('click', toggleTheme);
    $('#gatekeeperThemeBtn')?.addEventListener('click', toggleTheme);

    // Gatekeeper eye toggle
    $('#gatekeeperEyeBtn')?.addEventListener('click', () => {
      const inp = $('#gatekeeperCodeInput');
      if (!inp) return;
      const show = inp.type === 'password';
      inp.type = show ? 'text' : 'password';
      if ($('#gatekeeperEyeOpen')) $('#gatekeeperEyeOpen').style.display = show ? 'none' : 'block';
      if ($('#gatekeeperEyeClosed')) $('#gatekeeperEyeClosed').style.display = show ? 'block' : 'none';
    });

    // Gatekeeper Login Submit
    $('#gatekeeperForm')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const inp = $('#gatekeeperCodeInput');
      const btn = $('#gatekeeperSubmitBtn');
      const errBox = $('#gatekeeperError');
      const okBox = $('#gatekeeperSuccess');
      const code = String(inp?.value || '').trim();
      if (!code) return;

      if (errBox) errBox.style.display = 'none';
      if (btn) btn.disabled = true;

      try {
        const res = await api.login(code, api.getDeviceHwid());
        api.setToken(res.token);
        if (okBox) {
          okBox.textContent = 'Доступ підтверджено! Завантаження студії...';
          okBox.style.display = 'block';
        }
        if (inp) inp.value = '';

        const meData = await api.me();
        unlockWorkspace(meData.user || res.user, meData.chrome_status, meData.active_runners);
        await loadBatchesAndSelection();
      } catch (err) {
        if (errBox) {
          errBox.textContent = err.message || 'Невірний ключ доступу';
          errBox.style.display = 'block';
        }
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    // Header shortcuts
    $('#headerChromeBadge')?.addEventListener('click', () => switchTab('browser'));
    $('#headerRoleBadge')?.addEventListener('click', () => switchTab('vault'));
    $('#headerLogoutBtn')?.addEventListener('click', () => handleLogout());
    $('#partnerLogoutBtn')?.addEventListener('click', () => handleLogout());

    $('#refreshAllBtn')?.addEventListener('click', async () => {
      const btn = $('#refreshAllBtn');
      btn?.classList.add('spinning');
      try {
        const meData = await api.me();
        if (meData.user) state.user = meData.user;
        if (meData.chrome_status) state.chromeStatus = meData.chrome_status;
        if (Array.isArray(meData.active_runners)) state.connectedRunners = meData.active_runners;
        renderUserRoleUI();
        renderHeaderChromeStatus();

        await loadBatchesAndSelection();
        if (state.activeTab === 'browser') await refreshBrowserAndRunners();
        if (state.activeTab === 'finance') await loadFinanceData();
        if (state.activeTab === 'vault') await loadVaultData();
        showToast('Дані оновлено', 'ok');
      } catch (err) {
        showToast(err.message || 'Помилка оновлення', 'err');
      } finally {
        setTimeout(() => btn?.classList.remove('spinning'), 350);
      }
    });

    // Top & Mobile Bottom Navigation Tabs
    $$('.seg-tab, .mob-tab').forEach((btn) => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // ---- TAB 1: CREATE ----
    $$('#ingestSourceTabs .sub-seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => setIngestSource(btn.dataset.source));
    });

    $('#rawListTextarea')?.addEventListener('input', () => {
      state.parsedListItems = null;
      refreshIngestCounterAndSummary();
    });

    $('#insertDemoListBtn')?.addEventListener('click', async () => {
      const ta = $('#rawListTextarea');
      if (!ta) return;
      ta.value = DEMO_PRODUCTS_UK.join('\n');
      state.parsedListItems = null;
      refreshIngestCounterAndSummary();
      try {
        const res = await api.parseText(ta.value);
        state.parsedListItems = res.items || [];
        renderIngestPreview(state.parsedListItems, res.count);
        showToast(`Додано ${res.count || 5} демо-товарів`, 'ok');
      } catch (_) {
        showToast('Демо-список вставлено', 'ok');
      }
    });

    $('#parseTextBtn')?.addEventListener('click', async () => {
      const text = String($('#rawListTextarea')?.value || '').trim();
      if (!text) {
        showToast('Спочатку вставте список товарів', 'err');
        return;
      }
      try {
        const res = await api.parseText(text);
        state.parsedListItems = res.items || [];
        renderIngestPreview(state.parsedListItems, res.count);
        showToast(`Розпізнано товарів: ${res.count || state.parsedListItems.length}`, 'ok');
      } catch (err) {
        showToast(err.message || 'Помилка розбору тексту', 'err');
      }
    });

    $('#clearTextBtn')?.addEventListener('click', () => {
      if ($('#rawListTextarea')) $('#rawListTextarea').value = '';
      state.parsedListItems = null;
      renderIngestPreview([], 0);
    });

    // File Upload & Drag-Drop
    const fileInp = $('#priceFileInput');
    const dropZone = $('#fileDropZone');

    async function handlePriceFile(file) {
      if (!file) return;
      if ($('#dropzoneTitle')) $('#dropzoneTitle').textContent = `Завантаження ${file.name}...`;
      try {
        const res = await api.uploadFile(file);
        state.uploadedItems = res.items || [];
        state.uploadedFilename = res.filename || file.name;
        if ($('#dropzoneTitle')) {
          $('#dropzoneTitle').textContent = `Файл: ${state.uploadedFilename}`;
        }
        if ($('#dropzoneHint')) {
          $('#dropzoneHint').textContent = `Успішно імпортовано позицій: ${res.count || state.uploadedItems.length}`;
        }
        if ($('#clearUploadedFileBtn')) $('#clearUploadedFileBtn').style.display = 'inline-flex';
        renderIngestPreview(state.uploadedItems, res.count);
        showToast(`Імпортовано ${res.count || state.uploadedItems.length} позицій з файлу`, 'ok');
      } catch (err) {
        if ($('#dropzoneTitle')) $('#dropzoneTitle').textContent = 'Перетягніть файл прайсу сюди';
        showToast(err.message || 'Не вдалося прочитати файл прайсу', 'err');
      }
    }

    $('#chooseFileBtn')?.addEventListener('click', () => fileInp?.click());
    fileInp?.addEventListener('change', () => {
      if (fileInp.files && fileInp.files[0]) {
        handlePriceFile(fileInp.files[0]);
      }
    });

    if (dropZone) {
      dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('drag-over');
      });
      dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
      dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        if (e.dataTransfer?.files && e.dataTransfer.files[0]) {
          handlePriceFile(e.dataTransfer.files[0]);
        }
      });
    }

    $('#clearUploadedFileBtn')?.addEventListener('click', () => {
      state.uploadedItems = null;
      state.uploadedFilename = '';
      if (fileInp) fileInp.value = '';
      if ($('#dropzoneTitle')) $('#dropzoneTitle').textContent = 'Перетягніть файл прайсу сюди';
      if ($('#dropzoneHint')) $('#dropzoneHint').textContent = 'або натисніть кнопку нижче для вибору з ПК';
      if ($('#clearUploadedFileBtn')) $('#clearUploadedFileBtn').style.display = 'none';
      renderIngestPreview([], 0);
    });

    // Donor URLs
    $('#donorUrlsTextarea')?.addEventListener('input', () => {
      state.parsedUrlItems = null;
      refreshIngestCounterAndSummary();
    });

    $('#parseUrlsBtn')?.addEventListener('click', async () => {
      const lines = String($('#donorUrlsTextarea')?.value || '')
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (lines.length === 0) {
        showToast('Вставте посилання на товари', 'err');
        return;
      }
      try {
        const res = await api.parseUrls(lines);
        state.parsedUrlItems = res.items || [];
        renderIngestPreview(state.parsedUrlItems, res.count);
        showToast(`Підготовлено посилань: ${res.count || state.parsedUrlItems.length}`, 'ok');
      } catch (err) {
        showToast(err.message || 'Помилка перевірки URL', 'err');
      }
    });

    $('#clearUrlsBtn')?.addEventListener('click', () => {
      if ($('#donorUrlsTextarea')) $('#donorUrlsTextarea').value = '';
      state.parsedUrlItems = null;
      renderIngestPreview([], 0);
    });

    // Platform Selection
    $$('#platformGrid .platform-card').forEach((card) => {
      card.addEventListener('click', () => {
        const mp = card.dataset.platform || 'prom';
        state.selectedMarketplace = mp;
        $$('#platformGrid .platform-card').forEach((c) => c.classList.toggle('active', c === card));
        if ($('#selectedPlatformBadge')) {
          $('#selectedPlatformBadge').textContent = MARKETPLACE_LABELS[mp] || mp;
        }
        const styleSel = $('#setDescStyle');
        if (styleSel) {
          if (mp === 'rozetka') styleSel.value = 'strict_rozetka';
          else if (mp === 'olx' || mp === 'shafa') styleSel.value = 'compact_olx';
          else styleSel.value = 'clean_selling';
        }
        const defaultUrl = MARKETPLACE_DEFAULT_URLS[mp] || '';
        const targetUrlInp = $('#batchTargetUrlInput');
        if (targetUrlInp) {
          const prevVal = String(targetUrlInp.value || '').trim();
          const otherMpDomains = ['prom.ua', 'rozetka.com.ua', 'olx.ua', 'shafa.ua', 'horoshop.ua', 'zakupka.com', 'bigl.ua'];
          const belongsToOtherMp =
            prevVal &&
            otherMpDomains.some((dom) => prevVal.toLowerCase().includes(dom) && !(defaultUrl || '').toLowerCase().includes(dom));
          const isPrevDefault = prevVal && Object.values(MARKETPLACE_DEFAULT_URLS).includes(prevVal);
          targetUrlInp.placeholder =
            mp === 'opencart'
              ? 'Вставте URL адмінки вашого OpenCart (напр. https://site.ua/admin/...)'
              : mp === 'horoshop'
              ? 'Вставте URL вашої адмінки Хорошоп (або залиште https://admin.horoshop.ua/)'
              : defaultUrl || 'https://...';
          if (isPrevDefault || belongsToOtherMp || !prevVal) {
            targetUrlInp.value = defaultUrl;
          }
        }
        const chromeStartInp = $('#chromeStartUrlInput');
        if (chromeStartInp && defaultUrl) {
          chromeStartInp.placeholder = defaultUrl;
        }
        refreshIngestCounterAndSummary();
      });
    });

    // Mode Selection
    $$('#modeSelector .sub-seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedMode = btn.dataset.mode || 'browser_cdp';
        $$('#modeSelector .sub-seg-btn').forEach((b) => b.classList.toggle('active', b === btn));
        refreshIngestCounterAndSummary();
      });
    });

    // Site Catalog Crawl controls (All vs Selected products)
    $$('#siteCrawlModeTabs .sub-seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.siteCrawlMode = btn.dataset.crawlMode || 'all';
        $$('#siteCrawlModeTabs .sub-seg-btn').forEach((b) => b.classList.toggle('active', b === btn));
        const wrap = $('#siteFilterWrap');
        if (wrap) wrap.style.display = state.siteCrawlMode === 'selected' ? '' : 'none';
      });
    });

    $('#crawlSiteBtn')?.addEventListener('click', async () => {
      const url = String($('#siteCatalogUrlInput')?.value || '').trim();
      if (!url || !/^https?:\/\//i.test(url)) {
        showToast('Введіть коректне посилання на сайт (https://...)', 'err');
        return;
      }
      const filterText = String($('#siteFilterTextarea')?.value || '').trim();
      if (state.siteCrawlMode === 'selected' && !filterText) {
        showToast('Впишіть хоча б одну назву або артикул для фільтрації', 'err');
        return;
      }
      const btn = $('#crawlSiteBtn');
      const origTxt = btn ? btn.textContent : 'ВИТЯГНУТИ ТОВАРИ';
      if (btn) {
        btn.disabled = true;
        btn.textContent = 'ВИТЯГУЄМО...';
      }
      try {
        const res = await api.crawlSite({
          site_url: url,
          mode: state.siteCrawlMode,
          filter_list: state.siteCrawlMode === 'selected' ? filterText : '',
          max_items: 150,
        });
        state.siteCrawledItems = Array.isArray(res.items) ? res.items : [];
        renderIngestPreview(state.siteCrawledItems, res.count || state.siteCrawledItems.length);
        refreshIngestCounterAndSummary();
        if (state.siteCrawledItems.length === 0) {
          showToast(`На сайті знайдено ${res.total_found_on_site || 0} товарів, але за фільтром збігів немає`, 'err');
        } else {
          showToast(
            `Витягнуто товарів: ${state.siteCrawledItems.length} (всього на сайті: ${res.total_found_on_site || state.siteCrawledItems.length})`,
            'ok'
          );
        }
      } catch (err) {
        showToast(err.message || 'Не вдалося витягнути товари з сайту', 'err');
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = origTxt;
        }
      }
    });

    $('#clearSiteCrawlBtn')?.addEventListener('click', () => {
      if ($('#siteCatalogUrlInput')) $('#siteCatalogUrlInput').value = '';
      if ($('#siteFilterTextarea')) $('#siteFilterTextarea').value = '';
      state.siteCrawledItems = [];
      renderIngestPreview([], 0);
      refreshIngestCounterAndSummary();
    });

    // Sandbox URL helper
    $('#fillSandboxUrlBtn')?.addEventListener('click', () => {
      const supported = ['prom', 'rozetka', 'olx', 'shafa', 'horoshop', 'zakupka', 'bigl'];
      const slug = supported.includes(state.selectedMarketplace) ? state.selectedMarketplace : 'prom';
      const url = `${window.location.origin}/sandbox/${slug}`;
      if ($('#batchTargetUrlInput')) $('#batchTargetUrlInput').value = url;
      showToast(`Підставлено полігон ${MARKETPLACE_LABELS[slug]}`, 'ok');
    });

    // Toggle Presets
    const allSwitchIds = [
      'sw_fill_title',
      'sw_fill_description',
      'sw_fill_specs',
      'sw_fill_keywords',
      'sw_fill_price',
      'sw_fill_sku',
      'sw_fill_photos',
      'sw_fill_category',
      'sw_strip_stop_words',
      'sw_enable_rescue_agent',
    ];

    $('#checkAllFieldsBtn')?.addEventListener('click', () => {
      allSwitchIds.forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.checked = true;
      });
    });

    $('#checkTextOnlyBtn')?.addEventListener('click', () => {
      const textOnly = new Set([
        'sw_fill_title',
        'sw_fill_description',
        'sw_fill_specs',
        'sw_fill_keywords',
        'sw_strip_stop_words',
      ]);
      allSwitchIds.forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.checked = textOnly.has(id);
      });
    });

    $('#saveDraftBatchBtn')?.addEventListener('click', () => submitNewBatch(false));
    $('#createAndStartBatchBtn')?.addEventListener('click', () => submitNewBatch(true));

    // ---- TAB 2: QUEUE ----
    $('#goToCreateFromQueueBtn')?.addEventListener('click', () => switchTab('create'));
    $('#emptyCreateBatchBtn')?.addEventListener('click', () => switchTab('create'));

    $('#batchesSidebarList')?.addEventListener('click', (e) => {
      const card = e.target.closest('[data-batch-id]');
      if (!card) return;
      const id = Number(card.dataset.batchId);
      if (id && id !== state.selectedBatchId) {
        state.selectedBatchId = id;
        loadSelectedBatchDetail(id);
      }
    });

    $('#batchStartBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatchId) return;
      const id = state.selectedBatchId;
      try {
        const res = await api.startBatch(id);
        showToast('Партію запущено в роботу', 'ok');
        await loadSelectedBatchDetail(id);
        if (res && res.step_mode) {
          driveStepMode(id);
        }
      } catch (err) {
        showToast(err.message || 'Не вдалося запустити партію', 'err');
      }
    });

    $('#batchPauseBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatchId) return;
      const id = state.selectedBatchId;
      activeStepLoops.delete(id);
      try {
        await api.pauseBatch(id);
        showToast('Партію поставлено на паузу', 'ok');
        await loadSelectedBatchDetail(id);
      } catch (err) {
        showToast(err.message || 'Помилка паузи', 'err');
      }
    });

    $('#batchStopBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatchId) return;
      try {
        await api.stopBatch(state.selectedBatchId);
        showToast('Виконання партії зупинено', 'ok');
        await loadSelectedBatchDetail(state.selectedBatchId);
      } catch (err) {
        showToast(err.message || 'Помилка зупинки', 'err');
      }
    });

    $('#batchRetryBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatchId) return;
      try {
        const res = await api.retryFailedBatch(state.selectedBatchId);
        await api.startBatch(state.selectedBatchId);
        showToast(`Повернуто в чергу карток: ${res.reset_count ?? ''}`, 'ok');
        await loadSelectedBatchDetail(state.selectedBatchId);
      } catch (err) {
        showToast(err.message || 'Не вдалося перезапустити помилки', 'err');
      }
    });

    $('#batchExportBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatch) return;
      const btn = $('#batchExportBtn');
      if (btn) btn.disabled = true;
      try {
        const fname = await api.downloadBatchExport(
          state.selectedBatch.id,
          state.selectedBatch.marketplace
        );
        showToast(`Завантажено файл: ${fname}`, 'ok');
      } catch (err) {
        showToast(err.message || 'Файл імпорту ще не готовий', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#batchDeleteBtn')?.addEventListener('click', async () => {
      if (!state.selectedBatch) return;
      const id = state.selectedBatch.id;
      const ok = window.confirm(`Видалити партію «${state.selectedBatch.title}» разом із картками?`);
      if (!ok) return;
      activeStepLoops.delete(id);
      try {
        await api.deleteBatch(id);
        showToast('Партію видалено', 'ok');
        state.selectedBatchId = null;
        await loadBatchesAndSelection();
      } catch (err) {
        if (err && err.status === 404) {
          state.selectedBatchId = null;
          await loadBatchesAndSelection();
          showToast('Партію видалено', 'ok');
        } else {
          showToast(err.message || 'Не вдалося видалити партію', 'err');
        }
      }
    });

    $$('#productFilterPills .filter-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        state.productFilter = chip.dataset.pfilter || 'all';
        $$('#productFilterPills .filter-chip').forEach((c) => c.classList.toggle('active', c === chip));
        renderBatchProducts();
      });
    });

    $('#productSearchInput')?.addEventListener('input', (e) => {
      state.productSearch = e.target.value || '';
      renderBatchProducts();
    });

    $('#batchProductsContainer')?.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-open-product]');
      if (!btn) return;
      openProductModal(Number(btn.dataset.openProduct));
    });

    // Modal Controls
    $('#closeProductModalBtn')?.addEventListener('click', closeProductModal);
    $('#copyCardFullBtn')?.addEventListener('click', copyCurrentModalCardText);
    $('#productDetailModal')?.addEventListener('click', (e) => {
      if (e.target.id === 'productDetailModal') closeProductModal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && state.modalProduct) closeProductModal();
    });

    // ---- TAB 3: BROWSER & CONNECTOR ----
    $('#launchChromeBtn')?.addEventListener('click', async () => {
      const btn = $('#launchChromeBtn');
      if (btn) btn.disabled = true;
      try {
        const startUrl = $('#chromeStartUrlInput')?.value || '';
        const res = await api.launchChrome(startUrl);
        showToast(res.message || 'Робочий Chrome запущено!', 'ok');
        await refreshBrowserAndRunners();
      } catch (err) {
        showToast(err.message || 'Не вдалося запустити Chrome', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#checkChromeBtn')?.addEventListener('click', async () => {
      await refreshBrowserAndRunners();
      showToast(
        state.chromeStatus?.connected ? 'Зʼєднання з Chrome активне!' : 'Chrome на порту 9222 не знайдено',
        state.chromeStatus?.connected ? 'ok' : 'err'
      );
    });

    $$('.js-run-sandbox').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const mp = btn.dataset.sandbox || 'prom';
        const origTxt = btn.textContent;
        btn.disabled = true;
        btn.textContent = 'ТЕСТ...';
        const resBox = $('#sandboxResultBox');
        try {
          const data = await api.testSandbox(mp);
          const card = data.card || {};
          const res = data.result || {};
          if (resBox) {
            resBox.style.display = 'block';
            resBox.innerHTML = `
              <div><strong>Полігон ${esc(MARKETPLACE_LABELS[mp] || mp)}:</strong> ${res.success !== false ? 'Успішно заповнено!' : 'Завершено з попередженням'}</div>
              ${card.title_uk ? `<div class="mt-1">Картка: <strong>${esc(card.title_uk)}</strong></div>` : ''}
              ${
                Array.isArray(res.filled_fields) && res.filled_fields.length > 0
                  ? `<div class="mt-1 muted-note">Заповнені поля: ${esc(res.filled_fields.join(', '))} (${esc(res.duration_sec || 0)} с)</div>`
                  : ''
              }
              ${res.error ? `<div class="mt-1" style="color:var(--err);">${esc(res.error)}</div>` : ''}
            `;
          }
          showToast(`Тест полігону ${MARKETPLACE_LABELS[mp] || mp} виконано`, 'ok');
          await refreshBrowserAndRunners();
        } catch (err) {
          if (resBox) {
            resBox.style.display = 'block';
            resBox.innerHTML = `<span style="color:var(--err);">${esc(err.message || 'Помилка тесту полігону')}</span>`;
          }
          showToast(err.message || 'Помилка тесту полігону', 'err');
        } finally {
          btn.disabled = false;
          btn.textContent = origTxt;
        }
      });
    });

    $('#downloadChromeExtBtn')?.addEventListener('click', async () => {
      const btn = $('#downloadChromeExtBtn');
      if (btn) btn.disabled = true;
      try {
        await api.downloadChromeExtensionZip();
        showToast('Chrome-розширення CartoApp завантажено! Розпакуйте та додайте у chrome://extensions', 'ok');
      } catch (err) {
        showToast(err.message || 'Не вдалося завантажити розширення', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#downloadRunnerZipBtn')?.addEventListener('click', async () => {
      const btn = $('#downloadRunnerZipBtn');
      if (btn) btn.disabled = true;
      try {
        await api.downloadRunnerZip();
        showToast('Архів Windows-клієнта завантажено', 'ok');
      } catch (err) {
        showToast(err.message || 'Не вдалося завантажити архів клієнта', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#toggleRunnerTokenBtn')?.addEventListener('click', () => {
      state.runnerTokenVisible = !state.runnerTokenVisible;
      renderRunnerTokenUI();
    });

    $('#copyRunnerTokenBtn')?.addEventListener('click', () => {
      const tok = state.user?.runner_token || '';
      if (!tok) return;
      copyText(tok, 'Токен конектора скопійовано');
    });

    $('#refreshRunnersBtn')?.addEventListener('click', async () => {
      await refreshBrowserAndRunners();
      showToast('Статус конекторів оновлено', 'ok');
    });

    // ---- TAB 4: FINANCE ----
    $('#refreshFinanceBtn')?.addEventListener('click', async () => {
      await loadFinanceData();
      showToast('Фінансовий звіт оновлено', 'ok');
    });

    $$('#financeFilterPills .filter-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        state.financeFilter = chip.dataset.ffilter || 'all';
        $$('#financeFilterPills .filter-chip').forEach((c) => c.classList.toggle('active', c === chip));
        renderFinanceUI();
      });
    });

    $('#financeTableBody')?.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-toggle-paid]');
      if (!btn) return;
      const batchId = Number(btn.dataset.togglePaid);
      const currPaid = btn.dataset.paidState === '1';
      btn.disabled = true;
      try {
        await api.markBatchPaid(batchId, !currPaid);
        showToast(!currPaid ? 'Партію позначено як оплачену' : 'Статус оплати знято', 'ok');
        await loadFinanceData();
      } catch (err) {
        showToast(err.message || 'Не вдалося змінити статус оплати', 'err');
      } finally {
        btn.disabled = false;
      }
    });

    // ---- TAB 5: OWNER VAULT ----
    $('#createLicenseForm')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const displayName = String($('#licDisplayName')?.value || '').trim();
      if (!displayName) return;
      const username = String($('#licUsername')?.value || '').trim();
      const commissionPercent = clampInt($('#licCommission')?.value, 0, 100, 50);
      const hwidLock = Boolean($('#licHwidLock')?.checked);

      const btn = $('#createLicenseBtn');
      if (btn) btn.disabled = true;
      try {
        const res = await api.createLicense({
          display_name: displayName,
          username,
          commission_percent: commissionPercent,
          hwid_lock_enabled: hwidLock,
        });
        const plainCode = res.plain_code || res.license?.plain_code_once || '';
        state.lastPlainLicenseCode = plainCode;
        if (plainCode && $('#newLicenseRevealBox')) {
          $('#newLicensePlainCode').textContent = plainCode;
          $('#newLicenseRevealBox').style.display = 'flex';
        }
        if ($('#licDisplayName')) $('#licDisplayName').value = '';
        if ($('#licUsername')) $('#licUsername').value = '';
        showToast('Ключ партнера створено!', 'ok');
        await loadVaultData();
      } catch (err) {
        showToast(err.message || 'Помилка створення ключа', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#copyNewLicenseBtn')?.addEventListener('click', () => {
      if (state.lastPlainLicenseCode) {
        copyText(state.lastPlainLicenseCode, 'Персональний ключ партнера скопійовано');
      }
    });

    $('#hideNewLicenseBtn')?.addEventListener('click', () => {
      if ($('#newLicenseRevealBox')) $('#newLicenseRevealBox').style.display = 'none';
    });

    $('#licensesListContainer')?.addEventListener('click', async (e) => {
      const toggleBtn = e.target.closest('[data-lic-toggle]');
      if (toggleBtn) {
        const id = Number(toggleBtn.dataset.licToggle);
        const currActive = toggleBtn.dataset.licActive === '1';
        try {
          await api.toggleLicense(id, !currActive);
          showToast(!currActive ? 'Доступ партнера увімкнено' : 'Доступ партнера миттєво заблоковано', 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Помилка зміни статусу', 'err');
        }
        return;
      }

      const resetBtn = e.target.closest('[data-lic-reset-hwid]');
      if (resetBtn) {
        const id = Number(resetBtn.dataset.licResetHwid);
        try {
          await api.resetLicenseHwid(id);
          showToast('Привʼязку HWID скинуто — партнер може увійти з нового ПК', 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Помилка скидання HWID', 'err');
        }
        return;
      }

      const commBtn = e.target.closest('[data-lic-comm]');
      if (commBtn) {
        const id = Number(commBtn.dataset.licComm);
        const curr = commBtn.dataset.currComm || '50';
        const input = window.prompt('Введіть новий відсоток партнера (0–100):', curr);
        if (input === null) return;
        const nextVal = parseFloat(input);
        if (Number.isNaN(nextVal) || nextVal < 0 || nextVal > 100) {
          showToast('Вкажіть число від 0 до 100', 'err');
          return;
        }
        try {
          await api.updateLicenseCommission(id, nextVal);
          showToast(`Комісію оновлено до ${nextVal}%`, 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Не вдалося оновити комісію', 'err');
        }
        return;
      }

      const delBtn = e.target.closest('[data-lic-delete]');
      if (delBtn) {
        const id = Number(delBtn.dataset.licDelete);
        if (!window.confirm('Видалити цей партнерський ключ назавжди?')) return;
        try {
          await api.deleteLicense(id);
          showToast('Ключ партнера видалено', 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Не вдалося видалити ключ', 'err');
        }
      }
    });

    // Gemini API Keys Pool
    $('#addApiKeyForm')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const rawKey = String($('#apiKeyRawInput')?.value || '').trim();
      if (!rawKey) return;
      const label = String($('#apiKeyLabelInput')?.value || '').trim() || 'Gemini Free Key';
      const modelName = $('#apiKeyModelSelect')?.value || 'gemini-2.5-flash';
      const rpdLimit = clampInt($('#apiKeyRpdInput')?.value, 10, 50000, 1400);

      const btn = $('#addApiKeySubmitBtn');
      if (btn) btn.disabled = true;
      try {
        await api.addApiKey({
          raw_key: rawKey,
          label,
          model_name: modelName,
          rpm_limit: 14,
          rpd_limit: rpdLimit,
        });
        if ($('#apiKeyRawInput')) $('#apiKeyRawInput').value = '';
        if ($('#apiKeyLabelInput')) $('#apiKeyLabelInput').value = '';
        showToast('Ключ Gemini зашифровано та додано в пул!', 'ok');
        await loadVaultData();
      } catch (err) {
        showToast(err.message || 'Не вдалося додати API ключ', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    $('#apiKeysListContainer')?.addEventListener('click', async (e) => {
      const toggleBtn = e.target.closest('[data-key-toggle]');
      if (toggleBtn) {
        const id = Number(toggleBtn.dataset.keyToggle);
        const currActive = toggleBtn.dataset.keyActive === '1';
        try {
          await api.toggleApiKey(id, !currActive);
          showToast(!currActive ? 'Ключ активовано' : 'Ключ вимкнено', 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Помилка перемикання ключа', 'err');
        }
        return;
      }

      const delBtn = e.target.closest('[data-key-delete]');
      if (delBtn) {
        const id = Number(delBtn.dataset.keyDelete);
        if (!window.confirm('Видалити цей ключ з пулу?')) return;
        try {
          await api.deleteApiKey(id);
          showToast('API ключ видалено', 'ok');
          await loadVaultData();
        } catch (err) {
          showToast(err.message || 'Помилка видалення ключа', 'err');
        }
      }
    });

    // Change Owner Master Code
    $('#changeMasterCodeForm')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const curr = String($('#currentMasterCodeInput')?.value || '');
      const next = String($('#newMasterCodeInput')?.value || '').trim();
      if (next.length < 8) {
        showToast('Новий майстер-код має містити мінімум 8 символів', 'err');
        return;
      }
      const btn = $('#updateMasterCodeBtn');
      if (btn) btn.disabled = true;
      try {
        const res = await api.updateMasterCode(curr, next);
        if ($('#currentMasterCodeInput')) $('#currentMasterCodeInput').value = '';
        if ($('#newMasterCodeInput')) $('#newMasterCodeInput').value = '';
        showToast(res.message || 'Майстер-код успішно оновлено!', 'ok');
      } catch (err) {
        showToast(err.message || 'Помилка зміни майстер-коду', 'err');
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  // ==========================================================================
  // TAB 6: AI-АГЕНТ (GEMINI-STYLE STREAMING CHAT + BROWSER CONTROL)
  // ==========================================================================
  const agentPendingAttachments = [];
  let agentChatBusy = false;

  function renderAgentMarkdown(md) {
    // Extract fenced code blocks BEFORE inline bold/italic & line splitting so code stays intact!
    const codeBlocks = [];
    let s = esc(String(md || '')).replace(/```(?:\w+)?\r?\n?([\s\S]*?)```/g, (_m, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre><code>${code}</code></pre>`);
      return `\n@@CODEBLOCK_${idx}@@\n`;
    });
    s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    const lines = s.split(/\r?\n/);
    const out = [];
    let listTag = '';
    const closeList = () => {
      if (listTag) {
        out.push(`</${listTag}>`);
        listTag = '';
      }
    };
    for (const line of lines) {
      const cbMatch = line.trim().match(/^@@CODEBLOCK_(\d+)@@$/);
      if (cbMatch) {
        closeList();
        out.push(codeBlocks[Number(cbMatch[1])] || '');
        continue;
      }
      const ul = line.match(/^\s*[-*•]\s+(.+)$/);
      const ol = line.match(/^\s*\d+\.\s+(.+)$/);
      if (ul) {
        if (listTag !== 'ul') {
          closeList();
          listTag = 'ul';
          out.push('<ul>');
        }
        out.push(`<li>${ul[1]}</li>`);
      } else if (ol) {
        if (listTag !== 'ol') {
          closeList();
          listTag = 'ol';
          out.push('<ol>');
        }
        out.push(`<li>${ol[1]}</li>`);
      } else {
        closeList();
        if (line.trim() === '') out.push('');
        else out.push(`<p>${line}</p>`);
      }
    }
    closeList();
    return out.join('');
  }

  function createAssistantMessageNode(msg) {
    const wrap = document.createElement('div');
    wrap.className = 'agent-msg agent-msg--assistant';
    if (msg.id) wrap.dataset.msgId = String(msg.id);

    const startedAt = Date.now();
    const stepsDetails = document.createElement('details');
    stepsDetails.className = 'agent-steps';
    const stepsSummary = document.createElement('summary');
    const stepsList = document.createElement('div');
    stepsList.className = 'agent-steps-list';
    stepsDetails.append(stepsSummary, stepsList);

    const initActions = Array.isArray(msg.actions) ? msg.actions : [];
    if (initActions.length === 0) {
      stepsDetails.style.display = 'none';
    } else {
      stepsSummary.textContent = `Виконано дій: ${initActions.length}`;
      for (const act of initActions) {
        const row = document.createElement('div');
        row.className = 'agent-step-row';
        row.textContent = String(act).replace(/^[\p{Extended_Pictographic}\uFE0F\s]+/u, '');
        stepsList.appendChild(row);
      }
    }

    const body = document.createElement('div');
    body.className = 'agent-bubble-ai';
    body.innerHTML = msg.thinking
      ? '<div class="agent-typing-dots"><span></span><span></span><span></span></div>'
      : renderAgentMarkdown(msg.content || '');

    const toolbar = document.createElement('div');
    toolbar.className = 'agent-msg-toolbar';
    if (msg.thinking) toolbar.style.display = 'none';
    // Copy (two overlapping rectangles) + monochrome gray Like/Dislike SVG icons
    toolbar.innerHTML = `
      <button type="button" class="agent-tool-icon js-agent-copy" title="Копіювати">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
          <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
        </svg>
      </button>
      <button type="button" class="agent-tool-icon js-agent-fb ${msg.feedback === 'up' ? 'active' : ''}" data-fb="up" title="Добре">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path>
        </svg>
      </button>
      <button type="button" class="agent-tool-icon js-agent-fb ${msg.feedback === 'down' ? 'active' : ''}" data-fb="down" title="Погано">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"></path>
        </svg>
      </button>
    `;

    let rawText = String(msg.content || '');
    toolbar.querySelector('.js-agent-copy').onclick = () => copyText(rawText, 'Скопійовано');
    toolbar.querySelectorAll('.js-agent-fb').forEach((btn) => {
      btn.onclick = async () => {
        const mid = Number(wrap.dataset.msgId || 0);
        if (!mid) return;
        const nextFb = btn.classList.contains('active') ? '' : btn.dataset.fb;
        await api.sendAgentChatFeedback(mid, nextFb).catch(() => {});
        toolbar.querySelectorAll('.js-agent-fb').forEach((b) => b.classList.remove('active'));
        if (nextFb) btn.classList.add('active');
      };
    });

    wrap.append(stepsDetails, body, toolbar);
    wrap._setRawText = (txt) => {
      rawText = txt;
      body.innerHTML = renderAgentMarkdown(txt);
      toolbar.style.display = 'flex';
      if (stepsList.children.length > 0 && stepsSummary.textContent.startsWith('Виконується')) {
        const sec = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
        stepsSummary.textContent = `Виконано за ${sec}с`;
        stepsDetails.open = false;
      }
    };
    wrap._addAction = (label) => {
      stepsDetails.style.display = 'block';
      stepsDetails.open = true;
      stepsSummary.textContent = 'Виконується...';
      const row = document.createElement('div');
      row.className = 'agent-step-row';
      row.textContent = String(label || '').replace(/^[\p{Extended_Pictographic}\uFE0F\s]+/u, '');
      stepsList.appendChild(row);
    };
    return wrap;
  }

  let lbScale = 1;
  let lbX = 0;
  let lbY = 0;

  function applyAgentLightboxTransform() {
    const img = $('#agentLightboxImg');
    const lbl = $('#agentLightboxZoomLabel');
    if (img) img.style.transform = `translate(${lbX}px, ${lbY}px) scale(${lbScale})`;
    if (lbl) lbl.textContent = `${Math.round(lbScale * 100)}%`;
  }

  function openAgentImageLightbox(src) {
    const lb = $('#agentImageLightbox');
    const img = $('#agentLightboxImg');
    if (!lb || !img || !src) return;
    lbScale = 1;
    lbX = 0;
    lbY = 0;
    img.src = src;
    applyAgentLightboxTransform();
    lb.style.display = 'flex';
  }

  function closeAgentImageLightbox() {
    const lb = $('#agentImageLightbox');
    if (lb) lb.style.display = 'none';
  }

  function getImageDataUrl(att) {
    if (!att || !att.b64) return '';
    const s = String(att.b64);
    if (s.startsWith('data:image/')) return s;
    if (att.mime && String(att.mime).startsWith('image/')) return `data:${att.mime};base64,${s}`;
    return '';
  }

  function appendUserMessageNode(msg) {
    const box = $('#agentChatMessages');
    if (!box) return;
    const empty = box.querySelector('.agent-empty');
    if (empty) empty.remove();
    const wrap = document.createElement('div');
    wrap.className = 'agent-msg agent-msg--user';
    if (Array.isArray(msg.attachments) && msg.attachments.length) {
      const tags = document.createElement('div');
      tags.className = 'agent-att-tags';
      msg.attachments.forEach((a) => {
        const imgUrl = getImageDataUrl(a);
        if (imgUrl) {
          const tw = document.createElement('div');
          tw.className = 'agent-thumb-wrap';
          tw.title = a.name || 'Зображення';
          tw.innerHTML = `<img src="${imgUrl}" alt="" />`;
          tw.onclick = () => openAgentImageLightbox(imgUrl);
          tags.appendChild(tw);
        } else {
          const t = document.createElement('span');
          t.className = 'agent-att-tag';
          t.textContent = a.name || 'файл';
          tags.appendChild(t);
        }
      });
      wrap.appendChild(tags);
    }
    if (msg.content) {
      const b = document.createElement('div');
      b.className = 'agent-bubble-user';
      b.textContent = msg.content;
      wrap.appendChild(b);
    }
    box.appendChild(wrap);
    box.scrollTop = box.scrollHeight;
  }

  function renderAgentAttachmentsBar() {
    const bar = $('#agentAttachmentsBar');
    if (!bar) return;
    if (agentPendingAttachments.length === 0) {
      bar.style.display = 'none';
      bar.innerHTML = '';
      return;
    }
    bar.style.display = 'flex';
    bar.innerHTML = '';
    agentPendingAttachments.forEach((a, i) => {
      const imgUrl = getImageDataUrl(a);
      if (imgUrl) {
        const tw = document.createElement('div');
        tw.className = 'agent-thumb-wrap';
        tw.innerHTML = `<img src="${imgUrl}" alt="" /><button type="button" class="agent-thumb-del" title="Прибрати">×</button>`;
        tw.querySelector('img').onclick = () => openAgentImageLightbox(imgUrl);
        tw.querySelector('.agent-thumb-del').onclick = (e) => {
          e.stopPropagation();
          agentPendingAttachments.splice(i, 1);
          renderAgentAttachmentsBar();
        };
        bar.appendChild(tw);
      } else {
        const chip = document.createElement('span');
        chip.className = 'agent-att-chip';
        chip.innerHTML = `${esc(a.name)} <button type="button">×</button>`;
        chip.querySelector('button').onclick = () => {
          agentPendingAttachments.splice(i, 1);
          renderAgentAttachmentsBar();
        };
        bar.appendChild(chip);
      }
    });
  }

  let currentAgentSessionId = 0;

  function setAgentEmptyMode(isEmpty) {
    const shell = $('#agentShell');
    if (shell) shell.classList.toggle('agent-shell--empty', Boolean(isEmpty));
  }

  function toggleAgentSidebar(forceState) {
    const sb = $('#agentSidebar');
    const btn = $('#agentMenuBtn');
    if (!sb || !btn) return;
    const open = forceState !== undefined ? Boolean(forceState) : !sb.classList.contains('open');
    sb.classList.toggle('open', open);
    btn.classList.toggle('open', open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    sb.setAttribute('aria-hidden', open ? 'false' : 'true');
  }

  let agentHistoryReqSeq = 0;
  let agentSessionsReqSeq = 0;
  let agentRunSeq = 0;
  let agentActiveRunPromise = null;
  let agentUserStopped = false;

  async function loadAgentSessionsList() {
    const listEl = $('#agentSessionsList');
    if (!listEl) return [];
    const reqId = ++agentSessionsReqSeq;
    try {
      const res = await api.listAgentChatSessions();
      if (reqId !== agentSessionsReqSeq) return [];
      const sessions = (res && res.sessions) || [];
      listEl.innerHTML = '';
      if (sessions.length === 0) {
        listEl.innerHTML = '<div class="muted-note" style="padding:8px 10px;font-size:0.82rem;">Історія розмов порожня</div>';
        return [];
      }
      for (const s of sessions) {
        const oval = document.createElement('div');
        oval.className = `agent-session-oval${Number(s.id) === Number(currentAgentSessionId) ? ' active' : ''}`;
        oval.innerHTML = `<span class="agent-session-title">${esc(s.title || 'Чат')}</span><button type="button" class="agent-session-del" title="Видалити">×</button>`;
        oval.querySelector('.agent-session-title').onclick = async () => {
          if (agentChatBusy) await stopAgentCurrentRun();
          agentQueuedPrompts.length = 0;
          renderAgentQueueBar();
          currentAgentSessionId = Number(s.id);
          toggleAgentSidebar(false);
          loadAgentChatHistory(currentAgentSessionId);
        };
        oval.querySelector('.agent-session-del').onclick = async (e) => {
          e.stopPropagation();
          if (Number(currentAgentSessionId) === Number(s.id) && agentChatBusy) {
            await stopAgentCurrentRun();
          }
          await api.deleteAgentChatSession(s.id).catch(() => {});
          if (Number(currentAgentSessionId) === Number(s.id)) {
            currentAgentSessionId = 0;
            loadAgentChatHistory(0);
          } else {
            loadAgentSessionsList();
          }
        };
        listEl.appendChild(oval);
      }
      return sessions;
    } catch (_e) {
      return [];
    }
  }

  async function loadAgentChatHistory(sessionId = currentAgentSessionId) {
    const box = $('#agentChatMessages');
    if (!box) return;
    const reqId = ++agentHistoryReqSeq;
    const scrollBtn = $('#agentScrollBottomBtn');
    if (scrollBtn) scrollBtn.classList.remove('visible');
    loadAgentSessionsList();
    if (!sessionId) {
      box.innerHTML = '<div class="agent-empty"><h3>З чого почнемо?</h3></div>';
      setAgentEmptyMode(true);
      return;
    }
    try {
      const res = await api.getAgentChatHistory(sessionId);
      if (reqId !== agentHistoryReqSeq) return;
      const msgs = (res && res.messages) || [];
      box.innerHTML = '';
      if (msgs.length === 0) {
        box.innerHTML = '<div class="agent-empty"><h3>З чого почнемо?</h3></div>';
        setAgentEmptyMode(true);
        return;
      }
      setAgentEmptyMode(false);
      for (const m of msgs) {
        if (m.role === 'user') appendUserMessageNode(m);
        else box.appendChild(createAssistantMessageNode(m));
      }
      box.scrollTop = box.scrollHeight;
    } catch (_e) {}
  }

  const AGENT_ARROW_SVG =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>';
  const AGENT_STOP_SVG =
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2.5"></rect></svg>';
  const AGENT_UNDO_SVG =
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 14 4 9 9 4"></polyline><path d="M20 20v-7a4 4 0 0 0-4-4H4"></path></svg>';

  let agentAbortController = null;
  const agentQueuedPrompts = [];

  function updateAgentActionButton() {
    const btn = $('#agentSendBtn');
    const inp = $('#agentChatInput');
    if (!btn) return;
    const hasDraft = Boolean(String((inp && inp.value) || '').trim()) || agentPendingAttachments.length > 0;
    const showStop = agentChatBusy && !hasDraft;
    btn.classList.toggle('is-stop', showStop);
    btn.innerHTML = showStop ? AGENT_STOP_SVG : AGENT_ARROW_SVG;
    btn.title = showStop ? 'Зупинити агента' : 'Надіслати';
  }

  async function stopAgentCurrentRun() {
    agentUserStopped = true;
    if (agentAbortController) {
      try {
        agentAbortController.abort();
      } catch (_e) {}
      agentAbortController = null;
    }
    await api.stopAgentChat().catch(() => {});
  }

  function renderAgentQueueBar() {
    const bar = $('#agentQueueBar');
    if (!bar) return;
    if (agentQueuedPrompts.length === 0) {
      bar.style.display = 'none';
      bar.innerHTML = '';
      return;
    }
    bar.style.display = 'flex';
    bar.innerHTML = '';
    agentQueuedPrompts.forEach((item, idx) => {
      const row = document.createElement('div');
      row.className = 'agent-queue-item';
      const label = item.text || (item.atts && item.atts.length ? `[${item.atts.length} файл(ів)]` : '');
      row.innerHTML = `
        <span class="agent-queue-text">${esc(label)}</span>
        <div class="agent-queue-actions">
          <button type="button" class="agent-queue-undo" title="Повернути в поле вводу">${AGENT_UNDO_SVG}</button>
          <button type="button" class="agent-queue-send" title="Надіслати зараз">${AGENT_ARROW_SVG}</button>
        </div>
      `;
      row.querySelector('.agent-queue-undo').onclick = () => {
        const [pulled] = agentQueuedPrompts.splice(idx, 1);
        renderAgentQueueBar();
        const inp = $('#agentChatInput');
        if (inp && pulled.text) {
          inp.value = inp.value ? `${inp.value}\n${pulled.text}` : pulled.text;
          inp.style.height = 'auto';
          inp.style.height = Math.min(150, inp.scrollHeight) + 'px';
          inp.focus();
        }
        if (pulled.atts && pulled.atts.length) {
          agentPendingAttachments.push(...pulled.atts);
          renderAgentAttachmentsBar();
        }
        updateAgentActionButton();
      };
      row.querySelector('.agent-queue-send').onclick = async () => {
        const [picked] = agentQueuedPrompts.splice(idx, 1);
        renderAgentQueueBar();
        if (agentChatBusy) {
          const prevRun = agentActiveRunPromise;
          await stopAgentCurrentRun();
          if (prevRun) await prevRun.catch(() => {});
        }
        runAgentPrompt(picked.text, picked.atts || []);
      };
      bar.appendChild(row);
    });
  }

  function runAgentPrompt(text, atts) {
    const p = _runAgentPromptInner(text, atts);
    agentActiveRunPromise = p;
    return p;
  }

  async function _runAgentPromptInner(text, atts) {
    const mySeq = ++agentRunSeq;
    const runStartSessionId = currentAgentSessionId;
    agentUserStopped = false;

    setAgentEmptyMode(false);
    appendUserMessageNode({ content: text, attachments: atts });
    const box = $('#agentChatMessages');
    const aiNode = createAssistantMessageNode({ thinking: true, content: '', actions: [] });
    box.appendChild(aiNode);
    box.scrollTop = box.scrollHeight;

    agentChatBusy = true;
    const myAbort = new AbortController();
    agentAbortController = myAbort;
    updateAgentActionButton();
    let acc = '';
    let wasAborted = false;
    let gotDone = false;
    try {
      await api.streamAgentChat(
        text,
        atts,
        (ev) => {
          if (mySeq !== agentRunSeq) return;
          const wasNearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 95;
          if (ev.session_id && !runStartSessionId && !currentAgentSessionId) {
            currentAgentSessionId = Number(ev.session_id);
          }
          if (ev.type === 'tool' && ev.label) {
            aiNode._addAction(ev.label);
          } else if (ev.type === 'delta' && ev.text) {
            acc += ev.text;
            aiNode._setRawText(acc);
          } else if (ev.type === 'error') {
            gotDone = true;
            const errMsg = ev.error || 'Невідома помилка агента';
            acc += (acc ? '\n\n' : '') + `Помилка: ${errMsg}`;
            aiNode._setRawText(acc);
          } else if (ev.type === 'done') {
            gotDone = true;
            if (ev.message) {
              aiNode.dataset.msgId = String(ev.message.id || '');
              if (!acc && ev.message.content) aiNode._setRawText(ev.message.content);
            }
            loadAgentSessionsList();
          }
          if (wasNearBottom) box.scrollTop = box.scrollHeight;
        },
        runStartSessionId,
        myAbort.signal
      );
      if (mySeq === agentRunSeq && !gotDone && !acc) {
        aiNode._setRawText('Зʼєднання з агентом перервано до завершення відповіді. Спробуйте ще раз.');
      }
    } catch (err) {
      if (err && err.name === 'AbortError') {
        wasAborted = true;
        if (!acc) aiNode._setRawText('Зупинено користувачем.');
      } else {
        aiNode._setRawText(`Помилка: ${err.message || 'Не вдалося отримати відповідь'}`);
      }
    } finally {
      if (mySeq === agentRunSeq) {
        agentChatBusy = false;
        agentAbortController = null;
        updateAgentActionButton();
        if (!wasAborted && !agentUserStopped && agentQueuedPrompts.length > 0) {
          const nextItem = agentQueuedPrompts.shift();
          renderAgentQueueBar();
          if (nextItem) runAgentPrompt(nextItem.text, nextItem.atts || []);
        }
      }
    }
  }

  async function sendAgentChatMessage() {
    const inp = $('#agentChatInput');
    const text = String((inp && inp.value) || '').trim();
    const hasDraft = Boolean(text) || agentPendingAttachments.length > 0;

    // Clicking the Stop square while busy & input is empty stops the agent immediately
    if (agentChatBusy && !hasDraft) {
      await stopAgentCurrentRun();
      return;
    }
    if (!hasDraft) return;

    const atts = agentPendingAttachments.splice(0, agentPendingAttachments.length);
    renderAgentAttachmentsBar();
    if (inp) {
      inp.value = '';
      inp.style.height = 'auto';
    }

    // If agent is currently busy, place this new prompt in the slim Queue Bar above the composer!
    if (agentChatBusy) {
      agentQueuedPrompts.push({ text, atts });
      renderAgentQueueBar();
      updateAgentActionButton();
      return;
    }

    await runAgentPrompt(text, atts);
  }

  function bindAgentChatEvents() {
    const sendBtn = $('#agentSendBtn');
    const inp = $('#agentChatInput');
    const attachBtn = $('#agentAttachBtn');
    const fileInp = $('#agentFileInput');
    const menuBtn = $('#agentMenuBtn');
    const newChatBtn = $('#agentNewChatBtn');
    if (menuBtn) menuBtn.onclick = () => toggleAgentSidebar();
    if (newChatBtn) {
      newChatBtn.onclick = () => {
        currentAgentSessionId = 0;
        toggleAgentSidebar(false);
        loadAgentChatHistory(0);
      };
    }
    if (sendBtn) sendBtn.onclick = sendAgentChatMessage;
    if (inp) {
      inp.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          sendAgentChatMessage();
        }
      });
      inp.addEventListener('input', () => {
        inp.style.height = 'auto';
        inp.style.height = Math.min(150, inp.scrollHeight) + 'px';
        updateAgentActionButton();
      });
      // Ctrl+V paste image directly from clipboard (screenshots / copied photos)
      inp.addEventListener('paste', async (e) => {
        const items = Array.from((e.clipboardData && e.clipboardData.items) || []);
        const imgItems = items.filter((it) => it.type && it.type.startsWith('image/'));
        if (imgItems.length === 0) return;
        e.preventDefault();
        for (const it of imgItems.slice(0, 6)) {
          const f = it.getAsFile();
          if (!f) continue;
          const b64 = await new Promise((res) => {
            const r = new FileReader();
            r.onload = () => res(String(r.result || ''));
            r.readAsDataURL(f);
          });
          agentPendingAttachments.push({ name: f.name || 'screenshot.png', mime: f.type || 'image/png', b64 });
        }
        renderAgentAttachmentsBar();
      });
    }
    // Lightbox zoom, drag-pan & close bindings
    const lb = $('#agentImageLightbox');
    const lbImg = $('#agentLightboxImg');
    if (lb && lbImg) {
      $('#agentLightboxClose')?.addEventListener('click', closeAgentImageLightbox);
      lb.addEventListener('click', (e) => {
        if (e.target === lb || e.target === $('#agentLightboxCanvas')) closeAgentImageLightbox();
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && lb.style.display === 'flex') closeAgentImageLightbox();
      });
      $('#agentLightboxZoomIn')?.addEventListener('click', () => {
        lbScale = Math.min(5, +(lbScale + 0.35).toFixed(2));
        applyAgentLightboxTransform();
      });
      $('#agentLightboxZoomOut')?.addEventListener('click', () => {
        lbScale = Math.max(0.3, +(lbScale - 0.35).toFixed(2));
        applyAgentLightboxTransform();
      });
      $('#agentLightboxReset')?.addEventListener('click', () => {
        lbScale = 1;
        lbX = 0;
        lbY = 0;
        applyAgentLightboxTransform();
      });
      lb.addEventListener(
        'wheel',
        (e) => {
          e.preventDefault();
          lbScale = Math.max(0.3, Math.min(5, +(lbScale + (e.deltaY < 0 ? 0.18 : -0.18)).toFixed(2)));
          applyAgentLightboxTransform();
        },
        { passive: false }
      );
      let dragging = false;
      let startX = 0;
      let startY = 0;
      lbImg.addEventListener('mousedown', (e) => {
        dragging = true;
        startX = e.clientX - lbX;
        startY = e.clientY - lbY;
      });
      window.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        lbX = e.clientX - startX;
        lbY = e.clientY - startY;
        applyAgentLightboxTransform();
      });
      window.addEventListener('mouseup', () => {
        dragging = false;
      });
    }
    if (attachBtn && fileInp) {
      attachBtn.onclick = () => fileInp.click();
      fileInp.onchange = async () => {
        for (const f of Array.from(fileInp.files || []).slice(0, 6)) {
          if (f.type.startsWith('image/')) {
            const b64 = await new Promise((res) => {
              const r = new FileReader();
              r.onload = () => res(String(r.result || ''));
              r.readAsDataURL(f);
            });
            agentPendingAttachments.push({ name: f.name, mime: f.type, b64 });
          } else if (/\.(xlsx|xls|csv|xml)$/i.test(f.name)) {
            const parsed = await api.parseAgentChatFile(f).catch(() => ({ text: '' }));
            agentPendingAttachments.push({ name: f.name, mime: f.type || 'text/plain', text: parsed.text || '' });
          } else {
            const txt = await f.text().catch(() => '');
            agentPendingAttachments.push({ name: f.name, mime: f.type || 'text/plain', text: txt.slice(0, 15000) });
          }
        }
        fileInp.value = '';
        renderAgentAttachmentsBar();
      };
    }
    const box = $('#agentChatMessages');
    const scrollBtn = $('#agentScrollBottomBtn');
    if (box && scrollBtn) {
      box.addEventListener('scroll', () => {
        const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
        scrollBtn.style.display = nearBottom ? 'none' : 'inline-flex';
      });
      scrollBtn.onclick = () => {
        box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
      };
    }
  }

  // ==========================================================================
  // BOOTSTRAP
  // ==========================================================================
  async function initApp() {
    let savedTheme = 'blue';
    try {
      savedTheme = localStorage.getItem(THEME_STORAGE_KEY) || 'blue';
    } catch (_) {}
    applyTheme(savedTheme);

    const hwidEl = $('#gatekeeperHwidLabel');
    if (hwidEl) hwidEl.textContent = api.getDeviceHwid();

    bindEvents();
    bindAgentChatEvents();
    const availSel = $('#setAvailabilityMode');
    const preorderWrap = $('#setPreorderDaysWrap');
    if (availSel && preorderWrap) {
      const syncPreorderVis = () => {
        preorderWrap.style.display = availSel.value === 'on_order' ? 'flex' : 'none';
      };
      availSel.addEventListener('change', syncPreorderVis);
      syncPreorderVis();
    }
    refreshIngestCounterAndSummary();

    const existingToken = api.getToken();
    if (!existingToken) {
      showGatekeeper();
      return;
    }

    try {
      const meData = await api.me();
      unlockWorkspace(meData.user, meData.chrome_status, meData.active_runners);
      await loadBatchesAndSelection();
    } catch (_) {
      api.setToken('');
      showGatekeeper();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
  } else {
    initApp();
  }
})();
