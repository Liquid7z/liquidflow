from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .config import (
    DATA_DIR,
    MAX_PAGE_COUNT,
    MAX_SESSIONS,
    MAX_UPLOAD_BYTES,
    SECRET_KEY,
    SESSION_TTL_SECONDS,
)
from .models import DocumentModel, TextBlockModel
from .pdf_engine import inspect_document

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,48}$")


def sanitize_filename(name: str | None, default_name: str = "document.pdf", ensure_pdf: bool = True) -> str:
    raw = (name or "").replace("\x00", "").strip()
    raw = raw.replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", raw).strip(" .")
    if not cleaned:
        cleaned = default_name
    cleaned = cleaned[:120]
    if ensure_pdf and not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned


def _owner_dir_name(owner_id: str) -> str:
    return hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:24]


def sign_owner_token(owner_id: str) -> str:
    sig = hmac.new(SECRET_KEY, owner_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{owner_id}.{sig}"


def verify_owner_token(cookie_val: str | None) -> str | None:
    if not cookie_val or "." not in cookie_val:
        return None
    owner_id, sig = cookie_val.rsplit(".", 1)
    if not SAFE_ID_RE.match(owner_id):
        return None
    expected = hmac.new(SECRET_KEY, owner_id.encode("utf-8"), hashlib.sha256).hexdigest()
    if hmac.compare_digest(sig, expected):
        return owner_id
    return None


def new_owner_id() -> str:
    return secrets.token_urlsafe(18)


def validate_pdf_bytes(pdf_bytes: bytes) -> None:
    if not pdf_bytes:
        raise ValueError("Uploaded PDF is empty")
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise ValueError(f"File exceeds the {mb} MB upload limit")
    head = pdf_bytes[:1024].lstrip()
    if not head.startswith(b"%PDF-"):
        raise ValueError("Invalid file format: missing PDF signature (%PDF-)")
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.is_encrypted or doc.needs_pass:
            raise ValueError("Password-protected PDFs are not supported yet")
        if len(doc) == 0:
            raise ValueError("PDF contains zero pages")
        if len(doc) > MAX_PAGE_COUNT:
            raise ValueError(f"PDF exceeds the {MAX_PAGE_COUNT}-page limit")
    finally:
        doc.close()


@dataclass
class DocumentSession:
    doc_id: str
    owner_id: str
    filename: str
    work_dir: Path
    source_path: Path
    created_at: float
    last_accessed_at: float
    ocr_cache: dict[int, list[TextBlockModel]] = field(default_factory=dict)
    last_export_path: Path | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)


class SessionStore:
    def __init__(
        self,
        root: Path | None = None,
        ttl_seconds: int = SESSION_TTL_SECONDS,
        max_sessions: int = MAX_SESSIONS,
    ) -> None:
        self._root = (root or DATA_DIR).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._ttl_seconds = max(1, ttl_seconds)
        self._max_sessions = max(1, max_sessions)
        self._sessions: dict[str, DocumentSession] = {}
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._reaper_thread: threading.Thread | None = None

    def start_reaper(self) -> None:
        if self._reaper_thread and self._reaper_thread.is_alive():
            return
        self._stop_event.clear()
        interval = max(15, min(60, self._ttl_seconds // 2))

        def _run() -> None:
            while not self._stop_event.wait(interval):
                try:
                    self.purge_expired()
                except Exception:
                    pass

        self._reaper_thread = threading.Thread(target=_run, name="liquidflow-session-reaper", daemon=True)
        self._reaper_thread.start()

    def stop_reaper(self) -> None:
        self._stop_event.set()
        if self._reaper_thread and self._reaper_thread.is_alive():
            self._reaper_thread.join(timeout=2.0)

    def _write_meta(self, sess: DocumentSession) -> None:
        meta_path = sess.work_dir / "meta.json"
        payload = {
            "doc_id": sess.doc_id,
            "owner_id": sess.owner_id,
            "filename": sess.filename,
            "created_at": sess.created_at,
            "last_accessed_at": sess.last_accessed_at,
            "has_export": bool(sess.last_export_path and sess.last_export_path.exists()),
        }
        tmp = sess.work_dir / "meta.json.tmp"
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(meta_path)

    def _evict_if_needed(self) -> None:
        if len(self._sessions) < self._max_sessions:
            return
        oldest = sorted(self._sessions.values(), key=lambda s: s.last_accessed_at)
        overflow = len(self._sessions) - self._max_sessions + 1
        for sess in oldest[:overflow]:
            if sess.lock.acquire(blocking=False):
                try:
                    self._sessions.pop(sess.doc_id, None)
                    shutil.rmtree(sess.work_dir, ignore_errors=True)
                finally:
                    sess.lock.release()

    def create_from_bytes(
        self,
        filename: str,
        pdf_bytes: bytes,
        owner_id: str | None = None,
    ) -> tuple[DocumentSession, DocumentModel]:
        validate_pdf_bytes(pdf_bytes)
        owner = owner_id if (owner_id and SAFE_ID_RE.match(owner_id)) else new_owner_id()
        doc_id = secrets.token_urlsafe(12)
        safe_name = sanitize_filename(filename, default_name="document.pdf", ensure_pdf=True)

        owner_dir = self._root / _owner_dir_name(owner)
        work_dir = (owner_dir / doc_id).resolve()
        if not work_dir.is_relative_to(self._root):
            raise ValueError("Invalid workspace path")
        work_dir.mkdir(parents=True, exist_ok=True)
        source_path = work_dir / "source.pdf"
        source_path.write_bytes(pdf_bytes)

        doc = pymupdf.open(str(source_path))
        try:
            model = inspect_document(doc, doc_id=doc_id, filename=safe_name)
        finally:
            doc.close()

        now = time.time()
        sess = DocumentSession(
            doc_id=doc_id,
            owner_id=owner,
            filename=safe_name,
            work_dir=work_dir,
            source_path=source_path,
            created_at=now,
            last_accessed_at=now,
        )
        with self._lock:
            self._evict_if_needed()
            self._sessions[doc_id] = sess
            self._write_meta(sess)
        return sess, model

    def create_blank(
        self,
        width: float = 595.0,
        height: float = 842.0,
        owner_id: str | None = None,
    ) -> tuple[DocumentSession, DocumentModel]:
        doc = pymupdf.open()
        doc.new_page(width=width, height=height)
        pdf_bytes = doc.tobytes()
        doc.close()
        return self.create_from_bytes("blank_document.pdf", pdf_bytes, owner_id=owner_id)

    def get_for_owner(self, doc_id: str, owner_id: str | None) -> DocumentSession | None:
        if not SAFE_ID_RE.match(doc_id or "") or not owner_id or not SAFE_ID_RE.match(owner_id):
            return None
        now = time.time()
        with self._lock:
            sess = self._sessions.get(doc_id)
            if sess is not None:
                if sess.owner_id != owner_id:
                    return None
                if (now - sess.last_accessed_at) > self._ttl_seconds:
                    self._sessions.pop(doc_id, None)
                    shutil.rmtree(sess.work_dir, ignore_errors=True)
                    return None
                sess.last_accessed_at = now
                return sess

            # Disk recovery for multi-worker / restarted process (only under owner directory!)
            work_dir = (self._root / _owner_dir_name(owner_id) / doc_id).resolve()
            meta_path = work_dir / "meta.json"
            source_path = work_dir / "source.pdf"
            if not work_dir.is_relative_to(self._root) or not meta_path.exists() or not source_path.exists():
                return None
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                return None
            if meta.get("owner_id") != owner_id:
                return None
            last_acc = float(meta.get("last_accessed_at", 0.0))
            if (now - last_acc) > self._ttl_seconds:
                shutil.rmtree(work_dir, ignore_errors=True)
                return None
            export_path = work_dir / "output.pdf"
            sess = DocumentSession(
                doc_id=doc_id,
                owner_id=owner_id,
                filename=sanitize_filename(meta.get("filename")),
                work_dir=work_dir,
                source_path=source_path,
                created_at=float(meta.get("created_at", now)),
                last_accessed_at=now,
                last_export_path=export_path if export_path.exists() else None,
            )
            self._sessions[doc_id] = sess
            return sess

    def touch(self, sess: DocumentSession) -> None:
        sess.last_accessed_at = time.time()
        try:
            self._write_meta(sess)
        except OSError:
            pass

    def close_for_owner(self, doc_id: str, owner_id: str | None) -> bool:
        sess = self.get_for_owner(doc_id, owner_id)
        if not sess:
            return False
        with self._lock:
            self._sessions.pop(doc_id, None)
        with sess.lock:
            if sess.work_dir.exists():
                shutil.rmtree(sess.work_dir, ignore_errors=True)
        return True

    def active_count(self) -> int:
        with self._lock:
            return len(self._sessions)

    def purge_expired(self) -> int:
        now = time.time()
        removed = 0
        with self._lock:
            expired_ids = [
                did
                for did, s in self._sessions.items()
                if (now - s.last_accessed_at) > self._ttl_seconds
            ]
            for did in expired_ids:
                s = self._sessions.pop(did, None)
                if s and s.lock.acquire(blocking=False):
                    try:
                        shutil.rmtree(s.work_dir, ignore_errors=True)
                        removed += 1
                    finally:
                        s.lock.release()

            # Sweep disk directories belonging to timed-out / uncached sessions
            if self._root.exists():
                for owner_dir in list(self._root.iterdir()):
                    if not owner_dir.is_dir():
                        continue
                    for sess_dir in list(owner_dir.iterdir()):
                        if not sess_dir.is_dir():
                            continue
                        if sess_dir.name in self._sessions:
                            continue
                        meta_path = sess_dir / "meta.json"
                        try:
                            if meta_path.exists():
                                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                                last_acc = float(meta.get("last_accessed_at", 0.0))
                            else:
                                last_acc = sess_dir.stat().st_mtime
                            if (now - last_acc) > self._ttl_seconds:
                                shutil.rmtree(sess_dir, ignore_errors=True)
                                removed += 1
                        except OSError:
                            pass
                    try:
                        if owner_dir.exists() and not any(owner_dir.iterdir()):
                            owner_dir.rmdir()
                    except OSError:
                        pass
        return removed


session_store = SessionStore()
