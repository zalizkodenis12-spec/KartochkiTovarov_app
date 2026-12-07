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
      keywords: '',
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
<title>Zakupka.com — Кабінет продавця · Додати товар (Sandbox)</title>
{_SHARED_CSS}
</head>
<body>
<div class="wrap">
  <div class="topbar" style="background:#0f766e;">
    <span>Zakupka.com — Додавання товару в каталог</span>
    <span class="badge">SANDBOX · ZAKUPKA.COM</span>
  </div>

  <form id="zk-form" novalidate>
    <div class="grid">
      <div>
        <div class="card">
          <h3>Основні відомості про товар</h3>
          <div class="field">
            <label for="zk_title_uk">Назва товару (укр) *</label>
            <input type="text" id="zk_title_uk" name="product[name_uk]" required placeholder="Назва українською">
          </div>
          <div class="field">
            <label for="zk_title_ru">Назва товару (рос)</label>
            <input type="text" id="zk_title_ru" name="product[name_ru]" placeholder="Название на русском">
          </div>
          <div class="row2">
            <div class="field">
              <label for="zk_sku">Код / Артикул (SKU)</label>
              <input type="text" id="zk_sku" name="product[sku]" placeholder="ART-001">
            </div>
            <div class="field">
              <label for="zk_brand">Виробник / Бренд</label>
              <input type="text" id="zk_brand" name="product[brand]" placeholder="Назва бренду">
            </div>
          </div>
          <div class="field">
            <label for="zk_category">Категорія товару</label>
            <select id="zk_category" name="product[category]">
              <option value="">-- Оберіть категорію --</option>
              <option value="NFC картки та візитки">NFC картки та візитки</option>
              <option value="Навушники та гарнітури">Навушники та гарнітури</option>
              <option value="Павербанки та зарядки">Павербанки та зарядки</option>
              <option value="Електроніка та аксесуари">Електроніка та аксесуари</option>
            </select>
          </div>
        </div>

        <div class="card">
          <h3>Опис та SEO-ключі</h3>
          <div class="field">
            <label for="zk_desc">Детальний опис товару</label>
            <textarea id="zk_desc" name="product[description]" rows="5" placeholder="Опис товару..."></textarea>
          </div>
          <div class="field">
            <label for="zk_keywords">Ключові слова (теги пошуку)</label>
            <input type="text" id="zk_keywords" name="product[keywords]" placeholder="ключові слова через кому">
          </div>
        </div>

        <div class="card">
          <h3>Характеристики товару</h3>
          <div id="zk-specs-box">
            <div class="row2">
              <div class="field">
                <label for="zk_spec_color">Колір</label>
                <input type="text" id="zk_spec_color" data-spec-label="Колір" placeholder="Чорний / Білий">
              </div>
              <div class="field">
                <label for="zk_spec_material">Матеріал</label>
                <input type="text" id="zk_spec_material" data-spec-label="Матеріал" placeholder="Пластик / Метал / ПВХ">
              </div>
            </div>
            <div class="row2">
              <div class="field">
                <label for="zk_spec_country">Країна виробник</label>
                <input type="text" id="zk_spec_country" data-spec-label="Країна виробник" placeholder="Україна / Китай">
              </div>
              <div class="field">
                <label for="zk_spec_warranty">Гарантія</label>
                <input type="text" id="zk_spec_warranty" data-spec-label="Гарантія" placeholder="12 місяців">
              </div>
            </div>
          </div>
        </div>
      </div>

      <div>
        <div class="card">
          <h3>Ціна та наявність</h3>
          <div class="field">
            <label for="zk_price">Ціна, грн</label>
            <input type="number" id="zk_price" name="product[price]" step="0.01" placeholder="0">
          </div>
          <div class="field">
            <label for="zk_stock">Статус наявності</label>
            <select id="zk_stock" name="product[stock]">
              <option value="in_stock">В наявності</option>
              <option value="out_of_stock">Немає в наявності</option>
            </select>
          </div>
        </div>

        <div class="card">
          <h3>Фотографії товару</h3>
          <div class="field">
            <label for="zk_photos">Завантажити фото</label>
            <input type="file" id="zk_photos" name="photos[]" multiple accept="image/*">
            <div id="zk-photo-preview" style="margin-top:8px;font-size:12px;color:#64748b;">Файли не обрано</div>
          </div>
        </div>

        <div id="zk-error-box" class="error-box"></div>

        <div class="actions">
          <button type="button" id="zk_save_draft" class="btn btn-draft" data-save-mode="draft">Зберегти чернетку</button>
          <button type="button" id="zk_publish" class="btn btn-publish" style="background:#0f766e;" data-save-mode="publish">Опублікувати на Zakupka</button>
        </div>
      </div>
    </div>
  </form>

  <div id="save-success-banner" class="success-banner">
    <strong>✓ Товар успішно збережено на Zakupka.com!</strong>
    <pre id="submitted-payload"></pre>
  </div>
</div>

<script>
  const zkPhotos = document.getElementById('zk_photos');
  zkPhotos.addEventListener('change', () => {{
    const names = Array.from(zkPhotos.files || []).map(f => f.name);
    document.getElementById('zk-photo-preview').textContent = names.length ? names.join(', ') : 'Файли не обрано';
  }});

  function submitZakupka(mode) {{
    const errBox = document.getElementById('zk-error-box');
    const titleEl = document.getElementById('zk_title_uk');
    if (!titleEl.value.trim()) {{
      titleEl.setAttribute('aria-invalid', 'true');
      errBox.textContent = "Поле 'Назва товару (укр)' є обов'язковим";
      errBox.style.display = 'block';
      return;
    }}
    errBox.style.display = 'none';
    const specs = {{}};
    document.querySelectorAll('#zk-specs-box [data-spec-label]').forEach(el => {{
      const v = String(el.value || '').trim();
      if (v) specs[el.dataset.specLabel] = v;
    }});
    const payload = {{
      marketplace: 'zakupka',
      saved_as: mode,
      title_uk: titleEl.value.trim(),
      title_ru: document.getElementById('zk_title_ru').value.trim(),
      sku: document.getElementById('zk_sku').value.trim(),
      brand: document.getElementById('zk_brand').value.trim(),
      category: document.getElementById('zk_category').value,
      price: document.getElementById('zk_price').value.trim(),
      in_stock: document.getElementById('zk_stock').value === 'in_stock',
      description: document.getElementById('zk_desc').value.trim(),
      keywords: document.getElementById('zk_keywords').value.trim(),
      photos: Array.from(zkPhotos.files || []).map(f => f.name),
      specs: specs
    }};
    document.getElementById('submitted-payload').textContent = JSON.stringify(payload, null, 2);
    document.getElementById('save-success-banner').style.display = 'block';
  }}

  document.getElementById('zk_save_draft').addEventListener('click', () => submitZakupka('draft'));
  document.getElementById('zk_publish').addEventListener('click', () => submitZakupka('publish'));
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


def get_sandbox_html(marketplace: str) -> str:
    """Returns full interactive seller cabinet HTML for the requested marketplace."""
    mp = (marketplace or "prom").strip().lower()
    if mp == "rozetka":
        return _rozetka_sandbox()
    if mp == "prom":
        return _prom_sandbox()
    if mp == "olx":
        return _olx_sandbox()
    if mp == "zakupka":
        return _zakupka_sandbox()
    if mp == "bigl":
        return _bigl_sandbox()
    return _horoshop_sandbox()
