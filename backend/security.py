"""
DWS Cards — Security Vault, Device Lock (HWID), Rate Limiter & Token Signing.
Protects Owner & Partner access so nobody unauthorized can run or hijack the combine.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import secrets
import time
import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .config import DEFAULT_OWNER_MASTER_CODE, VAULT_SECRET_FILE


def _load_or_create_master_secret() -> bytes:
    """Loads or generates a persistent 32-byte secret for Fernet & HMAC signing.
    On stateless serverless hosts (Vercel), derives deterministically from the
    configured master code / env secret so every Lambda instance verifies tokens identically.
    """
    env_sec = os.getenv("DWS_VAULT_SECRET", "").strip()
    if len(env_sec) >= 16:
        return hashlib.sha256(env_sec.encode("utf-8")).digest()

    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME") or os.getenv("RENDER"):
        seed = f"cartoapp-serverless-vault-v1:{DEFAULT_OWNER_MASTER_CODE}"
        return hashlib.sha256(seed.encode("utf-8")).digest()

    if VAULT_SECRET_FILE.exists():
        raw = VAULT_SECRET_FILE.read_bytes().strip()
        if len(raw) >= 32:
            return raw[:32]

    fresh = secrets.token_bytes(32)
    VAULT_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    VAULT_SECRET_FILE.write_bytes(fresh)
    return fresh


_MASTER_SECRET: bytes = _load_or_create_master_secret()
_FERNET = Fernet(base64.urlsafe_b64encode(_MASTER_SECRET))


def hash_access_code(code: str) -> str:
    """Salted HMAC-SHA256 digest of a license / access code."""
    normalized = (code or "").strip()
    return hmac.new(_MASTER_SECRET, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_access_code_hash(code: str, expected_hash: str) -> bool:
    """Constant-time verification of access code against stored hash."""
    if not code or not expected_hash:
        return False
    candidate_hash = hash_access_code(code)
    return hmac.compare_digest(candidate_hash, expected_hash)


def encrypt_secret(plain_text: str) -> str:
    """Encrypts sensitive API keys at rest using Fernet (AES-128-CBC + HMAC-SHA256)."""
    if not plain_text:
        return ""
    return _FERNET.encrypt(plain_text.encode("utf-8")).decode("ascii")


def decrypt_secret(cipher_text: str) -> str:
    """Decrypts an encrypted secret from the database."""
    if not cipher_text:
        return ""
    try:
        return _FERNET.decrypt(cipher_text.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def mask_api_key(raw_key: str) -> str:
    """Masks an API key for safe display in Owner Dashboard."""
    k = (raw_key or "").strip()
    if len(k) <= 8:
        return "****"
    return f"{k[:4]}••••••••{k[-4:]}"


def generate_license_key(prefix: str = "DWS-PARTNER") -> str:
    """Generates a clean human-copyable license key like DWS-PARTNER-8F3A-9C12-B4E7."""
    p1 = secrets.token_hex(2).upper()
    p2 = secrets.token_hex(2).upper()
    p3 = secrets.token_hex(2).upper()
    return f"{prefix}-{p1}-{p2}-{p3}"


def generate_runner_token() -> str:
    """Generates a cryptographically strong pairing token for the Windows Runner."""
    return f"dws_run_{secrets.token_urlsafe(24)}"


def get_local_machine_hwid() -> str:
    """Computes a stable, privacy-safe hardware fingerprint for local runner binding."""
    node = platform.node()
    mach = platform.machine()
    mac = uuid.getnode()
    raw = f"dws-hwid-v1|{node}|{mach}|{mac}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def create_session_token(
    license_id: int,
    role: str,
    display_name: str,
    hwid: str = "",
    ttl_seconds: int = 86400 * 14,
) -> str:
    """Creates a compact HMAC-SHA256 signed stateless + DB-revocable session token."""
    payload = {
        "lid": license_id,
        "role": role,
        "name": display_name,
        "hwid": hwid,
        "iat": int(time.time()),
        "exp": int(time.time()) + ttl_seconds,
        "jti": secrets.token_hex(8),
    }
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(_MASTER_SECRET, body.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{body}.{sig_b64}"


def verify_session_token(token: str) -> dict[str, Any] | None:
    """Verifies signature and expiration of a session token."""
    if not token or "." not in token:
        return None
    parts = token.strip().split(".")
    if len(parts) != 2:
        return None
    body, sig_b64 = parts
    expected_sig = hmac.new(_MASTER_SECRET, body.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(sig_b64, expected_b64):
        return None
    try:
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


class SlidingWindowRateLimiter:
    """In-memory anti-brute-force rate limiter per IP & bucket."""

    def __init__(self) -> None:
        self._buckets: dict[str, list[float]] = {}

    def check(self, key: str, max_hits: int = 10, window_sec: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_sec
        hits = [t for t in self._buckets.get(key, []) if t > cutoff]
        if len(hits) >= max_hits:
            retry_after = max(1, int(window_sec - (now - hits[0])) + 1)
            self._buckets[key] = hits
            return False, retry_after
        hits.append(now)
        self._buckets[key] = hits
        if len(self._buckets) > 4000:
            stale = [k for k, v in self._buckets.items() if not v or v[-1] <= cutoff]
            for k in stale:
                self._buckets.pop(k, None)
        return True, 0

    def reset(self, key: str) -> None:
        self._buckets.pop(key, None)


rate_limiter = SlidingWindowRateLimiter()
