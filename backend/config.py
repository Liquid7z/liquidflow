from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path


def _env_str(name: str, legacy_name: str, default: str = "") -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    legacy = os.environ.get(legacy_name, "").strip()
    return legacy or default


def _env_int(name: str, legacy_name: str, default: int, minimum: int = 1) -> int:
    raw = _env_str(name, legacy_name)
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _env_bool(name: str, legacy_name: str, default: bool = False) -> bool:
    raw = _env_str(name, legacy_name).lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


DATA_DIR = Path(
    _env_str("PAGESENSE_DATA_DIR", "PAPERFLOW_DATA_DIR")
    or (Path(tempfile.gettempdir()) / "pagesense_sessions")
).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_secret() -> bytes:
    env_key = _env_str("PAGESENSE_SECRET_KEY", "PAPERFLOW_SECRET_KEY")
    if env_key:
        return env_key.encode("utf-8")
    key_file = DATA_DIR / ".signing_key"
    if key_file.exists():
        data = key_file.read_bytes().strip()
        if len(data) >= 32:
            return data
    generated = secrets.token_hex(32).encode("utf-8")
    try:
        key_file.write_bytes(generated)
        if os.name != "nt":
            os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated


SECRET_KEY: bytes = _load_or_create_secret()
SESSION_TTL_SECONDS: int = _env_int("PAGESENSE_SESSION_TTL_SECONDS", "PAPERFLOW_SESSION_TTL_SECONDS", 3600, minimum=60)
MAX_SESSIONS: int = _env_int("PAGESENSE_MAX_SESSIONS", "PAPERFLOW_MAX_SESSIONS", 500, minimum=10)
MAX_UPLOAD_BYTES: int = _env_int("PAGESENSE_MAX_UPLOAD_MB", "PAPERFLOW_MAX_UPLOAD_MB", 50, minimum=1) * 1024 * 1024
MAX_PAGE_COUNT: int = _env_int("PAGESENSE_MAX_PAGES", "PAPERFLOW_MAX_PAGES", 250, minimum=1)
COOKIE_SECURE: bool = _env_bool("PAGESENSE_COOKIE_SECURE", "PAPERFLOW_COOKIE_SECURE", False)
COOKIE_SAMESITE: str = _env_str(
    "PAGESENSE_COOKIE_SAMESITE",
    "PAPERFLOW_COOKIE_SAMESITE",
    "none" if COOKIE_SECURE else "lax",
).lower()
COOKIE_NAME: str = "ps_ws"
ALLOWED_ORIGINS: list[str] = [
    o.strip().rstrip("/")
    for o in _env_str("PAGESENSE_ALLOWED_ORIGINS", "PAPERFLOW_ALLOWED_ORIGINS").split(",")
    if o.strip()
]
_DEFAULT_ORIGIN_REGEX = (
    r"^https://[a-zA-Z0-9-]+\.vercel\.app$|^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
)
ALLOWED_ORIGIN_REGEX: str = (
    _env_str("PAGESENSE_ALLOWED_ORIGIN_REGEX", "PAPERFLOW_ALLOWED_ORIGIN_REGEX")
    or ("" if ALLOWED_ORIGINS else _DEFAULT_ORIGIN_REGEX)
)
