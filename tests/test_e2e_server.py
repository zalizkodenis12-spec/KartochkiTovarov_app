"""
DWS Cards — Full End-to-End System Test.

Boots the REAL server (uvicorn subprocess, isolated temp data dir) and drives it over HTTP
exactly like the web panel does:
  login -> partner license -> batch from raw text -> live browser autofill on the
  Rozetka sandbox (dynamic category specs + self-healing) -> export file -> finance split
  -> runner ZIP download -> runner WebSocket pairing + HWID lock -> kill-switch revocation.

Run:  python tests/test_e2e_server.py -v
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
MASTER = "E2E-OWNER-MASTER-2026"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestEndToEndServer(unittest.TestCase):
    proc: subprocess.Popen
    base: str
    port: int

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="dws_e2e_", ignore_cleanup_errors=True)
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ)
        env.update(
            {
                "DWS_DATA_DIR": cls._tmp.name,
                "DWS_MASTER_CODE": MASTER,
                "DWS_PORT": str(cls.port),
                # Point CDP at a dead port so the run deterministically uses the built-in sandbox browser
                "DWS_CDP_URL": f"http://127.0.0.1:{_free_port()}",
                "GEMINI_API_KEY": "",
                "PYTHONPATH": str(ROOT),
            }
        )
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.server:app", "--host", "127.0.0.1",
             "--port", str(cls.port), "--log-level", "warning"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 40
        while time.time() < deadline:
            try:
                if httpx.get(f"{cls.base}/api/health", timeout=1.0).status_code == 200:
                    return
            except Exception:
                time.sleep(0.4)
        cls.proc.kill()
        out = cls.proc.stdout.read().decode("utf-8", "replace") if cls.proc.stdout else ""
        raise RuntimeError(f"Server did not start:\n{out}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except Exception:
            cls.proc.kill()
        cls._tmp.cleanup()

    # ------------------------------------------------------------------
    def _login(self, code: str, hwid: str = "hwid-owner-pc") -> tuple[str, dict]:
        r = httpx.post(f"{self.base}/api/auth/login", json={"code": code, "hwid": hwid}, timeout=10)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        return data["token"], data["user"]

    @staticmethod
    def _h(tok: str) -> dict:
        return {"Authorization": f"Bearer {tok}"}

    # ------------------------------------------------------------------
    def test_01_security_gate(self) -> None:
        # Wrong code rejected
        r = httpx.post(f"{self.base}/api/auth/login", json={"code": "wrong-code-123"}, timeout=10)
        self.assertEqual(r.status_code, 401)
        # No token -> 401 on protected endpoints
        self.assertEqual(httpx.get(f"{self.base}/api/batches", timeout=10).status_code, 401)
        # Forged token -> 401
        self.assertEqual(
            httpx.get(f"{self.base}/api/batches", headers=self._h("abc.def"), timeout=10).status_code, 401
        )
        # Static web panel is served
        page = httpx.get(f"{self.base}/", timeout=10)
        self.assertEqual(page.status_code, 200)
        self.assertIn("DWS", page.text)
        # Media path traversal blocked
        tok, _ = self._login(MASTER)
        r = httpx.get(
            f"{self.base}/api/media/file", params={"path": str(ROOT / "main.py")}, headers=self._h(tok), timeout=10
        )
        self.assertEqual(r.status_code, 404)

    def test_02_full_batch_pipeline_partner_and_killswitch(self) -> None:
        owner_tok, owner = self._login(MASTER)
        self.assertEqual(owner["role"], "owner")

        # Owner adds a (fake) Gemini key -> stored encrypted, shown masked
        r = httpx.post(
            f"{self.base}/api/admin/api-keys",
            json={"raw_key": "AIzaFAKE-e2e-key-1234567890", "label": "test"},
            headers=self._h(owner_tok), timeout=10,
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("1234567890", json.dumps(r.json()))
        key_id = r.json()["api_key"]["id"]
        # Disable it so the run uses the zero-cost offline generator deterministically
        httpx.post(f"{self.base}/api/admin/api-keys/{key_id}/toggle", json={"is_active": False},
                   headers=self._h(owner_tok), timeout=10)

        # Owner creates partner license (key shown once)
        r = httpx.post(
            f"{self.base}/api/admin/licenses",
            json={"display_name": "Кент", "commission_percent": 40, "hwid_lock_enabled": True},
            headers=self._h(owner_tok), timeout=10,
        )
        self.assertEqual(r.status_code, 200, r.text)
        partner_code = r.json()["plain_code"]
        partner_id = r.json()["license"]["id"]
        self.assertTrue(partner_code.startswith("DWS-PARTNER-"))

        # Partner logs in from his PC; HWID gets bound
        p_tok, partner = self._login(partner_code, hwid="hwid-kent-laptop")
        self.assertEqual(partner["role"], "partner")
        # Same key from another PC is rejected (HWID lock)
        r = httpx.post(f"{self.base}/api/auth/login", json={"code": partner_code, "hwid": "other-pc"}, timeout=10)
        self.assertEqual(r.status_code, 401)
        # Partner cannot reach owner vault
        self.assertEqual(httpx.get(f"{self.base}/api/admin/licenses", headers=self._h(p_tok), timeout=10).status_code, 403)

        # Partner parses a raw list (names only / name|sku|price)
        raw_text = (
            "Бездротові навушники JBL Tune 510BT Black | JBL-510BT | 1699\n"
            "Павербанк Xiaomi Redmi 20000 mAh Black (арт. XM-RPB-20K) 899 грн\n"
            "Миша Logitech G102 Lightsync Black\n"
        )
        r = httpx.post(f"{self.base}/api/ingest/parse-text", json={"text": raw_text}, headers=self._h(p_tok), timeout=10)
        self.assertEqual(r.json()["count"], 3)

        # URL ingest endpoint
        r = httpx.post(f"{self.base}/api/ingest/urls", json={"urls": ["https://a.example/p/1", "ftp://x", "https://a.example/p/1"]},
                       headers=self._h(p_tok), timeout=10)
        self.assertEqual(r.json()["count"], 1)

        # Create batch: Rozetka, live browser mode, relative sandbox target, draft save
        r = httpx.post(
            f"{self.base}/api/batches",
            json={
                "title": "E2E Rozetka",
                "client_name": "Магазин Тест",
                "marketplace": "rozetka",
                "mode": "browser_cdp",
                "price_per_card_uah": 25,
                "raw_text": raw_text,
                "settings": {
                    "target_admin_url": "/sandbox/rozetka",
                    "save_mode": "draft",
                    "human_delay_min_sec": 0.1,
                    "human_delay_max_sec": 0.2,
                    "between_cards_delay_sec": 0.2,
                    "fill_photos": False,
                    "price_markup_percent": 10,
                },
            },
            headers=self._h(p_tok), timeout=15,
        )
        self.assertEqual(r.status_code, 200, r.text)
        batch_id = r.json()["batch"]["id"]

        r = httpx.post(f"{self.base}/api/batches/{batch_id}/start", headers=self._h(p_tok), timeout=15)
        self.assertEqual(r.status_code, 200, r.text)

        deadline = time.time() + 150
        batch = {}
        while time.time() < deadline:
            batch = httpx.get(f"{self.base}/api/batches/{batch_id}/logs", headers=self._h(p_tok), timeout=10).json()["batch"]
            if batch["status"] in ("completed", "failed", "stopped", "paused") and not batch.get("is_live_running"):
                break
            time.sleep(1.0)

        detail = httpx.get(f"{self.base}/api/batches/{batch_id}", headers=self._h(p_tok), timeout=10).json()
        logs_txt = "\n".join(f"[{l['level']}] {l['message']}" for l in detail["logs"])
        self.assertEqual(batch["status"], "completed", logs_txt)
        self.assertEqual(batch["done_items"], 3, logs_txt)
        self.assertEqual(batch["failed_items"], 0, logs_txt)

        products = detail["products"]
        first = products[0]
        gen = first["generated"]
        self.assertTrue(gen["title_uk"])
        self.assertTrue(gen["description_uk"])
        self.assertEqual(gen["sku"], "JBL-510BT")
        self.assertAlmostEqual(float(gen["price"]), 1869.0, delta=1.0)  # 1699 + 10%
        af = first["autofill_result"]
        self.assertTrue(af["success"], af)
        self.assertIn("title", " ".join(af["filled_fields"]))

        # Export file (Rozetka YML/XML) downloads and is valid XML with 3 offers
        r = httpx.get(f"{self.base}/api/batches/{batch_id}/export", headers=self._h(p_tok), timeout=20)
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertIn(b"<offer", r.content)
        self.assertEqual(r.content.count(b"<offer "), 3)

        # Finance: 3 cards * 25 = 75 UAH; partner 40% = 30, owner 45
        httpx.post(f"{self.base}/api/batches/{batch_id}/paid", json={"is_paid": True}, headers=self._h(p_tok), timeout=10)
        fin = httpx.get(f"{self.base}/api/finance/summary", headers=self._h(owner_tok), timeout=10).json()["summary"]
        self.assertEqual(fin["cards_done_total"], 3)
        self.assertAlmostEqual(fin["gross_total_uah"], 75.0)
        self.assertAlmostEqual(fin["partner_share_uah"], 30.0)
        self.assertAlmostEqual(fin["owner_share_uah"], 45.0)
        self.assertAlmostEqual(fin["paid_uah"], 75.0)

        # Windows connector ZIP is pre-configured with the partner's runner token
        r = httpx.get(f"{self.base}/api/runner/download-zip", headers=self._h(p_tok), timeout=15)
        self.assertEqual(r.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        names = zf.namelist()
        self.assertIn("DWS_Cards_Runner/dws_runner.py", names)
        cfg = json.loads(zf.read("DWS_Cards_Runner/runner_config.json").decode("utf-8"))
        self.assertTrue(cfg["runner_token"].startswith("dws_run_"))
        self.assertTrue(cfg["server_ws_url"].endswith("/ws/runner"))
        self.assertGreater(len(zf.read("DWS_Cards_Runner/dws_runner.py")), 2000)

        # Runner WebSocket pairing + heartbeat visible to owner
        async def runner_flow() -> None:
            url = f"{cfg['server_ws_url']}?token={cfg['runner_token']}&hwid=runner-hwid-1"
            async with websockets.connect(url) as ws, httpx.AsyncClient(timeout=10) as ac:
                await ws.send(json.dumps({"type": "heartbeat", "cdp_connected": True, "browser_info": "Chrome/E2E"}))
                await asyncio.sleep(0.6)
                runners = (await ac.get(f"{self.base}/api/runner/connected", headers=self._h(owner_tok))).json()["runners"]
                self.assertTrue(any(x["browser_info"] == "Chrome/E2E" and x["cdp_connected"] for x in runners), runners)

                # Stolen runner_config.json on ANOTHER PC is rejected (runner HWID lock)
                with self.assertRaises(Exception):
                    async with websockets.connect(
                        f"{cfg['server_ws_url']}?token={cfg['runner_token']}&hwid=thief-pc"
                    ) as ws2:
                        await asyncio.wait_for(ws2.recv(), timeout=3)

                # KILL-SWITCH: owner blocks partner -> runner receives revoke and is dropped
                kill_req = asyncio.create_task(
                    ac.post(f"{self.base}/api/admin/licenses/{partner_id}/toggle", json={"is_active": False},
                            headers=self._h(owner_tok))
                )
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                self.assertEqual(msg["type"], "revoked")
                self.assertEqual((await kill_req).status_code, 200)

        asyncio.run(runner_flow())

        # Partner's session token is dead immediately
        self.assertIn(httpx.get(f"{self.base}/api/batches", headers=self._h(p_tok), timeout=10).status_code, (401, 403))
        # And he cannot log in again
        r = httpx.post(f"{self.base}/api/auth/login", json={"code": partner_code, "hwid": "hwid-kent-laptop"}, timeout=10)
        self.assertEqual(r.status_code, 401)
        # Runner with revoked token cannot reconnect
        async def reconnect_denied() -> None:
            url = f"{cfg['server_ws_url']}?token={cfg['runner_token']}&hwid=runner-hwid-1"
            with self.assertRaises(Exception):
                async with websockets.connect(url) as ws:
                    await asyncio.wait_for(ws.recv(), timeout=3)
        asyncio.run(reconnect_denied())

    def test_03_sandbox_one_click_test_all_marketplaces(self) -> None:
        tok, _ = self._login(MASTER)
        for mp in ("prom", "rozetka", "olx", "horoshop"):
            r = httpx.post(f"{self.base}/api/browser/test-sandbox", json={"marketplace": mp}, headers=self._h(tok), timeout=90)
            self.assertEqual(r.status_code, 200, r.text[:400])
            data = r.json()
            self.assertTrue(data["ok"], f"{mp}: {data['result']}")
            self.assertGreaterEqual(len(data["result"]["filled_fields"]), 4, f"{mp}: {data['result']}")


if __name__ == "__main__":
    unittest.main()
