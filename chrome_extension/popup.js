(function () {
  const statusPill = document.getElementById('statusPill');
  const serverText = document.getElementById('serverText');
  const lastJobText = document.getElementById('lastJobText');
  const hintText = document.getElementById('hintText');
  const versionBadge = document.getElementById('versionBadge');

  try {
    const manifest = chrome.runtime.getManifest();
    if (manifest && manifest.version && versionBadge) {
      const parts = String(manifest.version).split('.');
      versionBadge.textContent = 'v' + (parts.length >= 2 ? parts[0] + '.' + parts[1] : manifest.version) + ' AI';
    }
  } catch (_e) {
    if (versionBadge) versionBadge.textContent = 'v3.0 AI';
  }

  function render(st) {
    if (st && st.connected) {
      statusPill.className = 'pill pill--ok';
      statusPill.textContent = 'Підключено';
      serverText.textContent = (st.serverHttpUrl || 'cartoapp.onrender.com').replace(/^https?:\/\//, '');
      hintText.textContent = 'Готово! Тисніть «СТАРТ» на сайті — кожна картка відкриється у чистій формі.';
    } else {
      statusPill.className = 'pill pill--wait';
      statusPill.textContent = 'Очікує сайт';
      serverText.textContent = st && st.serverHttpUrl ? st.serverHttpUrl.replace(/^https?:\/\//, '') : 'Не привʼязано';
      hintText.textContent = (st && st.lastError) || 'Відкрийте cartoapp.onrender.com і увійдіть — синхронізується саме.';
    }
    if (lastJobText) {
      lastJobText.textContent = (st && st.lastJobSummary) || 'Очікування';
    }
  }

  function refresh() {
    chrome.runtime.sendMessage({ type: 'GET_STATUS' }, (resp) => {
      if (chrome.runtime.lastError) return;
      render(resp);
    });
  }

  document.getElementById('manualContinueBtn').onclick = () => {
    chrome.runtime.sendMessage({ type: 'MANUAL_CONTINUE' }, (resp) => {
      if (lastJobText) {
        lastJobText.textContent = resp && resp.ok ? '▶ Продовжую збереження...' : 'Немає активного очікування';
      }
    });
  };

  document.getElementById('openSiteBtn').onclick = () => {
    chrome.tabs.create({ url: 'https://cartoapp.onrender.com', active: true });
  };

  document.getElementById('reconnectBtn').onclick = () => {
    statusPill.textContent = 'Підключення...';
    chrome.runtime.sendMessage({ type: 'RECONNECT' }, () => {
      setTimeout(refresh, 1200);
    });
  };

  refresh();
})();
