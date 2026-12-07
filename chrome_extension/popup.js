(function () {
  const statusPill = document.getElementById('statusPill');
  const serverText = document.getElementById('serverText');
  const hintText = document.getElementById('hintText');

  function render(st) {
    if (st && st.connected) {
      statusPill.className = 'pill pill--ok';
      statusPill.textContent = 'Підключено';
      serverText.textContent = (st.serverHttpUrl || 'cartoapp.onrender.com').replace(/^https?:\/\//, '');
      hintText.textContent = 'Готово! Тисніть «СТАРТ» на сайті — вкладка відкриється прямо тут.';
    } else {
      statusPill.className = 'pill pill--wait';
      statusPill.textContent = 'Очікує сайт';
      serverText.textContent = st && st.serverHttpUrl ? st.serverHttpUrl.replace(/^https?:\/\//, '') : 'Не привʼязано';
      hintText.textContent = (st && st.lastError) || 'Відкрийте cartoapp.onrender.com і увійдіть — синхронізується саме.';
    }
  }

  function refresh() {
    chrome.runtime.sendMessage({ type: 'GET_STATUS' }, (resp) => {
      if (chrome.runtime.lastError) return;
      render(resp);
    });
  }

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
