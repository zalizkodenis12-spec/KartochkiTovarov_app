"""
DWS Cards — Persistent SQLite Engine (WAL mode, crash-safe queue for 500+ card batches).
Stores:
  - Licenses (Owner & Partner accounts, kill-switch, HWID lock, commission %)
  - Gemini API Key Pool (encrypted at rest, RPM/RPD counters, automatic cooldowns)
  - Batches & Products queue (checkpointed per item so nothing is ever lost)
  - Site DOM Mappings cache (0-token field selector reuse per domain/marketplace)
  - Partner Billing Ledger (transparent card count & UAH split calculation)
"""
from __future__ import annotations

import atexit
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from .config import DB_PATH, DEFAULT_OWNER_MASTER_CODE
from .security import (
    decrypt_secret,
    encrypt_secret,
    generate_runner_token,
    hash_access_code,
    mask_api_key,
    verify_access_code_hash,
)


class Database:
    """Thread-safe, WAL-enabled SQLite persistence layer with optional Postgres cloud snapshot sync."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._pg_url = os.getenv("DATABASE_URL", "").strip() if self.db_path.resolve() == DB_PATH.resolve() else ""
        self._backup_timer: threading.Timer | None = None
        self._restore_from_cloud_pg()
        self._init_schema()
        self._ensure_default_owner()
        if self._pg_url:
            atexit.register(self.flush_cloud_backup)

    def _restore_from_cloud_pg(self) -> None:
        if not self._pg_url:
            return
        try:
            import psycopg  # type: ignore

            with psycopg.connect(self._pg_url, connect_timeout=10) as pg:
                pg.execute(
                    "CREATE TABLE IF NOT EXISTS carto_sqlite_snapshots (id INTEGER PRIMARY KEY, data BYTEA NOT NULL, updated_at BIGINT NOT NULL)"
                )
                row = pg.execute("SELECT data FROM carto_sqlite_snapshots WHERE id = 1").fetchone()
                if row and row[0]:
                    self.db_path.write_bytes(bytes(row[0]))
        except Exception:
            pass

    def flush_cloud_backup(self) -> None:
        if not self._pg_url or not self.db_path.exists():
            return
        try:
            import psycopg  # type: ignore

            tmp_bak = self.db_path.with_suffix(".bak.db")
            with self._lock:
                src = sqlite3.connect(str(self.db_path), timeout=15.0)
                dst = sqlite3.connect(str(tmp_bak), timeout=15.0)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
                    src.close()
            raw = tmp_bak.read_bytes()
            tmp_bak.unlink(missing_ok=True)
            with psycopg.connect(self._pg_url, connect_timeout=10) as pg:
                pg.execute(
                    """
                    INSERT INTO carto_sqlite_snapshots (id, data, updated_at)
                    VALUES (1, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at
                    """,
                    (raw, int(time.time())),
                )
        except Exception:
            pass

    def _schedule_cloud_backup(self) -> None:
        if not self._pg_url:
            return
        with self._lock:
            if self._backup_timer is not None:
                self._backup_timer.cancel()
            t = threading.Timer(1.5, self.flush_cloud_backup)
            t.daemon = True
            self._backup_timer = t
            t.start()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Opens a connection, commits on success, rolls back on error and ALWAYS closes it
        (plain `with sqlite3.connect()` never closes -> file locks on Windows)."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            before_changes = conn.total_changes
            yield conn
            conn.commit()
            if conn.total_changes > before_changes:
                self._schedule_cloud_backup()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS licenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    display_name TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL CHECK(role IN ('owner', 'partner')),
                    code_hash TEXT NOT NULL UNIQUE,
                    code_preview TEXT NOT NULL DEFAULT '',
                    runner_token TEXT NOT NULL UNIQUE,
                    bound_hwid TEXT NOT NULL DEFAULT '',
                    hwid_lock_enabled INTEGER NOT NULL DEFAULT 1,
                    commission_percent REAL NOT NULL DEFAULT 50.0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    cards_completed_total INTEGER NOT NULL DEFAULT 0,
                    session_revoked_before INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS api_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL DEFAULT 'gemini',
                    label TEXT NOT NULL DEFAULT '',
                    encrypted_key TEXT NOT NULL,
                    key_masked TEXT NOT NULL,
                    model_name TEXT NOT NULL DEFAULT 'gemini-3.8-flash',
                    rpm_limit INTEGER NOT NULL DEFAULT 14,
                    rpd_limit INTEGER NOT NULL DEFAULT 1400,
                    requests_today INTEGER NOT NULL DEFAULT 0,
                    requests_total INTEGER NOT NULL DEFAULT 0,
                    day_bucket TEXT NOT NULL DEFAULT '',
                    cooldown_until REAL NOT NULL DEFAULT 0.0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    client_name TEXT NOT NULL DEFAULT '',
                    marketplace TEXT NOT NULL DEFAULT 'prom',
                    mode TEXT NOT NULL DEFAULT 'browser_cdp',
                    status TEXT NOT NULL DEFAULT 'draft',
                    price_per_card_uah REAL NOT NULL DEFAULT 20.0,
                    is_paid INTEGER NOT NULL DEFAULT 0,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    export_file_path TEXT NOT NULL DEFAULT '',
                    total_items INTEGER NOT NULL DEFAULT 0,
                    done_items INTEGER NOT NULL DEFAULT 0,
                    failed_items INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(license_id) REFERENCES licenses(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL,
                    seq_num INTEGER NOT NULL,
                    raw_title TEXT NOT NULL,
                    sku TEXT NOT NULL DEFAULT '',
                    donor_url TEXT NOT NULL DEFAULT '',
                    raw_price REAL,
                    currency TEXT NOT NULL DEFAULT 'UAH',
                    raw_category TEXT NOT NULL DEFAULT '',
                    raw_description TEXT NOT NULL DEFAULT '',
                    brand TEXT NOT NULL DEFAULT '',
                    country TEXT NOT NULL DEFAULT '',
                    raw_specs_json TEXT NOT NULL DEFAULT '{}',
                    raw_images_json TEXT NOT NULL DEFAULT '[]',
                    raw_extra_json TEXT NOT NULL DEFAULT '{}',
                    generated_json TEXT NOT NULL DEFAULT '{}',
                    autofill_result_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'queued',
                    error_message TEXT NOT NULL DEFAULT '',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_products_batch_status
                    ON products(batch_id, status, seq_num);

                CREATE TABLE IF NOT EXISTS batch_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL,
                    level TEXT NOT NULL DEFAULT 'info',
                    message TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_batch_logs_batch
                    ON batch_logs(batch_id, id DESC);

                CREATE TABLE IF NOT EXISTS site_mappings (
                    domain_key TEXT PRIMARY KEY,
                    marketplace TEXT NOT NULL DEFAULT 'universal',
                    mapping_json TEXT NOT NULL DEFAULT '{}',
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    domain TEXT NOT NULL,
                    marketplace TEXT NOT NULL DEFAULT 'universal',
                    rule_type TEXT NOT NULL,
                    field_role TEXT NOT NULL DEFAULT '',
                    selector_hint TEXT NOT NULL DEFAULT '',
                    error_pattern TEXT NOT NULL DEFAULT '',
                    fix_action_json TEXT NOT NULL DEFAULT '{}',
                    note TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.7,
                    times_applied INTEGER NOT NULL DEFAULT 0,
                    times_succeeded INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(domain, rule_type, field_role, selector_hint)
                );

                CREATE INDEX IF NOT EXISTS idx_agent_lessons_domain
                    ON agent_lessons(domain, confidence DESC, times_succeeded DESC);

                CREATE INDEX IF NOT EXISTS idx_agent_lessons_marketplace
                    ON agent_lessons(marketplace, confidence DESC);

                CREATE TABLE IF NOT EXISTS chat_agent_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL DEFAULT 0,
                    domain TEXT NOT NULL,
                    marketplace TEXT NOT NULL DEFAULT 'universal',
                    task_kind TEXT NOT NULL DEFAULT 'edit_field',
                    field_role TEXT NOT NULL DEFAULT '',
                    selector_hint TEXT NOT NULL DEFAULT '',
                    action_json TEXT NOT NULL DEFAULT '{}',
                    note TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.78,
                    times_applied INTEGER NOT NULL DEFAULT 1,
                    times_succeeded INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(domain, task_kind, field_role, selector_hint)
                );

                CREATE INDEX IF NOT EXISTS idx_chat_agent_lessons_domain
                    ON chat_agent_lessons(domain, confidence DESC, times_succeeded DESC);

                CREATE INDEX IF NOT EXISTS idx_chat_agent_lessons_mp
                    ON chat_agent_lessons(marketplace, confidence DESC);

                CREATE TABLE IF NOT EXISTS agent_chat_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Новий чат',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_agent_chat_sess_lic
                    ON agent_chat_sessions(license_id, updated_at DESC, id DESC);

                CREATE TABLE IF NOT EXISTS agent_chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    session_id INTEGER NOT NULL DEFAULT 0,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    actions_json TEXT NOT NULL DEFAULT '[]',
                    feedback TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_agent_chat_lic
                    ON agent_chat_messages(license_id, session_id, id);
                """
            )
            # Migration: the Windows connector has its own machine fingerprint, separate
            # from the browser fingerprint used at web login (they always differ).
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(licenses)").fetchall()}
            if "bound_runner_hwid" not in cols:
                conn.execute(
                    "ALTER TABLE licenses ADD COLUMN bound_runner_hwid TEXT NOT NULL DEFAULT ''"
                )
            prod_cols = {r["name"] for r in conn.execute("PRAGMA table_info(products)").fetchall()}
            if "raw_extra_json" not in prod_cols:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN raw_extra_json TEXT NOT NULL DEFAULT '{}'"
                )
            chat_cols = {r["name"] for r in conn.execute("PRAGMA table_info(agent_chat_messages)").fetchall()}
            if "session_id" not in chat_cols:
                conn.execute(
                    "ALTER TABLE agent_chat_messages ADD COLUMN session_id INTEGER NOT NULL DEFAULT 0"
                )
            conn.execute(
                "UPDATE api_keys SET model_name = 'gemini-3.8-flash' WHERE model_name = 'gemini-2.5-flash'"
            )

    def _ensure_default_owner(self) -> None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM licenses WHERE role = 'owner' LIMIT 1").fetchone()
            if row:
                return
            now = int(time.time())
            code = DEFAULT_OWNER_MASTER_CODE
            import hashlib
            import os

            owner_runner_token = (
                os.getenv("DWS_RUNNER_TOKEN", "").strip()
                or "dws_run_"
                + hashlib.sha256(f"cartoapp-owner-runner-v1|{code}".encode("utf-8")).hexdigest()[:32]
            )
            conn.execute(
                """
                INSERT INTO licenses (
                    display_name, username, role, code_hash, code_preview,
                    runner_token, bound_hwid, hwid_lock_enabled, commission_percent,
                    is_active, created_at, last_seen_at
                ) VALUES (?, ?, 'owner', ?, ?, ?, '', 0, 100.0, 1, ?, ?)
                """,
                (
                    "Денис Залізко",
                    "@absolutikdenchik",
                    hash_access_code(code),
                    f"{code[:4]}••••{code[-4:]}" if len(code) >= 8 else "MASTER",
                    owner_runner_token,
                    now,
                    now,
                ),
            )

    # ------------------------------------------------------------------
    # Licenses & Partner Management
    # ------------------------------------------------------------------
    def authenticate_code(self, raw_code: str, device_hwid: str = "") -> tuple[dict[str, Any] | None, str]:
        code_hash = hash_access_code(raw_code)
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM licenses WHERE code_hash = ?", (code_hash,)
            ).fetchone()
            if not row:
                return None, "Невірний ключ доступу."
            lic = dict(row)
            if not lic["is_active"]:
                return None, "Цей ключ доступу заблоковано власником."

            if lic["hwid_lock_enabled"] and device_hwid:
                if not lic["bound_hwid"]:
                    conn.execute(
                        "UPDATE licenses SET bound_hwid = ?, last_seen_at = ? WHERE id = ?",
                        (device_hwid, now, lic["id"]),
                    )
                    lic["bound_hwid"] = device_hwid
                elif lic["bound_hwid"] != device_hwid:
                    return (
                        None,
                        "Ключ вже прив'язаний до іншого пристрою. Зверніться до власника для скидання HWID.",
                    )
            else:
                conn.execute(
                    "UPDATE licenses SET last_seen_at = ? WHERE id = ?",
                    (now, lic["id"]),
                )
            return lic, ""

    def authenticate_runner_token(self, runner_token: str, hwid: str = "") -> tuple[dict[str, Any] | None, str]:
        if not runner_token:
            return None, "Відсутній токен конектора."
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM licenses WHERE runner_token = ?", (runner_token.strip(),)
            ).fetchone()
            if not row:
                return None, "Невірний токен конектора."
            lic = dict(row)
            if not lic["is_active"]:
                return None, "Доступ конектора вимкнено власником."
            if lic["hwid_lock_enabled"] and hwid:
                if not lic.get("bound_runner_hwid"):
                    conn.execute(
                        "UPDATE licenses SET bound_runner_hwid = ?, last_seen_at = ? WHERE id = ?",
                        (hwid, now, lic["id"]),
                    )
                    lic["bound_runner_hwid"] = hwid
                elif lic["bound_runner_hwid"] != hwid:
                    return None, "Конектор прив'язано до іншого ПК (HWID mismatch)."
            else:
                conn.execute("UPDATE licenses SET last_seen_at = ? WHERE id = ?", (now, lic["id"]))
            return lic, ""

    def get_license_by_id(self, license_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_id,)).fetchone()
            return dict(row) if row else None

    def create_partner_license(
        self,
        display_name: str,
        raw_code: str,
        username: str = "",
        commission_percent: float = 50.0,
        hwid_lock_enabled: bool = True,
    ) -> dict[str, Any]:
        now = int(time.time())
        preview = f"{raw_code[:8]}••••{raw_code[-4:]}" if len(raw_code) >= 12 else raw_code[:4] + "••••"
        runner_tok = generate_runner_token()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO licenses (
                    display_name, username, role, code_hash, code_preview,
                    runner_token, bound_hwid, hwid_lock_enabled, commission_percent,
                    is_active, created_at, last_seen_at
                ) VALUES (?, ?, 'partner', ?, ?, ?, '', ?, ?, 1, ?, 0)
                """,
                (
                    display_name.strip(),
                    username.strip(),
                    hash_access_code(raw_code),
                    preview,
                    runner_tok,
                    1 if hwid_lock_enabled else 0,
                    float(commission_percent),
                    now,
                ),
            )
            lic_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM licenses WHERE id = ?", (lic_id,)).fetchone()
            res = dict(row)
            res["plain_code_once"] = raw_code
            return res

    def update_owner_master_code(self, owner_id: int, current_code: str, new_code: str) -> tuple[bool, str]:
        if len(new_code.strip()) < 8:
            return False, "Новий код має містити мінімум 8 символів."
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM licenses WHERE id = ? AND role = 'owner'", (owner_id,)).fetchone()
            if not row:
                return False, "Власника не знайдено."
            if not verify_access_code_hash(current_code, row["code_hash"]):
                return False, "Поточний майстер-код невірний."
            nc = new_code.strip()
            preview = f"{nc[:4]}••••{nc[-4:]}"
            conn.execute(
                "UPDATE licenses SET code_hash = ?, code_preview = ? WHERE id = ?",
                (hash_access_code(nc), preview, owner_id),
            )
            return True, "Майстер-код успішно оновлено."

    def list_licenses(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT l.*,
                       COALESCE((SELECT COUNT(*) FROM batches b WHERE b.license_id = l.id), 0) AS batches_count,
                       COALESCE((SELECT SUM(b.done_items * b.price_per_card_uah) FROM batches b WHERE b.license_id = l.id), 0.0) AS gross_uah
                FROM licenses l
                ORDER BY l.role ASC, l.id ASC
                """
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d.pop("code_hash", None)
                out.append(d)
            return out

    def toggle_license_active(self, license_id: int, is_active: bool) -> bool:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE licenses
                SET is_active = ?,
                    session_revoked_before = CASE WHEN ? = 0 THEN ? ELSE session_revoked_before END
                WHERE id = ? AND role != 'owner'
                """,
                (1 if is_active else 0, 1 if is_active else 0, now, license_id),
            )
            return cur.rowcount > 0

    def reset_license_hwid(self, license_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE licenses SET bound_hwid = '', bound_runner_hwid = '' WHERE id = ?",
                (license_id,),
            )
            return cur.rowcount > 0

    def update_partner_commission(self, license_id: int, commission_percent: float) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE licenses SET commission_percent = ? WHERE id = ?",
                (max(0.0, min(100.0, float(commission_percent))), license_id),
            )
            return cur.rowcount > 0

    def delete_partner_license(self, license_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM licenses WHERE id = ? AND role != 'owner'",
                (license_id,),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Gemini API Keys Pool (Encrypted at rest + Free-Tier rotation)
    # ------------------------------------------------------------------
    def add_api_key(
        self,
        raw_key: str,
        label: str = "Gemini Free Tier",
        model_name: str = "gemini-3.8-flash",
        rpm_limit: int = 14,
        rpd_limit: int = 1400,
    ) -> dict[str, Any]:
        clean = raw_key.strip()
        now = int(time.time())
        day_bucket = time.strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO api_keys (
                    provider, label, encrypted_key, key_masked, model_name,
                    rpm_limit, rpd_limit, requests_today, requests_total,
                    day_bucket, cooldown_until, is_active, created_at
                ) VALUES ('gemini', ?, ?, ?, ?, ?, ?, 0, 0, ?, 0, 1, ?)
                """,
                (
                    label.strip() or "Gemini Key",
                    encrypt_secret(clean),
                    mask_api_key(clean),
                    model_name.strip() or "gemini-3.8-flash",
                    int(rpm_limit),
                    int(rpd_limit),
                    day_bucket,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM api_keys WHERE id = ?", (cur.lastrowid,)).fetchone()
            d = dict(row)
            d.pop("encrypted_key", None)
            return d

    def list_api_keys(self, include_decrypted: bool = False) -> list[dict[str, Any]]:
        today = time.strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE api_keys SET requests_today = 0, day_bucket = ? WHERE day_bucket != ?",
                (today, today),
            )
            rows = conn.execute("SELECT * FROM api_keys ORDER BY id ASC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                enc = d.pop("encrypted_key", "")
                if include_decrypted:
                    d["plain_key"] = decrypt_secret(enc)
                out.append(d)
            return out

    def record_api_key_usage(
        self, key_id: int, cooldown_seconds: float = 0.0, error_msg: str = ""
    ) -> None:
        today = time.strftime("%Y-%m-%d")
        cd_until = (time.time() + cooldown_seconds) if cooldown_seconds > 0 else 0.0
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE api_keys
                SET requests_today = CASE WHEN day_bucket = ? THEN requests_today + 1 ELSE 1 END,
                    requests_total = requests_total + 1,
                    day_bucket = ?,
                    cooldown_until = CASE WHEN ? > cooldown_until THEN ? ELSE cooldown_until END,
                    last_error = ?
                WHERE id = ?
                """,
                (today, today, cd_until, cd_until, error_msg[:300], key_id),
            )

    def delete_api_key(self, key_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
            return cur.rowcount > 0

    def toggle_api_key(self, key_id: int, is_active: bool) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET is_active = ?, cooldown_until = 0 WHERE id = ?",
                (1 if is_active else 0, key_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Batches & 500+ Product Queue
    # ------------------------------------------------------------------
    def create_batch(
        self,
        license_id: int,
        title: str,
        marketplace: str,
        mode: str,
        price_per_card_uah: float,
        settings: dict[str, Any],
        items: list[dict[str, Any]],
        client_name: str = "",
    ) -> dict[str, Any]:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO batches (
                    license_id, title, client_name, marketplace, mode, status,
                    price_per_card_uah, settings_json, total_items, done_items,
                    failed_items, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    license_id,
                    title.strip() or f"Партія {marketplace.upper()}",
                    client_name.strip(),
                    marketplace,
                    mode,
                    float(price_per_card_uah),
                    json.dumps(settings, ensure_ascii=False),
                    len(items),
                    now,
                    now,
                ),
            )
            batch_id = int(cur.lastrowid)
            if items:
                _EXTRA_RAW_KEYS = (
                    "wholesale_prices",
                    "product_type",
                    "availability_status",
                    "dimensions",
                    "mpn",
                    "gtin",
                    "packaging_type",
                    "folder_group",
                    "in_stock",
                    "stock_quantity",
                    "min_order_qty",
                )
                conn.executemany(
                    """
                    INSERT INTO products (
                        batch_id, seq_num, raw_title, sku, donor_url, raw_price,
                        currency, raw_category, raw_description, brand, country,
                        raw_specs_json, raw_images_json, raw_extra_json, status, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                    """,
                    [
                        (
                            batch_id,
                            idx + 1,
                            str(it.get("raw_title", "")).strip(),
                            str(it.get("sku", "")).strip(),
                            str(it.get("donor_url", "")).strip(),
                            it.get("raw_price"),
                            str(it.get("currency", "UAH")),
                            str(it.get("raw_category", "")),
                            str(it.get("raw_description", "")),
                            str(it.get("brand", "")),
                            str(it.get("country", "")),
                            json.dumps(it.get("raw_specs") or {}, ensure_ascii=False),
                            json.dumps(it.get("raw_images") or [], ensure_ascii=False),
                            json.dumps(
                                {
                                    k: it[k]
                                    for k in _EXTRA_RAW_KEYS
                                    if k in it
                                    and it[k] is not None
                                    and (
                                        k != "min_order_qty"
                                        or (
                                            not isinstance(it[k], bool)
                                            and str(it[k]).strip().isdigit()
                                            and int(it[k]) >= 2
                                        )
                                    )
                                },
                                ensure_ascii=False,
                            ),
                            now,
                        )
                        for idx, it in enumerate(items)
                    ],
                )
            conn.execute(
                "INSERT INTO batch_logs (batch_id, level, message, created_at) VALUES (?, 'info', ?, ?)",
                (batch_id, f"Створено партію на {len(items)} товарів ({marketplace.upper()}).", now),
            )
        return self.get_batch(batch_id)  # type: ignore[return-value]

    def get_batch(self, batch_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT b.*, l.display_name AS owner_name, l.role AS owner_role, l.commission_percent
                FROM batches b
                JOIN licenses l ON l.id = b.license_id
                WHERE b.id = ?
                """,
                (batch_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["settings"] = json.loads(d.pop("settings_json", "{}") or "{}")
            return d

    def list_batches(self, license_id: int | None = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if license_id is None:
                rows = conn.execute(
                    """
                    SELECT b.*, l.display_name AS owner_name, l.commission_percent
                    FROM batches b
                    JOIN licenses l ON l.id = b.license_id
                    ORDER BY b.id DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT b.*, l.display_name AS owner_name, l.commission_percent
                    FROM batches b
                    JOIN licenses l ON l.id = b.license_id
                    WHERE b.license_id = ?
                    ORDER BY b.id DESC
                    """,
                    (license_id,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["settings"] = json.loads(d.pop("settings_json", "{}") or "{}")
                out.append(d)
            return out

    def update_batch_status(
        self, batch_id: int, status: str, export_file_path: str | None = None
    ) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            if export_file_path is not None:
                conn.execute(
                    "UPDATE batches SET status = ?, export_file_path = ?, updated_at = ? WHERE id = ?",
                    (status, export_file_path, now, batch_id),
                )
            else:
                conn.execute(
                    "UPDATE batches SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, batch_id),
                )

    def mark_batch_paid(self, batch_id: int, is_paid: bool) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE batches SET is_paid = ?, updated_at = ? WHERE id = ?",
                (1 if is_paid else 0, int(time.time()), batch_id),
            )
            return cur.rowcount > 0

    def delete_batch(self, batch_id: int, license_id: int | None = None) -> bool:
        with self._lock, self._connect() as conn:
            if license_id is None:
                cur = conn.execute("DELETE FROM batches WHERE id = ?", (batch_id,))
            else:
                cur = conn.execute(
                    "DELETE FROM batches WHERE id = ? AND license_id = ?",
                    (batch_id, license_id),
                )
            return cur.rowcount > 0

    def list_batch_products(
        self, batch_id: int, status_filter: str = "", limit: int = 1000, offset: int = 0
    ) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status_filter:
                rows = conn.execute(
                    """
                    SELECT * FROM products
                    WHERE batch_id = ? AND status = ?
                    ORDER BY seq_num ASC LIMIT ? OFFSET ?
                    """,
                    (batch_id, status_filter, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM products
                    WHERE batch_id = ?
                    ORDER BY seq_num ASC LIMIT ? OFFSET ?
                    """,
                    (batch_id, limit, offset),
                ).fetchall()
            return [self._hydrate_product(dict(r)) for r in rows]

    def get_next_queued_product(self, batch_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM products
                WHERE batch_id = ? AND status IN ('queued', 'scraping', 'generating', 'filling')
                ORDER BY seq_num ASC LIMIT 1
                """,
                (batch_id,),
            ).fetchone()
            return self._hydrate_product(dict(row)) if row else None

    def reset_failed_products(self, batch_id: int) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE products
                SET status = 'queued', error_message = '', updated_at = ?
                WHERE batch_id = ? AND status IN ('error', 'review_needed')
                """,
                (now, batch_id),
            )
            self._recount_batch(conn, batch_id)
            return cur.rowcount

    def update_product_progress(
        self,
        product_id: int,
        batch_id: int,
        status: str,
        generated: dict[str, Any] | None = None,
        autofill_result: dict[str, Any] | None = None,
        error_message: str = "",
        increment_license_counter_id: int | None = None,
    ) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            prev = conn.execute("SELECT status FROM products WHERE id = ?", (product_id,)).fetchone()
            was_done = bool(prev and prev["status"] == "done")

            sets = ["status = ?", "error_message = ?", "updated_at = ?"]
            params: list[Any] = [status, error_message[:1000], now]

            if generated is not None:
                sets.append("generated_json = ?")
                params.append(json.dumps(generated, ensure_ascii=False))
            if autofill_result is not None:
                sets.append("autofill_result_json = ?")
                params.append(json.dumps(autofill_result, ensure_ascii=False))
            if status == "error":
                sets.append("retry_count = retry_count + 1")

            params.append(product_id)
            conn.execute(f"UPDATE products SET {', '.join(sets)} WHERE id = ?", params)
            self._recount_batch(conn, batch_id)

            if status == "done" and not was_done and increment_license_counter_id is not None:
                conn.execute(
                    "UPDATE licenses SET cards_completed_total = cards_completed_total + 1 WHERE id = ?",
                    (increment_license_counter_id,),
                )

    def _recount_batch(self, conn: sqlite3.Connection, batch_id: int) -> None:
        stats = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done,
                   COALESCE(SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END), 0) AS failed
            FROM products WHERE batch_id = ?
            """,
            (batch_id,),
        ).fetchone()
        conn.execute(
            "UPDATE batches SET total_items = ?, done_items = ?, failed_items = ?, updated_at = ? WHERE id = ?",
            (stats["total"], stats["done"], stats["failed"], int(time.time()), batch_id),
        )

    def _hydrate_product(self, d: dict[str, Any]) -> dict[str, Any]:
        d["raw_specs"] = json.loads(d.pop("raw_specs_json", "{}") or "{}")
        d["raw_images"] = json.loads(d.pop("raw_images_json", "[]") or "[]")
        raw_extra = json.loads(d.pop("raw_extra_json", "{}") or "{}")
        if isinstance(raw_extra, dict):
            d["wholesale_prices"] = raw_extra.get("wholesale_prices") or []
            d["product_type"] = raw_extra.get("product_type") or "product"
            d["availability_status"] = raw_extra.get("availability_status") or "in_stock"
            d["dimensions"] = raw_extra.get("dimensions")
            d["mpn"] = raw_extra.get("mpn") or ""
            d["gtin"] = raw_extra.get("gtin") or ""
            d["packaging_type"] = raw_extra.get("packaging_type") or ""
            d["folder_group"] = raw_extra.get("folder_group") or ""
            d["stock_quantity"] = raw_extra.get("stock_quantity")
            raw_min_qty = raw_extra.get("min_order_qty")
            parsed_min_qty: int | None = None
            if raw_min_qty is not None and not isinstance(raw_min_qty, bool):
                try:
                    mv = int(raw_min_qty)
                    if mv >= 2:
                        parsed_min_qty = mv
                except (ValueError, TypeError):
                    parsed_min_qty = None
            d["min_order_qty"] = parsed_min_qty
            if "in_stock" in raw_extra:
                d["in_stock"] = bool(raw_extra["in_stock"])
        else:
            d["stock_quantity"] = None
            d["min_order_qty"] = None
        d["generated"] = json.loads(d.pop("generated_json", "{}") or "{}")
        d["autofill_result"] = json.loads(d.pop("autofill_result_json", "{}") or "{}")
        return d

    # ------------------------------------------------------------------
    # Logs & Cached Site Mappings & Financial Summary
    # ------------------------------------------------------------------
    def add_batch_log(self, batch_id: int, message: str, level: str = "info") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO batch_logs (batch_id, level, message, created_at) VALUES (?, ?, ?, ?)",
                (batch_id, level, message[:1000], int(time.time())),
            )

    def get_batch_logs(self, batch_id: int, limit: int = 120) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM batch_logs WHERE batch_id = ? ORDER BY id DESC LIMIT ?",
                (batch_id, limit),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def get_site_mapping(self, domain_key: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT mapping_json FROM site_mappings WHERE domain_key = ?",
                (domain_key.lower().strip(),),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["mapping_json"] or "{}")

    def save_site_mapping(
        self, domain_key: str, mapping: dict[str, Any], marketplace: str = "universal"
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO site_mappings (domain_key, marketplace, mapping_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(domain_key) DO UPDATE SET
                    marketplace = excluded.marketplace,
                    mapping_json = excluded.mapping_json,
                    updated_at = excluded.updated_at
                """,
                (
                    domain_key.lower().strip(),
                    marketplace,
                    json.dumps(mapping, ensure_ascii=False),
                    int(time.time()),
                ),
            )

    # ------------------------------------------------------------------
    # Persistent Self-Learning Agent Memory (`agent_lessons`)
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_domain(domain: str) -> str:
        raw = (domain or "").strip().lower()
        if not raw:
            return ""
        if "://" in raw:
            parsed = urlparse(raw)
            host = (parsed.hostname or "").strip().lower()
        else:
            host = raw.split("/")[0].split(":")[0].strip().lower()
        if host.startswith("www."):
            host = host[4:]
        return host

    @staticmethod
    def _hydrate_lesson(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        d = dict(row)
        raw_fix = d.get("fix_action_json") or "{}"
        try:
            parsed_fix = json.loads(raw_fix) if isinstance(raw_fix, str) else raw_fix
            if not isinstance(parsed_fix, dict):
                parsed_fix = {}
        except Exception:
            parsed_fix = {}
        d["fix_action"] = parsed_fix
        return d

    def upsert_agent_lesson(
        self,
        domain: str,
        marketplace: str = "universal",
        rule_type: str = "selector_map",
        field_role: str = "",
        selector_hint: str = "",
        error_pattern: str = "",
        fix_action: dict[str, Any] | None = None,
        note: str = "",
        succeeded: bool = True,
    ) -> dict[str, Any]:
        norm_domain = self._normalize_domain(domain) or (marketplace or "universal").strip().lower() or "universal"
        norm_mp = (marketplace or "universal").strip().lower() or "universal"
        norm_rule = (rule_type or "selector_map").strip().lower()
        if norm_rule not in ("selector_map", "avoid_action", "field_constraint", "validation_fix", "rubric_path", "vision_script"):
            norm_rule = "validation_fix"
        norm_role = (field_role or "").strip()[:120]
        norm_sel = (selector_hint or "").strip()[:300]
        norm_err = (error_pattern or "").strip()[:300]
        norm_note = (note or "").strip()[:500]
        fix_dict = fix_action if isinstance(fix_action, dict) else {}
        fix_json = json.dumps(fix_dict, ensure_ascii=False)
        now = int(time.time())

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM agent_lessons
                WHERE domain = ? AND rule_type = ? AND field_role = ? AND selector_hint = ?
                """,
                (norm_domain, norm_rule, norm_role, norm_sel),
            ).fetchone()

            if existing:
                old_conf = float(existing["confidence"])
                new_conf = (
                    round(min(0.99, old_conf + 0.08), 4)
                    if succeeded
                    else round(max(0.05, old_conf - 0.25), 4)
                )
                new_applied = int(existing["times_applied"]) + 1
                new_succeeded = int(existing["times_succeeded"]) + (1 if succeeded else 0)
                eff_mp = norm_mp if norm_mp != "universal" else str(existing["marketplace"])
                eff_err = norm_err or str(existing["error_pattern"])
                eff_fix = fix_json if fix_dict else str(existing["fix_action_json"])
                eff_note = norm_note or str(existing["note"])
                conn.execute(
                    """
                    UPDATE agent_lessons
                    SET marketplace = ?,
                        error_pattern = ?,
                        fix_action_json = ?,
                        note = ?,
                        confidence = ?,
                        times_applied = ?,
                        times_succeeded = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        eff_mp,
                        eff_err,
                        eff_fix,
                        eff_note,
                        new_conf,
                        new_applied,
                        new_succeeded,
                        now,
                        int(existing["id"]),
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM agent_lessons WHERE id = ?", (int(existing["id"]),)
                ).fetchone()
                return self._hydrate_lesson(row)  # type: ignore[arg-type]

            init_conf = 0.78 if succeeded else 0.35
            cur = conn.execute(
                """
                INSERT INTO agent_lessons (
                    domain, marketplace, rule_type, field_role, selector_hint,
                    error_pattern, fix_action_json, note, confidence,
                    times_applied, times_succeeded, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm_domain,
                    norm_mp,
                    norm_rule,
                    norm_role,
                    norm_sel,
                    norm_err,
                    fix_json,
                    norm_note,
                    init_conf,
                    1,
                    1 if succeeded else 0,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM agent_lessons WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._hydrate_lesson(row)  # type: ignore[arg-type]

    def get_agent_lessons(
        self,
        domain: str,
        marketplace: str = "",
        min_confidence: float = 0.35,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        norm_domain = self._normalize_domain(domain)
        norm_mp = (marketplace or "").strip().lower()
        lim = max(1, min(int(limit), 200))
        min_c = float(min_confidence)

        with self._lock, self._connect() as conn:
            if norm_mp and norm_mp != "universal":
                rows = conn.execute(
                    """
                    SELECT * FROM agent_lessons
                    WHERE (domain = ? OR marketplace = ?)
                      AND confidence >= ?
                    ORDER BY
                        CASE WHEN domain = ? THEN 1 ELSE 0 END DESC,
                        confidence DESC,
                        times_succeeded DESC,
                        updated_at DESC
                    LIMIT ?
                    """,
                    (norm_domain, norm_mp, min_c, norm_domain, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM agent_lessons
                    WHERE domain = ? AND confidence >= ?
                    ORDER BY confidence DESC, times_succeeded DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (norm_domain, min_c, lim),
                ).fetchall()
            return [self._hydrate_lesson(r) for r in rows]

    def record_lesson_outcome(self, lesson_id: int, succeeded: bool) -> dict[str, Any] | None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM agent_lessons WHERE id = ?", (int(lesson_id),)
            ).fetchone()
            if not existing:
                return None
            old_conf = float(existing["confidence"])
            new_conf = (
                round(min(0.99, old_conf + 0.08), 4)
                if succeeded
                else round(max(0.05, old_conf - 0.25), 4)
            )
            new_applied = int(existing["times_applied"]) + 1
            new_succeeded = int(existing["times_succeeded"]) + (1 if succeeded else 0)
            conn.execute(
                """
                UPDATE agent_lessons
                SET confidence = ?,
                    times_applied = ?,
                    times_succeeded = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_conf, new_applied, new_succeeded, now, int(lesson_id)),
            )
            row = conn.execute(
                "SELECT * FROM agent_lessons WHERE id = ?", (int(lesson_id),)
            ).fetchone()
            return self._hydrate_lesson(row) if row else None

    def list_all_agent_lessons(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit), 500))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agent_lessons
                ORDER BY updated_at DESC, confidence DESC, id DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
            return [self._hydrate_lesson(r) for r in rows]

    # ------------------------------------------------------------------
    # STRICTLY ISOLATED AI Chat Agent Self-Learning Memory (`chat_agent_lessons`)
    # Never read or written by batch autofill!
    # ------------------------------------------------------------------
    @staticmethod
    def _hydrate_chat_agent_lesson(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["action"] = json.loads(d.pop("action_json") or "{}")
        except json.JSONDecodeError:
            d["action"] = {}
        return d

    def upsert_chat_agent_lesson(
        self,
        *,
        domain: str,
        marketplace: str = "universal",
        task_kind: str = "edit_field",
        field_role: str = "",
        selector_hint: str = "",
        action: dict[str, Any] | None = None,
        note: str = "",
        license_id: int = 0,
        succeeded: bool = True,
    ) -> dict[str, Any]:
        norm_dom = self._normalize_domain(domain)
        mp = (marketplace or "universal").strip().lower()
        tk = (task_kind or "edit_field").strip().lower()[:60]
        role = (field_role or "").strip()[:140]
        sel = (selector_hint or "").strip()[:360]
        note_clean = (note or "").strip()[:500]
        act_json = json.dumps(action or {}, ensure_ascii=False)
        now = int(time.time())

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM chat_agent_lessons
                WHERE domain = ? AND task_kind = ? AND field_role = ? AND selector_hint = ?
                """,
                (norm_dom, tk, role, sel),
            ).fetchone()
            if existing:
                old_conf = float(existing["confidence"])
                new_conf = (
                    round(min(0.99, old_conf + 0.07), 4)
                    if succeeded
                    else round(max(0.05, old_conf - 0.25), 4)
                )
                new_applied = int(existing["times_applied"]) + 1
                new_succ = int(existing["times_succeeded"]) + (1 if succeeded else 0)
                conn.execute(
                    """
                    UPDATE chat_agent_lessons
                    SET marketplace = ?,
                        action_json = CASE WHEN ? != '{}' THEN ? ELSE action_json END,
                        note = CASE WHEN ? != '' THEN ? ELSE note END,
                        confidence = ?,
                        times_applied = ?,
                        times_succeeded = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        mp,
                        act_json,
                        act_json,
                        note_clean,
                        note_clean,
                        new_conf,
                        new_applied,
                        new_succ,
                        now,
                        int(existing["id"]),
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM chat_agent_lessons WHERE id = ?",
                    (int(existing["id"]),),
                ).fetchone()
            else:
                init_conf = 0.80 if succeeded else 0.35
                cur = conn.execute(
                    """
                    INSERT INTO chat_agent_lessons(
                        license_id, domain, marketplace, task_kind, field_role,
                        selector_hint, action_json, note, confidence,
                        times_applied, times_succeeded, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        int(license_id or 0),
                        norm_dom,
                        mp,
                        tk,
                        role,
                        sel,
                        act_json,
                        note_clean,
                        init_conf,
                        1 if succeeded else 0,
                        now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM chat_agent_lessons WHERE id = ?",
                    (int(cur.lastrowid),),
                ).fetchone()
            assert row is not None
            return self._hydrate_chat_agent_lesson(row)

    def get_chat_agent_lessons(
        self,
        domain: str,
        marketplace: str = "",
        min_confidence: float = 0.35,
        limit: int = 60,
        license_id: int | None = None,
    ) -> list[dict[str, Any]]:
        norm_dom = self._normalize_domain(domain)
        mp = (marketplace or "").strip().lower()
        lim = max(1, min(int(limit), 200))
        lic_clause = " AND (license_id = ? OR license_id IS NULL)" if license_id is not None else ""
        lic_params: tuple[Any, ...] = (int(license_id),) if license_id is not None else ()
        with self._lock, self._connect() as conn:
            if mp and mp != "universal":
                rows = conn.execute(
                    f"""
                    SELECT * FROM chat_agent_lessons
                    WHERE (domain = ? OR marketplace = ?) AND confidence >= ?{lic_clause}
                    ORDER BY CASE WHEN domain = ? THEN 0 ELSE 1 END,
                             confidence DESC, times_succeeded DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (norm_dom, mp, float(min_confidence), *lic_params, norm_dom, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT * FROM chat_agent_lessons
                    WHERE domain = ? AND confidence >= ?{lic_clause}
                    ORDER BY confidence DESC, times_succeeded DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (norm_dom, float(min_confidence), *lic_params, lim),
                ).fetchall()
            return [self._hydrate_chat_agent_lesson(r) for r in rows]

    def record_chat_agent_lesson_outcome(
        self, lesson_id: int, succeeded: bool, license_id: int | None = None
    ) -> dict[str, Any] | None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            if license_id is not None:
                existing = conn.execute(
                    "SELECT * FROM chat_agent_lessons WHERE id = ? AND (license_id = ? OR license_id IS NULL)",
                    (int(lesson_id), int(license_id)),
                ).fetchone()
            else:
                existing = conn.execute(
                    "SELECT * FROM chat_agent_lessons WHERE id = ?", (int(lesson_id),)
                ).fetchone()
            if not existing:
                return None
            old_conf = float(existing["confidence"])
            new_conf = (
                round(min(0.99, old_conf + 0.07), 4)
                if succeeded
                else round(max(0.05, old_conf - 0.25), 4)
            )
            conn.execute(
                """
                UPDATE chat_agent_lessons
                SET confidence = ?, times_applied = times_applied + 1,
                    times_succeeded = times_succeeded + ?, updated_at = ?
                WHERE id = ?
                """,
                (new_conf, 1 if succeeded else 0, now, int(lesson_id)),
            )
            row = conn.execute(
                "SELECT * FROM chat_agent_lessons WHERE id = ?", (int(lesson_id),)
            ).fetchone()
            return self._hydrate_chat_agent_lesson(row) if row else None

    def get_financial_summary(self, license_id: int | None = None) -> dict[str, Any]:
        """Computes transparent card volume, UAH revenue, Partner share & Owner share."""
        batches = self.list_batches(license_id=license_id)
        total_cards_done = 0
        total_gross_uah = 0.0
        paid_gross_uah = 0.0
        pending_gross_uah = 0.0
        owner_cut_uah = 0.0
        partner_cut_uah = 0.0

        for b in batches:
            done = int(b["done_items"])
            price = float(b["price_per_card_uah"])
            gross = round(done * price, 2)
            comm_pct = float(b.get("commission_percent", 100.0))
            total_cards_done += done
            total_gross_uah += gross
            if b["is_paid"]:
                paid_gross_uah += gross
            else:
                pending_gross_uah += gross

            if b.get("license_id") == 1 or comm_pct >= 99.9:
                owner_cut_uah += gross
            else:
                p_share = round(gross * (comm_pct / 100.0), 2)
                partner_cut_uah += p_share
                owner_cut_uah += round(gross - p_share, 2)

        return {
            "batches_total": len(batches),
            "cards_done_total": total_cards_done,
            "gross_total_uah": round(total_gross_uah, 2),
            "paid_uah": round(paid_gross_uah, 2),
            "pending_uah": round(pending_gross_uah, 2),
            "owner_share_uah": round(owner_cut_uah, 2),
            "partner_share_uah": round(partner_cut_uah, 2),
        }

    # ------------------------------------------------------------------
    # AI Agent Chat History & Sessions
    # ------------------------------------------------------------------
    def create_chat_session(self, license_id: int, title: str = "Новий чат") -> dict[str, Any]:
        now = int(time.time())
        clean_title = (title or "Новий чат").strip()[:80] or "Новий чат"
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO agent_chat_sessions (license_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (int(license_id), clean_title, now, now),
            )
            sid = int(cur.lastrowid)
        return {"id": sid, "license_id": int(license_id), "title": clean_title, "created_at": now, "updated_at": now}

    def list_chat_sessions(self, license_id: int, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agent_chat_sessions
                WHERE license_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (int(license_id), int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_chat_session(self, session_id: int, license_id: int) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM agent_chat_messages WHERE session_id = ? AND license_id = ?",
                (int(session_id), int(license_id)),
            )
            cur = conn.execute(
                "DELETE FROM agent_chat_sessions WHERE id = ? AND license_id = ?",
                (int(session_id), int(license_id)),
            )
            return cur.rowcount > 0

    def add_chat_message(
        self,
        license_id: int,
        role: str,
        content: str,
        attachments: list[dict[str, Any]] | None = None,
        actions: list[str] | None = None,
        session_id: int = 0,
    ) -> dict[str, Any]:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO agent_chat_messages
                    (license_id, session_id, role, content, attachments_json, actions_json, feedback, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '', ?)
                """,
                (
                    int(license_id),
                    int(session_id),
                    str(role),
                    str(content or ""),
                    json.dumps(attachments or [], ensure_ascii=False),
                    json.dumps(actions or [], ensure_ascii=False),
                    now,
                ),
            )
            mid = int(cur.lastrowid)
            if session_id:
                conn.execute(
                    "UPDATE agent_chat_sessions SET updated_at = ? WHERE id = ? AND license_id = ?",
                    (now, int(session_id), int(license_id)),
                )
        return {
            "id": mid,
            "license_id": int(license_id),
            "session_id": int(session_id),
            "role": str(role),
            "content": str(content or ""),
            "attachments": attachments or [],
            "actions": actions or [],
            "feedback": "",
            "created_at": now,
        }

    def list_chat_messages(
        self, license_id: int, session_id: int | None = None, limit: int = 80
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if session_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM agent_chat_messages
                    WHERE license_id = ? AND session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (int(license_id), int(session_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM agent_chat_messages
                    WHERE license_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (int(license_id), int(limit)),
                ).fetchall()
        out = []
        for r in reversed(rows):
            d = dict(r)
            out.append(
                {
                    "id": int(d["id"]),
                    "license_id": int(d["license_id"]),
                    "session_id": int(d.get("session_id") or 0),
                    "role": str(d["role"]),
                    "content": str(d["content"] or ""),
                    "attachments": json.loads(d.get("attachments_json") or "[]"),
                    "actions": json.loads(d.get("actions_json") or "[]"),
                    "feedback": str(d.get("feedback") or ""),
                    "created_at": int(d.get("created_at") or 0),
                }
            )
        return out

    def clear_chat_messages(self, license_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM agent_chat_messages WHERE license_id = ?", (int(license_id),))

    def set_chat_feedback(self, message_id: int, license_id: int, feedback: str) -> bool:
        fb = feedback if feedback in ("up", "down", "") else ""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE agent_chat_messages SET feedback = ? WHERE id = ? AND license_id = ?",
                (fb, int(message_id), int(license_id)),
            )
            return cur.rowcount > 0
