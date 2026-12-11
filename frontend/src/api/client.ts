import type {
  DocumentModel,
  EditorDocumentState,
  FontCheckResponse,
  PageModel,
  SaveResult,
} from "../types/editor";

const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL || "")
  .trim()
  .replace(/\/+$/, "")
  .replace(/\/api$/i, "");
const WS_STORAGE_KEY = "liquidflow_ws_token";

let memoryWsToken: string | null = null;

export function getWorkspaceToken(): string | null {
  if (memoryWsToken) return memoryWsToken;
  try {
    if (typeof sessionStorage !== "undefined") {
      const stored = sessionStorage.getItem(WS_STORAGE_KEY);
      if (stored) {
        memoryWsToken = stored;
        return stored;
      }
    }
  } catch {
    // Ignore storage access errors in restricted frames
  }
  return null;
}

export function setWorkspaceToken(token: string | null | undefined): void {
  if (!token) return;
  memoryWsToken = token;
  try {
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.setItem(WS_STORAGE_KEY, token);
    }
  } catch {
    // Ignore storage access errors
  }
}

export function apiUrl(pathOrUrl: string, includeToken = false): string {
  const normalized = pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")
    ? pathOrUrl
    : `${RAW_API_BASE}${pathOrUrl.startsWith("/") ? "" : "/"}${pathOrUrl}`;
  if (!includeToken) return normalized;
  const tok = getWorkspaceToken();
  if (!tok) return normalized;
  const sep = normalized.includes("?") ? "&" : "?";
  return `${normalized}${sep}ws=${encodeURIComponent(tok)}`;
}

export function getPageRenderUrl(docId: string, sourcePageIndex: number, dpi: number): string {
  return apiUrl(`/api/documents/${docId}/pages/${sourcePageIndex}/render?dpi=${dpi}`, true);
}

export function getExtractedImageUrl(docId: string, xref: number): string {
  return apiUrl(`/api/documents/${docId}/images/${xref}`, true);
}

export function getEmbeddedFontUrl(docId: string, xref: number): string {
  return apiUrl(`/api/documents/${docId}/fonts/${xref}`, true);
}

export function getDownloadUrl(downloadUrlOrPath: string): string {
  return apiUrl(downloadUrlOrPath, true);
}

export function exportImagesZipUrl(docId: string): string {
  return apiUrl(`/api/documents/${docId}/export-images`, true);
}

function isNonLocalhostWithoutBase(): boolean {
  if (RAW_API_BASE || typeof window === "undefined") return false;
  const h = window.location.hostname;
  return h !== "localhost" && h !== "127.0.0.1" && h !== "[::1]";
}

async function extractApiError(res: Response, fallback: string): Promise<string> {
  if (res.status === 413) {
    return "Uploaded PDF exceeds the server's maximum file size limit.";
  }
  const ct = (res.headers.get("content-type") || "").toLowerCase();
  if (ct.includes("application/json")) {
    const body = await res.json().catch(() => null);
    if (body && typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
  }
  if ((res.status === 404 || res.status === 405) && isNonLocalhostWithoutBase()) {
    return `PDF backend is not connected (HTTP ${res.status} from ${window.location.origin}). Deploy the LiquidFlow FastAPI backend and set VITE_API_BASE_URL in Vercel Environment Variables, then redeploy.`;
  }
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return `PDF processing backend is temporarily unavailable or timed out (HTTP ${res.status}). Please retry in a few seconds.`;
  }
  const text = await res.text().catch(() => "");
  if (text && !text.trim().startsWith("<")) {
    return `${fallback} (HTTP ${res.status}: ${text.slice(0, 140)})`;
  }
  return `${fallback} (HTTP ${res.status})`;
}

async function apiFetch(
  path: string,
  init: RequestInit & { timeoutMs?: number } = {}
): Promise<Response> {
  const { timeoutMs = 120_000, headers: customHeaders, ...rest } = init;
  const headers = new Headers(customHeaders || {});
  const tok = getWorkspaceToken();
  if (tok && !headers.has("X-Workspace-Token")) {
    headers.set("X-Workspace-Token", tok);
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  if (rest.signal) {
    rest.signal.addEventListener("abort", () => controller.abort(), { once: true });
  }

  try {
    const res = await fetch(apiUrl(path), {
      ...rest,
      headers,
      credentials: "include",
      signal: controller.signal,
    });
    const nextTok = res.headers.get("X-Workspace-Token");
    if (nextTok) setWorkspaceToken(nextTok);
    return res;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error("Request timed out while communicating with the PDF backend.");
    }
    if (isNonLocalhostWithoutBase()) {
      throw new Error(
        "Unable to reach the PDF backend. Set VITE_API_BASE_URL in Vercel to your deployed FastAPI URL."
      );
    }
    throw new Error(
      `Cannot connect to the PDF backend (${RAW_API_BASE || window.location.origin}). Check that the backend server is running and allows CORS from this origin.`
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function uploadPdf(file: File): Promise<DocumentModel> {
  const form = new FormData();
  form.append("file", file);
  const res = await apiFetch("/api/documents/upload", {
    method: "POST",
    body: form,
    timeoutMs: 180_000,
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Upload failed"));
  }
  const model: DocumentModel = await res.json();
  setWorkspaceToken(model.ws_token);
  return model;
}

export async function createBlankPdf(): Promise<DocumentModel> {
  const res = await apiFetch("/api/documents/blank", { method: "POST" });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to create blank document"));
  }
  const model: DocumentModel = await res.json();
  setWorkspaceToken(model.ws_token);
  return model;
}

export async function fetchExistingImageDataUrl(docId: string, xref: number): Promise<string> {
  const res = await apiFetch(`/api/documents/${docId}/images/${xref}`);
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to load image"));
  }
  const blob = await res.blob();
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(new Error("Failed to read image data"));
    reader.readAsDataURL(blob);
  });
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
    return getPageRenderUrl(docId, sourcePageIndex, dpi);
  }
  const res = await apiFetch(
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
    return getPageRenderUrl(docId, sourcePageIndex, dpi);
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
  const res = await apiFetch(`/api/documents/${docId}/check-font`, {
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
  const res = await apiFetch(`/api/documents/${docId}/pages/${pageIndex}/ocr`, {
    method: "POST",
    timeoutMs: 180_000,
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "OCR failed"));
  }
  return res.json();
}

export async function saveDocumentEdits(
  docModel: DocumentModel,
  state: EditorDocumentState,
  opts?: { outputFilename?: string; flatten?: boolean }
): Promise<SaveResult> {
  const sourceIndexToCurrentPos = new Map<number, number>();
  state.pages.forEach((p, idx) => {
    if (p.source_page_index !== null) {
      sourceIndexToCurrentPos.set(p.source_page_index, idx);
    }
  });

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

  const res = await apiFetch(`/api/documents/${docModel.doc_id}/save`, {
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
    timeoutMs: 180_000,
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to save PDF"));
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
  const res = await apiFetch(`/api/documents/${docId}/merge`, {
    method: "POST",
    body: form,
    timeoutMs: 180_000,
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to merge PDF"));
  }
  return res.json();
}

export async function reopenSavedDocument(docId: string): Promise<DocumentModel> {
  const res = await apiFetch(`/api/documents/${docId}/reopen-saved`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to reopen saved PDF"));
  }
  const model: DocumentModel = await res.json();
  setWorkspaceToken(model.ws_token);
  return model;
}

export async function closeDocumentSession(docId: string): Promise<void> {
  await apiFetch(`/api/documents/${docId}`, {
    method: "DELETE",
    keepalive: true,
  }).catch(() => undefined);
}
