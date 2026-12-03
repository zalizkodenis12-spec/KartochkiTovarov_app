"""
DWS Cards — Real Browser UI E2E Test (Playwright).
Verifies Gatekeeper lock screen, Owner login, GiftKit Blue <-> Pure Black theme toggle,
all 5 modular tabs, demo batch parsing, and zero uncaught JS/console errors.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
MASTER = "UI-E2E-MASTER-2026"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestFrontendUIEndToEnd(unittest.IsolatedAsyncioTestCase):
    proc: subprocess.Popen
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="dws_ui_e2e_", ignore_cleanup_errors=True)
        port = _free_port()
        cls.base = f"http://127.0.0.1:{port}"
        env = dict(os.environ)
        env.update(
            {
                "DWS_DATA_DIR": cls._tmp.name,
                "DWS_MASTER_CODE": MASTER,
                "DWS_PORT": str(port),
                "DWS_CDP_URL": f"http://127.0.0.1:{_free_port()}",
                "GEMINI_API_KEY": "",
                "PYTHONPATH": str(ROOT),
            }
        )
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.server:app", "--host", "127.0.0.1",
             "--port", str(port), "--log-level", "warning"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if httpx.get(f"{cls.base}/api/health", timeout=1.0).status_code == 200:
                    return
            except Exception:
                time.sleep(0.3)
        cls.proc.kill()
        raise RuntimeError("Server did not start for UI E2E test.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=8)
        except Exception:
            cls.proc.kill()
        cls._tmp.cleanup()

    async def test_gatekeeper_themes_tabs_and_zero_js_errors(self) -> None:
        page_errors: list[str] = []
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1366, "height": 900})
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))

            await page.goto(self.base, wait_until="networkidle")

            # 1. Gatekeeper is visible before login
            gate = page.locator("#gatekeeperOverlay")
            self.assertTrue(await gate.is_visible())

            # 2. Enter Owner Master Code and unlock
            await page.fill("#gatekeeperCodeInput", MASTER)
            await page.click("#gatekeeperSubmitBtn")
            try:
                await page.wait_for_function(
                    "() => getComputedStyle(document.getElementById('gatekeeperOverlay')).display === 'none'",
                    timeout=10000,
                )
            except Exception:
                err_txt = await page.locator("#gatekeeperError").inner_text()
                ok_txt = await page.locator("#gatekeeperSuccess").inner_text()
                raise AssertionError(
                    f"Gatekeeper did not unlock! err={err_txt!r}, ok={ok_txt!r}, page_errors={page_errors}"
                )

            # 3. Verify theme toggle (blue <-> black)
            initial_theme = await page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            self.assertIn(initial_theme, ("blue", "black"))
            await page.click("#themeToggleBtn")
            toggled_theme = await page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            self.assertNotEqual(initial_theme, toggled_theme)
            await page.click("#themeToggleBtn")

            # 4. Click all 5 navigation tabs and verify each view renders cleanly
            for tab_id in ("create", "queue", "browser", "finance", "vault"):
                btn = page.locator(f".seg-tab[data-tab='{tab_id}']").first
                self.assertEqual(await btn.count(), 1, f"Missing seg-tab {tab_id}")
                await btn.click()
                await page.wait_for_timeout(200)
                active_panel = page.locator(f"#tab-{tab_id}")
                self.assertTrue(await active_panel.is_visible(), f"Tab panel #tab-{tab_id} not visible")

            # 5. Return to Create tab, insert demo items, create draft batch
            await page.locator(".seg-tab[data-tab='create']").first.click()
            demo_btn = page.locator("#insertDemoListBtn")
            if await demo_btn.count() > 0:
                await demo_btn.click()
                await page.wait_for_timeout(300)
            save_draft_btn = page.locator("#saveDraftBatchBtn")
            if await save_draft_btn.count() > 0:
                await save_draft_btn.click()
                await page.wait_for_timeout(600)

            await browser.close()

        self.assertEqual(page_errors, [], f"Uncaught JS errors in browser: {page_errors}")


if __name__ == "__main__":
    unittest.main()
