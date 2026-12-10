import type {
  DocumentModel,
  EditorDocumentState,
  FontCheckResponse,
  PageModel,
  SaveResult,
} from "../types/editor";

export async function uploadPdf(file: File): Promise<DocumentModel> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/documents/upload", {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail || "Upload failed");
  }
  return res.json();
}

export async function createBlankPdf(): Promise<DocumentModel> {
  const res = await fetch("/api/documents/blank", { method: "POST" });
  if (!res.ok) throw new Error("Failed to create blank document");
  return res.json();
}

export async function fetchCleanPageImage(
  docId: string,
  sourcePageIndex: number,
  dpi: number,
  hiddenTextBboxes: number[][],
  hiddenOcrBboxes: number[][],
  hiddenImages: { name: string | null; xref: number | null; orig_bbox: number[] }[]
): Promise<string> {
  if (
    hiddenTextBboxes.length === 0 &&
    hiddenOcrBboxes.length === 0 &&
    hiddenImages.length === 0
  ) {
    return `/api/documents/${docId}/pages/${sourcePageIndex}/render?dpi=${dpi}`;
  }
  const res = await fetch(
    `/api/documents/${docId}/pages/${sourcePageIndex}/render-clean`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dpi,
        hidden_text_bboxes: hiddenTextBboxes,
        hidden_ocr_bboxes: hiddenOcrBboxes,
        hidden_images: hiddenImages,
      }),
    }
  );
  if (!res.ok) {
    return `/api/documents/${docId}/pages/${sourcePageIndex}/render?dpi=${dpi}`;
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function checkFontCoverage(
  docId: string,
  fontXref: number | null,
  fontFamily: string,
  text: string
): Promise<FontCheckResponse> {
  const res = await fetch(`/api/documents/${docId}/check-font`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      font_xref: fontXref,
      font_family: fontFamily,
      text,
    }),
  });
  if (!res.ok) {
    return {
      can_use_original: true,
      missing_chars: [],
      suggested_replacement: fontFamily,
      message: null,
    };
  }
  return res.json();
}

export async function runPageOcr(
  docId: string,
  pageIndex: number
): Promise<PageModel> {
  const res = await fetch(`/api/documents/${docId}/pages/${pageIndex}/ocr`, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "OCR failed" }));
    throw new Error(err.detail || "OCR failed");
  }
  return res.json();
}

export async function saveDocumentEdits(
  docModel: DocumentModel,
  state: EditorDocumentState,
  opts?: { outputFilename?: string; flatten?: boolean }
): Promise<SaveResult> {
  // Map current page UIDs -> source page indices and build page_ops cleanly
  const sourceIndexToCurrentPos = new Map<number, number>();
  state.pages.forEach((p, idx) => {
    if (p.source_page_index !== null) {
      sourceIndexToCurrentPos.set(p.source_page_index, idx);
    }
  });

  // Note: edits operate against source page indices BEFORE reorder/insert/delete page ops
  const edit_text_ops = state.texts
    .filter((t) => t.is_existing && (t.modified || t.deleted))
    .map((t) => {
      const p = state.pages[t.page_index];
      const srcIdx = p?.source_page_index ?? t.page_index;
      return {
        block_id: t.id,
        page_index: srcIdx,
        action: t.deleted ? "delete" : "edit",
        text: t.text,
        bbox: t.bbox,
        origin: t.origin,
        font_family: t.font_family,
        font_xref: t.font_xref,
        use_original_font: t.use_original_font,
        font_size: t.font_size,
        color: t.color,
        bold: t.bold,
        italic: t.italic,
        align: t.align,
        valign: t.valign,
        line_height: t.line_height,
        cell_bbox: t.cell_bbox,
        cell_padding: t.cell_padding,
        orig_span_bboxes: t.orig_span_bboxes,
        is_ocr: t.is_ocr,
      };
    });

  // Note: newly added text/images on newly inserted blank pages are handled after page ops or mapped cleanly:
  // If user didn't reorder/insert pages, page_index === srcIdx.
  const hasPageStructureChanges =
    state.pages.some((p, i) => p.source_page_index !== i) ||
    state.pages.length !== docModel.page_count;

  const mapPageIdx = (uiPageIdx: number) => {
    const p = state.pages[uiPageIdx];
    return p?.source_page_index !== null && p?.source_page_index !== undefined
      ? p.source_page_index
      : uiPageIdx;
  };

  const append_text_ops = state.texts
    .filter((t) => !t.is_existing && !t.deleted && t.text.trim() !== "")
    .map((t) => ({
      id: t.id,
      page_index: t.page_index,
      text: t.text,
      bbox: t.bbox,
      font_family: t.font_family,
      font_xref: t.font_xref,
      font_size: t.font_size,
      color: t.color,
      bold: t.bold,
      italic: t.italic,
      align: t.align,
      line_height: t.line_height,
    }));

  const image_ops = state.images
    .filter((im) => !im.is_existing ? !im.deleted : im.deleted || im.modified || im.replaced)
    .map((im) => ({
      id: im.id,
      page_index: !im.is_existing ? im.page_index : mapPageIdx(im.page_index),
      action: im.deleted
        ? "delete"
        : !im.is_existing
        ? "add"
        : im.replaced
        ? "replace"
        : "transform",
      xref: im.xref,
      name: im.name,
      orig_bbox: im.orig_bbox,
      new_bbox: im.bbox,
      rotation: im.rotation,
      image_data_b64: im.image_data_b64,
      repeat_all_pages: im.repeat_all_pages,
    }));

  const shape_ops = state.shapes.map((s) => ({
    id: s.id,
    page_index: s.page_index,
    kind: s.kind,
    bbox: s.bbox,
    stroke_color: s.stroke_color,
    fill_color: s.fill_color,
    stroke_width: s.stroke_width,
    opacity: s.opacity,
  }));

  const annotation_ops = state.annotations
    .filter((a) => (!a.is_existing && !a.deleted) || (a.is_existing && a.deleted))
    .map((a) => ({
      id: a.id,
      page_index: a.is_existing ? mapPageIdx(a.page_index) : a.page_index,
      action: a.deleted ? "delete" : "add",
      kind: a.kind,
      bbox: a.bbox,
      color: a.color,
      contents: a.contents,
      stroke_width: a.stroke_width,
      points: a.points,
    }));

  const link_ops = state.links
    .filter((l) => (!l.is_existing && !l.deleted) || (l.is_existing && (l.deleted || l.modified)))
    .map((l) => ({
      id: l.id,
      page_index: l.is_existing ? mapPageIdx(l.page_index) : l.page_index,
      action: l.deleted ? "delete" : l.is_existing ? "edit" : "add",
      bbox: l.bbox,
      orig_bbox: l.orig_bbox,
      kind: l.kind,
      uri: l.uri,
      target_page: l.target_page,
    }));

  const form_field_ops = state.form_fields
    .filter((f) => (!f.is_existing && !f.deleted) || (f.is_existing && (f.deleted || f.modified)))
    .map((f) => ({
      id: f.id,
      page_index: f.is_existing ? mapPageIdx(f.page_index) : f.page_index,
      action: f.deleted ? "delete" : f.is_existing ? "update" : "add",
      field_name: f.field_name,
      kind: f.kind,
      bbox: f.bbox,
      value: f.value,
      checked: f.checked,
      options: f.options,
      font_size: f.font_size,
      color: f.color,
    }));

  // Page operations: rotations first on source indices, then structural reorder/insert/delete
  const page_ops: {
    action: "insert_blank" | "delete" | "rotate" | "reorder";
    page_index: number;
    angle?: number;
    width?: number;
    height?: number;
    new_order?: number[];
  }[] = [];

  for (const p of state.pages) {
    if (p.source_page_index !== null && p.rotation_delta % 360 !== 0) {
      page_ops.push({
        action: "rotate",
        page_index: p.source_page_index,
        angle: p.rotation_delta,
      });
    }
  }

  if (hasPageStructureChanges) {
    const keptOrder = state.pages
      .filter((p) => p.source_page_index !== null)
      .map((p) => p.source_page_index as number);
    page_ops.push({
      action: "reorder",
      page_index: 0,
      new_order: keptOrder,
    });
    state.pages.forEach((p, idx) => {
      if (p.source_page_index === null) {
        page_ops.push({
          action: "insert_blank",
          page_index: idx,
          width: p.width,
          height: p.height,
        });
      }
    });
  }

  const res = await fetch(`/api/documents/${docModel.doc_id}/save`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      edit_text_ops,
      append_text_ops,
      image_ops,
      shape_ops,
      annotation_ops,
      link_ops,
      form_field_ops,
      page_ops,
      watermark: state.watermark,
      flatten: opts?.flatten ?? false,
      output_filename: opts?.outputFilename,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to save PDF" }));
    throw new Error(err.detail || "Failed to save PDF");
  }
  return res.json();
}

export async function mergePdfPages(
  docId: string,
  file: File
): Promise<{
  added_count: number;
  page_count: number;
  new_pages: PageModel[];
  document_fonts: DocumentModel["document_fonts"];
}> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`/api/documents/${docId}/merge`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to merge PDF" }));
    throw new Error(err.detail || "Failed to merge PDF");
  }
  return res.json();
}

export function exportImagesZipUrl(docId: string): string {
  return `/api/documents/${docId}/export-images`;
}

export async function reopenSavedDocument(docId: string): Promise<DocumentModel> {
  const res = await fetch(`/api/documents/${docId}/reopen-saved`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to reopen saved PDF");
  return res.json();
}

export async function closeDocumentSession(docId: string): Promise<void> {
  await fetch(`/api/documents/${docId}`, {
    method: "DELETE",
    keepalive: true,
  }).catch(() => undefined);
}
