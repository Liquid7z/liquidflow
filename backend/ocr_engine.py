from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from .models import TextBlockModel, TextLineModel, TextSpanModel

OCR_PS_SCRIPT = Path(__file__).with_name("win_ocr.ps1")


def detect_scanned_page(page: pymupdf.Page) -> tuple[bool, str | None, bool]:
    """
    Determine if a PDF page is scanned (image-only or invisible GlyphLessFont OCR layer).
    Returns (is_scanned, reason, has_ocr_layer).
    """
    text_dict = page.get_text("dict")
    visible_chars = 0
    glyphless_chars = 0
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                txt = span.get("text", "").strip()
                if not txt:
                    continue
                fname = (span.get("font") or "").lower()
                if "glyphless" in fname:
                    glyphless_chars += len(txt)
                else:
                    visible_chars += len(txt)

    page_area = max(1.0, page.rect.width * page.rect.height)
    max_img_coverage = 0.0
    total_img_area = 0.0
    for img in page.get_image_info(xrefs=True):
        bx = img.get("bbox")
        if not bx:
            continue
        rect = pymupdf.Rect(bx) & page.rect
        area = max(0.0, rect.width * rect.height)
        total_img_area += area
        max_img_coverage = max(max_img_coverage, area / page_area)

    if visible_chars == 0 and glyphless_chars > 0:
        return True, "Existing OCR layer detected (GlyphLessFont over scanned image)", True

    if visible_chars < 20 and (max_img_coverage >= 0.45 or total_img_area / page_area >= 0.50):
        return (
            True,
            f"Scanned page detected ({int(max_img_coverage * 100)}% raster image, {visible_chars} vector chars)",
            False,
        )

    return False, None, False


def _sample_foreground_color(img_bgr: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> str:
    h, w = img_bgr.shape[:2]
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(w, max(cx0 + 1, x1)), min(h, max(cy0 + 1, y1))
    patch = img_bgr[cy0:cy1, cx0:cx1]
    if patch.size == 0:
        return "#000000"
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    thresh = np.percentile(gray, 20)
    mask = gray <= max(30, thresh)
    pixels = patch[mask]
    if len(pixels) == 0:
        return "#000000"
    b, g, r = np.median(pixels, axis=0)
    return f"#{int(r):02x}{int(g):02x}{int(b):02x}"


def run_windows_ocr_on_page(
    page: pymupdf.Page,
    page_index: int,
    dpi: int = 240,
    lang: str = "en-US",
) -> tuple[list[TextBlockModel], str]:
    """
    Render a PDF page to an image, run Windows.Media.Ocr, and return editable TextBlockModels
    with coordinates mapped back to PDF top-down points.
    """
    scale = dpi / 72.0
    mat = pymupdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, alpha=False)

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        pix.save(str(tmp_path))
        img_bgr = cv2.imread(str(tmp_path))
        if os.name == "nt" and shutil.which("powershell") and OCR_PS_SCRIPT.exists():
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(OCR_PS_SCRIPT),
                    "-ImagePath",
                    str(tmp_path),
                    "-Lang",
                    lang,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Windows OCR failed: {proc.stderr.strip() or proc.stdout.strip()}")
            raw_out = proc.stdout.strip()
            if not raw_out:
                return [], ""
            data = json.loads(raw_out)
        elif shutil.which("tesseract"):
            tess_lang = "eng" if lang.lower().startswith("en") else lang.split("-")[0]
            proc = subprocess.run(
                ["tesseract", str(tmp_path), "stdout", "-l", tess_lang, "tsv"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Tesseract OCR failed: {proc.stderr.strip()}")
            lines_map: dict[tuple[str, str, str], list[dict]] = {}
            reader = csv.DictReader(io.StringIO(proc.stdout), delimiter="\t")
            for row in reader:
                txt = (row.get("text") or "").strip()
                if not txt:
                    continue
                key = (row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
                lines_map.setdefault(key, []).append(
                    {
                        "text": txt,
                        "x": float(row.get("left", 0) or 0),
                        "y": float(row.get("top", 0) or 0),
                        "w": float(row.get("width", 0) or 0),
                        "h": float(row.get("height", 0) or 0),
                    }
                )
            tess_lines = [
                {"text": " ".join(w["text"] for w in ws), "words": ws}
                for ws in lines_map.values()
                if ws
            ]
            data = {"lines": tess_lines, "text": "\n".join(ln["text"] for ln in tess_lines)}
        else:
            raise RuntimeError("OCR is unavailable: requires Windows OCR or Tesseract installed on server")
    finally:
        tmp_path.unlink(missing_ok=True)

    blocks: list[TextBlockModel] = []
    line_entries: list[dict] = []

    for idx, line in enumerate(data.get("lines", [])):
        words = line.get("words") or []
        if not words:
            continue
        x0_px = min(w["x"] for w in words)
        y0_px = min(w["y"] for w in words)
        x1_px = max(w["x"] + w["w"] for w in words)
        y1_px = max(w["y"] + w["h"] for w in words)

        x0 = round(x0_px / scale, 2)
        y0 = round(y0_px / scale, 2)
        x1 = round(x1_px / scale, 2)
        y1 = round(y1_px / scale, 2)
        h_pt = max(6.0, y1 - y0)
        font_size = round(max(7.0, min(72.0, h_pt * 0.86)), 2)
        color = "#000000"
        if img_bgr is not None:
            color = _sample_foreground_color(img_bgr, int(x0_px), int(y0_px), int(x1_px), int(y1_px))

        line_entries.append(
            {
                "text": line.get("text", ""),
                "bbox": [x0, y0, x1, y1],
                "font_size": font_size,
                "color": color,
                "baseline_y": round(y1 - h_pt * 0.16, 2),
            }
        )

    # Sort top-to-bottom, left-to-right and group consecutive lines into paragraphs
    line_entries.sort(key=lambda e: (e["bbox"][1], e["bbox"][0]))

    groups: list[list[dict]] = []
    for entry in line_entries:
        if not groups:
            groups.append([entry])
            continue
        prev = groups[-1][-1]
        prev_h = max(8.0, prev["bbox"][3] - prev["bbox"][1])
        cur_h = max(8.0, entry["bbox"][3] - entry["bbox"][1])
        v_gap = entry["bbox"][1] - prev["bbox"][3]
        same_left = abs(entry["bbox"][0] - groups[-1][0]["bbox"][0]) <= 18.0
        similar_size = abs(entry["font_size"] - prev["font_size"]) <= max(2.5, prev["font_size"] * 0.25)
        if 0 <= v_gap <= max(prev_h, cur_h) * 0.9 and same_left and similar_size:
            groups[-1].append(entry)
        else:
            groups.append([entry])

    for g_idx, grp in enumerate(groups):
        gx0 = min(e["bbox"][0] for e in grp)
        gy0 = min(e["bbox"][1] for e in grp)
        gx1 = max(e["bbox"][2] for e in grp)
        gy1 = max(e["bbox"][3] for e in grp)
        avg_fs = round(sum(e["font_size"] for e in grp) / len(grp), 2)
        first = grp[0]
        full_text = "\n".join(e["text"] for e in grp)

        lines_model = [
            TextLineModel(
                text=e["text"],
                bbox=e["bbox"],
                origin=[e["bbox"][0], e["baseline_y"]],
                font_family="Arial",
                font_size=e["font_size"],
                color=e["color"],
                spans=[
                    TextSpanModel(
                        id=f"ocr_p{page_index}_g{g_idx}_l{li}",
                        text=e["text"],
                        bbox=e["bbox"],
                        origin=[e["bbox"][0], e["baseline_y"]],
                        font_name="Arial",
                        font_family="Arial",
                        font_size=e["font_size"],
                        color=e["color"],
                    )
                ],
            )
            for li, e in enumerate(grp)
        ]

        blocks.append(
            TextBlockModel(
                id=f"ocr_p{page_index}_b{g_idx}",
                page_index=page_index,
                text=full_text,
                bbox=[gx0, gy0, gx1, gy1],
                origin=[first["bbox"][0], first["baseline_y"]],
                font_name="Arial",
                font_family="Arial",
                font_xref=None,
                font_size=avg_fs,
                color=first["color"],
                bold=False,
                italic=False,
                align="left",
                line_height=1.22,
                is_ocr=True,
                is_mixed_style=False,
                orig_span_bboxes=[e["bbox"] for e in grp],
                lines=lines_model,
            )
        )

    return blocks, data.get("text", "")


def embed_searchable_ocr_layer(page: pymupdf.Page, blocks: list[TextBlockModel]) -> None:
    """Embed an invisible searchable text layer (PDF render_mode=3) for OCR blocks."""
    for blk in blocks:
        for line in blk.lines:
            x0, y0, x1, y1 = line.bbox
            baseline_y = line.origin[1] if line.origin else (y1 - (y1 - y0) * 0.15)
            page.insert_text(
                (x0, baseline_y),
                line.text,
                fontname="helv",
                fontsize=max(6.0, line.font_size),
                render_mode=3,  # invisible searchable text
            )


def inpaint_scanned_region_on_page(page: pymupdf.Page, rect_pt: pymupdf.Rect) -> None:
    """
    When editing OCR text on a scanned page, cleanly remove the rasterized text pixels inside
    rect_pt by patching the underlying raster image region with OpenCV inpainting (preserving
    textured or off-white paper backgrounds rather than slapping a stark white rectangle).
    """
    expanded = pymupdf.Rect(rect_pt.x0 - 1.5, rect_pt.y0 - 1.5, rect_pt.x1 + 1.5, rect_pt.y1 + 1.5) & page.rect
    if expanded.is_empty or expanded.width < 1 or expanded.height < 1:
        return

    # Check if there is a background scan image intersecting this rect
    imgs = page.get_image_info(xrefs=True)
    target_img = None
    for im in imgs:
        ib = pymupdf.Rect(im["bbox"])
        if ib.intersects(expanded) and (ib.width * ib.height) >= (page.rect.width * page.rect.height * 0.25):
            target_img = im
            break

    if target_img is not None:
        xref = target_img["xref"]
        ib = pymupdf.Rect(target_img["bbox"])
        extracted = page.parent.extract_image(xref)
        if extracted and extracted.get("image"):
            arr = np.frombuffer(extracted["image"], dtype=np.uint8)
            img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img_bgr is not None:
                ih, iw = img_bgr.shape[:2]
                sx = iw / max(1e-3, ib.width)
                sy = ih / max(1e-3, ib.height)
                px0 = max(0, int((expanded.x0 - ib.x0) * sx))
                py0 = max(0, int((expanded.y0 - ib.y0) * sy))
                px1 = min(iw, int((expanded.x1 - ib.x0) * sx))
                py1 = min(ih, int((expanded.y1 - ib.y0) * sy))
                if px1 > px0 and py1 > py0:
                    mask = np.zeros((ih, iw), dtype=np.uint8)
                    mask[py0:py1, px0:px1] = 255
                    # Sample border median color for clean fill + smooth edge inpaint
                    bx0, by0 = max(0, px0 - 6), max(0, py0 - 6)
                    bx1, by1 = min(iw, px1 + 6), min(ih, py1 + 6)
                    sub_img = img_bgr[by0:by1, bx0:bx1]
                    sub_mask = mask[by0:by1, bx0:bx1]
                    inpainted = cv2.inpaint(sub_img, sub_mask, 3, cv2.INPAINT_TELEA)
                    img_bgr[by0:by1, bx0:bx1] = inpainted
                    ok, encoded = cv2.imencode(".png", img_bgr)
                    if ok:
                        page.replace_image(xref, stream=encoded.tobytes())
                        return

    # Fallback: sample page background at expanded border and fill with exact background color
    pix = page.get_pixmap(clip=pymupdf.Rect(
        max(0, expanded.x0 - 4),
        max(0, expanded.y0 - 4),
        min(page.rect.width, expanded.x1 + 4),
        min(page.rect.height, expanded.y1 + 4),
    ), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    border_pixels = np.concatenate([arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]], axis=0)
    r, g, b = np.median(border_pixels, axis=0)
    page.draw_rect(expanded, color=None, fill=(r / 255.0, g / 255.0, b / 255.0), width=0)
