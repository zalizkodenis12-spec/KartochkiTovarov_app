/**
 * DWS Cards — REST API Client
 * Handles Bearer token authentication, HWID persistence, error formatting,
 * automatic 401/403 session revocation handling, and Blob file downloads.
 */
(function (window) {
  'use strict';

  const TOKEN_KEY = 'dws_cards_token';
  const HWID_KEY = 'dws_cards_hwid';

  let unauthorizedHandler = null;

  function getToken() {
    try {
      return localStorage.getItem(TOKEN_KEY) || '';
    } catch (_) {
      return '';
    }
  }

  function setToken(token) {
    try {
      if (token) {
        localStorage.setItem(TOKEN_KEY, token);
      } else {
        localStorage.removeItem(TOKEN_KEY);
      }
    } catch (_) {}
  }

  function getDeviceHwid() {
    try {
      let existing = localStorage.getItem(HWID_KEY);
      if (existing && existing.length >= 8) {
        return existing;
      }
      const randBytes = new Uint8Array(6);
      if (window.crypto && window.crypto.getRandomValues) {
        window.crypto.getRandomValues(randBytes);
      } else {
        for (let i = 0; i < randBytes.length; i++) {
          randBytes[i] = Math.floor(Math.random() * 256);
        }
      }
      const hex = Array.from(randBytes, (b) => b.toString(16).padStart(2, '0'))
        .join('')
        .toUpperCase();
      existing = `WEB-${hex.slice(0, 4)}-${hex.slice(4, 8)}-${hex.slice(8, 12)}`;
      localStorage.setItem(HWID_KEY, existing);
      return existing;
    } catch (_) {
      return 'WEB-LOCAL-CLIENT';
    }
  }

  function extractErrorMessage(data, status) {
    if (!data) {
      return `Помилка запиту (${status})`;
    }
    if (typeof data === 'string') {
      return data;
    }
    if (typeof data.detail === 'string') {
      return data.detail;
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail
        .map((item) => item.msg || JSON.stringify(item))
        .join('; ');
    }
    if (typeof data.message === 'string' && data.message) {
      return data.message;
    }
    if (typeof data.error === 'string' && data.error) {
      return data.error;
    }
    return `Помилка сервера (${status})`;
  }

  async function request(path, options = {}) {
    const token = getToken();
    const headers = Object.assign({}, options.headers || {});

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    let body = options.body;
    const isFormData = typeof FormData !== 'undefined' && body instanceof FormData;

    if (body !== undefined && body !== null && !isFormData && typeof body !== 'string') {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }

    const res = await fetch(path, {
      method: options.method || 'GET',
      headers,
      body,
    });

    const contentType = res.headers.get('content-type') || '';
    let payload = null;
    if (contentType.includes('application/json')) {
      try {
        payload = await res.json();
      } catch (_) {
        payload = null;
      }
    } else {
      try {
        const txt = await res.text();
        payload = txt ? { detail: txt } : null;
      } catch (_) {
        payload = null;
      }
    }

    if (!res.ok) {
      const msg = extractErrorMessage(payload, res.status);
      if ((res.status === 401 || res.status === 403) && !options.skipAuthRedirect) {
        if (typeof unauthorizedHandler === 'function') {
          unauthorizedHandler(msg);
        }
      }
      const err = new Error(msg);
      err.status = res.status;
      err.payload = payload;
      throw err;
    }

    return payload || {};
  }

  function parseDispositionFilename(disposition, fallbackName) {
    if (!disposition) return fallbackName;
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match && utf8Match[1]) {
      try {
        return decodeURIComponent(utf8Match[1].trim());
      } catch (_) {}
    }
    const asciiMatch = disposition.match(/filename="?([^";]+)"?/i);
    if (asciiMatch && asciiMatch[1]) {
      return asciiMatch[1].trim();
    }
    return fallbackName;
  }

  async function downloadWithAuth(path, fallbackFilename) {
    const token = getToken();
    const sep = path.includes('?') ? '&' : '?';
    const urlWithToken = token ? `${path}${sep}token=${encodeURIComponent(token)}` : path;
    const headers = {};
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const res = await fetch(urlWithToken, { method: 'GET', headers });
    if (!res.ok) {
      let errMsg = `Не вдалося завантажити файл (${res.status})`;
      try {
        const errJson = await res.json();
        errMsg = extractErrorMessage(errJson, res.status);
      } catch (_) {}
      if (res.status === 401 || res.status === 403) {
        if (typeof unauthorizedHandler === 'function') {
          unauthorizedHandler(errMsg);
        }
      }
      throw new Error(errMsg);
    }

    const blob = await res.blob();
    const filename = parseDispositionFilename(
      res.headers.get('content-disposition'),
      fallbackFilename
    );
    const blobUrl = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = blobUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    return filename;
  }

  const DwsApi = {
    getToken,
    setToken,
    getDeviceHwid,
    onUnauthorized(fn) {
      unauthorizedHandler = fn;
    },

    // Auth
    login(code, hwid) {
      return request('/api/auth/login', {
        method: 'POST',
        body: { code: String(code || '').trim(), hwid: hwid || getDeviceHwid() },
        skipAuthRedirect: true,
      });
    },
    me() {
      return request('/api/auth/me', { skipAuthRedirect: true });
    },

    // Ingestion
    parseText(text) {
      return request('/api/ingest/parse-text', {
        method: 'POST',
        body: { text: String(text || '') },
      });
    },
    uploadFile(file) {
      const fd = new FormData();
      fd.append('file', file);
      return request('/api/ingest/upload', {
        method: 'POST',
        body: fd,
      });
    },
    crawlSite({ site_url, mode = 'all', filter_list = '', max_items = 100 }) {
      return request('/api/ingest/crawl-site', {
        method: 'POST',
        body: {
          site_url: String(site_url || '').trim(),
          mode,
          filter_list: String(filter_list || ''),
          max_items: Number(max_items || 100),
        },
      });
    },
    async parseUrls(urlsArray) {
      const cleanUrls = (urlsArray || [])
        .map((u) => String(u || '').trim())
        .filter(Boolean);
      try {
        return await request('/api/ingest/urls', {
          method: 'POST',
          body: { urls: cleanUrls },
        });
      } catch (err) {
        if (err && (err.status === 404 || err.status === 405)) {
          return request('/api/ingest/parse-text', {
            method: 'POST',
            body: { text: cleanUrls.join('\n') },
          });
        }
        throw err;
      }
    },

    // Batches & Queue
    createBatch(payload) {
      return request('/api/batches', {
        method: 'POST',
        body: payload,
      });
    },
    listBatches() {
      return request('/api/batches');
    },
    getBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}`);
    },
    getBatchLogs(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/logs`);
    },
    startBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/start`, { method: 'POST', body: {} });
    },
    stepBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/step`, { method: 'POST', body: {} });
    },
    pauseBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/pause`, { method: 'POST', body: {} });
    },
    stopBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/stop`, { method: 'POST', body: {} });
    },
    continueBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/continue`, { method: 'POST', body: {} });
    },
    retryFailedBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/retry-failed`, { method: 'POST', body: {} });
    },
    markBatchPaid(batchId, isPaid) {
      return request(`/api/batches/${encodeURIComponent(batchId)}/paid`, {
        method: 'POST',
        body: { is_paid: Boolean(isPaid) },
      });
    },
    deleteBatch(batchId) {
      return request(`/api/batches/${encodeURIComponent(batchId)}`, { method: 'DELETE' });
    },
    downloadBatchExport(batchId, marketplace) {
      const fallback = `dws_batch_${batchId}_${marketplace || 'export'}.xlsx`;
      return downloadWithAuth(`/api/batches/${encodeURIComponent(batchId)}/export`, fallback);
    },

    // Media preview URL
    mediaFileUrl(filePath) {
      const tok = getToken();
      return `/api/media/file?path=${encodeURIComponent(filePath || '')}&token=${encodeURIComponent(tok)}`;
    },

    // Browser CDP & Sandbox & Windows Connector
    getBrowserStatus() {
      return request('/api/browser/status');
    },
    launchChrome(startUrl) {
      return request('/api/browser/launch-chrome', {
        method: 'POST',
        body: { start_url: String(startUrl || '').trim() },
      });
    },
    testSandbox(marketplace) {
      return request('/api/browser/test-sandbox', {
        method: 'POST',
        body: { marketplace: String(marketplace || 'prom') },
      });
    },
    getConnectedRunners() {
      return request('/api/runner/connected');
    },
    downloadRunnerZip() {
      return downloadWithAuth('/api/runner/download-zip', 'DWS_Cards_Runner_Win.zip');
    },
    downloadChromeExtensionZip() {
      return downloadWithAuth('/api/runner/download-extension', 'CartoApp_Chrome_Extension.zip');
    },

    // Finance
    getFinanceSummary() {
      return request('/api/finance/summary');
    },

    // Admin Vault (Owner Only)
    listLicenses() {
      return request('/api/admin/licenses');
    },
    createLicense(payload) {
      return request('/api/admin/licenses', {
        method: 'POST',
        body: payload,
      });
    },
    toggleLicense(id, isActive) {
      return request(`/api/admin/licenses/${encodeURIComponent(id)}/toggle`, {
        method: 'POST',
        body: { is_active: Boolean(isActive) },
      });
    },
    resetLicenseHwid(id) {
      return request(`/api/admin/licenses/${encodeURIComponent(id)}/reset-hwid`, {
        method: 'POST',
        body: {},
      });
    },
    updateLicenseCommission(id, commissionPercent) {
      return request(`/api/admin/licenses/${encodeURIComponent(id)}/commission`, {
        method: 'POST',
        body: { commission_percent: Number(commissionPercent) },
      });
    },
    deleteLicense(id) {
      return request(`/api/admin/licenses/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      });
    },

    listApiKeys() {
      return request('/api/admin/api-keys');
    },
    addApiKey(payload) {
      return request('/api/admin/api-keys', {
        method: 'POST',
        body: payload,
      });
    },
    toggleApiKey(id, isActive) {
      return request(`/api/admin/api-keys/${encodeURIComponent(id)}/toggle`, {
        method: 'POST',
        body: { is_active: Boolean(isActive) },
      });
    },
    deleteApiKey(id) {
      return request(`/api/admin/api-keys/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      });
    },

    updateMasterCode(currentCode, newCode) {
      return request('/api/admin/master-code', {
        method: 'POST',
        body: {
          current_code: String(currentCode || ''),
          new_code: String(newCode || ''),
        },
      });
    },

    // AI Agent Chat (Gemini-like + Multi-Session)
    listAgentChatSessions() {
      return request('/api/agent/chat/sessions');
    },
    createAgentChatSession(title = 'Новий чат') {
      return request('/api/agent/chat/sessions', {
        method: 'POST',
        body: { title: String(title || 'Новий чат') },
      });
    },
    deleteAgentChatSession(sessionId) {
      return request(`/api/agent/chat/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
    },
    getAgentChatHistory(sessionId = null) {
      const qs = sessionId !== null && sessionId !== undefined ? `?session_id=${encodeURIComponent(sessionId)}` : '';
      return request(`/api/agent/chat/history${qs}`);
    },
    clearAgentChatHistory() {
      return request('/api/agent/chat/history', { method: 'DELETE' });
    },
    sendAgentChatFeedback(messageId, feedback) {
      return request('/api/agent/chat/feedback', {
        method: 'POST',
        body: { message_id: Number(messageId), feedback: String(feedback || '') },
      });
    },
    async parseAgentChatFile(file) {
      const fd = new FormData();
      fd.append('file', file);
      return request('/api/agent/chat/parse-file', { method: 'POST', body: fd });
    },
    stopAgentChat() {
      return request('/api/agent/chat/stop', { method: 'POST', body: {} });
    },
    async streamAgentChat(message, attachments, onEvent, sessionId = 0, signal = undefined) {
      const tok = getToken();
      const ctrl = new AbortController();
      const onOuterAbort = () => ctrl.abort();
      if (signal) {
        if (signal.aborted) ctrl.abort();
        else signal.addEventListener('abort', onOuterAbort, { once: true });
      }
      let idleTimer = null;
      const resetIdle = () => {
        if (idleTimer) clearTimeout(idleTimer);
        idleTimer = setTimeout(() => {
          try { ctrl.abort(); } catch (_e) {}
        }, 240000);
      };
      resetIdle();
      let reader = null;
      try {
        const resp = await fetch('/api/agent/chat/stream', {
          method: 'POST',
          signal: ctrl.signal,
          headers: {
            'Content-Type': 'application/json',
            ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
          },
          body: JSON.stringify({
            message: String(message || ''),
            session_id: Number(sessionId || 0),
            attachments: attachments || [],
          }),
        });
        if (!resp.ok) {
          let errMsg = `HTTP ${resp.status}`;
          try {
            const err = await resp.json();
            if (Array.isArray(err && err.detail)) {
              errMsg = err.detail.map((d) => (d && d.msg) || JSON.stringify(d)).join('; ');
            } else if (err && err.detail) {
              errMsg = String(err.detail);
            }
          } catch (_je) {}
          if ((resp.status === 401 || resp.status === 403) && typeof unauthorizedHandler === 'function') {
            unauthorizedHandler(errMsg);
          }
          throw new Error(errMsg);
        }
        if (!resp.body || typeof resp.body.getReader !== 'function') {
          throw new Error('Порожня відповідь потоку від сервера');
        }
        reader = resp.body.getReader();
        const dec = new TextDecoder('utf-8');
        let buf = '';
        const emitChunk = (chunk) => {
          const dataLines = chunk
            .split(/\r?\n/)
            .filter((l) => /^data:/i.test(l))
            .map((l) => l.replace(/^data:\s?/i, ''));
          if (!dataLines.length) return;
          const payloadStr = dataLines.join('\n').trim();
          if (!payloadStr) return;
          try {
            const ev = JSON.parse(payloadStr);
            onEvent(ev);
          } catch (_e) {}
        };
        while (true) {
          const { value, done } = await reader.read();
          resetIdle();
          if (done) {
            buf += dec.decode();
            if (buf.trim()) emitChunk(buf);
            break;
          }
          buf += dec.decode(value, { stream: true });
          const parts = buf.split(/\r?\n\r?\n/);
          buf = parts.pop() || '';
          for (const chunk of parts) emitChunk(chunk);
        }
      } finally {
        if (idleTimer) clearTimeout(idleTimer);
        if (signal) signal.removeEventListener('abort', onOuterAbort);
        if (reader) {
          try { await reader.cancel(); } catch (_ce) {}
        }
      }
    },
  };

  window.DwsApi = DwsApi;
})(window);
