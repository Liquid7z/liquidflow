from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

import pymupdf
from fastapi.testclient import TestClient

from backend.app import app
from backend.session_store import SessionStore, sanitize_filename, session_store


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), text, fontsize=14, fontname="helv")
    raw = doc.tobytes()
    doc.close()
    return raw


def test_cross_user_session_isolation_and_explicit_cleanup() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    up_a = client_a.post(
        "/api/documents/upload",
        files={"file": ("secret_a.pdf", _make_pdf("User A Private Budget"), "application/pdf")},
    )
    assert up_a.status_code == 200
    assert "no-store" in up_a.headers.get("cache-control", "")
    assert up_a.headers.get("x-content-type-options") == "nosniff"
    doc_id_a = up_a.json()["doc_id"]

    # User B initializes their own workspace and tries to access User A's document
    client_b.post("/api/documents/blank")
    assert client_b.get(f"/api/documents/{doc_id_a}").status_code == 404
    assert client_b.post(f"/api/documents/{doc_id_a}/save", json={}).status_code == 404
    assert client_b.delete(f"/api/documents/{doc_id_a}").json()["status"] == "not_found"

    # Forged cookie cannot read User A's document
    client_forged = TestClient(app, cookies={"pf_ws": "forged_owner_id.deadbeef"})
    assert client_forged.get(f"/api/documents/{doc_id_a}").status_code == 404

    # Simulate multi-worker cache miss: clear in-memory dict, verify owner A recovers cleanly from disk
    sess_a = next(iter([s for did, s in session_store._sessions.items() if did == doc_id_a]))
    work_dir_a = sess_a.work_dir
    session_store._sessions.pop(doc_id_a, None)
    assert client_a.get(f"/api/documents/{doc_id_a}").status_code == 200

    # User A can save & download with sanitized path-traversal filename
    save_res = client_a.post(
        f"/api/documents/{doc_id_a}/save",
        json={"output_filename": "../../evil\\../../report.pdf"},
    )
    assert save_res.status_code == 200
    assert ".." not in save_res.json()["filename"]
    assert "/" not in save_res.json()["filename"]
    dl = client_a.get(save_res.json()["download_url"])
    assert dl.status_code == 200
    assert dl.content[:4] == b"%PDF"

    # User B still cannot download User A's saved PDF
    assert client_b.get(save_res.json()["download_url"]).status_code == 404

    # Explicit DELETE purges temporary directory on disk immediately
    del_res = client_a.delete(f"/api/documents/{doc_id_a}")
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "closed"
    assert not work_dir_a.exists()
    assert client_a.get(f"/api/documents/{doc_id_a}").status_code == 404


def test_file_validation_and_ttl_reaper(tmp_path: Path) -> None:
    client = TestClient(app)

    # Reject non-PDF spoofed bytes
    bad = client.post(
        "/api/documents/upload",
        files={"file": ("payload.pdf", b"<html>not a pdf</html>", "application/pdf")},
    )
    assert bad.status_code == 400

    # Reject empty upload
    empty = client.post(
        "/api/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 400

    # Reject encrypted PDF
    enc_doc = pymupdf.open()
    enc_doc.new_page()
    enc_bytes = enc_doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_128, owner_pw="secret", user_pw="secret")
    enc_doc.close()
    enc_res = client.post(
        "/api/documents/upload",
        files={"file": ("locked.pdf", enc_bytes, "application/pdf")},
    )
    assert enc_res.status_code == 400

    assert sanitize_filename("../../etc/passwd\x00.pdf") == "passwd.pdf"

    # Test isolated SessionStore TTL reaping
    store = SessionStore(root=tmp_path / "sessions", ttl_seconds=1, max_sessions=10)
    sess, _ = store.create_from_bytes("temp.pdf", _make_pdf("Ephemeral"), owner_id="owner_alpha_1234")
    assert sess.work_dir.exists()
    sess.last_accessed_at = time.time() - 5.0
    removed = store.purge_expired()
    assert removed >= 1
    assert not sess.work_dir.exists()
    assert store.get_for_owner(sess.doc_id, "owner_alpha_1234") is None


def test_simultaneous_multi_user_concurrent_edits() -> None:
    def run_user(user_idx: int) -> str:
        c = TestClient(app)
        up = c.post(
            "/api/documents/upload",
            files={"file": (f"user_{user_idx}.pdf", _make_pdf(f"Initial-{user_idx}"), "application/pdf")},
        )
        assert up.status_code == 200
        model = up.json()
        did = model["doc_id"]
        blk = model["pages"][0]["text_blocks"][0]

        sv = c.post(
            f"/api/documents/{did}/save",
            json={
                "edit_text_ops": [
                    {
                        "block_id": blk["id"],
                        "page_index": 0,
                        "action": "edit",
                        "text": f"Final-User-{user_idx}",
                        "bbox": blk["bbox"],
                        "origin": blk["origin"],
                        "font_family": blk["font_family"],
                        "font_size": blk["font_size"],
                        "color": blk["color"],
                        "orig_span_bboxes": blk["orig_span_bboxes"],
                    }
                ]
            },
        )
        assert sv.status_code == 200
        dl = c.get(sv.json()["download_url"])
        assert dl.status_code == 200
        pdf = pymupdf.open(stream=dl.content, filetype="pdf")
        txt = pdf[0].get_text("text")
        pdf.close()
        c.delete(f"/api/documents/{did}")
        return txt

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run_user, [1, 2, 3, 4]))

    for idx, txt in enumerate(results, start=1):
        assert f"Final-User-{idx}" in txt
        assert f"Initial-{idx}" not in txt
        for other in (1, 2, 3, 4):
            if other != idx:
                assert f"Final-User-{other}" not in txt
