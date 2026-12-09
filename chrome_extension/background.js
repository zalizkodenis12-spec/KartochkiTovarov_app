/**
 * CartoApp Chrome Extension v3.0.0 — Manifest V3 Background Service Worker.
 * True Autonomous Self-Auditing & Self-Learning AI-Agent Bridge.
 * Connects directly to CartoApp WebSocket (/ws/runner) and executes live,
 * strictly-isolated, self-auditing, self-learning product card autofill inside the user's Chrome.
 */

const BROWSER_INFO_LABEL = 'Chrome-розширення CartoApp v3.8 AI-Контролер (Ваш Chrome)';

const MARKETPLACE_DEFAULT_URLS = {
  zakupka: 'https://zakupka.com/cabinet/tovary-foto/new/',
  prom: 'https://my.prom.ua/cms/product/create',
  bigl: 'https://my.prom.ua/cms/product/create',
  rozetka: 'https://seller.rozetka.com.ua/main/goods/add',
  olx: 'https://www.olx.ua/d/uk/adding/',
  shafa: 'https://shafa.ua/uk/new',
  horoshop: 'https://admin.horoshop.ua/',
  opencart: 'https://demo.opencart.com/admin/',
};

const MARKETPLACE_LIST_URLS = {
  zakupka: 'https://zakupka.com/cabinet/tovary-foto/',
  prom: 'https://my.prom.ua/cms/product',
  bigl: 'https://my.prom.ua/cms/product',
  rozetka: 'https://seller.rozetka.com.ua/main/goods',
  olx: 'https://www.olx.ua/uk/myaccount/',
  shafa: 'https://shafa.ua/uk/my-clothes',
};

const existingCatalogCache = new Map(); // cacheKey -> { ts, items: [{title, sku}] }

let ws = null;
let wsConnected = false;
let heartbeatTimer = null;
let reconnectTimer = null;
let activeConfig = null; // { serverHttpUrl, runnerToken, displayName, hwid }
let workingTabId = null;
let lastKnownNewFormUrl = '';
let lastMarketplace = '';
let lastError = '';
let lastJobSummary = '';
let activeJobInFlight = 0;

async function findPreferredWindowId() {
  try {
    const allTabs = await chrome.tabs.query({});
    const dashTab = allTabs.find((t) => /cartoapp\.onrender\.com/i.test(t.url || '') && t.windowId);
    if (dashTab) return dashTab.windowId;
    const win = await chrome.windows.getLastFocused({ windowTypes: ['normal'] });
    if (win && win.id) return win.id;
  } catch (_e) {}
  return undefined;
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function stripHash(url) {
  return String(url || '').split('#')[0];
}

function normalizeUrlNoHash(url) {
  return stripHash(url).replace(/\/+$/, '').toLowerCase();
}

function sameOrigin(urlA, urlB) {
  try {
    return new URL(urlA).origin.toLowerCase() === new URL(urlB).origin.toLowerCase();
  } catch (_e) {
    return false;
  }
}

function looksLikeCreateFormUrl(url) {
  return /\/(new|add|create|adding|product\/create|goods\/add|tovary-foto\/new)(\/|\?|$)/i.test(stripHash(url));
}

function toWsUrl(httpUrl) {
  const clean = String(httpUrl || 'https://cartoapp.onrender.com').replace(/\/+$/, '');
  if (clean.startsWith('https://')) return 'wss://' + clean.slice(8) + '/ws/runner';
  if (clean.startsWith('http://')) return 'ws://' + clean.slice(7) + '/ws/runner';
  return 'wss://cartoapp.onrender.com/ws/runner';
}

async function getOrCreateHwid() {
  const stored = await chrome.storage.local.get(['cartoHwid']);
  if (stored.cartoHwid) return stored.cartoHwid;
  const arr = new Uint8Array(12);
  crypto.getRandomValues(arr);
  const hex = Array.from(arr, (b) => b.toString(16).padStart(2, '0')).join('');
  const hwid = 'ext_' + hex;
  await chrome.storage.local.set({ cartoHwid: hwid });
  return hwid;
}

async function loadSavedConfig() {
  const data = await chrome.storage.local.get(['serverHttpUrl', 'runnerToken', 'displayName']);
  if (data.runnerToken && data.serverHttpUrl) {
    const hwid = await getOrCreateHwid();
    activeConfig = {
      serverHttpUrl: String(data.serverHttpUrl).replace(/\/+$/, ''),
      runnerToken: data.runnerToken,
      displayName: data.displayName || '',
      hwid,
    };
    return activeConfig;
  }
  return null;
}

function updateBadge() {
  try {
    if (wsConnected) {
      chrome.action.setBadgeText({ text: 'ON' });
      chrome.action.setBadgeBackgroundColor({ color: '#0080ff' });
    } else if (activeConfig && activeConfig.runnerToken) {
      chrome.action.setBadgeText({ text: '...' });
      chrome.action.setBadgeBackgroundColor({ color: '#f59e0b' });
    } else {
      chrome.action.setBadgeText({ text: '' });
    }
  } catch (_e) {}
}

function cleanupSocket() {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer);
    heartbeatTimer = null;
  }
  if (ws) {
    try {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      ws.close();
    } catch (_e) {}
    ws = null;
  }
  wsConnected = false;
  updateBadge();
}

function scheduleReconnect(delayMs = 5000) {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectWebSocket();
  }, delayMs);
}

async function connectWebSocket(forceReconnect = false) {
  if (!activeConfig) {
    await loadSavedConfig();
  }
  if (!activeConfig || !activeConfig.runnerToken) {
    updateBadge();
    return;
  }
  if (!forceReconnect && ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }

  cleanupSocket();
  const wsBase = toWsUrl(activeConfig.serverHttpUrl);
  const url = `${wsBase}?token=${encodeURIComponent(activeConfig.runnerToken)}&hwid=${encodeURIComponent(activeConfig.hwid)}`;

  try {
    ws = new WebSocket(url);
  } catch (err) {
    lastError = String(err);
    scheduleReconnect(6000);
    return;
  }

  ws.onopen = () => {
    wsConnected = true;
    lastError = '';
    updateBadge();
    sendHeartbeat();
    heartbeatTimer = setInterval(sendHeartbeat, 12000);
  };

  ws.onmessage = async (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (_e) {
      return;
    }
    const mtype = msg.type;
    if (mtype === 'revoked') {
      lastError = msg.reason || 'Доступ вимкнено власником.';
      cleanupSocket();
      return;
    }
    if (mtype === 'cancel_job') {
      lastJobSummary = '⏸ Пауза';
      if (workingTabId !== null) {
        chrome.scripting
          .executeScript({
            target: { tabId: workingTabId },
            func: () => {
              window.__cartoAppCancelled = true;
              const hud = document.getElementById('__cartoapp_live_hud');
              if (hud) {
                hud.style.borderColor = '#f59e0b';
                const sub = hud.querySelector('div:last-child');
                if (sub) sub.textContent = 'Пауза — зупинено миттєво.';
              }
            },
          })
          .catch(() => {});
      }
      return;
    }
    if (mtype === 'launch_chrome') {
      const jobId = msg.job_id;
      const startUrl = String(msg.start_url || MARKETPLACE_DEFAULT_URLS.zakupka);
      const res = await handleLaunchTab(startUrl);
      sendJson({ type: 'job_result', job_id: jobId, result: res });
      return;
    }
    if (mtype === 'autofill_job') {
      const jobId = msg.job_id;
      let res;
      try {
        res = await handleAutofillJob(msg);
      } catch (err) {
        res = {
          success: false,
          marketplace: msg.marketplace || '',
          error: String(err && err.message ? err.message : err),
          filled_fields: [],
          validation_errors_seen: [],
          validation_errors_fixed: [],
        };
      }
      const titleShort = String((msg.card && msg.card.title_uk) || 'Товар').slice(0, 22);
      lastJobSummary = res.success ? `✓ ${titleShort}` : `✗ ${titleShort}`;
      sendJson({ type: 'job_result', job_id: jobId, result: res });
    }
  };

  ws.onerror = () => {
    lastError = 'Помилка зʼєднання WebSocket';
  };

  ws.onclose = (ev) => {
    wsConnected = false;
    cleanupSocket();
    if (ev && ev.code !== 1000) {
      lastError = `Зʼєднання закрито (код ${ev.code})`;
    }
    scheduleReconnect(5000);
  };
}

function sendJson(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try {
      ws.send(JSON.stringify(obj));
    } catch (_e) {}
  }
}

function sendHeartbeat() {
  sendJson({
    type: 'heartbeat',
    cdp_connected: true,
    browser_info: BROWSER_INFO_LABEL,
  });
}

async function waitForTabComplete(tabId, timeoutMs = 25000, expectReload = false) {
  const start = Date.now();
  if (expectReload) {
    // Give Chrome a short moment to transition tab status into 'loading'
    let sawLoading = false;
    const waitLoadEnd = Date.now() + 2000;
    while (Date.now() < waitLoadEnd) {
      try {
        const t = await chrome.tabs.get(tabId);
        if (t && t.status === 'loading') {
          sawLoading = true;
          break;
        }
      } catch (_e) {
        throw new Error('Вкладку було закрито під час перезавантаження.');
      }
      await sleep(120);
    }
    if (!sawLoading) {
      await sleep(350);
    }
  }

  while (Date.now() - start < timeoutMs) {
    try {
      const tab = await chrome.tabs.get(tabId);
      if (tab && tab.status === 'complete' && tab.url && !tab.url.startsWith('about:')) {
        await sleep(700);
        return tab;
      }
    } catch (_e) {
      throw new Error('Вкладку було закрито під час завантаження.');
    }
    await sleep(300);
  }
  return await chrome.tabs.get(tabId);
}

/**
 * Ensures the seller tab is open and optionally forces a 100% fresh clean load
 * of `targetUrl` so two cards NEVER mix on the same open form.
 */
async function ensureSellerTab(targetUrl, options = {}) {
  const forceFresh = Boolean(options.forceFresh);
  const preferredWinId = await findPreferredWindowId();
  let tab = null;

  if (workingTabId !== null) {
    try {
      tab = await chrome.tabs.get(workingTabId);
    } catch (_e) {
      workingTabId = null;
      tab = null;
    }
  }

  // If workingTabId is unset, reuse any already-open tab for this marketplace in the user's open Chrome window!
  if (!tab && targetUrl) {
    try {
      const targetOrigin = new URL(targetUrl).origin.toLowerCase();
      const allTabs = await chrome.tabs.query(preferredWinId ? { windowId: preferredWinId } : {});
      const sameOriginTab = allTabs.find((t) => {
        try {
          return t.url && new URL(t.url).origin.toLowerCase() === targetOrigin;
        } catch (_e) {
          return false;
        }
      });
      if (sameOriginTab) {
        tab = sameOriginTab;
        workingTabId = tab.id;
      }
    } catch (_e) {}
  }

  if (tab) {
    const targetWinId = preferredWinId || tab.windowId;
    const currentBase = normalizeUrlNoHash(tab.url || '');
    const targetBase = normalizeUrlNoHash(targetUrl || '');

    if (forceFresh) {
      const oldTabId = tab.id;
      try {
        await chrome.scripting.executeScript({
          target: { tabId: oldTabId, allFrames: true },
          world: 'MAIN',
          func: () => {
            try {
              window.onbeforeunload = null;
              window.addEventListener(
                'beforeunload',
                (e) => {
                  e.stopImmediatePropagation();
                },
                true
              );
              Object.defineProperty(window, 'onbeforeunload', {
                configurable: true,
                get: () => null,
                set: () => {},
              });
            } catch (_e) {}
          },
        });
      } catch (_e) {}
      const createOpts = { url: targetUrl, active: true };
      if (targetWinId) createOpts.windowId = targetWinId;
      const newTab = await chrome.tabs.create(createOpts);
      workingTabId = newTab.id;
      chrome.tabs.remove(oldTabId).catch(() => {});
      return await waitForTabComplete(newTab.id, 25000, false);
    }

    // Non-forced (used by launch_chrome & anti-duplicate list scan):
    const updateOpts = { active: true };
    if (targetUrl && (!tab.url || currentBase !== targetBase)) {
      try {
        await chrome.scripting.executeScript({
          target: { tabId: tab.id, allFrames: true },
          world: 'MAIN',
          func: () => {
            try {
              window.onbeforeunload = null;
              window.addEventListener('beforeunload', (e) => e.stopImmediatePropagation(), true);
            } catch (_e) {}
          },
        });
      } catch (_e) {}
      updateOpts.url = targetUrl;
    }
    tab = await chrome.tabs.update(tab.id, updateOpts);
    return await waitForTabComplete(tab.id, 25000, Boolean(updateOpts.url));
  }

  const createOpts = { url: targetUrl, active: true };
  if (preferredWinId) createOpts.windowId = preferredWinId;
  tab = await chrome.tabs.create(createOpts);
  workingTabId = tab.id;
  return await waitForTabComplete(tab.id, 25000, false);
}

async function handleLaunchTab(startUrl) {
  try {
    const tab = await ensureSellerTab(startUrl, { forceFresh: false });
    return {
      ok: true,
      message: `Вкладку маркетплейсу відкрито прямо у вашому Chrome (${tab.url || startUrl})!`,
      cdp_url: 'chrome-extension://live',
    };
  } catch (err) {
    return {
      ok: false,
      message: `Не вдалося відкрити вкладку: ${err && err.message ? err.message : err}`,
    };
  }
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = '';
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function fetchPhotosAsBase64(imageUrls, remoteImages, maxPhotos) {
  const limit = Math.max(1, Math.min(10, Number(maxPhotos) || 4));
  const candidates = [];
  if (Array.isArray(imageUrls)) {
    for (const u of imageUrls) if (u) candidates.push({ url: u, withToken: true });
  }
  if (Array.isArray(remoteImages)) {
    for (const u of remoteImages) if (u) candidates.push({ url: u, withToken: false });
  }

  const out = [];
  const seen = new Set();
  for (const item of candidates) {
    if (out.length >= limit) break;
    if (seen.has(item.url)) continue;
    seen.add(item.url);
    try {
      const headers = {};
      if (item.withToken && activeConfig && activeConfig.runnerToken) {
        headers['X-Runner-Token'] = activeConfig.runnerToken;
      }
      const resp = await fetch(item.url, { headers });
      if (!resp.ok) continue;
      const blob = await resp.blob();
      if (!blob || blob.size < 400 || blob.size > 12 * 1024 * 1024) continue;
      const mime = blob.type && blob.type.startsWith('image/') ? blob.type : 'image/jpeg';
      const buf = await blob.arrayBuffer();
      const ext = mime.includes('png') ? 'png' : mime.includes('webp') ? 'webp' : 'jpg';
      out.push({
        name: `photo_${out.length + 1}.${ext}`,
        mime,
        b64: arrayBufferToBase64(buf),
      });
    } catch (_e) {
      // Try next image source
    }
  }
  return out;
}

async function getRunnerApi(path, timeoutMs = 12000) {
  if (!activeConfig) {
    await loadSavedConfig();
  }
  if (!activeConfig || !activeConfig.serverHttpUrl || !activeConfig.runnerToken) {
    return { ok: false, error: 'Не налаштовано підключення до сервера CartoApp.' };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const url = `${activeConfig.serverHttpUrl.replace(/\/+$/, '')}${path}`;
    const resp = await fetch(url, {
      method: 'GET',
      headers: {
        'X-Runner-Token': activeConfig.runnerToken,
      },
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!resp.ok) {
      return { ok: false, error: `HTTP ${resp.status}` };
    }
    const data = await resp.json();
    return Object.assign({ ok: true }, data);
  } catch (err) {
    clearTimeout(timer);
    return { ok: false, error: String(err && err.message ? err.message : err) };
  }
}

async function postRunnerApi(path, body, timeoutMs = 18000) {
  if (!activeConfig) {
    await loadSavedConfig();
  }
  if (!activeConfig || !activeConfig.serverHttpUrl || !activeConfig.runnerToken) {
    return { ok: false, error: 'Не налаштовано підключення до сервера CartoApp.' };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const url = `${activeConfig.serverHttpUrl.replace(/\/+$/, '')}${path}`;
    const resp = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Runner-Token': activeConfig.runnerToken,
      },
      body: JSON.stringify(body || {}),
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!resp.ok) {
      return { ok: false, error: `HTTP ${resp.status}` };
    }
    const data = await resp.json();
    return Object.assign({ ok: true }, data);
  } catch (err) {
    clearTimeout(timer);
    return { ok: false, error: String(err && err.message ? err.message : err) };
  }
}

async function runEngineInTab(tabId, payload) {
  await chrome.scripting.executeScript({
    target: { tabId },
    files: ['autofill_engine.js'],
  });
  const results = await chrome.scripting.executeScript({
    target: { tabId },
    func: (data) => {
      if (typeof window.__cartoAppRunAutofill !== 'function') {
        return { success: false, error: 'autofill_engine не ініціалізовано на сторінці.' };
      }
      return window.__cartoAppRunAutofill(data);
    },
    args: [payload],
  });
  return (results && results[0] && results[0].result) || { success: false, error: 'Порожня відповідь вкладки.' };
}

function normalizeTitleForDup(str) {
  const map = { а: 'a', с: 'c', е: 'e', і: 'i', о: 'o', р: 'p', х: 'x', к: 'k', м: 'm', т: 't', н: 'h', в: 'b', у: 'y' };
  return String(str || '')
    .toLowerCase()
    .replace(/[асеіорхкмптнву]/g, (ch) => map[ch] || ch)
    .replace(/[^\p{L}\p{N}\s]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function isDuplicateProduct(card, existingItems) {
  if (!Array.isArray(existingItems) || existingItems.length === 0) return null;
  const cardSku = String(card.sku || '').trim().toLowerCase();
  const cardTitles = [card.title_uk, card.title_ru, card.raw_title]
    .map(normalizeTitleForDup)
    .filter((t) => t.length >= 4);

  for (const ex of existingItems) {
    const exSku = String(ex.sku || '').trim().toLowerCase();
    if (cardSku && exSku && cardSku === exSku) {
      return ex.title || cardSku;
    }
    const exTitle = normalizeTitleForDup(ex.title || '');
    if (exTitle.length < 4) continue;
    for (const ct of cardTitles) {
      if (ct === exTitle) return ex.title;
      if (ct.length >= 12 && exTitle.length >= 12 && (exTitle.includes(ct) || ct.includes(exTitle))) {
        return ex.title;
      }
      // Token-set overlap >= 80% (handles minor punctuation/ordering differences)
      const cTokens = new Set(ct.split(' ').filter((w) => w.length >= 2));
      const eTokens = new Set(exTitle.split(' ').filter((w) => w.length >= 2));
      if (cTokens.size >= 3 && eTokens.size >= 3) {
        let common = 0;
        for (const t of cTokens) if (eTokens.has(t)) common++;
        const ratio = common / Math.max(cTokens.size, eTokens.size);
        if (ratio >= 0.8) return ex.title;
      }
    }
  }
  return null;
}

async function handleAutofillJob(job) {
  activeJobInFlight++;
  try {
    return await _runAutofillJobInner(job);
  } finally {
    activeJobInFlight = Math.max(0, activeJobInFlight - 1);
  }
}

async function _runAutofillJobInner(job) {
  const started = Date.now();
  const card = job.card || {};
  const settings = job.settings || {};
  const marketplace = String(job.marketplace || 'universal').toLowerCase();

  const configuredTarget = String(settings.target_admin_url || '').trim();
  const defaultMpUrl = MARKETPLACE_DEFAULT_URLS[marketplace] || MARKETPLACE_DEFAULT_URLS.zakupka;

  // Determine seller catalog list URL for anti-duplicate check (skip for /sandbox/ test pages)
  const isSandbox = /\/sandbox\//i.test(configuredTarget);
  let originKey = marketplace;
  try {
    originKey = `${new URL(configuredTarget || defaultMpUrl).origin.toLowerCase()}|${marketplace}`;
  } catch (_e) {}

  let listUrl = MARKETPLACE_LIST_URLS[marketplace] || '';
  if (configuredTarget && !looksLikeCreateFormUrl(configuredTarget) && !isSandbox) {
    listUrl = configuredTarget;
  }

  // Anti-Duplicate Check: scan seller's existing product list once every 5 minutes per (origin, marketplace)
  if (listUrl && !isSandbox) {
    let cached = existingCatalogCache.get(originKey);
    if (!cached) {
      try {
        const stored = await chrome.storage.local.get(`catalog_cache_${originKey}`);
        if (stored && stored[`catalog_cache_${originKey}`]) {
          cached = stored[`catalog_cache_${originKey}`];
          existingCatalogCache.set(originKey, cached);
        }
      } catch (_e) {}
    }
    const cacheFresh = cached && Date.now() - cached.ts < 5 * 60 * 1000;
    if (!cacheFresh) {
      try {
        let listTab = await ensureSellerTab(listUrl, { forceFresh: false });
        let scanRes = await runEngineInTab(listTab.id, { phase: 'scan_existing', marketplace });
        if (scanRes && scanRes.switch_url) {
          listTab = await ensureSellerTab(scanRes.switch_url, { forceFresh: false });
          scanRes = await runEngineInTab(listTab.id, { phase: 'scan_existing', marketplace });
        }
        if (scanRes && !scanRes.needs_login && Array.isArray(scanRes.items)) {
          if (scanRes.items.length > 0 || scanRes.confirmed_empty === true) {
            const cacheEntry = { ts: Date.now(), items: scanRes.items };
            existingCatalogCache.set(originKey, cacheEntry);
            chrome.storage.local.set({ [`catalog_cache_${originKey}`]: cacheEntry }).catch(() => {});
          }
        }
      } catch (_e) {}
    }

    const cachedAfter = existingCatalogCache.get(originKey);
    const dupMatch = cachedAfter ? isDuplicateProduct(card, cachedAfter.items) : null;
    if (dupMatch) {
      if (workingTabId !== null) {
        await runEngineInTab(workingTabId, { phase: 'skip_duplicate', card }).catch(() => {});
      }
      return {
        success: true,
        skipped_duplicate: true,
        marketplace,
        product_url: listUrl,
        filled_fields: ['skipped_duplicate'],
        warnings: [`Товар вже існує на сайті («${dupMatch}») — пропущено без створення дубля.`],
        validation_errors_seen: [],
        validation_errors_fixed: [],
        duration_sec: Math.round(((Date.now() - started) / 1000) * 100) / 100,
      };
    }
  }

  // Strict per-card fresh form URL selection:
  // If we previously discovered the exact /new/ form URL for this marketplace & origin,
  // navigate directly to it when targetUrl is a list page or unset.
  let targetUrl = configuredTarget || defaultMpUrl;
  if (marketplace === 'zakupka' && /zakupka\.com\/cabinet\/tovary-foto\/?$/i.test(targetUrl)) {
    targetUrl = 'https://zakupka.com/cabinet/tovary-foto/new/';
  }
  if (
    lastMarketplace === marketplace &&
    lastKnownNewFormUrl &&
    (!configuredTarget || (!looksLikeCreateFormUrl(configuredTarget) && sameOrigin(configuredTarget, lastKnownNewFormUrl)))
  ) {
    targetUrl = lastKnownNewFormUrl;
  }

  // ALWAYS force a fresh clean load of the create-product page for EVERY new card!
  let tab = await ensureSellerTab(targetUrl, { forceFresh: true });

  // Step 1: Check login state (wait up to 90s if seller needs to sign in once)
  for (let waitAttempt = 0; waitAttempt < 45; waitAttempt++) {
    const prep = await runEngineInTab(tab.id, { phase: 'inspect', card, settings, marketplace });
    if (prep && prep.needs_login) {
      await sleep(2000);
      try {
        tab = await chrome.tabs.get(tab.id);
      } catch (_e) {
        throw new Error('Вкладку маркетплейсу було закрито.');
      }
      continue;
    }

    if (prep && prep.form_ready) {
      if (tab.url && (looksLikeCreateFormUrl(tab.url) || !lastKnownNewFormUrl)) {
        lastKnownNewFormUrl = stripHash(tab.url);
        lastMarketplace = marketplace;
      }
      break;
    }

    // Step 2: If landed on product list (e.g. /cabinet/tovary-foto/), navigate to "Add product" form
    if (prep && prep.add_button_href) {
      await chrome.tabs.update(tab.id, { url: prep.add_button_href, active: true });
      tab = await waitForTabComplete(tab.id, 25000, true);
      if (tab.url) {
        lastKnownNewFormUrl = stripHash(tab.url);
        lastMarketplace = marketplace;
      }
      break;
    }
    if (prep && prep.clicked_add_button) {
      for (let mWait = 0; mWait < 12; mWait++) {
        await sleep(700);
        tab = await waitForTabComplete(tab.id, 10000, false);
        const check = await runEngineInTab(tab.id, { phase: 'inspect', card, settings, marketplace });
        if (check && check.form_ready) {
          if (tab.url && looksLikeCreateFormUrl(tab.url)) {
            lastKnownNewFormUrl = stripHash(tab.url);
            lastMarketplace = marketplace;
          }
          break;
        }
      }
      break;
    }
    break;
  }

  // Step 3: Fetch photos in background (bypasses page CORS)
  let photosB64 = [];
  if (settings.fill_photos !== false) {
    photosB64 = await fetchPhotosAsBase64(
      job.image_urls || [],
      card.remote_images || [],
      settings.max_photos || 4
    );
  }

  // Step 4: Execute full-form & self-healing visual autofill inside the clean tab!
  const fillRes = await runEngineInTab(tab.id, {
    phase: 'fill',
    job_id: job.job_id || '',
    card,
    settings,
    marketplace,
    photos: photosB64,
  });

  fillRes.duration_sec = Math.round(((Date.now() - started) / 1000) * 100) / 100;
  fillRes.marketplace = marketplace;
  if (fillRes.success && !fillRes.skipped_duplicate && existingCatalogCache.has(originKey)) {
    const entry = existingCatalogCache.get(originKey);
    if (entry && Array.isArray(entry.items)) {
      entry.items.push({ title: card.title_uk || card.raw_title || '', sku: card.sku || '' });
    }
  }
  return fillRes;
}

// Message listener (from site_bridge.js, popup.js, AND injected autofill_engine.js)
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === 'SYNC_RUNNER') {
    (async () => {
      const hwid = await getOrCreateHwid();
      const changed =
        !activeConfig ||
        activeConfig.runnerToken !== msg.runnerToken ||
        activeConfig.serverHttpUrl !== String(msg.serverHttpUrl || 'https://cartoapp.onrender.com').replace(/\/+$/, '');
      activeConfig = {
        serverHttpUrl: String(msg.serverHttpUrl || 'https://cartoapp.onrender.com').replace(/\/+$/, ''),
        runnerToken: String(msg.runnerToken),
        displayName: String(msg.displayName || ''),
        hwid,
      };
      await chrome.storage.local.set({
        serverHttpUrl: activeConfig.serverHttpUrl,
        runnerToken: activeConfig.runnerToken,
        displayName: activeConfig.displayName,
      });
      if ((changed && activeJobInFlight === 0) || !wsConnected) {
        await connectWebSocket(changed && activeJobInFlight === 0);
      }
      sendResponse({
        connected: wsConnected,
        serverHttpUrl: activeConfig.serverHttpUrl,
        displayName: activeConfig.displayName,
        browserInfo: BROWSER_INFO_LABEL,
        lastError,
        lastJobSummary,
      });
    })();
    return true;
  }

  if (msg.type === 'GET_STATUS') {
    (async () => {
      if (!activeConfig) await loadSavedConfig();
      if (activeConfig && activeConfig.runnerToken && !wsConnected) {
        connectWebSocket(false);
      }
      sendResponse({
        connected: wsConnected,
        serverHttpUrl: (activeConfig && activeConfig.serverHttpUrl) || '',
        displayName: (activeConfig && activeConfig.displayName) || '',
        browserInfo: BROWSER_INFO_LABEL,
        lastError,
        lastJobSummary,
      });
    })();
    return true;
  }

  if (msg.type === 'RECONNECT') {
    (async () => {
      await loadSavedConfig();
      await connectWebSocket(true);
      sendResponse({ ok: true, connected: wsConnected });
    })();
    return true;
  }

  // AI Proxy: Smart Category / Rubric picker for autofill_engine.js
  if (msg.type === 'PICK_CATEGORY') {
    (async () => {
      const resp = await postRunnerApi(
        '/api/runner/pick-category',
        {
          card: msg.card || {},
          options: Array.isArray(msg.options) ? msg.options : [],
          marketplace: String(msg.marketplace || 'universal'),
          level_hint: String(msg.level_hint || ''),
          breadcrumb: Array.isArray(msg.breadcrumb) ? msg.breadcrumb : [],
          excluded_labels: Array.isArray(msg.excluded_labels) ? msg.excluded_labels : [],
        },
        15000
      );
      sendResponse(resp);
    })();
    return true;
  }

  // AI Proxy: Smart Marketplace Rubric Search Queries generator
  if (msg.type === 'RUBRIC_QUERIES') {
    (async () => {
      const resp = await postRunnerApi(
        '/api/runner/rubric-queries',
        {
          card: msg.card || {},
          marketplace: String(msg.marketplace || 'universal'),
        },
        12000
      );
      sendResponse({
        ok: Boolean(resp && resp.ok !== false),
        queries: resp && Array.isArray(resp.queries) ? resp.queries : [],
        error: resp && resp.error ? resp.error : '',
      });
    })();
    return true;
  }

  // AI Proxy: Smart Dynamic Characteristics filler for autofill_engine.js
  if (msg.type === 'FILL_CHARACTERISTICS') {
    (async () => {
      const resp = await postRunnerApi(
        '/api/runner/fill-characteristics',
        {
          card: msg.card || {},
          fields: Array.isArray(msg.fields) ? msg.fields : [],
          marketplace: String(msg.marketplace || 'universal'),
        },
        22000
      );
      sendResponse(resp);
    })();
    return true;
  }

  // AI Proxy: Universal Translator Bridge for autofill_engine.js
  if (msg.type === 'TRANSLATE_TEXT') {
    (async () => {
      const resp = await postRunnerApi(
        '/api/runner/translate',
        {
          text: String(msg.text || ''),
          target_lang: String(msg.target_lang || 'ru'),
          is_html: Boolean(msg.is_html),
        },
        18000
      );
      sendResponse({
        ok: Boolean(resp && resp.ok !== false),
        translated: resp && typeof resp.translated === 'string' ? resp.translated : '',
        error: resp && resp.error ? resp.error : '',
      });
    })();
    return true;
  }

  // AI Agent v3.0: Persistent Self-Learning Memory Fetch
  if (msg.type === 'AGENT_GET_MEMORY') {
    (async () => {
      try {
        const domain = encodeURIComponent(String(msg.domain || ''));
        const marketplace = encodeURIComponent(String(msg.marketplace || 'universal'));
        const resp = await getRunnerApi(
          `/api/runner/agent-memory?domain=${domain}&marketplace=${marketplace}`,
          10000
        );
        sendResponse({
          ok: Boolean(resp && resp.ok !== false),
          lessons: resp && Array.isArray(resp.lessons) ? resp.lessons : [],
          error: resp && resp.error ? resp.error : '',
        });
      } catch (err) {
        sendResponse({ ok: false, lessons: [], error: String(err && err.message ? err.message : err) });
      }
    })();
    return true;
  }

  // AI Agent v3.0: Pre-Save Self-Audit
  if (msg.type === 'AGENT_AUDIT') {
    (async () => {
      try {
        const resp = await postRunnerApi(
          '/api/runner/agent-audit',
          {
            domain: String(msg.domain || ''),
            marketplace: String(msg.marketplace || 'universal'),
            card: msg.card || {},
            dom_snapshot: msg.dom_snapshot || {},
          },
          22000
        );
        sendResponse({
          ok: Boolean(resp && resp.ok !== false),
          passed: resp && typeof resp.passed === 'boolean' ? resp.passed : true,
          issues: resp && Array.isArray(resp.issues) ? resp.issues : [],
          repair_actions: resp && Array.isArray(resp.repair_actions) ? resp.repair_actions : [],
          error: resp && resp.error ? resp.error : '',
        });
      } catch (err) {
        sendResponse({
          ok: false,
          passed: true,
          issues: [],
          repair_actions: [],
          error: String(err && err.message ? err.message : err),
        });
      }
    })();
    return true;
  }

  // AI Agent v3.0: Post-Error DOM Diagnosis & Repair Plan
  if (msg.type === 'AGENT_DIAGNOSE') {
    (async () => {
      try {
        const resp = await postRunnerApi(
          '/api/runner/agent-diagnose',
          {
            domain: String(msg.domain || ''),
            marketplace: String(msg.marketplace || 'universal'),
            url: String(msg.url || ''),
            card: msg.card || {},
            errors: Array.isArray(msg.errors) ? msg.errors : [],
            dom_snapshot: msg.dom_snapshot || {},
          },
          26000
        );
        sendResponse({
          ok: Boolean(resp && resp.ok !== false),
          diagnosis: resp && typeof resp.diagnosis === 'string' ? resp.diagnosis : '',
          actions: resp && Array.isArray(resp.actions) ? resp.actions : [],
          learned_rules: resp && Array.isArray(resp.learned_rules) ? resp.learned_rules : [],
          error: resp && resp.error ? resp.error : '',
        });
      } catch (err) {
        sendResponse({
          ok: false,
          diagnosis: '',
          actions: [],
          learned_rules: [],
          error: String(err && err.message ? err.message : err),
        });
      }
    })();
    return true;
  }

  // AI Agent v3.0: Commit Self-Learning Rules & Lesson Outcomes
  if (msg.type === 'AGENT_LEARN') {
    (async () => {
      try {
        const resp = await postRunnerApi(
          '/api/runner/agent-learn',
          {
            domain: String(msg.domain || ''),
            marketplace: String(msg.marketplace || 'universal'),
            lessons: Array.isArray(msg.lessons) ? msg.lessons : [],
            lesson_outcomes: Array.isArray(msg.lesson_outcomes) ? msg.lesson_outcomes : [],
          },
          15000
        );
        sendResponse({
          ok: Boolean(resp && resp.ok !== false),
          saved_count: resp && typeof resp.saved_count === 'number' ? resp.saved_count : 0,
          error: resp && resp.error ? resp.error : '',
        });
      } catch (err) {
        sendResponse({
          ok: false,
          saved_count: 0,
          error: String(err && err.message ? err.message : err),
        });
      }
    })();
    return true;
  }

  return false;
});

// Keepalive alarm so Chrome reconnects automatically after sleep or Render restart
chrome.alarms.create('cartoapp_keepalive', { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'cartoapp_keepalive') {
    connectWebSocket(false);
  }
});

chrome.runtime.onInstalled.addListener(() => {
  connectWebSocket(false);
});
chrome.runtime.onStartup.addListener(() => {
  connectWebSocket(false);
});

loadSavedConfig().then(() => connectWebSocket(false));
