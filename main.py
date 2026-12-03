"""
DWS Cards — Application Entrypoint.
Run: python main.py
"""
from __future__ import annotations

import os
import webbrowser
import threading
import time
import uvicorn

from backend.config import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_OWNER_MASTER_CODE


def main() -> None:
    auto_open = os.getenv("DWS_NO_BROWSER", "0") != "1"
    url = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"
    print("=" * 60)
    print("  DWS Cards — Автокомбайн карток товарів (DenisWeb Studio)")
    print(f"  Веб-панель:      {url}")
    print(f"  Майстер-код:     {DEFAULT_OWNER_MASTER_CODE} (змініть у вкладці Захист)")
    print("=" * 60)

    if auto_open:
        def _open() -> None:
            time.sleep(1.2)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(
        "backend.server:app",
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
