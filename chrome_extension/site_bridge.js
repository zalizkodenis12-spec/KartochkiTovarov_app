/**
 * CartoApp Site Bridge — Runs on https://cartoapp.onrender.com (and localhost).
 * Zero-config auto-pairing: syncs the logged-in user's runner token straight
 * to background.js and notifies the CartoApp UI that the extension is live.
 */
(function () {
  'use strict';

  if (window.__cartoAppSiteBridgeLoaded) return;
  window.__cartoAppSiteBridgeLoaded = true;

  function announceToPage(status) {
    window.postMessage(
      {
        source: 'CARTOAPP_EXT',
        type: 'EXT_STATUS',
        installed: status ? status.installed !== false : true,
        connected: Boolean(status && status.connected),
        connecting: Boolean(status && status.connecting),
        serverUrl: (status && status.serverHttpUrl) || '',
        browserInfo: (status && status.browserInfo) || 'Chrome-розширення CartoApp',
      },
      window.location.origin
    );
  }

  let pingTimer = null;
  function pingExtensionStatus() {
    try {
      chrome.runtime.sendMessage({ type: 'GET_STATUS' }, (resp) => {
        if (chrome.runtime.lastError) return;
        announceToPage(resp || { connected: false });
      });
    } catch (_e) {
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      announceToPage({ installed: false, connected: false });
    }
  }

  window.addEventListener('message', (event) => {
    if (event.source !== window) return;
    const data = event.data;
    if (!data || data.source !== 'CARTOAPP_WEB') return;

    if (data.type === 'SYNC_RUNNER' && data.runnerToken) {
      try {
        chrome.runtime.sendMessage(
          {
            type: 'SYNC_RUNNER',
            serverHttpUrl: data.serverHttpUrl || window.location.origin,
            runnerToken: String(data.runnerToken),
            displayName: String(data.displayName || ''),
          },
          (resp) => {
            if (chrome.runtime.lastError) return;
            // Only announce if connected (avoids infinite SYNC_RUNNER <-> EXT_STATUS loop while WS is connecting!)
            if (resp && resp.connected) announceToPage(resp);
          }
        );
      } catch (_e) {}
    } else if (data.type === 'PING_EXT') {
      pingExtensionStatus();
    }
  });

  // Notify immediately on load and keep MV3 service worker warm while CartoApp tab is open
  pingExtensionStatus();
  pingTimer = setInterval(pingExtensionStatus, 10000);
})();
