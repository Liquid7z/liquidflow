import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  Move,
  PlusCircle,
  RotateCcw,
  RotateCw,
  Trash2,
  ZoomIn,
  ZoomOut,
  MessageSquare,
  Link2,
} from "lucide-react";
import { fetchCleanPageImage, getExtractedImageUrl } from "../api/client";
import type {
  DocumentModel,
  EditableAnnotationState,
  EditableFormFieldState,
  EditableImageState,
  EditableLinkState,
  EditableShapeState,
  EditableTextState,
  FormKind,
  PageState,
  SelectionGranularity,
  ShapeKind,
  ToolId,
  WatermarkConfig,
} from "../types/editor";
import { FloatingTextBar } from "./FloatingTextBar";
import { FloatingImageBar } from "./FloatingImageBar";
import { FloatingShapeBar } from "./FloatingShapeBar";
import {
  computeNonOverlappingBarPosition,
  computeSnapAndReferenceGuides,
  computeTextBoxLayout,
  type ActiveDragGuides,
  type RectLike,
} from "../utils/floatingPosition";

interface PageCanvasProps {
  docModel: DocumentModel;
  pageIndex: number;
  pageState: PageState;
  totalPages: number;
  zoom: number;
  activeTool: ToolId;
  selectionMode: SelectionGranularity;
  activeShapeKind: ShapeKind;
  activeFormKind: FormKind;
  annotColor: string;
  showAnnotations: boolean;
  watermark?: WatermarkConfig | null;
  texts: EditableTextState[];
  images: EditableImageState[];
  shapes: EditableShapeState[];
  annotations: EditableAnnotationState[];
  links: EditableLinkState[];
  formFields: EditableFormFieldState[];
  selectedId: string | null;
  editingTextId: string | null;
  searchQuery: string;
  searchMatchCase: boolean;
  onSelectItem: (id: string | null, editingTextId?: string | null) => void;
  onSnapshotUndo: (desc: string) => void;
  onUpdateText: (id: string, patch: Partial<EditableTextState>, recordUndo?: boolean, desc?: string) => void;
  onSplitWord?: (blockId: string, lineIndex: number, wordIndex: number) => void;
  onSplitLine?: (blockId: string, lineIndex: number) => void;
  onAddText: (pageIndex: number, xPt: number, yPt: number) => void;
  onAddDate?: (pageIndex: number, xPt: number, yPt: number) => void;
  onDuplicateText: (id: string) => void;
  onDeleteText: (id: string) => void;
  onUpdateImage: (id: string, patch: Partial<EditableImageState>, recordUndo?: boolean, desc?: string) => void;
  onReplaceImageFile: (id: string, file: File) => void;
  onDuplicateImage: (id: string) => void;
  onDeleteImage: (id: string) => void;
  onAddShape: (shape: EditableShapeState) => void;
  onUpdateShape: (id: string, patch: Partial<EditableShapeState>, recordUndo?: boolean, desc?: string) => void;
  onDeleteShape: (id: string) => void;
  onAddAnnotation: (ann: EditableAnnotationState) => void;
  onDeleteAnnotation: (id: string) => void;
  onAddLink: (lnk: EditableLinkState) => void;
  onDeleteLink: (id: string) => void;
  onAddFormField: (ff: EditableFormFieldState) => void;
  onUpdateFormField: (id: string, patch: Partial<EditableFormFieldState>) => void;
  onDeleteFormField: (id: string) => void;
  onPageRotate: (pageIndex: number, delta: number) => void;
  onPageDelete: (pageIndex: number) => void;
  onPageInsertBlank: (atIndex: number) => void;
  onChangeZoom: (z: number) => void;
  registerPageRef: (pageIndex: number, el: HTMLDivElement | null) => void;
}

export const PageCanvas: React.FC<PageCanvasProps> = ({
  docModel,
  pageIndex,
  pageState,
  totalPages,
  zoom,
  activeTool,
  selectionMode,
  activeShapeKind,
  activeFormKind,
  annotColor,
  showAnnotations,
  watermark,
  texts,
  images,
  shapes,
  annotations,
  links,
  formFields,
  selectedId,
  editingTextId,
  searchQuery,
  searchMatchCase,
  onSelectItem,
  onSnapshotUndo,
  onUpdateText,
  onSplitWord,
  onSplitLine,
  onAddText,
  onAddDate,
  onDuplicateText,
  onDeleteText,
  onUpdateImage,
  onReplaceImageFile,
  onDuplicateImage,
  onDeleteImage,
  onAddShape,
  onUpdateShape,
  onDeleteShape,
  onAddAnnotation,
  onDeleteAnnotation,
  onAddLink,
  onDeleteLink,
  onAddFormField,
  onUpdateFormField,
  onDeleteFormField,
  onPageRotate,
  onPageDelete,
  onPageInsertBlank,
  onChangeZoom,
  registerPageRef,
}) => {
  const scale = (96 / 72) * zoom;
  const pageWidthPx = pageState.width * scale;
  const pageHeightPx = pageState.height * scale;
  const pageWrapRef = useRef<HTMLDivElement>(null);
  const floatingBarRef = useRef<HTMLDivElement>(null);

  const [bgSrc, setBgSrc] = useState<string>("");
  const blobUrlRef = useRef<string | null>(null);

  // Drag / Resize / Draw transient state
  const [drawDraft, setDrawDraft] = useState<{
    startX: number;
    startY: number;
    curX: number;
    curY: number;
    points: [number, number][];
  } | null>(null);

  const [dragGuides, setDragGuides] = useState<ActiveDragGuides | null>(null);

  const pageTexts = useMemo(
    () => texts.filter((t) => t.page_index === pageIndex && !t.deleted),
    [texts, pageIndex]
  );
  const pageImages = useMemo(
    () => images.filter((im) => im.page_index === pageIndex && !im.deleted),
    [images, pageIndex]
  );
  const pageShapes = useMemo(
    () => shapes.filter((s) => s.page_index === pageIndex),
    [shapes, pageIndex]
  );
  const pageAnnotations = useMemo(
    () => annotations.filter((a) => a.page_index === pageIndex && !a.deleted),
    [annotations, pageIndex]
  );
  const pageLinks = useMemo(
    () => links.filter((l) => l.page_index === pageIndex && !l.deleted),
    [links, pageIndex]
  );
  const pageForms = useMemo(
    () => formFields.filter((f) => f.page_index === pageIndex && !f.deleted),
    [formFields, pageIndex]
  );

  const selectedTextItem = useMemo(
    () => pageTexts.find((t) => t.id === selectedId) ?? null,
    [pageTexts, selectedId]
  );
  const selectedImageItem = useMemo(
    () => pageImages.find((im) => im.id === selectedId) ?? null,
    [pageImages, selectedId]
  );
  const selectedShapeItem = useMemo(
    () => pageShapes.find((s) => s.id === selectedId) ?? null,
    [pageShapes, selectedId]
  );

  const cellTextCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const pt of pageTexts) {
      if (pt.cell_id) {
        counts.set(pt.cell_id, (counts.get(pt.cell_id) ?? 0) + 1);
      }
    }
    return counts;
  }, [pageTexts]);

  const [barPos, setBarPos] = useState<{
    left: number;
    top: number;
    visible: boolean;
    ready: boolean;
    maxWidth: number;
  }>({ left: 0, top: 0, visible: false, ready: false, maxWidth: 680 });

  const hasFloatingBar = Boolean(selectedTextItem || selectedImageItem || selectedShapeItem);

  const updateFloatingBarPosition = useCallback(() => {
    if (!hasFloatingBar || !pageWrapRef.current || !floatingBarRef.current) {
      setBarPos((prev) => (prev.visible ? { ...prev, visible: false, ready: false } : prev));
      return;
    }

    const pageRect = pageWrapRef.current.getBoundingClientRect();
    const barRect = floatingBarRef.current.getBoundingClientRect();
    const scrollerEl = pageWrapRef.current.closest(".pages-scroller") as HTMLElement | null;
    const scrollerRect = scrollerEl?.getBoundingClientRect();

    const vpLeft = Math.max(4, scrollerRect ? scrollerRect.left : 4);
    const vpTop = Math.max(4, scrollerRect ? scrollerRect.top : 56);
    const vpRight = Math.min(window.innerWidth - 4, scrollerRect ? scrollerRect.right : window.innerWidth - 4);
    // Reserve bottom 72px when near bottom so floating bar never collides with sticky Done & Export pill
    const vpBottom = Math.min(
      window.innerHeight - 68,
      scrollerRect ? scrollerRect.bottom - 52 : window.innerHeight - 68
    );

    const maxAllowedW = Math.max(220, vpRight - vpLeft - 16);
    const barW = Math.min(maxAllowedW, Math.max(120, barRect.width || 420));
    const barH = Math.max(32, barRect.height || 40);

    let selPdf: [number, number, number, number] | null = null;
    let avoidPdf: [number, number, number, number] | null = null;

    if (selectedTextItem) {
      const siblingCount = selectedTextItem.cell_id
        ? cellTextCounts.get(selectedTextItem.cell_id) ?? 1
        : 1;
      const lay = computeTextBoxLayout(
        selectedTextItem,
        siblingCount,
        editingTextId === selectedTextItem.id,
        pageState.width,
        pageState.height
      );
      selPdf = [lay.x0, lay.y0, lay.x1, lay.y1];
      if (selectedTextItem.table_id) {
        const tbl = pageState.tables?.find((tb) => tb.table_id === selectedTextItem.table_id);
        if (tbl && tbl.bbox.length === 4) {
          avoidPdf = [tbl.bbox[0], tbl.bbox[1], tbl.bbox[2], tbl.bbox[3]];
        }
      }
      if (!avoidPdf && selectedTextItem.cell_bbox && selectedTextItem.cell_bbox.length === 4) {
        avoidPdf = [
          selectedTextItem.cell_bbox[0],
          selectedTextItem.cell_bbox[1],
          selectedTextItem.cell_bbox[2],
          selectedTextItem.cell_bbox[3],
        ];
      }
    } else if (selectedImageItem) {
      selPdf = selectedImageItem.bbox;
    } else if (selectedShapeItem) {
      selPdf = [
        Math.min(selectedShapeItem.bbox[0], selectedShapeItem.bbox[2]),
        Math.min(selectedShapeItem.bbox[1], selectedShapeItem.bbox[3]),
        Math.max(selectedShapeItem.bbox[0], selectedShapeItem.bbox[2]),
        Math.max(selectedShapeItem.bbox[1], selectedShapeItem.bbox[3]),
      ];
    }

    if (!selPdf) return;

    const toScreen = (b: [number, number, number, number]): RectLike => ({
      left: pageRect.left + b[0] * scale,
      top: pageRect.top + b[1] * scale,
      right: pageRect.left + b[2] * scale,
      bottom: pageRect.top + b[3] * scale,
    });

    const selectionRect = toScreen(selPdf);
    const avoidRect = avoidPdf ? toScreen(avoidPdf) : selectionRect;

    const contentBoxes: RectLike[] = [
      ...pageTexts.map((pt) => toScreen(pt.bbox)),
      ...pageImages.map((im) => toScreen(im.bbox)),
      ...(pageState.tables || []).map((tb) => toScreen(tb.bbox)),
    ];

    const res = computeNonOverlappingBarPosition({
      selectionRect,
      avoidRect,
      contentBoxes,
      barWidth: barW,
      barHeight: barH,
      viewportRect: { left: vpLeft, top: vpTop, right: vpRight, bottom: vpBottom },
    });

    setBarPos((prev) => {
      if (
        prev.visible === res.visible &&
        prev.ready === true &&
        prev.maxWidth === maxAllowedW &&
        Math.abs(prev.left - res.left) < 0.5 &&
        Math.abs(prev.top - res.top) < 0.5
      ) {
        return prev;
      }
      return {
        left: res.left,
        top: res.top,
        visible: res.visible,
        ready: true,
        maxWidth: maxAllowedW,
      };
    });
  }, [
    hasFloatingBar,
    selectedTextItem,
    selectedImageItem,
    selectedShapeItem,
    cellTextCounts,
    editingTextId,
    pageState.width,
    pageState.height,
    pageState.tables,
    scale,
  ]);

  useLayoutEffect(() => {
    updateFloatingBarPosition();
  }, [updateFloatingBarPosition]);

  useEffect(() => {
    if (!hasFloatingBar) return;
    let rafId = 0;
    const scheduleUpdate = () => {
      if (rafId) cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => updateFloatingBarPosition());
    };
    const scrollerEl = pageWrapRef.current?.closest(".pages-scroller") as HTMLElement | null;
    scrollerEl?.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate, { passive: true });
    const ro =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(scheduleUpdate)
        : null;
    if (ro && floatingBarRef.current) ro.observe(floatingBarRef.current);
    if (ro && scrollerEl) ro.observe(scrollerEl);

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      scrollerEl?.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
      ro?.disconnect();
    };
  }, [hasFloatingBar, updateFloatingBarPosition]);

  // Compute hidden text/image bboxes so original PDF content is cleanly removed in live preview
  const cleanKey = useMemo(() => {
    const hiddenVec: number[][] = [];
    const hiddenOcr: number[][] = [];
    for (const t of texts) {
      if (t.page_index !== pageIndex || !t.is_existing) continue;
      if (t.modified || t.deleted || t.id === editingTextId) {
        const boxes = t.orig_span_bboxes.length > 0 ? t.orig_span_bboxes : [t.orig_bbox];
        if (t.is_ocr) hiddenOcr.push(...boxes);
        else hiddenVec.push(...boxes);
      }
    }
    const hiddenImgs = images
      .filter(
        (im) =>
          im.page_index === pageIndex &&
          im.is_existing &&
          (im.deleted || im.modified || im.replaced)
      )
      .map((im) => ({
        name: im.name,
        xref: im.xref,
        orig_bbox: im.orig_bbox,
      }));
    return JSON.stringify({
      src: pageState.source_page_index,
      dpi: Math.round(96 * Math.max(1.25, zoom * 1.4)),
      hiddenVec,
      hiddenOcr,
      hiddenImgs,
    });
  }, [texts, images, pageIndex, pageState.source_page_index, editingTextId, zoom]);

  useEffect(() => {
    if (pageState.source_page_index === null) {
      setBgSrc("");
      return;
    }
    let cancelled = false;
    const parsed = JSON.parse(cleanKey);
    const timer = setTimeout(async () => {
      const url = await fetchCleanPageImage(
        docModel.doc_id,
        parsed.src,
        parsed.dpi,
        parsed.hiddenVec,
        parsed.hiddenOcr,
        parsed.hiddenImgs
      );
      if (cancelled) {
        if (url.startsWith("blob:")) URL.revokeObjectURL(url);
        return;
      }
      if (blobUrlRef.current && blobUrlRef.current.startsWith("blob:")) {
        URL.revokeObjectURL(blobUrlRef.current);
      }
      blobUrlRef.current = url;
      setBgSrc(url);
    }, 60);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [cleanKey, docModel.doc_id, pageState.source_page_index]);

  useEffect(() => {
    return () => {
      if (blobUrlRef.current && blobUrlRef.current.startsWith("blob:")) {
        URL.revokeObjectURL(blobUrlRef.current);
      }
    };
  }, []);

  const toPt = (clientX: number, clientY: number): [number, number] => {
    const rect = pageWrapRef.current!.getBoundingClientRect();
    return [
      Math.max(0, Math.min(pageState.width, (clientX - rect.left) / scale)),
      Math.max(0, Math.min(pageState.height, (clientY - rect.top) / scale)),
    ];
  };

  const handleCanvasMouseDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    // Only act if clicking directly on the page background (not on an existing item)
    const target = e.target as HTMLElement;
    if (target.closest("[data-interactive='true']")) return;

    const [px, py] = toPt(e.clientX, e.clientY);

    if (activeTool === "text") {
      onAddText(pageIndex, px, py);
      return;
    }

    if (activeTool === "date") {
      onAddDate?.(pageIndex, px, py);
      return;
    }

    if (activeTool === "comment") {
      const contents = window.prompt("Enter comment text:", "Review note");
      if (contents !== null && contents.trim() !== "") {
        onAddAnnotation({
          id: `ann_${Date.now()}`,
          page_index: pageIndex,
          is_existing: false,
          deleted: false,
          kind: "comment",
          bbox: [px, py, px + 22, py + 22],
          color: annotColor,
          contents,
          stroke_width: 2,
          points: [],
        });
      }
      return;
    }

    if (
      activeTool === "shape" ||
      activeTool === "whiteout" ||
      activeTool === "erase" ||
      activeTool === "blackout" ||
      activeTool === "check" ||
      activeTool === "cross" ||
      activeTool === "circle" ||
      activeTool === "highlight" ||
      activeTool === "underline" ||
      activeTool === "strikeout" ||
      activeTool === "link" ||
      activeTool === "form" ||
      activeTool === "draw"
    ) {
      onSelectItem(null, null);
      setDrawDraft({
        startX: px,
        startY: py,
        curX: px,
        curY: py,
        points: [[px, py]],
      });
    } else {
      onSelectItem(null, null);
    }
  };

  useEffect(() => {
    if (!drawDraft) return;
    const onMove = (e: PointerEvent) => {
      if (!pageWrapRef.current) return;
      const [px, py] = toPt(e.clientX, e.clientY);
      setDrawDraft((prev) =>
        prev
          ? {
              ...prev,
              curX: px,
              curY: py,
              points: activeTool === "draw" ? [...prev.points, [px, py]] : prev.points,
            }
          : null
      );
    };
    const onUp = () => {
      setDrawDraft((d) => {
        if (!d) return null;
        const x0 = Math.min(d.startX, d.curX);
        const y0 = Math.min(d.startY, d.curY);
        const x1 = Math.max(d.startX, d.curX);
        const y1 = Math.max(d.startY, d.curY);
        const w = x1 - x0;
        const h = y1 - y0;

        if (activeTool === "draw" && d.points.length >= 2) {
          onAddAnnotation({
            id: `ink_${Date.now()}`,
            page_index: pageIndex,
            is_existing: false,
            deleted: false,
            kind: "ink",
            bbox: [x0, y0, x1, y1],
            color: annotColor,
            contents: "",
            stroke_width: 2.5,
            points: d.points,
          });
          return null;
        }

        if (activeTool === "check" || activeTool === "cross" || activeTool === "circle") {
          const box: [number, number, number, number] =
            w < 6 && h < 6
              ? [
                  Math.max(2, d.startX - (activeTool === "circle" ? 13 : 9)),
                  Math.max(2, d.startY - 9),
                  Math.min(pageState.width - 2, d.startX + (activeTool === "circle" ? 13 : 9)),
                  Math.min(pageState.height - 2, d.startY + 9),
                ]
              : [x0, y0, x1, y1];
          onAddShape({
            id: `mrk_${Date.now()}`,
            page_index: pageIndex,
            kind: activeTool,
            bbox: box,
            stroke_color: activeTool === "check" ? "#059669" : activeTool === "cross" ? "#dc2626" : "#4f46e5",
            fill_color: null,
            stroke_width: 2.2,
            opacity: 1,
          });
          return null;
        }

        if (w < 4 && h < 4 && activeTool !== "form") return null;

        if (activeTool === "whiteout" || activeTool === "erase" || activeTool === "blackout") {
          const kind = activeTool === "blackout" ? "blackout" : activeTool === "erase" ? "erase" : "whiteout";
          onAddShape({
            id: `${kind}_${Date.now()}`,
            page_index: pageIndex,
            kind,
            bbox: [x0, y0, x1, y1],
            stroke_color: kind === "blackout" ? "#000000" : "#ffffff",
            fill_color: kind === "blackout" ? "#000000" : "#ffffff",
            stroke_width: 0,
            opacity: 1,
          });
        } else if (activeTool === "shape") {
          const bbox: [number, number, number, number] =
            activeShapeKind === "line" || activeShapeKind === "arrow"
              ? [d.startX, d.startY, d.curX, d.curY]
              : [x0, y0, x1, y1];
          onAddShape({
            id: `shp_${Date.now()}`,
            page_index: pageIndex,
            kind: activeShapeKind,
            bbox,
            stroke_color: "#4f46e5",
            fill_color: null,
            stroke_width: 2,
            opacity: 1,
          });
        } else if (activeTool === "highlight" || activeTool === "underline" || activeTool === "strikeout") {
          onAddAnnotation({
            id: `ann_${Date.now()}`,
            page_index: pageIndex,
            is_existing: false,
            deleted: false,
            kind: activeTool,
            bbox: [x0, y0, x1, Math.max(y0 + 10, y1)],
            color: annotColor,
            contents: "",
            stroke_width: 2,
            points: [],
          });
        } else if (activeTool === "link") {
          const url = window.prompt("Enter link URL (or page number like #2):", "https://");
          if (url && url.trim()) {
            const trimmed = url.trim();
            const isPage = /^#\d+$/.test(trimmed);
            onAddLink({
              id: `lnk_${Date.now()}`,
              page_index: pageIndex,
              is_existing: false,
              deleted: false,
              modified: false,
              bbox: [x0, y0, Math.max(x0 + 30, x1), Math.max(y0 + 16, y1)],
              orig_bbox: null,
              kind: isPage ? "goto" : "uri",
              uri: isPage ? "" : trimmed,
              target_page: isPage ? parseInt(trimmed.slice(1), 10) : 1,
            });
          }
        } else if (activeTool === "form") {
          const fw = Math.max(activeFormKind === "checkbox" ? 18 : 140, w);
          const fh = Math.max(activeFormKind === "textarea" ? 60 : 22, h);
          onAddFormField({
            id: `ff_${Date.now()}`,
            page_index: pageIndex,
            is_existing: false,
            deleted: false,
            modified: false,
            field_name: `field_${Date.now().toString().slice(-4)}`,
            kind: activeFormKind,
            bbox: [x0, y0, x0 + fw, y0 + fh],
            value: "",
            checked: false,
            options: ["Option 1", "Option 2", "Option 3"],
            font_size: 11,
            color: "#000000",
          });
        }
        return null;
      });
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [drawDraft !== null, activeTool, activeShapeKind, activeFormKind, annotColor, pageIndex]);

  // Dragging existing/new text box with per-line alignment snapping & live rulers
  const startTextDrag = (item: EditableTextState, e: React.PointerEvent) => {
    e.stopPropagation();
    e.preventDefault();
    const startClientX = e.clientX;
    const startClientY = e.clientY;
    const origBbox = [...item.bbox] as [number, number, number, number];
    const origOrigin = [...item.origin] as [number, number];
    const baselineOffset = origOrigin[1] - origBbox[1];
    let didSnapshot = false;

    const onMove = (ev: PointerEvent) => {
      if (!didSnapshot) {
        if (Math.hypot(ev.clientX - startClientX, ev.clientY - startClientY) < 1.5) return;
        didSnapshot = true;
        onSnapshotUndo("Move text");
      }
      const dxPt = (ev.clientX - startClientX) / scale;
      const dyPt = (ev.clientY - startClientY) / scale;
      const w = origBbox[2] - origBbox[0];
      const h = origBbox[3] - origBbox[1];
      const snapped = computeSnapAndReferenceGuides({
        proposedBox: [origBbox[0] + dxPt, origBbox[1] + dyPt, origBbox[0] + dxPt + w, origBbox[1] + dyPt + h],
        baselineOffset,
        pageWidth: pageState.width,
        pageHeight: pageState.height,
        texts: pageTexts,
        images: pageImages,
        shapes: pageShapes,
        tables: pageState.tables || [],
        excludeId: item.id,
      });
      setDragGuides(snapped.guides);

      onUpdateText(
        item.id,
        {
          bbox: [snapped.x0, snapped.y0, snapped.x0 + w, snapped.y0 + h],
          origin: [
            origOrigin[0] + (snapped.x0 - origBbox[0]),
            origOrigin[1] + (snapped.y0 - origBbox[1]),
          ],
          modified: true,
        },
        false
      );
    };
    const onUp = () => {
      setDragGuides(null);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  // Resizing text box width
  const startTextWidthResize = (item: EditableTextState, e: React.PointerEvent) => {
    e.stopPropagation();
    e.preventDefault();
    onSnapshotUndo("Resize text box");
    const startX = e.clientX;
    const origBbox = [...item.bbox] as [number, number, number, number];
    const onMove = (ev: PointerEvent) => {
      const dxPt = (ev.clientX - startX) / scale;
      const maxRight = item.cell_bbox
        ? Math.min(pageState.width - 2, item.cell_bbox[2])
        : pageState.width - 2;
      const minRight = Math.min(maxRight, origBbox[0] + 24);
      const newX1 = Math.max(minRight, Math.min(maxRight, origBbox[2] + dxPt));
      onUpdateText(item.id, { bbox: [origBbox[0], origBbox[1], newX1, origBbox[3]], modified: true }, false);
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  // Dragging / Resizing images with snap guides & live rulers
  const startImageDrag = (
    im: EditableImageState,
    mode: "move" | "nw" | "ne" | "sw" | "se",
    e: React.PointerEvent
  ) => {
    e.stopPropagation();
    e.preventDefault();
    const startX = e.clientX;
    const startY = e.clientY;
    const ob = [...im.bbox] as [number, number, number, number];
    const aspect = Math.max(0.1, (ob[2] - ob[0]) / Math.max(1, ob[3] - ob[1]));
    let didSnapshot = false;

    const onMove = (ev: PointerEvent) => {
      if (!didSnapshot) {
        if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < 1.5) return;
        didSnapshot = true;
        onSnapshotUndo(mode === "move" ? "Move image" : "Resize image");
      }
      const dx = (ev.clientX - startX) / scale;
      const dy = (ev.clientY - startY) / scale;
      let [x0, y0, x1, y1] = ob;
      if (mode === "move") {
        const w = ob[2] - ob[0];
        const h = ob[3] - ob[1];
        const snapped = computeSnapAndReferenceGuides({
          proposedBox: [ob[0] + dx, ob[1] + dy, ob[0] + dx + w, ob[1] + dy + h],
          pageWidth: pageState.width,
          pageHeight: pageState.height,
          texts: pageTexts,
          images: pageImages,
          shapes: pageShapes,
          tables: pageState.tables || [],
          excludeId: im.id,
        });
        x0 = snapped.x0;
        y0 = snapped.y0;
        x1 = x0 + w;
        y1 = y0 + h;
        setDragGuides(snapped.guides);
      } else {
        if (mode === "se") {
          const nw = Math.max(16, ob[2] - ob[0] + dx);
          x1 = ob[0] + nw;
          y1 = ev.shiftKey ? ob[1] + Math.max(16, ob[3] - ob[1] + dy) : ob[1] + nw / aspect;
        } else if (mode === "nw") {
          const nw = Math.max(16, ob[2] - ob[0] - dx);
          x0 = ob[2] - nw;
          y0 = ev.shiftKey ? ob[1] + dy : ob[3] - nw / aspect;
        } else if (mode === "ne") {
          const nw = Math.max(16, ob[2] - ob[0] + dx);
          x1 = ob[0] + nw;
          y0 = ev.shiftKey ? ob[1] + dy : ob[3] - nw / aspect;
        } else if (mode === "sw") {
          const nw = Math.max(16, ob[2] - ob[0] - dx);
          x0 = ob[2] - nw;
          y1 = ev.shiftKey ? ob[3] + dy : ob[1] + nw / aspect;
        }
        setDragGuides({
          active: true,
          box: [x0, y0, x1, y1],
          xGuides: [],
          yGuides: [],
          peerLineYs: [],
        });
      }
      onUpdateImage(im.id, { bbox: [x0, y0, x1, y1], modified: true }, false);
    };
    const onUp = () => {
      setDragGuides(null);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  // Dragging shapes, marks, whiteouts & redactions with per-line snap guides & rulers
  const startShapeDrag = (shp: EditableShapeState, e: React.PointerEvent) => {
    e.stopPropagation();
    onSelectItem(shp.id, null);
    const startX = e.clientX;
    const startY = e.clientY;
    const ob = [...shp.bbox] as [number, number, number, number];
    const minXOrig = Math.min(ob[0], ob[2]);
    const minYOrig = Math.min(ob[1], ob[3]);
    const bw = Math.max(2, Math.abs(ob[2] - ob[0]));
    const bh = Math.max(2, Math.abs(ob[3] - ob[1]));
    let didSnapshot = false;

    const onMove = (ev: PointerEvent) => {
      if (!didSnapshot) {
        if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < 1.5) return;
        didSnapshot = true;
        onSnapshotUndo(`Move ${shp.kind}`);
      }
      const dxPt = (ev.clientX - startX) / scale;
      const dyPt = (ev.clientY - startY) / scale;
      const snapped = computeSnapAndReferenceGuides({
        proposedBox: [minXOrig + dxPt, minYOrig + dyPt, minXOrig + dxPt + bw, minYOrig + dyPt + bh],
        pageWidth: pageState.width,
        pageHeight: pageState.height,
        texts: pageTexts,
        images: pageImages,
        shapes: pageShapes,
        tables: pageState.tables || [],
        excludeId: shp.id,
      });
      const shiftX = snapped.x0 - minXOrig;
      const shiftY = snapped.y0 - minYOrig;
      setDragGuides(snapped.guides);
      onUpdateShape(
        shp.id,
        { bbox: [ob[0] + shiftX, ob[1] + shiftY, ob[2] + shiftX, ob[3] + shiftY] },
        false
      );
    };
    const onUp = () => {
      setDragGuides(null);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  return (
    <div
      className="page-container"
      ref={(el) => registerPageRef(pageIndex, el)}
      style={{ width: pageWidthPx }}
    >
      {/* Page Above Header */}
      <div className="page-above">
        <div className="page-side">
          <span className="page-number-label">{pageIndex + 1}</span>
          <div className="page-tools-menu">
            <button
              type="button"
              disabled={totalPages <= 1}
              title="Delete page"
              onClick={() => onPageDelete(pageIndex)}
            >
              <Trash2 size={13} />
            </button>
            <button
              type="button"
              title="Zoom in"
              onClick={() => onChangeZoom(Math.min(2.5, Number((zoom + 0.15).toFixed(2))))}
            >
              <ZoomIn size={13} />
            </button>
            <button
              type="button"
              title="Zoom out"
              onClick={() => onChangeZoom(Math.max(0.5, Number((zoom - 0.15).toFixed(2))))}
            >
              <ZoomOut size={13} />
            </button>
            <button
              type="button"
              title="Rotate left"
              onClick={() => onPageRotate(pageIndex, -90)}
            >
              <RotateCcw size={13} />
            </button>
            <button
              type="button"
              title="Rotate right"
              onClick={() => onPageRotate(pageIndex, 90)}
            >
              <RotateCw size={13} />
            </button>
          </div>
        </div>

        <button
          type="button"
          className="insert-page-btn"
          onClick={() => onPageInsertBlank(pageIndex)}
        >
          <PlusCircle size={13} /> Insert page here
        </button>
      </div>

      {/* Main Page Surface */}
      <div
        ref={pageWrapRef}
        className="page-wrap"
        style={{
          width: pageWidthPx,
          height: pageHeightPx,
          touchAction:
            activeTool === "draw" ||
            activeTool === "shape" ||
            activeTool === "erase" ||
            activeTool === "blackout" ||
            activeTool === "whiteout" ||
            activeTool === "highlight" ||
            activeTool === "underline" ||
            activeTool === "strikeout"
              ? "none"
              : "pan-x pan-y",
          cursor:
            activeTool === "text"
              ? "text"
              : activeTool === "delete-existing-image"
              ? "pointer"
              : "crosshair",
        }}
        onPointerDown={handleCanvasMouseDown}
      >
        {bgSrc && (
          <img
            src={bgSrc}
            alt={`Page ${pageIndex + 1}`}
            className="page-base-img"
            style={{
              transform: pageState.rotation_delta
                ? `rotate(${pageState.rotation_delta}deg)`
                : undefined,
            }}
          />
        )}

        {/* Watermark Live Preview Overlay */}
        {watermark &&
          watermark.text.trim() !== "" &&
          (watermark.scope === "all" || watermark.page_index === pageIndex) && (
            <div
              style={{
                position: "absolute",
                inset: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                pointerEvents: "none",
                zIndex: 14,
                overflow: "hidden",
              }}
            >
              <span
                style={{
                  color: watermark.color,
                  opacity: watermark.opacity,
                  fontSize: watermark.font_size * scale,
                  fontWeight: 700,
                  letterSpacing: "0.06em",
                  transform: `rotate(${watermark.rotation}deg)`,
                  userSelect: "none",
                  whiteSpace: "nowrap",
                }}
              >
                {watermark.text}
              </span>
            </div>
          )}

        {/* Live PDF Ruler & Per-Line Reference Overlay (visible while moving/resizing) */}
        {dragGuides && dragGuides.active && (
          <div className="drag-ruler-overlay" aria-hidden="true">
            {/* Top Horizontal PDF Ruler */}
            <div className="pdf-ruler-top">
              {Array.from({ length: Math.floor(pageState.width / 18) + 1 }).map((_, idx) => {
                const pt = idx * 18;
                const major = pt % 72 === 0;
                return (
                  <div
                    key={`tx-${pt}`}
                    className={`ruler-tick-x ${major ? "major" : ""}`}
                    style={{ left: pt * scale }}
                  >
                    {major && pt > 0 && <span className="ruler-label-x">{pt}</span>}
                  </div>
                );
              })}
              <div
                className="ruler-span-x"
                style={{
                  left: Math.max(0, dragGuides.box[0] * scale),
                  width: Math.max(2, (dragGuides.box[2] - dragGuides.box[0]) * scale),
                }}
              />
              <div
                className="ruler-readout-pill"
                style={{
                  left: Math.min(
                    Math.max(24, pageWidthPx - 115),
                    Math.max(24, dragGuides.box[0] * scale)
                  ),
                }}
              >
                x:{Math.round(dragGuides.box[0])}pt · w:{Math.round(dragGuides.box[2] - dragGuides.box[0])}
              </div>
            </div>

            {/* Left Vertical PDF Ruler */}
            <div className="pdf-ruler-left">
              {Array.from({ length: Math.floor(pageState.height / 18) + 1 }).map((_, idx) => {
                const pt = idx * 18;
                const major = pt % 72 === 0;
                return (
                  <div
                    key={`ty-${pt}`}
                    className={`ruler-tick-y ${major ? "major" : ""}`}
                    style={{ top: pt * scale }}
                  >
                    {major && pt >= 72 && <span className="ruler-label-y">{pt}</span>}
                  </div>
                );
              })}
              <div
                className="ruler-span-y"
                style={{
                  top: Math.max(0, dragGuides.box[1] * scale),
                  height: Math.max(2, (dragGuides.box[3] - dragGuides.box[1]) * scale),
                }}
              />
              {dragGuides.baselineY !== undefined && (
                <div
                  className="ruler-baseline-tick"
                  style={{ top: dragGuides.baselineY * scale }}
                />
              )}
            </div>

            {/* Subtle Nearby Per-Line Baseline Reference Rules */}
            {dragGuides.peerLineYs.map((py, i) => (
              <div
                key={`peer-${i}`}
                className="peer-line-guide"
                style={{ top: py * scale }}
              >
                <span className="peer-line-tag">{Math.round(py)}pt</span>
              </div>
            ))}

            {/* Active Dragged Object Edge & Baseline Projections */}
            <div
              className="active-line-guide-h"
              style={{ top: dragGuides.box[1] * scale }}
            />
            {dragGuides.baselineY !== undefined && (
              <div
                className="active-baseline-guide-h"
                style={{ top: dragGuides.baselineY * scale }}
              >
                <span className="guide-pill baseline">
                  Baseline {Math.round(dragGuides.baselineY)}pt
                </span>
              </div>
            )}

            {/* Matched Horizontal Snap Guide Lines */}
            {dragGuides.yGuides.map((g, i) => (
              <div
                key={`yg-${i}`}
                className={`snap-guide-h ${g.kind === "baseline" ? "baseline" : ""}`}
                style={{ top: g.pos * scale }}
              >
                <span className={`guide-pill ${g.kind === "baseline" ? "baseline" : ""}`}>
                  {g.label}
                </span>
              </div>
            ))}

            {/* Matched Vertical Snap Guide Lines */}
            {dragGuides.xGuides.map((g, i) => (
              <div
                key={`xg-${i}`}
                className="snap-guide-v"
                style={{ left: g.pos * scale }}
              >
                <span className="guide-pill vertical">{g.label}</span>
              </div>
            ))}
          </div>
        )}

        {/* Table Cell Boundaries Layer */}
        {pageState.tables && pageState.tables.length > 0 && (
          <div className="overlay-layer" style={{ pointerEvents: "none", zIndex: 7 }}>
            {pageState.tables.map((tbl) =>
              tbl.cells.map((cell) => {
                const isCellActive = selectedTextItem?.cell_id === cell.cell_id;
                const cellTexts = pageTexts.filter((pt) => pt.cell_id === cell.cell_id);
                const cLeft = Math.max(0, cell.bbox[0] * scale);
                const cTop = Math.max(0, cell.bbox[1] * scale);
                const cW = Math.max(8, (cell.bbox[2] - cell.bbox[0]) * scale);
                const cH = Math.max(8, (cell.bbox[3] - cell.bbox[1]) * scale);
                return (
                  <div
                    key={cell.cell_id}
                    data-interactive="true"
                    className={`table-cell-outline ${isCellActive ? "active-cell" : ""}`}
                    title={`Cell R${cell.row_index + 1}·C${cell.col_index + 1}`}
                    style={{
                      left: cLeft,
                      top: cTop,
                      width: cW,
                      height: cH,
                      pointerEvents:
                        activeTool === "text" && cellTexts.length === 1 ? "auto" : "none",
                    }}
                    onMouseDown={(e) => {
                      if (activeTool === "text" && cellTexts.length === 1) {
                        e.stopPropagation();
                        onSelectItem(cellTexts[0].id, cellTexts[0].id);
                      }
                    }}
                  />
                );
              })
            )}
          </div>
        )}

        {/* Images Layer */}
        <div className="overlay-layer">
          {pageImages.map((im) => {
            const isSel = selectedId === im.id;
            const left = im.bbox[0] * scale;
            const top = im.bbox[1] * scale;
            const width = Math.max(8, (im.bbox[2] - im.bbox[0]) * scale);
            const height = Math.max(8, (im.bbox[3] - im.bbox[1]) * scale);
            const imgSrc =
              im.image_data_b64 ||
              (im.xref ? getExtractedImageUrl(docModel.doc_id, im.xref) : "");

            return (
              <div
                key={im.id}
                data-interactive="true"
                className={`image-box ${isSel ? "selected" : ""} ${
                  activeTool === "delete-existing-image" ? "delete-hover" : ""
                }`}
                style={{ left, top, width, height, touchAction: "none" }}
                onPointerDown={(e) => {
                  if (activeTool === "delete-existing-image") {
                    e.stopPropagation();
                    onDeleteImage(im.id);
                    return;
                  }
                  onSelectItem(im.id, null);
                  startImageDrag(im, "move", e);
                }}
              >
                {(!im.is_existing || im.modified || im.replaced) && imgSrc && (
                  <img
                    src={imgSrc}
                    alt=""
                    style={{
                      width: "100%",
                      height: "100%",
                      display: "block",
                      pointerEvents: "none",
                      transform: im.rotation ? `rotate(${im.rotation}deg)` : undefined,
                    }}
                  />
                )}

                {isSel && (
                  <>
                    {(["nw", "ne", "sw", "se"] as const).map((corner) => (
                      <div
                        key={corner}
                        className="resize-dot"
                        style={{
                          top: corner.includes("n") ? -5 : undefined,
                          bottom: corner.includes("s") ? -5 : undefined,
                          left: corner.includes("w") ? -5 : undefined,
                          right: corner.includes("e") ? -5 : undefined,
                          cursor:
                            corner === "nw" || corner === "se" ? "nwse-resize" : "nesw-resize",
                          touchAction: "none",
                        }}
                        onPointerDown={(e) => startImageDrag(im, corner, e)}
                      />
                    ))}
                  </>
                )}
              </div>
            );
          })}
        </div>

        {/* Shapes & Whiteout SVG Layer */}
        <svg
          className="overlay-layer"
          width={pageWidthPx}
          height={pageHeightPx}
          style={{ pointerEvents: "none" }}
        >
          {pageShapes.map((s) => {
            if (s.kind === "whiteout" || s.kind === "erase" || s.kind === "blackout") {
              const isBlack = s.kind === "blackout";
              return (
                <rect
                  key={s.id}
                  data-interactive="true"
                  x={s.bbox[0] * scale}
                  y={s.bbox[1] * scale}
                  width={Math.max(2, (s.bbox[2] - s.bbox[0]) * scale)}
                  height={Math.max(2, (s.bbox[3] - s.bbox[1]) * scale)}
                  fill={isBlack ? "#000000" : "#ffffff"}
                  stroke={selectedId === s.id ? "#4f46e5" : isBlack ? "#1e293b" : "#cbd5e1"}
                  strokeDasharray={selectedId === s.id ? "none" : "3 2"}
                  strokeWidth={selectedId === s.id ? 1.8 : 0.8}
                  style={{ pointerEvents: "all", cursor: "move", touchAction: "none" }}
                  onPointerDown={(e) => startShapeDrag(s, e)}
                />
              );
            }
            if (s.kind === "check") {
              const bx = s.bbox[0] * scale;
              const by = s.bbox[1] * scale;
              const bw = Math.max(8, (s.bbox[2] - s.bbox[0]) * scale);
              const bh = Math.max(8, (s.bbox[3] - s.bbox[1]) * scale);
              const pts = `${bx + 0.16 * bw},${by + 0.54 * bh} ${bx + 0.40 * bw},${by + 0.80 * bh} ${bx + 0.86 * bw},${by + 0.22 * bh}`;
              return (
                <polyline
                  key={s.id}
                  data-interactive="true"
                  points={pts}
                  fill="none"
                  stroke={s.stroke_color}
                  strokeWidth={Math.max(1.8, s.stroke_width * scale)}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  style={{ pointerEvents: "all", cursor: "move", touchAction: "none" }}
                  onPointerDown={(e) => startShapeDrag(s, e)}
                />
              );
            }
            if (s.kind === "cross") {
              const bx = s.bbox[0] * scale;
              const by = s.bbox[1] * scale;
              const bw = Math.max(8, (s.bbox[2] - s.bbox[0]) * scale);
              const bh = Math.max(8, (s.bbox[3] - s.bbox[1]) * scale);
              return (
                <g
                  key={s.id}
                  data-interactive="true"
                  style={{ pointerEvents: "all", cursor: "move", touchAction: "none" }}
                  onPointerDown={(e) => startShapeDrag(s, e)}
                >
                  <line
                    x1={bx + 0.2 * bw}
                    y1={by + 0.2 * bh}
                    x2={bx + 0.8 * bw}
                    y2={by + 0.8 * bh}
                    stroke={s.stroke_color}
                    strokeWidth={Math.max(1.8, s.stroke_width * scale)}
                    strokeLinecap="round"
                  />
                  <line
                    x1={bx + 0.8 * bw}
                    y1={by + 0.2 * bh}
                    x2={bx + 0.2 * bw}
                    y2={by + 0.8 * bh}
                    stroke={s.stroke_color}
                    strokeWidth={Math.max(1.8, s.stroke_width * scale)}
                    strokeLinecap="round"
                  />
                </g>
              );
            }
            if (s.kind === "rectangle") {
              return (
                <rect
                  key={s.id}
                  data-interactive="true"
                  x={s.bbox[0] * scale}
                  y={s.bbox[1] * scale}
                  width={Math.max(2, (s.bbox[2] - s.bbox[0]) * scale)}
                  height={Math.max(2, (s.bbox[3] - s.bbox[1]) * scale)}
                  stroke={s.stroke_color}
                  fill={s.fill_color || "transparent"}
                  strokeWidth={s.stroke_width * scale}
                  style={{ pointerEvents: "all", cursor: "move", touchAction: "none" }}
                  onPointerDown={(e) => startShapeDrag(s, e)}
                />
              );
            }
            if (s.kind === "ellipse" || s.kind === "circle") {
              const cx = ((s.bbox[0] + s.bbox[2]) / 2) * scale;
              const cy = ((s.bbox[1] + s.bbox[3]) / 2) * scale;
              const rx = Math.max(1, ((s.bbox[2] - s.bbox[0]) / 2) * scale);
              const ry = Math.max(1, ((s.bbox[3] - s.bbox[1]) / 2) * scale);
              return (
                <ellipse
                  key={s.id}
                  data-interactive="true"
                  cx={cx}
                  cy={cy}
                  rx={rx}
                  ry={ry}
                  stroke={s.stroke_color}
                  fill={s.fill_color || "transparent"}
                  strokeWidth={s.stroke_width * scale}
                  style={{ pointerEvents: "all", cursor: "move", touchAction: "none" }}
                  onPointerDown={(e) => startShapeDrag(s, e)}
                />
              );
            }
            const [x1, y1, x2, y2] = s.bbox.map((v) => v * scale);
            return (
              <g
                key={s.id}
                data-interactive="true"
                style={{ pointerEvents: "auto", cursor: "pointer" }}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectItem(s.id, null);
                }}
              >
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke={s.stroke_color}
                  strokeWidth={s.stroke_width * scale}
                />
                {s.kind === "arrow" && (
                  <polygon
                    points={(() => {
                      const ang = Math.atan2(y2 - y1, x2 - x1);
                      const hl = Math.max(10, s.stroke_width * scale * 4.5);
                      const a1 = ang + Math.PI * 0.82;
                      const a2 = ang - Math.PI * 0.82;
                      return `${x2},${y2} ${x2 + hl * Math.cos(a1)},${y2 + hl * Math.sin(a1)} ${
                        x2 + hl * Math.cos(a2)
                      },${y2 + hl * Math.sin(a2)}`;
                    })()}
                    fill={s.stroke_color}
                  />
                )}
              </g>
            );
          })}

          {/* Annotations (Highlight / Underline / Strikeout / Ink) */}
          {showAnnotations &&
            pageAnnotations.map((a) => {
              if (a.kind === "ink" && a.points.length >= 2) {
                const pts = a.points.map(([px, py]) => `${px * scale},${py * scale}`).join(" ");
                return (
                  <polyline
                    key={a.id}
                    data-interactive="true"
                    points={pts}
                    fill="none"
                    stroke={a.color}
                    strokeWidth={a.stroke_width * scale}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    style={{ pointerEvents: "auto", cursor: "pointer" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      if (window.confirm("Delete this drawing?")) onDeleteAnnotation(a.id);
                    }}
                  />
                );
              }
              if (a.kind === "highlight" && !a.is_existing) {
                return (
                  <rect
                    key={a.id}
                    data-interactive="true"
                    x={a.bbox[0] * scale}
                    y={a.bbox[1] * scale}
                    width={Math.max(4, (a.bbox[2] - a.bbox[0]) * scale)}
                    height={Math.max(8, (a.bbox[3] - a.bbox[1]) * scale)}
                    fill={a.color}
                    fillOpacity={0.38}
                    style={{ pointerEvents: "auto", cursor: "pointer" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      if (window.confirm("Delete this highlight?")) onDeleteAnnotation(a.id);
                    }}
                  />
                );
              }
              if ((a.kind === "underline" || a.kind === "strikeout") && !a.is_existing) {
                const y = a.kind === "underline" ? a.bbox[3] * scale : ((a.bbox[1] + a.bbox[3]) / 2) * scale;
                return (
                  <line
                    key={a.id}
                    data-interactive="true"
                    x1={a.bbox[0] * scale}
                    y1={y}
                    x2={a.bbox[2] * scale}
                    y2={y}
                    stroke={a.color}
                    strokeWidth={2 * scale}
                    style={{ pointerEvents: "auto", cursor: "pointer" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      if (window.confirm(`Delete this ${a.kind}?`)) onDeleteAnnotation(a.id);
                    }}
                  />
                );
              }
              return null;
            })}

          {/* Draft preview while dragging */}
          {drawDraft && activeTool === "draw" && drawDraft.points.length >= 2 && (
            <polyline
              points={drawDraft.points.map(([px, py]) => `${px * scale},${py * scale}`).join(" ")}
              fill="none"
              stroke={annotColor}
              strokeWidth={2.5 * scale}
              strokeLinecap="round"
            />
          )}
          {drawDraft && activeTool !== "draw" && (
            <rect
              x={Math.min(drawDraft.startX, drawDraft.curX) * scale}
              y={Math.min(drawDraft.startY, drawDraft.curY) * scale}
              width={Math.abs(drawDraft.curX - drawDraft.startX) * scale}
              height={Math.abs(drawDraft.curY - drawDraft.startY) * scale}
              fill="rgba(79, 70, 229, 0.12)"
              stroke="#4f46e5"
              strokeDasharray="4 2"
              strokeWidth={1.5}
            />
          )}
        </svg>

        {/* Links Layer */}
        <div className="overlay-layer" style={{ pointerEvents: "none" }}>
          {pageLinks.map((lk) => (
            <div
              key={lk.id}
              data-interactive="true"
              title={lk.kind === "uri" ? lk.uri : `Page ${lk.target_page}`}
              style={{
                position: "absolute",
                left: lk.bbox[0] * scale,
                top: lk.bbox[1] * scale,
                width: Math.max(16, (lk.bbox[2] - lk.bbox[0]) * scale),
                height: Math.max(12, (lk.bbox[3] - lk.bbox[1]) * scale),
                border: "1.5px dashed #4f46e5",
                background: "rgba(79, 70, 229, 0.08)",
                pointerEvents: activeTool === "link" ? "auto" : "none",
                cursor: "pointer",
                display: "flex",
                alignItems: "flex-start",
                justifyContent: "flex-end",
              }}
              onClick={(e) => {
                e.stopPropagation();
                if (window.confirm(`Delete link (${lk.uri || `Page ${lk.target_page}`})?`)) {
                  onDeleteLink(lk.id);
                }
              }}
            >
              {activeTool === "link" && (
                <span style={{ background: "#4f46e5", color: "#fff", padding: "1px 3px", fontSize: 10 }}>
                  <Link2 size={10} />
                </span>
              )}
            </div>
          ))}
        </div>

        {/* Form Fields Layer */}
        <div className="overlay-layer" style={{ pointerEvents: "none" }}>
          {pageForms.map((ff) => (
            <div
              key={ff.id}
              data-interactive="true"
              style={{
                position: "absolute",
                left: ff.bbox[0] * scale,
                top: ff.bbox[1] * scale,
                width: Math.max(18, (ff.bbox[2] - ff.bbox[0]) * scale),
                height: Math.max(18, (ff.bbox[3] - ff.bbox[1]) * scale),
                background: "rgba(219, 234, 254, 0.55)",
                border: "1px solid #60a5fa",
                pointerEvents: "auto",
                display: "flex",
                alignItems: "center",
              }}
            >
              {ff.kind === "checkbox" ? (
                <input
                  type="checkbox"
                  checked={ff.checked}
                  onChange={(e) =>
                    onUpdateFormField(ff.id, { checked: e.target.checked, modified: true })
                  }
                  style={{ width: "100%", height: "100%", margin: 0, cursor: "pointer" }}
                />
              ) : ff.kind === "dropdown" ? (
                <select
                  value={ff.value}
                  onChange={(e) =>
                    onUpdateFormField(ff.id, { value: e.target.value, modified: true })
                  }
                  style={{
                    width: "100%",
                    height: "100%",
                    border: "none",
                    background: "transparent",
                    fontSize: ff.font_size * scale,
                  }}
                >
                  {ff.options.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={ff.value}
                  placeholder={ff.field_name}
                  onChange={(e) =>
                    onUpdateFormField(ff.id, { value: e.target.value, modified: true })
                  }
                  style={{
                    width: "100%",
                    height: "100%",
                    border: "none",
                    background: "transparent",
                    padding: "0 4px",
                    fontSize: ff.font_size * scale,
                    outline: "none",
                  }}
                />
              )}
              {activeTool === "form" && (
                <button
                  type="button"
                  title="Delete field"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteFormField(ff.id);
                  }}
                  style={{
                    position: "absolute",
                    top: -16,
                    right: 0,
                    background: "#dc2626",
                    color: "#fff",
                    border: "none",
                    fontSize: 10,
                    padding: "1px 4px",
                    cursor: "pointer",
                  }}
                >
                  ×
                </button>
              )}
            </div>
          ))}
        </div>

        {/* Comments Pins */}
        {showAnnotations &&
          pageAnnotations
            .filter((a) => a.kind === "comment")
            .map((c) => (
              <div
                key={c.id}
                data-interactive="true"
                title={c.contents}
                style={{
                  position: "absolute",
                  left: c.bbox[0] * scale,
                  top: c.bbox[1] * scale,
                  width: 24,
                  height: 24,
                  borderRadius: 6,
                  background: c.color,
                  color: "#fff",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  boxShadow: "0 2px 6px rgba(0,0,0,0.2)",
                  cursor: "pointer",
                  zIndex: 18,
                }}
                onClick={(e) => {
                  e.stopPropagation();
                  if (window.confirm(`Comment: "${c.contents}"\n\nDelete this comment?`)) {
                    onDeleteAnnotation(c.id);
                  }
                }}
              >
                <MessageSquare size={14} />
              </div>
            ))}

        {/* Text Layer (Existing + OCR + Newly Added Text) */}
        <div className="overlay-layer" style={{ pointerEvents: "none" }}>
          {pageTexts.map((t) => {
            const isSelected = selectedId === t.id;
            const isEditing = editingTextId === t.id;
            const showRenderedOverlay = !t.is_existing || t.modified || isEditing;

            const siblingCount = t.cell_id ? cellTextCounts.get(t.cell_id) ?? 1 : 1;
            const layout = computeTextBoxLayout(
              t,
              siblingCount,
              isEditing,
              pageState.width,
              pageState.height
            );
            const boxX0 = layout.x0;
            const boxY0 = layout.y0;
            const boxX1 = layout.x1;
            const boxY1 = layout.y1;
            const inCell = layout.lockedToCell;
            const pad = t.cell_padding || [2.5, 4, 2.5, 4];

            const left = boxX0 * scale;
            const top = boxY0 * scale;
            const width = Math.max(18, (boxX1 - boxX0) * scale);
            const boxHeight = Math.max(layout.displayFontSizePt * scale * 1.2, (boxY1 - boxY0) * scale);
            const cellHeightLimit = inCell && t.cell_bbox
              ? Math.max(boxHeight, (t.cell_bbox[3] - t.cell_bbox[1]) * scale)
              : undefined;

            // Search highlight check
            const hasSearchMatch =
              searchQuery.trim() !== "" &&
              (searchMatchCase
                ? t.text.includes(searchQuery)
                : t.text.toLowerCase().includes(searchQuery.toLowerCase()));

            const useWordHitboxes =
              activeTool === "text" &&
              selectionMode === "word" &&
              !isEditing &&
              !t.modified &&
              t.lines.some((ln) => ln.words && ln.words.length > 1);
            const useLineHitboxes =
              activeTool === "text" &&
              selectionMode === "line" &&
              !isEditing &&
              !t.modified &&
              t.lines.length > 1;

            return (
              <div
                key={t.id}
                data-interactive="true"
                aria-label={t.text}
                data-cell-id={t.cell_id ?? undefined}
                className={`existing-text-box ${inCell ? "in-cell" : ""} ${
                  isSelected ? "selected" : ""
                } ${isEditing ? "editing" : ""} ${t.modified ? "modified" : ""}`}
                style={{
                  left,
                  top,
                  width,
                  height: inCell && (isEditing || t.modified) ? boxHeight : undefined,
                  minHeight: boxHeight,
                  maxHeight: cellHeightLimit,
                  maxWidth: Math.max(24, pageWidthPx - left - 2),
                  pointerEvents: activeTool === "text" || isSelected ? "auto" : "none",
                  fontFamily: (() => {
                    const low = (t.font_family || "").toLowerCase();
                    const generic =
                      /times|serif|georgia|cambria|garamond|palatino|baskerville/.test(low)
                        ? '"Times New Roman", "Liberation Serif", Georgia, serif'
                        : /courier|mono|consolas|menlo|monaco|fira|jetbrains/.test(low)
                        ? '"Courier New", "Liberation Mono", Consolas, monospace'
                        : 'Arial, "Liberation Sans", sans-serif';
                    return t.use_original_font && t.font_xref
                      ? `"DocFont_${t.font_xref}", "${t.font_family}", ${generic}`
                      : `"${t.font_family}", ${generic}`;
                  })(),
                  fontSynthesis: "weight style",
                  fontSize: layout.displayFontSizePt * scale,
                  fontWeight: t.bold ? 700 : 400,
                  fontStyle: t.italic ? "italic" : "normal",
                  color: showRenderedOverlay ? t.color : "transparent",
                  textAlign: t.align,
                  lineHeight: t.line_height,
                  display: inCell ? "flex" : "block",
                  flexDirection: inCell ? "column" : undefined,
                  justifyContent: inCell
                    ? t.valign === "middle"
                      ? "center"
                      : t.valign === "bottom"
                      ? "flex-end"
                      : "flex-start"
                    : undefined,
                }}
                onMouseDown={(e) => {
                  e.stopPropagation();
                  if (!isEditing) {
                    onSelectItem(t.id, t.id);
                  }
                }}
              >
                {hasSearchMatch && <div className="search-match-highlight" style={{ inset: -2 }} />}

                {/* Word-level selection hitboxes */}
                {useWordHitboxes &&
                  t.lines.map((ln, lineIdx) =>
                    ln.words.map((wd, wordIdx) => {
                      const wx0 = Math.max(0, (wd.bbox[0] - boxX0) * scale);
                      const wy0 = Math.max(0, (wd.bbox[1] - boxY0) * scale);
                      const ww = Math.max(8, (wd.bbox[2] - wd.bbox[0]) * scale);
                      const wh = Math.max(10, (wd.bbox[3] - wd.bbox[1]) * scale);
                      return (
                        <div
                          key={`w-${lineIdx}-${wordIdx}`}
                          className="word-hitbox"
                          title={`Edit word "${wd.text}"`}
                          style={{ left: wx0, top: wy0, width: ww, height: wh, zIndex: 4 }}
                          onMouseDown={(e) => {
                            e.stopPropagation();
                            if (onSplitWord) onSplitWord(t.id, lineIdx, wordIdx);
                            else onSelectItem(t.id, t.id);
                          }}
                        />
                      );
                    })
                  )}

                {/* Line-level selection hitboxes */}
                {useLineHitboxes &&
                  t.lines.map((ln, lineIdx) => {
                    const lx0 = Math.max(0, (ln.bbox[0] - boxX0) * scale);
                    const ly0 = Math.max(0, (ln.bbox[1] - boxY0) * scale);
                    const lw = Math.max(14, (ln.bbox[2] - ln.bbox[0]) * scale);
                    const lh = Math.max(12, (ln.bbox[3] - ln.bbox[1]) * scale);
                    return (
                      <div
                        key={`ln-${lineIdx}`}
                        className="word-hitbox"
                        title={`Edit line: ${ln.text}`}
                        style={{ left: lx0, top: ly0, width: lw, height: lh, zIndex: 4 }}
                        onMouseDown={(e) => {
                          e.stopPropagation();
                          if (onSplitLine) onSplitLine(t.id, lineIdx);
                          else onSelectItem(t.id, t.id);
                        }}
                      />
                    );
                  })}

                {isSelected && (
                  <>
                    <div
                      className="drag-handle-chip"
                      title="Drag to move text (snaps with line guides)"
                      style={top < 22 ? { top: "calc(100% + 2px)", touchAction: "none" } : { touchAction: "none" }}
                      onPointerDown={(e) => startTextDrag(t, e)}
                    >
                      <Move size={10} /> Move
                    </div>
                    <div
                      className="width-resize-handle"
                      title="Drag to adjust wrap width"
                      style={{ touchAction: "none" }}
                      onPointerDown={(e) => startTextWidthResize(t, e)}
                    />
                  </>
                )}

                {isEditing ? (
                  <textarea
                    autoFocus
                    className="text-textarea"
                    style={{
                      textAlign: t.align,
                      height: inCell ? "auto" : undefined,
                      minHeight: inCell ? undefined : "100%",
                      overflowY: inCell ? "auto" : "hidden",
                    }}
                    value={t.text}
                    rows={
                      inCell
                        ? Math.min(
                            Math.max(1, Math.floor((boxY1 - boxY0) / Math.max(6, layout.displayFontSizePt * t.line_height))),
                            Math.max(1, t.text.split("\n").length)
                          )
                        : Math.max(1, t.text.split("\n").length)
                    }
                    onChange={(e) => {
                      const newVal = e.target.value;
                      if (inCell) {
                        onUpdateText(t.id, { text: newVal, modified: true }, false);
                        return;
                      }
                      const lines = newVal.split("\n").length;
                      const estH = Math.max(boxHeight / scale, lines * t.font_size * t.line_height + 4);
                      const nextX1 = Math.min(pageState.width - 2, Math.max(t.bbox[2], t.bbox[0] + 60));
                      const nextY1 = Math.min(pageState.height - 2, t.bbox[1] + estH);
                      onUpdateText(
                        t.id,
                        {
                          text: newVal,
                          bbox: [t.bbox[0], t.bbox[1], nextX1, nextY1],
                          modified: true,
                        },
                        false
                      );
                    }}
                    onFocus={(e) => {
                      onSnapshotUndo("Edit text");
                      if (t.text === "Type your text") {
                        e.currentTarget.select();
                      }
                    }}
                  />
                ) : (
                  <div className="text-render-div">
                    {showRenderedOverlay ? t.text : ""}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Viewport-Anchored Floating Context Bar Portal (never overlaps content/tables or flickers) */}
        {hasFloatingBar &&
          typeof document !== "undefined" &&
          createPortal(
            <div
              ref={floatingBarRef}
              className="floating-bar-portal"
              style={{
                left: barPos.left,
                top: barPos.top,
                maxWidth: barPos.maxWidth,
                visibility: barPos.ready && barPos.visible ? "visible" : "hidden",
                opacity: barPos.ready && barPos.visible ? 1 : 0,
                pointerEvents: barPos.ready && barPos.visible ? "auto" : "none",
              }}
            >
              {selectedTextItem && (
                <FloatingTextBar
                  item={selectedTextItem}
                  documentFonts={docModel.document_fonts}
                  builtinFonts={docModel.builtin_fonts}
                  systemFonts={docModel.system_fonts}
                  style={{ maxWidth: barPos.maxWidth, flexWrap: barPos.maxWidth < 580 ? "wrap" : "nowrap" }}
                  onChange={(patch) => onUpdateText(selectedTextItem.id, patch, true, "Format text")}
                  onDuplicate={() => onDuplicateText(selectedTextItem.id)}
                  onDelete={() => onDeleteText(selectedTextItem.id)}
                />
              )}
              {selectedImageItem && (
                <FloatingImageBar
                  item={selectedImageItem}
                  style={{ maxWidth: barPos.maxWidth }}
                  onReplaceImage={(file) => onReplaceImageFile(selectedImageItem.id, file)}
                  onRotate={() =>
                    onUpdateImage(
                      selectedImageItem.id,
                      { rotation: (selectedImageItem.rotation + 90) % 360, modified: true },
                      true,
                      "Rotate image 90°"
                    )
                  }
                  onToggleRepeatAll={() =>
                    onUpdateImage(
                      selectedImageItem.id,
                      { repeat_all_pages: !selectedImageItem.repeat_all_pages },
                      true,
                      "Toggle repeat image on all pages"
                    )
                  }
                  onDuplicate={() => onDuplicateImage(selectedImageItem.id)}
                  onDelete={() => onDeleteImage(selectedImageItem.id)}
                />
              )}
              {selectedShapeItem && (
                <FloatingShapeBar
                  shape={selectedShapeItem}
                  style={{ maxWidth: barPos.maxWidth }}
                  onChange={(patch) => onUpdateShape(selectedShapeItem.id, patch)}
                  onDelete={() => onDeleteShape(selectedShapeItem.id)}
                />
              )}
            </div>,
            document.body
          )}
      </div>
    </div>
  );
};
