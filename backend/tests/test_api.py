from __future__ import annotations

from pathlib import Path

import io
import zipfile

import pymupdf
from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_full_api_upload_edit_save_reopen_roundtrip() -> None:
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((60, 90), "Original Contract Title", fontname="helv", fontsize=20, color=(0, 0, 0))
    pdf_bytes = doc.tobytes()
    doc.close()

    # Upload
    up = client.post(
        "/api/documents/upload",
        files={"file": ("contract.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 200
    doc_model = up.json()
    doc_id = doc_model["doc_id"]
    assert doc_model["page_count"] == 1
    blk = doc_model["pages"][0]["text_blocks"][0]

    # Render clean preview
    rc = client.post(
        f"/api/documents/{doc_id}/pages/0/render-clean",
        json={"dpi": 96, "hidden_text_bboxes": blk["orig_span_bboxes"]},
    )
    assert rc.status_code == 200
    assert rc.headers["content-type"] == "image/png"
    assert len(rc.content) > 500

    # Save edits
    save_res = client.post(
        f"/api/documents/{doc_id}/save",
        json={
            "edit_text_ops": [
                {
                    "block_id": blk["id"],
                    "page_index": 0,
                    "action": "edit",
                    "text": "Modified Contract Title",
                    "bbox": blk["bbox"],
                    "origin": blk["origin"],
                    "font_family": "Arial",
                    "font_size": 22.0,
                    "color": "#0282e5",
                    "bold": True,
                    "italic": False,
                    "align": "left",
                    "orig_span_bboxes": blk["orig_span_bboxes"],
                }
            ]
        },
    )
    assert save_res.status_code == 200
    save_json = save_res.json()
    assert save_json["filename"] == "contract_edited.pdf"

    # Download
    dl = client.get(save_json["download_url"])
    assert dl.status_code == 200
    assert dl.content[:4] == b"%PDF"

    # Reopen saved PDF in editor
    reopen = client.post(f"/api/documents/{doc_id}/reopen-saved")
    assert reopen.status_code == 200
    reopened_model = reopen.json()
    texts = [b["text"] for b in reopened_model["pages"][0]["text_blocks"]]
    assert any("Modified Contract Title" in t for t in texts)
    assert not any("Original Contract Title" in t for t in texts)


def test_blank_document_creation() -> None:
    res = client.post("/api/documents/blank")
    assert res.status_code == 200
    data = res.json()
    assert data["page_count"] == 1
    assert data["filename"] == "blank_document.pdf"


def test_pdffiller_features_redaction_marks_merge_watermark_flatten_and_png_zip() -> None:
    # Build two real PDFs: a sensitive agreement + a 1-page attachment
    doc1 = pymupdf.open()
    p1 = doc1.new_page(width=595, height=842)
    p1.insert_text((50, 70), "Employee Agreement - Public Header", fontsize=14, fontname="hebo")
    p1.insert_text((50, 110), "SSN: 123-45-6789 (Confidential)", fontsize=11, fontname="helv")
    p1.insert_text((50, 145), "Temporary Draft Note To Erase", fontsize=11, fontname="helv")
    p1.insert_text((50, 185), "Unrelated Clause Remains Intact", fontsize=11, fontname="helv")
    pdf1_bytes = doc1.tobytes()
    doc1.close()

    doc2 = pymupdf.open()
    p2 = doc2.new_page(width=595, height=842)
    p2.insert_text((50, 80), "Appendix A - Attached Schedule", fontsize=13, fontname="hebo")
    pdf2_bytes = doc2.tobytes()
    doc2.close()

    up = client.post(
        "/api/documents/upload",
        files={"file": ("agreement.pdf", pdf1_bytes, "application/pdf")},
    )
    assert up.status_code == 200
    doc_model = up.json()
    doc_id = doc_model["doc_id"]

    # Find exact coordinates of the sensitive SSN and erase lines
    blocks = doc_model["pages"][0]["text_blocks"]
    ssn_blk = next(b for b in blocks if "123-45-6789" in b["text"])
    erase_blk = next(b for b in blocks if "Temporary Draft" in b["text"])

    # Merge second PDF via API
    mg = client.post(
        f"/api/documents/{doc_id}/merge",
        files={"file": ("appendix.pdf", pdf2_bytes, "application/pdf")},
    )
    assert mg.status_code == 200
    mg_json = mg.json()
    assert mg_json["added_count"] == 1
    assert mg_json["page_count"] == 2
    assert any("Appendix A" in tb["text"] for tb in mg_json["new_pages"][0]["text_blocks"])

    # Save with: blackout redaction, erase, vector check/cross/circle, form field + flatten=True, watermark
    save_res = client.post(
        f"/api/documents/{doc_id}/save",
        json={
            "shape_ops": [
                {
                    "id": "blk1",
                    "page_index": 0,
                    "kind": "blackout",
                    "bbox": [ssn_blk["bbox"][0] - 2, ssn_blk["bbox"][1] - 2, ssn_blk["bbox"][2] + 4, ssn_blk["bbox"][3] + 2],
                    "stroke_color": "#000000",
                    "fill_color": "#000000",
                    "stroke_width": 0,
                    "opacity": 1.0,
                },
                {
                    "id": "ers1",
                    "page_index": 0,
                    "kind": "erase",
                    "bbox": [erase_blk["bbox"][0] - 2, erase_blk["bbox"][1] - 2, erase_blk["bbox"][2] + 4, erase_blk["bbox"][3] + 2],
                    "stroke_color": "#ffffff",
                    "fill_color": "#ffffff",
                    "stroke_width": 0,
                    "opacity": 1.0,
                },
                {
                    "id": "chk1",
                    "page_index": 0,
                    "kind": "check",
                    "bbox": [50, 220, 68, 238],
                    "stroke_color": "#059669",
                    "stroke_width": 2.2,
                },
                {
                    "id": "crs1",
                    "page_index": 0,
                    "kind": "cross",
                    "bbox": [80, 220, 98, 238],
                    "stroke_color": "#dc2626",
                    "stroke_width": 2.2,
                },
                {
                    "id": "cir1",
                    "page_index": 0,
                    "kind": "circle",
                    "bbox": [110, 218, 138, 240],
                    "stroke_color": "#4f46e5",
                    "stroke_width": 2.0,
                },
            ],
            "form_field_ops": [
                {
                    "id": "ff_signer",
                    "page_index": 0,
                    "action": "add",
                    "field_name": "signer_name",
                    "kind": "text",
                    "bbox": [50, 260, 260, 285],
                    "value": "Jane Doe",
                    "font_size": 11.0,
                }
            ],
            "watermark": {
                "text": "CONFIDENTIAL",
                "color": "#475569",
                "opacity": 0.25,
                "font_size": 48.0,
                "rotation": -35.0,
                "scope": "all",
                "page_index": 0,
            },
            "flatten": True,
            "output_filename": "final_signed.pdf",
        },
    )
    assert save_res.status_code == 200
    assert save_res.json()["filename"] == "final_signed.pdf"
    assert save_res.json()["page_count"] == 2

    dl = client.get(save_res.json()["download_url"])
    assert dl.status_code == 200
    out_doc = pymupdf.open(stream=dl.content, filetype="pdf")
    p0_txt = out_doc[0].get_text("text")
    p1_txt = out_doc[1].get_text("text")

    # Sensitive SSN & erased line MUST NOT exist in extracted text!
    assert "123-45-6789" not in p0_txt
    assert "Temporary Draft Note" not in p0_txt
    # Public header, unrelated clause, flattened form text, watermark, and merged page 2 MUST exist!
    assert "Public Header" in p0_txt
    assert "Unrelated Clause Remains Intact" in p0_txt
    assert "Jane Doe" in p0_txt
    assert "CONFIDENTIAL" in p0_txt
    assert "CONFIDENTIAL" in p1_txt
    assert "Appendix A" in p1_txt
    # Flatten baked interactive widgets permanently into page graphics
    assert len(list(out_doc[0].widgets() or [])) == 0
    # Vector marks rendered cleanly in page drawings
    assert len(out_doc[0].get_drawings()) >= 4
    out_doc.close()

    # Export pages as PNG ZIP
    zip_res = client.get(f"/api/documents/{doc_id}/export-images")
    assert zip_res.status_code == 200
    assert "application/zip" in zip_res.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
        names = zf.namelist()
        assert len(names) == 2
        assert zf.read(names[0])[:8] == b"\x89PNG\r\n\x1a\n"
        assert zf.read(names[1])[:8] == b"\x89PNG\r\n\x1a\n"
