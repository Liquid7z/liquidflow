from __future__ import annotations

import pymupdf as fitz
import numpy as np

from backend.models import EditTextOperation, SaveDocumentPayload
from backend.pdf_engine import apply_edits_and_save, extract_page_model
from backend.table_detector import detect_page_tables


def _render_rgb(doc_bytes: bytes, page_index: int = 0, dpi: int = 120) -> np.ndarray:
    doc = fitz.open(stream=doc_bytes, filetype="pdf")
    try:
        pix = doc[page_index].get_pixmap(dpi=dpi, alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        return arr.copy()
    finally:
        doc.close()


def _outside_region_mse(
    orig_bytes: bytes,
    new_bytes: bytes,
    exclude_bboxes_pt: list[list[float]],
    dpi: int = 120,
) -> float:
    """Measure RGB MSE outside edited bboxes to verify borders/unrelated layout stayed identical."""
    a = _render_rgb(orig_bytes, 0, dpi=dpi).astype(np.float32)
    b = _render_rgb(new_bytes, 0, dpi=dpi).astype(np.float32)
    assert a.shape == b.shape
    mask = np.ones((a.shape[0], a.shape[1]), dtype=bool)
    scale = dpi / 72.0
    for bb in exclude_bboxes_pt:
        x0 = max(0, int(bb[0] * scale) - 3)
        y0 = max(0, int(bb[1] * scale) - 3)
        x1 = min(a.shape[1], int(bb[2] * scale) + 3)
        y1 = min(a.shape[0], int(bb[3] * scale) + 3)
        mask[y0:y1, x0:x1] = False
    diff = (a[mask] - b[mask]) ** 2
    return float(np.mean(diff))


def _make_academic_grade_sheet() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    # University Banner & Metadata
    page.insert_text((45, 55), "NORTHWEST INSTITUTE OF TECHNOLOGY", fontsize=16, fontname="hebo", color=(0.06, 0.09, 0.16))
    page.insert_text((45, 75), "Official Academic Transcript — Fall 2025", fontsize=10.5, fontname="helv", color=(0.25, 0.3, 0.38))

    # Table grid: x = [45, 130, 385, 465, 550], y = [105, 137, 169, 201, 233, 265]
    # Row 0 (105..137) is merged banner across all 4 columns!
    xs = [45.0, 130.0, 385.0, 465.0, 550.0]
    ys = [105.0, 137.0, 169.0, 201.0, 233.0, 265.0]

    # Shaded merged header fill + alternating row fill
    page.draw_rect(fitz.Rect(xs[0], ys[0], xs[-1], ys[1]), color=None, fill=(0.12, 0.23, 0.45))
    page.draw_rect(fitz.Rect(xs[0], ys[1], xs[-1], ys[2]), color=None, fill=(0.93, 0.95, 0.98))

    # Outer border + horizontal lines
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y), color=(0.2, 0.25, 0.35), width=1.0)
    # Outer vertical edges
    page.draw_line((xs[0], ys[0]), (xs[0], ys[-1]), color=(0.2, 0.25, 0.35), width=1.0)
    page.draw_line((xs[-1], ys[0]), (xs[-1], ys[-1]), color=(0.2, 0.25, 0.35), width=1.0)
    # Internal vertical lines start below merged row 0
    for x in xs[1:-1]:
        page.draw_line((x, ys[1]), (x, ys[-1]), color=(0.2, 0.25, 0.35), width=1.0)

    # Merged header text centered
    page.insert_textbox(
        fitz.Rect(xs[0], ys[0] + 10, xs[-1], ys[1]),
        "SEMESTER GRADE REPORT — COMPUTER SCIENCE",
        fontsize=11,
        fontname="hebo",
        color=(1, 1, 1),
        align=fitz.TEXT_ALIGN_CENTER,
    )

    headers = ["Code", "Course Title", "Credits", "Grade"]
    aligns = [fitz.TEXT_ALIGN_LEFT, fitz.TEXT_ALIGN_LEFT, fitz.TEXT_ALIGN_RIGHT, fitz.TEXT_ALIGN_CENTER]
    for ci, (hdr, al) in enumerate(zip(headers, aligns)):
        page.insert_textbox(
            fitz.Rect(xs[ci] + 6, ys[1] + 9, xs[ci + 1] - 6, ys[2]),
            hdr,
            fontsize=10,
            fontname="hebo",
            color=(0.1, 0.14, 0.22),
            align=al,
        )

    rows = [
        ("CS-301", "Operating Systems", "4.0", "B"),
        ("CS-305", "Database Internals", "3.0", "A"),
        ("MA-210", "Linear Algebra", "3.0", "A-"),
    ]
    for ri, row in enumerate(rows):
        y0, y1 = ys[2 + ri], ys[3 + ri]
        for ci, val in enumerate(row):
            page.insert_textbox(
                fitz.Rect(xs[ci] + 6, y0 + 10, xs[ci + 1] - 6, y1),
                val,
                fontsize=10,
                fontname="helv",
                color=(0.08, 0.1, 0.14),
                align=aligns[ci],
            )

    out = doc.tobytes()
    doc.close()
    return out


def test_academic_grade_sheet_table_detection_and_cell_preserving_edit(tmp_path):
    pdf_bytes = _make_academic_grade_sheet()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    tables = detect_page_tables(doc[0], 0)
    assert len(tables) == 1
    tbl = tables[0]
    assert tbl.row_count == 5
    assert tbl.col_count == 4

    # Verify merged header spans all 4 columns
    merged_hdr_cells = [c for c in tbl.cells if c.row_index == 0]
    assert len(merged_hdr_cells) == 1
    assert merged_hdr_cells[0].colspan == 4

    model = extract_page_model(doc, page_index=0)
    doc.close()

    # Check grade "B" block in row 2, col 3 has center horizontal align & middle vertical align
    grade_b = next(b for b in model.text_blocks if b.text.strip() == "B")
    assert grade_b.cell_id is not None
    assert grade_b.row_index == 2
    assert grade_b.col_index == 3
    assert grade_b.align == "center"
    assert grade_b.valign == "middle"
    orig_grade_cx = (grade_b.bbox[0] + grade_b.bbox[2]) / 2.0

    # Check Credits "4.0" block in row 2, col 2 has right align
    cred_blk = next(b for b in model.text_blocks if b.text.strip() == "4.0")
    assert cred_blk.col_index == 2
    assert cred_blk.align == "right"

    # Check Course title "Operating Systems" -> replace with a much longer title to test auto-shrink & non-overlap
    os_blk = next(b for b in model.text_blocks if "Operating Systems" in b.text)
    assert os_blk.col_index == 1
    assert os_blk.cell_bbox is not None

    src_path = tmp_path / "grade_sheet.pdf"
    out_path = tmp_path / "grade_sheet_edited.pdf"
    src_path.write_bytes(pdf_bytes)

    payload = SaveDocumentPayload(
        edit_text_ops=[
            EditTextOperation(
                block_id=grade_b.id,
                page_index=0,
                is_existing=True,
                orig_bbox=grade_b.bbox,
                orig_span_bboxes=grade_b.orig_span_bboxes,
                bbox=grade_b.bbox,
                origin=grade_b.origin,
                text="A+",
                font_family=grade_b.font_family,
                orig_font_family=grade_b.font_family,
                font_size=grade_b.font_size,
                color=grade_b.color,
                bold=True,
                italic=False,
                align=grade_b.align,
                valign=grade_b.valign,
                line_height=grade_b.line_height,
                cell_bbox=grade_b.cell_bbox,
                cell_padding=grade_b.cell_padding,
            ),
            EditTextOperation(
                block_id=os_blk.id,
                page_index=0,
                is_existing=True,
                orig_bbox=os_blk.bbox,
                orig_span_bboxes=os_blk.orig_span_bboxes,
                bbox=os_blk.bbox,
                origin=os_blk.origin,
                text="Advanced Operating Systems and Distributed Kernels Architecture",
                font_family=os_blk.font_family,
                orig_font_family=os_blk.font_family,
                font_size=os_blk.font_size,
                color=os_blk.color,
                bold=os_blk.bold,
                italic=False,
                align=os_blk.align,
                valign=os_blk.valign,
                line_height=os_blk.line_height,
                cell_bbox=os_blk.cell_bbox,
                cell_padding=os_blk.cell_padding,
            ),
        ]
    )

    apply_edits_and_save(src_path, payload, out_path)
    out_bytes = out_path.read_bytes()

    # Re-open and inspect exported PDF
    doc_out = fitz.open(stream=out_bytes, filetype="pdf")
    model_out = extract_page_model(doc_out, page_index=0)
    out_tables = detect_page_tables(doc_out[0], 0)
    full_text = doc_out[0].get_text("text")
    doc_out.close()

    assert len(out_tables) == 1
    assert out_tables[0].row_count == 5
    assert "A+" in full_text
    assert "Distributed Kernels Architecture" in full_text
    assert "\nB\n" not in full_text

    # Verify edited grade "A+" remained horizontally centered in col 3 cell
    new_grade = next(b for b in model_out.text_blocks if b.text.strip() == "A+")
    new_grade_cx = (new_grade.bbox[0] + new_grade.bbox[2]) / 2.0
    assert abs(new_grade_cx - orig_grade_cx) < 4.5

    # Verify expanded long course title NEVER crossed into col 2 (x >= 385)!
    new_course_blocks = [b for b in model_out.text_blocks if "Operating" in b.text or "Distributed" in b.text]
    assert len(new_course_blocks) >= 1
    for blk in new_course_blocks:
        assert blk.bbox[0] >= os_blk.cell_bbox[0]
        assert blk.bbox[2] <= os_blk.cell_bbox[2] + 0.5
        assert blk.bbox[3] <= os_blk.cell_bbox[3] + 0.5

    # Verify table borders and rest of sheet outside edited cells stayed visually intact
    mse = _outside_region_mse(pdf_bytes, out_bytes, [grade_b.cell_bbox, os_blk.cell_bbox])
    assert mse < 5.0


def _make_complex_merged_table_pdf() -> bytes:
    """Complex grid with rowspan=2 category cell, colspan=2 header, shading & multiline text."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    xs = [50.0, 150.0, 360.0, 540.0]
    ys = [80.0, 110.0, 165.0, 220.0]

    page.draw_rect(fitz.Rect(xs[0], ys[0], xs[-1], ys[1]), color=None, fill=(0.90, 0.92, 0.97))
    # Outer borders
    page.draw_rect(fitz.Rect(xs[0], ys[0], xs[-1], ys[-1]), color=(0.15, 0.2, 0.3), width=1.0)
    # Row lines: y=110 full; y=165 starts at x=150 (because col 0 is rowspan=2 covering y=110..220!)
    page.draw_line((xs[0], ys[1]), (xs[-1], ys[1]), color=(0.15, 0.2, 0.3), width=1.0)
    page.draw_line((xs[1], ys[2]), (xs[-1], ys[2]), color=(0.15, 0.2, 0.3), width=1.0)
    # Col lines: x=150 full height; x=360 starts at y=110 (because row 0 cols 1..2 are colspan=2!)
    page.draw_line((xs[1], ys[0]), (xs[1], ys[-1]), color=(0.15, 0.2, 0.3), width=1.0)
    page.draw_line((xs[2], ys[1]), (xs[2], ys[-1]), color=(0.15, 0.2, 0.3), width=1.0)

    page.insert_textbox(fitz.Rect(xs[0] + 6, ys[0] + 8, xs[1] - 6, ys[1] - 4), "Module", fontsize=10, fontname="hebo")
    page.insert_textbox(
        fitz.Rect(xs[1] + 6, ys[0] + 8, xs[3] - 6, ys[1] - 4),
        "Detailed Verification & Status",
        fontsize=10,
        fontname="hebo",
        align=fitz.TEXT_ALIGN_CENTER,
    )
    page.insert_textbox(
        fitz.Rect(xs[0] + 6, ys[1] + 45, xs[1] - 6, ys[3] - 4),
        "Core Engine",
        fontsize=10,
        fontname="hebo",
        align=fitz.TEXT_ALIGN_CENTER,
    )
    page.insert_textbox(
        fitz.Rect(xs[1] + 6, ys[1] + 8, xs[2] - 6, ys[2] - 4),
        "Detects grid borders and\nmultiline cell paragraphs",
        fontsize=9.5,
        fontname="helv",
    )
    page.insert_textbox(fitz.Rect(xs[2] + 6, ys[1] + 20, xs[3] - 6, ys[2] - 4), "PASS", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_CENTER)
    page.insert_textbox(fitz.Rect(xs[1] + 6, ys[2] + 8, xs[2] - 6, ys[3] - 4), "Preserves cell padding", fontsize=9.5, fontname="helv")
    page.insert_textbox(fitz.Rect(xs[2] + 6, ys[2] + 20, xs[3] - 6, ys[3] - 4), "PASS", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_CENTER)

    out = doc.tobytes()
    doc.close()
    return out


def test_complex_table_rowspan_colspan_and_multiline_edit(tmp_path):
    pdf_bytes = _make_complex_merged_table_pdf()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    tables = detect_page_tables(doc[0], 0)
    assert len(tables) == 1
    tbl = tables[0]
    assert tbl.row_count == 3
    assert tbl.col_count == 3

    colspan_cell = next(c for c in tbl.cells if c.row_index == 0 and c.col_index == 1)
    assert colspan_cell.colspan == 2
    assert colspan_cell.rowspan == 1

    rowspan_cell = next(c for c in tbl.cells if c.row_index == 1 and c.col_index == 0)
    assert rowspan_cell.rowspan == 2
    assert rowspan_cell.colspan == 1

    model = extract_page_model(doc, page_index=0)
    doc.close()

    # Check multiline block inside merged table was grouped in its single cell
    multi_blk = next(b for b in model.text_blocks if "Detects grid borders" in b.text)
    assert multi_blk.row_index == 1
    assert multi_blk.col_index == 1
    assert len(multi_blk.lines) == 2

    core_blk = next(b for b in model.text_blocks if "Core Engine" in b.text)
    assert core_blk.rowspan == 2
    assert core_blk.valign == "middle"

    src_path = tmp_path / "complex.pdf"
    out_path = tmp_path / "complex_edited.pdf"
    src_path.write_bytes(pdf_bytes)

    payload = SaveDocumentPayload(
        edit_text_ops=[
            EditTextOperation(
                block_id=multi_blk.id,
                page_index=0,
                is_existing=True,
                orig_bbox=multi_blk.bbox,
                orig_span_bboxes=multi_blk.orig_span_bboxes,
                bbox=multi_blk.bbox,
                origin=multi_blk.origin,
                text="Detects spans, merged cells,\nand preserves all row borders",
                font_family=multi_blk.font_family,
                orig_font_family=multi_blk.font_family,
                font_size=multi_blk.font_size,
                color=multi_blk.color,
                bold=multi_blk.bold,
                italic=False,
                align=multi_blk.align,
                valign=multi_blk.valign,
                line_height=multi_blk.line_height,
                cell_bbox=multi_blk.cell_bbox,
                cell_padding=multi_blk.cell_padding,
            )
        ]
    )
    apply_edits_and_save(src_path, payload, out_path)
    out_bytes = out_path.read_bytes()

    doc_out = fitz.open(stream=out_bytes, filetype="pdf")
    out_tables = detect_page_tables(doc_out[0], 0)
    txt = doc_out[0].get_text("text")
    doc_out.close()

    assert len(out_tables) == 1
    assert any(c.rowspan == 2 for c in out_tables[0].cells)
    assert "preserves all row borders" in txt
    assert _outside_region_mse(pdf_bytes, out_bytes, [multi_blk.cell_bbox]) < 5.0


def test_certificate_and_invoice_preserving_layout(tmp_path):
    # --- Certificate PDF ---
    cert = fitz.open()
    p = cert.new_page(width=792, height=612)
    p.draw_rect(fitz.Rect(28, 28, 764, 584), color=(0.12, 0.23, 0.54), width=3.0)
    p.draw_rect(fitz.Rect(38, 38, 754, 574), color=(0.85, 0.47, 0.02), width=1.2)
    p.insert_textbox(fitz.Rect(80, 120, 712, 165), "CERTIFICATE OF ACHIEVEMENT", fontsize=26, fontname="tibo", color=(0.1, 0.16, 0.32), align=fitz.TEXT_ALIGN_CENTER)
    p.insert_textbox(fitz.Rect(120, 240, 672, 285), "Jordan Taylor", fontsize=24, fontname="tibo", color=(0.05, 0.05, 0.05), align=fitz.TEXT_ALIGN_CENTER)
    p.insert_textbox(fitz.Rect(140, 310, 652, 345), "For Excellence in Systems Engineering", fontsize=14, fontname="tiit", color=(0.25, 0.3, 0.38), align=fitz.TEXT_ALIGN_CENTER)
    cert_bytes = cert.tobytes()
    cert.close()

    c_doc = fitz.open(stream=cert_bytes, filetype="pdf")
    c_model = extract_page_model(c_doc, page_index=0)
    c_doc.close()

    name_blk = next(b for b in c_model.text_blocks if "Jordan Taylor" in b.text)
    assert name_blk.align == "center"
    assert name_blk.bold is True

    c_src = tmp_path / "cert.pdf"
    c_out = tmp_path / "cert_out.pdf"
    c_src.write_bytes(cert_bytes)
    apply_edits_and_save(
        c_src,
        SaveDocumentPayload(
            edit_text_ops=[
                EditTextOperation(
                    block_id=name_blk.id,
                    page_index=0,
                    is_existing=True,
                    orig_bbox=name_blk.bbox,
                    orig_span_bboxes=name_blk.orig_span_bboxes,
                    bbox=name_blk.bbox,
                    origin=name_blk.origin,
                    text="Dr. Elena Rostova",
                    font_family=name_blk.font_family,
                    orig_font_family=name_blk.font_family,
                    font_size=name_blk.font_size,
                    color=name_blk.color,
                    bold=True,
                    italic=False,
                    align="center",
                    line_height=name_blk.line_height,
                )
            ]
        ),
        c_out,
    )
    c_out_bytes = c_out.read_bytes()
    c_reopen = fitz.open(stream=c_out_bytes, filetype="pdf")
    c_remodel = extract_page_model(c_reopen, page_index=0)
    c_reopen.close()
    edited_name = next(b for b in c_remodel.text_blocks if "Elena Rostova" in b.text)
    new_cx = (edited_name.bbox[0] + edited_name.bbox[2]) / 2.0
    assert abs(new_cx - 396.0) < 8.0
    assert _outside_region_mse(cert_bytes, c_out_bytes, [[120, 235, 672, 290]]) < 3.0

    # --- Invoice PDF ---
    inv = fitz.open()
    ip = inv.new_page(width=595, height=842)
    ip.insert_text((45, 55), "INVOICE #INV-2048", fontsize=18, fontname="hebo")
    ip.insert_text((45, 80), "Acme Cloud Infrastructure Ltd.", fontsize=10, fontname="helv")
    ixs = [45.0, 325.0, 405.0, 550.0]
    iys = [130.0, 160.0, 190.0, 220.0]
    for y in iys:
        ip.draw_line((ixs[0], y), (ixs[-1], y), color=(0.2, 0.2, 0.2), width=0.8)
    for x in ixs:
        ip.draw_line((x, iys[0]), (x, iys[-1]), color=(0.2, 0.2, 0.2), width=0.8)
    ip.insert_textbox(fitz.Rect(ixs[0] + 6, iys[0] + 9, ixs[1] - 6, iys[1]), "Item Description", fontsize=10, fontname="hebo")
    ip.insert_textbox(fitz.Rect(ixs[1] + 6, iys[0] + 9, ixs[2] - 6, iys[1]), "Qty", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_RIGHT)
    ip.insert_textbox(fitz.Rect(ixs[2] + 6, iys[0] + 9, ixs[3] - 6, iys[1]), "Amount", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_RIGHT)
    ip.insert_textbox(fitz.Rect(ixs[0] + 6, iys[1] + 9, ixs[1] - 6, iys[2]), "Dedicated Compute Cluster", fontsize=10, fontname="helv")
    ip.insert_textbox(fitz.Rect(ixs[1] + 6, iys[1] + 9, ixs[2] - 6, iys[2]), "2", fontsize=10, fontname="helv", align=fitz.TEXT_ALIGN_RIGHT)
    ip.insert_textbox(fitz.Rect(ixs[2] + 6, iys[1] + 9, ixs[3] - 6, iys[2]), "$1,200.00", fontsize=10, fontname="helv", align=fitz.TEXT_ALIGN_RIGHT)
    ip.insert_textbox(fitz.Rect(ixs[0] + 6, iys[2] + 9, ixs[2] - 6, iys[3]), "TOTAL DUE", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_RIGHT)
    ip.insert_textbox(fitz.Rect(ixs[2] + 6, iys[2] + 9, ixs[3] - 6, iys[3]), "$1,200.00", fontsize=10, fontname="hebo", align=fitz.TEXT_ALIGN_RIGHT)
    inv_bytes = inv.tobytes()
    inv.close()

    i_doc = fitz.open(stream=inv_bytes, filetype="pdf")
    i_model = extract_page_model(i_doc, page_index=0)
    i_doc.close()

    amt_blk = next(b for b in i_model.text_blocks if b.text.strip() == "$1,200.00" and b.row_index == 1)
    assert amt_blk.align == "right"
    orig_right_edge = amt_blk.bbox[2]

    i_src = tmp_path / "inv.pdf"
    i_out = tmp_path / "inv_out.pdf"
    i_src.write_bytes(inv_bytes)
    apply_edits_and_save(
        i_src,
        SaveDocumentPayload(
            edit_text_ops=[
                EditTextOperation(
                    block_id=amt_blk.id,
                    page_index=0,
                    is_existing=True,
                    orig_bbox=amt_blk.bbox,
                    orig_span_bboxes=amt_blk.orig_span_bboxes,
                    bbox=amt_blk.bbox,
                    origin=amt_blk.origin,
                    text="$2,450.00",
                    font_family=amt_blk.font_family,
                    orig_font_family=amt_blk.font_family,
                    font_size=amt_blk.font_size,
                    color=amt_blk.color,
                    bold=amt_blk.bold,
                    italic=False,
                    align="right",
                    valign=amt_blk.valign,
                    line_height=amt_blk.line_height,
                    cell_bbox=amt_blk.cell_bbox,
                    cell_padding=amt_blk.cell_padding,
                )
            ]
        ),
        i_out,
    )
    i_out_bytes = i_out.read_bytes()
    i_reopen = fitz.open(stream=i_out_bytes, filetype="pdf")
    i_remodel = extract_page_model(i_reopen, page_index=0)
    i_reopen.close()
    new_amt = next(b for b in i_remodel.text_blocks if b.text.strip() == "$2,450.00")
    assert abs(new_amt.bbox[2] - orig_right_edge) < 4.0
    assert _outside_region_mse(inv_bytes, i_out_bytes, [amt_blk.cell_bbox]) < 4.0


def test_multi_column_and_word_level_mixed_fonts(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    # Mixed fonts & sizes header
    page.insert_text((45, 55), "Quarterly Architecture Review", fontsize=18, fontname="hebo", color=(0.1, 0.15, 0.35))
    page.insert_text((45, 82), "Status: Pending Approval — Revision 2", fontsize=11, fontname="helv")

    # Left column (x=45..270) and Right column (x=320..545) separated by 50pt gutter
    page.insert_text((45, 130), "Left column discusses storage engines.", fontsize=10.5, fontname="tiro")
    page.insert_text((45, 146), "Latency remained under two milliseconds.", fontsize=10.5, fontname="tiro")
    page.insert_text((320, 130), "Right column details API throughput.", fontsize=10.5, fontname="cour")
    page.insert_text((320, 146), "Peak throughput reached 48k req/sec.", fontsize=10.5, fontname="cour")

    pdf_bytes = doc.tobytes()
    doc.close()

    m_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    model = extract_page_model(m_doc, page_index=0)
    m_doc.close()

    # Verify left column never merges with right column across the gutter
    left_blocks = [b for b in model.text_blocks if "Left column" in b.text]
    right_blocks = [b for b in model.text_blocks if "Right column" in b.text]
    assert len(left_blocks) == 1
    assert len(right_blocks) == 1
    assert "Right column" not in left_blocks[0].text
    assert left_blocks[0].bbox[2] < 285
    assert right_blocks[0].bbox[0] > 310

    # Verify word-level extraction on "Status: Pending Approval — Revision 2"
    status_blk = next(b for b in model.text_blocks if "Status:" in b.text)
    words = status_blk.lines[0].words
    pending_word = next(w for w in words if w.text == "Pending")

    src = tmp_path / "multicol.pdf"
    out = tmp_path / "multicol_edited.pdf"
    src.write_bytes(pdf_bytes)

    # Replace ONLY the word "Pending" -> "Verified" and left column text
    apply_edits_and_save(
        src,
        SaveDocumentPayload(
            edit_text_ops=[
                EditTextOperation(
                    block_id=f"{status_blk.id}_w",
                    page_index=0,
                    is_existing=True,
                    orig_bbox=pending_word.bbox,
                    orig_span_bboxes=[pending_word.bbox],
                    bbox=pending_word.bbox,
                    origin=[pending_word.bbox[0], status_blk.lines[0].origin[1]],
                    text="Verified",
                    font_family=pending_word.font_family or status_blk.font_family,
                    orig_font_family=pending_word.font_family or status_blk.font_family,
                    font_size=pending_word.font_size,
                    color=pending_word.color,
                    bold=pending_word.bold,
                    italic=pending_word.italic,
                    align="left",
                    line_height=1.2,
                ),
                EditTextOperation(
                    block_id=left_blocks[0].id,
                    page_index=0,
                    is_existing=True,
                    orig_bbox=left_blocks[0].bbox,
                    orig_span_bboxes=left_blocks[0].orig_span_bboxes,
                    bbox=left_blocks[0].bbox,
                    origin=left_blocks[0].origin,
                    text="Left column discusses NVMe storage.\nLatency averaged 1.4 milliseconds.",
                    font_family=left_blocks[0].font_family,
                    orig_font_family=left_blocks[0].font_family,
                    font_size=left_blocks[0].font_size,
                    color=left_blocks[0].color,
                    bold=left_blocks[0].bold,
                    italic=left_blocks[0].italic,
                    align="left",
                    line_height=left_blocks[0].line_height,
                ),
            ]
        ),
        out,
    )

    out_bytes = out.read_bytes()
    d_out = fitz.open(stream=out_bytes, filetype="pdf")
    full_txt = d_out[0].get_text("text")
    d_out.close()

    assert "Verified" in full_txt
    assert "Pending" not in full_txt
    assert "Approval" in full_txt
    assert "NVMe storage" in full_txt
    assert "Peak throughput reached 48k req/sec." in full_txt
    # Rest of page & right column must remain visually identical!
    assert (
        _outside_region_mse(
            pdf_bytes,
            out_bytes,
            [
                [status_blk.bbox[0], status_blk.bbox[1] - 2, status_blk.bbox[2] + 10, status_blk.bbox[3] + 2],
                [left_blocks[0].bbox[0], left_blocks[0].bbox[1] - 2, left_blocks[0].bbox[2] + 10, left_blocks[0].bbox[3] + 4],
            ],
        )
        < 1.0
    )
