"""
Comprehensive Unit + Headless Playwright Integration Suite for DWS Cards:
  1. `backend/ai/seo_sanitizer.py`    — Ukrainian stop-words, phones/URLs/emojis/caps removal, HTML/plain paragraphs, price math
  2. `backend/ai/category_matcher.py` — RU/UK synonym normalization, unit-aware dropdown fuzzy matching ("Category Eyes")
  3. `backend/ai/gemini_engine.py`    — Multi-key pool 429 cooldown rotation + 0-key offline smart Ukrainian generator + DOM map cache
  4. `backend/automation/*`           — Real Headless Chromium tests across ALL 4 seller sandboxes:
                                        `prom`, `rozetka` (AJAX specs + mandatory 'Гарантія' self-healing!),
                                        `olx`, and `horoshop` (via UniversalSmartMapper), plus granular FieldFillSettings!
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import Browser, Playwright, async_playwright

from backend.ai.category_matcher import (
    detect_category_hint,
    match_specs_to_category_fields,
    match_value_to_allowed_options,
)
from backend.ai.gemini_engine import GeminiCardEngine
from backend.ai.seo_sanitizer import (
    calculate_price,
    clean_keywords,
    clean_title,
    format_description,
    sanitize_generated_card,
)
from backend.automation.adapters import (
    UniversalSmartMapper,
    autofill_product_on_page,
)
from backend.automation.cdp_manager import check_cdp_status, find_chrome_executable
from backend.automation.sandbox_pages import get_sandbox_html
from backend.db import Database
from backend.models import (
    CategoryFieldOption,
    FieldFillSettings,
    GeneratedCardData,
    RawProductInput,
)

# Minimal valid 1x1 PNG bytes for real <input type="file"> upload verification
_MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)


class TestSeoSanitizerAndCategoryMatcher(unittest.TestCase):
    """Tests 0-token SEO sanitization, formatting, price markup, and Category Eyes matching."""

    def test_seo_sanitizer_strips_banned_words_contacts_urls_and_caps(self) -> None:
        settings = FieldFillSettings(
            strip_stop_words=True,
            custom_stop_words=["мегалот", "дропшипінг"],
        )
        dirty_title = (
            "🔥 ХІТ ПРОДАЖІВ! СУПЕРЦІНА! НАВУШНИКИ БЕЗДРОТОВІ Baseus Bowie E19 TWS USB "
            "- АКЦІЯ 100% оригінал купити недорого дропшипінг @shop_ua "
            "+38 (067) 123-45-67 https://spam-donor.com.ua/item1"
        )
        cleaned = clean_title(dirty_title, settings)

        for forbidden in (
            "хіт",
            "суперціна",
            "акція",
            "100%",
            "недорого",
            "дропшипінг",
            "@shop_ua",
            "067",
            "https://",
            "spam-donor",
            "🔥",
        ):
            self.assertNotIn(forbidden, cleaned.lower())

        # Preserves legitimate brand, model, and tech acronyms while fixing Cyrillic caps-spam
        self.assertIn("Baseus", cleaned)
        self.assertIn("Bowie E19", cleaned)
        self.assertIn("TWS", cleaned)
        self.assertIn("USB", cleaned)
        self.assertTrue(cleaned.startswith("Навушники бездротові"))

    def test_description_html_and_plain_formatting(self) -> None:
        settings = FieldFillSettings(paragraphs_count=2, include_bullets=True)
        plain, html_out = format_description(
            paragraphs=[
                "🔥 Суперціна! Ергономічний корпус забезпечує комфорт протягом усього дня",
                "Підтримка швидкої зарядки USB Type-C дозволяє швидко відновити ресурс батареї.",
                "Третій абзац має охайно об'єднатися у другий при ліміті 2 абзаци.",
            ],
            bullets=[
                "Чисте звучання та глибокі баси",
                "АКЦІЯ! До 30 годин автономної роботи з кейсом",
            ],
            settings=settings,
        )

        self.assertEqual(html_out.count("<p>"), 2)
        self.assertIn("<ul><li>Чисте звучання та глибокі баси</li>", html_out)
        self.assertNotIn("суперціна", html_out.lower())
        self.assertNotIn("акція", html_out.lower())
        # Plain text has \n\n between paragraphs and bullet markers without HTML tags
        self.assertIn("\n\n", plain)
        self.assertIn("• Чисте звучання та глибокі баси", plain)
        self.assertNotIn("<p>", plain)

    def test_price_markup_and_rounding(self) -> None:
        s_int = FieldFillSettings(
            price_markup_percent=15.0,
            price_markup_fixed_uah=25.4,
            round_price_to_int=True,
        )
        # 1000 * 1.15 + 25.4 = 1175.4 -> 1175
        self.assertEqual(calculate_price(1000.0, s_int), 1175.0)

        s_float = FieldFillSettings(
            price_markup_percent=12.5,
            price_markup_fixed_uah=10.25,
            round_price_to_int=False,
        )
        # 200 * 1.125 + 10.25 = 235.25
        self.assertEqual(calculate_price(200.0, s_float), 235.25)
        self.assertIsNone(calculate_price(None, s_int))

        kws = clean_keywords(["Купити недорого, Навушники TWS", "навушники tws", "АКЦІЯ", "Baseus"], s_int)
        self.assertEqual(kws, ["навушники tws", "baseus"])

    def test_category_eyes_synonyms_and_dropdown_unit_matching(self) -> None:
        raw_specs = {
            "Цвет": "Черный",
            "Страна производитель": "Китай",
            "Інтерфейс підключення": "Bluetooth",
            "Ємність акумулятора": "20 000 мАг",
            "Гарантийный срок": "1 рік",
        }
        page_fields = [
            CategoryFieldOption(
                label="Колір",
                selector="#f-color",
                field_type="select",
                allowed_options=["Білий", "Чорний", "Синій"],
            ),
            CategoryFieldOption(
                label="Країна реєстрації бренду",
                selector="#f-country",
                field_type="select",
                allowed_options=["Україна", "Китай", "Німеччина"],
            ),
            CategoryFieldOption(
                label="Тип підключення",
                selector="#f-conn",
                field_type="select",
                allowed_options=["Дротове", "Бездротове", "Комбіноване"],
            ),
            CategoryFieldOption(
                label="Ємність батареї",
                selector="#f-cap",
                field_type="select",
                allowed_options=["5000 mAh", "10000 mAh", "20000 mAh", "30000 mAh"],
            ),
            CategoryFieldOption(
                label="Гарантія",
                selector="#f-war",
                field_type="select",
                allowed_options=["6 місяців", "12 місяців", "24 місяці"],
            ),
            CategoryFieldOption(
                label="Бренд",
                selector="#f-brand",
                field_type="text",
            ),
        ]

        matched = match_specs_to_category_fields(raw_specs, page_fields, brand="Baseus")
        by_sel = {f.selector: val for f, val in matched}

        self.assertEqual(by_sel["#f-color"], "Чорний")
        self.assertEqual(by_sel["#f-country"], "Китай")
        self.assertEqual(by_sel["#f-conn"], "Бездротове")
        self.assertEqual(by_sel["#f-cap"], "20000 mAh")
        self.assertEqual(by_sel["#f-war"], "12 місяців")
        self.assertEqual(by_sel["#f-brand"], "Baseus")

        # Verify numeric guard: 10000 мАг must NOT falsely fuzzy-match 20000 mAh
        self.assertIsNone(match_value_to_allowed_options("10000 мАг", ["20000 mAh", "30000 mAh"]))

        hint = detect_category_hint("Універсальна мобільна батарея Павербанк Baseus 20000mAh", marketplace="rozetka")
        self.assertEqual(hint["category_id"], "powerbanks")


class TestGeminiEngineAndBrowserSandboxes(unittest.IsolatedAsyncioTestCase):
    """Async tests for GeminiCardEngine key rotation, offline generator, and ALL 4 Playwright sandboxes."""

    pw: Playwright
    browser: Browser

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="dws_test_")
        cls.tmp_path = Path(cls._tmp_dir.name)
        cls.img1 = cls.tmp_path / "photo_front.png"
        cls.img2 = cls.tmp_path / "photo_side.png"
        cls.img1.write_bytes(_MINIMAL_PNG)
        cls.img2.write_bytes(_MINIMAL_PNG)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_dir.cleanup()

    async def asyncSetUp(self) -> None:
        self.db_file = self.tmp_path / f"test_{time.time_ns()}.db"
        self.db = Database(db_path=self.db_file)
        self.pw = await async_playwright().start()
        self.browser = await self.pw.chromium.launch(headless=True)
        self.context = await self.browser.new_context(viewport={"width": 1280, "height": 900})

    async def asyncTearDown(self) -> None:
        await self.context.close()
        await self.browser.close()
        await self.pw.stop()

    async def test_gemini_key_rotation_on_429_and_cooldown_recording(self) -> None:
        k1 = self.db.add_api_key("AIzaSyKeyOneFake1111111111", label="Key-1")
        k2 = self.db.add_api_key("AIzaSyKeyTwoFake2222222222", label="Key-2")
        engine = GeminiCardEngine(self.db)

        called_keys: list[str] = []

        def fake_gemini_sync(api_key: str, model_name: str, prompt: str, json_mode: bool = True) -> str:
            called_keys.append(api_key)
            if api_key == "AIzaSyKeyOneFake1111111111":
                raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded for free tier")
            return json.dumps(
                {
                    "title_uk": "ХІТ ПРОДАЖІВ! Навушники бездротові Baseus Bowie E19 Чорні",
                    "brand": "Baseus",
                    "country": "Китай",
                    "category_hint": "Навушники та гарнітури",
                    "paragraphs_uk": [
                        "Компактні TWS навушники для музики та дзвінків.",
                        "Стабільне з'єднання Bluetooth 5.3 та захист корпусу IPX5.",
                    ],
                    "bullets_uk": ["До 33 годин з кейсом", "Чистий мікрофон"],
                    "keywords_uk": ["навушники baseus", "tws навушники", "АКЦІЯ"],
                    "specs": {"Колір": "Чорний", "Тип навушників": "Вакуумні"},
                },
                ensure_ascii=False,
            )

        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            with patch.object(engine, "_call_gemini_sync", side_effect=fake_gemini_sync):
                raw = RawProductInput(
                    raw_title="Baseus Bowie E19 Black",
                    sku="BS-E19",
                    raw_price=1000.0,
                )
                settings = FieldFillSettings(price_markup_percent=10.0)
                card = await engine.generate_card(raw, "rozetka", settings)

                self.assertEqual(card.generation_source, "gemini")
                self.assertEqual(card.title_uk, "Навушники бездротові Baseus Bowie E19 Чорні")
                self.assertEqual(card.price, 1100.0)
                self.assertNotIn("акція", [k.lower() for k in card.keywords_uk])
                self.assertIn("AIzaSyKeyOneFake1111111111", called_keys)
                self.assertIn("AIzaSyKeyTwoFake2222222222", called_keys)

                # Verify Key-1 received ~65s cooldown in SQLite and is skipped on next call!
                keys_state = {k["id"]: k for k in self.db.list_api_keys()}
                self.assertGreater(keys_state[k1["id"]]["cooldown_until"], time.time() + 50.0)
                self.assertIn("429", keys_state[k1["id"]]["last_error"])
                self.assertEqual(keys_state[k2["id"]]["requests_today"], 1)

                called_keys.clear()
                await engine.generate_card(raw, "rozetka", settings)
                self.assertEqual(called_keys, ["AIzaSyKeyTwoFake2222222222"])

    async def test_offline_smart_deterministic_card_generator_zero_keys(self) -> None:
        engine = GeminiCardEngine(self.db)
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            raw = RawProductInput(
                raw_title="🔥 АКЦІЯ! Павербанк Baseus Bipow 20000 mAh 22.5W Чорний @spam_bot",
                raw_price=800.0,
            )
            settings = FieldFillSettings(
                paragraphs_count=3,
                include_bullets=True,
                price_markup_fixed_uah=99.0,
            )
            card = await engine.generate_card(raw, "rozetka", settings)

            self.assertEqual(card.generation_source, "local_smart_template")
            self.assertEqual(card.brand, "Baseus")
            self.assertEqual(card.price, 899.0)
            self.assertEqual(card.category_id, "powerbanks")
            self.assertNotIn("акція", card.title_uk.lower())
            self.assertNotIn("@spam_bot", card.title_uk.lower())
            self.assertEqual(card.description_html_uk.count("<p>"), 3)
            self.assertIn("<ul>", card.description_html_uk)
            self.assertEqual(card.specs.get("Колір"), "Чорний")
            self.assertEqual(card.specs.get("Ємність акумулятора"), "20000 мАг")
            self.assertTrue(len(card.keywords_uk) >= 4)

            # Verify fill_description=False & fill_keywords=False skips generating them
            minimal_cfg = FieldFillSettings(fill_description=False, fill_keywords=False)
            min_card = await engine.generate_card(raw, "prom", minimal_cfg)
            self.assertEqual(min_card.description_uk, "")
            self.assertEqual(min_card.description_html_uk, "")
            self.assertEqual(min_card.keywords_uk, [])

    async def test_cdp_manager_helpers(self) -> None:
        exe = find_chrome_executable()
        self.assertTrue(exe is None or Path(exe).exists())
        status = await check_cdp_status("http://127.0.0.1:59998")
        self.assertFalse(status["connected"])
        self.assertEqual(status["tabs_count"], 0)

    async def test_playwright_prom_sandbox_full_autofill(self) -> None:
        engine = GeminiCardEngine(self.db)
        page = await self.context.new_page()
        await page.set_content(get_sandbox_html("prom"))

        raw = RawProductInput(
            raw_title="Навушники бездротові Baseus Bowie E19 TWS Чорні",
            sku="PROM-E19-01",
            raw_price=950.0,
            brand="Baseus",
            country="Китай",
            raw_specs={"Колір": "Чорний", "Версія Bluetooth": "5.3"},
            raw_images=[str(self.img1), str(self.img2)],
        )
        settings = FieldFillSettings(
            save_mode="publish",
            price_markup_percent=10.0,
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            card = await engine.generate_card(raw, "prom", settings)
            card.local_images = [str(self.img1), str(self.img2)]
            res = await autofill_product_on_page(page, card, "prom", settings, engine, self.db)

        self.assertTrue(res.success, msg=res.error)
        self.assertEqual(res.saved_as, "publish")

        payload = json.loads(await page.locator("#submitted-payload").inner_text())
        self.assertEqual(payload["marketplace"], "prom")
        self.assertEqual(payload["saved_as"], "publish")
        self.assertEqual(payload["title_uk"], card.title_uk)
        self.assertEqual(payload["sku"], "PROM-E19-01")
        self.assertEqual(payload["price"], "1045")
        self.assertEqual(payload["category"], "Навушники та гарнітури")
        self.assertIn("<p>", payload["description"])
        self.assertTrue(len(payload["keywords"]) > 10)
        self.assertEqual(payload["photos"], ["photo_front.png", "photo_side.png"])
        self.assertEqual(payload["specs"].get("Виробник"), "Baseus")
        self.assertEqual(payload["specs"].get("Колір"), "Чорний")
        self.assertEqual(payload["specs"].get("Версія Bluetooth"), "5.3")
        await page.close()

    async def test_playwright_rozetka_dynamic_ajax_specs_and_warranty_self_healing(self) -> None:
        """
        Tests Rozetka Seller sandbox:
          1) Category selection triggers dynamic AJAX rendering of Powerbank <select>/<input> fields
          2) Category Eyes matches '20000 мАг' -> '20000 mAh' & '2.4 А' -> '2.4 A' at 0 tokens
          3) Mandatory 'Гарантія' is deliberately omitted from card.specs -> triggers `.rz-validation-error`
          4) Self-Healing Rescue Agent catches the error, selects '12 місяців', re-submits, and succeeds!
        """
        engine = GeminiCardEngine(self.db)
        page = await self.context.new_page()
        await page.set_content(get_sandbox_html("rozetka"))

        raw = RawProductInput(
            raw_title="Павербанк УМБ Baseus Bipow 20000 мАг 22.5W Чорний",
            sku="RZ-PB-20K",
            raw_price=1200.0,
            brand="Baseus",
            country="Китай",
            raw_specs={
                "Ємність акумулятора": "20000 мАг",
                "Вихідний струм": "2.4 А",
                "Потужність": "22.5 Вт",
                "Колір": "Черный",
            },
            raw_images=[str(self.img1), str(self.img2)],
        )
        settings = FieldFillSettings(
            save_mode="draft",
            enable_rescue_agent=True,
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            card = await engine.generate_card(raw, "rozetka", settings)
            # Ensure 'Гарантія' is NOT in card.specs so Rozetka validation error MUST fire & self-heal
            card.specs.pop("Гарантія", None)
            card.local_images = [str(self.img1), str(self.img2)]

            res = await autofill_product_on_page(page, card, "rozetka", settings, engine, self.db)

        self.assertTrue(res.success, msg=res.error)
        self.assertTrue(
            any("Гарантія" in item and "12 місяців" in item for item in res.validation_errors_fixed),
            msg=f"Expected self-healed Гарантія=12 місяців, got: {res.validation_errors_fixed}",
        )

        banner_visible = await page.locator("#save-success-banner").is_visible()
        self.assertTrue(banner_visible)

        payload = json.loads(await page.locator("#submitted-payload").inner_text())
        self.assertEqual(payload["marketplace"], "rozetka")
        self.assertEqual(payload["saved_as"], "draft")
        self.assertEqual(payload["category_id"], "powerbanks")
        self.assertEqual(payload["sku"], "RZ-PB-20K")
        self.assertEqual(payload["brand"], "Baseus")
        self.assertEqual(payload["price"], "1200")
        self.assertEqual(payload["photos"], ["photo_front.png", "photo_side.png"])
        self.assertEqual(payload["specs"].get("Ємність батареї"), "20000 mAh")
        self.assertEqual(payload["specs"].get("Вихідний струм"), "2.4 A")
        self.assertEqual(payload["specs"].get("Колір"), "Чорний")
        self.assertEqual(payload["specs"].get("Країна-виробник"), "Китай")
        self.assertEqual(payload["specs"].get("Гарантія"), "12 місяців")
        await page.close()

    async def test_playwright_olx_sandbox_plain_text_and_params(self) -> None:
        engine = GeminiCardEngine(self.db)
        page = await self.context.new_page()
        await page.set_content(get_sandbox_html("olx"))

        raw = RawProductInput(
            raw_title="Навушники TWS Sony WF-C500 Сині",
            sku="OLX-SONY-500",
            raw_price=2199.0,
            brand="Sony",
            raw_specs={"Цвет": "Синий", "Інтерфейс підключення": "Bluetooth"},
            raw_images=[str(self.img1)],
        )
        settings = FieldFillSettings(
            save_mode="publish",
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            card = await engine.generate_card(raw, "olx", settings)
            card.local_images = [str(self.img1)]
            res = await autofill_product_on_page(page, card, "olx", settings, engine, self.db)

        self.assertTrue(res.success, msg=res.error)
        payload = json.loads(await page.locator("#submitted-payload").inner_text())
        self.assertEqual(payload["marketplace"], "olx")
        self.assertEqual(payload["saved_as"], "publish")
        self.assertEqual(payload["title_uk"], card.title_uk)
        self.assertEqual(payload["price"], "2199")
        self.assertEqual(payload["sku"], "OLX-SONY-500")
        self.assertNotIn("<p>", payload["description"])
        self.assertIn("\n\n", payload["description"])
        self.assertEqual(payload["specs"].get("Стан"), "Новий")
        self.assertEqual(payload["specs"].get("Марка / Бренд"), "Sony")
        self.assertEqual(payload["specs"].get("Колір"), "Синій")
        self.assertEqual(payload["specs"].get("Тип підключення"), "Бездротове")
        self.assertEqual(payload["photos"], ["photo_front.png"])
        await page.close()

    async def test_playwright_horoshop_via_universal_smart_mapper_and_granular_settings(self) -> None:
        engine = GeminiCardEngine(self.db)
        page = await self.context.new_page()
        await page.set_content(get_sandbox_html("horoshop"))

        raw = RawProductInput(
            raw_title="Павербанк Anker PowerCore 20000 mAh Білий",
            sku="HS-ANK-20K",
            raw_price=1650.0,
            brand="Anker",
            country="Китай",
            raw_specs={
                "Колір": "Білий",
                "Інтерфейс підключення": "USB Type-C",
                "Ємність акумулятора": "20000 мАг",
                "Гарантія": "12 місяців",
            },
            raw_images=[str(self.img1), str(self.img2)],
        )
        settings = FieldFillSettings(
            save_mode="publish",
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            card = await engine.generate_card(raw, "horoshop", settings)
            card.local_images = [str(self.img1), str(self.img2)]

            # Explicitly exercise UniversalSmartMapper on Horoshop CMS DOM
            mapper = UniversalSmartMapper()
            mapper.marketplace_name = "horoshop"
            res = await mapper.autofill(page, card, settings, engine, self.db)

        self.assertTrue(res.success, msg=res.error)
        # Verify 0-token SQLite site_mappings cache was populated for Horoshop domain!
        cached_map = self.db.get_site_mapping("local.horoshop")
        self.assertIsNotNone(cached_map)
        self.assertEqual(cached_map.get("title_uk"), "#hs_f1")

        payload = json.loads(await page.locator("#submitted-payload").inner_text())
        self.assertEqual(payload["marketplace"], "horoshop")
        self.assertEqual(payload["saved_as"], "publish")
        self.assertEqual(payload["title_uk"], card.title_uk)
        self.assertEqual(payload["sku"], "HS-ANK-20K")
        self.assertEqual(payload["price"], "1650")
        self.assertEqual(payload["brand"], "Anker")
        self.assertEqual(payload["category"], "Мобільні аксесуари та павербанки")
        self.assertIn("<p>", payload["description"])
        self.assertTrue(len(payload["keywords"]) > 5)
        self.assertEqual(payload["photos"], ["photo_front.png", "photo_side.png"])
        self.assertEqual(payload["specs"].get("Колір"), "Білий")
        self.assertEqual(payload["specs"].get("Інтерфейс підключення"), "USB Type-C")
        self.assertEqual(payload["specs"].get("Ємність акумулятора"), "20000 мАг")
        self.assertEqual(payload["specs"].get("Країна виробництва"), "Китай")
        self.assertEqual(payload["specs"].get("Гарантія"), "12 місяців")

        # Now test granular FieldFillSettings: fill_price=False, fill_keywords=False!
        # Fresh navigation first: set_content on the same page reuses the JS realm,
        # which would re-declare top-level `const` bindings of the sandbox script.
        await page.goto("about:blank")
        await page.set_content(get_sandbox_html("horoshop"))
        partial_settings = FieldFillSettings(
            fill_price=False,
            fill_keywords=False,
            save_mode="draft",
            human_delay_min_sec=0.1,
            human_delay_max_sec=0.2,
        )
        res_partial = await autofill_product_on_page(
            page, card, "horoshop", partial_settings, engine, self.db
        )
        self.assertTrue(res_partial.success)
        self.assertNotIn("price", res_partial.filled_fields)
        self.assertNotIn("keywords", res_partial.filled_fields)

        partial_payload = json.loads(await page.locator("#submitted-payload").inner_text())
        self.assertEqual(partial_payload["price"], "")
        self.assertEqual(partial_payload["keywords"], "")
        self.assertEqual(partial_payload["title_uk"], card.title_uk)
        self.assertEqual(partial_payload["sku"], "HS-ANK-20K")
        await page.close()


if __name__ == "__main__":
    unittest.main()
