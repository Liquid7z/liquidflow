import type { EditableTextState } from "../types/editor";

export interface RectLike {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface TextBoxLayout {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  lockedToCell: boolean;
  displayFontSizePt: number;
}

function estimateWrappedLineCount(text: string, widthPt: number, fontSizePt: number): number {
  const safeW = Math.max(8, widthPt);
  const charW = Math.max(2.5, fontSizePt * 0.53);
  const maxChars = Math.max(1, Math.floor(safeW / charW));
  let total = 0;
  for (const para of (text || " ").split("\n")) {
    if (!para.length) {
      total += 1;
      continue;
    }
    const words = para.split(/\s+/);
    let lineLen = 0;
    let linesInPara = 1;
    for (const w of words) {
      const need = lineLen === 0 ? w.length : lineLen + 1 + w.length;
      if (need > maxChars && lineLen > 0) {
        linesInPara += 1;
        lineLen = w.length;
      } else {
        lineLen = need;
      }
      while (lineLen > maxChars) {
        linesInPara += 1;
        lineLen -= maxChars;
      }
    }
    total += linesInPara;
  }
  return Math.max(1, total);
}

/**
 * Compute anchored PDF-space coordinates `[x0, y0, x1, y1]` and auto-fitted font size
 * for a text item so inline editing never shifts alignment or overflows its table cell.
 */
export function computeTextBoxLayout(
  t: EditableTextState,
  cellSiblingCount: number,
  isEditing: boolean,
  pageWidth: number,
  pageHeight: number
): TextBoxLayout {
  const hasCell = Boolean(t.cell_bbox && t.cell_bbox.length === 4);
  const movedOut =
    hasCell &&
    (Math.abs(t.bbox[0] - t.orig_bbox[0]) > 2.5 ||
      Math.abs(t.bbox[1] - t.orig_bbox[1]) > 2.5);
  const lockedToCell = hasCell && !movedOut;

  if (lockedToCell && t.cell_bbox) {
    const cx0 = clamp(t.cell_bbox[0], 2, pageWidth - 16);
    const cy0 = clamp(t.cell_bbox[1], 2, pageHeight - 12);
    const cx1 = clamp(t.cell_bbox[2], cx0 + 14, pageWidth - 2);
    const cy1 = clamp(t.cell_bbox[3], cy0 + 10, pageHeight - 2);
    const pad = t.cell_padding || [2.5, 4, 2.5, 4];

    if (!isEditing && !t.modified) {
      const x0 = clamp(t.bbox[0], cx0, cx1 - 8);
      const y0 = clamp(t.bbox[1], cy0, cy1 - 8);
      const x1 = clamp(t.bbox[2], x0 + 8, cx1);
      const y1 = clamp(t.bbox[3], y0 + 8, cy1);
      return { x0, y0, x1, y1, lockedToCell: true, displayFontSizePt: t.font_size };
    }

    let x0: number;
    let x1: number;
    let y0: number;
    let y1: number;

    if (cellSiblingCount <= 1) {
      if (t.align === "right") {
        x1 = clamp(t.bbox[2], cx0 + 14, cx1 - 1);
        x0 = clamp(cx0 + Math.min(pad[3], 4), cx0 + 0.5, x1 - 14);
      } else if (t.align === "center") {
        const symH = Math.min(pad[3], pad[1], 4);
        x0 = clamp(cx0 + symH, cx0 + 0.5, cx1 - 14);
        x1 = clamp(cx1 - symH, x0 + 14, cx1 - 0.5);
      } else {
        x0 = clamp(t.bbox[0], cx0 + 1, Math.max(cx0 + 1, cx1 - 14));
        x1 = clamp(cx1 - Math.min(pad[1], 4), x0 + 14, cx1 - 0.5);
      }

      const cellH = cy1 - cy0;
      const minBoxH = Math.min(cellH - 1, Math.max(8, t.font_size * 1.15));
      if (t.valign === "bottom") {
        y0 = cy0 + 0.5;
        y1 = clamp(t.bbox[3], y0 + minBoxH, cy1 - 0.5);
      } else if (t.valign === "middle") {
        const symV = Math.max(0.5, Math.min(pad[0], pad[2], cellH * 0.35));
        const midY = (cy0 + cy1) / 2;
        y0 = clamp(cy0 + symV, cy0 + 0.5, midY - 2);
        y1 = clamp(cy1 - symV, midY + 2, cy1 - 0.5);
      } else {
        y0 = clamp(t.bbox[1], cy0 + 0.5, Math.max(cy0 + 0.5, cy1 - minBoxH));
        y1 = clamp(cy1 - 0.5, y0 + minBoxH, cy1 - 0.5);
      }
    } else {
      x0 = clamp(t.bbox[0], cx0 + 0.5, cx1 - 12);
      y0 = clamp(t.bbox[1], cy0 + 0.5, cy1 - 8);
      x1 = clamp(cx1 - Math.min(pad[1], 4), x0 + 12, cx1 - 0.5);
      y1 = clamp(t.bbox[3], y0 + 8, cy1 - 0.5);
    }

    // Live auto-fit font size preview inside the table cell bounds
    let fs = t.font_size;
    const minFs = Math.max(5.5, t.font_size * 0.58);
    const innerW = Math.max(8, x1 - x0 - 2);
    const innerH = Math.max(8, (cellSiblingCount <= 1 ? cy1 - cy0 - 2 : y1 - y0));
    while (fs > minFs) {
      const lineCount = estimateWrappedLineCount(t.text, innerW, fs);
      const neededH = lineCount * fs * t.line_height;
      const singleLineW =
        !t.text.includes("\n") ? (t.text.length || 1) * fs * 0.52 : 0;
      if (neededH <= innerH + 1 && (lineCount > 1 || singleLineW <= innerW + 2)) {
        break;
      }
      fs = Math.max(minFs, Number((fs - 0.5).toFixed(1)));
    }

    return { x0, y0, x1, y1, lockedToCell: true, displayFontSizePt: fs };
  }

  // Standard non-table text box anchored to actual text coordinates
  const x0 = clamp(t.bbox[0], 2, pageWidth - 20);
  const y0 = clamp(t.bbox[1], 2, pageHeight - 14);
  const x1 = clamp(
    Math.max(t.bbox[2], isEditing || t.modified ? x0 + 48 : t.bbox[2]),
    x0 + 14,
    pageWidth - 2
  );
  const y1 = clamp(
    Math.max(t.bbox[3], y0 + t.font_size * 1.25),
    y0 + t.font_size * 1.2,
    pageHeight - 2
  );
  return { x0, y0, x1, y1, lockedToCell: false, displayFontSizePt: t.font_size };
}

export interface ToolbarPlacementResult {
  left: number;
  top: number;
  visible: boolean;
  placement: "above" | "below" | "right" | "left" | "fallback" | "hidden";
}

function clamp(v: number, lo: number, hi: number): number {
  if (hi < lo) return lo;
  return Math.max(lo, Math.min(hi, v));
}

function overlapArea(a: RectLike, b: RectLike, pad = 2): number {
  const w = Math.min(a.right + pad, b.right + pad) - Math.max(a.left - pad, b.left - pad);
  if (w <= 0) return 0;
  const h = Math.min(a.bottom + pad, b.bottom + pad) - Math.max(a.top - pad, b.top - pad);
  return h > 0 ? w * h : 0;
}

/**
 * Compute viewport-clamped `position: fixed` coordinates for a floating editing bar.
 * Prioritizes placing the bar above `avoidRect` (the whole table when inside a table,
 * or the selection itself) with zero overlap against document text/tables/images,
 * falling back cleanly to below, beside, or nearest non-obscuring viewport edge.
 */
export function computeNonOverlappingBarPosition(params: {
  selectionRect: RectLike;
  avoidRect: RectLike;
  contentBoxes?: RectLike[];
  barWidth: number;
  barHeight: number;
  viewportRect: RectLike;
}): ToolbarPlacementResult {
  const {
    selectionRect,
    avoidRect,
    contentBoxes = [],
    barWidth,
    barHeight,
    viewportRect,
  } = params;

  if (
    selectionRect.bottom < viewportRect.top + 2 ||
    selectionRect.top > viewportRect.bottom - 2 ||
    selectionRect.right < viewportRect.left + 2 ||
    selectionRect.left > viewportRect.right - 2
  ) {
    return { left: 0, top: 0, visible: false, placement: "hidden" };
  }

  const GAP = 10;
  const PAD_X = 8;
  const PAD_Y = 6;
  const minX = viewportRect.left + PAD_X;
  const maxX = Math.max(minX, viewportRect.right - barWidth - PAD_X);
  const minY = viewportRect.top + PAD_Y;
  const maxY = Math.max(minY, viewportRect.bottom - barHeight - PAD_Y);

  const alignedX = clamp(selectionRect.left, minX, maxX);
  const alignedY = clamp(selectionRect.top, minY, maxY);
  const rightAlignedX = clamp(selectionRect.right - barWidth, minX, maxX);
  const avoidRightAlignedX = clamp(avoidRect.right - barWidth, minX, maxX);
  const xVariants = Array.from(new Set([alignedX, rightAlignedX, avoidRightAlignedX, maxX, minX]));

  const makeBox = (left: number, top: number): RectLike => ({
    left,
    top,
    right: left + barWidth,
    bottom: top + barHeight,
  });

  const targets: { target: RectLike; basePenalty: number }[] = [{ target: avoidRect, basePenalty: 0 }];
  const hasSeparateAvoid =
    avoidRect.top < selectionRect.top - 1 ||
    avoidRect.bottom > selectionRect.bottom + 1 ||
    avoidRect.left < selectionRect.left - 1 ||
    avoidRect.right > selectionRect.right + 1;
  if (hasSeparateAvoid) {
    targets.push({ target: selectionRect, basePenalty: 500 });
  }

  interface ScoredCandidate {
    left: number;
    top: number;
    placement: ToolbarPlacementResult["placement"];
    score: number;
  }
  const candidates: ScoredCandidate[] = [];

  for (const { target, basePenalty } of targets) {
    // 1. Above target
    const aboveTop = target.top - barHeight - GAP;
    if (aboveTop >= minY && aboveTop <= maxY) {
      for (const x of xVariants) {
        const box = makeBox(x, aboveTop);
        if (overlapArea(box, target, 3) === 0 && overlapArea(box, selectionRect, 3) === 0) {
          const otherOverlap = contentBoxes.reduce((acc, cb) => acc + overlapArea(box, cb, 1), 0);
          candidates.push({
            left: x,
            top: aboveTop,
            placement: "above",
            score: otherOverlap * 100 + basePenalty + Math.abs(x - alignedX) * 0.02,
          });
        }
      }
    }

    // 2. Below target
    const belowTop = target.bottom + GAP;
    if (belowTop >= minY && belowTop <= maxY) {
      for (const x of xVariants) {
        const box = makeBox(x, belowTop);
        if (overlapArea(box, target, 3) === 0 && overlapArea(box, selectionRect, 3) === 0) {
          const otherOverlap = contentBoxes.reduce((acc, cb) => acc + overlapArea(box, cb, 1), 0);
          candidates.push({
            left: x,
            top: belowTop,
            placement: "below",
            score: otherOverlap * 100 + basePenalty + 12 + Math.abs(x - alignedX) * 0.02,
          });
        }
      }
    }

    // 3. Right beside target
    const rightLeft = target.right + GAP;
    if (rightLeft >= minX && rightLeft <= maxX) {
      const box = makeBox(rightLeft, alignedY);
      if (overlapArea(box, target, 3) === 0 && overlapArea(box, selectionRect, 3) === 0) {
        const otherOverlap = contentBoxes.reduce((acc, cb) => acc + overlapArea(box, cb, 1), 0);
        candidates.push({
          left: rightLeft,
          top: alignedY,
          placement: "right",
          score: otherOverlap * 100 + basePenalty + 24,
        });
      }
    }

    // 4. Left beside target
    const leftLeft = target.left - barWidth - GAP;
    if (leftLeft >= minX && leftLeft <= maxX) {
      const box = makeBox(leftLeft, alignedY);
      if (overlapArea(box, target, 3) === 0 && overlapArea(box, selectionRect, 3) === 0) {
        const otherOverlap = contentBoxes.reduce((acc, cb) => acc + overlapArea(box, cb, 1), 0);
        candidates.push({
          left: leftLeft,
          top: alignedY,
          placement: "left",
          score: otherOverlap * 100 + basePenalty + 28,
        });
      }
    }
  }

  // Also check clear top/bottom viewport band above or below selectionRect if table extends to edges
  for (const edgeTop of [minY, maxY]) {
    for (const x of [alignedX, avoidRightAlignedX]) {
      const box = makeBox(x, edgeTop);
      if (overlapArea(box, avoidRect, 3) === 0 && overlapArea(box, selectionRect, 3) === 0) {
        const otherOverlap = contentBoxes.reduce((acc, cb) => acc + overlapArea(box, cb, 1), 0);
        candidates.push({
          left: x,
          top: edgeTop,
          placement: edgeTop === minY ? "above" : "below",
          score: otherOverlap * 100 + 36,
        });
      }
    }
  }

  if (candidates.length > 0) {
    candidates.sort((a, b) => a.score - b.score);
    const best = candidates[0];
    return { left: best.left, top: best.top, visible: true, placement: best.placement };
  }

  const selMidY = (selectionRect.top + selectionRect.bottom) / 2;
  const vpMidY = (viewportRect.top + viewportRect.bottom) / 2;
  const fallbackTop = selMidY > vpMidY ? minY : maxY;
  return { left: alignedX, top: fallbackTop, visible: true, placement: "fallback" };
}
