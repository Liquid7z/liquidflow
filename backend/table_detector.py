from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pymupdf


@dataclass
class Segment:
    x0: float
    y0: float
    x1: float
    y1: float
    color: tuple[float, float, float] | None = None
    width: float = 1.0


@dataclass
class DetectedCell:
    cell_id: str
    table_id: str
    row_index: int
    col_index: int
    rowspan: int
    colspan: int
    bbox: list[float]  # [x0, y0, x1, y1]
    fill_color: str | None = None
    borders: dict[str, bool] = field(
        default_factory=lambda: {"top": True, "right": True, "bottom": True, "left": True}
    )


@dataclass
class DetectedTable:
    table_id: str
    page_index: int
    bbox: list[float]
    row_count: int
    col_count: int
    row_heights: list[float]
    col_widths: list[float]
    cells: list[DetectedCell]


def _rgb_to_hex(rgb: tuple[float, ...] | list[float] | None) -> str | None:
    if not rgb or len(rgb) < 3:
        return None
    r = max(0, min(255, int(round(rgb[0] * 255))))
    g = max(0, min(255, int(round(rgb[1] * 255))))
    b = max(0, min(255, int(round(rgb[2] * 255))))
    return f"#{r:02x}{g:02x}{b:02x}"


def _cluster_coords(values: list[float], tol: float = 2.0) -> list[float]:
    if not values:
        return []
    sorted_vals = sorted(values)
    clusters: list[list[float]] = [[sorted_vals[0]]]
    for v in sorted_vals[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [round(sum(c) / len(c), 2) for c in clusters]


def _merge_intervals(intervals: list[tuple[float, float]], gap_tol: float = 3.0) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted((min(a, b), max(a, b)) for a, b in intervals)
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for a, b in ordered[1:]:
        if a <= merged[-1][1] + gap_tol:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(x, y) for x, y in merged]


def _snap_coord(val: float, grid: list[float], tol: float = 2.5) -> float:
    for g in grid:
        if abs(val - g) <= tol:
            return g
    return val


def _extract_grid_segments_and_fills(
    page: pymupdf.Page,
) -> tuple[list[Segment], list[Segment], list[tuple[pymupdf.Rect, str]]]:
    """
    Extract horizontal segments, vertical segments, and filled background rectangles
    from page vector drawings. Handles stroked rects, polylines, and hairline filled rects.
    """
    h_segs: list[Segment] = []
    v_segs: list[Segment] = []
    fills: list[tuple[pymupdf.Rect, str]] = []

    for d in page.get_drawings():
        stroke_col = d.get("color")
        fill_col = d.get("fill")
        stroke_w = float(d.get("width") or 0.75)
        has_stroke = stroke_col is not None
        fill_hex = _rgb_to_hex(fill_col) if fill_col is not None else None

        for item in d.get("items", []):
            kind = item[0]
            if kind == "l":
                p1, p2 = item[1], item[2]
                if not has_stroke:
                    continue
                if abs(p1.y - p2.y) <= 1.5 and abs(p1.x - p2.x) >= 4.0:
                    y = (p1.y + p2.y) / 2.0
                    h_segs.append(Segment(min(p1.x, p2.x), y, max(p1.x, p2.x), y, stroke_col, stroke_w))
                elif abs(p1.x - p2.x) <= 1.5 and abs(p1.y - p2.y) >= 4.0:
                    x = (p1.x + p2.x) / 2.0
                    v_segs.append(Segment(x, min(p1.y, p2.y), x, max(p1.y, p2.y), stroke_col, stroke_w))

            elif kind == "re":
                r = pymupdf.Rect(item[1])
                if r.is_empty:
                    continue
                # Hairline filled rectangles are often used instead of stroked lines for borders
                if fill_col is not None and r.height <= 3.5 and r.width >= 10.0:
                    yc = (r.y0 + r.y1) / 2.0
                    h_segs.append(Segment(r.x0, yc, r.x1, yc, fill_col, r.height))
                    continue
                if fill_col is not None and r.width <= 3.5 and r.height >= 10.0:
                    xc = (r.x0 + r.x1) / 2.0
                    v_segs.append(Segment(xc, r.y0, xc, r.y1, fill_col, r.width))
                    continue

                if fill_hex and r.width >= 8.0 and r.height >= 8.0:
                    fills.append((r, fill_hex))

                if has_stroke and r.width >= 6.0 and r.height >= 6.0:
                    h_segs.append(Segment(r.x0, r.y0, r.x1, r.y0, stroke_col, stroke_w))
                    h_segs.append(Segment(r.x0, r.y1, r.x1, r.y1, stroke_col, stroke_w))
                    v_segs.append(Segment(r.x0, r.y0, r.x0, r.y1, stroke_col, stroke_w))
                    v_segs.append(Segment(r.x1, r.y0, r.x1, r.y1, stroke_col, stroke_w))

            elif kind == "qu":
                # Quad: check axis-aligned bounds
                q = item[1]
                r = q.rect
                if fill_hex and r.width >= 8.0 and r.height >= 8.0:
                    fills.append((r, fill_hex))
                if has_stroke and r.width >= 6.0 and r.height >= 6.0:
                    h_segs.append(Segment(r.x0, r.y0, r.x1, r.y0, stroke_col, stroke_w))
                    h_segs.append(Segment(r.x0, r.y1, r.x1, r.y1, stroke_col, stroke_w))
                    v_segs.append(Segment(r.x0, r.y0, r.x0, r.y1, stroke_col, stroke_w))
                    v_segs.append(Segment(r.x1, r.y0, r.x1, r.y1, stroke_col, stroke_w))

    # Ignore full-page decorative border frames covering >92% of page width AND height
    pw, ph = page.rect.width, page.rect.height
    h_segs = [s for s in h_segs if not (s.x1 - s.x0 > pw * 0.94 and (s.y0 < 12 or s.y0 > ph - 12))]
    v_segs = [s for s in v_segs if not (s.y1 - s.y0 > ph * 0.94 and (s.x0 < 12 or s.x0 > pw - 12))]

    return h_segs, v_segs, fills


def _has_segment_coverage(
    segs_map: dict[float, list[tuple[float, float]]],
    coord: float,
    span_start: float,
    span_end: float,
    tol: float = 2.5,
) -> bool:
    span_len = span_end - span_start
    if span_len <= 1.0:
        return True
    covered = 0.0
    for c, intervals in segs_map.items():
        if abs(c - coord) <= tol:
            for a, b in intervals:
                ov = min(span_end, b) - max(span_start, a)
                if ov > 0:
                    covered += ov
    return covered >= span_len * 0.65


def _detect_grid_tables(
    page: pymupdf.Page,
    page_index: int,
    h_segs: list[Segment],
    v_segs: list[Segment],
    fills: list[tuple[pymupdf.Rect, str]],
) -> list[DetectedTable]:
    """
    Cluster intersecting horizontal and vertical segments into grid tables with full
    merged-cell (colspan / rowspan) support.
    """
    if len(h_segs) < 2 or len(v_segs) < 2:
        return []

    # Build bipartite intersection adjacency between h_segs and v_segs
    tol = 3.0
    h_adj: list[list[int]] = [[] for _ in h_segs]
    v_adj: list[list[int]] = [[] for _ in v_segs]
    for hi, hs in enumerate(h_segs):
        for vi, vs in enumerate(v_segs):
            if (hs.x0 - tol <= vs.x0 <= hs.x1 + tol) and (vs.y0 - tol <= hs.y0 <= vs.y1 + tol):
                h_adj[hi].append(vi)
                v_adj[vi].append(hi)

    visited_h = [False] * len(h_segs)
    visited_v = [False] * len(v_segs)
    tables: list[DetectedTable] = []

    for start_h in range(len(h_segs)):
        if visited_h[start_h] or not h_adj[start_h]:
            continue
        comp_h: list[Segment] = []
        comp_v: list[Segment] = []
        queue: list[tuple[str, int]] = [("h", start_h)]
        visited_h[start_h] = True
        while queue:
            kind, idx = queue.pop()
            if kind == "h":
                comp_h.append(h_segs[idx])
                for vi in h_adj[idx]:
                    if not visited_v[vi]:
                        visited_v[vi] = True
                        queue.append(("v", vi))
            else:
                comp_v.append(v_segs[idx])
                for hi in v_adj[idx]:
                    if not visited_h[hi]:
                        visited_h[hi] = True
                        queue.append(("h", hi))

        y_lines = _cluster_coords([s.y0 for s in comp_h], tol=2.5)
        x_lines = _cluster_coords([s.x0 for s in comp_v], tol=2.5)
        if len(y_lines) < 2 or len(x_lines) < 2:
            continue

        n_rows = len(y_lines) - 1
        n_cols = len(x_lines) - 1
        # Must represent at least 2 cells (either >=2 rows or >=2 cols)
        if n_rows * n_cols < 2:
            continue

        # Index merged intervals along each grid coordinate
        h_map: dict[float, list[tuple[float, float]]] = {}
        for s in comp_h:
            yc = _snap_coord(s.y0, y_lines, tol=2.5)
            h_map.setdefault(yc, []).append((_snap_coord(s.x0, x_lines), _snap_coord(s.x1, x_lines)))
        for k in list(h_map.keys()):
            h_map[k] = _merge_intervals(h_map[k])

        v_map: dict[float, list[tuple[float, float]]] = {}
        for s in comp_v:
            xc = _snap_coord(s.x0, x_lines, tol=2.5)
            v_map.setdefault(xc, []).append((_snap_coord(s.y0, y_lines), _snap_coord(s.y1, y_lines)))
        for k in list(v_map.keys()):
            v_map[k] = _merge_intervals(v_map[k])

        # Union-Find over atomic cells (r, c) to merge cells missing internal divider segments
        parent: dict[tuple[int, int], tuple[int, int]] = {
            (r, c): (r, c) for r in range(n_rows) for c in range(n_cols)
        }

        def find(cell: tuple[int, int]) -> tuple[int, int]:
            while parent[cell] != cell:
                parent[cell] = parent[parent[cell]]
                cell = parent[cell]
            return cell

        def union(a: tuple[int, int], b: tuple[int, int]) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for r in range(n_rows):
            y0, y1 = y_lines[r], y_lines[r + 1]
            for c in range(n_cols):
                x0, x1 = x_lines[c], x_lines[c + 1]
                # Check horizontal merge with (r, c+1)
                if c + 1 < n_cols:
                    has_right_border = _has_segment_coverage(v_map, x1, y0, y1)
                    if not has_right_border:
                        union((r, c), (r, c + 1))
                # Check vertical merge with (r+1, c)
                if r + 1 < n_rows:
                    has_bottom_border = _has_segment_coverage(h_map, y1, x0, x1)
                    if not has_bottom_border:
                        union((r, c), (r + 1, c))

        groups: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for r in range(n_rows):
            for c in range(n_cols):
                groups.setdefault(find((r, c)), []).append((r, c))

        if len(groups) < 2:
            continue

        table_id = f"tbl_p{page_index}_{len(tables)}"
        cells: list[DetectedCell] = []
        for idx_g, members in enumerate(
            sorted(groups.values(), key=lambda m: (min(r for r, _ in m), min(c for _, c in m)))
        ):
            r_min = min(r for r, _ in members)
            r_max = max(r for r, _ in members)
            c_min = min(c for _, c in members)
            c_max = max(c for _, c in members)
            cx0, cy0 = x_lines[c_min], y_lines[r_min]
            cx1, cy1 = x_lines[c_max + 1], y_lines[r_max + 1]
            c_rect = pymupdf.Rect(cx0, cy0, cx1, cy1)

            # Match fill color from underlying drawing rectangles covering this cell
            fill_hex: str | None = None
            best_area = 0.0
            for fr, fhex in fills:
                inter = fr & c_rect
                if not inter.is_empty:
                    area = inter.width * inter.height
                    if area >= (c_rect.width * c_rect.height * 0.65) and area > best_area:
                        best_area = area
                        fill_hex = fhex

            cells.append(
                DetectedCell(
                    cell_id=f"{table_id}_r{r_min}_c{c_min}",
                    table_id=table_id,
                    row_index=r_min,
                    col_index=c_min,
                    rowspan=r_max - r_min + 1,
                    colspan=c_max - c_min + 1,
                    bbox=[round(cx0, 2), round(cy0, 2), round(cx1, 2), round(cy1, 2)],
                    fill_color=fill_hex,
                    borders={
                        "top": _has_segment_coverage(h_map, cy0, cx0, cx1),
                        "bottom": _has_segment_coverage(h_map, cy1, cx0, cx1),
                        "left": _has_segment_coverage(v_map, cx0, cy0, cy1),
                        "right": _has_segment_coverage(v_map, cx1, cy0, cy1),
                    },
                )
            )

        row_heights = [round(y_lines[i + 1] - y_lines[i], 2) for i in range(n_rows)]
        col_widths = [round(x_lines[i + 1] - x_lines[i], 2) for i in range(n_cols)]
        tables.append(
            DetectedTable(
                table_id=table_id,
                page_index=page_index,
                bbox=[round(x_lines[0], 2), round(y_lines[0], 2), round(x_lines[-1], 2), round(y_lines[-1], 2)],
                row_count=n_rows,
                col_count=n_cols,
                row_heights=row_heights,
                col_widths=col_widths,
                cells=cells,
            )
        )

    return tables


def _detect_pymupdf_fallback_tables(
    page: pymupdf.Page,
    page_index: int,
    existing_tables: list[DetectedTable],
    h_seg_count: int = 2,
) -> list[DetectedTable]:
    """
    Supplement vector grid detection with PyMuPDF's table finder for horizontal-ruled or
    borderless tables (common in invoices or modern financial tables without vertical borders).
    """
    extra: list[DetectedTable] = []
    if h_seg_count < 2:
        return extra
    existing_rects = [pymupdf.Rect(t.bbox) for t in existing_tables]

    try:
        found = page.find_tables(strategy="lines", use_layout=False)
    except TypeError:
        try:
            found = page.find_tables(strategy="lines")
        except Exception:
            return extra
    except Exception:
        return extra

    for tab in found.tables:
        tb = pymupdf.Rect(tab.bbox)
        if tb.width < 30 or tb.height < 18 or tab.row_count < 2 or tab.col_count < 2:
            continue
        # Skip if already well-covered by our vector grid detector
        if any((er & tb).get_area() >= tb.get_area() * 0.55 for er in existing_rects):
            continue

        table_id = f"tbl_p{page_index}_{len(existing_tables) + len(extra)}"
        cells: list[DetectedCell] = []
        row_heights: list[float] = []
        seen_cols: set[int] = set()
        col_x0s: dict[int, tuple[float, float]] = {}

        for r_idx, row in enumerate(tab.rows):
            rb = pymupdf.Rect(row.bbox)
            row_heights.append(round(rb.height, 2))
            for c_idx, cell_bbox in enumerate(row.cells):
                if cell_bbox is None:
                    continue
                cb = pymupdf.Rect(cell_bbox)
                if cb.width < 2 or cb.height < 2:
                    continue
                if c_idx not in seen_cols:
                    seen_cols.add(c_idx)
                    col_x0s[c_idx] = (cb.x0, cb.x1)
                cells.append(
                    DetectedCell(
                        cell_id=f"{table_id}_r{r_idx}_c{c_idx}",
                        table_id=table_id,
                        row_index=r_idx,
                        col_index=c_idx,
                        rowspan=1,
                        colspan=1,
                        bbox=[round(cb.x0, 2), round(cb.y0, 2), round(cb.x1, 2), round(cb.y1, 2)],
                        borders={"top": True, "right": False, "bottom": True, "left": False},
                    )
                )

        if len(cells) >= 4:
            col_widths = [
                round(col_x0s[i][1] - col_x0s[i][0], 2) for i in sorted(col_x0s.keys())
            ]
            extra.append(
                DetectedTable(
                    table_id=table_id,
                    page_index=page_index,
                    bbox=[round(tb.x0, 2), round(tb.y0, 2), round(tb.x1, 2), round(tb.y1, 2)],
                    row_count=tab.row_count,
                    col_count=tab.col_count,
                    row_heights=row_heights,
                    col_widths=col_widths,
                    cells=cells,
                )
            )
    return extra


def detect_page_tables(page: pymupdf.Page, page_index: int) -> list[DetectedTable]:
    """Detect all vector-grid, merged-cell, and horizontal-ruled tables on a page."""
    h_segs, v_segs, fills = _extract_grid_segments_and_fills(page)
    grid_tables = _detect_grid_tables(page, page_index, h_segs, v_segs, fills)
    extra_tables = _detect_pymupdf_fallback_tables(page, page_index, grid_tables, h_seg_count=len(h_segs))
    all_tables = grid_tables + extra_tables
    all_tables.sort(key=lambda t: (t.bbox[1], t.bbox[0]))
    return all_tables


def find_containing_cell(
    tables: list[DetectedTable],
    bbox: list[float],
) -> DetectedCell | None:
    """Find the most specific DetectedCell containing the center of `bbox`."""
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    best: DetectedCell | None = None
    best_area = float("inf")
    for tab in tables:
        tx0, ty0, tx1, ty1 = tab.bbox
        if not (tx0 - 3 <= cx <= tx1 + 3 and ty0 - 3 <= cy <= ty1 + 3):
            continue
        for cell in tab.cells:
            x0, y0, x1, y1 = cell.bbox
            if x0 - 2.0 <= cx <= x1 + 2.0 and y0 - 2.0 <= cy <= y1 + 2.0:
                area = (x1 - x0) * (y1 - y0)
                if area < best_area:
                    best_area = area
                    best = cell
    return best


def infer_cell_alignment_and_padding(
    text_bbox: list[float],
    cell_bbox: list[float],
    line_bboxes: list[list[float]] | None = None,
) -> tuple[str, str, list[float]]:
    """
    Infer horizontal alignment ('left'|'center'|'right'), vertical alignment
    ('top'|'middle'|'bottom'), and cell padding [pad_top, pad_right, pad_bottom, pad_left].
    """
    tx0, ty0, tx1, ty1 = text_bbox
    cx0, cy0, cx1, cy1 = cell_bbox
    cw = max(1.0, cx1 - cx0)
    ch = max(1.0, cy1 - cy0)

    pad_l = max(0.0, tx0 - cx0)
    pad_r = max(0.0, cx1 - tx1)
    pad_t = max(0.0, ty0 - cy0)
    pad_b = max(0.0, cy1 - ty1)

    # Horizontal alignment
    h_align = "left"
    if line_bboxes and len(line_bboxes) > 1:
        lefts = [lb[0] for lb in line_bboxes]
        rights = [lb[2] for lb in line_bboxes]
        centers = [(lb[0] + lb[2]) / 2.0 for lb in line_bboxes]
        cell_cx = (cx0 + cx1) / 2.0
        spread_l = max(lefts) - min(lefts)
        spread_r = max(rights) - min(rights)
        spread_c = max(centers) - min(centers)
        avg_c_err = sum(abs(c - cell_cx) for c in centers) / len(centers)
        if spread_c <= 5.0 and avg_c_err <= max(6.0, cw * 0.08) and pad_l > 6.0 and pad_r > 6.0:
            h_align = "center"
        elif spread_r <= 4.0 and spread_l > 6.0 and pad_r < pad_l * 0.55:
            h_align = "right"
        else:
            h_align = "left"
    else:
        cell_cx = (cx0 + cx1) / 2.0
        text_cx = (tx0 + tx1) / 2.0
        center_err = abs(text_cx - cell_cx)
        if pad_l >= 6.0 and pad_r >= 6.0 and center_err <= max(4.5, cw * 0.07):
            h_align = "center"
        elif pad_r <= 18.0 and pad_l > pad_r * 1.9 and (tx1 - tx0) < cw * 0.85:
            h_align = "right"
        else:
            h_align = "left"

    # Vertical alignment
    v_align = "top"
    cell_cy = (cy0 + cy1) / 2.0
    text_cy = (ty0 + ty1) / 2.0
    v_center_err = abs(text_cy - cell_cy)
    if pad_t >= 3.5 and pad_b >= 3.5 and v_center_err <= max(3.5, ch * 0.14):
        v_align = "middle"
    elif pad_b <= 12.0 and pad_t > pad_b * 1.9 and (ty1 - ty0) < ch * 0.8:
        v_align = "bottom"
    else:
        v_align = "top"

    # Symmetric sensible padding derived from actual distances
    safe_pad_l = round(max(2.5, min(14.0, pad_l if h_align == "left" else min(pad_l, pad_r))), 2)
    safe_pad_r = round(max(2.5, min(14.0, pad_r if h_align == "right" else min(pad_l, pad_r))), 2)
    safe_pad_t = round(max(2.0, min(12.0, pad_t if v_align == "top" else min(pad_t, pad_b))), 2)
    safe_pad_b = round(max(2.0, min(12.0, pad_b if v_align == "bottom" else min(pad_t, pad_b))), 2)

    return h_align, v_align, [safe_pad_t, safe_pad_r, safe_pad_b, safe_pad_l]
