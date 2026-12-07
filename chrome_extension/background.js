/**
 * CartoApp Chrome Extension — Manifest V3 Background Service Worker.
 * Connects directly to CartoApp WebSocket (/ws/runner) and executes live
 * product card autofill right inside the user's own Chrome tabs (with their
 * existing marketplace logins & cookies — zero .bat, zero Python, zero CDP).
 */

const MARKETPLACE_DEFAULT_URLS = {
  zakupka: 'https://zakupka.com/cabinet/tovary-foto/',
  prom: 'https://my.prom.ua/cms/product/create',
  bigl: 'https://my.prom.ua/cms/product/create',
  rozetka: 'https://seller.rozetka.com.ua/main/goods/add',
  olx: 'https://www.olx.ua/d/uk/adding/',
  horoshop: 'https://admin.horoshop.ua/',
};

let ws = null;
let wsConnected = false;
let heartbeatTimer = null;
let reconnectTimer = null;
let activeConfig = null; // { serverHttpUrl, runnerToken, displayName, hwid }
let workingTabId = null;
let lastError = '';

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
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
      serverHttpUrl: data.serverHttpUrl,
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
    if (mtype === 'launch_chrome') {
      const jobId = msg.job_id;
      const startUrl = String(msg.start_url || 'https://zakupka.com/cabinet/tovary-foto/');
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
        };
      }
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
    browser_info: 'Chrome-розширення CartoApp (Ваш Chrome)',
  });
}

async function waitForTabComplete(tabId, timeoutMs = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const tab = await chrome.tabs.get(tabId);
      if (tab && tab.status === 'complete' && tab.url && !tab.url.startsWith('about:')) {
        await sleep(600);
        return tab;
      }
    } catch (_e) {
      throw new Error('Вкладку було закрито під час завантаження.');
    }
    await sleep(300);
  }
  return await chrome.tabs.get(tabId);
}

async function ensureSellerTab(targetUrl) {
  let tab = null;
  if (workingTabId !== null) {
    try {
      tab = await chrome.tabs.get(workingTabId);
    } catch (_e) {
      workingTabId = null;
      tab = null;
    }
  }

  if (tab) {
    await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
    const updateOpts = { active: true };
    if (targetUrl && (!tab.url || !tab.url.toLowerCase().includes(targetUrl.toLowerCase().replace(/\/+$/, '')))) {
      updateOpts.url = targetUrl;
    }
    tab = await chrome.tabs.update(tab.id, updateOpts);
  } else {
    tab = await chrome.tabs.create({ url: targetUrl, active: true });
    workingTabId = tab.id;
    await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
  }

  return await waitForTabComplete(tab.id);
}

async function handleLaunchTab(startUrl) {
  try {
    const tab = await ensureSellerTab(startUrl);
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
  const limit = Math.max(1, Math.min(8, Number(maxPhotos) || 4));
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
      if (!blob || blob.size < 500 || blob.size > 12 * 1024 * 1024) continue;
      const mime = blob.type && blob.type.startsWith('image/') ? blob.type : 'image/jpeg';
      const buf = await blob.arrayBuffer();
      out.push({
        name: `photo_${out.length + 1}.${mime.includes('png') ? 'png' : 'jpg'}`,
        mime,
        b64: arrayBufferToBase64(buf),
      });
    } catch (_e) {
      // Try next image source
    }
  }
  return out;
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

async function handleAutofillJob(job) {
  const started = Date.now();
  const card = job.card || {};
  const settings = job.settings || {};
  const marketplace = String(job.marketplace || 'universal').toLowerCase();
  const targetUrl =
    String(settings.target_admin_url || '').trim() ||
    MARKETPLACE_DEFAULT_URLS[marketplace] ||
    'https://zakupka.com/cabinet/tovary-foto/';

  let tab = await ensureSellerTab(targetUrl);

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
      break;
    }

    // Step 2: If landed on product list (e.g. /cabinet/tovary-foto/), navigate to "Add product" form!
    if (prep && prep.add_button_href) {
      await chrome.tabs.update(tab.id, { url: prep.add_button_href, active: true });
      tab = await waitForTabComplete(tab.id);
      break;
    }
    if (prep && prep.clicked_add_button) {
      // Wait for SPA modal OR page navigation up to 8s
      for (let mWait = 0; mWait < 12; mWait++) {
        await sleep(700);
        tab = await waitForTabComplete(tab.id, 10000);
        const check = await runEngineInTab(tab.id, { phase: 'inspect', card, settings, marketplace });
        if (check && check.form_ready) break;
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

  // Step 4: Execute live visual autofill inside the user's visible tab!
  const fillRes = await runEngineInTab(tab.id, {
    phase: 'fill',
    card,
    settings,
    marketplace,
    photos: photosB64,
  });

  fillRes.duration_sec = Math.round(((Date.now() - started) / 1000) * 100) / 100;
  fillRes.marketplace = marketplace;
  return fillRes;
}

// Message listener (from site_bridge.js & popup.js)
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === 'SYNC_RUNNER') {
    (async () => {
      const hwid = await getOrCreateHwid();
      const changed =
        !activeConfig ||
        activeConfig.runnerToken !== msg.runnerToken ||
        activeConfig.serverHttpUrl !== msg.serverHttpUrl;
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
      if (changed || !wsConnected) {
        await connectWebSocket(changed);
      }
      sendResponse({
        connected: wsConnected,
        serverHttpUrl: activeConfig.serverHttpUrl,
        displayName: activeConfig.displayName,
        browserInfo: 'Chrome-розширення CartoApp (Ваш Chrome)',
        lastError,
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
        browserInfo: 'Chrome-розширення CartoApp (Ваш Chrome)',
        lastError,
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
