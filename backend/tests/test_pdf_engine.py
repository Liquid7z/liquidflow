from __future__ import annotations

import base64
import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from backend.font_manager import font_manager
from backend.models import (
    AnnotationOperation,
    AppendTextOperation,
    EditTextOperation,
    FormFieldOperation,
    ImageOperation,
    LinkOperation,
    PageOperation,
    SaveDocumentPayload,
    ShapeOperation,
)
from backend.ocr_engine import detect_scanned_page, run_windows_ocr_on_page
from backend.pdf_engine import apply_edits_and_save, inspect_document


def _make_sample_image(color: tuple[int, int, int], size=(120, 80)) -> bytes:
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, size[0] - 5, size[1] - 5], outline=(255, 255, 255), width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_rich_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    # Colored background box behind heading so any white-rectangle hack would be obvious
    p1.draw_rect(pymupdf.Rect(40, 40, 550, 120), color=(0.1, 0.3, 0.7), fill=(0.88, 0.94, 1.0), width=1.5)
    p1.insert_text((55, 80), "Quarterly Report 2026", fontname="helv", fontsize=22, color=(0.05, 0.15, 0.45))

    p1.insert_textbox(
        pymupdf.Rect(55, 145, 520, 240),
        "First line of the editable body paragraph.\nSecond line stays nicely aligned.",
        fontname="tiro",
        fontsize=12,
        color=(0.1, 0.1, 0.1),
    )
    p1.insert_text((55, 265), "Unrelated footer line must stay untouched.", fontname="cour", fontsize=11, color=(0.2, 0.2, 0.2))

    # Embedded image
    p1.insert_image(pymupdf.Rect(55, 300, 215, 400), stream=_make_sample_image((200, 50, 50), (160, 100)))

    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((55, 80), "Second Page Title", fontname="hebo", fontsize=18, color=(0, 0, 0))
    doc.save(str(path))
    doc.close()
    return path


def test_true_text_edit_preserves_background_and_removes_old_operators(tmp_path: Path) -> None:
    src = _create_rich_pdf(tmp_path / "src.pdf")
    doc = pymupdf.open(str(src))
    model = inspect_document(doc, "test1", "src.pdf")
    doc.close()

    p1 = model.pages[0]
    headline = next(b for b in p1.text_blocks if "Quarterly Report" in b.text)
    para = next(b for b in p1.text_blocks if "First line" in b.text)

    out = tmp_path / "edited.pdf"
    payload = SaveDocumentPayload(
        edit_text_ops=[
            EditTextOperation(
                block_id=headline.id,
                page_index=0,
                action="edit",
                text="Annual Summary 2027",
                bbox=[headline.bbox[0], headline.bbox[1] + 5, headline.bbox[2] + 40, headline.bbox[3] + 5],
                origin=[headline.origin[0], headline.origin[1] + 5],
                font_family="Arial",
                font_size=20.0,
                color="#b91c1c",
                bold=True,
                italic=True,
                align="left",
                orig_span_bboxes=headline.orig_span_bboxes,
            ),
            EditTextOperation(
                block_id=para.id,
                page_index=0,
                action="edit",
                text="Updated paragraph text with center alignment.\nStill clean and sharp.",
                bbox=[para.bbox[0], para.bbox[1], para.bbox[2], para.bbox[3] + 20],
                font_family="Times New Roman",
                font_size=13.0,
                color="#0f5132",
                bold=False,
                italic=False,
                align="center",
                line_height=1.3,
                orig_span_bboxes=para.orig_span_bboxes,
            ),
        ]
    )
    apply_edits_and_save(src, payload, out)

    reopened = pymupdf.open(str(out))
    try:
        txt = reopened[0].get_text()
        assert "Annual Summary 2027" in txt
        assert "Updated paragraph text" in txt
        assert "Unrelated footer line must stay untouched." in txt
        # Old text MUST NOT exist anywhere in content stream or extracted text!
        assert "Quarterly Report 2026" not in txt
        assert "First line of the editable" not in txt

        # Background light-blue rectangle must still exist in drawings, and NO white fill rectangle was drawn!
        drawings = reopened[0].get_drawings()
        fills = [d.get("fill") for d in drawings if d.get("fill") is not None]
        assert any(abs(f[0] - 0.88) < 0.05 and abs(f[2] - 1.0) < 0.05 for f in fills)
        assert not any(f == (1.0, 1.0, 1.0) for f in fills)
    finally:
        reopened.close()


def test_existing_image_move_resize_replace_and_delete(tmp_path: Path) -> None:
    src = _create_rich_pdf(tmp_path / "img_src.pdf")
    doc = pymupdf.open(str(src))
    model = inspect_document(doc, "test_img", "img_src.pdf")
    doc.close()

    img_item = model.pages[0].images[0]

    # 1. Move & resize existing image
    moved_out = tmp_path / "img_moved.pdf"
    apply_edits_and_save(
        src,
        SaveDocumentPayload(
            image_ops=[
                ImageOperation(
                    id=img_item.id,
                    page_index=0,
                    action="transform",
                    xref=img_item.xref,
                    name=img_item.name,
                    orig_bbox=img_item.bbox,
                    new_bbox=[300.0, 420.0, 500.0, 540.0],
                    rotation=90.0,
                )
            ]
        ),
        moved_out,
    )
    d1 = pymupdf.open(str(moved_out))
    try:
        infos = d1[0].get_image_info(xrefs=True)
        assert len(infos) == 1
        bx = infos[0]["bbox"]
        assert abs(bx[0] - 300.0) < 2.0 and abs(bx[1] - 420.0) < 2.0
        assert abs(bx[2] - 500.0) < 2.0 and abs(bx[3] - 540.0) < 2.0
    finally:
        d1.close()

    # 2. Replace existing image
    new_png = _make_sample_image((20, 180, 60), (90, 90))
    rep_out = tmp_path / "img_replaced.pdf"
    apply_edits_and_save(
        src,
        SaveDocumentPayload(
            image_ops=[
                ImageOperation(
                    id=img_item.id,
                    page_index=0,
                    action="replace",
                    xref=img_item.xref,
                    name=img_item.name,
                    orig_bbox=img_item.bbox,
                    new_bbox=img_item.bbox,
                    image_data_b64=base64.b64encode(new_png).decode("ascii"),
                )
            ]
        ),
        rep_out,
    )
    d2 = pymupdf.open(str(rep_out))
    try:
        infos = d2[0].get_image_info(xrefs=True)
        assert len(infos) == 1
        assert infos[0]["width"] == 90 and infos[0]["height"] == 90
    finally:
        d2.close()

    # 3. True delete of existing image
    del_out = tmp_path / "img_deleted.pdf"
    apply_edits_and_save(
        src,
        SaveDocumentPayload(
            image_ops=[
                ImageOperation(
                    id=img_item.id,
                    page_index=0,
                    action="delete",
                    xref=img_item.xref,
                    name=img_item.name,
                    orig_bbox=img_item.bbox,
                )
            ]
        ),
        del_out,
    )
    d3 = pymupdf.open(str(del_out))
    try:
        assert len(d3[0].get_image_info(xrefs=True)) == 0
        assert len(d3[0].get_images(full=True)) == 0
    finally:
        d3.close()


def test_shapes_annotations_links_forms_and_page_ops(tmp_path: Path) -> None:
    src = _create_rich_pdf(tmp_path / "ops_src.pdf")
    out = tmp_path / "ops_out.pdf"
    payload = SaveDocumentPayload(
        append_text_ops=[
            AppendTextOperation(
                id="newtxt1",
                page_index=0,
                text="Inserted Watermark Note",
                bbox=[55, 500, 300, 540],
                font_family="Arial",
                font_size=14,
                color="#1d4ed8",
                bold=True,
            )
        ],
        shape_ops=[
            ShapeOperation(
                id="sh1",
                page_index=0,
                kind="rectangle",
                bbox=[300, 300, 450, 380],
                stroke_color="#dc2626",
                fill_color="#fee2e2",
                stroke_width=2.0,
            ),
            ShapeOperation(
                id="sh2",
                page_index=0,
                kind="arrow",
                bbox=[300, 410, 450, 410],
                stroke_color="#000000",
                stroke_width=2.0,
            ),
        ],
        annotation_ops=[
            AnnotationOperation(
                id="an1",
                page_index=0,
                kind="highlight",
                bbox=[55, 255, 220, 270],
                color="#FFD500",
            ),
            AnnotationOperation(
                id="an2",
                page_index=0,
                kind="comment",
                bbox=[500, 60, 524, 84],
                color="#f59e0b",
                contents="Reviewed OK",
            ),
        ],
        link_ops=[
            LinkOperation(
                id="lk1",
                page_index=0,
                action="add",
                bbox=[55, 500, 250, 525],
                kind="uri",
                uri="https://example.org/report",
            )
        ],
        form_field_ops=[
            FormFieldOperation(
                id="ff1",
                page_index=0,
                action="add",
                field_name="reviewer_name",
                kind="text",
                bbox=[55, 560, 260, 584],
                value="Jane Doe",
            )
        ],
        page_ops=[
            PageOperation(action="rotate", page_index=1, angle=90),
            PageOperation(action="insert_blank", page_index=2),
        ],
    )
    apply_edits_and_save(src, payload, out)

    reopened = pymupdf.open(str(out))
    try:
        assert len(reopened) == 3
        assert "Inserted Watermark Note" in reopened[0].get_text()
        assert any(l.get("uri") == "https://example.org/report" for l in reopened[0].get_links())
        annots = list(reopened[0].annots() or [])
        assert len(annots) >= 2
        widgets = list(reopened[0].widgets() or [])
        assert any(w.field_name == "reviewer_name" and w.field_value == "Jane Doe" for w in widgets)
        assert reopened[1].rotation == 90
    finally:
        reopened.close()


def test_scanned_pdf_detection_and_windows_ocr_edit(tmp_path: Path) -> None:
    # Create a true scanned-style PDF (pure raster image of text, zero vector text)
    img = Image.new("RGB", (1200, 1600), (248, 245, 236))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 48)
    except Exception:
        font = ImageFont.load_default()
    draw.text((120, 180), "INVOICE NUMBER 4092", fill=(20, 20, 20), font=font)
    draw.text((120, 280), "Amount Due Five Hundred Dollars", fill=(30, 30, 30), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    scan_pdf = tmp_path / "scanned.pdf"
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=793)
    p.insert_image(p.rect, stream=buf.getvalue())
    doc.save(str(scan_pdf))
    doc.close()

    d_scan = pymupdf.open(str(scan_pdf))
    is_scan, reason, has_ocr = detect_scanned_page(d_scan[0])
    assert is_scan is True
    assert has_ocr is False

    blocks, raw_text = run_windows_ocr_on_page(d_scan[0], 0)
    d_scan.close()
    assert len(blocks) >= 1
    assert "4092" in raw_text or "INVOICE" in raw_text.upper()

    target = blocks[0]
    edited_scan = tmp_path / "scanned_edited.pdf"
    apply_edits_and_save(
        scan_pdf,
        SaveDocumentPayload(
            edit_text_ops=[
                EditTextOperation(
                    block_id=target.id,
                    page_index=0,
                    action="edit",
                    text="INVOICE NUMBER 9999",
                    bbox=target.bbox,
                    origin=target.origin,
                    font_family="Arial",
                    font_size=target.font_size,
                    color=target.color,
                    orig_span_bboxes=target.orig_span_bboxes,
                    is_ocr=True,
                )
            ]
        ),
        edited_scan,
        ocr_cache={0: blocks},
    )

    reopened = pymupdf.open(str(edited_scan))
    try:
        assert "INVOICE NUMBER 9999" in reopened[0].get_text()
    finally:
        reopened.close()


def test_font_coverage_check_with_subset_font(tmp_path: Path) -> None:
    # PyMuPDF creates subset fonts when embedding TTF with subset=True or standard fonts
    pdf_path = tmp_path / "font_test.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    arial_path = font_manager.resolve_system_font_path("Arial")
    assert arial_path is not None
    p.insert_font(fontname="F0", fontfile=str(arial_path))
    p.insert_text((50, 100), "ABC", fontname="F0", fontsize=16)
    doc.subset_fonts()
    doc.save(str(pdf_path))
    doc.close()

    d = pymupdf.open(str(pdf_path))
    try:
        model = inspect_document(d, "ftest", "font_test.pdf")
        blk = model.pages[0].text_blocks[0]
        res_ok = font_manager.check_font_coverage(d, blk.font_xref, blk.font_family, "CAB")
        assert res_ok.can_use_original is True
        res_missing = font_manager.check_font_coverage(d, blk.font_xref, blk.font_family, "XYZ")
        # If subset removed X, Y, Z, check reports missing chars cleanly
        if blk.font_xref is not None and not res_missing.can_use_original:
            assert len(res_missing.missing_chars) > 0
            assert res_missing.suggested_replacement
    finally:
        d.close()


def test_bold_detection_for_faux_stroke_and_double_strike_and_preserve_after_edit(tmp_path: Path) -> None:
    from backend.font_manager import classify_font_category, normalize_pdf_font_name

    # Verify expanded weight name normalization and font category preservation
    assert normalize_pdf_font_name("ABCDEF+Inter-700")[1] is True
    assert normalize_pdf_font_name("CMBX10")[1] is True
    assert normalize_pdf_font_name("Calibri,Bold")[1] is True
    fam_g, b_g, i_g = normalize_pdf_font_name("Georgia-BoldItalic")
    assert fam_g == "Georgia" and b_g is True and i_g is True
    assert classify_font_category("Georgia") == "serif"
    assert classify_font_category("Fira Code") == "mono"

    src = tmp_path / "faux_bold.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    # 1. Stroke faux-bold (render_mode=2, flags=0, char_flags=16)
    p.insert_text(
        (72, 110),
        "Stroke Faux Bold",
        fontname="helv",
        fontsize=14,
        render_mode=2,
        border_width=0.032,
        color=(0.1, 0.2, 0.5),
    )
    # 2. Double-strike faux-bold (two overlapping regular spans within 0.5pt)
    p.insert_text((72, 170), "Overprint Title", fontname="tiro", fontsize=15, color=(0, 0, 0))
    p.insert_text((72.4, 170), "Overprint Title", fontname="tiro", fontsize=15, color=(0, 0, 0))
    # 3. Embedded TTF bold font
    bold_path = font_manager.resolve_system_font_path("Arial", bold=True, italic=False)
    if bold_path is not None:
        p.insert_font(fontname="SysBold", fontfile=str(bold_path))
        p.insert_text((72, 230), "Embedded Bold", fontname="SysBold", fontsize=13, color=(0.1, 0.1, 0.1))
    doc.save(str(src))
    doc.close()

    d_in = pymupdf.open(str(src))
    try:
        model = inspect_document(d_in, "fb", "faux_bold.pdf")
    finally:
        d_in.close()

    blocks = model.pages[0].text_blocks
    stroke_blk = next(b for b in blocks if "Stroke Faux Bold" in b.text)
    overprint_blks = [b for b in blocks if "Overprint Title" in b.text]
    assert stroke_blk.bold is True
    assert len(overprint_blks) == 1
    assert overprint_blks[0].bold is True
    assert overprint_blks[0].font_family == "Times New Roman"

    edit_ops = [
        EditTextOperation(
            block_id=stroke_blk.id,
            page_index=0,
            action="edit",
            text="Edited Stroke Bold",
            bbox=stroke_blk.bbox,
            origin=stroke_blk.origin,
            font_family=stroke_blk.font_family,
            font_xref=stroke_blk.font_xref,
            use_original_font=False,
            font_size=stroke_blk.font_size,
            color=stroke_blk.color,
            bold=stroke_blk.bold,
            italic=stroke_blk.italic,
            orig_span_bboxes=stroke_blk.orig_span_bboxes,
        ),
        EditTextOperation(
            block_id=overprint_blks[0].id,
            page_index=0,
            action="edit",
            text="Edited Serif Bold",
            bbox=overprint_blks[0].bbox,
            origin=overprint_blks[0].origin,
            font_family=overprint_blks[0].font_family,
            font_xref=overprint_blks[0].font_xref,
            use_original_font=False,
            font_size=overprint_blks[0].font_size,
            color=overprint_blks[0].color,
            bold=overprint_blks[0].bold,
            italic=overprint_blks[0].italic,
            orig_span_bboxes=overprint_blks[0].orig_span_bboxes,
        ),
    ]
    if bold_path is not None:
        emb_blk = next(b for b in blocks if "Embedded Bold" in b.text)
        assert emb_blk.bold is True
        edit_ops.append(
            EditTextOperation(
                block_id=emb_blk.id,
                page_index=0,
                action="edit",
                text="Edited System Bold",
                bbox=emb_blk.bbox,
                origin=emb_blk.origin,
                font_family=emb_blk.font_family,
                font_xref=emb_blk.font_xref,
                use_original_font=True,
                font_size=emb_blk.font_size,
                color=emb_blk.color,
                bold=emb_blk.bold,
                italic=emb_blk.italic,
                orig_span_bboxes=emb_blk.orig_span_bboxes,
            )
        )

    out_pdf = tmp_path / "faux_bold_out.pdf"
    apply_edits_and_save(src, SaveDocumentPayload(edit_text_ops=edit_ops), out_pdf)

    reopened = pymupdf.open(str(out_pdf))
    try:
        m_out = inspect_document(reopened, "fb_out", "faux_bold_out.pdf")
        out_blocks = m_out.pages[0].text_blocks
        s_out = next(b for b in out_blocks if "Edited Stroke Bold" in b.text)
        t_out = next(b for b in out_blocks if "Edited Serif Bold" in b.text)
        assert s_out.bold is True
        assert abs(s_out.font_size - stroke_blk.font_size) < 0.2
        assert abs(s_out.origin[1] - stroke_blk.origin[1]) < 1.0
        assert t_out.bold is True
        assert t_out.font_family == "Times New Roman"
        assert abs(t_out.origin[1] - overprint_blks[0].origin[1]) < 1.0
        if bold_path is not None:
            e_out = next(b for b in out_blocks if "Edited System Bold" in b.text)
            assert e_out.bold is True
    finally:
        reopened.close()


def test_type0_cidfont_descendant_descriptor_and_cache() -> None:
    """Verify Type0 CIDFont /DescendantFonts -> /FontDescriptor metadata resolves weight & italic and uses xref_cache."""
    d = pymupdf.open()
    d.new_page()
    fd_xref = d.get_new_xref()
    d.update_object(
        fd_xref,
        "<< /Type /FontDescriptor /FontName /ABCDEF+CustomDisplay /FontWeight 700 /StemV 128 /ItalicAngle -11 /Flags 262210 >>",
    )
    cid_xref = d.get_new_xref()
    d.update_object(
        cid_xref,
        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /ABCDEF+CustomDisplay /FontDescriptor {fd_xref} 0 R >>",
    )
    type0_xref = d.get_new_xref()
    d.update_object(
        type0_xref,
        f"<< /Type /Font /Subtype /Type0 /BaseFont /F1 /Encoding /Identity-H /DescendantFonts [ {cid_xref} 0 R ] >>",
    )

    cache: dict[tuple[int | None, str], dict] = {}
    res = font_manager.inspect_pdf_font_xref(d, type0_xref, raw_name="F1", flags=0, xref_cache=cache)
    assert res["bold"] is True
    assert res["italic"] is True
    assert res["weight"] >= 700
    assert (res["flags"] & int(pymupdf.TEXT_FONT_SERIFED)) != 0
    assert (type0_xref, "F1") in cache

    # Cached fast path merges per-span flags without re-parsing descriptor
    res2 = font_manager.inspect_pdf_font_xref(
        d, type0_xref, raw_name="F1", flags=int(pymupdf.TEXT_FONT_MONOSPACED), xref_cache=cache
    )
    assert res2["bold"] is True
    assert (res2["flags"] & int(pymupdf.TEXT_FONT_MONOSPACED)) != 0
    d.close()
