from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


DATA_DIR = Path(
    os.environ.get("PAPERFLOW_DATA_DIR")
    or (Path(tempfile.gettempdir()) / "paperflow_sessions")
).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_secret() -> bytes:
    env_key = os.environ.get("PAPERFLOW_SECRET_KEY", "").strip()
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
SESSION_TTL_SECONDS: int = _env_int("PAPERFLOW_SESSION_TTL_SECONDS", 3600, minimum=60)
MAX_SESSIONS: int = _env_int("PAPERFLOW_MAX_SESSIONS", 500, minimum=10)
MAX_UPLOAD_BYTES: int = _env_int("PAPERFLOW_MAX_UPLOAD_MB", 50, minimum=1) * 1024 * 1024
MAX_PAGE_COUNT: int = _env_int("PAPERFLOW_MAX_PAGES", 250, minimum=1)
COOKIE_SECURE: bool = _env_bool("PAPERFLOW_COOKIE_SECURE", False)
COOKIE_SAMESITE: str = (
    os.environ.get("PAPERFLOW_COOKIE_SAMESITE", "none" if COOKIE_SECURE else "lax")
    .strip()
    .lower()
)
COOKIE_NAME: str = "pf_ws"
ALLOWED_ORIGINS: list[str] = [
    o.strip().rstrip("/")
    for o in os.environ.get("PAPERFLOW_ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]
_DEFAULT_ORIGIN_REGEX = (
    r"^https://[a-zA-Z0-9-]+\.vercel\.app$|^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
)
ALLOWED_ORIGIN_REGEX: str = (
    os.environ.get("PAPERFLOW_ALLOWED_ORIGIN_REGEX", "").strip()
    or ("" if ALLOWED_ORIGINS else _DEFAULT_ORIGIN_REGEX)
)
