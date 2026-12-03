"""
DWS Cards — Local Chrome / Edge CDP Session Manager (Port 9222).
Handles:
  - Auto-discovering Chrome / Chromium / Edge executable on Windows
  - Spawning a dedicated Seller Profile Chrome with `--remote-debugging-port=9222`
    so sellers stay logged into Prom.ua, Rozetka, OLX, and Хорошоп with 0 CAPTCHAs
  - Querying live CDP health, browser version, and open seller tabs via `httpx`
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from ..config import CHROME_PROFILE_DIR, DEFAULT_CDP_URL


def find_chrome_executable() -> str | None:
    """Finds installed Google Chrome (or Edge/Chromium fallback) on Windows/Linux/macOS."""
    env_override = os.getenv("DWS_CHROME_PATH", "").strip()
    if env_override and Path(env_override).is_file():
        return env_override

    candidates: list[Path] = []
    if sys.platform == "win32":
        prog_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")

        for root in filter(None, [prog_files, prog_x86, local_app]):
            base = Path(root)
            candidates.extend(
                [
                    base / "Google" / "Chrome" / "Application" / "chrome.exe",
                    base / "Chromium" / "Application" / "chrome.exe",
                    base / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
                    base / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                ]
            )

    for cand in candidates:
        if cand.is_file():
            return str(cand)

    for bin_name in ("chrome", "google-chrome", "google-chrome-stable", "chromium", "msedge"):
        found = shutil.which(bin_name)
        if found:
            return found

    return None


def launch_seller_chrome(
    port: int = 9222,
    profile_dir: Path = CHROME_PROFILE_DIR,
    start_url: str = "https://my.prom.ua",
) -> dict[str, Any]:
    """
    Spawns a detached Seller Chrome window with persistent `profile_dir` and CDP port.
    """
    exe = find_chrome_executable()
    if not exe:
        return {
            "ok": False,
            "error": "Не знайдено Google Chrome або Microsoft Edge на цьому ПК.",
            "cdp_url": f"http://127.0.0.1:{port}",
        }

    prof_path = Path(profile_dir).resolve()
    prof_path.mkdir(parents=True, exist_ok=True)

    args = [
        exe,
        f"--remote-debugging-port={int(port)}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={prof_path}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
    ]
    if start_url and start_url.strip():
        args.append(start_url.strip())

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        creationflags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        popen_kwargs["creationflags"] = creationflags
    else:
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(args, **popen_kwargs)
        return {
            "ok": True,
            "pid": proc.pid,
            "executable": exe,
            "port": int(port),
            "cdp_url": f"http://127.0.0.1:{int(port)}",
            "profile_dir": str(prof_path),
            "start_url": start_url,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Помилка запуску браузера: {exc}",
            "executable": exe,
            "cdp_url": f"http://127.0.0.1:{int(port)}",
        }


async def check_cdp_status(cdp_url: str = DEFAULT_CDP_URL) -> dict[str, Any]:
    """
    Queries `{cdp_url}/json/version` and `{cdp_url}/json/list` via httpx
    to report live connection state, browser build, and open seller cabinet tabs.
    """
    base = (cdp_url or DEFAULT_CDP_URL).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            ver_resp = await client.get(f"{base}/json/version")
            if ver_resp.status_code != 200:
                return {
                    "connected": False,
                    "cdp_url": base,
                    "browser": "",
                    "web_socket_debugger_url": "",
                    "tabs_count": 0,
                    "tabs": [],
                    "error": f"HTTP {ver_resp.status_code} from {base}/json/version",
                }
            ver_data = ver_resp.json()

            tabs_raw: list[dict[str, Any]] = []
            try:
                list_resp = await client.get(f"{base}/json/list")
                if list_resp.status_code == 200 and isinstance(list_resp.json(), list):
                    tabs_raw = list_resp.json()
            except Exception:
                tabs_raw = []

            tabs = [
                {
                    "id": str(t.get("id") or ""),
                    "title": str(t.get("title") or ""),
                    "url": str(t.get("url") or ""),
                    "type": str(t.get("type") or ""),
                }
                for t in tabs_raw
                if t.get("type", "page") == "page" or t.get("url")
            ]

            return {
                "connected": True,
                "cdp_url": base,
                "browser": str(ver_data.get("Browser") or "Chrome CDP"),
                "protocol_version": str(ver_data.get("Protocol-Version") or ""),
                "web_socket_debugger_url": str(ver_data.get("webSocketDebuggerUrl") or ""),
                "tabs_count": len(tabs),
                "tabs": tabs,
                "error": "",
            }
    except Exception as exc:
        return {
            "connected": False,
            "cdp_url": base,
            "browser": "",
            "web_socket_debugger_url": "",
            "tabs_count": 0,
            "tabs": [],
            "error": str(exc),
        }
