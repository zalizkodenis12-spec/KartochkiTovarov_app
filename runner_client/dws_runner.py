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
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import websockets
from playwright.async_api import async_playwright

try:
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)
except Exception:
    pass

MARKETPLACE_DEFAULT_URLS: dict[str, str] = {
    "zakupka": "https://my.zakupka.com/cabinet/products/create/",
    "prom": "https://my.prom.ua/cms/product/create",
    "bigl": "https://my.prom.ua/cms/product/create",
    "rozetka": "https://seller.rozetka.com.ua/main/goods/add",
    "olx": "https://www.olx.ua/d/uk/adding/",
    "horoshop": "https://admin.horoshop.ua/",
}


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


async def human_select_best(page: Any, selector: str, desired: str, min_d: float, max_d: float) -> bool:
    if not desired:
        return False
    loc = page.locator(selector).first
    if await loc.count() == 0:
        return False
    try:
        opts = await loc.evaluate(
            "el => Array.from(el.options || []).map(o => ({v: o.value, t: (o.textContent || '').trim()}))"
        )
    except Exception:
        return False
    want = desired.lower().strip()
    best_val = None
    for o in opts:
        if not o["v"]:
            continue
        tl = o["t"].lower()
        vl = o["v"].lower()
        if want == tl or want == vl or want in tl or tl in want:
            best_val = o["v"]
            break
    if not best_val:
        return False
    await loc.scroll_into_view_if_needed()
    await loc.select_option(value=best_val)
    await asyncio.sleep(random.uniform(min_d * 0.3, max_d * 0.5))
    return True


async def fill_dynamic_specs_on_page(
    page: Any, specs: dict[str, str], min_d: float, max_d: float
) -> list[str]:
    """Matches card specs to visible inputs/selects labeled by <label> or [data-spec-label]."""
    if not specs:
        return []
    filled_specs: list[str] = []
    try:
        dom_fields = await page.evaluate(
            """() => {
                const out = [];
                document.querySelectorAll('input:not([type=hidden]):not([type=file]):not([type=submit]):not([type=button]), select, textarea').forEach((el, idx) => {
                    const rect = el.getBoundingClientRect();
                    if (rect.width === 0 && rect.height === 0) return;
                    let lbl = el.dataset.specLabel || el.getAttribute('aria-label') || el.placeholder || '';
                    if (!lbl && el.id) {
                        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                        if (l) lbl = (l.textContent || '').trim();
                    }
                    if (!lbl) {
                        const parent = el.closest('.field, .form-group, .param-row, tr, div');
                        const l = parent ? parent.querySelector('label, th, .label') : null;
                        if (l) lbl = (l.textContent || '').trim();
                    }
                    if (!lbl) return;
                    const sel = el.id ? '#' + CSS.escape(el.id) : (el.name ? `${el.tagName.toLowerCase()}[name="${el.name}"]` : '');
                    if (!sel) return;
                    out.push({ label: lbl, tag: el.tagName.toLowerCase(), selector: sel });
                });
                return out;
            }"""
        )
    except Exception:
        return []

    for spec_k, spec_v in specs.items():
        if not spec_k or not spec_v:
            continue
        sk = spec_k.lower().strip()
        for f in dom_fields:
            fl = f["label"].lower().strip().rstrip("*:")
            if sk == fl or sk in fl or fl in sk:
                if f["tag"] == "select":
                    if await human_select_best(page, f["selector"], str(spec_v), min_d, max_d):
                        filled_specs.append(f"spec:{spec_k}")
                        break
                else:
                    if await human_fill_input(page, f["selector"], str(spec_v), min_d, max_d):
                        filled_specs.append(f"spec:{spec_k}")
                        break
    return filled_specs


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

    target_url = (
        str(settings.get("target_admin_url") or "").strip()
        or MARKETPLACE_DEFAULT_URLS.get(marketplace, "")
    )

    # Auto-launch visible Seller Chrome if not already running on CDP port
    ok_cdp, _ = await check_local_cdp(cdp_url)
    if not ok_cdp:
        print(f"[CHROME] Робочий Chrome ще не відкрито — запускаю автоматично ({target_url or 'https://my.zakupka.com'})...")
        launch_res = launch_local_chrome_cdp(start_url=target_url or "https://my.zakupka.com")
        if not launch_res.get("ok"):
            return {
                "success": False,
                "marketplace": marketplace,
                "error": launch_res.get("message", "Не вдалося запустити Chrome."),
                "filled_fields": [],
            }
        for _ in range(24):
            await asyncio.sleep(0.5)
            ok_cdp, _ = await check_local_cdp(cdp_url)
            if ok_cdp:
                break
        if not ok_cdp:
            return {
                "success": False,
                "marketplace": marketplace,
                "error": "Chrome відкрився, але порт CDP 9222 не відповів за 12 сек.",
                "filled_fields": [],
            }

    with tempfile.TemporaryDirectory(prefix="dws_card_imgs_") as tmp_str:
        local_imgs = await download_temp_images(image_urls, runner_token, Path(tmp_str))
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = context.pages[0] if context.pages else await context.new_page()
            try:
                await page.bring_to_front()
            except Exception:
                pass

            if target_url:
                cur_url = (page.url or "").lower()
                if target_url.lower() not in cur_url:
                    await page.goto(target_url, wait_until="domcontentloaded")
                    await asyncio.sleep(random.uniform(min_d, max_d))

            # If redirected to a login screen, wait up to 90s for the seller to sign in once
            try:
                has_pw = await page.locator('input[type="password"]').count() > 0
                is_auth_url = any(tok in (page.url or "").lower() for tok in ("/login", "/signin", "/auth", "passport"))
                if has_pw or is_auth_url:
                    print("[ВХІД] Потрібен вхід у кабінет маркетплейсу — увійдіть у відкритому Chrome, бот чекає до 90 сек...")
                    for _ in range(45):
                        await asyncio.sleep(2.0)
                        has_pw = await page.locator('input[type="password"]').count() > 0
                        is_auth_url = any(tok in (page.url or "").lower() for tok in ("/login", "/signin", "/auth", "passport"))
                        if not has_pw and not is_auth_url:
                            print("[ВХІД] Авторизацію виявлено! Переходжу до форми товару...")
                            if target_url and target_url.lower() not in (page.url or "").lower():
                                await page.goto(target_url, wait_until="domcontentloaded")
                                await asyncio.sleep(random.uniform(min_d, max_d))
                            break
            except Exception:
                pass

            # If landed on a product list page (e.g. /cabinet/tovary-foto/), auto-click "Додати товар"
            try:
                has_title_field = await page.locator(
                    'input[name*="name" i], input[name*="title" i], input[placeholder*="назв" i]'
                ).count() > 0
                if not has_title_field:
                    for add_sel in [
                        'a:has-text("Додати товар")',
                        'button:has-text("Додати товар")',
                        'a:has-text("Добавить товар")',
                        'button:has-text("Добавить товар")',
                        'a:has-text("Додати позицію")',
                        'a:has-text("Створити товар")',
                        'a[href*="create" i]',
                        'a[href*="add" i]',
                    ]:
                        add_btn = page.locator(add_sel).first
                        if await add_btn.count() > 0 and await add_btn.is_visible():
                            print(f"[НАВІГАЦІЯ] Натискаю кнопку додавання товару ({add_sel})...")
                            await add_btn.click()
                            await asyncio.sleep(random.uniform(1.2, 2.2))
                            break
            except Exception:
                pass

            # Category select first (triggers dynamic category characteristics on Rozetka/Zakupka/Prom)
            if settings.get("fill_category", True) and (card.get("category_hint") or card.get("category_id")):
                cat_val = str(card.get("category_hint") or card.get("category_id"))
                for sel in [
                    'select[name*="category" i]',
                    'select[id*="category" i]',
                    'select[name*="group" i]',
                ]:
                    if await human_select_best(page, sel, cat_val, min_d, max_d):
                        filled.append("category")
                        await asyncio.sleep(0.5)
                        break

            if settings.get("fill_title", True) and card.get("title_uk"):
                for sel in [
                    'input[name*="name_uk" i]',
                    'input[name*="title_uk" i]',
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

            if settings.get("fill_specs", True) and card.get("brand"):
                for sel in [
                    'input[name*="brand" i]',
                    'input[name*="vendor" i]',
                    'input[name*="manufacturer" i]',
                    'input[placeholder*="бренд" i]',
                    'input[placeholder*="виробник" i]',
                ]:
                    if await human_fill_input(page, sel, card["brand"], min_d, max_d):
                        filled.append("brand")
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

            if settings.get("fill_keywords", True) and card.get("keywords_uk"):
                kw_str = ", ".join(card["keywords_uk"]) if isinstance(card["keywords_uk"], list) else str(card["keywords_uk"])
                for sel in [
                    'input[name*="keyword" i]',
                    'input[name*="tag" i]',
                    'textarea[name*="keyword" i]',
                    'input[placeholder*="ключ" i]',
                ]:
                    if await human_fill_input(page, sel, kw_str, min_d, max_d):
                        filled.append("keywords")
                        break

            if settings.get("fill_description", True) and (card.get("description_uk") or card.get("description_html_uk")):
                desc_plain = card.get("description_uk") or ""
                desc_html = card.get("description_html_uk") or desc_plain
                desc_done = False
                # Try contenteditable / rich-text editors first if present
                ce = page.locator('[contenteditable="true"]').first
                if await ce.count() > 0:
                    try:
                        await ce.scroll_into_view_if_needed()
                        await ce.click()
                        await ce.evaluate("(el, html) => { el.innerHTML = html; el.dispatchEvent(new Event('input', {bubbles:true})); }", desc_html)
                        filled.append("description")
                        desc_done = True
                    except Exception:
                        pass
                if not desc_done:
                    for sel in [
                        'textarea[name*="desc" i]',
                        'textarea[placeholder*="опис" i]',
                        "textarea",
                    ]:
                        if await human_fill_input(page, sel, desc_plain, min_d, max_d):
                            filled.append("description")
                            break

            # Fill dynamic characteristics / specs
            if settings.get("fill_specs", True) and isinstance(card.get("specs"), dict):
                spec_map = dict(card["specs"])
                if card.get("country") and "Країна виробник" not in spec_map:
                    spec_map["Країна виробник"] = str(card["country"])
                filled.extend(await fill_dynamic_specs_on_page(page, spec_map, min_d, max_d))

            if settings.get("fill_photos", True) and local_imgs:
                file_inp = page.locator('input[type="file"]').first
                if await file_inp.count() > 0:
                    await file_inp.set_input_files(local_imgs)
                    filled.append("photos")
                    await asyncio.sleep(random.uniform(min_d, max_d))

            save_mode = settings.get("save_mode", "draft")
            if save_mode != "fill_only_no_submit":
                btn_selectors = (
                    ['button[data-save-mode="draft"]', 'button:has-text("Чернетк")', 'button[data-action="draft"]', 'button[type="submit"]']
                    if save_mode == "draft"
                    else ['button[data-save-mode="publish"]', 'button:has-text("Опублікувати")', 'button:has-text("Зберегти")', 'button[type="submit"]']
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
