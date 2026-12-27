"""
DWS Cards — Remote Windows Runner Hub & Dynamic ZIP Packager.
Allows Partners (or secondary PCs) to download a pre-configured Windows Connector (.zip)
from the Web Dashboard. The Connector pairs via signed `runner_token` + `HWID`,
executes Playwright Chrome CDP actions on the partner's open seller cabinet,
while ALL AI prompts, Gemini keys, card counters, and kill-switches stay on the Owner's server.
"""
from __future__ import annotations

import asyncio
import io
import json
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from .config import BASE_DIR, RUNNER_SRC_DIR


@dataclass
class ConnectedRunner:
    license_id: int
    display_name: str
    hwid: str
    websocket: WebSocket
    connected_at: int = field(default_factory=lambda: int(time.time()))
    last_heartbeat: int = field(default_factory=lambda: int(time.time()))
    cdp_connected: bool = False
    browser_info: str = ""
    open_tabs: list[dict[str, Any]] = field(default_factory=list)
    pending_jobs: dict[str, asyncio.Future] = field(default_factory=dict)
    pending_job_kinds: dict[str, str] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        """'extension' = Chrome-розширення у ВАШОМУ відкритому Chrome; 'python' = старий Windows-конектор."""
        return "extension" if str(self.hwid or "").startswith("ext_") else "python"


class RunnerRejected(Exception):
    """Raised when a lower-priority runner tries to replace the live Chrome extension."""


class RunnerHub:
    """Manages active WebSocket connections from Windows Runner clients."""

    # A heartbeat older than this means the old socket is effectively dead
    STALE_AFTER_SEC = 45

    def __init__(self) -> None:
        self._runners: dict[int, ConnectedRunner] = {}
        self._lock = asyncio.Lock()

    async def register(
        self, license_id: int, display_name: str, hwid: str, websocket: WebSocket
    ) -> ConnectedRunner:
        old_ws_to_close: WebSocket | None = None
        async with self._lock:
            old = self._runners.get(license_id)
            new_kind = "extension" if str(hwid or "").startswith("ext_") else "python"
            # The Chrome extension (user's REAL open Chrome) always has priority:
            # a background Python connector must never kick it out and spawn a separate Chrome.
            if (
                old
                and old.websocket is not websocket
                and old.kind == "extension"
                and new_kind == "python"
                and (int(time.time()) - int(old.last_heartbeat)) < self.STALE_AFTER_SEC
            ):
                raise RunnerRejected(
                    "Chrome-розширення вже підключене — фоновий Python-конектор не потрібен."
                )
            if old and old.websocket is not websocket:
                for fut in old.pending_jobs.values():
                    if not fut.done():
                        fut.set_exception(RuntimeError("Runner reconnected."))
                old.pending_jobs.clear()
                old.pending_job_kinds.clear()
                old_ws_to_close = old.websocket
            runner = ConnectedRunner(
                license_id=license_id,
                display_name=display_name,
                hwid=hwid,
                websocket=websocket,
            )
            self._runners[license_id] = runner
        if old_ws_to_close is not None:
            try:
                await asyncio.wait_for(old_ws_to_close.close(code=1000), timeout=2.0)
            except Exception:
                pass
        return runner

    async def unregister(self, license_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            cur = self._runners.get(license_id)
            if cur and cur.websocket is websocket:
                for fut in cur.pending_jobs.values():
                    if not fut.done():
                        fut.set_exception(RuntimeError("Windows-конектор відключився."))
                self._runners.pop(license_id, None)

    async def disconnect_license(self, license_id: int) -> None:
        """Immediate kill-switch disconnect when Owner revokes a Partner license."""
        async with self._lock:
            cur = self._runners.pop(license_id, None)
            if cur:
                for fut in cur.pending_jobs.values():
                    if not fut.done():
                        fut.set_exception(RuntimeError("Доступ ліцензії заблоковано власником."))
                try:
                    await asyncio.wait_for(
                        cur.websocket.send_json({"type": "revoked", "reason": "Доступ заблоковано власником."}),
                        timeout=2.0,
                    )
                    # Never let a frozen/slow client block the owner's kill-switch request
                    await asyncio.wait_for(cur.websocket.close(code=4003), timeout=2.0)
                except Exception:
                    pass

    def get_runner(self, license_id: int) -> ConnectedRunner | None:
        r = self._runners.get(license_id)
        if r and (int(time.time()) - int(r.last_heartbeat)) > (self.STALE_AFTER_SEC * 2):
            return None
        return r

    def list_connected(self, license_id: int | None = None) -> list[dict[str, Any]]:
        items = []
        for lid, r in list(self._runners.items()):
            if license_id is not None and lid != license_id:
                continue
            items.append(
                {
                    "license_id": r.license_id,
                    "display_name": r.display_name,
                    "hwid": r.hwid,
                    "connected_at": r.connected_at,
                    "last_heartbeat": r.last_heartbeat,
                    "cdp_connected": r.cdp_connected,
                    "browser_info": r.browser_info,
                    "kind": r.kind,
                }
            )
        return items

    async def handle_message(self, runner: ConnectedRunner, data: dict[str, Any]) -> None:
        runner.last_heartbeat = int(time.time())
        msg_type = data.get("type", "")
        if msg_type == "heartbeat":
            runner.cdp_connected = bool(data.get("cdp_connected", False))
            runner.browser_info = str(data.get("browser_info", ""))
            if isinstance(data.get("open_tabs"), list):
                runner.open_tabs = [t for t in data["open_tabs"] if isinstance(t, dict)][:15]
        elif msg_type == "job_result":
            job_id = str(data.get("job_id", ""))
            fut = runner.pending_jobs.pop(job_id, None)
            runner.pending_job_kinds.pop(job_id, None)
            if fut and not fut.done():
                fut.set_result(data.get("result") or {})

    async def dispatch_launch_chrome(
        self,
        license_id: int,
        start_url: str = "https://my.prom.ua",
        timeout_sec: float = 15.0,
    ) -> dict[str, Any]:
        runner = self._runners.get(license_id)
        if not runner:
            raise RuntimeError("Фоновий агент на вашому ПК не підключений.")
        job_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        runner.pending_jobs[job_id] = fut
        try:
            await runner.websocket.send_json(
                {
                    "type": "launch_chrome",
                    "job_id": job_id,
                    "start_url": start_url,
                }
            )
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        finally:
            runner.pending_jobs.pop(job_id, None)

    async def dispatch_autofill(
        self,
        license_id: int,
        card_payload: dict[str, Any],
        marketplace: str,
        settings_payload: dict[str, Any],
        image_download_urls: list[str],
        timeout_sec: float = 600.0,
    ) -> dict[str, Any]:
        runner = self._runners.get(license_id)
        if not runner:
            raise RuntimeError("Windows-конектор партнера не підключений.")

        job_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        runner.pending_jobs[job_id] = fut
        runner.pending_job_kinds[job_id] = "autofill"
        try:
            await runner.websocket.send_json(
                {
                    "type": "autofill_job",
                    "job_id": job_id,
                    "marketplace": marketplace,
                    "card": card_payload,
                    "settings": settings_payload,
                    "image_urls": image_download_urls,
                }
            )
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        finally:
            runner.pending_jobs.pop(job_id, None)
            runner.pending_job_kinds.pop(job_id, None)

    async def cancel_active_jobs(self, license_id: int, kind: str | None = None) -> None:
        """Immediately aborts in-flight jobs on the connected Chrome extension/runner (optionally scoped by kind: 'agent'|'autofill')."""
        runner = self._runners.get(license_id)
        if not runner:
            return
        try:
            payload: dict[str, Any] = {"type": "cancel_job"}
            if kind:
                payload["job_kind"] = kind
            await asyncio.wait_for(runner.websocket.send_json(payload), timeout=2.0)
        except Exception:
            pass
        for job_id, fut in list(runner.pending_jobs.items()):
            j_kind = runner.pending_job_kinds.get(job_id, "")
            if kind and j_kind and j_kind != kind:
                continue
            if not fut.done():
                fut.cancel()
            runner.pending_jobs.pop(job_id, None)
            runner.pending_job_kinds.pop(job_id, None)

    async def send_manual_continue(self, license_id: int) -> bool:
        runner = self._runners.get(license_id)
        if not runner:
            return False
        try:
            await runner.websocket.send_json({"type": "manual_continue"})
            return True
        except Exception:
            return False

    async def dispatch_vision_task(
        self,
        license_id: int,
        goal: str,
        start_url: str = "",
        marketplace: str = "universal",
        max_steps: int = 8,
        product_query: str = "",
        field_updates: dict[str, Any] | None = None,
        save_after: bool = False,
        prefer_open_tab: bool = False,
        timeout_sec: float = 150.0,
    ) -> dict[str, Any]:
        runner = self._runners.get(license_id)
        if not runner or runner.kind != "extension":
            raise RuntimeError("Chrome-розширення CartoApp не підключене у вашому браузері.")
        job_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        runner.pending_jobs[job_id] = fut
        try:
            await runner.websocket.send_json(
                {
                    "type": "vision_task",
                    "job_id": job_id,
                    "goal": goal,
                    "start_url": start_url,
                    "marketplace": marketplace,
                    "max_steps": max_steps,
                    "product_query": product_query,
                    "field_updates": field_updates or {},
                    "save_after": bool(save_after),
                    "prefer_open_tab": bool(prefer_open_tab),
                }
            )
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        finally:
            runner.pending_jobs.pop(job_id, None)

    async def dispatch_agent_command(
        self,
        license_id: int,
        command: str,
        payload: dict[str, Any],
        timeout_sec: float = 180.0,
    ) -> dict[str, Any]:
        """
        STRICTLY ISOLATED AI Chat Agent WebSocket dispatcher.
        Routed in Chrome extension directly to standalone `ai_agent_runner.js`
        (never touches batch `autofill_job` or `autofill_engine.js`).
        """
        runner = self.get_runner(license_id)
        if not runner or runner.kind != "extension":
            raise RuntimeError("Chrome-розширення CartoApp не підключене у вашому браузері.")
        job_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        runner.pending_jobs[job_id] = fut
        runner.pending_job_kinds[job_id] = "agent"
        try:
            await runner.websocket.send_json(
                {
                    "type": "agent_command",
                    "job_id": job_id,
                    "command": str(command or "").strip(),
                    "payload": payload or {},
                }
            )
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        except asyncio.TimeoutError:
            try:
                await asyncio.wait_for(
                    runner.websocket.send_json({"type": "cancel_job", "job_kind": "agent"}),
                    timeout=1.5,
                )
            except Exception:
                pass
            raise RuntimeError(f"Таймаут виконання команди агента «{command}» ({int(timeout_sec)}с).")
        finally:
            runner.pending_jobs.pop(job_id, None)
            runner.pending_job_kinds.pop(job_id, None)


def build_windows_runner_zip(server_base_url: str, runner_token: str, display_name: str) -> bytes:
    """
    Dynamically builds `DWS_Cards_Runner_Win.zip` in memory containing:
      - runner_config.json (pre-configured with server URL & signed runner_token)
      - dws_runner.py (lightweight Chrome CDP bridge)
      - 1_Запустити_Chrome_Профіль.bat
      - 2_Запустити_Конектор.bat
      - ІНСТРУКЦІЯ.txt
    """
    buf = io.BytesIO()
    ws_url = (
        server_base_url.rstrip("/")
        .replace("https://", "wss://")
        .replace("http://", "ws://")
        + "/ws/runner"
    )

    config_data = {
        "server_http_url": server_base_url.rstrip("/"),
        "server_ws_url": ws_url,
        "runner_token": runner_token,
        "cdp_url": "http://127.0.0.1:9222",
        "partner_name": display_name,
    }

    chrome_bat = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title DWS Cards - Робочий Chrome (Порт 9222)\r\n"
        "echo Запускаємо робочий профіль Chrome на порту 9222...\r\n"
        "set PROFILE_DIR=%~dp0ChromeSellerProfile\r\n"
        "if exist \"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe\" (\r\n"
        "    start \"\" \"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe\" --remote-debugging-port=9222 --user-data-dir=\"%PROFILE_DIR%\"\r\n"
        ") else if exist \"C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe\" (\r\n"
        "    start \"\" \"C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe\" --remote-debugging-port=9222 --user-data-dir=\"%PROFILE_DIR%\"\r\n"
        ") else (\r\n"
        "    start msedge --remote-debugging-port=9222 --user-data-dir=\"%PROFILE_DIR%\"\r\n"
        ")\r\n"
        "echo Готово! Залогіньтесь у кабінет Prom / Rozetka / OLX / Хорошоп у відкритому вікні.\r\n"
        "pause\r\n"
    )

    runner_bat = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title DWS Cards - Windows Конектор\r\n"
        "cd /d \"%~dp0\"\r\n"
        "echo Перевірка залежностей конектора...\r\n"
        "python -c \"import playwright, websockets, httpx\" 2>nul || (\r\n"
        "    echo Встановлюємо легкі бібліотеки для конектора...\r\n"
        "    python -m pip install playwright websockets httpx\r\n"
        ")\r\n"
        "echo Запуск DWS Cards Windows Конектора...\r\n"
        "python dws_runner.py\r\n"
        "pause\r\n"
    )

    readme_txt = (
        "========================================================\r\n"
        "  DWS Cards — Windows Конектор (DenisWeb Studio)\r\n"
        "========================================================\r\n\r\n"
        f"Профіль прив'язано до: {display_name}\r\n\r\n"
        "ЯК КОРИСТУВАТИСЯ (3 ПРОСТІ КРОКИ):\r\n"
        "1. Запустіть '1_Запустити_Chrome_Профіль.bat' — відкриється окремий робочий Chrome.\r\n"
        "   Увійдіть у ньому в кабінет продавця (Prom.ua, Rozetka, OLX, Хорошоп тощо).\r\n"
        "2. Запустіть '2_Запустити_Конектор.bat' — конектор підключиться до сервера DWS Cards.\r\n"
        "3. Перейдіть на сайт веб-панелі DWS Cards, завантажте товари і натисніть 'СТАРТ'.\r\n"
        "   Конектор сам заповнить усі картки у вашому відкритому браузері як жива людина!\r\n\r\n"
        "УВАГА: Не передавайте файл runner_config.json третім особам — токен прив'язується до вашого ПК (HWID).\r\n"
    )

    runner_script_path = RUNNER_SRC_DIR / "dws_runner.py"
    runner_code = runner_script_path.read_text(encoding="utf-8") if runner_script_path.exists() else ""

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "DWS_Cards_Runner/runner_config.json",
            json.dumps(config_data, indent=2, ensure_ascii=False),
        )
        zf.writestr("DWS_Cards_Runner/1_Запустити_Chrome_Профіль.bat", chrome_bat)
        zf.writestr("DWS_Cards_Runner/2_Запустити_Конектор.bat", runner_bat)
        zf.writestr("DWS_Cards_Runner/ІНСТРУКЦІЯ.txt", readme_txt)
        zf.writestr("DWS_Cards_Runner/dws_runner.py", runner_code)

    return buf.getvalue()


runner_hub = RunnerHub()
