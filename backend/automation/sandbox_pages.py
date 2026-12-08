"""
DWS Cards — Interactive Ukrainian Marketplace Seller Sandboxes ("Тестовий Полігон").
Provides rich, realistic seller cabinet HTML/JS pages for:
  - `prom`     (Prom.ua Кабінет компанії)
  - `rozetka`  (Rozetka Marketplaces Seller — dynamic AJAX category specs + mandatory Гарантія validation!)
  - `olx`      (OLX Бізнес — plain-text textarea + condition/brand parameters)
  - `horoshop` (Хорошоп CMS Адмін-панель — semantic product[...] / attr[...] inputs for UniversalSmartMapper)

Every sandbox renders `#save-success-banner` and a complete JSON dump in `#submitted-payload`
on save, enabling both live visual demos and 100% deterministic Playwright verification.
"""
from __future__ import annotations

_SHARED_CSS = """
<style>
  :root {
    --bg: #f4f6fb;
    --card: #ffffff;
    --border: #dce2ee;
    --text: #1a2234;
    --muted: #64748b;
    --danger-bg: #fef2f2;
    --danger-border: #ef4444;
    --danger-text: #b91c1c;
    --ok-bg: #ecfdf5;
    --ok-border: #10b981;
    --ok-text: #065f46;
  }
  * { box-sizing: border-box; font-family: 'Segoe UI', Inter, system-ui, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); padding: 20px; }
  .shell { max-width: 1080px; margin: 0 auto; }
  .topbar {
    display: flex; align-items: center; justify-content: space-between;
    padding: 14px 22px; border-radius: 12px; color: #fff; margin-bottom: 18px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.08);
  }
  .topbar h1 { margin: 0; font-size: 19px; font-weight: 700; }
  .badge {
    background: rgba(255,255,255,0.2); padding: 4px 10px;
    border-radius: 999px; font-size: 12px; font-weight: 600;
  }
  .grid { display: grid; grid-template-columns: 2fr 1fr; gap: 18px; }
  .panel {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px 20px; margin-bottom: 16px;
  }
  .panel h2 { margin: 0 0 14px; font-size: 15px; color: #0f172a; border-bottom: 1px solid #eef2f7; padding-bottom: 8px; }
  .field { margin-bottom: 13px; }
  .field label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 5px; color: #334155; }
  .field input[type="text"],
  .field input[type="number"],
  .field select,
  .field textarea {
    width: 100%; padding: 9px 11px; border: 1px solid #cbd5e1; border-radius: 8px;
    font-size: 14px; background: #fff; color: #0f172a;
  }
  .field input[aria-invalid="true"],
  .field select[aria-invalid="true"],
  .field textarea[aria-invalid="true"] {
    border-color: var(--danger-border); background: #fff8f8;
  }
  .rte-box {
    min-height: 135px; padding: 11px; border: 1px solid #cbd5e1; border-radius: 8px;
    background: #fff; font-size: 14px; line-height: 1.55; overflow-y: auto;
  }
  .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .actions { display: flex; gap: 12px; align-items: center; margin-top: 12px; }
  .btn {
    padding: 10px 18px; border-radius: 8px; border: none; cursor: pointer;
    font-weight: 600; font-size: 14px;
  }
  .btn-draft { background: #e2e8f0; color: #1e293b; }
  .btn-publish { color: #fff; }
  .btn-secondary { background: #f1f5f9; color: #334155; border: 1px dashed #94a3b8; padding: 7px 12px; font-size: 13px; cursor: pointer; border-radius: 7px; }
  .error-banner {
    display: none; background: var(--danger-bg); border: 1px solid var(--danger-border);
    color: var(--danger-text); padding: 12px 15px; border-radius: 9px; margin-bottom: 14px;
    font-size: 13.5px; font-weight: 600;
  }
  #save-success-banner {
    display: none; background: var(--ok-bg); border: 1px solid var(--ok-border);
    color: var(--ok-text); padding: 14px 16px; border-radius: 10px; margin-top: 14px;
  }
  #submitted-payload {
    background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px;
    font-family: Consolas, monospace; font-size: 12px; overflow-x: auto; margin-top: 8px;
  }
  .photo-list { font-size: 12px; color: var(--muted); margin-top: 6px; }
  .custom-spec-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; }
</style>
"""


def _rozetka_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>Rozetka Seller — Створення товару (Sandbox)</title>
  {_SHARED_CSS}
</head>
<body>
<div class="shell">
  <div class="topbar" style="background: linear-gradient(135deg, #00a046, #007a34);">
    <h1>Rozetka Marketplaces — Картка нового товару</h1>
    <span class="badge">SANDBOX · ROZETKA SELLER</span>
  </div>

  <div id="rz-error-box" class="error-banner rz-validation-error" role="alert"></div>

  <form id="rz-product-form" onsubmit="return false;">
    <div class="grid">
      <div>
        <div class="panel">
          <h2>1. Категорія та основні дані</h2>
          <div class="field">
            <label for="rz-category">Категорія Rozetka *</label>
            <select id="rz-category" name="category_id">
              <option value="">-- Оберіть категорію Rozetka --</option>
              <option value="audio_headphones">Навушники та гарнітури</option>
              <option value="powerbanks">Універсальні мобільні батареї (Powerbank)</option>
              <option value="chargers_cables">Зарядні пристрої та кабелі</option>
              <option value="home_appliances">Техніка для дому та кухні</option>
              <option value="general_goods">Товари загального призначення</option>
            </select>
          </div>
          <div class="field">
            <label for="rz-title-uk">Назва товару (укр) *</label>
            <input type="text" id="rz-title-uk" name="title_uk" required placeholder="Наприклад: Навушники Baseus Bowie E19 Чорні">
          </div>
          <div class="field">
            <label for="rz-title-ru">Назва товару (рос)</label>
            <input type="text" id="rz-title-ru" name="title_ru" placeholder="Название товара на русском">
          </div>
          <div class="row-2">
            <div class="field">
              <label for="rz-brand">Бренд / Виробник</label>
              <input type="text" id="rz-brand" name="brand" placeholder="Baseus">
            </div>
            <div class="field">
              <label for="rz-sku">Артикул (SKU)</label>
              <input type="text" id="rz-sku" name="article" placeholder="BS-E19-BLK">
            </div>
          </div>
        </div>

        <div class="panel">
          <h2>2. Опис товару (HTML-редактор Rozetka)</h2>
          <div class="field">
            <label>Опис українською</label>
            <div id="rz-description-editor" class="rte-box" contenteditable="true" role="textbox"></div>
          </div>
          <div class="field">
            <label for="rz-keywords">Пошукові слова</label>
            <input type="text" id="rz-keywords" name="keywords" placeholder="навушники, tws, bluetooth...">
          </div>
        </div>

        <div class="panel" data-section="specs">
          <h2>3. Характеристики категорії (динамічні параметри Rozetka)</h2>
          <div id="rz-dynamic-specs">
            <p style="color:#64748b;font-size:13px;margin:0;">Оберіть категорію вище для завантаження обов'язкових параметрів...</p>
          </div>
        </div>
      </div>

      <div>
        <div class="panel">
          <h2>Ціна та склад</h2>
          <div class="field">
            <label for="rz-price">Ціна, грн</label>
            <input type="number" id="rz-price" name="price" step="0.01" placeholder="0">
          </div>
          <div class="field">
            <label for="rz-availability">Статус наявності</label>
            <select id="rz-availability" name="availability">
              <option value="in_stock">В наявності</option>
              <option value="out_of_stock">Немає в наявності</option>
            </select>
          </div>
          <div class="field">
            <label for="rz-stock">Кількість, шт.</label>
            <input type="number" id="rz-stock" name="stock_qty" value="15">
          </div>
        </div>

        <div class="panel">
          <h2>Фотографії товару</h2>
          <div class="field">
            <label for="rz-photos">Завантажити фото (до 10 файлів)</label>
            <input type="file" id="rz-photos" name="photos" multiple accept="image/*">
            <div id="rz-photo-preview" class="photo-list">Файли не обрано</div>
          </div>
        </div>

        <div class="panel">
          <div class="actions">
            <button type="button" id="btn-save-draft" class="btn btn-draft" data-save-mode="draft">Зберегти чернетку</button>
            <button type="button" id="btn-publish" class="btn btn-publish" style="background:#00a046;" data-save-mode="publish">Опублікувати</button>
          </div>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Картку успішно збережено в Rozetka Seller!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const RZ_SCHEMAS = {{
    audio_headphones: [
      {{ id: 'rz-spec-headphone-type', label: 'Тип навушників', type: 'select', required: true, options: ['TWS (повністю бездротові)', 'Вакуумні', 'Вкладиші', 'Накладні', 'Повнорозмірні'] }},
      {{ id: 'rz-spec-connection', label: 'Тип підключення', type: 'select', required: true, options: ['Бездротове', 'Дротове', 'Комбіноване'] }},
      {{ id: 'rz-spec-mic', label: 'Мікрофон', type: 'select', required: false, options: ['Вбудований', 'Знімний', 'Відсутній'] }},
      {{ id: 'rz-spec-color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Синій', 'Сірий', 'Рожевий', 'Зелений', 'Червоний'] }},
      {{ id: 'rz-spec-country', label: 'Країна-виробник', type: 'select', required: true, options: ['Китай', 'Україна', "В'єтнам", 'Німеччина', 'США'] }},
      {{ id: 'rz-spec-warranty', label: 'Гарантія', type: 'select', required: true, options: ['14 днів', '3 місяці', '6 місяців', '12 місяців', '24 місяці'] }}
    ],
    powerbanks: [
      {{ id: 'rz-spec-capacity', label: 'Ємність батареї', type: 'select', required: true, options: ['5000 mAh', '10000 mAh', '20000 mAh', '30000 mAh', '50000 mAh'] }},
      {{ id: 'rz-spec-current', label: 'Вихідний струм', type: 'select', required: false, options: ['1.5 A', '2 A', '2.4 A', '3 A', '4.5 A', '5 A'] }},
      {{ id: 'rz-spec-power', label: 'Потужність', type: 'text', required: false, placeholder: '22.5 Вт' }},
      {{ id: 'rz-spec-interface', label: 'Інтерфейс підключення', type: 'text', required: false, placeholder: 'USB Type-C' }},
      {{ id: 'rz-spec-color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Синій', 'Сірий'] }},
      {{ id: 'rz-spec-country', label: 'Країна-виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина'] }},
      {{ id: 'rz-spec-warranty', label: 'Гарантія', type: 'select', required: true, options: ['3 місяці', '6 місяців', '12 місяців', '24 місяці'] }}
    ],
    chargers_cables: [
      {{ id: 'rz-spec-interface', label: 'Інтерфейс підключення', type: 'select', required: false, options: ['USB Type-C', 'Lightning', 'Micro-USB', 'USB-A'] }},
      {{ id: 'rz-spec-power', label: 'Потужність', type: 'text', required: false, placeholder: '20 Вт' }},
      {{ id: 'rz-spec-color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Синій', 'Сірий'] }},
      {{ id: 'rz-spec-country', label: 'Країна-виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина'] }},
      {{ id: 'rz-spec-warranty', label: 'Гарантія', type: 'select', required: true, options: ['3 місяці', '6 місяців', '12 місяців', '24 місяці'] }}
    ],
    home_appliances: [
      {{ id: 'rz-spec-power', label: 'Потужність', type: 'text', required: false, placeholder: '1500 Вт' }},
      {{ id: 'rz-spec-material', label: 'Матеріал корпусу', type: 'select', required: false, options: ['Пластик', 'Метал', 'Скло', 'Нержавіюча сталь'] }},
      {{ id: 'rz-spec-color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Сріблястий', 'Червоний'] }},
      {{ id: 'rz-spec-country', label: 'Країна-виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина', 'Польща'] }},
      {{ id: 'rz-spec-warranty', label: 'Гарантія', type: 'select', required: true, options: ['6 місяців', '12 місяців', '24 місяці'] }}
    ],
    general_goods: [
      {{ id: 'rz-spec-color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Синій', 'Сірий', 'Червоний', 'Зелений'] }},
      {{ id: 'rz-spec-country', label: 'Країна-виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина', 'Польща'] }},
      {{ id: 'rz-spec-warranty', label: 'Гарантія', type: 'select', required: true, options: ['14 днів', '6 місяців', '12 місяців', '24 місяці'] }}
    ]
  }};

  const catSelect = document.getElementById('rz-category');
  const dynBox = document.getElementById('rz-dynamic-specs');
  const photoInput = document.getElementById('rz-photos');

  photoInput.addEventListener('change', () => {{
    const names = Array.from(photoInput.files || []).map(f => f.name);
    document.getElementById('rz-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  catSelect.addEventListener('change', () => {{
    const key = catSelect.value;
    dynBox.innerHTML = '';
    if (!key || !RZ_SCHEMAS[key]) return;
    // Simulate Rozetka AJAX category attributes load
    setTimeout(() => {{
      dynBox.innerHTML = '';
      for (const f of RZ_SCHEMAS[key]) {{
        const wrap = document.createElement('div');
        wrap.className = 'field';
        const lbl = document.createElement('label');
        lbl.setAttribute('for', f.id);
        lbl.textContent = f.label + (f.required ? ' *' : '');
        wrap.appendChild(lbl);

        let ctrl;
        if (f.type === 'select') {{
          ctrl = document.createElement('select');
          const emptyOpt = document.createElement('option');
          emptyOpt.value = '';
          emptyOpt.textContent = '-- Оберіть значення --';
          ctrl.appendChild(emptyOpt);
          for (const optText of f.options) {{
            const o = document.createElement('option');
            o.value = optText;
            o.textContent = optText;
            ctrl.appendChild(o);
          }}
        }} else {{
          ctrl = document.createElement('input');
          ctrl.type = 'text';
          if (f.placeholder) ctrl.placeholder = f.placeholder;
        }}
        ctrl.id = f.id;
        ctrl.name = f.id;
        ctrl.dataset.specLabel = f.label;
        if (f.required) ctrl.required = true;
        wrap.appendChild(ctrl);
        dynBox.appendChild(wrap);
      }}
    }}, 35);
  }});

  function handleRozetkaSubmit(mode) {{
    const errBox = document.getElementById('rz-error-box');
    const okBanner = document.getElementById('save-success-banner');
    const errors = [];

    document.querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute('aria-invalid'));

    const titleEl = document.getElementById('rz-title-uk');
    if (!titleEl.value.trim()) {{
      titleEl.setAttribute('aria-invalid', 'true');
      errors.push("Поле 'Назва товару (укр)' є обов'язковим");
    }}

    dynBox.querySelectorAll('[required]').forEach(el => {{
      if (!String(el.value || '').trim()) {{
        el.setAttribute('aria-invalid', 'true');
        const label = el.dataset.specLabel || el.name;
        errors.push(`Поле '${{label}}' є обов'язковим`);
      }}
    }});

    if (errors.length > 0) {{
      errBox.textContent = errors.join(' | ');
      errBox.style.display = 'block';
      okBanner.style.display = 'none';
      return;
    }}

    errBox.textContent = '';
    errBox.style.display = 'none';

    const specs = {{}};
    dynBox.querySelectorAll('[data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});

    const catOpt = catSelect.options[catSelect.selectedIndex];
    const payload = {{
      marketplace: 'rozetka',
      saved_as: mode,
      category_id: catSelect.value,
      category: catSelect.value ? catOpt.textContent.trim() : '',
      title_uk: titleEl.value.trim(),
      title_ru: document.getElementById('rz-title-ru').value.trim(),
      brand: document.getElementById('rz-brand').value.trim(),
      sku: document.getElementById('rz-sku').value.trim(),
      price: document.getElementById('rz-price').value.trim(),
      in_stock: document.getElementById('rz-availability').value === 'in_stock',
      stock_qty: document.getElementById('rz-stock').value.trim(),
      description: document.getElementById('rz-description-editor').innerHTML.trim(),
      keywords: document.getElementById('rz-keywords').value.trim(),
      photos: Array.from(photoInput.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    okBanner.style.display = 'block';
  }}

  document.getElementById('btn-save-draft').addEventListener('click', () => handleRozetkaSubmit('draft'));
  document.getElementById('btn-publish').addEventListener('click', () => handleRozetkaSubmit('publish'));
</script>
</body>
</html>"""


def _prom_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>Prom.ua Кабінет компанії — Додавання позиції (Sandbox)</title>
  {_SHARED_CSS}
</head>
<body>
<div class="shell">
  <div class="topbar" style="background: linear-gradient(135deg, #6b21a8, #4c1d95);">
    <h1>Prom.ua Кабінет Продавця — Нова товарна позиція</h1>
    <span class="badge">SANDBOX · MY.PROM.UA</span>
  </div>

  <div id="prom-error-box" class="error-banner validation-error-banner" role="alert"></div>

  <form id="prom-product-form" onsubmit="return false;">
    <div class="grid">
      <div>
        <div class="panel">
          <h2>Основна інформація</h2>
          <div class="field">
            <label for="prom-name-uk">Назва позиції (укр) *</label>
            <input type="text" id="prom-name-uk" name="name_uk" required placeholder="Введіть назву товару">
          </div>
          <div class="field">
            <label for="prom-name-ru">Назва позиції (рос)</label>
            <input type="text" id="prom-name-ru" name="name_ru" placeholder="Название позиции">
          </div>
          <div class="row-2">
            <div class="field">
              <label for="prom-sku">Код/Артикул</label>
              <input type="text" id="prom-sku" name="sku" placeholder="Код товару">
            </div>
            <div class="field">
              <label for="prom-category">Категорія на порталі Prom.ua</label>
              <select id="prom-category" name="category">
                <option value="">-- Оберіть категорію --</option>
                <option value="Навушники та гарнітури">Електроніка &gt; Аудіотехніка &gt; Навушники та гарнітури</option>
                <option value="Повербанки та зарядні станції">Електроніка &gt; Аксесуари &gt; Повербанки та зарядні станції</option>
                <option value="Зарядні пристрої та кабелі">Електроніка &gt; Аксесуари &gt; Зарядні пристрої та кабелі</option>
                <option value="Товари для дому">Дім і сад &gt; Товари для дому</option>
                <option value="Одяг та взуття">Одяг, взуття, аксесуари</option>
                <option value="Автотовари">Авто-, мото</option>
                <option value="Краса та здоров'я">Краса та здоров'я</option>
                <option value="Універсальна категорія">Інші товари</option>
              </select>
            </div>
          </div>
          <div class="field">
            <label>Опис товару</label>
            <div id="prom-description-rte" class="rte-box" contenteditable="true" role="textbox"></div>
          </div>
          <div class="field">
            <label for="prom-keywords">Пошукові запити (ключові слова через кому)</label>
            <input type="text" id="prom-keywords" name="keywords" placeholder="купити навушники, бездротові навушники...">
          </div>
        </div>

        <div class="panel" id="prom-specs-section" data-section="specs">
          <h2>Характеристики товару</h2>
          <div class="row-2">
            <div class="field">
              <label for="prom-spec-brand">Виробник</label>
              <input type="text" id="prom-spec-brand" name="spec_brand" data-spec-label="Виробник">
            </div>
            <div class="field">
              <label for="prom-spec-country">Країна виробник</label>
              <input type="text" id="prom-spec-country" name="spec_country" data-spec-label="Країна виробник">
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="prom-spec-color">Колір</label>
              <select id="prom-spec-color" name="spec_color" data-spec-label="Колір">
                <option value="">-- Оберіть колір --</option>
                <option value="Чорний">Чорний</option>
                <option value="Білий">Білий</option>
                <option value="Синій">Синій</option>
                <option value="Сірий">Сірий</option>
                <option value="Червоний">Червоний</option>
                <option value="Зелений">Зелений</option>
                <option value="Рожевий">Рожевий</option>
                <option value="Бежевий">Бежевий</option>
              </select>
            </div>
            <div class="field">
              <label for="prom-spec-condition">Стан</label>
              <select id="prom-spec-condition" name="spec_condition" data-spec-label="Стан">
                <option value="">-- Оберіть стан --</option>
                <option value="Новий">Новий</option>
                <option value="Вживаний">Вживаний</option>
              </select>
            </div>
          </div>
          <div id="prom-custom-specs-list"></div>
          <button type="button" id="prom-add-spec-btn" class="btn-secondary">+ Додати власну характеристику</button>
        </div>
      </div>

      <div>
        <div class="panel">
          <h2>Ціна та наявність</h2>
          <div class="field">
            <label for="prom-price">Роздрібна ціна, ₴</label>
            <input type="number" id="prom-price" name="price" step="0.01" placeholder="0">
          </div>
          <div class="field">
            <label for="prom-presence">Наявність</label>
            <select id="prom-presence" name="presence">
              <option value="available">В наявності</option>
              <option value="not_available">Немає в наявності</option>
              <option value="order">Під замовлення</option>
            </select>
          </div>
        </div>

        <div class="panel">
          <h2>Зображення позиції</h2>
          <div class="field">
            <label for="prom-photo-input">Завантажити фото</label>
            <input type="file" id="prom-photo-input" name="images" multiple accept="image/*">
            <div id="prom-photo-preview" class="photo-list">Файли не обрано</div>
          </div>
        </div>

        <div class="panel">
          <div class="actions">
            <button type="button" id="prom-save-draft" class="btn btn-draft" data-save-mode="draft">Зберегти чернетку</button>
            <button type="button" id="prom-publish" class="btn btn-publish" style="background:#6b21a8;" data-save-mode="publish">Опублікувати позицію</button>
          </div>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Позицію успішно збережено на Prom.ua!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const promPhoto = document.getElementById('prom-photo-input');
  promPhoto.addEventListener('change', () => {{
    const names = Array.from(promPhoto.files || []).map(f => f.name);
    document.getElementById('prom-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  document.getElementById('prom-add-spec-btn').addEventListener('click', () => {{
    const row = document.createElement('div');
    row.className = 'custom-spec-row';
    row.innerHTML = '<input type="text" class="custom-spec-key" placeholder="Назва характеристики"><input type="text" class="custom-spec-val" placeholder="Значення">';
    document.getElementById('prom-custom-specs-list').appendChild(row);
  }});

  function submitProm(mode) {{
    const errBox = document.getElementById('prom-error-box');
    const nameEl = document.getElementById('prom-name-uk');
    if (!nameEl.value.trim()) {{
      nameEl.setAttribute('aria-invalid', 'true');
      errBox.textContent = "Поле 'Назва позиції' є обов'язковим";
      errBox.style.display = 'block';
      return;
    }}
    errBox.style.display = 'none';

    const specs = {{}};
    document.querySelectorAll('#prom-specs-section [data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});
    document.querySelectorAll('.custom-spec-row').forEach(row => {{
      const k = row.querySelector('.custom-spec-key').value.trim();
      const v = row.querySelector('.custom-spec-val').value.trim();
      if (k && v) specs[k] = v;
    }});

    const payload = {{
      marketplace: 'prom',
      saved_as: mode,
      title_uk: nameEl.value.trim(),
      title_ru: document.getElementById('prom-name-ru').value.trim(),
      sku: document.getElementById('prom-sku').value.trim(),
      price: document.getElementById('prom-price').value.trim(),
      in_stock: document.getElementById('prom-presence').value === 'available',
      category: document.getElementById('prom-category').value,
      brand: specs['Виробник'] || '',
      description: document.getElementById('prom-description-rte').innerHTML.trim(),
      keywords: document.getElementById('prom-keywords').value.trim(),
      photos: Array.from(promPhoto.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    document.getElementById('save-success-banner').style.display = 'block';
  }}

  document.getElementById('prom-save-draft').addEventListener('click', () => submitProm('draft'));
  document.getElementById('prom-publish').addEventListener('click', () => submitProm('publish'));
</script>
</body>
</html>"""


def _olx_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>OLX.ua — Створити оголошення (Sandbox)</title>
  {_SHARED_CSS}
</head>
<body>
<div class="shell">
  <div class="topbar" style="background: linear-gradient(135deg, #002f34, #014a52);">
    <h1>OLX Бізнес — Опублікувати оголошення</h1>
    <span class="badge" style="background:#23e5db;color:#002f34;">SANDBOX · OLX.UA</span>
  </div>

  <div id="olx-error-box" class="error-banner olx-validation-error" role="alert"></div>

  <form id="olx-form" onsubmit="return false;">
    <div class="grid">
      <div>
        <div class="panel">
          <h2>Деталі оголошення</h2>
          <div class="field">
            <label for="olx-title">Вкажіть назву *</label>
            <input type="text" id="olx-title" name="title" required placeholder="Наприклад, Навушники Baseus Bowie E19">
          </div>
          <div class="field">
            <label for="olx-category">Рубрика OLX</label>
            <select id="olx-category" name="category">
              <option value="">-- Оберіть рубрику --</option>
              <option value="Електроніка / Аудіотехніка / Навушники">Електроніка / Аудіотехніка / Навушники</option>
              <option value="Електроніка / Аксесуари для телефонів">Електроніка / Аксесуари для телефонів</option>
              <option value="Електроніка / Аксесуари для комп'ютерів і ноутбуків">Електроніка / Аксесуари для комп'ютерів і ноутбуків</option>
              <option value="Бізнес та послуги / Реклама і поліграфія">Бізнес та послуги / Реклама і поліграфія</option>
              <option value="Дім і сад">Дім і сад</option>
              <option value="Мода і стиль">Мода і стиль</option>
              <option value="Автозапчастини та аксесуари">Автозапчастини та аксесуари</option>
              <option value="Інше">Інше</option>
            </select>
          </div>
          <div class="field">
            <label for="olx-description">Опис оголошення (чистий текст без HTML)</label>
            <textarea id="olx-description" name="description" rows="7" placeholder="Опишіть товар детально..."></textarea>
          </div>
          <div class="field">
            <label for="olx-keywords">Ключові слова / пошукові теги (через кому)</label>
            <input type="text" id="olx-keywords" name="keywords" placeholder="nfc картка, табличка для відгуків, google відгуки...">
          </div>
        </div>

        <div class="panel" id="olx-params-section" data-section="specs">
          <h2>Додаткові параметри рубрики</h2>
          <div class="row-2">
            <div class="field">
              <label for="olx-param-condition">Стан</label>
              <select id="olx-param-condition" name="condition" data-spec-label="Стан">
                <option value="">-- Оберіть --</option>
                <option value="Новий">Новий</option>
                <option value="Вживаний">Вживаний</option>
              </select>
            </div>
            <div class="field">
              <label for="olx-param-brand">Марка / Бренд</label>
              <input type="text" id="olx-param-brand" name="brand" data-spec-label="Марка / Бренд">
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="olx-param-color">Колір</label>
              <select id="olx-param-color" name="color" data-spec-label="Колір">
                <option value="">-- Оберіть --</option>
                <option value="Чорний">Чорний</option>
                <option value="Білий">Білий</option>
                <option value="Синій">Синій</option>
                <option value="Сірий">Сірий</option>
                <option value="Червоний">Червоний</option>
                <option value="Зелений">Зелений</option>
                <option value="Рожевий">Рожевий</option>
              </select>
            </div>
            <div class="field">
              <label for="olx-param-conn">Тип підключення</label>
              <select id="olx-param-conn" name="connection" data-spec-label="Тип підключення">
                <option value="">-- Оберіть --</option>
                <option value="Бездротове">Бездротове</option>
                <option value="Дротове">Дротове</option>
                <option value="Комбіноване">Комбіноване</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      <div>
        <div class="panel">
          <h2>Ціна та ідентифікація</h2>
          <div class="field">
            <label for="olx-price">Ціна, грн</label>
            <input type="number" id="olx-price" name="price" step="1" placeholder="0">
          </div>
          <div class="field">
            <label for="olx-sku">Внутрішній артикул / ID</label>
            <input type="text" id="olx-sku" name="external_sku" placeholder="SKU">
          </div>
        </div>

        <div class="panel">
          <h2>Фотографії (до 8 фото)</h2>
          <div class="field">
            <label for="olx-photos">Додати фото</label>
            <input type="file" id="olx-photos" name="photos" multiple accept="image/*">
            <div id="olx-photo-preview" class="photo-list">Файли не обрано</div>
          </div>
        </div>

        <div class="panel">
          <div class="actions">
            <button type="button" id="olx-save-draft" class="btn btn-draft" data-save-mode="draft">Зберегти чернетку</button>
            <button type="button" id="olx-publish" class="btn btn-publish" style="background:#002f34;" data-save-mode="publish">Опублікувати</button>
          </div>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Оголошення успішно збережено на OLX!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const olxPhotos = document.getElementById('olx-photos');
  olxPhotos.addEventListener('change', () => {{
    const names = Array.from(olxPhotos.files || []).map(f => f.name);
    document.getElementById('olx-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  function submitOlx(mode) {{
    const errBox = document.getElementById('olx-error-box');
    const titleEl = document.getElementById('olx-title');
    if (!titleEl.value.trim()) {{
      titleEl.setAttribute('aria-invalid', 'true');
      errBox.textContent = "Поле 'Вкажіть назву' є обов'язковим";
      errBox.style.display = 'block';
      return;
    }}
    errBox.style.display = 'none';

    const specs = {{}};
    document.querySelectorAll('#olx-params-section [data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});

    const payload = {{
      marketplace: 'olx',
      saved_as: mode,
      title_uk: titleEl.value.trim(),
      title_ru: '',
      sku: document.getElementById('olx-sku').value.trim(),
      price: document.getElementById('olx-price').value.trim(),
      in_stock: true,
      category: document.getElementById('olx-category').value,
      brand: specs['Марка / Бренд'] || '',
      description: document.getElementById('olx-description').value.trim(),
      keywords: document.getElementById('olx-keywords').value.trim(),
      photos: Array.from(olxPhotos.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    document.getElementById('save-success-banner').style.display = 'block';
  }}

  document.getElementById('olx-save-draft').addEventListener('click', () => submitOlx('draft'));
  document.getElementById('olx-publish').addEventListener('click', () => submitOlx('publish'));
</script>
</body>
</html>"""


def _horoshop_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>Хорошоп Адмін-панель — Редагування товару (Sandbox)</title>
  {_SHARED_CSS}
</head>
<body>
<div class="shell">
  <div class="topbar" style="background: linear-gradient(135deg, #1d4ed8, #1e3a8a);">
    <h1>Хорошоп CMS — Редагування картки товару</h1>
    <span class="badge">SANDBOX · HOROSHOP / UNIVERSAL CMS</span>
  </div>

  <div id="hs-error-box" class="error-banner validation-error-banner" role="alert"></div>

  <form id="hs-cms-form" onsubmit="return false;">
    <div class="grid">
      <div>
        <div class="panel">
          <h2>Загальні параметри сторінки товару</h2>
          <div class="field">
            <label for="hs_f1">Назва товару (UA) *</label>
            <input type="text" id="hs_f1" name="product[title_uk]" required placeholder="Назва українською">
          </div>
          <div class="field">
            <label for="hs_f2">Назва товару (RU)</label>
            <input type="text" id="hs_f2" name="product[title_ru]" placeholder="Название товара (RU)">
          </div>
          <div class="row-2">
            <div class="field">
              <label for="hs_f3">Артикул моделі</label>
              <input type="text" id="hs_f3" name="product[article]" placeholder="SKU / Артикул">
            </div>
            <div class="field">
              <label for="hs_f6">Розділ каталогу (Категорія)</label>
              <select id="hs_f6" name="product[category]">
                <option value="">-- Оберіть розділ --</option>
                <option value="Аудіо та навушники">Аудіо та навушники</option>
                <option value="Мобільні аксесуари та павербанки">Мобільні аксесуари та павербанки</option>
                <option value="Товари для дому">Товари для дому</option>
                <option value="Одяг та аксесуари">Одяг та аксесуари</option>
                <option value="Каталог товарів">Каталог товарів</option>
              </select>
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="hs_f7">Бренд виробника</label>
              <input type="text" id="hs_f7" name="product[brand]" placeholder="Бренд">
            </div>
            <div class="field">
              <label for="hs_f8">Пошукові запити (SEO meta keywords)</label>
              <input type="text" id="hs_f8" name="product[seo_keywords]" placeholder="ключові слова через кому">
            </div>
          </div>
          <div class="field">
            <label for="hs_f9">Опис товару (HTML)</label>
            <textarea id="hs_f9" name="product[description_html]" rows="6" placeholder="<p>Опис товару...</p>"></textarea>
          </div>
        </div>

        <fieldset class="panel" id="hs-specs-box" data-section="specs">
          <h2>Характеристики фільтрів каталогу</h2>
          <div class="row-2">
            <div class="field">
              <label for="hs_attr_color">Колір</label>
              <select id="hs_attr_color" name="attr[color]" data-spec-label="Колір">
                <option value="">-- Не обрано --</option>
                <option value="Чорний">Чорний</option>
                <option value="Білий">Білий</option>
                <option value="Синій">Синій</option>
                <option value="Сірий">Сірий</option>
                <option value="Рожевий">Рожевий</option>
                <option value="Зелений">Зелений</option>
              </select>
            </div>
            <div class="field">
              <label for="hs_attr_conn">Інтерфейс підключення</label>
              <input type="text" id="hs_attr_conn" name="attr[connection]" data-spec-label="Інтерфейс підключення">
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="hs_attr_cap">Ємність акумулятора</label>
              <input type="text" id="hs_attr_cap" name="attr[capacity]" data-spec-label="Ємність акумулятора">
            </div>
            <div class="field">
              <label for="hs_attr_country">Країна виробництва</label>
              <input type="text" id="hs_attr_country" name="attr[country]" data-spec-label="Країна виробництва">
            </div>
          </div>
          <div class="field">
            <label for="hs_attr_warranty">Гарантія</label>
            <select id="hs_attr_warranty" name="attr[warranty]" data-spec-label="Гарантія">
              <option value="">-- Не обрано --</option>
              <option value="6 місяців">6 місяців</option>
              <option value="12 місяців">12 місяців</option>
              <option value="24 місяці">24 місяці</option>
            </select>
          </div>
        </fieldset>
      </div>

      <div>
        <div class="panel">
          <h2>Комерційні параметри</h2>
          <div class="field">
            <label for="hs_f4">Ціна, грн</label>
            <input type="number" id="hs_f4" name="product[price]" step="0.01" placeholder="0">
          </div>
          <div class="field">
            <label for="hs_f5">Наявність на складі</label>
            <select id="hs_f5" name="product[presence]">
              <option value="in_stock">В наявності</option>
              <option value="out_of_stock">Немає в наявності</option>
            </select>
          </div>
        </div>

        <div class="panel">
          <h2>Галерея зображень</h2>
          <div class="field">
            <label for="hs_f10">Фотографії товару</label>
            <input type="file" id="hs_f10" name="gallery[]" multiple accept="image/*">
            <div id="hs-photo-preview" class="photo-list">Файли не обрано</div>
          </div>
        </div>

        <div class="panel">
          <div class="actions">
            <button type="button" id="hs_action_draft" class="btn btn-draft" data-save-mode="draft">Зберегти чернетку</button>
            <button type="button" id="hs_action_pub" class="btn btn-publish" style="background:#1d4ed8;" data-save-mode="publish">Опублікувати на сайті</button>
          </div>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Товар успішно збережено в Хорошоп CMS!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const hsGallery = document.getElementById('hs_f10');
  hsGallery.addEventListener('change', () => {{
    const names = Array.from(hsGallery.files || []).map(f => f.name);
    document.getElementById('hs-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  function submitHoroshop(mode) {{
    const errBox = document.getElementById('hs-error-box');
    const titleEl = document.getElementById('hs_f1');
    if (!titleEl.value.trim()) {{
      titleEl.setAttribute('aria-invalid', 'true');
      errBox.textContent = "Поле 'Назва товару (UA)' є обов'язковим";
      errBox.style.display = 'block';
      return;
    }}
    errBox.style.display = 'none';

    const specs = {{}};
    document.querySelectorAll('#hs-specs-box [data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});

    const payload = {{
      marketplace: 'horoshop',
      saved_as: mode,
      title_uk: titleEl.value.trim(),
      title_ru: document.getElementById('hs_f2').value.trim(),
      sku: document.getElementById('hs_f3').value.trim(),
      price: document.getElementById('hs_f4').value.trim(),
      in_stock: document.getElementById('hs_f5').value === 'in_stock',
      category: document.getElementById('hs_f6').value,
      brand: document.getElementById('hs_f7').value.trim(),
      description: document.getElementById('hs_f9').value.trim(),
      keywords: document.getElementById('hs_f8').value.trim(),
      photos: Array.from(hsGallery.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    document.getElementById('save-success-banner').style.display = 'block';
  }}

  document.getElementById('hs_action_draft').addEventListener('click', () => submitHoroshop('draft'));
  document.getElementById('hs_action_pub').addEventListener('click', () => submitHoroshop('publish'));
</script>
</body>
</html>"""


def _zakupka_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<title>Zakupka.com — Кабінет продавця · Додати товар (Sandbox v2.3 Real DOM)</title>
{_SHARED_CSS}
<style>
  .zk-layout {{
    display: grid; grid-template-columns: 230px 1fr; gap: 18px; max-width: 1320px; margin: 0 auto;
  }}
  .zk-sidebar {{
    background: #1e293b; color: #e2e8f0; border-radius: 12px; padding: 14px;
    align-self: start;
  }}
  .zk-sidebar input {{
    width: 100%; padding: 8px 10px; border-radius: 7px; border: 1px solid #475569;
    background: #0f172a; color: #f8fafc; font-size: 13px; margin-bottom: 12px;
  }}
  .zk-sidebar .left-menu a {{
    display: block; padding: 7px 9px; color: #cbd5e1; text-decoration: none;
    border-radius: 6px; font-size: 13px; margin-bottom: 4px;
  }}
  .zk-sidebar .left-menu a:hover {{ background: #334155; }}
  .zk-tabs {{
    display: flex; gap: 6px; border-bottom: 2px solid #dce2ee; margin-bottom: 16px; flex-wrap: wrap;
  }}
  .zk-tabs .tab-btn {{
    padding: 10px 16px; border: 1px solid #dce2ee; border-bottom: none;
    background: #eef2f7; color: #334155; font-weight: 600; font-size: 13.5px;
    border-radius: 9px 9px 0 0; cursor: pointer;
  }}
  .zk-tabs .tab-btn.active {{
    background: #ffffff; color: #0f766e; border-color: #0f766e;
  }}
  .zk-tabs .tab-btn.locked {{
    opacity: 0.65; color: #64748b;
  }}
  .tab-pane {{ display: none; }}
  .tab-pane.active {{ display: block; }}
  .field-label {{ display: block; font-size: 13px; font-weight: 600; margin-bottom: 4px; color: #334155; }}
  .helper-link {{ display: inline-block; font-size: 12px; color: #0284c7; margin-bottom: 6px; text-decoration: underline; }}
  .field-error-msg {{ color: #b91c1c; font-size: 12px; font-weight: 600; margin-top: 5px; }}
  .segmented-bar {{
    display: inline-flex; border: 1px solid #cbd5e1; border-radius: 8px; overflow: hidden;
  }}
  .segmented-bar button {{
    padding: 8px 14px; border: none; border-right: 1px solid #cbd5e1;
    background: #f8fafc; color: #334155; font-size: 13px; font-weight: 600; cursor: pointer;
  }}
  .segmented-bar button:last-child {{ border-right: none; }}
  .segmented-bar button.active {{
    background: #0f766e; color: #ffffff;
  }}
  .inline-row {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
  .rubric-display {{
    flex: 1; padding: 9px 12px; border: 1px solid #0f766e; border-radius: 8px;
    background: #f0fdfa; font-size: 13.5px; font-weight: 600; color: #0f172a; min-width: 200px;
  }}
  .rubric-suggestions {{
    display: none; margin-top: 8px; padding: 10px; background: #f0fdfa;
    border: 1px solid #99f6e4; border-radius: 8px;
  }}
  .rubric-suggestions button {{
    display: block; width: 100%; text-align: left; margin-top: 6px;
    padding: 7px 10px; background: #fff; border: 1px solid #cbd5e1;
    border-radius: 6px; cursor: pointer; font-size: 13px;
  }}
  .rubric-suggestions button:hover {{ background: #ccfbf1; border-color: #0f766e; }}
  .wholesale-box {{
    display: none; margin-top: 8px; margin-bottom: 12px; padding: 12px; background: #f8fafc;
    border: 1px solid #cbd5e1; border-radius: 8px;
  }}
  .zk-ws-row {{
    display: flex; align-items: center; gap: 6px; margin-bottom: 8px; font-size: 13px; color: #334155;
  }}
  .zk-ws-row input {{
    width: 90px !important; padding: 6px 8px !important; border: 1px solid #cbd5e1; border-radius: 6px;
  }}
  .link-action {{
    display: inline-block; color: #0284c7; font-size: 13px; font-weight: 600;
    text-decoration: underline; cursor: pointer; margin-top: 6px;
  }}
  .folder-link {{
    display: inline-flex; align-items: center; gap: 6px; padding: 8px 12px;
    border: 1px solid #cbd5e1; border-radius: 8px; background: #f8fafc;
    color: #0f172a; text-decoration: none; font-size: 13.5px; font-weight: 600; cursor: pointer;
  }}
  .related-item {{
    display: flex; align-items: center; gap: 8px; padding: 7px 10px;
    border: 1px solid #e2e8f0; border-radius: 7px; margin-top: 6px; background: #fff;
  }}
  .modal-backdrop {{
    display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45);
    align-items: center; justify-content: center; z-index: 9999;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal-card {{
    background: #fff; padding: 20px; border-radius: 12px; max-width: 540px; width: 92%;
    box-shadow: 0 20px 40px rgba(0,0,0,0.25);
  }}
  .tree-list {{ list-style: none; padding: 0; margin: 10px 0; max-height: 220px; overflow-y: auto; }}
  .tree-list li {{ margin-bottom: 6px; }}
  .tree-list button {{
    width: 100%; text-align: left; padding: 8px 12px; border: 1px solid #cbd5e1;
    border-radius: 7px; background: #f8fafc; cursor: pointer; font-size: 13.5px; color: #0f172a;
  }}
  .tree-list button:hover, .tree-list button.selected {{
    background: #ccfbf1; border-color: #0f766e; font-weight: 600;
  }}
</style>
</head>
<body>
<div class="zk-layout">
  <!-- REAL ZAKUPKA LEFT SIDEBAR (MUST NEVER BE TOUCHED BY AUTOFILL!) -->
  <aside class="zk-sidebar">
    <input type="text" id="zk_sidebar_search" name="" placeholder="Пошук по розділах">
    <nav class="left-menu">
      <a href="javascript:void(0)">Товари і послуги</a>
      <a href="javascript:void(0)">Замовлення</a>
      <a href="javascript:void(0)">Повідомлення</a>
      <a href="javascript:void(0)">Налаштування сайту</a>
    </nav>
  </aside>

  <div class="shell" style="margin:0;max-width:100%;">
    <div class="topbar" style="background: linear-gradient(135deg, #0f766e, #115e59);">
      <h1>Zakupka.com — Додавання товару в каталог</h1>
      <div style="display:flex;gap:8px;align-items:center;">
        <span id="zk-plan-badge" class="badge">Пакет: Стандарт</span>
        <button type="button" id="zk-switch-plan-btn" class="badge" style="border:none;color:#fff;cursor:pointer;">Перемкнути тариф</button>
      </div>
    </div>

    <div id="zk-error-box" class="error-banner validation-error" role="alert"></div>

    <div class="zk-tabs" role="tablist">
      <button type="button" class="tab-btn active" role="tab" data-tab="main">Основне</button>
      <button type="button" class="tab-btn" role="tab" data-tab="additional">Додаткове</button>
      <button type="button" class="tab-btn" role="tab" data-tab="related" data-paid-tab="true">Супутні товари</button>
      <button type="button" class="tab-btn" role="tab" data-tab="meta" data-paid-tab="true">Мета-теги</button>
      <button type="button" class="tab-btn" role="tab" data-tab="instructions" data-paid-tab="true">Інструкції</button>
    </div>

    <form id="zk-form" onsubmit="return false;" novalidate>
      <!-- TAB 1: ОСНОВНЕ -->
      <div id="tab-main" class="tab-pane active" data-tab-panel="main" role="tabpanel">
        <div class="grid">
          <div>
            <div class="panel">
              <h2>Основні відомості</h2>
              <!-- Row 1: Тип toggle buttons + Код товару (`name="articul"`) -->
              <div class="row-2">
                <div class="field" id="zk-type-field">
                  <label>Тип *</label>
                  <div class="segmented-bar" role="radiogroup" aria-label="Тип">
                    <button type="button" id="zk_type_product" data-type-val="product" role="radio">Товар</button>
                    <button type="button" id="zk_type_service" data-type-val="service" role="radio">Послуга</button>
                  </div>
                  <input type="hidden" id="zk_type_value" name="product_type" value="">
                </div>
                <div class="field">
                  <div class="field-label">Код товару</div>
                  <div class="input-wrap">
                    <input type="text" id="zk_sku" name="articul" placeholder="">
                  </div>
                </div>
              </div>

              <!-- Real Zakupka `name="pp_uk"` with helper link right between label and wrapped input -->
              <div class="field">
                <div class="field-label">Назва (ua) *</div>
                <a href="javascript:void(0)" class="helper-link">Як правильно підібрати назву?</a>
                <div class="input-wrap">
                  <input type="text" id="zk_title_uk" name="pp_uk" required placeholder="">
                </div>
              </div>
              <!-- Real Zakupka `name="pp"` (Russian title) -->
              <div class="field">
                <div class="field-label">Назва (ru) *</div>
                <div class="input-wrap">
                  <input type="text" id="zk_title_ru" name="pp" required placeholder="">
                </div>
              </div>
            </div>

            <div class="panel">
              <h2>Опис товару</h2>
              <div class="field">
                <label>Опис</label>
                <div id="zk_desc_uk" class="rte-box" contenteditable="true" data-lang="uk" role="textbox"></div>
              </div>
              <div class="field" style="margin-top: 8px;">
                <label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;">
                  <input type="checkbox" id="zk_desc_ru_cb" name="product[has_desc_ru]"> Опис (російською мовою)
                </label>
              </div>
              <div id="zk_desc_ru_wrap" class="field" style="display:none;">
                <label>Опис (російською мовою)</label>
                <div id="zk_desc_ru" class="rte-box" contenteditable="true" data-lang="ru" role="textbox"></div>
              </div>
              <div class="field">
                <label for="zk_keywords">Ключові слова</label>
                <input type="text" id="zk_keywords" name="product[keywords]" placeholder="ключові слова через кому">
              </div>
            </div>

            <div class="panel" id="zk-rubric-panel">
              <h2>Рубрика в каталозі Zakupka.com</h2>
              <div class="field" id="zk-rubric-field">
                <label>Рубрика *</label>
                <div class="inline-row">
                  <button type="button" id="zk_manual_rubric_btn" class="btn-secondary">Вибрати рубрику</button>
                  <span style="font-size:13px;color:#64748b;">або</span>
                  <button type="button" id="zk_auto_rubric_btn" class="btn-secondary">Підібрати автоматично</button>
                </div>
                <div id="zk_rubric_required_msg" class="field-error field-error-msg">Поле обов'язкове до заповнення</div>
                <div id="zk_rubric_display" class="rubric-display" data-selected-rubric="true" style="display:none;margin-top:8px;"></div>
                <input type="hidden" id="zk_rubric_value" name="product[rubric]" value="">
                <div id="zk_rubric_suggestions" class="rubric-suggestions" data-rubric-suggestions="true"></div>
              </div>

              <div data-section="specs" style="margin-top: 14px;">
                <h3 style="font-size:14px;margin:0 0 10px;color:#0f172a;">Характеристики рубрики</h3>
                <div id="zk-dynamic-specs">
                  <p style="color:#64748b;font-size:13px;margin:0;">Оберіть рубрику вище для завантаження фільтрів та характеристик...</p>
                </div>
              </div>
            </div>
          </div>

          <div>
            <!-- Real Zakupka Ціна + Націнка + ☑ Оптові ціни (5 sibling rows OUTSIDE checkbox wrapper!) + Мінімальне замовлення >= 2 -->
            <div class="panel">
              <h2>Ціна та оптові ціни</h2>
              <div class="row-2">
                <div class="field">
                  <label for="zk_price">Ціна, грн *</label>
                  <input type="number" id="zk_price" name="price" step="0.01" required placeholder="">
                </div>
                <div class="field">
                  <label for="zk_markup">Націнка, %</label>
                  <input type="number" id="zk_markup" name="markup" step="0.1" placeholder="">
                </div>
              </div>
              <div class="field" id="zk_wholesale_checkbox_wrap">
                <label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;">
                  <input type="checkbox" id="zk_wholesale_toggle" name="has_wholesale"> Оптові ціни
                </label>
              </div>
              <!-- 5 sibling wholesale rows OUTSIDE the checkbox .field wrapper! -->
              <div id="zk_wholesale_section" class="wholesale-box">
                <div id="zk_wholesale_rows">
                  <div class="zk-ws-row"><input type="number" name="wholesale_price_0" class="ws-price"> <span>грн при мін. замовленні</span> <input type="number" name="wholesale_qty_0" class="ws-qty"> <span>шт.</span></div>
                  <div class="zk-ws-row"><input type="number" name="wholesale_price_1" class="ws-price"> <span>грн при мін. замовленні</span> <input type="number" name="wholesale_qty_1" class="ws-qty"> <span>шт.</span></div>
                  <div class="zk-ws-row"><input type="number" name="wholesale_price_2" class="ws-price"> <span>грн при мін. замовленні</span> <input type="number" name="wholesale_qty_2" class="ws-qty"> <span>шт.</span></div>
                  <div class="zk-ws-row"><input type="number" name="wholesale_price_3" class="ws-price"> <span>грн при мін. замовленні</span> <input type="number" name="wholesale_qty_3" class="ws-qty"> <span>шт.</span></div>
                  <div class="zk-ws-row"><input type="number" name="wholesale_price_4" class="ws-price"> <span>грн при мін. замовленні</span> <input type="number" name="wholesale_qty_4" class="ws-qty"> <span>шт.</span></div>
                </div>
              </div>
              <div class="field">
                <div>
                  <a href="javascript:void(0)" id="zk_min_order_link" class="link-action">Вказати розмір мінімального замовлення</a>
                </div>
                <div id="zk_min_order_wrap" class="field" style="display:none;margin-top:8px;">
                  <label for="zk_min_order">Мінімальне замовлення, шт.</label>
                  <input type="number" id="zk_min_order" name="min_order_qty" min="2" placeholder="">
                  <div id="zk_min_order_err" class="field-error field-error-msg" style="display:none;">Значення має бути не менше 2</div>
                </div>
              </div>
            </div>

            <div class="panel">
              <h2>Наявність та папка на сайті</h2>
              <div class="field">
                <label>Наявність *</label>
                <div class="segmented-bar" id="zk_availability_bar" role="radiogroup" aria-label="Наявність">
                  <button type="button" data-avail="in_stock" role="radio">В наявності</button>
                  <button type="button" data-avail="out_of_stock" role="radio">Немає в наявності</button>
                  <button type="button" data-avail="on_order" role="radio">Під замовлення</button>
                </div>
                <input type="hidden" id="zk_availability_val" name="product[availability]" value="">
              </div>
              <div class="field">
                <label for="zk_stock_qty">Залишок</label>
                <input type="number" id="zk_stock_qty" name="product[stock_quantity]" placeholder="">
              </div>
              <div class="field">
                <label>Папка на сайті</label>
                <div>
                  <a href="javascript:void(0)" id="zk_folder_link" class="folder-link" data-folder-trigger="true">📁 Коренева папка</a>
                  <input type="hidden" id="zk_folder_value" name="product[folder]" value="">
                </div>
              </div>
            </div>

            <div class="panel">
              <h2>Фото</h2>
              <div class="field">
                <label for="zk_photos">Завантажити фото</label>
                <input type="file" id="zk_photos" name="photos[]" multiple accept="image/*">
                <div id="zk-photo-preview" class="photo-list">Файли не обрано</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- TAB 2: ДОДАТКОВЕ -->
      <div id="tab-additional" class="tab-pane" data-tab-panel="additional" role="tabpanel">
        <div class="panel">
          <h2>Додаткові характеристики та габарити</h2>
          <div class="row-2">
            <div class="field">
              <label for="zk_gtin">GTIN (штрихкод EAN/UPC)</label>
              <input type="text" id="zk_gtin" name="additional[gtin]" placeholder="Заповнюйте лише якщо є">
            </div>
            <div class="field">
              <label for="zk_mpn">MPN (Код виробника товару)</label>
              <input type="text" id="zk_mpn" name="additional[mpn]" placeholder="Код виробника">
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="zk_length">Довжина, см</label>
              <input type="number" id="zk_length" name="additional[length_cm]" step="0.1" placeholder="">
            </div>
            <div class="field">
              <label for="zk_width">Ширина, см</label>
              <input type="number" id="zk_width" name="additional[width_cm]" step="0.1" placeholder="">
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="zk_height">Висота, см</label>
              <input type="number" id="zk_height" name="additional[height_cm]" step="0.1" placeholder="">
            </div>
            <div class="field">
              <label for="zk_weight">Вага, кг</label>
              <input type="number" id="zk_weight" name="additional[weight_kg]" step="0.001" placeholder="">
            </div>
          </div>
          <div class="field">
            <label for="zk_packaging">Спосіб упаковки</label>
            <select id="zk_packaging" name="additional[packaging_type]">
              <option value="">-- Оберіть спосіб упаковки --</option>
              <option value="Картонна коробка">Картонна коробка</option>
              <option value="Пакет Zip-Lock">Пакет Zip-Lock</option>
              <option value="Блістер">Блістер</option>
              <option value="Плівка">Плівка</option>
              <option value="Без упаковки">Без упаковки</option>
            </select>
          </div>
        </div>
      </div>

      <!-- TAB 3: СУПУТНІ ТОВАРИ -->
      <div id="tab-related" class="tab-pane" data-tab-panel="related" role="tabpanel">
        <div class="panel">
          <h2>Супутні товари</h2>
          <div class="field">
            <label for="zk_related_search">Пошук супутніх товарів у вашому магазині</label>
            <input type="text" id="zk_related_search" name="related_search" placeholder="Введіть назву товару...">
          </div>
          <div id="zk_related_results">
            <label class="related-item"><input type="checkbox" value="NFC наклейка кругла NTAG215"> NFC наклейка кругла NTAG215</label>
            <label class="related-item"><input type="checkbox" value="Чохол-картхолдер для NFC картки"> Чохол-картхолдер для NFC картки</label>
            <label class="related-item"><input type="checkbox" value="Настільна підставка під NFC візитку"> Настільна підставка під NFC візитку</label>
          </div>
        </div>
      </div>

      <!-- TAB 4: МЕТА-ТЕГИ -->
      <div id="tab-meta" class="tab-pane" data-tab-panel="meta" role="tabpanel">
        <div class="panel">
          <h2>SEO Мета-теги</h2>
          <div class="field">
            <label for="zk_meta_title">Meta Title</label>
            <input type="text" id="zk_meta_title" name="meta[title]" placeholder="SEO заголовок сторінки">
          </div>
          <div class="field">
            <label for="zk_meta_desc">Meta Description</label>
            <textarea id="zk_meta_desc" name="meta[description]" rows="4" placeholder="SEO опис сторінки..."></textarea>
          </div>
          <div class="field">
            <label for="zk_meta_keywords">Meta Keywords</label>
            <input type="text" id="zk_meta_keywords" name="meta[keywords]" placeholder="ключові слова через кому">
          </div>
        </div>
      </div>

      <!-- TAB 5: ІНСТРУКЦІЇ -->
      <div id="tab-instructions" class="tab-pane" data-tab-panel="instructions" role="tabpanel">
        <div class="panel">
          <h2>Інструкції для покупця</h2>
          <div class="field">
            <label for="zk_instruction">Текст інструкції з використання</label>
            <textarea id="zk_instruction" name="instruction[text]" rows="6" placeholder="Покрокова інструкція..."></textarea>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="actions">
          <button type="button" id="zk_save_only" class="btn btn-draft" data-save-mode="draft">Зберегти</button>
          <button type="button" id="zk_save_close" class="btn btn-publish" style="background:#0f766e;" data-save-mode="publish">Зберегти та закрити</button>
        </div>
      </div>
    </form>

    <div id="save-success-banner">
      <strong>✓ Товар успішно збережено на Zakupka.com!</strong>
      <pre id="submitted-payload"></pre>
    </div>
  </div>
</div>

<!-- Folder Modal (`📁 Коренева папка`) -->
<div id="zk-folder-modal" class="modal-backdrop" data-folder-modal="true" role="dialog">
  <div class="modal-card">
    <h3 style="margin-top:0;">Папка на сайті</h3>
    <ul id="zk-folder-list" class="tree-list">
      <li><button type="button" data-folder-item="Електроніка">📁 Електроніка</button></li>
      <li><button type="button" data-folder-item="Аксесуари">📁 Аксесуари</button></li>
    </ul>
    <div style="margin-bottom:10px;">
      <button type="button" id="zk-folder-create-toggle" class="btn-secondary">+ Створити папку</button>
    </div>
    <div id="zk-folder-create-form" style="display:none;margin-bottom:12px;">
      <div class="inline-row">
        <input type="text" id="zk-folder-new-name" placeholder="Назва нової папки" style="flex:1;padding:7px 10px;border:1px solid #cbd5e1;border-radius:7px;">
        <button type="button" id="zk-folder-create-save" class="btn btn-draft" style="padding:7px 12px;font-size:13px;">Створити</button>
      </div>
    </div>
    <div class="actions" style="justify-content:flex-end;">
      <button type="button" id="zk-folder-cancel" class="btn btn-draft">Скасувати</button>
      <button type="button" id="zk-folder-confirm" class="btn btn-publish" style="background:#0f766e;">Вибрати</button>
    </div>
  </div>
</div>

<!-- Manual 3-Level Category Tree Modal (`Вибрати рубрику`) -->
<div id="zk-rubric-modal" class="modal-backdrop" data-rubric-modal="true" role="dialog">
  <div class="modal-card">
    <h3 style="margin-top:0;">Вибір рубрики в каталозі Zakupka.com</h3>
    <div style="margin-bottom:10px;">
      <input type="search" id="zk-rubric-modal-search" placeholder="Пошук рубрики..." style="width:100%;padding:8px 10px;border:1px solid #cbd5e1;border-radius:7px;font-size:13px;">
    </div>
    <div id="zk-tree-search-results" data-tree-level="search" style="display:none;">
      <div style="font-size:12px;color:#64748b;margin-bottom:4px;">Результати пошуку:</div>
      <ul id="zk-tree-search-list" class="tree-list"></ul>
    </div>
    <div id="zk-tree-level-1" data-tree-level="1">
      <div style="font-size:12px;color:#64748b;margin-bottom:4px;">Рівень 1 · Оберіть розділ:</div>
      <ul class="tree-list">
        <li><button type="button" data-rubric-node="business_ads" data-leaf="false">Бізнес та реклама ›</button></li>
        <li><button type="button" data-rubric-node="electronics" data-leaf="false">Електроніка та техніка ›</button></li>
        <li><button type="button" data-rubric-node="home_garden" data-leaf="false">Дім і сад ›</button></li>
      </ul>
    </div>
    <div id="zk-tree-level-2" data-tree-level="2" style="display:none;">
      <div style="font-size:12px;color:#64748b;margin-bottom:4px;">Рівень 2 · Оберіть підрозділ:</div>
      <ul id="zk-tree-level-2-list" class="tree-list"></ul>
    </div>
    <div id="zk-tree-level-3" data-tree-level="3" style="display:none;">
      <div style="font-size:12px;color:#64748b;margin-bottom:4px;">Рівень 3 · Оберіть рубрику:</div>
      <ul id="zk-tree-level-3-list" class="tree-list"></ul>
    </div>
    <div class="actions" style="justify-content:flex-end;">
      <button type="button" id="zk-rubric-modal-close" class="btn btn-draft">Скасувати</button>
      <button type="button" id="zk-rubric-modal-confirm" class="btn btn-publish" style="background:#0f766e;" disabled>Вибрати</button>
    </div>
  </div>
</div>

<!-- Paywall modal for Free plan -->
<div id="zk-paywall-modal" class="modal-backdrop paywall" role="dialog">
  <div class="modal-card">
    <h3 style="margin-top:0;">Доступно в платному пакеті</h3>
    <p style="font-size:13.5px;color:#475569;">Оновіть пакет до «Стандарт» або «Профі», щоб редагувати Мета-теги, Інструкції та Супутні товари.</p>
    <button type="button" id="zk-paywall-close" class="btn btn-draft">Закрити</button>
  </div>
</div>

<script>
  const ZK_UK_CHAR_RX = /[\\u0456\\u0457\\u0454\\u0491\\u0406\\u0407\\u0404\\u0490]/;

  // Real 3-Level Category Tree:
  // Бізнес та реклама -> Поліграфія та картки -> Пластикові та NFC картки
  const ZK_TREE_L2 = {{
    business_ads: [
      {{ id: 'polygraphy_cards', label: 'Поліграфія та картки' }},
      {{ id: 'promo_souvenirs', label: 'Рекламна продукція та сувеніри' }}
    ],
    electronics: [
      {{ id: 'audio_devices', label: 'Аудіотехніка та аксесуари' }},
      {{ id: 'mobile_power', label: 'Зарядні пристрої та павербанки' }}
    ],
    home_garden: [
      {{ id: 'home_office', label: 'Офісне приладдя' }}
    ]
  }};

  const ZK_TREE_L3 = {{
    polygraphy_cards: [
      {{ value: 'nfc_cards', label: 'Пластикові та NFC картки' }},
      {{ value: 'office_promo', label: 'Візитки паперові' }}
    ],
    promo_souvenirs: [
      {{ value: 'office_promo', label: 'Офісні та рекламні товари' }}
    ],
    audio_devices: [
      {{ value: 'audio_headphones', label: 'Навушники та гарнітури' }}
    ],
    mobile_power: [
      {{ value: 'powerbanks', label: 'Павербанки та зарядні пристрої' }}
    ],
    home_office: [
      {{ value: 'office_promo', label: 'Офісні та рекламні товари' }}
    ]
  }};

  const ZK_SPEC_SCHEMAS = {{
    nfc_cards: [
      {{ id: 'zk_spec_material', label: 'Матеріал', type: 'select', required: true, options: ['ПВХ (пластик)', 'Метал', 'Дерево', 'Силікон'] }},
      {{ id: 'zk_spec_shape', label: 'Форма', type: 'select', required: false, options: ['Прямокутна', 'Кругла', 'Овальна'] }},
      {{ id: 'zk_spec_country', label: 'Країна виробник', type: 'select', required: true, options: ['Україна', 'Китай', 'Польща', 'Німеччина'] }},
      {{ id: 'zk_spec_color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Сірий', 'Синій', 'Золотий'] }},
      {{ id: 'zk_spec_condition', label: 'Стан', type: 'select', required: true, options: ['Новий', 'Вживаний'] }},
      {{ id: 'zk_spec_unknown', label: 'Невідомий параметр', type: 'text', required: false, placeholder: '' }}
    ],
    audio_headphones: [
      {{ id: 'zk_spec_brand', label: 'Виробник', type: 'text', required: true, placeholder: 'Baseus' }},
      {{ id: 'zk_spec_country', label: 'Країна виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина'] }},
      {{ id: 'zk_spec_color', label: 'Колір', type: 'select', required: false, options: ['Чорний', 'Білий', 'Синій', 'Сірий'] }},
      {{ id: 'zk_spec_condition', label: 'Стан', type: 'select', required: true, options: ['Новий', 'Вживаний'] }}
    ],
    powerbanks: [
      {{ id: 'zk_spec_country', label: 'Країна виробник', type: 'select', required: true, options: ['Китай', 'Україна', 'Німеччина'] }},
      {{ id: 'zk_spec_capacity', label: 'Ємність акумулятора', type: 'select', required: true, options: ['10000 mAh', '20000 mAh', '30000 mAh'] }},
      {{ id: 'zk_spec_condition', label: 'Стан', type: 'select', required: true, options: ['Новий', 'Вживаний'] }}
    ],
    office_promo: [
      {{ id: 'zk_spec_country', label: 'Країна виробник', type: 'select', required: true, options: ['Україна', 'Китай', 'Польща'] }},
      {{ id: 'zk_spec_condition', label: 'Стан', type: 'select', required: true, options: ['Новий', 'Вживаний'] }}
    ]
  }};

  const qs = new URLSearchParams(window.location.search);
  let currentPlan = qs.get('plan') === 'free' ? 'free' : 'paid';
  const autopickEmpty = qs.get('autopick') === 'empty';
  const searchEmpty = qs.get('search') === 'empty';
  let paidTabClickedOnFree = false;
  let minOrderClicked = false;
  let selectedRubricLabel = '';
  let rubricPathTraversed = [];
  let pendingRubric = null;
  let pendingFolder = '';

  function applyPlanUI() {{
    const badge = document.getElementById('zk-plan-badge');
    badge.textContent = currentPlan === 'free' ? 'Пакет: Безкоштовний' : 'Пакет: Стандарт';
    document.querySelectorAll('[data-paid-tab="true"]').forEach(btn => {{
      const baseText = btn.textContent.replace(' 🔒', '').trim();
      if (currentPlan === 'free') {{
        btn.classList.add('locked');
        btn.dataset.locked = 'true';
        btn.textContent = baseText + ' 🔒';
      }} else {{
        btn.classList.remove('locked');
        btn.dataset.locked = 'false';
        btn.textContent = baseText;
      }}
    }});
  }}
  applyPlanUI();

  document.getElementById('zk-switch-plan-btn').addEventListener('click', () => {{
    currentPlan = currentPlan === 'free' ? 'paid' : 'free';
    applyPlanUI();
  }});
  document.getElementById('zk-paywall-close').addEventListener('click', () => {{
    document.getElementById('zk-paywall-modal').classList.remove('open');
  }});

  // Tabs switching
  document.querySelectorAll('.zk-tabs .tab-btn').forEach(btn => {{
    btn.addEventListener('click', () => {{
      if (btn.dataset.paidTab === 'true' && currentPlan === 'free') {{
        paidTabClickedOnFree = true;
        document.getElementById('zk-paywall-modal').classList.add('open');
        return;
      }}
      const target = btn.dataset.tab;
      document.querySelectorAll('.zk-tabs .tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      const pane = document.getElementById('tab-' + target);
      if (pane) pane.classList.add('active');
    }});
  }});

  // Тип segmented toggle buttons
  document.querySelectorAll('#zk-type-field .segmented-bar button').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('#zk-type-field .segmented-bar button').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('zk_type_value').value = btn.dataset.typeVal;
    }});
  }});

  // Наявність segmented toggle buttons
  document.querySelectorAll('#zk_availability_bar button').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('#zk_availability_bar button').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('zk_availability_val').value = btn.dataset.avail;
    }});
  }});

  // RU description checkbox
  document.getElementById('zk_desc_ru_cb').addEventListener('change', (e) => {{
    document.getElementById('zk_desc_ru_wrap').style.display = e.target.checked ? 'block' : 'none';
  }});

  // Wholesale prices checkbox (5 sibling rows OUTSIDE checkbox wrapper)
  document.getElementById('zk_wholesale_toggle').addEventListener('change', (e) => {{
    document.getElementById('zk_wholesale_section').style.display = e.target.checked ? 'block' : 'none';
  }});

  // Min order quantity link + live >= 2 validation
  const minOrderInput = document.getElementById('zk_min_order');
  const minOrderErr = document.getElementById('zk_min_order_err');
  document.getElementById('zk_min_order_link').addEventListener('click', () => {{
    minOrderClicked = true;
    document.getElementById('zk_min_order_wrap').style.display = 'block';
  }});
  minOrderInput.addEventListener('input', () => {{
    const raw = minOrderInput.value.trim();
    if (raw !== '' && Number(raw) < 2) {{
      minOrderErr.style.display = 'block';
      minOrderInput.setAttribute('aria-invalid', 'true');
    }} else {{
      minOrderErr.style.display = 'none';
      minOrderInput.removeAttribute('aria-invalid');
    }}
  }});

  // Folder modal (`📁 Коренева папка`)
  const folderModal = document.getElementById('zk-folder-modal');
  const folderList = document.getElementById('zk-folder-list');
  function bindFolderItems() {{
    folderList.querySelectorAll('button[data-folder-item]').forEach(btn => {{
      btn.onclick = () => {{
        folderList.querySelectorAll('button').forEach(b => b.classList.remove('selected'));
        btn.classList.add('selected');
        pendingFolder = btn.dataset.folderItem;
      }};
    }});
  }}
  bindFolderItems();

  document.getElementById('zk_folder_link').addEventListener('click', () => {{
    folderModal.classList.add('open');
  }});
  document.getElementById('zk-folder-create-toggle').addEventListener('click', () => {{
    document.getElementById('zk-folder-create-form').style.display = 'block';
  }});
  document.getElementById('zk-folder-create-save').addEventListener('click', () => {{
    const inp = document.getElementById('zk-folder-new-name');
    const name = inp.value.trim();
    if (!name) return;
    const li = document.createElement('li');
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.folderItem = name;
    b.textContent = '📁 ' + name;
    li.appendChild(b);
    folderList.appendChild(li);
    bindFolderItems();
    b.click();
    inp.value = '';
    document.getElementById('zk-folder-create-form').style.display = 'none';
  }});
  document.getElementById('zk-folder-cancel').addEventListener('click', () => {{
    folderModal.classList.remove('open');
  }});
  document.getElementById('zk-folder-confirm').addEventListener('click', () => {{
    if (pendingFolder) {{
      document.getElementById('zk_folder_value').value = pendingFolder;
      document.getElementById('zk_folder_link').textContent = '📁 ' + pendingFolder;
    }}
    folderModal.classList.remove('open');
  }});

  // Rubric & Dynamic Characteristics
  const dynSpecs = document.getElementById('zk-dynamic-specs');
  function selectRubric(value, label) {{
    document.getElementById('zk_rubric_value').value = value;
    const disp = document.getElementById('zk_rubric_display');
    disp.textContent = label;
    disp.style.display = 'block';
    document.getElementById('zk_rubric_required_msg').style.display = 'none';
    selectedRubricLabel = label;
    dynSpecs.innerHTML = '';
    const schema = ZK_SPEC_SCHEMAS[value];
    if (!schema) {{
      dynSpecs.innerHTML = '<p style="color:#64748b;font-size:13px;margin:0;">Оберіть рубрику вище...</p>';
      return;
    }}
    for (const f of schema) {{
      const wrap = document.createElement('div');
      wrap.className = 'field';
      const lbl = document.createElement('label');
      lbl.setAttribute('for', f.id);
      lbl.textContent = f.label + (f.required ? ' *' : '');
      wrap.appendChild(lbl);

      let ctrl;
      if (f.type === 'select') {{
        ctrl = document.createElement('select');
        const emptyOpt = document.createElement('option');
        emptyOpt.value = '';
        emptyOpt.textContent = '-- Оберіть значення --';
        ctrl.appendChild(emptyOpt);
        for (const optText of f.options) {{
          const o = document.createElement('option');
          o.value = optText;
          o.textContent = optText;
          ctrl.appendChild(o);
        }}
      }} else {{
        ctrl = document.createElement('input');
        ctrl.type = 'text';
        if (f.placeholder) ctrl.placeholder = f.placeholder;
      }}
      ctrl.id = f.id;
      ctrl.name = f.id;
      ctrl.dataset.specLabel = f.label;
      if (f.required) ctrl.required = true;
      wrap.appendChild(ctrl);
      dynSpecs.appendChild(wrap);
    }}
  }}

  // `Підібрати автоматично`
  document.getElementById('zk_auto_rubric_btn').addEventListener('click', () => {{
    const box = document.getElementById('zk_rubric_suggestions');
    if (autopickEmpty) {{
      box.innerHTML = '<div style="font-size:12px;color:#64748b;">Підходящих рубрик не знайдено</div>';
      box.style.display = 'block';
      return;
    }}
    box.innerHTML = '<div style="font-size:12px;font-weight:700;color:#0f766e;">Підібрані рубрики:</div>';
    const candidates = [
      {{ value: 'nfc_cards', label: 'Пластикові та NFC картки' }},
      {{ value: 'office_promo', label: 'Офісні та рекламні товари' }},
      {{ value: 'audio_headphones', label: 'Навушники та гарнітури' }}
    ];
    for (const c of candidates) {{
      const b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('data-rubric-option', c.value);
      b.textContent = c.label;
      b.addEventListener('click', () => {{
        selectRubric(c.value, c.label);
        box.style.display = 'none';
      }});
      box.appendChild(b);
    }}
    box.style.display = 'block';
  }});

  // Manual 3-level tree modal (`Вибрати рубрику`)
  const rubricModal = document.getElementById('zk-rubric-modal');
  const searchInput = document.getElementById('zk-rubric-modal-search');
  const searchBox = document.getElementById('zk-tree-search-results');
  const searchList = document.getElementById('zk-tree-search-list');
  const lvl1Box = document.getElementById('zk-tree-level-1');
  const lvl2Box = document.getElementById('zk-tree-level-2');
  const lvl2List = document.getElementById('zk-tree-level-2-list');
  const lvl3Box = document.getElementById('zk-tree-level-3');
  const lvl3List = document.getElementById('zk-tree-level-3-list');
  const rubricConfirmBtn = document.getElementById('zk-rubric-modal-confirm');

  document.getElementById('zk_manual_rubric_btn').addEventListener('click', () => {{
    pendingRubric = null;
    rubricPathTraversed = [];
    rubricConfirmBtn.disabled = true;
    searchInput.value = '';
    searchBox.style.display = 'none';
    lvl1Box.style.display = 'block';
    lvl2Box.style.display = 'none';
    lvl3Box.style.display = 'none';
    rubricModal.classList.add('open');
  }});

  document.getElementById('zk-rubric-modal-close').addEventListener('click', () => {{
    rubricModal.classList.remove('open');
  }});

  searchInput.addEventListener('input', () => {{
    const q = searchInput.value.trim().toLowerCase();
    if (!q) {{
      searchBox.style.display = 'none';
      lvl1Box.style.display = 'block';
      return;
    }}
    lvl1Box.style.display = 'none';
    lvl2Box.style.display = 'none';
    lvl3Box.style.display = 'none';
    searchList.innerHTML = '';
    searchBox.style.display = 'block';
    if (searchEmpty) {{
      searchList.innerHTML = '<li style="font-size:12px;color:#64748b;">Нічого не знайдено</li>';
      return;
    }}
    const allLeaves = Object.values(ZK_TREE_L3).flat();
    const matches = allLeaves.filter(item => item.label.toLowerCase().includes(q));
    if (!matches.length) {{
      searchList.innerHTML = '<li style="font-size:12px;color:#64748b;">Нічого не знайдено</li>';
      return;
    }}
    for (const leaf of matches) {{
      const li = document.createElement('li');
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.rubricNode = leaf.value;
      b.dataset.leaf = 'true';
      b.textContent = leaf.label;
      b.addEventListener('click', () => {{
        searchList.querySelectorAll('button').forEach(x => x.classList.remove('selected'));
        b.classList.add('selected');
        pendingRubric = leaf;
        rubricConfirmBtn.disabled = false;
      }});
      li.appendChild(b);
      searchList.appendChild(li);
    }}
  }});

  lvl1Box.querySelectorAll('button[data-rubric-node]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      const branch = btn.dataset.rubricNode;
      rubricPathTraversed = [btn.textContent.replace('›', '').trim()];
      pendingRubric = null;
      rubricConfirmBtn.disabled = true;
      lvl3Box.style.display = 'none';
      lvl3List.innerHTML = '';
      const l2Items = ZK_TREE_L2[branch] || [];
      lvl2List.innerHTML = '';
      for (const mid of l2Items) {{
        const li = document.createElement('li');
        const b = document.createElement('button');
        b.type = 'button';
        b.dataset.rubricNode = mid.id;
        b.dataset.leaf = 'false';
        b.textContent = mid.label + ' ›';
        b.addEventListener('click', () => {{
          lvl2List.querySelectorAll('button').forEach(x => x.classList.remove('selected'));
          b.classList.add('selected');
          rubricPathTraversed = [rubricPathTraversed[0], mid.label];
          pendingRubric = null;
          rubricConfirmBtn.disabled = true;
          const l3Items = ZK_TREE_L3[mid.id] || [];
          lvl3List.innerHTML = '';
          for (const leaf of l3Items) {{
            const li3 = document.createElement('li');
            const b3 = document.createElement('button');
            b3.type = 'button';
            b3.dataset.rubricNode = leaf.value;
            b3.dataset.leaf = 'true';
            b3.textContent = leaf.label;
            b3.addEventListener('click', () => {{
              lvl3List.querySelectorAll('button').forEach(x => x.classList.remove('selected'));
              b3.classList.add('selected');
              rubricPathTraversed = [rubricPathTraversed[0], mid.label, leaf.label];
              pendingRubric = leaf;
              rubricConfirmBtn.disabled = false;
            }});
            li3.appendChild(b3);
            lvl3List.appendChild(li3);
          }}
          lvl3Box.style.display = 'block';
        }});
        li.appendChild(b);
        lvl2List.appendChild(li);
      }}
      lvl2Box.style.display = 'block';
    }});
  }});

  rubricConfirmBtn.addEventListener('click', () => {{
    if (pendingRubric) {{
      selectRubric(pendingRubric.value, pendingRubric.label);
      rubricModal.classList.remove('open');
    }}
  }});

  // Related search
  document.getElementById('zk_related_search').addEventListener('input', (e) => {{
    const q = e.target.value.toLowerCase().trim();
    document.querySelectorAll('#zk_related_results .related-item').forEach(item => {{
      const txt = item.textContent.toLowerCase();
      item.style.display = !q || txt.includes(q) ? 'flex' : 'none';
    }});
  }});

  // Photo preview
  const zkPhotos = document.getElementById('zk_photos');
  zkPhotos.addEventListener('change', () => {{
    const names = Array.from(zkPhotos.files || []).map(f => f.name);
    document.getElementById('zk-photo-preview').textContent = names.length ? `${{names.length}} фото: ${{names.join(', ')}}` : 'Файли не обрано';
  }});

  function submitZakupka(mode) {{
    const errBox = document.getElementById('zk-error-box');
    const okBanner = document.getElementById('save-success-banner');
    const errors = [];
    document.querySelectorAll('[aria-invalid="true"]').forEach(el => {{
      el.removeAttribute('aria-invalid');
      el.classList.remove('is-invalid');
    }});

    const typeVal = document.getElementById('zk_type_value').value;
    if (!typeVal) {{
      errors.push("Оберіть 'Тип' (Товар або Послуга)");
    }}

    const titleUk = document.getElementById('zk_title_uk');
    if (!titleUk.value.trim()) {{
      titleUk.setAttribute('aria-invalid', 'true');
      titleUk.classList.add('is-invalid');
      errors.push("Поле 'Назва (ua)' є обов'язковим");
    }}

    const titleRu = document.getElementById('zk_title_ru');
    if (!titleRu.value.trim()) {{
      titleRu.setAttribute('aria-invalid', 'true');
      titleRu.classList.add('is-invalid');
      errors.push("Поле 'Назва (ru)' є обов'язковим");
    }} else if (ZK_UK_CHAR_RX.test(titleRu.value)) {{
      titleRu.setAttribute('aria-invalid', 'true');
      titleRu.classList.add('is-invalid');
      errors.push("Назва (ru): Допускається заповнення поля тільки російською мовою");
    }}

    const descRuCb = document.getElementById('zk_desc_ru_cb');
    const descRuEl = document.getElementById('zk_desc_ru');
    if (descRuCb.checked && ZK_UK_CHAR_RX.test(descRuEl.innerText || '')) {{
      errors.push("Опис (російською мовою): Допускається заповнення поля тільки російською мовою");
    }}

    const priceEl = document.getElementById('zk_price');
    if (!priceEl.value.trim() || Number(priceEl.value) <= 0) {{
      priceEl.setAttribute('aria-invalid', 'true');
      priceEl.classList.add('is-invalid');
      errors.push("Поле 'Ціна' є обов'язковим");
    }}

    // Enforce Zakupka real Minimum Order >= 2 rule!
    const minOrderRaw = minOrderInput.value.trim();
    if (minOrderRaw !== '' && Number(minOrderRaw) < 2) {{
      minOrderInput.setAttribute('aria-invalid', 'true');
      minOrderInput.classList.add('is-invalid');
      minOrderErr.style.display = 'block';
      errors.push("Мінімальне замовлення: Значення має бути не менше 2");
    }}

    const rubricVal = document.getElementById('zk_rubric_value').value;
    if (!rubricVal) {{
      document.getElementById('zk_rubric_required_msg').style.display = 'block';
      errors.push("Поле 'Рубрика в каталозі Zakupka.com' є обов'язковим");
    }}

    const availVal = document.getElementById('zk_availability_val').value;
    if (!availVal) {{
      errors.push("Поле 'Наявність' є обов'язковим");
    }}

    dynSpecs.querySelectorAll('[required]').forEach(el => {{
      if (!String(el.value || '').trim()) {{
        el.setAttribute('aria-invalid', 'true');
        el.classList.add('is-invalid');
        errors.push(`Обов'язкова характеристика '${{el.dataset.specLabel || el.name}}' не заповнена`);
      }}
    }});

    if (errors.length > 0) {{
      errBox.textContent = errors.join(' | ');
      errBox.style.display = 'block';
      okBanner.style.display = 'none';
      return;
    }}

    errBox.textContent = '';
    errBox.style.display = 'none';

    const specs = {{}};
    dynSpecs.querySelectorAll('[data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});

    const wholesaleTiers = [];
    if (document.getElementById('zk_wholesale_toggle').checked) {{
      document.querySelectorAll('#zk_wholesale_rows .zk-ws-row').forEach(row => {{
        const p = row.querySelector('.ws-price').value.trim();
        const q = row.querySelector('.ws-qty').value.trim();
        if (p && q) wholesaleTiers.push({{ price: Number(p), min_qty: Number(q) }});
      }});
    }}

    const relatedItems = Array.from(document.querySelectorAll('#zk_related_results input[type="checkbox"]:checked')).map(cb => cb.value);

    const payload = {{
      marketplace: 'zakupka',
      plan: currentPlan,
      paid_tab_clicked_on_free: paidTabClickedOnFree,
      saved_as: mode,
      sidebar_search: document.getElementById('zk_sidebar_search').value,
      product_type: typeVal,
      sku: document.getElementById('zk_sku').value.trim(),
      title_uk: titleUk.value.trim(),
      title_ru: titleRu.value.trim(),
      description_uk: document.getElementById('zk_desc_uk').innerHTML.trim(),
      description_ru_checked: descRuCb.checked,
      description_ru: descRuEl.innerHTML.trim(),
      keywords: document.getElementById('zk_keywords').value.trim(),
      price: Number(priceEl.value),
      markup: document.getElementById('zk_markup').value.trim(),
      min_order_clicked: minOrderClicked,
      min_order_qty: minOrderRaw,
      wholesale_prices: wholesaleTiers,
      rubric: rubricVal,
      rubric_label: selectedRubricLabel,
      rubric_path: rubricPathTraversed,
      specs: specs,
      folder_group: document.getElementById('zk_folder_value').value,
      availability: availVal,
      stock_quantity: document.getElementById('zk_stock_qty').value.trim(),
      photos: Array.from(zkPhotos.files || []).map(f => f.name),
      additional: {{
        gtin: document.getElementById('zk_gtin').value.trim(),
        mpn: document.getElementById('zk_mpn').value.trim(),
        length_cm: document.getElementById('zk_length').value.trim(),
        width_cm: document.getElementById('zk_width').value.trim(),
        height_cm: document.getElementById('zk_height').value.trim(),
        weight_kg: document.getElementById('zk_weight').value.trim(),
        packaging_type: document.getElementById('zk_packaging').value
      }},
      meta: {{
        title: document.getElementById('zk_meta_title').value.trim(),
        description: document.getElementById('zk_meta_desc').value.trim(),
        keywords: document.getElementById('zk_meta_keywords').value.trim()
      }},
      instruction: document.getElementById('zk_instruction').value.trim(),
      related_items: relatedItems
    }};

    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    okBanner.style.display = 'block';
    window.location.hash = '#saved';
  }}

  document.getElementById('zk_save_only').addEventListener('click', () => submitZakupka('draft'));
  document.getElementById('zk_save_close').addEventListener('click', () => submitZakupka('publish'));
</script>
</body>
</html>"""


def _bigl_sandbox() -> str:
    return _prom_sandbox().replace(
        "Prom.ua Кабінет продавця — Нова позиція",
        "Bigl.ua Кабінет продавця — Нова позиція",
    ).replace(
        "SANDBOX · PROM.UA",
        "SANDBOX · BIGL.UA",
    ).replace(
        "marketplace: 'prom'",
        "marketplace: 'bigl'",
    )


def _alien_shop_sandbox() -> str:
    """
    AlienShop v3.0 Self-Learning Sandbox:
    - Completely obfuscated field names (`fld_x99_ua`, `fld_x99_ru`, `cost_uah_val`)
    - NO labels, NO placeholders, NO standard attributes matching heuristic rules
    - Pure inline red `color: rgb(220, 38, 38)` validation messages (NO `.error` class, NO `role="alert"`, NO `aria-invalid`)
    """
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>AlienShop Custom CMS — Новий запис (v3.0 Self-Learning Sandbox)</title>
  {_SHARED_CSS}
</head>
<body>
<div class="shell" style="max-width: 780px;">
  <div class="topbar" style="background: linear-gradient(135deg, #4338ca, #7c3aed);">
    <h1>AlienShop CMS — Новий запис каталогу</h1>
    <span class="badge">SANDBOX · ALIEN_SHOP v3.0</span>
  </div>

  <form id="alien-form" onsubmit="return false;" novalidate>
    <div class="panel">
      <h2>Параметри запису</h2>

      <div class="field">
        <div style="font-size:13px;font-weight:600;color:#334155;margin-bottom:5px;">Реквізит #1</div>
        <input type="text" id="x99_field_ua" name="fld_x99_ua" autocomplete="off">
        <div id="err_x99_ua" style="display:none;color:rgb(220, 38, 38);font-size:12.5px;font-weight:600;margin-top:4px;"></div>
      </div>

      <div class="field">
        <div style="font-size:13px;font-weight:600;color:#334155;margin-bottom:5px;">Реквізит #2</div>
        <input type="text" id="x99_field_ru" name="fld_x99_ru" autocomplete="off">
        <div id="err_x99_ru" style="display:none;color:rgb(220, 38, 38);font-size:12.5px;font-weight:600;margin-top:4px;"></div>
      </div>

      <div class="field">
        <div style="font-size:13px;font-weight:600;color:#334155;margin-bottom:5px;">Показник #3</div>
        <input type="number" id="x99_field_cost" name="cost_uah_val" step="0.01" autocomplete="off">
        <div id="err_cost_uah" style="display:none;color:rgb(220, 38, 38);font-size:12.5px;font-weight:600;margin-top:4px;"></div>
      </div>

      <div class="actions">
        <button type="button" id="alien_save_btn" class="btn btn-publish" style="background:#7c3aed;">Зберегти запис</button>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Запис успішно збережено в AlienShop CMS!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const ALIEN_UK_RX = /[\\u0456\\u0457\\u0454\\u0491\\u0406\\u0407\\u0404\\u0490]/;

  function setInlineErr(inp, errDiv, msg) {{
    if (msg) {{
      errDiv.textContent = msg;
      errDiv.style.display = 'block';
      inp.style.borderColor = 'rgb(220, 38, 38)';
    }} else {{
      errDiv.textContent = '';
      errDiv.style.display = 'none';
      inp.style.borderColor = '#cbd5e1';
    }}
  }}

  document.getElementById('alien_save_btn').addEventListener('click', () => {{
    const inpUa = document.getElementById('x99_field_ua');
    const inpRu = document.getElementById('x99_field_ru');
    const inpCost = document.getElementById('x99_field_cost');

    const errUa = document.getElementById('err_x99_ua');
    const errRu = document.getElementById('err_x99_ru');
    const errCost = document.getElementById('err_cost_uah');
    const okBanner = document.getElementById('save-success-banner');

    let bad = false;

    const uaVal = inpUa.value.trim();
    if (!uaVal) {{
      setInlineErr(inpUa, errUa, 'Поле fld_x99_ua обовʼязкове: введіть українську назву товару');
      bad = true;
    }} else {{
      setInlineErr(inpUa, errUa, '');
    }}

    const ruVal = inpRu.value.trim();
    if (!ruVal) {{
      setInlineErr(inpRu, errRu, 'Поле fld_x99_ru обовʼязкове: введіть російську назву товару');
      bad = true;
    }} else if (ALIEN_UK_RX.test(ruVal)) {{
      setInlineErr(inpRu, errRu, 'Поле fld_x99_ru допускає тільки російську мову');
      bad = true;
    }} else {{
      setInlineErr(inpRu, errRu, '');
    }}

    const costRaw = inpCost.value.trim();
    if (!costRaw || Number(costRaw) <= 0) {{
      setInlineErr(inpCost, errCost, 'Поле cost_uah_val обовʼязкове: вкажіть ціну в гривнях більше 0');
      bad = true;
    }} else {{
      setInlineErr(inpCost, errCost, '');
    }}

    if (bad) {{
      okBanner.style.display = 'none';
      return;
    }}

    const payload = {{
      marketplace: 'alien_shop',
      fld_x99_ua: uaVal,
      fld_x99_ru: ruVal,
      cost_uah_val: Number(costRaw)
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    okBanner.style.display = 'block';
    window.location.hash = '#saved';
  }});
</script>
</body>
</html>"""


def _shafa_sandbox() -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <title>Shafa.ua — Додати товар (Sandbox)</title>
  {_SHARED_CSS}
  <style>
    .tag-chips-box {{
      display: flex; flex-wrap: wrap; gap: 6px; padding: 8px;
      border: 1px solid #cbd5e1; border-radius: 8px; background: #fff;
      min-height: 44px; align-items: center;
    }}
    .tag-chip {{
      display: inline-flex; align-items: center; gap: 5px;
      background: #fce7f3; color: #9d174d; border: 1px solid #f9a8d4;
      border-radius: 999px; padding: 3px 10px; font-size: 12.5px; font-weight: 600;
    }}
    .tag-chip button {{
      border: none; background: transparent; color: #9d174d; cursor: pointer;
      font-weight: 700; padding: 0 2px; font-size: 13px; line-height: 1;
    }}
    .tag-counter {{
      font-size: 12px; color: #64748b; margin-top: 5px; display: flex; justify-content: space-between;
    }}
  </style>
</head>
<body>
<div class="shell">
  <div class="topbar" style="background: linear-gradient(135deg, #be185d, #7e22ce);">
    <h1>Shafa.ua — Додати новий товар</h1>
    <span class="badge">SANDBOX · SHAFA.UA</span>
  </div>

  <div id="shafa-error-box" class="error-banner shafa-validation-error" role="alert"></div>

  <form id="shafa-form" onsubmit="return false;">
    <div class="grid">
      <div>
        <div class="panel">
          <h2>1. Назва, категорія та опис</h2>
          <div class="field">
            <label for="shafa-title">Назва товару *</label>
            <input type="text" id="shafa-title" name="title" required placeholder="Наприклад: NFC картка для відгуків Google">
          </div>
          <div class="field">
            <label for="shafa-category">Категорія Shafa.ua *</label>
            <select id="shafa-category" name="category">
              <option value="">-- Оберіть категорію --</option>
              <option value="Одяг / Жіночий одяг">Одяг / Жіночий одяг</option>
              <option value="Одяг / Чоловічий одяг">Одяг / Чоловічий одяг</option>
              <option value="Взуття / Кросівки та кеди">Взуття / Кросівки та кеди</option>
              <option value="Аксесуари / Аксесуари для телефонів та гаджетів">Аксесуари / Аксесуари для телефонів та гаджетів</option>
              <option value="Електроніка / Аксесуари для комп'ютерів і ноутбуків">Електроніка / Аксесуари для комп'ютерів і ноутбуків</option>
              <option value="Краса та здоров'я / Косметика">Краса та здоров'я / Косметика</option>
              <option value="Дім / Товари для дому та бізнесу">Дім / Товари для дому та бізнесу</option>
              <option value="Інше">Інше</option>
            </select>
          </div>
          <div class="field">
            <label for="shafa-description">Опис товару (чистий текст без HTML)</label>
            <textarea id="shafa-description" name="description" rows="7" placeholder="Опишіть товар, матеріал, переваги..."></textarea>
          </div>
          <div class="field">
            <label for="shafa-keywords-input">Ключові слова / теги пошуку (20–30 тегів через кому)</label>
            <input type="text" id="shafa-keywords-input" name="keywords" placeholder="Введіть теги через кому або натисніть Enter...">
            <div id="shafa-tags-chips" class="tag-chips-box" style="margin-top:8px;"></div>
            <div class="tag-counter">
              <span>Підтримується до 30 унікальних пошукових тегів (UK + RU)</span>
              <strong id="shafa-tags-counter">0 / 30 тегів</strong>
            </div>
          </div>
        </div>

        <div class="panel" id="shafa-params-section" data-section="specs">
          <h2>2. Характеристики товару</h2>
          <div class="row-2">
            <div class="field">
              <label for="shafa-brand">Бренд</label>
              <input type="text" id="shafa-brand" name="brand" data-spec-label="Бренд" placeholder="Наприклад: Zara, Baseus або Інше">
            </div>
            <div class="field">
              <label for="shafa-condition">Стан *</label>
              <select id="shafa-condition" name="condition" data-spec-label="Стан">
                <option value="">-- Оберіть стан --</option>
                <option value="Новий">Новий</option>
                <option value="Ідеальний">Ідеальний</option>
                <option value="Дуже хороший">Дуже хороший</option>
                <option value="Хороший">Хороший</option>
                <option value="Вживаний">Вживаний</option>
              </select>
            </div>
          </div>
          <div class="row-2">
            <div class="field">
              <label for="shafa-color">Колір</label>
              <select id="shafa-color" name="color" data-spec-label="Колір">
                <option value="">-- Оберіть колір --</option>
                <option value="Чорний">Чорний</option>
                <option value="Білий">Білий</option>
                <option value="Синій">Синій</option>
                <option value="Сірий">Сірий</option>
                <option value="Червоний">Червоний</option>
                <option value="Зелений">Зелений</option>
                <option value="Рожевий">Рожевий</option>
                <option value="Бежевий">Бежевий</option>
                <option value="Жовтий">Жовтий</option>
              </select>
            </div>
            <div class="field">
              <label for="shafa-size">Розмір</label>
              <input type="text" id="shafa-size" name="size" data-spec-label="Розмір" placeholder="One Size / S / M / L / 42">
            </div>
          </div>
        </div>
      </div>

      <div>
        <div class="panel">
          <h2>Ціна та артикул</h2>
          <div class="field">
            <label for="shafa-price">Ціна, грн *</label>
            <input type="number" id="shafa-price" name="price" step="1" placeholder="0">
          </div>
          <div class="field">
            <label for="shafa-sku">Артикул (необов'язково)</label>
            <input type="text" id="shafa-sku" name="sku" placeholder="SKU">
          </div>
        </div>

        <div class="panel">
          <h2>Фотографії товару (до 10 фото)</h2>
          <div class="field">
            <label for="shafa-photos">Завантажити фото</label>
            <input type="file" id="shafa-photos" name="photos" multiple accept="image/*">
            <div id="shafa-photo-preview" class="photo-list">Файли не обрано</div>
          </div>
        </div>

        <div class="panel">
          <div class="actions">
            <button type="button" id="shafa-save-draft" class="btn btn-draft" data-save-mode="draft">Чернетка</button>
            <button type="button" id="shafa-publish" class="btn btn-publish" style="background:#be185d;" data-save-mode="publish">Опублікувати</button>
          </div>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner">
    <strong>✅ Товар успішно збережено на Shafa.ua!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const shafaPhotos = document.getElementById('shafa-photos');
  const kwInput = document.getElementById('shafa-keywords-input');
  const chipsBox = document.getElementById('shafa-tags-chips');
  const counterEl = document.getElementById('shafa-tags-counter');
  let shafaTags = [];

  shafaPhotos.addEventListener('change', () => {{
    const names = Array.from(shafaPhotos.files || []).map(f => f.name);
    document.getElementById('shafa-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  function renderShafaTags() {{
    chipsBox.innerHTML = '';
    for (const tag of shafaTags) {{
      const chip = document.createElement('span');
      chip.className = 'tag-chip';
      chip.textContent = tag;
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.textContent = '×';
      rm.addEventListener('click', () => {{
        shafaTags = shafaTags.filter(t => t !== tag);
        renderShafaTags();
      }});
      chip.appendChild(rm);
      chipsBox.appendChild(chip);
    }}
    counterEl.textContent = `${{shafaTags.length}} / 30 тегів`;
  }}

  function ingestTagString(rawStr) {{
    const parts = String(rawStr || '').split(/[,;\\n]+/).map(s => s.trim().toLowerCase()).filter(Boolean);
    for (const p of parts) {{
      if (shafaTags.length >= 30) break;
      if (!shafaTags.includes(p)) shafaTags.push(p);
    }}
    renderShafaTags();
  }}

  kwInput.addEventListener('keydown', (e) => {{
    if (e.key === 'Enter') {{
      e.preventDefault();
      ingestTagString(kwInput.value);
      kwInput.value = '';
    }}
  }});
  kwInput.addEventListener('change', () => {{
    if (kwInput.value.trim()) {{
      ingestTagString(kwInput.value);
    }}
  }});
  kwInput.addEventListener('blur', () => {{
    if (kwInput.value.trim()) {{
      ingestTagString(kwInput.value);
    }}
  }});

  function submitShafa(mode) {{
    if (kwInput.value.trim()) {{
      ingestTagString(kwInput.value);
    }}
    const errBox = document.getElementById('shafa-error-box');
    const titleEl = document.getElementById('shafa-title');
    const priceEl = document.getElementById('shafa-price');
    const errors = [];

    document.querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute('aria-invalid'));

    if (!titleEl.value.trim()) {{
      titleEl.setAttribute('aria-invalid', 'true');
      errors.push("Поле 'Назва товару' є обов'язковим");
    }}
    if (!priceEl.value.trim() || Number(priceEl.value) <= 0) {{
      priceEl.setAttribute('aria-invalid', 'true');
      errors.push("Поле 'Ціна' є обов'язковим");
    }}

    if (errors.length > 0) {{
      errBox.textContent = errors.join(' | ');
      errBox.style.display = 'block';
      document.getElementById('save-success-banner').style.display = 'none';
      return;
    }}
    errBox.style.display = 'none';

    const specs = {{}};
    document.querySelectorAll('#shafa-params-section [data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});

    const payload = {{
      marketplace: 'shafa',
      saved_as: mode,
      title_uk: titleEl.value.trim(),
      sku: document.getElementById('shafa-sku').value.trim(),
      price: Number(priceEl.value),
      category: document.getElementById('shafa-category').value,
      brand: document.getElementById('shafa-brand').value.trim(),
      condition: document.getElementById('shafa-condition').value,
      color: document.getElementById('shafa-color').value,
      size: document.getElementById('shafa-size').value.trim(),
      description: document.getElementById('shafa-description').value.trim(),
      keywords_list: shafaTags,
      keywords_count: shafaTags.length,
      keywords: shafaTags.join(', '),
      photos: Array.from(shafaPhotos.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    document.getElementById('save-success-banner').style.display = 'block';
  }}

  document.getElementById('shafa-save-draft').addEventListener('click', () => submitShafa('draft'));
  document.getElementById('shafa-publish').addEventListener('click', () => submitShafa('publish'));
</script>
</body>
</html>"""


def get_sandbox_html(marketplace: str) -> str:
    """Returns full interactive seller cabinet HTML for the requested marketplace."""
    mp = (marketplace or "prom").strip().lower()
    if mp == "rozetka":
        return _rozetka_sandbox()
    if mp == "prom":
        return _prom_sandbox()
    if mp == "olx":
        return _olx_sandbox()
    if mp == "shafa":
        return _shafa_sandbox()
    if mp == "zakupka":
        return _zakupka_sandbox()
    if mp == "bigl":
        return _bigl_sandbox()
    if mp in ("alien_shop", "alien"):
        return _alien_shop_sandbox()
    return _horoshop_sandbox()
