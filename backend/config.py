"""
DWS Cards — Core Configuration & Paths
Zero-bloat, portable configuration for local & VPS deployment.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_default_data_dir = Path("/tmp/dws_cards_data") if os.getenv("VERCEL") else (BASE_DIR / "data")
DATA_DIR = Path(os.getenv("DWS_DATA_DIR", "") or _default_data_dir).resolve()
MEDIA_TEMP_DIR = DATA_DIR / "media_cache"
EXPORTS_DIR = DATA_DIR / "exports"
CHROME_PROFILE_DIR = DATA_DIR / "chrome_seller_profile"
DB_PATH = DATA_DIR / "dws_cards.db"
VAULT_SECRET_FILE = DATA_DIR / ".vault_secret"
FRONTEND_DIR = BASE_DIR / "frontend"
RUNNER_SRC_DIR = BASE_DIR / "runner_client"

for _d in (DATA_DIR, MEDIA_TEMP_DIR, EXPORTS_DIR, CHROME_PROFILE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

APP_NAME = "DWS Cards"
APP_VERSION = "1.0.0"
DEFAULT_HOST = os.getenv("DWS_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.getenv("DWS_PORT", "8765"))
DEFAULT_CDP_URL = os.getenv("DWS_CDP_URL", "http://127.0.0.1:9222")

# Default Master Access Code on first boot (can be changed in Owner Panel or .env)
DEFAULT_OWNER_MASTER_CODE = os.getenv("DWS_MASTER_CODE", "DWS-OWNER-2026")
