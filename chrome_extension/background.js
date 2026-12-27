/**
 * CartoApp Chrome Extension v3.0.0 — Manifest V3 Background Service Worker.
 * True Autonomous Self-Auditing & Self-Learning AI-Agent Bridge.
 * Connects directly to CartoApp WebSocket (/ws/runner) and executes live,
 * strictly-isolated, self-auditing, self-learning product card autofill inside the user's Chrome.
 */

const _EXT_VER = (() => {
  try {
    return (chrome && chrome.runtime && chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '5.0.0';
  } catch (_e) {
    return '5.0.0';
  }
})();
const BROWSER_INFO_LABEL = `Chrome-розширення CartoApp v${_EXT_VER} AI-Контролер + Зір (Ваш Chrome)`;

const MARKETPLACE_DEFAULT_URLS = {
  zakupka: 'https://zakupka.com/cabinet/tovary-foto/new/',
  prom: 'https://my.prom.ua/cms/product/create',
  bigl: 'https://my.prom.ua/cms/product/create',
  rozetka: 'https://seller.rozetka.com.ua/main/goods/add',
  olx: 'https://www.olx.ua/d/uk/adding/',
  shafa: 'https://shafa.ua/uk/new',
  horoshop: 'https://admin.horoshop.ua/',
  opencart: '',
};

const MARKETPLACE_LIST_URLS = {
  zakupka: 'https://zakupka.com/cabinet/tovary-foto/',
  prom: 'https://my.prom.ua/cms/product',
  bigl: 'https://my.prom.ua/cms/product',
  rozetka: 'https://seller.rozetka.com.ua/main/goods',
  olx: 'https://www.olx.ua/uk/myaccount/',
  shafa: 'https://shafa.ua/uk/my/clothes',
  horoshop: 'https://admin.horoshop.ua/',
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
let lastJobFinishedTs = 0;
const ECO_BATCH_GRACE_MS = 5 * 60 * 1000;
let lastVisionCaptureTs = 0;

function isWithinBatchGraceWindow() {
  return activeJobInFlight > 0 || (lastJobFinishedTs > 0 && Date.now() - lastJobFinishedTs < ECO_BATCH_GRACE_MS);
}

function isCartoAppHostUrl(url) {
  return /(cartoapp|kartochkitovarov-app2)\.onrender\.com/i.test(String(url || ''));
}

async function findPreferredWindowId() {
  // ALWAYS work inside the user's own already-open normal Chrome window (never incognito/guest, never a new window).
  try {
    if (workingTabId !== null) {
      try {
        const wt = await chrome.tabs.get(workingTabId);
        if (wt && wt.windowId && !wt.incognito) return wt.windowId;
      } catch (_e) {}
    }
    const allTabs = await chrome.tabs.query({});
    const dashTab = allTabs.find(
      (t) =>
        !t.incognito &&
        t.windowId &&
        (isCartoAppHostUrl(t.url) ||
          (activeConfig && activeConfig.serverHttpUrl && sameOrigin(t.url || '', activeConfig.serverHttpUrl)))
    );
    if (dashTab) return dashTab.windowId;
    const win = await chrome.windows.getLastFocused({ windowTypes: ['normal'] });
    if (win && win.id && !win.incognito) return win.id;
    const wins = await chrome.windows.getAll({ windowTypes: ['normal'] });
    const normal = (wins || []).find((w) => !w.incognito);
    if (normal) return normal.id;
  } catch (_e) {}
  return undefined;
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function safeTabCall(fn) {
  for (let i = 0; i < 6; i++) {
    try {
      return await fn();
    } catch (err) {
      const msg = String(err && err.message ? err.message : err);
      if (/cannot be edited right now/i.test(msg) && i < 5) {
        await sleep(450);
        continue;
      }
      throw err;
    }
  }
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

let ecoSleeping = false;
let connectPromise = null;
let cancelRequested = false;

async function hasOpenCartoAppTab() {
  try {
    if (!activeConfig) await loadSavedConfig();
    if (!activeConfig || !activeConfig.serverHttpUrl) return false;
    const allTabs = await chrome.tabs.query({});
    return allTabs.some((t) => {
      const u = String((t && t.url) || '');
      return Boolean(u) && sameOrigin(u, activeConfig.serverHttpUrl);
    });
  } catch (_e) {
    return false;
  }
}

function updateBadge() {
  try {
    if (wsConnected) {
      chrome.action.setBadgeText({ text: 'ON' });
      chrome.action.setBadgeBackgroundColor({ color: '#0080ff' });
    } else if (ecoSleeping && activeConfig && activeConfig.runnerToken) {
      chrome.action.setBadgeText({ text: 'ZZZ' });
      chrome.action.setBadgeBackgroundColor({ color: '#64748b' });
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
  const effDelay = isWithinBatchGraceWindow() ? Math.min(delayMs, 1500) : delayMs;
  reconnectTimer = setTimeout(async () => {
    reconnectTimer = null;
    if (!isWithinBatchGraceWindow() && !(await hasOpenCartoAppTab())) {
      ecoSleeping = true;
      cleanupSocket();
      return;
    }
    connectWebSocket();
  }, effDelay);
}

async function connectWebSocket(forceReconnect = false) {
  if (!forceReconnect && connectPromise) {
    return await connectPromise;
  }
  const run = _connectWebSocketImpl(forceReconnect);
  connectPromise = run;
  try {
    return await run;
  } finally {
    if (connectPromise === run) connectPromise = null;
  }
}

async function _connectWebSocketImpl(forceReconnect = false) {
  if (!activeConfig) {
    await loadSavedConfig();
  }
  if (!activeConfig || !activeConfig.runnerToken) {
    ecoSleeping = false;
    updateBadge();
    return;
  }

  // ECO-MODE (Render Free 750h saver): Only keep WebSocket open while a CartoApp tab is open,
  // a job is actively running, OR within 5-min grace window between multi-card batch jobs!
  if (!forceReconnect && !isWithinBatchGraceWindow()) {
    const tabOpen = await hasOpenCartoAppTab();
    if (!tabOpen) {
      ecoSleeping = true;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (ws || wsConnected) {
        cleanupSocket();
      } else {
        updateBadge();
      }
      return;
    }
  }

  ecoSleeping = false;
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
      cancelRequested = true;
      lastJobSummary = '⏸ Пауза';
      if (workingTabId !== null) {
        chrome.scripting
          .executeScript({
            target: { tabId: workingTabId },
            func: () => {
              window.__cartoAppCancelled = true;
              for (const hid of ['__cartoapp_live_hud', '__cartoapp_agent_hud']) {
                const hud = document.getElementById(hid);
                if (hud) {
                  hud.style.borderColor = '#f59e0b';
                  const sub = hud.querySelector('div:last-child');
                  if (sub) sub.textContent = 'Пауза — зупинено миттєво.';
                }
              }
            },
          })
          .catch(() => {});
      }
      return;
    }
    if (mtype === 'manual_continue') {
      if (workingTabId !== null) {
        chrome.scripting
          .executeScript({
            target: { tabId: workingTabId },
            func: () => {
              window.__cartoAppManualContinue = true;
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
    if (mtype === 'agent_command') {
      const jobId = msg.job_id;
      let res;
      try {
        res = await handleAgentCommand(msg);
      } catch (err) {
        res = { ok: false, error: String(err && err.message ? err.message : err) };
      }
      sendJson({ type: 'job_result', job_id: jobId, result: res });
      return;
    }
    if (mtype === 'vision_task') {
      const jobId = msg.job_id;
      let res;
      try {
        res = await handleVisionTask(msg);
      } catch (err) {
        res = { ok: false, error: String(err && err.message ? err.message : err) };
      }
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

  ws.onclose = async (ev) => {
    wsConnected = false;
    cleanupSocket();
    if (ev && ev.code !== 1000) {
      lastError = `Зʼєднання закрито (код ${ev.code})`;
    }
    if (isWithinBatchGraceWindow() || (await hasOpenCartoAppTab())) {
      scheduleReconnect(5000);
    } else {
      ecoSleeping = true;
      updateBadge();
    }
  };
}

function sendJson(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try {
      ws.send(JSON.stringify(obj));
    } catch (_e) {}
  }
}

const SELLER_CABINET_RE = {
  zakupka: /zakupka\.com\/cabinet/i,
  prom: /my\.prom\.ua/i,
  bigl: /my\.(?:bigl|prom)\.ua/i,
  rozetka: /seller\.rozetka\.com\.ua/i,
  olx: /olx\.ua\/.*(?:myaccount|adding|editing)/i,
  shafa: /shafa\.ua\/.*(?:\/my\/|\/new\b|\/edit)/i,
  horoshop: /(?:admin\.horoshop\.ua|horoshop\.(?:ua|com)\/.*admin)/i,
};

async function collectOpenSellerTabs() {
  try {
    const winId = await findPreferredWindowId();
    // Search ALL non-incognito Chrome windows (seller cabinet is often in a 2nd window!), prioritizing preferred window + real seller cabinets!
    const tabs = await chrome.tabs.query({});
    const out = [];
    for (const t of tabs) {
      if (!t || t.incognito || !t.url) continue;
      for (const [mp, cabRx] of Object.entries(SELLER_CABINET_RE)) {
        const domRx = MARKETPLACE_DOMAIN_RE[mp];
        const isCab = cabRx.test(t.url);
        const isDom = domRx && domRx.test(t.url);
        if (isCab || isDom) {
          out.push({
            marketplace: mp,
            url: t.url,
            title: String(t.title || '').slice(0, 80),
            active: Boolean(t.active && (!winId || t.windowId === winId)),
            is_cabinet: isCab,
            _rank: (isCab ? 4 : 0) + (t.active ? 2 : 0) + (winId && t.windowId === winId ? 1 : 0),
          });
          break;
        }
      }
    }
    out.sort((a, b) => b._rank - a._rank);
    return out.map(({ _rank, ...clean }) => clean);
  } catch (_e) {
    return [];
  }
}

async function sendHeartbeat() {
  const openTabs = await collectOpenSellerTabs();
  sendJson({
    type: 'heartbeat',
    cdp_connected: true,
    browser_info: BROWSER_INFO_LABEL,
    open_tabs: openTabs,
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
      if (
        tab &&
        tab.status === 'complete' &&
        !tab.pendingUrl &&
        tab.url &&
        !tab.url.startsWith('about:') &&
        !tab.url.startsWith('chrome-error:')
      ) {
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
      const candidate = await chrome.tabs.get(workingTabId);
      if (candidate && !candidate.incognito && !candidate.pinned && (!preferredWinId || candidate.windowId === preferredWinId)) {
        tab = candidate;
      } else {
        workingTabId = null;
      }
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
      const newTab = await safeTabCall(() => chrome.tabs.create(createOpts));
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
    tab = await safeTabCall(() => chrome.tabs.update(tab.id, updateOpts));
    return await waitForTabComplete(tab.id, 25000, Boolean(updateOpts.url));
  }

  const createOpts = { url: targetUrl, active: true };
  if (preferredWinId) createOpts.windowId = preferredWinId;
  tab = await safeTabCall(() => chrome.tabs.create(createOpts));
  workingTabId = tab.id;
  return await waitForTabComplete(tab.id, 25000, false);
}

const MARKETPLACE_DOMAIN_RE = {
  zakupka: /zakupka\.com/i,
  prom: /prom\.ua/i,
  bigl: /(?:bigl|prom)\.ua/i,
  rozetka: /rozetka\.com\.ua/i,
  olx: /olx\.ua/i,
  shafa: /shafa\.ua/i,
  horoshop: /horoshop\.(?:ua|com)/i,
};

async function handleVisionTask(msg) {
  const goal = String(msg.goal || '').trim();
  const marketplace = String(msg.marketplace || 'universal').toLowerCase();
  const productQuery = String(msg.product_query || '').trim();
  const fieldUpdates = msg.field_updates && typeof msg.field_updates === 'object' ? msg.field_updates : {};
  const saveAfter = Boolean(msg.save_after);
  const domainRe = MARKETPLACE_DOMAIN_RE[marketplace] || null;
  let startUrl = String(msg.start_url || '').trim();
  const maxSteps = Math.max(1, Math.min(15, Number(msg.max_steps) || 10));

  let tab = null;
  const winId = await findPreferredWindowId();
  const allTabs = await chrome.tabs.query(winId ? { windowId: winId } : {});

  // 1. If marketplace was NOT explicitly requested and we already have a seller tab open (e.g. Zakupka),
  //    or if marketplace is known, prefer an already-open tab on THAT marketplace domain!
  const preferOpenTab = Boolean(msg.prefer_open_tab);
  if (preferOpenTab) {
    tab =
      allTabs.find(
        (t) =>
          !t.incognito &&
          t.active &&
          t.url &&
          Object.values(MARKETPLACE_DOMAIN_RE).some((rx) => rx.test(t.url))
      ) || null;
    if (!tab && workingTabId !== null) {
      try {
        const cand = await chrome.tabs.get(workingTabId);
        if (cand && !cand.incognito && cand.url && Object.values(MARKETPLACE_DOMAIN_RE).some((rx) => rx.test(cand.url))) {
          tab = cand;
        }
      } catch (_e) {}
    }
    if (!tab) {
      tab =
        allTabs.find(
          (t) => !t.incognito && t.url && Object.values(MARKETPLACE_DOMAIN_RE).some((rx) => rx.test(t.url))
        ) || null;
    }
  }
  if (!tab && domainRe) {
    if (workingTabId !== null) {
      try {
        const cand = await chrome.tabs.get(workingTabId);
        if (cand && !cand.incognito && cand.url && domainRe.test(cand.url)) {
          tab = cand;
        }
      } catch (_e) {}
    }
    if (!tab) {
      tab = allTabs.find((t) => !t.incognito && t.url && domainRe.test(t.url)) || null;
    }
    if (!tab) {
      const targetUrl =
        startUrl || MARKETPLACE_LIST_URLS[marketplace] || MARKETPLACE_DEFAULT_URLS[marketplace] || '';
      if (targetUrl) {
        tab = await ensureSellerTab(targetUrl, { forceFresh: false });
      }
    }
  } else if (!tab && startUrl) {
    // External/research URL (Google, supplier site, 1688, etc.):
    // Reuse a tab with the same origin OR open a separate tab so we don't overwrite an open marketplace tab!
    let extOrigin = '';
    try {
      extOrigin = new URL(startUrl).origin.toLowerCase();
    } catch (_e) {}
    if (extOrigin) {
      tab = allTabs.find((t) => {
        try {
          return !t.incognito && t.url && new URL(t.url).origin.toLowerCase() === extOrigin;
        } catch (_e) {
          return false;
        }
      }) || null;
    }
    if (tab) {
      const curBase = normalizeUrlNoHash(tab.url || '');
      const tgtBase = normalizeUrlNoHash(startUrl);
      const upd = { active: true };
      if (curBase !== tgtBase) upd.url = startUrl;
      tab = await safeTabCall(() => chrome.tabs.update(tab.id, upd));
      tab = await waitForTabComplete(tab.id, 25000, Boolean(upd.url));
    } else {
      const createOpts = { url: startUrl, active: true };
      if (winId) createOpts.windowId = winId;
      tab = await safeTabCall(() => chrome.tabs.create(createOpts));
      tab = await waitForTabComplete(tab.id, 25000, false);
    }
  } else if (workingTabId !== null) {
    try {
      const cand = await chrome.tabs.get(workingTabId);
      if (cand && !cand.incognito && cand.url && !isCartoAppHostUrl(cand.url) && !/127\.0\.0\.1|localhost/i.test(cand.url)) {
        tab = cand;
      }
    } catch (_e) {}
  }

  if (!tab) {
    tab =
      allTabs.find(
        (t) =>
          !t.incognito &&
          t.url &&
          /(?:zakupka\.com|shafa\.ua|prom\.ua|rozetka\.com\.ua|olx\.ua|bigl\.ua|horoshop)/i.test(t.url)
      ) ||
      allTabs.find(
        (t) =>
          !t.incognito &&
          t.active &&
          t.url &&
          !isCartoAppHostUrl(t.url) &&
          !/127\.0\.0\.1|localhost/i.test(t.url)
      ) ||
      null;
  }
  if (!tab || !tab.id) {
    return {
      ok: false,
      error: `Не знайдено відкритої вкладки маркетплейсу (${marketplace}). Передайте start_url або відкрийте кабінет продавця.`,
    };
  }
  workingTabId = tab.id;
  await chrome.tabs.update(tab.id, { active: true });
  await sleep(250);

  // If we need to open a specific product by name, and the reused tab is NOT on the products list URL
  // (e.g. it's on /new/, /create, /add, the /cabinet/ dashboard, or another /edit/ page),
  // navigate THAT SAME tab straight to the products list URL (preserve seller's subdomain like deniswebstudio.zakupka.com!).
  if (productQuery && tab.url) {
    const isListAlready = /\/(?:tovary-foto|cms\/product|main\/goods|my\/clothes|myaccount)\/?(?:\?.*)?$/i.test(tab.url);
    const isBlankCreate = /\/(?:new|create|add|add-product)\/?(?:\?.*)?$/i.test(tab.url);
    if (!isListAlready || isBlankCreate) {
      const listFallback = startUrl || MARKETPLACE_LIST_URLS[marketplace] || '';
      if (listFallback) {
        const curBase = normalizeUrlNoHash(tab.url);
        const listBase = normalizeUrlNoHash(listFallback);
        if (isBlankCreate || curBase !== listBase) {
          tab = await safeTabCall(() => chrome.tabs.update(tab.id, { url: listFallback, active: true }));
          tab = await waitForTabComplete(tab.id, 20000, true);
        }
      }
    }
  }

  let domain = '';
  try {
    domain = new URL(tab.url || startUrl || 'https://localhost').hostname.replace(/^www\./i, '');
  } catch (_e) {}
  let learnedScripts = [];
  if (domain) {
    try {
      const mem = await getRunnerApi(
        `/api/runner/agent-memory?domain=${encodeURIComponent(domain)}&marketplace=${encodeURIComponent(marketplace)}`,
        6000
      );
      if (mem && Array.isArray(mem.lessons)) {
        learnedScripts = mem.lessons;
      }
    } catch (_e) {}
  }

  // Navigation-aware execution loop (up to 3 hops, e.g. list -> product edit page -> done)
  let navigatedForProduct = false;
  let finalResult = { ok: false, error: 'Порожня відповідь вкладки.' };
  for (let hop = 0; hop < 3; hop++) {
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['autofill_engine.js'] });
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: (data) => {
        if (typeof window.__cartoAppRunVisionGoal !== 'function') {
          return { ok: false, error: 'autofill_engine не підтримує __cartoAppRunVisionGoal.' };
        }
        return window.__cartoAppRunVisionGoal(data);
      },
      args: [
        {
          goal,
          marketplace,
          maxSteps,
          productQuery: navigatedForProduct ? '' : productQuery,
          fieldUpdates,
          saveAfter,
          learnedScripts,
        },
      ],
    });
    finalResult = (results && results[0] && results[0].result) || { ok: false, error: 'Порожня відповідь вкладки.' };
    if (finalResult && finalResult.need_navigate) {
      const nextUrl = String(finalResult.need_navigate);
      if (!finalResult.is_list_tab) {
        navigatedForProduct = true;
      }
      tab = await safeTabCall(() => chrome.tabs.update(tab.id, { url: nextUrl, active: true }));
      tab = await waitForTabComplete(tab.id, 22000, true);
      await sleep(300);
      continue;
    }
    break;
  }
  return finalResult;
}

/**
 * AI Agent v6.2 — Strictly Isolated Command Dispatcher.
 * Injects ONLY `ai_agent_runner.js` (NEVER touches `autofill_engine.js` or `handleAutofillJob`).
 * Uses isolated self-learning memory endpoints (`/api/runner/chat-agent-memory` & `/api/runner/chat-agent-learn`).
 */
let agentCommandQueue = Promise.resolve();

function handleAgentCommand(msg) {
  const next = agentCommandQueue.then(() => _handleAgentCommandImpl(msg), () => _handleAgentCommandImpl(msg));
  agentCommandQueue = next.catch(() => {});
  return next;
}

async function navigateTabClean(tabId, url) {
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      world: 'MAIN',
      func: () => {
        try { window.onbeforeunload = null; } catch (_e) {}
      },
    });
  } catch (_e) {}
  await safeTabCall(() => chrome.tabs.update(tabId, { url, active: true }));
  return await waitForTabComplete(tabId, 25000, true);
}

async function _handleAgentCommandImpl(msg) {
  activeJobInFlight++;
  cancelRequested = false;
  try {
    const command = String(msg.command || '').trim();
    const payload = msg.payload && typeof msg.payload === 'object' ? Object.assign({}, msg.payload) : {};
    const marketplace = String(payload.marketplace || 'universal').toLowerCase();
    const domainRe = MARKETPLACE_DOMAIN_RE[marketplace] || null;
    const cabinetRe = SELLER_CABINET_RE[marketplace] || domainRe;
    const productUrl = String(payload.product_url || '').trim();
    let startUrl = String(
      payload.start_url || MARKETPLACE_LIST_URLS[marketplace] || MARKETPLACE_DEFAULT_URLS[marketplace] || ''
    ).trim();
    const preferOpenTab = Boolean(payload.prefer_open_tab);

    let tab = null;
    const winId = await findPreferredWindowId();
    const allTabs = (await chrome.tabs.query({})).filter((t) => t && !t.incognito && !t.pinned);
    const sameWinTabs = winId ? allTabs.filter((t) => t.windowId === winId) : allTabs;

    // 1. Resolve target SELLER CABINET tab first (NEVER hijack public buyer tabs like prom.ua/p... when my.prom.ua is open!)
    if (domainRe) {
      if (workingTabId !== null) {
        try {
          const cand = await chrome.tabs.get(workingTabId);
          if (cand && !cand.incognito && !cand.pinned && cand.url && cabinetRe.test(cand.url)) {
            tab = cand;
          }
        } catch (_e) {}
      }
      if (!tab) {
        tab =
          sameWinTabs.find((t) => t.active && t.url && cabinetRe.test(t.url)) ||
          sameWinTabs.find((t) => t.url && cabinetRe.test(t.url)) ||
          allTabs.find((t) => t.url && cabinetRe.test(t.url)) ||
          null;
      }
      // Preserve seller's custom subdomain on Zakupka / Horoshop if already open
      if (tab && tab.url && (marketplace === 'zakupka' || marketplace === 'horoshop')) {
        try {
          const curOrigin = new URL(tab.url).origin;
          if (marketplace === 'zakupka' && /zakupka\.com/i.test(curOrigin)) {
            if (!payload.start_url || /\/(?:new|create|add)/i.test(payload.start_url)) {
              startUrl = `${curOrigin}/cabinet/tovary-foto/`;
            }
          } else if (marketplace === 'horoshop' && !payload.start_url) {
            startUrl = `${curOrigin}/`;
          }
        } catch (_e) {}
      }
    }

    if (!tab && (preferOpenTab || !domainRe)) {
      tab =
        sameWinTabs.find((t) => t.active && t.url && Object.values(SELLER_CABINET_RE).some((rx) => rx.test(t.url))) ||
        allTabs.find((t) => t.url && Object.values(SELLER_CABINET_RE).some((rx) => rx.test(t.url))) ||
        null;
    }

    if (!tab) {
      const openUrl = productUrl || startUrl;
      if (openUrl) {
        tab = await ensureSellerTab(openUrl, { forceFresh: false });
      }
    }

    if (!tab || !tab.id) {
      return {
        ok: false,
        error: `Не знайдено вкладки кабінету маркетплейсу (${marketplace}). Відкрийте кабінет продавця у Chrome.`,
      };
    }

    workingTabId = tab.id;
    await safeTabCall(() => chrome.tabs.update(tab.id, { active: true }));
    await sleep(220);

    // 2. Navigate cleanly to direct product_url OR catalog list URL when needed (with beforeunload suppression!)
    let navigatedForProduct = false;
    const isListUrlRx = /\/(?:tovary-foto(?:\/all|\/page\d+)?|cms\/product(?:\/list|\/all)?|main\/goods(?:\/all)?|my\/clothes|myaccount)\/?(?:\?.*)?(?:#.*)?$/i;
    const isBlankCreateRx = /\/(?:new|create|add|adding|add-product)\/?(?:\?.*)?$/i;
    const isEditOrCreateRx = /\/(?:edit|update|create|new|add|adding|add-product)(?:\/|\?|$)/i;

    if ((command === 'edit_product' || command === 'inspect_page') && productUrl) {
      if (normalizeUrlNoHash(tab.url || '') !== normalizeUrlNoHash(productUrl)) {
        tab = await navigateTabClean(tab.id, productUrl);
        await sleep(350);
      }
      navigatedForProduct = true;
    } else if ((command === 'edit_product' || command === 'inspect_page') && payload.product_query && tab.url) {
      const isListAlready = isListUrlRx.test(tab.url);
      const isBlankCreate = isBlankCreateRx.test(tab.url);
      if ((!isListAlready || isBlankCreate) && startUrl) {
        if (isBlankCreate || normalizeUrlNoHash(tab.url) !== normalizeUrlNoHash(startUrl)) {
          tab = await navigateTabClean(tab.id, startUrl);
          await sleep(350);
        }
      }
    } else if ((command === 'scan_catalog' || command === 'delete_products') && startUrl && tab.url) {
      // ALWAYS navigate to products list if tab is on dashboard, /orders, /edit, /create, or wrong domain!
      const isListAlready = isListUrlRx.test(tab.url);
      const isEditOrCreate = isEditOrCreateRx.test(tab.url);
      const isSameCabinet = !cabinetRe || cabinetRe.test(tab.url);
      if (!isListAlready || isEditOrCreate || !isSameCabinet) {
        tab = await navigateTabClean(tab.id, startUrl);
        await sleep(400);
      }
    }

    // 3. Fetch isolated chat-agent lessons from `chat_agent_lessons` (NEVER touches `agent_lessons`)
    const fetchAgentLessonsForUrl = async (urlStr) => {
      try {
        const dom = new URL(urlStr || 'https://localhost').hostname.replace(/^www\./i, '');
        if (!dom) return [];
        const mem = await getRunnerApi(
          `/api/runner/chat-agent-memory?domain=${encodeURIComponent(dom)}&marketplace=${encodeURIComponent(marketplace)}`,
          6000
        );
        return mem && Array.isArray(mem.lessons) ? mem.lessons : [];
      } catch (_e) {
        return [];
      }
    };
    let learnedLessons = command === 'edit_product' ? await fetchAgentLessonsForUrl(tab.url || startUrl) : [];

    const execAgentInTab = async (tabId, cmd, cmdPayload) => {
      if (cancelRequested) return { ok: false, cancelled: true, error: 'Зупинено користувачем.' };
      try {
        await chrome.scripting.executeScript({ target: { tabId }, files: ['ai_agent_runner.js'] });
        const results = await chrome.scripting.executeScript({
          target: { tabId },
          func: (req) => {
            if (typeof window.__cartoAiAgentExecute !== 'function') {
              return { ok: false, error: 'ai_agent_runner.js не ініціалізував __cartoAiAgentExecute.' };
            }
            return window.__cartoAiAgentExecute(req);
          },
          args: [{ command: cmd, payload: cmdPayload }],
        });
        return (results && results[0] && results[0].result) || { ok: false, error: 'Порожня відповідь вкладки.' };
      } catch (execErr) {
        // Classic form submit / pagination redirect aborts executeScript ("Frame was removed") -> treat as navigation settled!
        const em = String(execErr && execErr.message ? execErr.message : execErr);
        if (/frame.*removed|cannot access|no tab|navigation|back\/forward/i.test(em)) {
          if (cmd === 'click_next_page') {
            tab = await waitForTabComplete(tabId, 15000, false).catch(() => tab);
            return { ok: true, navigated: true, url: (tab && tab.url) || '' };
          }
          if (cmd === 'edit_product') {
            tab = await waitForTabComplete(tabId, 15000, false).catch(() => tab);
            return { ok: true, saved: true, navigated: true, url: (tab && tab.url) || '', applied: ['saved_with_redirect'], failed: [] };
          }
        }
        throw execErr;
      }
    };

    // 4A. Multi-page catalog scanning (`scan_catalog`) — preserves title-only duplicates & handles Zakupka tab switch!
    if (command === 'scan_catalog') {
      const maxPages = Math.max(1, Math.min(15, Number(payload.max_pages) || 6));
      const allItems = [];
      const seenKeys = new Set();
      let pagesScanned = 0;
      let lastUrl = tab.url || startUrl;

      for (let pageIdx = 0; pageIdx < maxPages + 1; pageIdx++) {
        if (cancelRequested) {
          return { ok: false, cancelled: true, url: lastUrl, pages_scanned: pagesScanned, items: allItems };
        }
        const pageRes = await execAgentInTab(
          tab.id,
          'scan_catalog',
          Object.assign({}, payload, { _already_searched: pagesScanned > 0 })
        );
        if (pageRes && pageRes.need_navigate) {
          tab = await navigateTabClean(tab.id, String(pageRes.need_navigate));
          await sleep(400);
          continue;
        }
        if (!pageRes || pageRes.ok === false) {
          if (pagesScanned === 0) return pageRes || { ok: false, error: 'Не вдалося просканувати каталог.' };
          break;
        }
        pagesScanned++;
        lastUrl = pageRes.url || lastUrl;
        let newlyAdded = 0;
        const pageItems = Array.isArray(pageRes.items) ? pageRes.items : [];
        for (let rowIdx = 0; rowIdx < pageItems.length; rowIdx++) {
          const item = pageItems[rowIdx];
          // ONLY deduplicate across pages by real ID or URL — NEVER drop same-title duplicates without IDs!
          const key = item.id
            ? `id:${item.id}`
            : item.url
            ? `url:${item.url}`
            : `p${pageIdx}:r${rowIdx}:${String(item.title || '').toLowerCase()}`;
          if (seenKeys.has(key)) continue;
          seenKeys.add(key);
          allItems.push(item);
          newlyAdded++;
        }
        if (pagesScanned >= maxPages || !pageRes.has_next_page) break;
        if (pagesScanned > 1 && newlyAdded === 0) break;

        if (pageRes.next_page_url && normalizeUrlNoHash(pageRes.next_page_url) !== normalizeUrlNoHash(lastUrl)) {
          tab = await navigateTabClean(tab.id, pageRes.next_page_url);
          await sleep(400);
        } else if (pageRes.can_click_next) {
          const clickRes = await execAgentInTab(tab.id, 'click_next_page', {});
          if (!clickRes || !clickRes.ok) break;
          tab = await waitForTabComplete(tab.id, 15000, false).catch(() => tab);
          await sleep(450);
        } else {
          break;
        }
      }

      return {
        ok: true,
        url: lastUrl,
        pages_scanned: pagesScanned,
        items: allItems,
      };
    }

    // 4B. Safe product / duplicate deletion (`delete_products`)
    if (command === 'delete_products') {
      return await execAgentInTab(tab.id, 'delete_products', payload);
    }

    // 4C. Navigation-aware `edit_product` & `inspect_page` (up to 5 hops, preserving `is_list_tab`!)
    if (command === 'edit_product' || command === 'inspect_page') {
      let agentPhotosB64 = [];
      if (command === 'edit_product') {
        const imgUrls = Array.isArray(payload.image_urls) ? payload.image_urls : [];
        const remUrls =
          Array.isArray(payload.remote_images) && payload.remote_images.length > 0
            ? payload.remote_images
            : payload.operations && Array.isArray(payload.operations.photo_urls)
            ? payload.operations.photo_urls
            : [];
        if (imgUrls.length > 0 || remUrls.length > 0) {
          agentPhotosB64 = await fetchPhotosAsBase64(imgUrls, remUrls, Number(payload.max_photos) || 8);
        }
        await installSaveNetworkHook(tab.id);
      }
      let finalRes = { ok: false, error: 'Порожня відповідь AI-агента.' };
      for (let hop = 0; hop < 5; hop++) {
        if (cancelRequested) {
          return { ok: false, cancelled: true, error: 'Зупинено користувачем.' };
        }
        const includePhotos = command === 'edit_product' && (navigatedForProduct || !payload.product_query);
        finalRes = await execAgentInTab(
          tab.id,
          command,
          Object.assign({}, payload, {
            _opened_product: navigatedForProduct,
            learned_lessons: learnedLessons,
            photos_b64: includePhotos ? agentPhotosB64 : [],
          })
        );
        if (finalRes && finalRes.need_navigate) {
          const nextUrl = String(finalRes.need_navigate);
          if (!finalRes.is_list_tab) {
            navigatedForProduct = true;
          }
          tab = await navigateTabClean(tab.id, nextUrl);
          await sleep(400);
          if (command === 'edit_product') {
            learnedLessons = await fetchAgentLessonsForUrl(tab.url || nextUrl);
            await installSaveNetworkHook(tab.id);
          }
          continue;
        }
        break;
      }

      // CRITICAL: Never return ok:true if we exhausted all 5 hops and still never opened the product!
      if (finalRes && finalRes.need_navigate) {
        return {
          ok: false,
          error: 'Перевищено ліміт переходів (5) під час пошуку/відкриття товару.',
        };
      }

      // Prom.ua / Bigl safe 2-step exit (`Зберегти, перейти до списку`) from background.js so reload never drops result
      if (command === 'edit_product' && finalRes && finalRes.ok && finalRes.needs_prom_list_exit && tab && tab.id && !cancelRequested) {
        try {
          const exitRes = await chrome.scripting
            .executeScript({
              target: { tabId: tab.id },
              func: () => {
                const rx = /(зберегти,?\s*перейти\s+до\s+списку|сохранить,?\s*перейти\s+к\s+списку)/i;
                const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
                const hit = els.find((el) => {
                  const r = el.getBoundingClientRect();
                  if (r.width < 20 || r.height < 16) return false;
                  const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                  return rx.test(t) && t.length <= 50;
                });
                if (!hit) return false;
                hit.scrollIntoView({ behavior: 'instant', block: 'center' });
                hit.click();
                return true;
              },
            })
            .catch(() => null);
          if (exitRes && exitRes[0] && exitRes[0].result) {
            await waitForTabComplete(tab.id, 12000, true).catch(() => null);
            await sleep(400);
          }
        } catch (_e) {}
      }

      // OLX / Shafa post-save promo-upsell skip ("Опублікувати без реклами" / "Пропустити")
      if (
        command === 'edit_product' &&
        finalRes &&
        finalRes.ok &&
        finalRes.saved &&
        (marketplace === 'shafa' || marketplace === 'olx') &&
        tab &&
        tab.id &&
        !cancelRequested
      ) {
        try {
          await sleep(700);
          await waitForTabComplete(tab.id, 8000, false).catch(() => null);
          const skipRes = await chrome.scripting
            .executeScript({
              target: { tabId: tab.id },
              func: () => {
                const promoRx =
                  /^(опублікувати|опубликовать|продовжити|продолжить|зберегти|сохранить)\s+(без\s+реклам|без\s+просуван|без\s+продвижен|безкоштовн|бесплатн)/i;
                const shortRx = /^(без\s+реклам[иы]|не\s+рекламувати|пропустити|пропустить)$/i;
                const hit = Array.from(document.querySelectorAll('button, a, [role="button"]')).find((el) => {
                  const r = el.getBoundingClientRect();
                  if (r.width < 20 || r.height < 16) return false;
                  const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                  return t && t.length <= 50 && (promoRx.test(t) || shortRx.test(t));
                });
                if (!hit) return false;
                hit.click();
                return true;
              },
            })
            .catch(() => null);
          if (skipRes && skipRes[0] && skipRes[0].result) {
            await sleep(800);
          }
        } catch (_e) {}
      }

      return finalRes;
    }

    return { ok: false, error: `Невідома команда AI-агента: ${command}` };
  } finally {
    activeJobInFlight = Math.max(0, activeJobInFlight - 1);
    lastJobFinishedTs = Date.now();
  }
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
  if (!activeConfig) {
    await loadSavedConfig();
  }
  const limit = Math.max(1, Math.min(10, Number(maxPhotos) || 4));
  // imageUrls = already deduplicated & normalized local photos from backend.
  // NEVER mix imageUrls + remoteImages for the same card, otherwise the exact same photos get uploaded twice!
  const localList = Array.isArray(imageUrls) ? imageUrls.filter(Boolean) : [];
  const remoteList = Array.isArray(remoteImages) ? remoteImages.filter(Boolean) : [];
  const candidates =
    localList.length > 0
      ? localList.map((u) => ({ url: u, withToken: true }))
      : remoteList.map((u) => ({ url: u, withToken: false }));

  const out = [];
  const seenUrls = new Set();
  const seenHashes = new Set();

  async function tryFetch(item) {
    if (out.length >= limit) return;
    if (seenUrls.has(item.url)) return;
    seenUrls.add(item.url);
    for (let attempt = 0; attempt < 2; attempt++) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 12000);
      try {
        let fetchUrl = item.url;
        // CRITICAL: Rewrite relative or http:// -> activeConfig.serverHttpUrl (https://) for /api/runner/media
        // so Render's 301 HTTP->HTTPS redirect NEVER strips the X-Runner-Token header!
        if (item.withToken && activeConfig && activeConfig.serverHttpUrl && /\/api\/runner\/media\b/i.test(fetchUrl)) {
          try {
            const parsed = new URL(fetchUrl, activeConfig.serverHttpUrl);
            fetchUrl = `${activeConfig.serverHttpUrl.replace(/\/+$/, '')}${parsed.pathname}${parsed.search}`;
          } catch (_ue) {}
        }
        const headers = {};
        if (item.withToken && activeConfig && activeConfig.runnerToken && sameOrigin(fetchUrl, activeConfig.serverHttpUrl)) {
          headers['X-Runner-Token'] = activeConfig.runnerToken;
        }
        const resp = await fetch(fetchUrl, { headers, signal: controller.signal });
        clearTimeout(timer);
        if (!resp.ok) {
          if ((resp.status === 429 || resp.status >= 500) && attempt === 0) {
            await sleep(700);
            continue;
          }
          return;
        }
        const blob = await resp.blob();
        if (!blob || blob.size < 400 || blob.size > 12 * 1024 * 1024) return;
        const rawType = String(blob.type || '').toLowerCase();
        if (/(text\/|application\/json|xml|svg|html)/i.test(rawType)) return;
        const buf = await blob.arrayBuffer();
        const u8 = new Uint8Array(buf);
        const isJpg = u8.length >= 3 && u8[0] === 0xff && u8[1] === 0xd8 && u8[2] === 0xff;
        const isPng = u8.length >= 4 && u8[0] === 0x89 && u8[1] === 0x50 && u8[2] === 0x4e && u8[3] === 0x47;
        const isGif = u8.length >= 4 && u8[0] === 0x47 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x38;
        const isWebp = u8.length >= 12 && u8[0] === 0x52 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x46 && u8[8] === 0x57 && u8[9] === 0x45 && u8[10] === 0x42 && u8[11] === 0x50;
        if (!isJpg && !isPng && !isWebp && !isGif) return;
        const mime = isPng ? 'image/png' : isWebp ? 'image/webp' : isGif ? 'image/gif' : 'image/jpeg';
        const digest = await crypto.subtle.digest('SHA-256', buf);
        const hashHex = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
        if (seenHashes.has(hashHex)) return;
        seenHashes.add(hashHex);
        const ext = isPng ? 'png' : isWebp ? 'webp' : isGif ? 'gif' : 'jpg';
        out.push({
          name: `photo_${out.length + 1}.${ext}`,
          mime,
          b64: arrayBufferToBase64(buf),
        });
        return;
      } catch (_e) {
        clearTimeout(timer);
        if (attempt === 0) {
          await sleep(500);
          continue;
        }
      }
    }
  }

  for (const item of candidates) {
    if (out.length >= limit) break;
    await tryFetch(item);
  }
  // Fallback / top-up from remoteList if localList yielded fewer than limit
  if (out.length < limit && localList.length > 0 && remoteList.length > 0) {
    for (const u of remoteList) {
      if (out.length >= limit) break;
      await tryFetch({ url: u, withToken: false });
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

/**
 * Installs (once per page) a MAIN-world fetch/XHR observer that records mutating requests
 * (POST/PUT/PATCH) and their HTTP status into <html data-carto-net="...">.
 * The isolated autofill engine reads it to know for sure that the product was saved via AJAX,
 * even when the URL does not change and the success toast disappears quickly.
 */
async function installSaveNetworkHook(tabId) {
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      world: 'MAIN',
      func: () => {
        if (window.__cartoNetHookInstalled) return;
        window.__cartoNetHookInstalled = true;
        const IGNORE_RX = /(google|gstatic|facebook|doubleclick|analytics|metrika|yandex|sentry|hotjar|clarity|tiktok|\/log|\/track|\/stat|\/collect|\/events?\b|\/ping|\/beacon|autocomplete|suggest|search|upload|image|photo|translate|rubric|category\/(tree|search)|draft-autosave|\/product\/list|\/products\/list|ProductList|GetProductList)/i;
        const push = (rec) => {
          try {
            const root = document.documentElement;
            let arr = [];
            try {
              arr = JSON.parse(root.getAttribute('data-carto-net') || '[]');
            } catch (_e) {
              arr = [];
            }
            arr.push(rec);
            if (arr.length > 40) arr = arr.slice(-40);
            root.setAttribute('data-carto-net', JSON.stringify(arr));
          } catch (_e) {}
        };
        const classifyBody = (txt) => {
          const t = String(txt || '').slice(0, 6000);
          if (!t) return 'empty';
          if (/"(errors?|error_message|validation|validationErrors|fieldErrors|userErrors|graphQLErrors)"\s*:\s*(\{\s*"|\[\s*[{"]|"[^"]{2,})/i.test(t)) return 'errors';
          if (/"__typename"\s*:\s*"[^"]*Error"/i.test(t)) return 'errors';
          if (/"(success|ok|status)"\s*:\s*(false|"error"|"fail)/i.test(t)) return 'errors';
          if (/"(product_id|productId|item_id|advert_id|createdProduct|savedProduct)"\s*:\s*("?\d+|\{)/i.test(t)) return 'id';
          if (/"(id)"\s*:\s*"?\d{2,}/i.test(t) && !/"(products|items|edges|nodes)"\s*:\s*\[/i.test(t)) return 'id';
          if (
            /"(success|ok|result)"\s*:\s*true/i.test(t) ||
            /"(status|result)"\s*:\s*"(ok|success|saved)"/i.test(t)
          )
            return 'ok';
          if (/"(redirect|redirect_url|location|url)"\s*:\s*"[^"]*\/(edit|product|tovar|item|goods)/i.test(t)) return 'redirect';
          return 'unknown';
        };
        const origFetch = window.fetch;
        if (typeof origFetch === 'function') {
          window.fetch = function (input, init) {
            const method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
            const url = String((input && input.url) || input || '');
            const p = origFetch.apply(this, arguments);
            if (/^(POST|PUT|PATCH)$/.test(method) && !IGNORE_RX.test(url)) {
              p.then((resp) => {
                try {
                  resp
                    .clone()
                    .text()
                    .then((txt) => push({ ts: Date.now(), m: method, u: url.slice(0, 200), s: resp.status, b: classifyBody(txt) }))
                    .catch(() => push({ ts: Date.now(), m: method, u: url.slice(0, 200), s: resp.status, b: 'unknown' }));
                } catch (_e) {}
              }).catch(() => {});
            }
            return p;
          };
        }
        const XO = XMLHttpRequest.prototype.open;
        const XS = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.open = function (method, url) {
          this.__cartoM = String(method || 'GET').toUpperCase();
          this.__cartoU = String(url || '');
          return XO.apply(this, arguments);
        };
        XMLHttpRequest.prototype.send = function () {
          const xhr = this;
          if (/^(POST|PUT|PATCH)$/.test(xhr.__cartoM || '') && !IGNORE_RX.test(xhr.__cartoU || '')) {
            xhr.addEventListener('loadend', () => {
              let body = '';
              try {
                body = typeof xhr.responseText === 'string' ? xhr.responseText : '';
              } catch (_e) {}
              push({ ts: Date.now(), m: xhr.__cartoM, u: String(xhr.__cartoU).slice(0, 200), s: xhr.status, b: classifyBody(body) });
            });
          }
          return XS.apply(this, arguments);
        };
      },
    });
  } catch (_e) {}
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
      // STRICT exact normalized title match ONLY (never fuzzy/substring — prevents false skips on Facebook vs Instagram vs TikTok or color variants!)
      if (ct === exTitle) return ex.title;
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
    lastJobFinishedTs = Date.now();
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
  if (listUrl && !isSandbox && settings.check_duplicates !== false) {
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
    const cacheFresh = cached && Date.now() - cached.ts < 25 * 60 * 1000;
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
            // Union-merge with previously cached items so multi-page batches never forget earlier created cards
            const prevItems = (cached && Array.isArray(cached.items)) ? cached.items : [];
            const merged = [];
            const seenKeys = new Set();
            for (const it of [...scanRes.items, ...prevItems]) {
              const k = `${String(it.sku || '').trim().toLowerCase()}|${normalizeTitleForDup(it.title || '')}`;
              if (!k || k === '|' || seenKeys.has(k)) continue;
              seenKeys.add(k);
              merged.push(it);
            }
            const cacheEntry = { ts: Date.now(), items: merged };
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
  if (lastMarketplace && lastMarketplace !== marketplace) {
    lastKnownNewFormUrl = '';
  }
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
  let tab = null;
  if (!targetUrl) {
    const winId = await findPreferredWindowId();
    const tabs = await chrome.tabs.query(winId ? { windowId: winId } : {});
    tab = tabs.find(
      (t) =>
        !t.incognito &&
        t.url &&
        !isCartoAppHostUrl(t.url) &&
        !/127\.0\.0\.1|localhost/i.test(t.url)
    );
    if (!tab) {
      throw new Error('Вкажіть URL адмінки магазину в налаштуваннях партії або відкрийте сторінку додавання товару у вкладці Chrome.');
    }
    workingTabId = tab.id;
    await chrome.tabs.update(tab.id, { active: true });
    await sleep(300);
  } else {
    tab = await ensureSellerTab(targetUrl, { forceFresh: true });
  }

  // Step 1: Check login state & wait for SPA form/button to mount (do NOT break on first empty tick!)
  let spaMountRetries = 0;
  let reloadedOnce = false;
  for (let waitAttempt = 0; waitAttempt < 45; waitAttempt++) {
    let prep = null;
    try {
      prep = await runEngineInTab(tab.id, { phase: 'inspect', card, settings, marketplace });
    } catch (_e) {
      prep = null;
    }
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
      if (tab.url && looksLikeCreateFormUrl(tab.url)) {
        lastKnownNewFormUrl = stripHash(tab.url);
        lastMarketplace = marketplace;
      }
      break;
    }

    // Step 2: If landed on product list (e.g. /cabinet/tovary-foto/), navigate to "Add product" form
    if (prep && prep.add_button_href) {
      await chrome.tabs.update(tab.id, { url: prep.add_button_href, active: true });
      tab = await waitForTabComplete(tab.id, 25000, true);
      if (tab.url && looksLikeCreateFormUrl(tab.url)) {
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

    // SPA (Prom / Rozetka / Shafa / Horoshop) may still be hydrating after tab.status === 'complete'
    spaMountRetries++;
    if (spaMountRetries === 4 && targetUrl && !reloadedOnce) {
      reloadedOnce = true;
      await chrome.tabs.update(tab.id, { url: targetUrl, active: true }).catch(() => {});
      tab = await waitForTabComplete(tab.id, 25000, true).catch(() => tab);
      continue;
    }
    if (spaMountRetries < 8) {
      await sleep(800);
      continue;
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
  await installSaveNetworkHook(tab.id);
  const fillRes = await runEngineInTab(tab.id, {
    phase: 'fill',
    job_id: job.job_id || '',
    card,
    settings,
    marketplace,
    photos: photosB64,
  });

  // Step 4.2: Prom.ua / Bigl clean exit to product list AFTER Step-1 "Зберегти зміни" succeeded!
  // Executed from background.js so a hard page reload on "Зберегти, перейти до списку" NEVER aborts the engine result!
  if (fillRes && fillRes.success && fillRes.needs_prom_list_exit && tab && tab.id) {
    try {
      await chrome.scripting
        .executeScript({
          target: { tabId: tab.id },
          func: () => {
            const rx = /(зберегти,?\s*перейти\s+до\s+списку|сохранить,?\s*перейти\s+к\s+списку)/i;
            const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
            const hit = els.find((el) => {
              const r = el.getBoundingClientRect();
              if (r.width < 20 || r.height < 16) return false;
              const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
              return rx.test(t) && t.length <= 50;
            });
            if (!hit) return false;
            hit.scrollIntoView({ behavior: 'instant', block: 'center' });
            hit.click();
            return true;
          },
        })
        .catch(() => null);
      await waitForTabComplete(tab.id, 12000, false).catch(() => null);
      await sleep(500);
    } catch (_e) {}
  }

  // Step 4.5: If marketplace redirected to a post-save promo/upsell page (e.g. Shafa /promotion-packages or OLX /promotion /confirm),
  // click "Опубликовать без рекламы" / "Опублікувати без реклами" / "Не рекламувати" on the NEW page!
  if (settings.save_mode !== 'fill_only_no_submit' && tab && tab.id) {
    try {
      await sleep(900);
      const afterTab = await waitForTabComplete(tab.id, 10000, false).catch(() => null);
      const afterUrl = (afterTab && afterTab.url) || '';
      if (/promotion-packages|promotion|promote|upsell|adding\/confirm/i.test(afterUrl) || marketplace === 'shafa' || marketplace === 'olx') {
        const promoRes = await chrome.scripting
          .executeScript({
            target: { tabId: tab.id },
            func: () => {
              const promoRx =
                /^(опублікувати|опубликовать|розмістити|разместить|продовжити|продолжить|зберегти|сохранить|перейти)\s+(без\s+реклам|без\s+просуван|без\s+продвижен|безкоштовн|бесплатн|до\s+оголош)/i;
              const shortRx = /^(без\s+реклам[иы]|без\s+просуван|не\s+рекламувати|не\s+рекламировать|пропустити|пропустить)$/i;
              const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
              const hit = els.find((el) => {
                const r = el.getBoundingClientRect();
                if (r.width < 20 || r.height < 16) return false;
                const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                return t && t.length <= 50 && (promoRx.test(t) || shortRx.test(t));
              });
              if (!hit) return false;
              hit.scrollIntoView({ behavior: 'instant', block: 'center' });
              hit.click();
              return true;
            },
          })
          .catch(() => null);
        if (promoRes && promoRes[0] && promoRes[0].result) {
          fillRes.success = true;
          if (Array.isArray(fillRes.filled_fields) && !fillRes.filled_fields.includes('published_without_ads')) {
            fillRes.filled_fields.push('published_without_ads');
          }
          await sleep(1100);
        }
      }
    } catch (_e) {}
  }

  fillRes.duration_sec = Math.round(((Date.now() - started) / 1000) * 100) / 100;
  fillRes.marketplace = marketplace;
  if (fillRes.success && !fillRes.skipped_duplicate && existingCatalogCache.has(originKey)) {
    const entry = existingCatalogCache.get(originKey);
    if (entry && Array.isArray(entry.items)) {
      entry.items.push({ title: card.title_uk || card.raw_title || '', sku: card.sku || '' });
      entry.ts = Date.now();
      chrome.storage.local.set({ [`catalog_cache_${originKey}`]: entry }).catch(() => {});
    }
  }
  return fillRes;
}

// Message listener (from site_bridge.js, popup.js, AND injected autofill_engine.js)
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === 'SYNC_RUNNER') {
    (async () => {
      if (!msg.runnerToken || typeof msg.runnerToken !== 'string') {
        sendResponse({ connected: wsConnected, error: 'Missing runnerToken' });
        return;
      }
      const hwid = await getOrCreateHwid();
      const nextUrl = String(msg.serverHttpUrl || 'https://cartoapp.onrender.com').replace(/\/+$/, '');
      const changed =
        !activeConfig ||
        activeConfig.runnerToken !== msg.runnerToken ||
        activeConfig.serverHttpUrl !== nextUrl;
      activeConfig = {
        serverHttpUrl: nextUrl,
        runnerToken: String(msg.runnerToken),
        displayName: String(msg.displayName || ''),
        hwid,
      };
      if (changed) {
        await chrome.storage.local.set({
          serverHttpUrl: activeConfig.serverHttpUrl,
          runnerToken: activeConfig.runnerToken,
          displayName: activeConfig.displayName,
        });
      }
      if ((changed && activeJobInFlight === 0) || !wsConnected) {
        await connectWebSocket(changed && activeJobInFlight === 0);
      }
      sendResponse({
        connected: wsConnected,
        connecting: Boolean(ws && ws.readyState === WebSocket.CONNECTING),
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
        connecting: Boolean(ws && ws.readyState === WebSocket.CONNECTING),
        serverHttpUrl: (activeConfig && activeConfig.serverHttpUrl) || '',
        displayName: (activeConfig && activeConfig.displayName) || '',
        browserInfo: BROWSER_INFO_LABEL,
        lastError,
        lastJobSummary,
      });
    })();
    return true;
  }

  if (msg.type === 'MANUAL_CONTINUE') {
    (async () => {
      if (workingTabId === null) {
        sendResponse({ ok: false });
        return;
      }
      try {
        await chrome.scripting.executeScript({
          target: { tabId: workingTabId },
          func: () => {
            window.__cartoAppManualContinue = true;
          },
        });
        sendResponse({ ok: true });
      } catch (_e) {
        sendResponse({ ok: false });
      }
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

  // 👁 Vision v3.9: capture the visible area of the SENDER tab (JPEG) for the "eyes" layer
  if (msg.type === 'VISION_CAPTURE') {
    (async () => {
      try {
        const tab = _sender && _sender.tab;
        if (!tab || !tab.id) throw new Error('Невідома вкладка для скріншоту.');
        try {
          if (tab.windowId) {
            await chrome.windows.update(tab.windowId, { focused: true });
          }
          if (!tab.active) {
            await chrome.tabs.update(tab.id, { active: true });
            await sleep(350);
          }
        } catch (_e) {}
        const wait = 650 - (Date.now() - lastVisionCaptureTs);
        if (wait > 0) await sleep(wait); // Chrome limit: max 2 captures / sec
        lastVisionCaptureTs = Date.now();
        let dataUrl = '';
        for (let attempt = 0; attempt < 2; attempt++) {
          try {
            dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, {
              format: 'jpeg',
              quality: Math.max(35, Math.min(85, Number(msg.quality) || 62)),
            });
            if (dataUrl) break;
          } catch (capErr) {
            if (attempt === 1) throw capErr;
            await sleep(600);
          }
        }
        sendResponse({ ok: true, screenshot_b64: String(dataUrl || '').split(',')[1] || '' });
      } catch (err) {
        sendResponse({ ok: false, error: String(err && err.message ? err.message : err) });
      }
    })();
    return true;
  }

  // 👁 Vision v3.9: send screenshot + Set-of-Mark elements to CartoApp server -> Gemini Flash
  if (msg.type === 'VISION_ASK') {
    (async () => {
      const resp = await postRunnerApi(
        '/api/runner/vision',
        {
          task: String(msg.task || 'characteristics'),
          screenshot_b64: String(msg.screenshot_b64 || ''),
          elements: Array.isArray(msg.elements) ? msg.elements : [],
          card: msg.card || {},
          marketplace: String(msg.marketplace || 'universal'),
          goal: String(msg.goal || ''),
          history: Array.isArray(msg.history) ? msg.history.map(String) : [],
          viewport: msg.viewport || {},
        },
        30000
      );
      sendResponse(resp);
    })();
    return true;
  }

  // Self-compiling DOM Playbook: persist learned control structure (selector + role + type) to Neon DB
  if (msg.type === 'SAVE_VISION_SCRIPT') {
    (async () => {
      try {
        const resp = await postRunnerApi(
          '/api/runner/agent-learn',
          {
            domain: String(msg.domain || ''),
            marketplace: String(msg.marketplace || 'universal'),
            lessons: Array.isArray(msg.lessons) ? msg.lessons : [],
          },
          8000
        );
        sendResponse(resp);
      } catch (err) {
        sendResponse({ ok: false, error: String(err && err.message ? err.message : err) });
      }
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
        65000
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

  // AI Agent v6.0: Strictly Isolated Self-Learning Memory Fetch (`chat_agent_lessons`)
  if (msg.type === 'GET_CHAT_AGENT_MEMORY') {
    (async () => {
      try {
        const domain = encodeURIComponent(String(msg.domain || ''));
        const marketplace = encodeURIComponent(String(msg.marketplace || 'universal'));
        const resp = await getRunnerApi(
          `/api/runner/chat-agent-memory?domain=${domain}&marketplace=${marketplace}`,
          8000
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

  // AI Agent v6.0: Strictly Isolated Self-Learning Save (`chat_agent_lessons`)
  if (msg.type === 'SAVE_CHAT_AGENT_LESSON') {
    (async () => {
      try {
        const resp = await postRunnerApi(
          '/api/runner/chat-agent-learn',
          {
            domain: String(msg.domain || ''),
            marketplace: String(msg.marketplace || 'universal'),
            lessons: Array.isArray(msg.lessons) ? msg.lessons : [],
            lesson_outcomes: Array.isArray(msg.lesson_outcomes) ? msg.lesson_outcomes : [],
          },
          8000
        );
        sendResponse(resp);
      } catch (err) {
        sendResponse({ ok: false, error: String(err && err.message ? err.message : err) });
      }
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

  if (msg.type === 'UPLOAD_PHOTOS_MAIN_WORLD') {
    (async () => {
      try {
        const targetTabId = (_sender && _sender.tab && _sender.tab.id) || workingTabId;
        if (!targetTabId) {
          sendResponse({ ok: false, error: 'No target tab' });
          return;
        }
        const photosArr = Array.isArray(msg.photos) ? msg.photos : [];
        const res = await chrome.scripting.executeScript({
          target: { tabId: targetTabId },
          world: 'MAIN',
          func: (photosList) => {
            try {
              const files = [];
              for (const p of photosList || []) {
                const bin = atob(p.b64 || '');
                const bytes = new Uint8Array(bin.length);
                for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
                files.push(new File([bytes], p.name || 'photo.jpg', { type: p.mime || 'image/jpeg' }));
              }
              if (!files.length) return { ok: false, count: 0 };

              // Locate the image/photo block FIRST (never touch chat or CKEditor file inputs!)
              let scopeRoot = null;
              const headings = Array.from(document.querySelectorAll('h1, h2, h3, h4, label, span, div, p'));
              for (const el of headings) {
                if (el.children.length > 3) continue;
                const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
                if (!t || t.length > 70) continue;
                if (/^(зображення|фотографії|фото\s+товару|фото|изображения|фотографии)(\s*\(\d|\s*$)/i.test(t)) {
                  let anc = el.parentElement;
                  for (let d = 0; d < 6 && anc && anc !== document.body; d++) {
                    if (
                      anc.querySelector('input[type="file"]') ||
                      /завантажте\s+файл|перетягніть\s+фото|додати\s+фото|загрузите\s+файл/i.test(anc.textContent || '')
                    ) {
                      scopeRoot = anc;
                      break;
                    }
                    anc = anc.parentElement;
                  }
                  if (scopeRoot) break;
                }
              }

              const isBadInput = (inp) => {
                if (!inp || inp.disabled) return true;
                const accept = (inp.getAttribute('accept') || '').toLowerCase();
                if (accept && !accept.includes('image') && !accept.includes('*') && /\.(csv|xls|xml|pdf|zip|doc|txt)/i.test(accept)) return true;
                if (inp.closest('.cke, .ck-editor, .tox-tinymce, .ql-container, [class*="chat" i], [id*="chat" i]')) return true;
                return false;
              };

              let fileInputs = scopeRoot
                ? Array.from(scopeRoot.querySelectorAll('input[type="file"]')).filter((i) => !isBadInput(i))
                : [];
              if (!fileInputs.length) {
                fileInputs = Array.from(document.querySelectorAll('input[type="file"]')).filter((i) => !isBadInput(i));
              }

              // Method 1: Set files natively (no double-firing React onChange on top of native change!)
              if (fileInputs.length > 0) {
                const targetInput = fileInputs.find((i) => i.multiple) || fileInputs[0];
                const dt = new DataTransfer();
                for (const f of files) dt.items.add(f);
                try {
                  targetInput.files = dt.files;
                } catch (_e) {
                  try {
                    Object.defineProperty(targetInput, 'files', { value: dt.files, configurable: true });
                  } catch (_e2) {}
                }
                targetInput.dispatchEvent(new Event('input', { bubbles: true }));
                targetInput.dispatchEvent(new Event('change', { bubbles: true }));
                return { ok: true, method: 'main_input', count: files.length };
              }

              // Method 2: MAIN-world drop onto innermost dropzone
              const zoneRoot = scopeRoot || document;
              const dropCandidates = Array.from(zoneRoot.querySelectorAll('div, section, label')).filter((el) => {
                const r = el.getBoundingClientRect();
                if (r.width < 80 || r.height < 60) return false;
                return /завантажте\s+файл|перетягніть\s+фото|загрузите\s+файл|додайте\s+скопійоване/i.test(el.textContent || '');
              });
              dropCandidates.sort((a, b) => {
                const ra = a.getBoundingClientRect();
                const rb = b.getBoundingClientRect();
                return ra.width * ra.height - rb.width * rb.height;
              });
              const dropZone = dropCandidates[0] || null;
              if (dropZone) {
                const dt = new DataTransfer();
                for (const f of files) dt.items.add(f);
                dropZone.dispatchEvent(new DragEvent('dragenter', { bubbles: true, cancelable: true, dataTransfer: dt }));
                dropZone.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt }));
                dropZone.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
                return { ok: true, method: 'main_drop', count: files.length };
              }
              return { ok: false, count: 0 };
            } catch (err) {
              return { ok: false, error: String(err && err.message ? err.message : err) };
            }
          },
          args: [photosArr],
        });
        sendResponse((res && res[0] && res[0].result) || { ok: false });
      } catch (err) {
        sendResponse({ ok: false, error: String(err && err.message ? err.message : err) });
      }
    })();
    return true;
  }

  return false;
});

// Smart Eco-Keepalive: ONLY wake/reconnect if a CartoApp tab is open, a job is running,
// or within the 5-minute batch grace window between sequential cards!
// When all CartoApp tabs are closed and idle, disconnect so Render Free sleeps and saves 750h/mo!
async function syncEcoConnectionState() {
  if (isWithinBatchGraceWindow()) return;
  const tabOpen = await hasOpenCartoAppTab();
  if (tabOpen) {
    if (!wsConnected) connectWebSocket(false);
  } else {
    ecoSleeping = true;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (ws || wsConnected) {
      cleanupSocket();
    } else {
      updateBadge();
    }
  }
}

chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === 'complete') {
    const u = String((tab && tab.url) || changeInfo.url || '');
    if (isCartoAppHostUrl(u) || (activeConfig && activeConfig.serverHttpUrl && sameOrigin(u, activeConfig.serverHttpUrl))) {
      connectWebSocket(false);
    } else {
      syncEcoConnectionState();
    }
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  if (tabId === workingTabId) workingTabId = null;
  syncEcoConnectionState();
});

chrome.alarms.create('cartoapp_keepalive', { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'cartoapp_keepalive') {
    syncEcoConnectionState();
  }
});

chrome.runtime.onInstalled.addListener(() => {
  syncEcoConnectionState();
});
chrome.runtime.onStartup.addListener(() => {
  syncEcoConnectionState();
});

loadSavedConfig().then(() => syncEcoConnectionState());
