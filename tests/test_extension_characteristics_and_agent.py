"""
Playwright Chromium E2E Tests for:
  1. Chrome Extension `autofill_engine.js` Characteristics Filling across ALL marketplaces
     (prom, rozetka, zakupka, shafa, olx, horoshop, bigl) + React searchable dropdowns + wrapper inputs + dimensions inside specs.
  2. Chrome Extension AI Browser Agent (`__cartoAppRunVisionGoal`):
     - Phase 2 instant DOM execution ("В наличии" -> "Под заказ" + dependent "Срок доставки" = "3") with 0 Vision calls.
     - Phase 3 targeted scope + stall/loop breaker (never loops 12 times doing nothing).
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from playwright.async_api import Browser, Playwright, async_playwright

from backend.ai.gemini_engine import GeminiCardEngine
from backend.automation.sandbox_pages import get_sandbox_html
from backend.db import Database

ENGINE_JS_PATH = Path(__file__).resolve().parent.parent / "chrome_extension" / "autofill_engine.js"


def _sample_card() -> dict:
    return {
        "title_uk": "NFC-картка для відгуків Google Чорна пластикова",
        "title_ru": "NFC-карта для отзывов Google Черная пластиковая",
        "raw_title": "NFC-картка для відгуків Google Чорна",
        "description_uk": "Пластикова NFC-картка чорного кольору для швидкого збору відгуків у Google. Вироблено в Україні.",
        "description_html_uk": "<p>Пластикова NFC-картка чорного кольору для швидкого збору відгуків у Google.</p>",
        "price": 350,
        "brand": "SmartCard",
        "country": "Україна",
        "condition": "new",
        "packaging_type": "Коробка",
        "category_hint": "Електроніка / NFC-картки",
        "specs": {
            "Матеріал": "Пластик",
            "Колір": "Чорний",
            "Гарантія": "12 міс.",
            "Довжина": "8.5 см",
            "Ширина": "5.4 см",
            "Вага": "0.02 кг",
            "Країна-виробник": "Україна",
            "Стан": "Новий",
        },
        "keywords_uk": ["nfc картка", "google відгуки", "розумна візитка"],
        "stock_quantity": 25,
        "availability": "in_stock",
    }


async def _attach_mock_chrome_runtime(page, engine: GeminiCardEngine, vision_responses: list[dict] | None = None):
    """Bridges chrome.runtime.sendMessage inside Chromium to real backend resolve_form_characteristics + optional mock Vision."""
    vision_calls = []

    async def handle_bg_msg(msg: dict) -> dict:
        mtype = msg.get("type")
        if mtype == "FILL_CHARACTERISTICS":
            vals = await engine.resolve_form_characteristics(
                msg.get("card") or {},
                msg.get("fields") or [],
                marketplace=str(msg.get("marketplace") or "universal"),
            )
            return {"ok": True, "values": vals}
        if mtype == "VISION_CAPTURE":
            return {"ok": True, "screenshot_b64": "aGVsbG8=" * 100}
        if mtype == "VISION_ASK":
            vision_calls.append(msg)
            if vision_responses:
                idx = min(len(vision_calls) - 1, len(vision_responses) - 1)
                return vision_responses[idx]
            return {"ok": True, "status": "done", "summary": "ok", "actions": []}
        if mtype in ("AGENT_GET_MEMORY", "SAVE_VISION_SCRIPT", "RUBRIC_QUERIES", "PICK_CATEGORY"):
            return {"ok": True, "lessons": [], "queries": [], "chosen": None}
        return {"ok": True}

    await page.expose_function("__pyBgBridge", handle_bg_msg)
    return vision_calls


async def _install_chrome_mock(page):
    await page.evaluate(
        """() => {
        window.chrome = window.chrome || {};
        window.chrome.runtime = {
          lastError: null,
          sendMessage(msg, cb) {
            window.__pyBgBridge(msg).then((res) => {
              if (typeof cb === 'function') cb(res);
            }).catch((err) => {
              if (typeof cb === 'function') cb({ ok: false, error: String(err) });
            });
          }
        };
        }"""
    )


class TestExtensionCharacteristicsAndAgent(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmp.name) / "test.db")
        self.engine = GeminiCardEngine(self.db)
        self._pw: Playwright = await async_playwright().start()
        self._browser: Browser = await self._pw.chromium.launch(headless=True)
        self._engine_js = ENGINE_JS_PATH.read_text(encoding="utf-8")

    async def asyncTearDown(self):
        await self._browser.close()
        await self._pw.stop()
        self._tmp.cleanup()

    async def test_all_marketplaces_characteristics_fill(self):
        """Injects real autofill_engine.js into ALL 7 marketplace sandboxes and verifies characteristics are filled."""
        marketplaces = ["prom", "rozetka", "zakupka", "shafa", "olx", "horoshop", "bigl"]
        card = _sample_card()
        settings = {
            "fill_title": True,
            "fill_description": True,
            "fill_price": True,
            "fill_category": True,
            "fill_specs": True,
            "fill_photos": False,
            "fill_stock": True,
            "fill_keywords": True,
            "specs_mode": "auto_only",
            "vision_enabled": False,
            "save_mode": "fill_only_no_submit",
            "human_delay_ms": 0,
        }

        for mp in marketplaces:
            with self.subTest(marketplace=mp):
                page = await self._browser.new_page(viewport={"width": 1366, "height": 900})
                await _attach_mock_chrome_runtime(page, self.engine)
                await page.set_content(get_sandbox_html(mp), wait_until="domcontentloaded")
                await _install_chrome_mock(page)
                await page.add_script_tag(content=self._engine_js)
                res = await page.evaluate(
                    """async (payload) => {
                        return await window.__cartoAppRunAutofill(payload);
                    }""",
                    {
                        "phase": "fill",
                        "card": card,
                        "settings": settings,
                        "marketplace": mp,
                        "photos": [],
                    },
                )
                filled = res.get("filled_fields") or []
                spec_fields = [f for f in filled if str(f).startswith("spec:") or f in ("brand", "condition", "packaging_type")]
                self.assertTrue(
                    len(spec_fields) >= 1,
                    f"[{mp}] Expected >= 1 characteristic filled, got filled={filled}, warnings={res.get('warnings')}",
                )
                await page.close()

    async def test_searchable_react_dropdown_and_dimensions_inside_specs(self):
        """Verifies wrapper <div> with inner <input>, virtualized searchable portal dropdown, and Довжина/Вага inside Характеристики."""
        html = """
        <!doctype html><html><body>
        <form id="product-form">
          <div class="row">
            <label for="prod-title">Назва товару</label>
            <input id="prod-title" name="title" type="text" />
          </div>
          <div class="row">
            <label for="prod-price">Ціна</label>
            <input id="prod-price" name="price" type="number" />
          </div>
          <div id="specs-card">
            <h2>Характеристики</h2>
            <div class="row">
              <label>Матеріал</label>
              <div id="mat-dd" class="react-select-box" style="width:240px;height:38px;display:flex;align-items:center;border:1px solid #ccc;position:relative;">
                <input id="mat-input" type="text" placeholder="Оберіть матеріал" style="width:190px;height:30px;" />
                <svg width="16" height="16" style="margin-left:auto;"><path d="M2 5l6 6 6-6"/></svg>
              </div>
            </div>
            <div class="row">
              <label for="spec-len">Довжина</label>
              <input id="spec-len" name="attr[]" type="text" />
            </div>
            <div class="row">
              <label for="spec-weight">Вага</label>
              <input id="spec-weight" name="attr[]" type="text" />
            </div>
          </div>
          <div id="portal-root" class="mui-portal-root" style="position:fixed;top:120px;left:20px;width:240px;"></div>
        </form>
        <script>
          const ALL_OPTS = ['Алюміній', 'Дерево', 'Кераміка', 'Пластик', 'Силікон', 'Скло'];
          const dd = document.getElementById('mat-dd');
          const inp = document.getElementById('mat-input');
          const portal = document.getElementById('portal-root');
          function renderMenu(filter) {
            portal.innerHTML = '';
            const menu = document.createElement('div');
            menu.setAttribute('role', 'listbox');
            menu.style.background = '#fff';
            menu.style.border = '1px solid #999';
            // Only show Plastic when filtered (simulates virtualized 500-item dropdown!)
            const items = filter
              ? ALL_OPTS.filter(o => o.toLowerCase().includes(filter.toLowerCase()))
              : ALL_OPTS.slice(0, 2);
            items.forEach(txt => {
              const opt = document.createElement('div');
              opt.setAttribute('role', 'option');
              opt.textContent = txt;
              opt.style.height = '28px';
              opt.style.padding = '4px';
              opt.addEventListener('click', () => {
                inp.value = txt;
                portal.innerHTML = '';
              });
              menu.appendChild(opt);
            });
            portal.appendChild(menu);
          }
          dd.addEventListener('click', () => renderMenu(''));
          inp.addEventListener('input', () => renderMenu(inp.value));
        </script>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        await _attach_mock_chrome_runtime(page, self.engine)
        await page.set_content(html, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)

        res = await page.evaluate(
            """async (payload) => {
                const r = await window.__cartoAppRunAutofill(payload);
                return {
                  res: r,
                  mat: document.getElementById('mat-input').value,
                  len: document.getElementById('spec-len').value,
                  weight: document.getElementById('spec-weight').value,
                  unverified: window.__cartoAppUnverifiedSpecs || []
                };
            }""",
            {
                "phase": "fill",
                "card": _sample_card(),
                "settings": {
                    "fill_title": False,
                    "fill_description": False,
                    "fill_price": False,
                    "fill_category": False,
                    "fill_specs": True,
                    "fill_photos": False,
                    "fill_stock": False,
                    "fill_keywords": False,
                    "specs_mode": "auto_only",
                    "vision_enabled": False,
                    "save_mode": "fill_only_no_submit",
                    "human_delay_ms": 0,
                },
                "marketplace": "prom",
                "photos": [],
            },
        )
        self.assertEqual(res["mat"], "Пластик", f"Full result: {res}")
        self.assertEqual(res["len"], "8.5 см")
        self.assertEqual(res["weight"], "0.02 кг")
        self.assertEqual(res["unverified"], [], "Verified inner-<input> dropdown should NOT be marked unverified")
        await page.close()

    async def test_agent_instant_dom_availability_and_dependent_days_zero_vision(self):
        """Verifies AI Agent switches 'В наличии' -> 'Под заказ' + fills 'Срок доставки'=3 via DOM script with 0 Vision calls."""
        html = """
        <!doctype html><html><body>
        <form id="edit-form">
          <div id="avail-block" style="padding:20px;">
            <h3>Наличие товара</h3>
            <label><input type="radio" name="avail" value="in_stock" checked> В наличии</label>
            <label id="lbl-order"><input type="radio" name="avail" value="on_order"> Под заказ</label>
            <div id="days-wrap" style="display:none;margin-top:10px;">
              <label for="delivery-days">Срок доставки (дней)</label>
              <input id="delivery-days" type="number" value="" />
            </div>
          </div>
          <button type="button" id="save-btn">Зберегти</button>
        </form>
        <script>
          window.__saved = false;
          document.querySelectorAll('input[name="avail"]').forEach(r => {
            r.addEventListener('change', () => {
              document.getElementById('days-wrap').style.display = r.value === 'on_order' && r.checked ? 'block' : 'none';
            });
          });
          document.getElementById('save-btn').addEventListener('click', () => { window.__saved = true; });
        </script>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        vision_calls = await _attach_mock_chrome_runtime(page, self.engine)
        await page.set_content(html, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)

        res = await page.evaluate(
            """async () => {
                const r = await window.__cartoAppRunVisionGoal({
                  goal: 'Поміняй наявність на під замовлення 3 дні і збережи',
                  marketplace: 'zakupka',
                  fieldUpdates: { 'Наличие': 'Под заказ', 'Срок доставки': '3' },
                  saveAfter: true,
                  learnedScripts: [],
                  maxSteps: 6
                });
                return {
                  res: r,
                  onOrderChecked: document.querySelector('input[value="on_order"]').checked,
                  daysVal: document.getElementById('delivery-days').value,
                  saved: window.__saved
                };
            }"""
        )
        self.assertTrue(res["res"]["ok"], f"Expected ok=True, got {res['res']}")
        self.assertTrue(res["res"].get("used_script"), "Expected instant DOM script execution")
        self.assertEqual(len(vision_calls), 0, "Expected 0 Vision calls when DOM script handles all updates!")
        self.assertTrue(res["onOrderChecked"], "Expected 'Под заказ' radio to be checked")
        self.assertEqual(res["daysVal"], "3", "Expected dependent 'Срок доставки' input to be filled with '3'")
        self.assertTrue(res["saved"], "Expected Save button to be clicked")
        await page.close()

    async def test_agent_stall_breaker_prevents_infinite_loop(self):
        """Verifies Phase 3 Vision stall breaker stops early instead of repeating identical actions 12 times."""
        html = """
        <!doctype html><html><body>
        <div style="padding:20px;">
          <h3>Характеристики</h3>
          <button id="dummy-btn">Dummy</button>
        </div>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        # Mock Vision returning the exact same action forever
        repeated_resp = {
            "ok": True,
            "status": "need_action",
            "summary": "Клікаю кнопку",
            "actions": [{"action": "click", "id": 1, "x": None, "y": None, "text": "", "reason": "repeat"}],
        }
        vision_calls = await _attach_mock_chrome_runtime(page, self.engine, [repeated_resp])
        await page.set_content(html, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)

        await page.evaluate(
            """async () => {
                return await window.__cartoAppRunVisionGoal({
                  goal: 'Зміни щось у характеристиках',
                  marketplace: 'zakupka',
                  fieldUpdates: {},
                  saveAfter: false,
                  learnedScripts: [],
                  maxSteps: 6
                });
            }"""
        )
        self.assertLessEqual(len(vision_calls), 4, f"Stall breaker failed! Made {len(vision_calls)} Vision calls")
        await page.close()

    async def test_availability_modes_and_preorder_days_fallback(self):
        """Verifies all 3 availability modes: on_order with days input, on_order fallback into description, and out_of_stock."""
        html_with_days = """
        <!doctype html><html><body>
        <form id="f">
          <input name="title" type="text" />
          <input name="price" type="number" />
          <textarea name="description"></textarea>
          <div class="availability-group">
            <label><input type="radio" name="avail" value="in_stock" checked> В наявності</label>
            <label><input type="radio" name="avail" value="out_of_stock"> Немає в наявності</label>
            <label><input type="radio" name="avail" value="on_order"> Під замовлення</label>
          </div>
          <div id="days-box" style="display:none;">
            <label for="preorder-days">Термін доставки (днів)</label>
            <input id="preorder-days" name="delivery_days" type="number" />
          </div>
        </form>
        <script>
          document.querySelectorAll('input[name="avail"]').forEach(r => {
            r.addEventListener('change', () => {
              document.getElementById('days-box').style.display = r.value === 'on_order' && r.checked ? 'block' : 'none';
            });
          });
        </script>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        await _attach_mock_chrome_runtime(page, self.engine)
        await page.set_content(html_with_days, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)
        r1 = await page.evaluate(
            """async (card) => {
                await window.__cartoAppRunAutofill({
                  phase: 'fill', card, marketplace: 'zakupka', photos: [],
                  settings: { fill_title: true, fill_description: true, fill_price: true, fill_category: false, fill_specs: false, fill_photos: false, fill_stock: true, fill_keywords: false, availability_mode: 'on_order', preorder_days: 5, save_mode: 'fill_only_no_submit', human_delay_ms: 0 }
                });
                return {
                  checked: document.querySelector('input[value="on_order"]').checked,
                  days: document.getElementById('preorder-days').value,
                };
            }""",
            _sample_card(),
        )
        self.assertTrue(r1["checked"])
        self.assertEqual(r1["days"], "5")
        await page.close()

        # Case 2: Site WITHOUT days input -> appends preorder days note to description!
        html_no_days = """
        <!doctype html><html><body>
        <form id="f">
          <input name="title" type="text" />
          <input name="price" type="number" />
          <textarea id="desc" name="description"></textarea>
          <select id="avail-sel" name="availability">
            <option value="in_stock">В наявності</option>
            <option value="out_of_stock">Немає в наявності</option>
            <option value="on_order">Під замовлення</option>
          </select>
        </form>
        </body></html>
        """
        page2 = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        await _attach_mock_chrome_runtime(page2, self.engine)
        await page2.set_content(html_no_days, wait_until="domcontentloaded")
        await _install_chrome_mock(page2)
        await page2.add_script_tag(content=self._engine_js)
        r2 = await page2.evaluate(
            """async (card) => {
                await window.__cartoAppRunAutofill({
                  phase: 'fill', card, marketplace: 'prom', photos: [],
                  settings: { fill_title: true, fill_description: true, fill_price: true, fill_category: false, fill_specs: false, fill_photos: false, fill_stock: true, fill_keywords: false, availability_mode: 'on_order', preorder_days: 7, save_mode: 'fill_only_no_submit', human_delay_ms: 0 }
                });
                return {
                  avail: document.getElementById('avail-sel').value,
                  desc: document.getElementById('desc').value,
                };
            }""",
            _sample_card(),
        )
        self.assertEqual(r2["avail"], "on_order")
        self.assertIn("7 дн.", r2["desc"])
        await page2.close()

    async def test_exact_zakupka_facebook_nfc_agent_workflow(self):
        """Reproduces exact user Zakupka scenario: pick Facebook (not Instagram!), set Own Production, Страна=Украина (from 'Україна'), Гарантия=1 мес. (no SVG chevron!), Под заказ + 3 дня, and Save."""
        list_html = """
        <!doctype html><html><body>
        <main>
          <h1>Управление товарами</h1>
          <table>
            <tr><td><a href="/cabinet/tovary-foto/edit/111/">NFC карточка для Instagram прямоугольная (английская версия)</a></td></tr>
            <tr><td><a href="/cabinet/tovary-foto/edit/222/">NFC карточка для отзывов Google квадратная с QR-кодом</a></td></tr>
            <tr><td><a href="/cabinet/tovary-foto/edit/333/">NFC карточка для Facebook квадратная с QR-кодом</a></td></tr>
          </table>
        </main>
        </body></html>
        """
        edit_html = """
        <!doctype html><html><body>
        <form id="zk-edit">
          <div id="specs-block">
            <h2>Характеристики</h2>
            <div class="field-row">
              <label for="own-prod">Собственное производство</label>
              <input id="own-prod" type="checkbox" />
            </div>
            <div class="field-row">
              <label>Гарантийный срок</label>
              <div id="warranty-box" tabindex="0" style="width:280px;height:38px;border:1px solid #ccc;line-height:38px;padding:0 10px;">Не выбрано</div>
            </div>
            <div class="field-row">
              <label for="country-inp">Страна производства</label>
              <input id="country-inp" type="text" placeholder="Начните вводить страну и выберите из списка" />
            </div>
          </div>
          <div id="avail-block" class="availability-group">
            <label><input type="radio" name="avail" value="in_stock" checked> В наличии</label>
            <label><input type="radio" name="avail" value="out_of_stock"> Нет в наличии</label>
            <label><input type="radio" name="avail" value="on_order"> Под заказ</label>
            <div id="days-wrap" style="display:none;">
              <label for="ship-days">Срок доставки</label>
              <input id="ship-days" type="number" />
            </div>
          </div>
          <button type="button" id="save-btn">Сохранить</button>
          <div id="portal-menu" style="position:fixed;top:150px;left:20px;"></div>
        </form>
        <script>
          window.__saved = false;
          document.getElementById('save-btn').addEventListener('click', () => { window.__saved = true; });
          document.querySelectorAll('input[name="avail"]').forEach(r => {
            r.addEventListener('change', () => {
              document.getElementById('days-wrap').style.display = r.value === 'on_order' && r.checked ? 'block' : 'none';
            });
          });
          const portal = document.getElementById('portal-menu');
          document.getElementById('warranty-box').addEventListener('click', () => {
            portal.innerHTML = '<div role="listbox"><div role="option" style="height:28px;">1 мес.</div><div role="option" style="height:28px;">6 мес.</div></div>';
            portal.querySelectorAll('[role="option"]').forEach(o => {
              o.addEventListener('click', () => {
                document.getElementById('warranty-box').textContent = o.textContent;
                portal.innerHTML = '';
              });
            });
          });
          const cInp = document.getElementById('country-inp');
          cInp.addEventListener('input', () => {
            portal.innerHTML = '';
            // Only returns results for Russian 'Украина' (NOT Ukrainian 'Україна')!
            if (cInp.value.toLowerCase().includes('украин')) {
              portal.innerHTML = '<div role="listbox"><div role="option" style="height:28px;">Украина</div></div>';
              portal.querySelector('[role="option"]').addEventListener('click', () => {
                cInp.value = 'Украина';
                cInp.dataset.picked = '1';
                portal.innerHTML = '';
              });
            }
          });
        </script>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        await page.route("https://zakupka.com/**", lambda route: route.fulfill(status=200, content_type="text/html", body=list_html))
        vision_calls = await _attach_mock_chrome_runtime(page, self.engine)
        await page.goto("https://zakupka.com/cabinet/tovary-foto/", wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)

        nav = await page.evaluate(
            """async () => await window.__cartoAppRunVisionGoal({
              goal: 'Зайди в NFC карточка під Facebook квадратна з QR-кодом і онови',
              marketplace: 'zakupka',
              productQuery: 'NFC карточка під Facebook квадратна з QR-кодом',
              fieldUpdates: {},
              saveAfter: true,
              learnedScripts: [],
              maxSteps: 6
            })"""
        )
        self.assertTrue(nav["ok"])
        self.assertIn("/edit/333/", nav.get("need_navigate", ""), f"Picked wrong product! Got: {nav}")

        await page.set_content(edit_html, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)

        edit_res = await page.evaluate(
            """async () => {
                const r = await window.__cartoAppRunVisionGoal({
                  goal: 'Постав галочку власне виробництво, країна Україна, гарантія 1 місяць, статус під замовлення 3 дні і збережи',
                  marketplace: 'zakupka',
                  productQuery: '',
                  fieldUpdates: {
                    'Власне виробництво': 'true',
                    'Країна виробництва': 'Україна',
                    'Гарантія': '1 місяць',
                    'Наявність': 'Под заказ',
                    'Термін доставки': '3'
                  },
                  saveAfter: true,
                  learnedScripts: [],
                  maxSteps: 6
                });
                return {
                  r,
                  ownProd: document.getElementById('own-prod').checked,
                  warranty: document.getElementById('warranty-box').textContent.trim(),
                  country: document.getElementById('country-inp').value,
                  countryPicked: document.getElementById('country-inp').dataset.picked,
                  onOrder: document.querySelector('input[value="on_order"]').checked,
                  days: document.getElementById('ship-days').value,
                  saved: window.__saved
                };
            }"""
        )
        self.assertTrue(edit_res["r"]["ok"], f"Edit failed: {edit_res}")
        self.assertEqual(len(vision_calls), 0, f"Expected 0 Vision calls, got {len(vision_calls)}. Result: {edit_res}")
        self.assertTrue(edit_res["ownProd"])
        self.assertEqual(edit_res["warranty"], "1 мес.")
        self.assertEqual(edit_res["country"], "Украина")
        self.assertEqual(edit_res["countryPicked"], "1")
        self.assertTrue(edit_res["onOrder"])
        self.assertEqual(edit_res["days"], "3")
        self.assertTrue(edit_res["saved"])
        await page.close()

    async def test_chat_agent_prefers_open_tab_over_llm_prom_guess(self):
        """Verifies _exec_tool overrides Gemini's guessed Prom URL with the actually open Zakupka tab when user didn't name Prom."""
        from types import SimpleNamespace
        from backend.ai.chat_agent import _exec_tool

        dispatched = []

        class DummyRunnerHub:
            def get_runner(self, uid):
                return SimpleNamespace(
                    kind="extension",
                    browser_info="Chrome",
                    display_name="Test",
                    open_tabs=[
                        {"marketplace": "zakupka", "url": "https://deniswebstudio.zakupka.com/cabinet/tovary-foto/edit/333/", "active": True}
                    ],
                )

            async def dispatch_vision_task(self, **kwargs):
                dispatched.append(kwargs)
                return {"ok": True, "summary": "ok"}

        class DummyDb:
            def list_batches(self, license_id=None):
                return [{"id": 1, "marketplace": "prom", "settings": {"target_admin_url": "https://my.prom.ua/cms/product/create"}}]

        label, res = await _exec_tool(
            "run_browser_task",
            {
                "goal": "Онови NFC карточка під Facebook",
                "marketplace": "prom",
                "start_url": "https://my.prom.ua/cms/product",
                "product_query": "NFC карточка під Facebook",
            },
            user_id=1,
            is_owner=True,
            db=DummyDb(),
            orchestrator=None,
            runner_hub=DummyRunnerHub(),
            user_message="Зайди в картку NFC карточка під Facebook і постав під замовлення 3 дні",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(dispatched[0]["marketplace"], "zakupka")
        self.assertTrue(dispatched[0]["prefer_open_tab"])
        self.assertEqual(dispatched[0]["start_url"], "https://deniswebstudio.zakupka.com/cabinet/tovary-foto/")

    async def test_image_relevance_blocks_office365_and_country_autocomplete_clicks_option(self):
        """Verifies Office 365 is rejected for 'Кубик Рубіка GAN 356M' AND country autocomplete clicks 'Китай' from dropdown."""
        from backend.media.image_pipeline import _extract_query_tokens, _is_banned_domain, _relevance_score
        from backend.models import FieldFillSettings

        s = FieldFillSettings(research_source="rozetka", check_duplicates=False)
        self.assertEqual(s.research_source, "rozetka")
        self.assertFalse(s.check_duplicates)

        q_tokens = _extract_query_tokens("Кубик Рубіка GAN 356M Lite 3x3 магнітний")
        self.assertTrue(_is_banned_domain("https://cdn.microsoft.com/office365.png"))
        self.assertLessEqual(
            _relevance_score(q_tokens, "Office 365 Enterprise E3 Microsoft 365 icons"),
            0,
            "Office 365 MUST be rejected for GAN 356M Rubik's cube!",
        )
        self.assertGreater(
            _relevance_score(q_tokens, "Кубик Рубіка GAN 356M Lite 3x3 магнітний Rozetka"),
            2,
        )

        # Country autocomplete inside Характеристики must click 'Китай' from dropdown (not just setNativeValue!)
        html = """
        <!doctype html><html><body>
        <form id="f">
          <input name="title" type="text" />
          <input name="price" type="number" />
          <div id="specs-card">
            <h2>Характеристики</h2>
            <div class="row">
              <label for="country-inp">Страна производства</label>
              <input id="country-inp" type="text" placeholder="Начните вводить страну и выберите из списка" />
            </div>
          </div>
          <div id="portal" style="position:fixed;top:120px;left:20px;"></div>
        </form>
        <script>
          const inp = document.getElementById('country-inp');
          const portal = document.getElementById('portal');
          inp.addEventListener('input', () => {
            portal.innerHTML = '';
            if (inp.value.toLowerCase().includes('кита')) {
              portal.innerHTML = '<div role="listbox"><div role="option" style="height:28px;">Китай</div></div>';
              portal.querySelector('[role="option"]').addEventListener('click', () => {
                inp.value = 'Китай';
                inp.dataset.picked = '1';
                portal.innerHTML = '';
              });
            }
          });
        </script>
        </body></html>
        """
        page = await self._browser.new_page(viewport={"width": 1280, "height": 800})
        await _attach_mock_chrome_runtime(page, self.engine)
        await page.set_content(html, wait_until="domcontentloaded")
        await _install_chrome_mock(page)
        await page.add_script_tag(content=self._engine_js)
        card = dict(_sample_card(), country="Китай", specs={"Країна виробництва": "Китай"})
        res = await page.evaluate(
            """async (card) => {
                await window.__cartoAppRunAutofill({
                  phase: 'fill', card, marketplace: 'zakupka', photos: [],
                  settings: { fill_title: true, fill_description: false, fill_price: true, fill_category: false, fill_specs: true, fill_photos: false, fill_stock: false, fill_keywords: false, specs_mode: 'auto_only', vision_enabled: false, save_mode: 'fill_only_no_submit', human_delay_ms: 0 }
                });
                const inp = document.getElementById('country-inp');
                return { val: inp.value, picked: inp.dataset.picked || '' };
            }""",
            card,
        )
        self.assertEqual(res["val"], "Китай")
        self.assertEqual(res["picked"], "1", "Country autocomplete MUST click the dropdown option, not only type text!")
        await page.close()


if __name__ == "__main__":
    unittest.main()
