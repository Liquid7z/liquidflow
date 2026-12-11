from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path


def _env_str(*names: str, default: str = "") -> str:
    for name in names:
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return default


def _env_int(*names: str, default: int, minimum: int = 1) -> int:
    raw = _env_str(*names)
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _env_bool(*names: str, default: bool = False) -> bool:
    raw = _env_str(*names).lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


DATA_DIR = Path(
    _env_str("LIQUIDFLOW_DATA_DIR", "PAGESENSE_DATA_DIR", "PAPERFLOW_DATA_DIR")
    or (Path(tempfile.gettempdir()) / "liquidflow_sessions")
).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_secret() -> bytes:
    env_key = _env_str("LIQUIDFLOW_SECRET_KEY", "PAGESENSE_SECRET_KEY", "PAPERFLOW_SECRET_KEY")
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
SESSION_TTL_SECONDS: int = _env_int(
    "LIQUIDFLOW_SESSION_TTL_SECONDS", "PAGESENSE_SESSION_TTL_SECONDS", "PAPERFLOW_SESSION_TTL_SECONDS", default=3600, minimum=60
)
MAX_SESSIONS: int = _env_int(
    "LIQUIDFLOW_MAX_SESSIONS", "PAGESENSE_MAX_SESSIONS", "PAPERFLOW_MAX_SESSIONS", default=500, minimum=10
)
MAX_UPLOAD_BYTES: int = _env_int(
    "LIQUIDFLOW_MAX_UPLOAD_MB", "PAGESENSE_MAX_UPLOAD_MB", "PAPERFLOW_MAX_UPLOAD_MB", default=50, minimum=1
) * 1024 * 1024
MAX_PAGE_COUNT: int = _env_int(
    "LIQUIDFLOW_MAX_PAGES", "PAGESENSE_MAX_PAGES", "PAPERFLOW_MAX_PAGES", default=250, minimum=1
)
COOKIE_SECURE: bool = _env_bool(
    "LIQUIDFLOW_COOKIE_SECURE", "PAGESENSE_COOKIE_SECURE", "PAPERFLOW_COOKIE_SECURE", default=False
)
COOKIE_SAMESITE: str = _env_str(
    "LIQUIDFLOW_COOKIE_SAMESITE",
    "PAGESENSE_COOKIE_SAMESITE",
    "PAPERFLOW_COOKIE_SAMESITE",
    default="none" if COOKIE_SECURE else "lax",
).lower()
COOKIE_NAME: str = "lf_ws"
ALLOWED_ORIGINS: list[str] = [
    o.strip().rstrip("/")
    for o in _env_str("LIQUIDFLOW_ALLOWED_ORIGINS", "PAGESENSE_ALLOWED_ORIGINS", "PAPERFLOW_ALLOWED_ORIGINS").split(",")
    if o.strip()
]
_DEFAULT_ORIGIN_REGEX = (
    r"^https://[a-zA-Z0-9-]+\.vercel\.app$|^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
)
ALLOWED_ORIGIN_REGEX: str = (
    _env_str("LIQUIDFLOW_ALLOWED_ORIGIN_REGEX", "PAGESENSE_ALLOWED_ORIGIN_REGEX", "PAPERFLOW_ALLOWED_ORIGIN_REGEX")
    or ("" if ALLOWED_ORIGINS else _DEFAULT_ORIGIN_REGEX)
)
