from __future__ import annotations

import io
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pymupdf
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import (
    ALLOWED_ORIGIN_REGEX,
    ALLOWED_ORIGINS,
    COOKIE_NAME,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    MAX_PAGE_COUNT,
    MAX_UPLOAD_BYTES,
    SESSION_TTL_SECONDS,
)
from .font_manager import font_manager
from .models import (
    DocumentModel,
    FontCheckRequest,
    FontCheckResponse,
    PageModel,
    SaveDocumentPayload,
)
from .ocr_engine import inpaint_scanned_region_on_page, run_windows_ocr_on_page
from .pdf_engine import (
    _extract_image_bytes_with_alpha,
    _remove_image_do_from_stream,
    apply_edits_and_save,
    extract_page_model,
)
from .session_store import (
    DocumentSession,
    new_owner_id,
    sanitize_filename,
    session_store,
    sign_owner_token,
    validate_pdf_bytes,
    verify_owner_token,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    session_store.purge_expired()
    session_store.start_reaper()
    try:
        yield
    finally:
        session_store.stop_reaper()


app = FastAPI(
    title="LiquidFlow — Precision PDF Editor",
    version="2.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def normalize_api_and_security_headers(request: Request, call_next):
    path = request.scope.get("path", "")
    if path.startswith("/api/") and len(path) > 5 and path.endswith("/"):
        stripped = path.rstrip("/")
        if stripped:
            request.scope["path"] = stripped
            request.scope["raw_path"] = stripped.encode("ascii", errors="ignore")
    resp: Response = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if (request.scope.get("path") or "").startswith("/api/documents"):
        resp.headers["Cache-Control"] = "no-store, private"
    return resp


# Register CORS outermost so preflight and error responses always receive CORS headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Workspace-Token"],
)


def _extract_verified_owner(request: Request) -> str | None:
    """Resolve owner_id from signed workspace header, query token, or HttpOnly cookie."""
    for candidate in (
        request.headers.get("x-workspace-token"),
        request.query_params.get("ws"),
        request.cookies.get(COOKIE_NAME),
    ):
        verified = verify_owner_token(candidate)
        if verified:
            return verified
    return None


def _resolve_owner_from_request(request: Request) -> tuple[str, bool]:
    """Return (owner_id, should_set_cookie)."""
    verified = _extract_verified_owner(request)
    if verified:
        return verified, False
    return new_owner_id(), True


def _attach_workspace_auth(response: Response, owner_id: str, issue_cookie: bool) -> str:
    signed = sign_owner_token(owner_id)
    response.headers["X-Workspace-Token"] = signed
    if issue_cookie:
        is_secure = COOKIE_SECURE or COOKIE_SAMESITE == "none"
        response.set_cookie(
            key=COOKIE_NAME,
            value=signed,
            httponly=True,
            samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
            secure=is_secure,
            max_age=max(SESSION_TTL_SECONDS * 2, 7200),
            path="/",
        )
    return signed


def _require_owned_session(request: Request, doc_id: str) -> DocumentSession:
    owner_id = _extract_verified_owner(request)
    sess = session_store.get_for_owner(doc_id, owner_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Document session not found or expired")
    return sess


async def _read_upload_bounded(file: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise HTTPException(status_code=413, detail=f"Uploaded file exceeds {mb} MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


class CleanRenderRequest(BaseModel):
    dpi: int = Field(144, ge=24, le=360)
    hidden_text_bboxes: list[list[float]] = Field(default_factory=list)
    hidden_ocr_bboxes: list[list[float]] = Field(default_factory=list)
    hidden_images: list[dict[str, Any]] = Field(default_factory=list)


@app.get("/api/health")
def health() -> dict[str, Any]:
    fams = font_manager.list_system_families()
    return {
        "status": "ok",
        "system_font_count": len(fams),
        "active_sessions": session_store.active_count(),
        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        "max_pages": MAX_PAGE_COUNT,
        "session_ttl_seconds": SESSION_TTL_SECONDS,
    }


@app.post("/api/documents/upload", response_model=DocumentModel)
async def upload_document(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
) -> DocumentModel:
    data = await _read_upload_bounded(file)
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    owner_id, should_set = _resolve_owner_from_request(request)
    try:
        _, model = session_store.create_from_bytes(
            file.filename or "document.pdf",
            data,
            owner_id=owner_id,
        )
        model.ws_token = _attach_workspace_auth(response, owner_id, should_set)
        return model
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not open PDF: {exc}") from exc


@app.post("/api/documents/blank", response_model=DocumentModel)
def create_blank_document(request: Request, response: Response) -> DocumentModel:
    owner_id, should_set = _resolve_owner_from_request(request)
    _, model = session_store.create_blank(owner_id=owner_id)
    model.ws_token = _attach_workspace_auth(response, owner_id, should_set)
    return model


@app.get("/api/documents/{doc_id}", response_model=DocumentModel)
def get_document(request: Request, doc_id: str) -> DocumentModel:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        session_store.touch(sess)
        doc = pymupdf.open(str(sess.source_path))
        try:
            style_cache: dict[tuple[int | None, str], dict[str, Any]] = {}
            pages = [
                extract_page_model(
                    doc,
                    i,
                    ocr_blocks_override=sess.ocr_cache.get(i),
                    xref_style_cache=style_cache,
                )
                for i in range(len(doc))
            ]
            scanned_pages = [p.page_number for p in pages if p.is_scanned]
            return DocumentModel(
                doc_id=sess.doc_id,
                filename=sess.filename,
                page_count=len(doc),
                is_scanned_doc=len(scanned_pages) > 0,
                scanned_pages=scanned_pages,
                document_fonts=font_manager.extract_document_fonts(doc, xref_cache=style_cache),
                builtin_fonts=font_manager.list_builtin_fonts(),
                system_fonts=font_manager.list_system_families(),
                pages=pages,
            )
        finally:
            doc.close()


@app.delete("/api/documents/{doc_id}")
def close_document_session(request: Request, doc_id: str) -> dict[str, Any]:
    owner_id = _extract_verified_owner(request)
    closed = session_store.close_for_owner(doc_id, owner_id)
    return {"status": "closed" if closed else "not_found"}


@app.get("/api/documents/{doc_id}/pages/{page_index}/render")
def render_page(
    request: Request,
    doc_id: str,
    page_index: int,
    dpi: int = Query(144, ge=24, le=360),
) -> Response:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            if not (0 <= page_index < len(doc)):
                raise HTTPException(status_code=404, detail="Page out of range")
            page = doc[page_index]
            scale = dpi / 72.0
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return Response(content=pix.tobytes("png"), media_type="image/png")
        finally:
            doc.close()


@app.post("/api/documents/{doc_id}/pages/{page_index}/render-clean")
def render_page_clean(
    request: Request,
    doc_id: str,
    page_index: int,
    req: CleanRenderRequest,
) -> Response:
    """
    Render a page PNG with edited/moved/deleted text operators and images stripped in-memory,
    so the live editor canvas reflects real underlying PDF content without white-box coverups.
    """
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            if not (0 <= page_index < len(doc)):
                raise HTTPException(status_code=404, detail="Page out of range")
            page = doc[page_index]

            for sb in req.hidden_ocr_bboxes:
                inpaint_scanned_region_on_page(page, pymupdf.Rect(sb))

            added_redact = False
            for sb in req.hidden_text_bboxes:
                r = pymupdf.Rect(sb)
                if r.is_empty or r.width < 0.5 or r.height < 0.5:
                    continue
                dy = min(0.6, r.height * 0.08)
                tight = pymupdf.Rect(r.x0, r.y0 + dy, r.x1, r.y1 - dy)
                if tight.height < 0.5:
                    tight = r
                page.add_redact_annot(tight, fill=None)
                added_redact = True

            if added_redact:
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )

            for im in req.hidden_images:
                name = im.get("name")
                xref = im.get("xref")
                orig_bbox = im.get("orig_bbox")
                removed = False
                if name:
                    removed = _remove_image_do_from_stream(doc, page, name, orig_bbox)
                if not removed and xref:
                    page.delete_image(int(xref))

            dpi = max(24, min(360, req.dpi))
            scale = dpi / 72.0
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return Response(content=pix.tobytes("png"), media_type="image/png")
        finally:
            doc.close()


@app.get("/api/documents/{doc_id}/images/{xref}")
def get_extracted_image(request: Request, doc_id: str, xref: int) -> Response:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            raw = _extract_image_bytes_with_alpha(doc, xref)
            if not raw:
                raise HTTPException(status_code=404, detail="Image not found")
            media = "image/jpeg" if raw[:3] == b"\xff\xd8\xff" else "image/png"
            return Response(content=raw, media_type=media)
        finally:
            doc.close()


@app.get("/api/documents/{doc_id}/fonts/{xref}")
def get_embedded_font(request: Request, doc_id: str, xref: int) -> Response:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            res = font_manager.get_embedded_font_buffer(doc, xref)
            if not res:
                raise HTTPException(status_code=404, detail="Embedded font not extractable")
            ext, buf = res
            media = "font/otf" if ext == ".otf" else "font/ttf"
            return Response(content=buf, media_type=media)
        finally:
            doc.close()


@app.get("/api/fonts/system/{family}")
def get_system_font(
    family: str,
    bold: bool = Query(False),
    italic: bool = Query(False),
) -> Response:
    path = font_manager.resolve_system_font_path(family, bold=bold, italic=italic)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail=f"System font '{family}' not found")
    media = "font/otf" if path.suffix.lower() == ".otf" else "font/ttf"
    return FileResponse(path, media_type=media)


@app.post("/api/documents/{doc_id}/check-font", response_model=FontCheckResponse)
def check_font(request: Request, doc_id: str, req: FontCheckRequest) -> FontCheckResponse:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            return font_manager.check_font_coverage(doc, req.font_xref, req.font_family, req.text)
        finally:
            doc.close()


@app.post("/api/documents/{doc_id}/pages/{page_index}/ocr", response_model=PageModel)
def run_page_ocr(
    request: Request,
    doc_id: str,
    page_index: int,
    lang: str = Query("en-US"),
) -> PageModel:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        doc = pymupdf.open(str(sess.source_path))
        try:
            if not (0 <= page_index < len(doc)):
                raise HTTPException(status_code=404, detail="Page out of range")
            blocks, _ = run_windows_ocr_on_page(doc[page_index], page_index, lang=lang)
            sess.ocr_cache[page_index] = blocks
            session_store.touch(sess)
            return extract_page_model(doc, page_index, ocr_blocks_override=blocks)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"OCR failed: {exc}") from exc
        finally:
            doc.close()


@app.post("/api/documents/{doc_id}/save")
def save_document(request: Request, doc_id: str, payload: SaveDocumentPayload) -> dict[str, Any]:
    sess = _require_owned_session(request, doc_id)
    stem = Path(sess.filename).stem or "document"
    out_name = sanitize_filename(
        payload.output_filename or f"{stem}_edited.pdf",
        default_name=f"{stem}_edited.pdf",
        ensure_pdf=True,
    )
    out_path = sess.work_dir / "output.pdf"

    with sess.lock:
        try:
            apply_edits_and_save(
                source_path=sess.source_path,
                payload=payload,
                output_path=out_path,
                ocr_cache=sess.ocr_cache,
            )
            verify = pymupdf.open(str(out_path))
            page_count = len(verify)
            verify.close()
            sess.last_export_path = out_path
            session_store.touch(sess)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to save PDF: {exc}") from exc

    return {
        "status": "ok",
        "filename": out_name,
        "page_count": page_count,
        "size_bytes": out_path.stat().st_size,
        "download_url": f"/api/documents/{doc_id}/download?name={quote(out_name)}",
    }


@app.get("/api/documents/{doc_id}/download")
def download_document(
    request: Request,
    doc_id: str,
    name: str = Query("edited.pdf"),
) -> FileResponse:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        if not sess.last_export_path or not sess.last_export_path.exists():
            raise HTTPException(status_code=404, detail="No exported PDF found")
        safe = sanitize_filename(name, default_name="edited.pdf", ensure_pdf=True)
        session_store.touch(sess)
        return FileResponse(
            path=sess.last_export_path,
            media_type="application/pdf",
            filename=safe,
        )


@app.post("/api/documents/{doc_id}/merge")
async def merge_pdf_into_document(
    request: Request,
    doc_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    sess = _require_owned_session(request, doc_id)
    data = await _read_upload_bounded(file)
    try:
        validate_pdf_bytes(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with sess.lock:
        try:
            src_doc = pymupdf.open(str(sess.source_path))
            add_doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read PDF to merge: {exc}") from exc

        try:
            if len(src_doc) + len(add_doc) > MAX_PAGE_COUNT:
                src_doc.close()
                add_doc.close()
                raise HTTPException(
                    status_code=400,
                    detail=f"Merged document exceeds maximum page limit ({MAX_PAGE_COUNT} pages)",
                )
            start_idx = len(src_doc)
            src_doc.insert_pdf(add_doc)
            merged_tmp = sess.work_dir / "source_merged.pdf"
            src_doc.save(str(merged_tmp), garbage=3, deflate=True)
            src_doc.close()
            add_doc.close()
            merged_tmp.replace(sess.source_path)

            reopened = pymupdf.open(str(sess.source_path))
            merge_style_cache: dict[tuple[int | None, str], dict[str, Any]] = {}
            new_pages = [
                extract_page_model(reopened, i, xref_style_cache=merge_style_cache)
                for i in range(start_idx, len(reopened))
            ]
            doc_fonts = font_manager.extract_document_fonts(reopened, xref_cache=merge_style_cache)
            total_pages = len(reopened)
            reopened.close()
            session_store.touch(sess)
            return {
                "status": "ok",
                "added_count": len(new_pages),
                "page_count": total_pages,
                "new_pages": [p.model_dump() for p in new_pages],
                "document_fonts": [f.model_dump() for f in doc_fonts],
            }
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to merge PDF: {exc}") from exc


@app.get("/api/documents/{doc_id}/export-images")
def export_pages_as_images(
    request: Request,
    doc_id: str,
    dpi: int = Query(150, ge=72, le=300),
) -> Response:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        target_pdf = (
            sess.last_export_path
            if (sess.last_export_path and sess.last_export_path.exists())
            else sess.source_path
        )
        doc = pymupdf.open(str(target_pdf))
        buf = io.BytesIO()
        stem = sanitize_filename(Path(sess.filename).stem or "document", ensure_pdf=False)
        try:
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                scale = dpi / 72.0
                mat = pymupdf.Matrix(scale, scale)
                for idx in range(len(doc)):
                    pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
                    zf.writestr(f"{stem}_page_{idx + 1}.png", pix.tobytes("png"))
        finally:
            doc.close()
        session_store.touch(sess)
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{stem}_pages_png.zip"'},
        )


@app.post("/api/documents/{doc_id}/reopen-saved", response_model=DocumentModel)
def reopen_saved_document(request: Request, response: Response, doc_id: str) -> DocumentModel:
    sess = _require_owned_session(request, doc_id)
    with sess.lock:
        if not sess.last_export_path or not sess.last_export_path.exists():
            raise HTTPException(status_code=404, detail="No exported PDF found")
        pdf_bytes = sess.last_export_path.read_bytes()
        stem = Path(sess.filename).stem or "document"
        owner_id = sess.owner_id
    _, model = session_store.create_from_bytes(f"{stem}_edited.pdf", pdf_bytes, owner_id=owner_id)
    model.ws_token = _attach_workspace_auth(response, owner_id, False)
    return model


@app.api_route(
    "/api/{rest_of_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    include_in_schema=False,
)
def api_not_found(rest_of_path: str) -> Response:
    raise HTTPException(status_code=404, detail=f"API endpoint '/api/{rest_of_path}' not found")


# Serve built frontend if present (API fallback above prevents StaticFiles 405 on unknown /api/*)
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
