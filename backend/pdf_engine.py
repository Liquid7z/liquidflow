from __future__ import annotations

import base64
import io
import math
import re
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from .font_manager import font_manager, normalize_pdf_font_name
from .models import (
    AnnotationItemModel,
    AppendTextOperation,
    DocumentModel,
    EditTextOperation,
    FormFieldItemModel,
    ImageItemModel,
    ImageOperation,
    LinkItemModel,
    PageModel,
    PageOperation,
    SaveDocumentPayload,
    ShapeOperation,
    TableCellModel,
    TableModel,
    TextBlockModel,
    TextLineModel,
    TextSpanModel,
    TextWordModel,
)
from .ocr_engine import (
    detect_scanned_page,
    embed_searchable_ocr_layer,
    inpaint_scanned_region_on_page,
    run_windows_ocr_on_page,
)
from .table_detector import (
    DetectedCell,
    DetectedTable,
    detect_page_tables,
    find_containing_cell,
    infer_cell_alignment_and_padding,
)


def hex_to_rgb01(hex_color: str | None) -> tuple[float, float, float] | None:
    if not hex_color:
        return None
    s = hex_color.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (0.0, 0.0, 0.0)
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def int_color_to_hex(color_int: int) -> str:
    r = (color_int >> 16) & 0xFF
    g = (color_int >> 8) & 0xFF
    b = color_int & 0xFF
    return f"#{r:02x}{g:02x}{b:02x}"


# ---------------------------------------------------------------------------
# PDF Content Stream Lexer & Image Operator Rewriter
# ---------------------------------------------------------------------------

def _tokenize_pdf_stream(data: bytes) -> list[tuple[str, bytes]]:
    """
    Tokenize a PDF content stream into (kind, raw_bytes) preserving exact byte fidelity
    for strings, hex strings, dicts, arrays, names, comments, numbers, and keywords.
    """
    tokens: list[tuple[str, bytes]] = []
    n = len(data)
    i = 0

    while i < n:
        b = data[i]
        # Whitespace
        if b in b" \t\r\n\f\x00":
            j = i + 1
            while j < n and data[j] in b" \t\r\n\f\x00":
                j += 1
            tokens.append(("ws", data[i:j]))
            i = j
            continue

        # Comment
        if b == ord("%"):
            j = i + 1
            while j < n and data[j] not in b"\r\n":
                j += 1
            tokens.append(("comment", data[i:j]))
            i = j
            continue

        # Literal string (...)
        if b == ord("("):
            j = i + 1
            depth = 1
            while j < n and depth > 0:
                if data[j] == ord("\\"):
                    j += 2
                    continue
                if data[j] == ord("("):
                    depth += 1
                elif data[j] == ord(")"):
                    depth -= 1
                j += 1
            tokens.append(("str", data[i:j]))
            i = j
            continue

        # Dict <<...>> or Hex string <...>
        if b == ord("<"):
            if i + 1 < n and data[i + 1] == ord("<"):
                j = i + 2
                depth = 1
                while j < n and depth > 0:
                    if data[j : j + 2] == b"<<":
                        depth += 1
                        j += 2
                    elif data[j : j + 2] == b">>":
                        depth -= 1
                        j += 2
                    else:
                        j += 1
                tokens.append(("dict", data[i:j]))
                i = j
            else:
                j = i + 1
                while j < n and data[j] != ord(">"):
                    j += 1
                if j < n:
                    j += 1
                tokens.append(("hex", data[i:j]))
                i = j
            continue

        # Delimiters [ ] { }
        if b in b"[]{}":
            tokens.append(("delim", data[i : i + 1]))
            i += 1
            continue

        # Name /...
        if b == ord("/"):
            j = i + 1
            while j < n and data[j] not in b" \t\r\n\f\x00()<>[]{}/%":
                j += 1
            tokens.append(("name", data[i:j]))
            i = j
            continue

        # Word / Number / Operator
        j = i + 1
        while j < n and data[j] not in b" \t\r\n\f\x00()<>[]{}/%":
            j += 1
        word = data[i:j]
        if word == b"BI":
            # Inline image: BI ... ID <binary> EI
            id_pos = data.find(b"ID", j)
            if id_pos != -1:
                ei_pos = data.find(b"EI", id_pos + 2)
                if ei_pos != -1:
                    tokens.append(("inline_img", data[i : ei_pos + 2]))
                    i = ei_pos + 2
                    continue
        tokens.append(("word", word))
        i = j

    return tokens


def _mat_mul(m1: tuple[float, ...], m2: tuple[float, ...]) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _ctm_unit_bbox_topdown(ctm: tuple[float, ...], page_tm: pymupdf.Matrix) -> pymupdf.Rect:
    # PDF image XObject draws onto [0,0]..[1,1] in current user space
    pts = []
    for ux, uy in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)):
        px = ctm[0] * ux + ctm[2] * uy + ctm[4]
        py = ctm[1] * ux + ctm[3] * uy + ctm[5]
        pt = pymupdf.Point(px, py) * page_tm
        pts.append(pt)
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    return pymupdf.Rect(min(xs), min(ys), max(xs), max(ys))


def _remove_image_do_from_stream(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    res_name: str,
    target_bbox: list[float] | None,
) -> bool:
    """
    Locate and remove the exact `/res_name Do` operator (matched by CTM bbox when multiple exist)
    from the page content stream (or nested Form XObjects). Returns True if removed.
    """
    page.clean_contents()
    xrefs = page.get_contents()
    if not xrefs:
        return False

    target_bytes = ("/" + res_name.lstrip("/")).encode("latin1")
    page_tm = page.transformation_matrix

    for cxref in xrefs:
        raw = doc.xref_stream(cxref)
        if not raw or target_bytes not in raw:
            continue

        tokens = _tokenize_pdf_stream(raw)
        # Collect significant (non-ws, non-comment) token indices
        sig_indices = [idx for idx, (k, _) in enumerate(tokens) if k not in ("ws", "comment")]

        ctm_stack: list[tuple[float, float, float, float, float, float]] = [(1.0, 0.0, 0.0, 1.0, 0.0, 0.0)]
        operand_stack: list[tuple[int, str, bytes]] = []
        candidates: list[tuple[float, int, int]] = []  # (dist, name_tok_idx, do_tok_idx)

        for s_idx in sig_indices:
            kind, val = tokens[s_idx]
            if kind == "word":
                if val == b"q":
                    ctm_stack.append(ctm_stack[-1])
                    operand_stack.clear()
                elif val == b"Q":
                    if len(ctm_stack) > 1:
                        ctm_stack.pop()
                    operand_stack.clear()
                elif val == b"cm" and len(operand_stack) >= 6:
                    try:
                        nums = tuple(float(op[2]) for op in operand_stack[-6:])
                        ctm_stack[-1] = _mat_mul(nums, ctm_stack[-1])
                    except Exception:
                        pass
                    operand_stack.clear()
                elif val == b"Do" and operand_stack:
                    op_tok_idx, op_kind, op_val = operand_stack[-1]
                    if op_kind == "name" and op_val == target_bytes:
                        bbox_td = _ctm_unit_bbox_topdown(ctm_stack[-1], page_tm)
                        if target_bbox:
                            tb = pymupdf.Rect(target_bbox)
                            dist = (
                                abs(bbox_td.x0 - tb.x0)
                                + abs(bbox_td.y0 - tb.y0)
                                + abs(bbox_td.x1 - tb.x1)
                                + abs(bbox_td.y1 - tb.y1)
                            )
                        else:
                            dist = 0.0
                        candidates.append((dist, op_tok_idx, s_idx))
                    operand_stack.clear()
                else:
                    # Any other operator consumes operands
                    operand_stack.clear()
            else:
                operand_stack.append((s_idx, kind, val))

        if candidates:
            candidates.sort(key=lambda c: c[0])
            _, name_tok_idx, do_tok_idx = candidates[0]
            # Blank out `/Name` and `Do` tokens cleanly
            new_tokens = []
            for idx, tok in enumerate(tokens):
                if name_tok_idx <= idx <= do_tok_idx:
                    continue
                new_tokens.append(tok[1])
            doc.update_stream(cxref, b"".join(new_tokens))
            return True

    return False


def _extract_image_bytes_with_alpha(doc: pymupdf.Document, xref: int) -> bytes | None:
    """Extract an image XObject as clean PNG/JPEG bytes, preserving SMask alpha if present."""
    try:
        info = doc.extract_image(xref)
        if not info or not info.get("image"):
            return None
        smask = info.get("smask", 0)
        if smask and smask > 0:
            pix_rgb = pymupdf.Pixmap(doc, xref)
            if pix_rgb.colorspace and pix_rgb.colorspace.n != 3:
                pix_rgb = pymupdf.Pixmap(pymupdf.csRGB, pix_rgb)
            pix_mask = pymupdf.Pixmap(doc, smask)
            pix_rgba = pymupdf.Pixmap(pix_rgb, pix_mask)
            return pix_rgba.tobytes("png")
        ext = (info.get("ext") or "").lower()
        if ext in ("png", "jpeg", "jpg"):
            return info["image"]
        pix = pymupdf.Pixmap(doc, xref)
        if pix.colorspace and pix.colorspace.n not in (1, 3, 4):
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        return pix.tobytes("png")
    except Exception:
        try:
            pix = pymupdf.Pixmap(doc, xref)
            if pix.colorspace and pix.colorspace.n not in (1, 3, 4):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            return pix.tobytes("png")
        except Exception:
            return None


def _rotate_image_bytes(img_bytes: bytes, angle_deg: float) -> bytes:
    if abs(angle_deg % 360) < 0.01:
        return img_bytes
    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    # Negative because CSS/UI clockwise rotation corresponds to PIL counter-clockwise negative
    rotated = im.rotate(-angle_deg, expand=True, resample=Image.Resampling.BICUBIC)
    out = io.BytesIO()
    rotated.save(out, format="PNG")
    return out.getvalue()


# ---------------------------------------------------------------------------
# Document Inspection & Extraction
# ---------------------------------------------------------------------------

def _build_font_xref_lookup(page: pymupdf.Page) -> tuple[dict[str, int], dict[str, int]]:
    by_res: dict[str, int] = {}
    by_base: dict[str, int] = {}
    for f in page.get_fonts(full=True):
        xref, _, _, basefont, res_name = f[0], f[1], f[2], f[3], f[4]
        if res_name:
            by_res[res_name] = xref
        if basefont:
            by_base[basefont] = xref
            clean = re.sub(r"^[A-Z]{6}\+", "", basefont)
            by_base[clean] = xref
    return by_res, by_base


def _can_merge_lines(prev_line: dict[str, Any], cur_line: dict[str, Any], block_left: float) -> bool:
    """Decide if two consecutive single-style lines belong to the same editable paragraph or table cell."""
    prev_cell: DetectedCell | None = prev_line.get("cell")
    cur_cell: DetectedCell | None = cur_line.get("cell")

    # Never merge lines across different table cells or across a table boundary
    if prev_cell is not None or cur_cell is not None:
        if prev_cell is None or cur_cell is None or prev_cell.cell_id != cur_cell.cell_id:
            return False

    if prev_line["is_mixed"] or cur_line["is_mixed"]:
        return False
    if prev_line["font_family"] != cur_line["font_family"]:
        return False
    if abs(prev_line["font_size"] - cur_line["font_size"]) > 1.2:
        return False
    if prev_line["color"] != cur_line["color"]:
        return False
    if prev_line["bold"] != cur_line["bold"] or prev_line["italic"] != cur_line["italic"]:
        return False

    line_h = max(8.0, prev_line["bbox"][3] - prev_line["bbox"][1])
    v_gap = cur_line["bbox"][1] - prev_line["bbox"][3]
    if v_gap < -line_h * 0.35 or v_gap > line_h * 0.95:
        return False

    # Inside the same cell, lines with different alignments (e.g. centered title wrap) still merge
    if prev_cell is not None and cur_cell is not None and prev_cell.cell_id == cur_cell.cell_id:
        return True

    # Outside tables: check horizontal alignment consistency (left, center, or right)
    left_diff = abs(cur_line["bbox"][0] - block_left)
    prev_cx = (prev_line["bbox"][0] + prev_line["bbox"][2]) / 2.0
    cur_cx = (cur_line["bbox"][0] + cur_line["bbox"][2]) / 2.0
    center_diff = abs(cur_cx - prev_cx)
    right_diff = abs(cur_line["bbox"][2] - prev_line["bbox"][2])
    if min(left_diff, center_diff, right_diff) > 14.0:
        return False

    return True


def _infer_alignment(lines: list[dict[str, Any]], page_width: float) -> str:
    if len(lines) <= 1:
        if len(lines) == 1:
            bx0, _, bx1, _ = lines[0]["bbox"]
            bw = bx1 - bx0
            cx = (bx0 + bx1) / 2.0
            if bx0 >= 55.0 and bw < page_width * 0.78 and abs(cx - page_width / 2.0) <= 8.0:
                return "center"
        return "left"
    lefts = [l["bbox"][0] for l in lines]
    rights = [l["bbox"][2] for l in lines]
    centers = [(l["bbox"][0] + l["bbox"][2]) / 2.0 for l in lines]
    spread_l = max(lefts) - min(lefts)
    spread_r = max(rights) - min(rights)
    spread_c = max(centers) - min(centers)
    if spread_c <= 4.5 and spread_l > 6.0 and spread_r > 6.0:
        return "center"
    if spread_r <= 4.5 and spread_l > 6.0:
        return "right"
    return "left"


def _index_page_words(page_words: list[tuple[Any, ...]]) -> dict[int, list[tuple[Any, ...]]]:
    buckets: dict[int, list[tuple[Any, ...]]] = {}
    for w in page_words:
        b_start = int(float(w[1]) // 12)
        b_end = int(float(w[3]) // 12)
        for b in range(b_start, b_end + 1):
            buckets.setdefault(b, []).append(w)
    return buckets


def _build_line_words(
    line_id: str,
    spans: list[TextSpanModel],
    page_words: list[tuple[Any, ...]],
    line_bbox: list[float],
    word_buckets: dict[int, list[tuple[Any, ...]]] | None = None,
) -> list[TextWordModel]:
    """Build word-level models for a line using MuPDF's native word rects matched to spans."""
    lx0, ly0, lx1, ly1 = line_bbox
    if word_buckets is not None:
        candidates: list[tuple[Any, ...]] = []
        seen_ids: set[int] = set()
        for b in range(int((ly0 - 1.5) // 12), int((ly1 + 1.5) // 12) + 1):
            for w in word_buckets.get(b, ()):
                wid = id(w)
                if wid not in seen_ids:
                    seen_ids.add(wid)
                    candidates.append(w)
    else:
        candidates = page_words
    matched = [
        w
        for w in candidates
        if w[2] >= lx0 - 1.5 and w[0] <= lx1 + 1.5 and w[3] >= ly0 - 1.5 and w[1] <= ly1 + 1.5
    ]
    matched.sort(key=lambda w: w[0])

    words_out: list[TextWordModel] = []
    if matched:
        for w_idx, w in enumerate(matched):
            wx0, wy0, wx1, wy1, wtxt = round(float(w[0]), 2), round(float(w[1]), 2), round(float(w[2]), 2), round(float(w[3]), 2), str(w[4]).replace("\u00a0", " ")
            cx = (wx0 + wx1) / 2.0
            owner = next(
                (sp for sp in spans if sp.bbox[0] - 2 <= cx <= sp.bbox[2] + 2 and sp.text.strip()),
                spans[0],
            )
            words_out.append(
                TextWordModel(
                    id=f"{line_id}_w{w_idx}",
                    text=wtxt,
                    bbox=[wx0, wy0, wx1, wy1],
                    origin=[wx0, owner.origin[1]],
                    font_name=owner.font_name,
                    font_family=owner.font_family,
                    font_xref=owner.font_xref,
                    font_size=owner.font_size,
                    color=owner.color,
                    bold=owner.bold,
                    italic=owner.italic,
                )
            )
        return words_out

    # Fallback proportional split if get_text('words') didn't match
    w_counter = 0
    for sp in spans:
        if not sp.text.strip():
            continue
        sp_len = max(1, len(sp.text))
        sp_w = sp.bbox[2] - sp.bbox[0]
        for m in re.finditer(r"\S+", sp.text):
            wx0 = round(sp.bbox[0] + sp_w * (m.start() / sp_len), 2)
            wx1 = round(sp.bbox[0] + sp_w * (m.end() / sp_len), 2)
            words_out.append(
                TextWordModel(
                    id=f"{line_id}_w{w_counter}",
                    text=m.group(0),
                    bbox=[wx0, sp.bbox[1], wx1, sp.bbox[3]],
                    origin=[wx0, sp.origin[1]],
                    font_name=sp.font_name,
                    font_family=sp.font_family,
                    font_xref=sp.font_xref,
                    font_size=sp.font_size,
                    color=sp.color,
                    bold=sp.bold,
                    italic=sp.italic,
                )
            )
            w_counter += 1
    return words_out


def extract_page_model(
    doc: pymupdf.Document,
    page_index: int,
    ocr_blocks_override: list[TextBlockModel] | None = None,
    xref_style_cache: dict[tuple[int | None, str], dict[str, Any]] | None = None,
) -> PageModel:
    page = doc[page_index]
    by_res, by_base = _build_font_xref_lookup(page)
    is_scanned, scan_reason, has_ocr_layer = detect_scanned_page(page)
    detected_tables: list[DetectedTable] = detect_page_tables(page, page_index)
    table_models = [
        TableModel(
            table_id=t.table_id,
            page_index=t.page_index,
            bbox=t.bbox,
            row_count=t.row_count,
            col_count=t.col_count,
            row_heights=t.row_heights,
            col_widths=t.col_widths,
            cells=[
                TableCellModel(
                    cell_id=c.cell_id,
                    table_id=c.table_id,
                    row_index=c.row_index,
                    col_index=c.col_index,
                    rowspan=c.rowspan,
                    colspan=c.colspan,
                    bbox=c.bbox,
                    fill_color=c.fill_color,
                    borders=c.borders,
                )
                for c in t.cells
            ],
        )
        for t in detected_tables
    ]

    text_blocks: list[TextBlockModel] = []
    if ocr_blocks_override is not None:
        text_blocks = ocr_blocks_override
    else:
        raw_dict = page.get_text("dict")
        page_words = page.get_text("words")
        word_buckets = _index_page_words(page_words)
        extracted_lines: list[dict[str, Any]] = []
        style_cache = xref_style_cache if xref_style_cache is not None else {}

        # Pre-pass: detect PDF double-strike faux-bold (same text drawn twice <= 1pt apart)
        flat_spans: list[dict[str, Any]] = []
        for blk in raw_dict.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                for sp in line.get("spans", []):
                    if sp.get("text", "").strip():
                        flat_spans.append(sp)
        faux_bold_ids: set[int] = set()
        suppressed_dup_ids: set[int] = set()
        for idx_a in range(len(flat_spans)):
            sa = flat_spans[idx_a]
            if id(sa) in suppressed_dup_ids:
                continue
            ta = sa["text"].strip()
            for idx_b in range(idx_a + 1, min(len(flat_spans), idx_a + 12)):
                sb = flat_spans[idx_b]
                if id(sb) in suppressed_dup_ids:
                    continue
                if (
                    sb["text"].strip() == ta
                    and abs(sb["bbox"][0] - sa["bbox"][0]) <= 1.0
                    and abs(sb["origin"][1] - sa["origin"][1]) <= 1.0
                    and abs(float(sb.get("size", 12)) - float(sa.get("size", 12))) <= 0.5
                ):
                    faux_bold_ids.add(id(sa))
                    suppressed_dup_ids.add(id(sb))

        for b_idx, blk in enumerate(raw_dict.get("blocks", [])):
            if blk.get("type") != 0:
                continue
            for l_idx, line in enumerate(blk.get("lines", [])):
                raw_spans = [
                    s
                    for s in line.get("spans", [])
                    if s.get("text", "") != "" and id(s) not in suppressed_dup_ids
                ]
                if not raw_spans:
                    continue
                visible_spans = [s for s in raw_spans if "glyphless" not in (s.get("font") or "").lower()]
                if not visible_spans:
                    continue

                # Split line at horizontal gaps OR across different table cell boundaries
                segments: list[list[dict]] = [[visible_spans[0]]]
                for sp in visible_spans[1:]:
                    prev_sp = segments[-1][-1]
                    gap = sp["bbox"][0] - prev_sp["bbox"][2]
                    fs = max(6.0, float(prev_sp.get("size", 12.0)))
                    c_prev = find_containing_cell(detected_tables, prev_sp["bbox"])
                    c_cur = find_containing_cell(detected_tables, sp["bbox"])
                    diff_cell = (c_prev is not None or c_cur is not None) and (
                        c_prev is None or c_cur is None or c_prev.cell_id != c_cur.cell_id
                    )
                    if gap > fs * 1.8 or diff_cell:
                        segments.append([sp])
                    else:
                        segments[-1].append(sp)

                for seg in segments:
                    non_ws = [s for s in seg if s.get("text", "").strip()]
                    if not non_ws:
                        continue

                    span_models: list[TextSpanModel] = []
                    styles = set()
                    for s_i, sp in enumerate(seg):
                        raw_font = sp.get("font") or "Helvetica"
                        flags = int(sp.get("flags", 0)) | int(sp.get("char_flags", 0))
                        clean_raw = re.sub(r"^[A-Z]{6}\+", "", raw_font)
                        xref = by_base.get(raw_font) or by_base.get(clean_raw) or by_res.get(raw_font)
                        style_info = font_manager.inspect_pdf_font_xref(
                            doc, xref, raw_name=raw_font, flags=flags, xref_cache=style_cache
                        )
                        fam = style_info["family"]
                        is_bold = bool(style_info["bold"]) or (id(sp) in faux_bold_ids)
                        is_italic = bool(style_info["italic"])
                        eff_flags = int(style_info["flags"]) | (int(pymupdf.TEXT_FONT_BOLD) if is_bold else 0)
                        fs = round(float(sp.get("size", 12.0)), 2)
                        col = int_color_to_hex(int(sp.get("color", 0)))
                        if sp.get("text", "").strip():
                            styles.add((fam, round(fs, 1), col, is_bold, is_italic))
                        span_models.append(
                            TextSpanModel(
                                id=f"sp_p{page_index}_{b_idx}_{l_idx}_{s_i}",
                                text=sp["text"].replace("\u00a0", " "),
                                bbox=[round(float(v), 2) for v in sp["bbox"]],
                                origin=[round(float(v), 2) for v in sp["origin"]],
                                font_name=raw_font,
                                font_family=fam,
                                font_xref=xref,
                                font_size=fs,
                                color=col,
                                bold=is_bold,
                                italic=is_italic,
                                flags=eff_flags,
                            )
                        )

                    if len(styles) > 1:
                        run_groups: list[list[TextSpanModel]] = [[span_models[0]]]
                        for sm in span_models[1:]:
                            p = run_groups[-1][-1]
                            same = (
                                p.font_family == sm.font_family
                                and abs(p.font_size - sm.font_size) <= 0.4
                                and p.color == sm.color
                                and p.bold == sm.bold
                                and p.italic == sm.italic
                            )
                            if same or not sm.text.strip():
                                run_groups[-1].append(sm)
                            else:
                                run_groups.append([sm])

                        for rg in run_groups:
                            txt = "".join(x.text for x in rg)
                            if not txt.strip():
                                continue
                            first = next((x for x in rg if x.text.strip()), rg[0])
                            lb = [
                                min(x.bbox[0] for x in rg),
                                min(x.bbox[1] for x in rg),
                                max(x.bbox[2] for x in rg),
                                max(x.bbox[3] for x in rg),
                            ]
                            extracted_lines.append(
                                {
                                    "text": txt,
                                    "bbox": lb,
                                    "origin": first.origin,
                                    "font_name": first.font_name,
                                    "font_family": first.font_family,
                                    "font_xref": first.font_xref,
                                    "font_size": first.font_size,
                                    "color": first.color,
                                    "bold": first.bold,
                                    "italic": first.italic,
                                    "is_mixed": True,
                                    "spans": rg,
                                    "cell": find_containing_cell(detected_tables, lb),
                                }
                            )
                    else:
                        txt = "".join(x.text for x in span_models)
                        first = next((x for x in span_models if x.text.strip()), span_models[0])
                        lb = [
                            min(x.bbox[0] for x in span_models),
                            min(x.bbox[1] for x in span_models),
                            max(x.bbox[2] for x in span_models),
                            max(x.bbox[3] for x in span_models),
                        ]
                        extracted_lines.append(
                            {
                                "text": txt,
                                "bbox": lb,
                                "origin": first.origin,
                                "font_name": first.font_name,
                                "font_family": first.font_family,
                                "font_xref": first.font_xref,
                                "font_size": first.font_size,
                                "color": first.color,
                                "bold": first.bold,
                                "italic": first.italic,
                                "is_mixed": False,
                                "spans": span_models,
                                "cell": find_containing_cell(detected_tables, lb),
                            }
                        )

        # Group compatible consecutive lines into paragraph or cell blocks
        groups: list[list[dict[str, Any]]] = []
        for ln in extracted_lines:
            if not groups:
                groups.append([ln])
                continue
            last_grp = groups[-1]
            if _can_merge_lines(last_grp[-1], ln, last_grp[0]["bbox"][0]):
                last_grp.append(ln)
            else:
                groups.append([ln])

        for g_idx, grp in enumerate(groups):
            first = grp[0]
            dom = max(grp, key=lambda l: len(l["text"].strip()))
            bx0 = round(min(l["bbox"][0] for l in grp), 2)
            by0 = round(min(l["bbox"][1] for l in grp), 2)
            bx1 = round(max(l["bbox"][2] for l in grp), 2)
            by1 = round(max(l["bbox"][3] for l in grp), 2)
            cell: DetectedCell | None = first.get("cell")

            if cell is not None:
                align, valign, cell_padding = infer_cell_alignment_and_padding(
                    [bx0, by0, bx1, by1],
                    cell.bbox,
                    [l["bbox"] for l in grp],
                )
            else:
                align = _infer_alignment(grp, page.rect.width)
                valign = "top"
                cell_padding = [2.5, 4.0, 2.5, 4.0]

            if len(grp) > 1:
                deltas = [
                    grp[k + 1]["origin"][1] - grp[k]["origin"][1]
                    for k in range(len(grp) - 1)
                    if grp[k + 1]["origin"][1] > grp[k]["origin"][1]
                ]
                avg_delta = sum(deltas) / len(deltas) if deltas else first["font_size"] * 1.2
                line_height = round(max(1.0, min(2.5, avg_delta / max(1.0, first["font_size"]))), 2)
            else:
                line_height = 1.2

            orig_span_bboxes = [sp.bbox for l in grp for sp in l["spans"] if sp.text.strip()]
            line_models = []
            for li, l in enumerate(grp):
                lid = f"txt_p{page_index}_{g_idx}_l{li}"
                line_models.append(
                    TextLineModel(
                        id=lid,
                        text=l["text"],
                        bbox=l["bbox"],
                        origin=l["origin"],
                        font_family=l["font_family"],
                        font_size=l["font_size"],
                        color=l["color"],
                        bold=l["bold"],
                        italic=l["italic"],
                        spans=l["spans"],
                        words=_build_line_words(lid, l["spans"], page_words, l["bbox"], word_buckets=word_buckets),
                    )
                )

            text_blocks.append(
                TextBlockModel(
                    id=f"txt_p{page_index}_{g_idx}",
                    page_index=page_index,
                    text="\n".join(l["text"] for l in grp),
                    bbox=[bx0, by0, bx1, by1],
                    origin=first["origin"],
                    font_name=dom["font_name"],
                    font_family=dom["font_family"],
                    font_xref=dom["font_xref"],
                    font_size=dom["font_size"],
                    color=dom["color"],
                    bold=dom["bold"],
                    italic=dom["italic"],
                    align=align,
                    valign=valign,
                    line_height=line_height,
                    is_ocr=False,
                    is_mixed_style=any(l["is_mixed"] for l in grp),
                    table_id=cell.table_id if cell else None,
                    cell_id=cell.cell_id if cell else None,
                    cell_bbox=cell.bbox if cell else None,
                    row_index=cell.row_index if cell else None,
                    col_index=cell.col_index if cell else None,
                    rowspan=cell.rowspan if cell else 1,
                    colspan=cell.colspan if cell else 1,
                    cell_padding=cell_padding,
                    orig_span_bboxes=orig_span_bboxes,
                    lines=line_models,
                )
            )

    # Extract existing images
    images_by_xref: dict[int, tuple[str, bool]] = {}
    for im_tup in page.get_images(full=True):
        # (xref, smask, width, height, bpc, colorspace, alt, name, filter)
        ixref, smask, res_name = im_tup[0], im_tup[1], im_tup[7]
        images_by_xref[ixref] = (res_name or f"Im{ixref}", bool(smask))

    images: list[ImageItemModel] = []
    for i_idx, info in enumerate(page.get_image_info(xrefs=True)):
        xref = int(info.get("xref", 0))
        if xref <= 0:
            continue
        bx = info.get("bbox")
        if not bx:
            continue
        rect = pymupdf.Rect(bx)
        if rect.width < 2 or rect.height < 2:
            continue
        # Skip 1x1 dummy images left by other tools
        if int(info.get("width", 0)) <= 1 and int(info.get("height", 0)) <= 1:
            continue
        res_name, has_mask = images_by_xref.get(xref, (f"Im{xref}", bool(info.get("has-mask"))))
        images.append(
            ImageItemModel(
                id=f"img_p{page_index}_{i_idx}_x{xref}",
                page_index=page_index,
                xref=xref,
                name=res_name,
                bbox=[round(float(v), 2) for v in rect],
                width=int(info.get("width", 0)),
                height=int(info.get("height", 0)),
                rotation=0.0,
                has_mask=has_mask,
                colorspace=str(info.get("cs-name") or "RGB"),
            )
        )

    # Extract links
    links: list[LinkItemModel] = []
    for l_idx, lk in enumerate(page.get_links()):
        fr = lk.get("from")
        if not fr:
            continue
        kind = "uri" if lk.get("uri") else "goto"
        links.append(
            LinkItemModel(
                id=f"lnk_p{page_index}_{l_idx}",
                page_index=page_index,
                bbox=[round(float(v), 2) for v in fr],
                kind=kind,
                uri=lk.get("uri"),
                target_page=(int(lk["page"]) + 1) if "page" in lk and lk["page"] >= 0 else None,
            )
        )

    # Extract annotations
    annotations: list[AnnotationItemModel] = []
    annot_map = {
        pymupdf.PDF_ANNOT_HIGHLIGHT: "highlight",
        pymupdf.PDF_ANNOT_UNDERLINE: "underline",
        pymupdf.PDF_ANNOT_STRIKE_OUT: "strikeout",
        pymupdf.PDF_ANNOT_TEXT: "comment",
        pymupdf.PDF_ANNOT_INK: "ink",
    }
    for a_idx, annot in enumerate(page.annots() or []):
        atype = annot.type[0]
        if atype not in annot_map:
            continue
        col_rgb = (annot.colors or {}).get("stroke") or (annot.colors or {}).get("fill") or (1.0, 0.84, 0.0)
        col_hex = "#{:02x}{:02x}{:02x}".format(
            int(col_rgb[0] * 255), int(col_rgb[1] * 255), int(col_rgb[2] * 255)
        )
        annotations.append(
            AnnotationItemModel(
                id=f"ann_p{page_index}_{a_idx}",
                page_index=page_index,
                kind=annot_map[atype],
                bbox=[round(float(v), 2) for v in annot.rect],
                color=col_hex,
                contents=annot.info.get("content", "") or "",
            )
        )

    # Extract form fields
    form_fields: list[FormFieldItemModel] = []
    widget_map = {
        pymupdf.PDF_WIDGET_TYPE_TEXT: "text",
        pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
        pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "radio",
        pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "dropdown",
        pymupdf.PDF_WIDGET_TYPE_LISTBOX: "dropdown",
        pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "signature",
    }
    for w_idx, w in enumerate(page.widgets() or []):
        kind = widget_map.get(w.field_type, "text")
        if kind == "text" and (w.field_flags & pymupdf.PDF_TX_FIELD_IS_MULTILINE):
            kind = "textarea"
        val = str(w.field_value or "")
        checked = kind in ("checkbox", "radio") and val.lower() not in ("", "off", "no", "false")
        opts = [str(c[0] if isinstance(c, (list, tuple)) else c) for c in (w.choice_values or [])]
        form_fields.append(
            FormFieldItemModel(
                id=f"ff_p{page_index}_{w_idx}",
                page_index=page_index,
                field_name=w.field_name or f"field_{w_idx}",
                kind=kind,
                bbox=[round(float(v), 2) for v in w.rect],
                value=val,
                checked=checked,
                options=opts,
                font_size=float(w.text_fontsize or 11.0),
            )
        )

    return PageModel(
        page_index=page_index,
        page_number=page_index + 1,
        width=round(float(page.rect.width), 2),
        height=round(float(page.rect.height), 2),
        rotation=int(page.rotation),
        is_scanned=is_scanned,
        scan_reason=scan_reason,
        has_ocr_layer=has_ocr_layer,
        tables=table_models,
        text_blocks=text_blocks,
        images=images,
        links=links,
        annotations=annotations,
        form_fields=form_fields,
    )


def inspect_document(doc: pymupdf.Document, doc_id: str, filename: str) -> DocumentModel:
    style_cache: dict[tuple[int | None, str], dict[str, Any]] = {}
    pages = [extract_page_model(doc, i, xref_style_cache=style_cache) for i in range(len(doc))]
    scanned_pages = [p.page_number for p in pages if p.is_scanned]
    return DocumentModel(
        doc_id=doc_id,
        filename=filename,
        page_count=len(doc),
        is_scanned_doc=len(scanned_pages) > 0,
        scanned_pages=scanned_pages,
        document_fonts=font_manager.extract_document_fonts(doc, xref_cache=style_cache),
        builtin_fonts=font_manager.list_builtin_fonts(),
        system_fonts=font_manager.list_system_families(),
        pages=pages,
    )


# ---------------------------------------------------------------------------
# Direct PDF Content-Stream Modification & Save Pipeline
# ---------------------------------------------------------------------------

def _wrap_text_lines(
    text: str,
    fobj: pymupdf.Font,
    font_size: float,
    max_width: float,
) -> list[str]:
    """Word-wrap paragraphs cleanly using actual font glyph advance widths."""
    lines_out: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            lines_out.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            candidate = f"{cur} {w}".strip() if cur else w
            if fobj.text_length(candidate, fontsize=font_size) <= max_width + 0.5:
                cur = candidate
            else:
                if cur:
                    lines_out.append(cur)
                # If a single long token still exceeds max_width, keep it on its own line
                cur = w
        if cur or not lines_out:
            lines_out.append(cur)
    return lines_out


def _draw_styled_text(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    text: str,
    bbox: list[float],
    origin: list[float] | None,
    font_family: str,
    font_size: float,
    color_hex: str,
    bold: bool,
    italic: bool,
    align: str,
    line_height: float,
    font_xref: int | None = None,
    use_original_font: bool = True,
    valign: str = "top",
    cell_bbox: list[float] | None = None,
    cell_padding: list[float] | None = None,
    xref_cache: dict[tuple[int | None, str], dict[str, Any]] | None = None,
) -> None:
    if not text:
        return

    fkey, fobj, resolved_bold, _ = font_manager.resolve_pymupdf_font(
        doc=doc,
        font_family=font_family,
        bold=bold,
        italic=italic,
        text=text,
        font_xref=font_xref,
        use_original_font=use_original_font,
        xref_cache=xref_cache,
    )
    if fobj.buffer:
        page.insert_font(fontname=fkey, fontbuffer=fobj.buffer)
    else:
        page.insert_font(fontname=fkey)

    # Apply subtle fill+stroke synthetic bold (2 Tr) whenever Bold was requested/detected
    # but the resolved font file itself does not have a true bold weight face.
    stroke_kw: dict[str, Any] = (
        {"render_mode": 2, "border_width": 0.032} if (bold and not resolved_bold) else {}
    )

    rgb = hex_to_rgb01(color_hex) or (0.0, 0.0, 0.0)
    align_map = {
        "left": pymupdf.TEXT_ALIGN_LEFT,
        "center": pymupdf.TEXT_ALIGN_CENTER,
        "right": pymupdf.TEXT_ALIGN_RIGHT,
        "justify": pymupdf.TEXT_ALIGN_JUSTIFY,
    }
    pymupdf_align = align_map.get(align, pymupdf.TEXT_ALIGN_LEFT)

    # Table-cell-aware placement: preserve borders, padding, horizontal & vertical alignment,
    # and auto-fit text inside the cell so replacement text never overlaps adjacent cells.
    if cell_bbox and len(cell_bbox) == 4:
        cx0, cy0, cx1, cy1 = cell_bbox
        pad_t, pad_r, pad_b, pad_l = cell_padding if (cell_padding and len(cell_padding) == 4) else [2.5, 4.0, 2.5, 4.0]
        ix0 = cx0 + max(2.0, pad_l)
        ix1 = cx1 - max(2.0, pad_r)
        iy0 = cy0 + max(1.5, pad_t)
        iy1 = cy1 - max(1.5, pad_b)
        inner_w = max(8.0, ix1 - ix0)
        inner_h = max(6.0, iy1 - iy0)

        eff_fs = font_size
        min_fs = max(5.5, font_size * 0.58)
        wrapped = _wrap_text_lines(text, fobj, eff_fs, inner_w)
        max_lw = max((fobj.text_length(ln, fontsize=eff_fs) for ln in wrapped), default=0.0)
        total_h = len(wrapped) * eff_fs * line_height

        # Shrink gracefully if text still exceeds inner cell width or height
        while (max_lw > inner_w + 0.8 or total_h > inner_h + 1.5) and eff_fs > min_fs:
            eff_fs = round(max(min_fs, eff_fs - 0.5), 2)
            wrapped = _wrap_text_lines(text, fobj, eff_fs, inner_w)
            max_lw = max((fobj.text_length(ln, fontsize=eff_fs) for ln in wrapped), default=0.0)
            total_h = len(wrapped) * eff_fs * line_height

        step_y = eff_fs * line_height
        ascent = eff_fs * 0.82
        block_visual_h = max(eff_fs, (len(wrapped) - 1) * step_y + eff_fs)

        if valign == "middle":
            start_y_top = cy0 + max(1.5, ((cy1 - cy0) - block_visual_h) / 2.0)
        elif valign == "bottom":
            start_y_top = max(iy0, iy1 - block_visual_h)
        else:
            start_y_top = iy0

        # For single-line text kept at original size inside a cell, preserve exact PDF baseline
        if (
            len(wrapped) == 1
            and abs(eff_fs - font_size) < 0.1
            and origin
            and len(origin) == 2
            and cy0 + eff_fs * 0.45 <= origin[1] <= cy1 - 1.0
        ):
            first_baseline = origin[1]
        else:
            first_baseline = start_y_top + ascent

        for li, ln in enumerate(wrapped):
            if not ln:
                continue
            by = first_baseline + li * step_y
            if by > cy1 - 1.0:
                break
            lw = fobj.text_length(ln, fontsize=eff_fs)
            if align == "center":
                lx = ix0 + max(0.0, (inner_w - lw) / 2.0)
            elif align == "right":
                lx = max(ix0, ix1 - lw)
            else:
                lx = ix0
            page.insert_text(
                (lx, by),
                ln,
                fontname=fkey,
                fontsize=eff_fs,
                color=rgb,
                **stroke_kw,
            )
        return

    x0, y0, x1, y1 = bbox
    width = max(12.0, x1 - x0)
    height = max(font_size * 1.6, y1 - y0)

    # Single-line fast path outside tables: preserve exact baseline, pen start, and alignment
    if "\n" not in text and origin and len(origin) == 2:
        line_w = fobj.text_length(text, fontsize=font_size)
        if align == "left" and (line_w <= width * 1.25 or len(text) < 90):
            baseline_y = origin[1]
            if baseline_y < y0 or baseline_y > y1 + font_size:
                baseline_y = y0 + font_size * 0.85
            pen_x = origin[0] if abs(x0 - origin[0]) <= 2.5 else x0
            page.insert_text((pen_x, baseline_y), text, fontname=fkey, fontsize=font_size, color=rgb, **stroke_kw)
            return
        if align == "center":
            cx = (x0 + x1) / 2.0
            baseline_y = origin[1] if (y0 <= origin[1] <= y1 + font_size) else (y0 + font_size * 0.85)
            page.insert_text((cx - line_w / 2.0, baseline_y), text, fontname=fkey, fontsize=font_size, color=rgb, **stroke_kw)
            return
        if align == "right":
            baseline_y = origin[1] if (y0 <= origin[1] <= y1 + font_size) else (y0 + font_size * 0.85)
            page.insert_text((x1 - line_w, baseline_y), text, fontname=fkey, fontsize=font_size, color=rgb, **stroke_kw)
            return

    # Multi-line or aligned textbox: auto-expand downward if text overflows target box
    target_rect = pymupdf.Rect(x0, y0, x0 + width, max(y1, y0 + height))
    rc = page.insert_textbox(
        target_rect,
        text,
        fontname=fkey,
        fontsize=font_size,
        color=rgb,
        align=pymupdf_align,
        lineheight=line_height,
        **stroke_kw,
    )
    if rc < 0:
        for mult in (1.5, 2.2, 3.5, 6.0):
            expanded = pymupdf.Rect(x0, y0, x0 + max(width, 40.0), y0 + max(height * mult, font_size * 4 * mult))
            rc2 = page.insert_textbox(
                expanded,
                text,
                fontname=fkey,
                fontsize=font_size,
                color=rgb,
                align=pymupdf_align,
                lineheight=line_height,
                **stroke_kw,
            )
            if rc2 >= 0:
                break


def apply_edits_and_save(
    source_path: Path,
    payload: SaveDocumentPayload,
    output_path: Path,
    ocr_cache: dict[int, list[TextBlockModel]] | None = None,
) -> Path:
    doc = pymupdf.open(str(source_path))
    try:
        # 1. Embed OCR text layer on pages that ran OCR (if not already edited away)
        if ocr_cache:
            for p_idx, ocr_blks in ocr_cache.items():
                if 0 <= p_idx < len(doc):
                    edited_ids = {op.block_id for op in payload.edit_text_ops if op.page_index == p_idx}
                    unmodified = [b for b in ocr_blks if b.id not in edited_ids]
                    if unmodified:
                        embed_searchable_ocr_layer(doc[p_idx], unmodified)

        # 2. True Content-Stream Deletion/Replacement of Existing Text
        save_style_cache: dict[tuple[int | None, str], dict[str, Any]] = {}
        edit_by_page: dict[int, list[EditTextOperation]] = {}
        for op in payload.edit_text_ops:
            edit_by_page.setdefault(op.page_index, []).append(op)

        for p_idx, ops in edit_by_page.items():
            if not (0 <= p_idx < len(doc)):
                continue
            page = doc[p_idx]
            has_vector_redactions = False

            for op in ops:
                span_rects = op.orig_span_bboxes if op.orig_span_bboxes else [op.bbox]
                if op.is_ocr:
                    for sb in span_rects:
                        inpaint_scanned_region_on_page(page, pymupdf.Rect(sb))
                else:
                    for sb in span_rects:
                        r = pymupdf.Rect(sb)
                        if r.is_empty or r.width < 0.5 or r.height < 0.5:
                            continue
                        dy = min(0.6, r.height * 0.08)
                        tight = pymupdf.Rect(r.x0, r.y0 + dy, r.x1, r.y1 - dy)
                        if tight.height < 0.5:
                            tight = r
                        # fill=None ensures NO white rectangle is drawn — only PDF text operators are stripped!
                        page.add_redact_annot(tight, fill=None)
                        has_vector_redactions = True

            if has_vector_redactions:
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )

            # Insert updated text for non-deleted blocks
            for op in ops:
                if op.action == "delete" or not op.text.strip():
                    continue
                _draw_styled_text(
                    doc=doc,
                    page=page,
                    text=op.text,
                    bbox=op.bbox,
                    origin=op.origin,
                    font_family=op.font_family,
                    font_size=op.font_size,
                    color_hex=op.color,
                    bold=op.bold,
                    italic=op.italic,
                    align=op.align,
                    line_height=op.line_height,
                    font_xref=op.font_xref,
                    use_original_font=op.use_original_font,
                    valign=op.valign,
                    cell_bbox=op.cell_bbox,
                    cell_padding=op.cell_padding,
                    xref_cache=save_style_cache,
                )

        # 3. Existing Image Operations (Delete, Replace, Move/Resize/Rotate) on source pages
        for op in payload.image_ops:
            if op.action == "add":
                continue
            p_idx = op.page_index
            if not (0 <= p_idx < len(doc)):
                continue
            page = doc[p_idx]

            if op.action == "delete":
                removed = False
                if op.name:
                    removed = _remove_image_do_from_stream(doc, page, op.name, op.orig_bbox)
                if not removed and op.xref:
                    page.delete_image(op.xref)

            elif op.action == "replace" and op.image_data_b64:
                img_bytes = base64.b64decode(op.image_data_b64.split(",")[-1])
                if op.rotation:
                    img_bytes = _rotate_image_bytes(img_bytes, op.rotation)
                same_box = (
                    op.orig_bbox
                    and op.new_bbox
                    and all(abs(a - b) < 0.5 for a, b in zip(op.orig_bbox, op.new_bbox))
                    and abs(op.rotation % 360) < 0.1
                )
                if same_box and op.xref:
                    page.replace_image(op.xref, stream=img_bytes)
                else:
                    if op.name:
                        _remove_image_do_from_stream(doc, page, op.name, op.orig_bbox)
                    elif op.xref:
                        page.delete_image(op.xref)
                    rect = pymupdf.Rect(op.new_bbox or op.orig_bbox or [50, 50, 200, 200])
                    page.insert_image(rect, stream=img_bytes, keep_proportion=False)

            elif op.action == "transform" and op.xref and op.new_bbox:
                orig_bytes = _extract_image_bytes_with_alpha(doc, op.xref)
                if orig_bytes:
                    if op.rotation:
                        orig_bytes = _rotate_image_bytes(orig_bytes, op.rotation)
                    removed = False
                    if op.name:
                        removed = _remove_image_do_from_stream(doc, page, op.name, op.orig_bbox)
                    if not removed:
                        page.delete_image(op.xref)
                    page.insert_image(pymupdf.Rect(op.new_bbox), stream=orig_bytes, keep_proportion=False)

        # 3b. Apply Page Structural Operations (rotate, reorder, insert_blank, delete) so doc matches UI order
        for op in payload.page_ops:
            if op.action == "rotate" and 0 <= op.page_index < len(doc):
                p = doc[op.page_index]
                p.set_rotation((p.rotation + op.angle) % 360)
            elif op.action == "insert_blank":
                pos = max(0, min(len(doc), op.page_index))
                doc.new_page(pno=pos, width=op.width, height=op.height)
            elif op.action == "delete" and 0 <= op.page_index < len(doc) and len(doc) > 1:
                doc.delete_page(op.page_index)
            elif op.action == "reorder" and op.new_order:
                valid = [idx for idx in op.new_order if 0 <= idx < len(doc)]
                if valid:
                    doc.select(valid)

        # 3c. Newly Added Images / Signatures / Stamps (now indexed against final page order)
        for op in payload.image_ops:
            if op.action != "add" or not op.image_data_b64 or not op.new_bbox:
                continue
            target_pages = range(len(doc)) if op.repeat_all_pages else [op.page_index]
            img_bytes = base64.b64decode(op.image_data_b64.split(",")[-1])
            if op.rotation:
                img_bytes = _rotate_image_bytes(img_bytes, op.rotation)
            for p_idx in target_pages:
                if 0 <= p_idx < len(doc):
                    doc[p_idx].insert_image(pymupdf.Rect(op.new_bbox), stream=img_bytes, keep_proportion=False)

        # 4. Newly Added Text Boxes
        for op in payload.append_text_ops:
            if not (0 <= op.page_index < len(doc)) or not op.text.strip():
                continue
            _draw_styled_text(
                doc=doc,
                page=doc[op.page_index],
                text=op.text,
                bbox=op.bbox,
                origin=None,
                font_family=op.font_family,
                font_size=op.font_size,
                color_hex=op.color,
                bold=op.bold,
                italic=op.italic,
                align=op.align,
                line_height=op.line_height,
                font_xref=op.font_xref,
                use_original_font=False,
            )

        # 5. Shapes, Whiteout, True Erase & Blackout Redactions, and Quick Marks (Check, Cross, Circle)
        redaction_pages: set[int] = set()
        for op in payload.shape_ops:
            if op.kind in ("blackout", "erase") and 0 <= op.page_index < len(doc):
                fill_col = (0.0, 0.0, 0.0) if op.kind == "blackout" else (1.0, 1.0, 1.0)
                doc[op.page_index].add_redact_annot(pymupdf.Rect(op.bbox), fill=fill_col)
                redaction_pages.add(op.page_index)
        for p_idx in redaction_pages:
            doc[p_idx].apply_redactions(
                images=pymupdf.PDF_REDACT_IMAGE_REMOVE,
                graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
            )

        for op in payload.shape_ops:
            if not (0 <= op.page_index < len(doc)):
                continue
            if op.kind in ("blackout", "erase"):
                continue
            page = doc[op.page_index]
            shape = page.new_shape()
            stroke_rgb = hex_to_rgb01(op.stroke_color) or (0.31, 0.27, 0.90)
            fill_rgb = hex_to_rgb01(op.fill_color)
            r = pymupdf.Rect(op.bbox)

            if op.kind == "whiteout":
                shape.draw_rect(r)
                shape.finish(color=None, fill=(1.0, 1.0, 1.0), width=0)
            elif op.kind == "rectangle":
                shape.draw_rect(r)
                shape.finish(color=stroke_rgb, fill=fill_rgb, width=op.stroke_width, fill_opacity=op.opacity, stroke_opacity=op.opacity)
            elif op.kind in ("ellipse", "circle"):
                shape.draw_oval(r)
                shape.finish(color=stroke_rgb, fill=fill_rgb, width=op.stroke_width, fill_opacity=op.opacity, stroke_opacity=op.opacity)
            elif op.kind == "check":
                w = max(4.0, r.width)
                h = max(4.0, r.height)
                p1 = pymupdf.Point(r.x0 + 0.16 * w, r.y0 + 0.54 * h)
                p2 = pymupdf.Point(r.x0 + 0.40 * w, r.y0 + 0.80 * h)
                p3 = pymupdf.Point(r.x0 + 0.86 * w, r.y0 + 0.22 * h)
                shape.draw_polyline([p1, p2, p3])
                shape.finish(color=stroke_rgb, width=max(1.5, op.stroke_width), stroke_opacity=op.opacity, lineCap=1, lineJoin=1)
            elif op.kind == "cross":
                w = max(4.0, r.width)
                h = max(4.0, r.height)
                shape.draw_line(pymupdf.Point(r.x0 + 0.20 * w, r.y0 + 0.20 * h), pymupdf.Point(r.x0 + 0.80 * w, r.y0 + 0.80 * h))
                shape.draw_line(pymupdf.Point(r.x0 + 0.80 * w, r.y0 + 0.20 * h), pymupdf.Point(r.x0 + 0.20 * w, r.y0 + 0.80 * h))
                shape.finish(color=stroke_rgb, width=max(1.5, op.stroke_width), stroke_opacity=op.opacity, lineCap=1)
            elif op.kind in ("line", "arrow"):
                x1, y1, x2, y2 = op.bbox
                p1, p2 = pymupdf.Point(x1, y1), pymupdf.Point(x2, y2)
                shape.draw_line(p1, p2)
                if op.kind == "arrow":
                    angle = math.atan2(y2 - y1, x2 - x1)
                    head_len = max(8.0, op.stroke_width * 4.5)
                    a1 = angle + math.pi * 0.82
                    a2 = angle - math.pi * 0.82
                    shape.draw_line(p2, pymupdf.Point(x2 + head_len * math.cos(a1), y2 + head_len * math.sin(a1)))
                    shape.draw_line(p2, pymupdf.Point(x2 + head_len * math.cos(a2), y2 + head_len * math.sin(a2)))
                shape.finish(color=stroke_rgb, width=op.stroke_width, stroke_opacity=op.opacity)
            shape.commit()

        # 6. Annotations (Highlight, Underline, Strikeout, Comment, Freehand Ink)
        for op in payload.annotation_ops:
            if not (0 <= op.page_index < len(doc)):
                continue
            page = doc[op.page_index]
            if op.action == "delete":
                for ann in list(page.annots() or []):
                    if pymupdf.Rect(op.bbox).intersects(ann.rect):
                        page.delete_annot(ann)
                continue
            rgb = hex_to_rgb01(op.color) or (1.0, 0.84, 0.0)
            rect = pymupdf.Rect(op.bbox)
            if op.kind == "highlight":
                ann = page.add_highlight_annot(rect)
                ann.set_colors(stroke=rgb)
                ann.set_opacity(0.45)
                ann.update()
            elif op.kind == "underline":
                ann = page.add_underline_annot(rect)
                ann.set_colors(stroke=rgb)
                ann.update()
            elif op.kind == "strikeout":
                ann = page.add_strikeout_annot(rect)
                ann.set_colors(stroke=rgb)
                ann.update()
            elif op.kind == "comment":
                ann = page.add_text_annot(pymupdf.Point(rect.x0, rect.y0), op.contents or "Comment")
                ann.set_colors(stroke=rgb)
                ann.update()
            elif op.kind == "ink" and len(op.points) >= 2:
                shape = page.new_shape()
                pts = [pymupdf.Point(pt[0], pt[1]) for pt in op.points]
                shape.draw_polyline(pts)
                shape.finish(color=rgb, width=op.stroke_width, lineCap=1, lineJoin=1)
                shape.commit()

        # 7. Links
        for op in payload.link_ops:
            if not (0 <= op.page_index < len(doc)):
                continue
            page = doc[op.page_index]
            if op.action in ("delete", "edit") and op.orig_bbox:
                ob = pymupdf.Rect(op.orig_bbox)
                for lk in list(page.get_links()):
                    if ob.intersects(pymupdf.Rect(lk["from"])):
                        page.delete_link(lk)
            if op.action in ("add", "edit"):
                link_dict: dict[str, Any] = {"from": pymupdf.Rect(op.bbox)}
                if op.kind == "uri" and op.uri:
                    link_dict["kind"] = pymupdf.LINK_URI
                    link_dict["uri"] = op.uri
                    page.insert_link(link_dict)
                elif op.kind == "goto" and op.target_page:
                    link_dict["kind"] = pymupdf.LINK_GOTO
                    link_dict["page"] = max(0, min(len(doc) - 1, op.target_page - 1))
                    page.insert_link(link_dict)

        # 8. Form Fields
        for op in payload.form_field_ops:
            if not (0 <= op.page_index < len(doc)):
                continue
            page = doc[op.page_index]
            if op.action in ("delete", "update"):
                for w in list(page.widgets() or []):
                    if w.field_name == op.field_name or pymupdf.Rect(op.bbox).intersects(w.rect):
                        if op.action == "delete":
                            page.delete_widget(w)
                        else:
                            if op.kind in ("checkbox", "radio"):
                                w.field_value = "Yes" if op.checked else "Off"
                            else:
                                w.field_value = op.value
                            w.update()
            if op.action == "add":
                w = pymupdf.Widget()
                w.rect = pymupdf.Rect(op.bbox)
                w.field_name = op.field_name
                w.text_fontsize = op.font_size
                w.text_color = hex_to_rgb01(op.color) or (0.0, 0.0, 0.0)
                w.border_color = (0.2, 0.45, 0.85)
                w.fill_color = (0.94, 0.97, 1.0)
                if op.kind == "checkbox":
                    w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
                    w.field_value = "Yes" if op.checked else "Off"
                elif op.kind == "dropdown":
                    w.field_type = pymupdf.PDF_WIDGET_TYPE_COMBOBOX
                    w.choice_values = op.options or ["Option 1", "Option 2"]
                    w.field_value = op.value or (w.choice_values[0] if w.choice_values else "")
                elif op.kind == "signature":
                    w.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
                else:
                    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
                    if op.kind == "textarea":
                        w.field_flags |= pymupdf.PDF_TX_FIELD_IS_MULTILINE
                    w.field_value = op.value
                page.add_widget(w)

        # 9. Watermark (Optional diagonal/horizontal stamp)
        if payload.watermark and payload.watermark.text.strip():
            wm = payload.watermark
            wm_rgb = hex_to_rgb01(wm.color) or (0.3, 0.34, 0.42)
            target_pages = (
                [wm.page_index]
                if wm.scope == "current" and 0 <= wm.page_index < len(doc)
                else list(range(len(doc)))
            )
            for p_idx in target_pages:
                pg = doc[p_idx]
                cx = pg.rect.width / 2.0
                cy = pg.rect.height / 2.0
                tw = pymupdf.get_text_length(wm.text, fontname="hebo", fontsize=wm.font_size)
                origin_pt = pymupdf.Point(cx - tw / 2.0, cy + wm.font_size * 0.35)
                center_pt = pymupdf.Point(cx, cy)
                sh = pg.new_shape()
                sh.insert_text(
                    origin_pt,
                    wm.text,
                    fontsize=wm.font_size,
                    fontname="hebo",
                    color=wm_rgb,
                    fill_opacity=max(0.05, min(1.0, wm.opacity)),
                    morph=(center_pt, pymupdf.Matrix(wm.rotation)),
                )
                sh.commit(overlay=True)

        # 10. Optional Flatten (bake form widgets & annotations permanently)
        if payload.flatten:
            doc.bake(annots=True, widgets=True)

        doc.save(str(output_path), garbage=4, deflate=True, clean=True)
        return output_path
    finally:
        doc.close()
