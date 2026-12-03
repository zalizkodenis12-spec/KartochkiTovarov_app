"""
DWS Cards — Lightweight Standalone Windows Connector (Runner).
Connects partner's local Chrome (CDP port 9222) to the central DWS Cards Web Server.
All AI logic, prompts, API keys, and license controls remain strictly on the server.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import random
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import websockets
from playwright.async_api import async_playwright


def find_local_chrome() -> str | None:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def launch_local_chrome_cdp(start_url: str = "https://my.prom.ua", port: int = 9222) -> dict[str, Any]:
    exe = find_local_chrome()
    if not exe:
        return {"ok": False, "message": "Google Chrome / Edge не знайдено на ПК."}
    profile_dir = Path(os.path.expandvars(r"%LOCALAPPDATA%\CartoApp\ChromeSellerProfile"))
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "--new-window",
        "--no-first-run",
        "--no-default-browser-check",
        start_url or "https://my.prom.ua",
    ]
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1  # SW_SHOWNORMAL — force visible window on desktop
    subprocess.Popen(
        cmd,
        startupinfo=si,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {
        "ok": True,
        "message": "Робочий Chrome відкрито на вашому ПК (порт 9222)!",
        "cdp_url": f"http://127.0.0.1:{port}",
    }


def get_machine_hwid() -> str:
    raw = f"dws-hwid-v1|{platform.node()}|{platform.machine()}|{uuid.getnode()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


async def check_local_cdp(cdp_url: str) -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            r = await client.get(f"{cdp_url.rstrip('/')}/json/version")
            if r.status_code == 200:
                info = r.json()
                return True, info.get("Browser", "Chrome CDP")
    except Exception:
        pass
    return False, ""


async def download_temp_images(
    image_urls: list[str], runner_token: str, temp_dir: Path
) -> list[str]:
    saved: list[str] = []
    if not image_urls:
        return saved
    headers = {"X-Runner-Token": runner_token}
    async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
        for idx, url in enumerate(image_urls):
            try:
                resp = await client.get(url)
                if resp.status_code == 200 and len(resp.content) > 500:
                    dest = temp_dir / f"card_img_{idx + 1}.jpg"
                    dest.write_bytes(resp.content)
                    saved.append(str(dest))
            except Exception:
                continue
    return saved


async def human_fill_input(page: Any, selector: str, value: str, min_d: float, max_d: float) -> bool:
    if not value:
        return False
    loc = page.locator(selector).first
    if await loc.count() == 0:
        return False
    await loc.scroll_into_view_if_needed()
    await asyncio.sleep(random.uniform(min_d * 0.3, max_d * 0.4))
    await loc.click()
    await loc.fill("")
    if len(value) <= 90:
        await loc.press_sequentially(value, delay=random.randint(12, 32))
    else:
        await loc.fill(value)
    await asyncio.sleep(random.uniform(min_d * 0.4, max_d * 0.6))
    return True


async def execute_cdp_autofill_job(
    cdp_url: str,
    runner_token: str,
    job: dict[str, Any],
) -> dict[str, Any]:
    started = time.perf_counter()
    card = job.get("card") or {}
    settings = job.get("settings") or {}
    marketplace = job.get("marketplace", "universal")
    image_urls = job.get("image_urls") or []
    min_d = float(settings.get("human_delay_min_sec", 1.0))
    max_d = float(settings.get("human_delay_max_sec", 2.5))
    filled: list[str] = []

    with tempfile.TemporaryDirectory(prefix="dws_card_imgs_") as tmp_str:
        local_imgs = await download_temp_images(image_urls, runner_token, Path(tmp_str))
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = context.pages[0] if context.pages else await context.new_page()

            target_url = str(settings.get("target_admin_url") or "").strip()
            if target_url:
                await page.goto(target_url, wait_until="domcontentloaded")
                await asyncio.sleep(random.uniform(min_d, max_d))

            if settings.get("fill_title", True) and card.get("title_uk"):
                for sel in [
                    'input[name*="name" i]',
                    'input[name*="title" i]',
                    'input[placeholder*="назв" i]',
                    'input[placeholder*="заголовок" i]',
                ]:
                    if await human_fill_input(page, sel, card["title_uk"], min_d, max_d):
                        filled.append("title")
                        break

            if settings.get("fill_sku", True) and card.get("sku"):
                for sel in [
                    'input[name*="sku" i]',
                    'input[name*="article" i]',
                    'input[name*="code" i]',
                    'input[placeholder*="артикул" i]',
                ]:
                    if await human_fill_input(page, sel, card["sku"], min_d, max_d):
                        filled.append("sku")
                        break

            if settings.get("fill_price", True) and card.get("price") is not None:
                for sel in [
                    'input[name*="price" i]',
                    'input[placeholder*="цін" i]',
                    'input[placeholder*="цен" i]',
                ]:
                    if await human_fill_input(page, sel, str(card["price"]), min_d, max_d):
                        filled.append("price")
                        break

            if settings.get("fill_description", True) and card.get("description_uk"):
                for sel in [
                    'textarea[name*="desc" i]',
                    'textarea[placeholder*="опис" i]',
                    "textarea",
                ]:
                    if await human_fill_input(page, sel, card["description_uk"], min_d, max_d):
                        filled.append("description")
                        break

            if settings.get("fill_photos", True) and local_imgs:
                file_inp = page.locator('input[type="file"]').first
                if await file_inp.count() > 0:
                    await file_inp.set_input_files(local_imgs)
                    filled.append("photos")
                    await asyncio.sleep(random.uniform(min_d, max_d))

            save_mode = settings.get("save_mode", "draft")
            if save_mode != "fill_only_no_submit":
                btn_selectors = (
                    ['button:has-text("Чернетк")', 'button[data-action="draft"]', 'button[type="submit"]']
                    if save_mode == "draft"
                    else ['button:has-text("Опублікувати")', 'button:has-text("Зберегти")', 'button[type="submit"]']
                )
                for bsel in btn_selectors:
                    btn = page.locator(bsel).first
                    if await btn.count() > 0:
                        await btn.click()
                        await asyncio.sleep(random.uniform(min_d, max_d))
                        break

            return {
                "success": len(filled) > 0,
                "marketplace": marketplace,
                "saved_as": save_mode,
                "product_url": page.url,
                "filled_fields": filled,
                "warnings": [],
                "validation_errors_fixed": [],
                "error": "" if filled else "Не знайдено відповідних полів на відкритій вкладці.",
                "duration_sec": round(time.perf_counter() - started, 2),
            }


async def run_connector() -> None:
    cfg_path = Path(__file__).resolve().parent / "runner_config.json"
    if not cfg_path.exists():
        print("[ПОМИЛКА] Не знайдено runner_config.json поруч із скриптом!")
        return

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    ws_url = cfg["server_ws_url"]
    token = cfg["runner_token"]
    cdp_url = cfg.get("cdp_url", "http://127.0.0.1:9222")
    hwid = get_machine_hwid()

    print("====================================================")
    print("  DWS Cards — Windows Конектор активовано")
    print(f"  Пристрій HWID: {hwid}")
    print(f"  Chrome CDP:    {cdp_url}")
    print("====================================================")

    while True:
        try:
            connect_url = f"{ws_url}?token={token}&hwid={hwid}"
            async with websockets.connect(connect_url, ping_interval=20, ping_timeout=20) as ws:
                print("[OK] З'єднано з центральним сервером DWS Cards!")

                async def heartbeat_loop() -> None:
                    while True:
                        ok_cdp, b_info = await check_local_cdp(cdp_url)
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "heartbeat",
                                    "cdp_connected": ok_cdp,
                                    "browser_info": b_info,
                                }
                            )
                        )
                        await asyncio.sleep(8.0)

                hb_task = asyncio.create_task(heartbeat_loop())
                try:
                    async for raw_msg in ws:
                        msg = json.loads(raw_msg)
                        mtype = msg.get("type")
                        if mtype == "revoked":
                            print(f"[СТОП] {msg.get('reason', 'Доступ вимкнено власником.')}")
                            return
                        if mtype == "launch_chrome":
                            job_id = msg["job_id"]
                            s_url = str(msg.get("start_url") or "https://my.prom.ua")
                            res = launch_local_chrome_cdp(start_url=s_url)
                            await ws.send(
                                json.dumps(
                                    {"type": "job_result", "job_id": job_id, "result": res},
                                    ensure_ascii=False,
                                )
                            )
                            continue
                        if mtype == "autofill_job":
                            job_id = msg["job_id"]
                            title = (msg.get("card") or {}).get("title_uk", "Товар")
                            print(f"[РОБОТА] Заповнюю картку: {title}...")
                            try:
                                res = await execute_cdp_autofill_job(cdp_url, token, msg)
                                print(f"  -> Готово ({', '.join(res.get('filled_fields', []))})")
                            except Exception as exc:
                                res = {
                                    "success": False,
                                    "marketplace": msg.get("marketplace", ""),
                                    "error": str(exc),
                                    "filled_fields": [],
                                }
                                print(f"  -> Помилка: {exc}")
                            await ws.send(
                                json.dumps(
                                    {"type": "job_result", "job_id": job_id, "result": res},
                                    ensure_ascii=False,
                                )
                            )
                finally:
                    hb_task.cancel()
        except Exception as exc:
            print(f"[ОЧІКУВАННЯ] Перепідключення через 5 сек ({exc})...")
            await asyncio.sleep(5.0)


if __name__ == "__main__":
    try:
        asyncio.run(run_connector())
    except KeyboardInterrupt:
        print("\nКонектор зупинено.")
