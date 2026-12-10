import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  ChevronRight,
  FileUp,
  Layers,
  MessageSquare,
  Moon,
  PlusCircle,
  ScanText,
  Sun,
} from "lucide-react";
import {
  checkFontCoverage,
  closeDocumentSession,
  createBlankPdf,
  fetchExistingImageDataUrl,
  getEmbeddedFontUrl,
  mergePdfPages,
  reopenSavedDocument,
  runPageOcr,
  saveDocumentEdits,
  uploadPdf,
} from "./api/client";
import {
  ExportResultModal,
  FindReplaceModal,
  FontReplacementModal,
  SavedSignatureEntry,
  SignatureModal,
  StampModal,
  UndoHistoryModal,
  WatermarkModal,
} from "./components/Modals";
import { PageCanvas } from "./components/PageCanvas";
import { ThumbnailSidebar } from "./components/ThumbnailSidebar";
import { TopToolbar } from "./components/TopToolbar";
import { UploadScreen } from "./components/UploadScreen";
import type {
  DocumentModel,
  EditableAnnotationState,
  EditableFormFieldState,
  EditableImageState,
  EditableLinkState,
  EditableShapeState,
  EditableTextState,
  EditorDocumentState,
  FontCheckResponse,
  FormKind,
  PageModel,
  SaveResult,
  SelectionGranularity,
  ShapeKind,
  ToolId,
  WatermarkConfig,
} from "./types/editor";

function buildInitialEditorState(doc: DocumentModel): EditorDocumentState {
  const texts: EditableTextState[] = [];
  const images: EditableImageState[] = [];
  const annotations: EditableAnnotationState[] = [];
  const links: EditableLinkState[] = [];
  const form_fields: EditableFormFieldState[] = [];

  const pages = doc.pages.map((p, idx) => {
    for (const tb of p.text_blocks) {
      texts.push({
        id: tb.id,
        page_index: idx,
        is_existing: true,
        deleted: false,
        modified: false,
        text: tb.text,
        orig_text: tb.text,
        bbox: [...tb.bbox] as [number, number, number, number],
        orig_bbox: [...tb.bbox] as [number, number, number, number],
        origin: [...tb.origin] as [number, number],
        font_family: tb.font_family,
        orig_font_family: tb.font_family,
        font_xref: tb.font_xref,
        use_original_font: true,
        font_size: tb.font_size,
        color: tb.color,
        bold: tb.bold,
        italic: tb.italic,
        align: tb.align,
        valign: tb.valign || "top",
        line_height: tb.line_height,
        is_ocr: tb.is_ocr,
        orig_span_bboxes: tb.orig_span_bboxes,
        table_id: tb.table_id ?? null,
        cell_id: tb.cell_id ?? null,
        cell_bbox: tb.cell_bbox ?? null,
        row_index: tb.row_index ?? null,
        col_index: tb.col_index ?? null,
        rowspan: tb.rowspan ?? 1,
        colspan: tb.colspan ?? 1,
        cell_padding: tb.cell_padding ?? [2, 2, 2, 2],
        lines: tb.lines || [],
      });
    }

    for (const im of p.images) {
      images.push({
        id: im.id,
        page_index: idx,
        is_existing: true,
        deleted: false,
        modified: false,
        xref: im.xref,
        name: im.name,
        bbox: [...im.bbox] as [number, number, number, number],
        orig_bbox: [...im.bbox] as [number, number, number, number],
        rotation: im.rotation,
        image_data_b64: null,
        replaced: false,
        repeat_all_pages: false,
      });
    }

    for (const lk of p.links) {
      links.push({
        id: lk.id,
        page_index: idx,
        is_existing: true,
        deleted: false,
        modified: false,
        bbox: [...lk.bbox] as [number, number, number, number],
        orig_bbox: [...lk.bbox] as [number, number, number, number],
        kind: lk.kind,
        uri: lk.uri || "",
        target_page: lk.target_page || 1,
      });
    }

    for (const an of p.annotations) {
      annotations.push({
        id: an.id,
        page_index: idx,
        is_existing: true,
        deleted: false,
        kind: an.kind,
        bbox: [...an.bbox] as [number, number, number, number],
        color: an.color,
        contents: an.contents,
        stroke_width: 2,
        points: [],
      });
    }

    for (const ff of p.form_fields) {
      form_fields.push({
        id: ff.id,
        page_index: idx,
        is_existing: true,
        deleted: false,
        modified: false,
        field_name: ff.field_name,
        kind: ff.kind,
        bbox: [...ff.bbox] as [number, number, number, number],
        value: ff.value,
        checked: ff.checked,
        options: ff.options,
        font_size: ff.font_size,
        color: ff.color,
      });
    }

    return {
      uid: `page_${idx}_${Math.random().toString(36).slice(2, 7)}`,
      source_page_index: idx,
      width: p.width,
      height: p.height,
      rotation_delta: 0,
      base_rotation: p.rotation,
      is_scanned: p.is_scanned,
      scan_reason: p.scan_reason,
      has_ocr_layer: p.has_ocr_layer,
      tables: p.tables || [],
    };
  });

  return { pages, texts, images, shapes: [], annotations, links, form_fields, watermark: null };
}

function cloneState(st: EditorDocumentState): EditorDocumentState {
  return JSON.parse(JSON.stringify(st));
}

export const App: React.FC = () => {
  const [docModel, setDocModel] = useState<DocumentModel | null>(null);
  const [editorState, setEditorState] = useState<EditorDocumentState | null>(null);
  const [undoStack, setUndoStack] = useState<{ state: EditorDocumentState; desc: string }[]>([]);
  const [redoStack, setRedoStack] = useState<{ state: EditorDocumentState; desc: string }[]>([]);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [ocrBusy, setOcrBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const [activeTool, setActiveTool] = useState<ToolId>("text");
  const [selectionMode, setSelectionMode] = useState<SelectionGranularity>("smart");
  const [activeShapeKind, setActiveShapeKind] = useState<ShapeKind>("rectangle");
  const [activeFormKind, setActiveFormKind] = useState<FormKind>("text");
  const [annotColor, setAnnotColor] = useState("#FFD500");
  const [showAnnotations, setShowAnnotations] = useState(true);
  const [zoom, setZoom] = useState(1.0);
  const [currentPage, setCurrentPage] = useState(0);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editingTextId, setEditingTextId] = useState<string | null>(null);
  const [sidePanelMode, setSidePanelMode] = useState<"thumbnails" | "comments" | null>(null);

  // Modals
  const [findOpen, setFindOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMatchCase, setSearchMatchCase] = useState(false);
  const [searchStatus, setSearchStatus] = useState("");
  const [stampOpen, setStampOpen] = useState(false);
  const [signOpen, setSignOpen] = useState(false);
  const [signMode, setSignMode] = useState<"signature" | "initials">("signature");
  const [savedSignatures, setSavedSignatures] = useState<SavedSignatureEntry[]>([]);
  const [watermarkOpen, setWatermarkOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [undoModalOpen, setUndoModalOpen] = useState(false);
  const [saveResult, setSaveResult] = useState<SaveResult | null>(null);
  const [pendingOverlayImg, setPendingOverlayImg] = useState<string | null>(null);
  const [fontWarning, setFontWarning] = useState<{
    blockId: string;
    origFamily: string;
    check: FontCheckResponse;
  } | null>(null);
  const checkedFontBlocksRef = useRef<Set<string>>(new Set());

  const pageRefs = useRef<Map<number, HTMLDivElement>>(new Map());
  const topFileInputRef = useRef<HTMLInputElement>(null);

  const [theme, setTheme] = useState<"light" | "dark" | "sepia">(() => {
    try {
      const saved = localStorage.getItem("paperflow_theme");
      if (saved === "light" || saved === "dark" || saved === "sepia") return saved;
      if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches) {
        return "dark";
      }
    } catch {
      // Ignore storage access errors
    }
    return "light";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("paperflow_theme", theme);
    } catch {
      // Ignore storage access errors
    }
  }, [theme]);

  const showToast = (msg: string) => {
    setToastMsg(msg);
    setTimeout(() => setToastMsg((cur) => (cur === msg ? null : cur)), 2800);
  };

  // Inject @font-face rules for embedded document fonts & common system fonts
  useEffect(() => {
    if (!docModel) return;
    const styleEl = document.createElement("style");
    const rules: string[] = [];
    for (const df of docModel.document_fonts) {
      if (df.is_embedded && df.xref) {
        rules.push(
          `@font-face { font-family: "DocFont_${df.xref}"; src: url("${getEmbeddedFontUrl(docModel.doc_id, df.xref)}"); font-weight: ${
            df.bold ? 700 : 400
          }; font-style: ${df.italic ? "italic" : "normal"}; }`
        );
      }
    }
    styleEl.textContent = rules.join("\n");
    document.head.appendChild(styleEl);
    return () => {
      styleEl.remove();
    };
  }, [docModel]);

  const loadDocument = (doc: DocumentModel, prevDocId?: string) => {
    if (prevDocId && prevDocId !== doc.doc_id) {
      closeDocumentSession(prevDocId);
    }
    setDocModel(doc);
    setEditorState(buildInitialEditorState(doc));
    setUndoStack([]);
    setRedoStack([]);
    setSelectedId(null);
    setEditingTextId(null);
    setCurrentPage(0);
    setSaveResult(null);
    checkedFontBlocksRef.current.clear();

    // Auto-fit zoom on tablet & mobile viewports so pages are cleanly legible on open
    const firstW = doc.pages[0]?.width ?? 595;
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      const pad = window.innerWidth <= 768 ? 24 : 72;
      const avail = Math.max(260, window.innerWidth - pad);
      const fit = Math.min(1.0, Math.max(0.42, Number((avail / (firstW * 1.3333)).toFixed(2))));
      setZoom(fit);
    } else {
      setZoom(1.0);
    }
  };

  const handleUpload = async (file: File) => {
    const prevId = docModel?.doc_id;
    setLoading(true);
    setErrorMsg(null);
    try {
      const doc = await uploadPdf(file);
      loadDocument(doc, prevId);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to open PDF");
    } finally {
      setLoading(false);
    }
  };

  const handleBlank = async () => {
    const prevId = docModel?.doc_id;
    setLoading(true);
    setErrorMsg(null);
    try {
      const doc = await createBlankPdf();
      loadDocument(doc, prevId);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to create blank PDF");
    } finally {
      setLoading(false);
    }
  };

  const commitState = useCallback(
    (updater: (prev: EditorDocumentState) => EditorDocumentState, desc: string, recordUndo = true) => {
      setEditorState((prev) => {
        if (!prev) return prev;
        if (recordUndo) {
          setUndoStack((u) => [...u.slice(-49), { state: cloneState(prev), desc }]);
          setRedoStack([]);
        }
        return updater(prev);
      });
    },
    []
  );

  const handleUndo = useCallback(() => {
    setUndoStack((u) => {
      if (u.length === 0 || !editorState) return u;
      const last = u[u.length - 1];
      setRedoStack((r) => [...r, { state: cloneState(editorState), desc: last.desc }]);
      setEditorState(last.state);
      setSelectedId(null);
      setEditingTextId(null);
      showToast(`Undid: ${last.desc}`);
      return u.slice(0, -1);
    });
  }, [editorState]);

  const handleRedo = useCallback(() => {
    setRedoStack((r) => {
      if (r.length === 0 || !editorState) return r;
      const next = r[r.length - 1];
      setUndoStack((u) => [...u, { state: cloneState(editorState), desc: next.desc }]);
      setEditorState(next.state);
      setSelectedId(null);
      setEditingTextId(null);
      showToast(`Redid: ${next.desc}`);
      return r.slice(0, -1);
    });
  }, [editorState]);

  const handleUndoSteps = (steps: number) => {
    if (!editorState || undoStack.length < steps) return;
    const targetIdx = undoStack.length - steps;
    setEditorState(undoStack[targetIdx].state);
    setUndoStack(undoStack.slice(0, targetIdx));
    setRedoStack([]);
    setSelectedId(null);
    setEditingTextId(null);
  };

  // Keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      const inInput = target.tagName === "INPUT" || target.tagName === "TEXTAREA";
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !inInput) {
        e.preventDefault();
        handleUndo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y" && !inInput) {
        e.preventDefault();
        handleRedo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setFindOpen(true);
      } else if (e.key === "Escape") {
        setEditingTextId(null);
        setSelectedId(null);
        setPendingOverlayImg(null);
        setActiveTool("text");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleUndo, handleRedo]);

  // Embedded subset font check when editing existing text
  const handleSelectItem = async (id: string | null, editTxtId: string | null = null) => {
    // Before leaving current editing text, verify embedded subset font coverage
    if (docModel && editorState && editingTextId && editingTextId !== editTxtId) {
      const prevBlk = editorState.texts.find((t) => t.id === editingTextId);
      if (
        prevBlk &&
        prevBlk.is_existing &&
        prevBlk.modified &&
        prevBlk.use_original_font &&
        prevBlk.font_xref &&
        !checkedFontBlocksRef.current.has(prevBlk.id)
      ) {
        const res = await checkFontCoverage(
          docModel.doc_id,
          prevBlk.font_xref,
          prevBlk.font_family,
          prevBlk.text
        );
        checkedFontBlocksRef.current.add(prevBlk.id);
        if (!res.can_use_original) {
          setFontWarning({
            blockId: prevBlk.id,
            origFamily: prevBlk.orig_font_family,
            check: res,
          });
        }
      }
    }

    // If user clicked canvas while placing an uploaded image / stamp / signature
    if (pendingOverlayImg && id === null) return;

    setSelectedId(id);
    setEditingTextId(editTxtId);
  };

  // Text operations
  const handleAddText = (pageIndex: number, xPt: number, yPt: number) => {
    if (pendingOverlayImg) {
      placeImageAt(pageIndex, xPt, yPt, pendingOverlayImg);
      setPendingOverlayImg(null);
      return;
    }
    const id = `newtxt_${Date.now()}`;
    const newBlk: EditableTextState = {
      id,
      page_index: pageIndex,
      is_existing: false,
      deleted: false,
      modified: true,
      text: "Type your text",
      orig_text: "",
      bbox: [xPt, Math.max(4, yPt - 8), Math.min(550, xPt + 160), yPt + 14],
      orig_bbox: [xPt, Math.max(4, yPt - 8), Math.min(550, xPt + 160), yPt + 14],
      origin: [xPt, yPt + 4],
      font_family: "Helvetica",
      orig_font_family: "Helvetica",
      font_xref: null,
      use_original_font: false,
      font_size: 12,
      color: "#000000",
      bold: false,
      italic: false,
      align: "left",
      valign: "top",
      line_height: 1.2,
      is_ocr: false,
      orig_span_bboxes: [],
      table_id: null,
      cell_id: null,
      cell_bbox: null,
      row_index: null,
      col_index: null,
      rowspan: 1,
      colspan: 1,
      cell_padding: [2, 2, 2, 2],
      lines: [],
    };
    commitState(
      (prev) => ({ ...prev, texts: [...prev.texts, newBlk] }),
      "Add text box"
    );
    setSelectedId(id);
    setEditingTextId(id);
  };

  const handleAddDate = (pageIndex: number, xPt: number, yPt: number) => {
    const today = new Date().toLocaleDateString("en-US", {
      month: "2-digit",
      day: "2-digit",
      year: "numeric",
    });
    const id = `date_${Date.now()}`;
    const newBlk: EditableTextState = {
      id,
      page_index: pageIndex,
      is_existing: false,
      deleted: false,
      modified: true,
      text: today,
      orig_text: "",
      bbox: [xPt, Math.max(4, yPt - 8), Math.min(550, xPt + 92), yPt + 12],
      orig_bbox: [xPt, Math.max(4, yPt - 8), Math.min(550, xPt + 92), yPt + 12],
      origin: [xPt, yPt + 4],
      font_family: "Helvetica",
      orig_font_family: "Helvetica",
      font_xref: null,
      use_original_font: false,
      font_size: 11,
      color: "#0f172a",
      bold: false,
      italic: false,
      align: "left",
      valign: "top",
      line_height: 1.2,
      is_ocr: false,
      orig_span_bboxes: [],
      table_id: null,
      cell_id: null,
      cell_bbox: null,
      row_index: null,
      col_index: null,
      rowspan: 1,
      colspan: 1,
      cell_padding: [2, 2, 2, 2],
      lines: [],
    };
    commitState(
      (prev) => ({ ...prev, texts: [...prev.texts, newBlk] }),
      "Insert date"
    );
    setSelectedId(id);
    setEditingTextId(id);
  };

  const handleMergePdfFile = async (file: File) => {
    if (!docModel || !editorState) return;
    setLoading(true);
    try {
      const merged = await mergePdfPages(docModel.doc_id, file);
      const addedModel: DocumentModel = {
        ...docModel,
        pages: merged.new_pages,
      };
      const extracted = buildInitialEditorState(addedModel);
      const baseIdx = editorState.pages.length;

      const appendedPages = extracted.pages.map((p, k) => ({
        ...p,
        source_page_index: docModel.page_count + k,
      }));
      const appendedTexts = extracted.texts.map((t) => ({ ...t, page_index: baseIdx + t.page_index }));
      const appendedImages = extracted.images.map((im) => ({ ...im, page_index: baseIdx + im.page_index }));
      const appendedAnnotations = extracted.annotations.map((an) => ({ ...an, page_index: baseIdx + an.page_index }));
      const appendedLinks = extracted.links.map((lk) => ({ ...lk, page_index: baseIdx + lk.page_index }));
      const appendedForms = extracted.form_fields.map((ff) => ({ ...ff, page_index: baseIdx + ff.page_index }));

      setDocModel((prev) =>
        prev
          ? {
              ...prev,
              page_count: merged.page_count,
              document_fonts: merged.document_fonts,
              pages: [...prev.pages, ...merged.new_pages],
            }
          : prev
      );
      commitState(
        (prev) => ({
          ...prev,
          pages: [...prev.pages, ...appendedPages],
          texts: [...prev.texts, ...appendedTexts],
          images: [...prev.images, ...appendedImages],
          annotations: [...prev.annotations, ...appendedAnnotations],
          links: [...prev.links, ...appendedLinks],
          form_fields: [...prev.form_fields, ...appendedForms],
        }),
        `Merge ${merged.added_count} page(s) from ${file.name}`
      );
      showToast(`Appended ${merged.added_count} page(s) from ${file.name}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to merge PDF");
    } finally {
      setLoading(false);
    }
  };

  const pushUndoSnapshot = useCallback(
    (desc: string) => {
      if (!editorState) return;
      setUndoStack((u) => [...u.slice(-49), { state: cloneState(editorState), desc }]);
      setRedoStack([]);
    },
    [editorState]
  );

  const handleUpdateText = (
    id: string,
    patch: Partial<EditableTextState>,
    recordUndo = true,
    desc = "Edit text"
  ) => {
    commitState(
      (prev) => ({
        ...prev,
        texts: prev.texts.map((t) => (t.id === id ? { ...t, ...patch, modified: true } : t)),
      }),
      desc,
      recordUndo
    );
  };

  const handleDuplicateText = (id: string) => {
    const src = editorState?.texts.find((t) => t.id === id);
    if (!src) return;
    const copyId = `copytxt_${Date.now()}`;
    const copy: EditableTextState = {
      ...src,
      id: copyId,
      is_existing: false,
      modified: true,
      bbox: [src.bbox[0] + 16, src.bbox[1] + 16, src.bbox[2] + 16, src.bbox[3] + 16],
      origin: [src.origin[0] + 16, src.origin[1] + 16],
      orig_span_bboxes: [],
    };
    commitState((prev) => ({ ...prev, texts: [...prev.texts, copy] }), "Duplicate text");
    setSelectedId(copyId);
    setEditingTextId(copyId);
  };

  const handleSplitWord = (blockId: string, lineIndex: number, wordIndex: number) => {
    const src = editorState?.texts.find((t) => t.id === blockId);
    if (!src || !src.lines[lineIndex]) return;
    const ln = src.lines[lineIndex];
    const wd = ln.words[wordIndex];
    if (!wd) return;

    const uid = `${Date.now().toString(36)}`;
    const makeSegment = (
      suffix: string,
      segText: string,
      segBbox: [number, number, number, number],
      fontFamily: string,
      fontSize: number,
      bold: boolean,
      italic: boolean,
      color: string,
      spanBoxes: [number, number, number, number][],
      linesPayload: EditableTextState["lines"]
    ): EditableTextState => ({
      ...src,
      id: `${src.id}_${suffix}_${uid}`,
      text: segText,
      orig_text: segText,
      bbox: [...segBbox],
      orig_bbox: [...segBbox],
      origin: [segBbox[0], segBbox[3] - fontSize * 0.2],
      font_family: fontFamily,
      orig_font_family: fontFamily,
      font_size: fontSize,
      bold,
      italic,
      color,
      align: "left",
      valign: "top",
      modified: false,
      orig_span_bboxes: spanBoxes,
      cell_bbox: null,
      cell_id: null,
      table_id: null,
      lines: linesPayload,
    });

    const replacements: EditableTextState[] = [];
    // Keep lines before target line intact
    const beforeLines = src.lines.slice(0, lineIndex);
    if (beforeLines.length > 0) {
      const bBox: [number, number, number, number] = [
        Math.min(...beforeLines.map((l) => l.bbox[0])),
        Math.min(...beforeLines.map((l) => l.bbox[1])),
        Math.max(...beforeLines.map((l) => l.bbox[2])),
        Math.max(...beforeLines.map((l) => l.bbox[3])),
      ];
      replacements.push(
        makeSegment(
          "preln",
          beforeLines.map((l) => l.text).join("\n"),
          bBox,
          src.font_family,
          src.font_size,
          src.bold,
          src.italic,
          src.color,
          beforeLines.map((l) => l.bbox),
          beforeLines
        )
      );
    }

    // Words before target word on the same line
    const leftWords = ln.words.slice(0, wordIndex);
    if (leftWords.length > 0) {
      const lBox: [number, number, number, number] = [
        Math.min(...leftWords.map((w) => w.bbox[0])),
        Math.min(...leftWords.map((w) => w.bbox[1])),
        Math.max(...leftWords.map((w) => w.bbox[2])),
        Math.max(...leftWords.map((w) => w.bbox[3])),
      ];
      replacements.push(
        makeSegment(
          "lw",
          leftWords.map((w) => w.text).join(" "),
          lBox,
          leftWords[0].font_family || ln.font_family || src.font_family,
          leftWords[0].font_size || ln.font_size || src.font_size,
          leftWords[0].bold,
          leftWords[0].italic,
          leftWords[0].color || src.color,
          leftWords.map((w) => w.bbox),
          [{ ...ln, text: leftWords.map((w) => w.text).join(" "), bbox: lBox, words: leftWords }]
        )
      );
    }

    // Clicked word itself
    const targetSeg = makeSegment(
      "w",
      wd.text,
      wd.bbox,
      wd.font_family || ln.font_family || src.font_family,
      wd.font_size || ln.font_size || src.font_size,
      wd.bold,
      wd.italic,
      wd.color || ln.color || src.color,
      [wd.bbox],
      [{ ...ln, text: wd.text, bbox: wd.bbox, words: [wd] }]
    );
    targetSeg.origin = [wd.bbox[0], ln.origin[1]];
    replacements.push(targetSeg);

    // Words after target word on the same line
    const rightWords = ln.words.slice(wordIndex + 1);
    if (rightWords.length > 0) {
      const rBox: [number, number, number, number] = [
        Math.min(...rightWords.map((w) => w.bbox[0])),
        Math.min(...rightWords.map((w) => w.bbox[1])),
        Math.max(...rightWords.map((w) => w.bbox[2])),
        Math.max(...rightWords.map((w) => w.bbox[3])),
      ];
      replacements.push(
        makeSegment(
          "rw",
          rightWords.map((w) => w.text).join(" "),
          rBox,
          rightWords[0].font_family || ln.font_family || src.font_family,
          rightWords[0].font_size || ln.font_size || src.font_size,
          rightWords[0].bold,
          rightWords[0].italic,
          rightWords[0].color || src.color,
          rightWords.map((w) => w.bbox),
          [{ ...ln, text: rightWords.map((w) => w.text).join(" "), bbox: rBox, words: rightWords }]
        )
      );
    }

    // Keep lines after target line intact
    const afterLines = src.lines.slice(lineIndex + 1);
    if (afterLines.length > 0) {
      const aBox: [number, number, number, number] = [
        Math.min(...afterLines.map((l) => l.bbox[0])),
        Math.min(...afterLines.map((l) => l.bbox[1])),
        Math.max(...afterLines.map((l) => l.bbox[2])),
        Math.max(...afterLines.map((l) => l.bbox[3])),
      ];
      replacements.push(
        makeSegment(
          "postln",
          afterLines.map((l) => l.text).join("\n"),
          aBox,
          src.font_family,
          src.font_size,
          src.bold,
          src.italic,
          src.color,
          afterLines.map((l) => l.bbox),
          afterLines
        )
      );
    }

    commitState(
      (prev) => ({
        ...prev,
        texts: prev.texts.flatMap((t) => (t.id === blockId ? replacements : [t])),
      }),
      `Select word "${wd.text}"`
    );
    setSelectedId(targetSeg.id);
    setEditingTextId(targetSeg.id);
  };

  const handleSplitLine = (blockId: string, lineIndex: number) => {
    const src = editorState?.texts.find((t) => t.id === blockId);
    if (!src || !src.lines[lineIndex]) return;
    const uid = `${Date.now().toString(36)}`;
    const segments: EditableTextState[] = src.lines.map((ln, idx) => ({
      ...src,
      id: `${src.id}_ln${idx}_${uid}`,
      text: ln.text,
      orig_text: ln.text,
      bbox: [...ln.bbox],
      orig_bbox: [...ln.bbox],
      origin: [...ln.origin],
      font_family: ln.font_family || src.font_family,
      orig_font_family: ln.font_family || src.font_family,
      font_size: ln.font_size || src.font_size,
      bold: ln.bold,
      italic: ln.italic,
      color: ln.color || src.color,
      modified: false,
      orig_span_bboxes: [ln.bbox],
      cell_bbox: null,
      valign: "top",
      lines: [ln],
    }));
    const targetSeg = segments[lineIndex];
    commitState(
      (prev) => ({
        ...prev,
        texts: prev.texts.flatMap((t) => (t.id === blockId ? segments : [t])),
      }),
      "Select line"
    );
    setSelectedId(targetSeg.id);
    setEditingTextId(targetSeg.id);
  };

  const handleDeleteText = (id: string) => {
    commitState(
      (prev) => ({
        ...prev,
        texts: prev.texts.map((t) => (t.id === id ? { ...t, deleted: true } : t)),
      }),
      "Delete text"
    );
    setSelectedId(null);
    setEditingTextId(null);
  };

  // Image placement & manipulation
  const placeImageAt = (pageIndex: number, xPt: number, yPt: number, dataUrl: string) => {
    const imgEl = new window.Image();
    imgEl.onload = () => {
      const maxW = 220;
      const ratio = imgEl.naturalHeight / Math.max(1, imgEl.naturalWidth);
      const w = Math.min(maxW, Math.max(60, imgEl.naturalWidth * 0.5));
      const h = w * ratio;
      const id = `newimg_${Date.now()}`;
      const item: EditableImageState = {
        id,
        page_index: pageIndex,
        is_existing: false,
        deleted: false,
        modified: true,
        xref: null,
        name: null,
        bbox: [xPt, yPt, xPt + w, yPt + h],
        orig_bbox: [xPt, yPt, xPt + w, yPt + h],
        rotation: 0,
        image_data_b64: dataUrl,
        replaced: false,
        repeat_all_pages: false,
      };
      commitState((prev) => ({ ...prev, images: [...prev.images, item] }), "Add image");
      setSelectedId(id);
      setActiveTool("text");
    };
    imgEl.src = dataUrl;
  };

  const handleUploadNewImage = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        // Place directly on current page center and let user move/resize immediately
        const p = editorState?.pages[currentPage];
        const cx = p ? p.width * 0.28 : 140;
        const cy = p ? p.height * 0.25 : 180;
        placeImageAt(currentPage, cx, cy, reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleReplaceImageFile = (id: string, file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        commitState(
          (prev) => ({
            ...prev,
            images: prev.images.map((im) =>
              im.id === id
                ? { ...im, image_data_b64: reader.result as string, replaced: true, modified: true }
                : im
            ),
          }),
          "Replace image"
        );
      }
    };
    reader.readAsDataURL(file);
  };

  const handleUpdateImage = (
    id: string,
    patch: Partial<EditableImageState>,
    recordUndo = true,
    desc = "Transform image"
  ) => {
    commitState(
      (prev) => ({
        ...prev,
        images: prev.images.map((im) => (im.id === id ? { ...im, ...patch } : im)),
      }),
      desc,
      recordUndo
    );
  };

  const handleDuplicateImage = async (id: string) => {
    const src = editorState?.images.find((im) => im.id === id);
    if (!src || !docModel) return;
    let b64 = src.image_data_b64;
    if (!b64 && src.xref) {
      b64 = await fetchExistingImageDataUrl(docModel.doc_id, src.xref);
    }
    if (!b64) return;
    const copyId = `copyimg_${Date.now()}`;
    const copy: EditableImageState = {
      ...src,
      id: copyId,
      is_existing: false,
      xref: null,
      name: null,
      modified: true,
      replaced: false,
      image_data_b64: b64,
      bbox: [src.bbox[0] + 20, src.bbox[1] + 20, src.bbox[2] + 20, src.bbox[3] + 20],
      orig_bbox: [src.bbox[0] + 20, src.bbox[1] + 20, src.bbox[2] + 20, src.bbox[3] + 20],
    };
    commitState((prev) => ({ ...prev, images: [...prev.images, copy] }), "Duplicate image");
    setSelectedId(copyId);
  };

  const handleDeleteImage = (id: string) => {
    commitState(
      (prev) => ({
        ...prev,
        images: prev.images.map((im) => (im.id === id ? { ...im, deleted: true } : im)),
      }),
      "Delete image"
    );
    setSelectedId(null);
  };

  // OCR on scanned pages
  const handleRunOcr = async (onlyPageIndex?: number) => {
    if (!docModel || !editorState) return;
    setOcrBusy(true);
    try {
      const targets =
        onlyPageIndex !== undefined
          ? [onlyPageIndex]
          : editorState.pages
              .map((p, idx) => (p.is_scanned && p.source_page_index !== null ? idx : -1))
              .filter((i) => i >= 0);

      for (const uiIdx of targets) {
        const p = editorState.pages[uiIdx];
        if (!p || p.source_page_index === null) continue;
        const pageModel: PageModel = await runPageOcr(docModel.doc_id, p.source_page_index);

        commitState(
          (prev) => {
            const keptTexts = prev.texts.filter((t) => !(t.page_index === uiIdx && t.is_ocr));
            const newOcrTexts: EditableTextState[] = pageModel.text_blocks.map((tb) => ({
              id: tb.id,
              page_index: uiIdx,
              is_existing: true,
              deleted: false,
              modified: false,
              text: tb.text,
              orig_text: tb.text,
              bbox: [...tb.bbox] as [number, number, number, number],
              orig_bbox: [...tb.bbox] as [number, number, number, number],
              origin: [...tb.origin] as [number, number],
              font_family: tb.font_family,
              orig_font_family: tb.font_family,
              font_xref: null,
              use_original_font: false,
              font_size: tb.font_size,
              color: tb.color,
              bold: tb.bold,
              italic: tb.italic,
              align: tb.align,
              valign: tb.valign || "top",
              line_height: tb.line_height,
              is_ocr: true,
              orig_span_bboxes: tb.orig_span_bboxes,
              table_id: tb.table_id ?? null,
              cell_id: tb.cell_id ?? null,
              cell_bbox: tb.cell_bbox ?? null,
              row_index: tb.row_index ?? null,
              col_index: tb.col_index ?? null,
              rowspan: tb.rowspan ?? 1,
              colspan: tb.colspan ?? 1,
              cell_padding: tb.cell_padding ?? [2, 2, 2, 2],
              lines: tb.lines || [],
            }));
            const newPages = prev.pages.map((pg, i) =>
              i === uiIdx ? { ...pg, has_ocr_layer: true } : pg
            );
            return {
              ...prev,
              pages: newPages,
              texts: [...keptTexts, ...newOcrTexts],
            };
          },
          `OCR Page ${uiIdx + 1}`
        );
      }
      showToast("OCR completed — click any scanned text to edit directly!");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "OCR failed");
    } finally {
      setOcrBusy(false);
    }
  };

  // Page operations
  const handlePageRotate = (pageIndex: number, delta: number) => {
    commitState(
      (prev) => ({
        ...prev,
        pages: prev.pages.map((p, idx) =>
          idx === pageIndex ? { ...p, rotation_delta: (p.rotation_delta + delta + 360) % 360 } : p
        ),
      }),
      `Rotate page ${pageIndex + 1}`
    );
  };

  const handlePageDelete = (pageIndex: number) => {
    if (!editorState || editorState.pages.length <= 1) return;
    commitState(
      (prev) => {
        const pages = prev.pages.filter((_, idx) => idx !== pageIndex);
        const remap = (idx: number) => (idx > pageIndex ? idx - 1 : idx);
        return {
          ...prev,
          pages,
          texts: prev.texts.filter((t) => t.page_index !== pageIndex).map((t) => ({ ...t, page_index: remap(t.page_index) })),
          images: prev.images.filter((im) => im.page_index !== pageIndex).map((im) => ({ ...im, page_index: remap(im.page_index) })),
          shapes: prev.shapes.filter((s) => s.page_index !== pageIndex).map((s) => ({ ...s, page_index: remap(s.page_index) })),
          annotations: prev.annotations.filter((a) => a.page_index !== pageIndex).map((a) => ({ ...a, page_index: remap(a.page_index) })),
          links: prev.links.filter((l) => l.page_index !== pageIndex).map((l) => ({ ...l, page_index: remap(l.page_index) })),
          form_fields: prev.form_fields.filter((f) => f.page_index !== pageIndex).map((f) => ({ ...f, page_index: remap(f.page_index) })),
        };
      },
      `Delete page ${pageIndex + 1}`
    );
  };

  const handlePageInsertBlank = (atIndex: number) => {
    commitState(
      (prev) => {
        const ref = prev.pages[Math.min(atIndex, prev.pages.length - 1)] || { width: 595, height: 842 };
        const blank = {
          uid: `blank_${Date.now()}`,
          source_page_index: null,
          width: ref.width,
          height: ref.height,
          rotation_delta: 0,
          base_rotation: 0,
          is_scanned: false,
          scan_reason: null,
          has_ocr_layer: false,
          tables: [],
        };
        const pages = [...prev.pages];
        pages.splice(atIndex, 0, blank);
        const shift = (idx: number) => (idx >= atIndex ? idx + 1 : idx);
        return {
          ...prev,
          pages,
          texts: prev.texts.map((t) => ({ ...t, page_index: shift(t.page_index) })),
          images: prev.images.map((im) => ({ ...im, page_index: shift(im.page_index) })),
          shapes: prev.shapes.map((s) => ({ ...s, page_index: shift(s.page_index) })),
          annotations: prev.annotations.map((a) => ({ ...a, page_index: shift(a.page_index) })),
          links: prev.links.map((l) => ({ ...l, page_index: shift(l.page_index) })),
          form_fields: prev.form_fields.map((f) => ({ ...f, page_index: shift(f.page_index) })),
        };
      },
      `Insert blank page at ${atIndex + 1}`
    );
  };

  const handleMovePage = (fromIndex: number, toIndex: number) => {
    if (!editorState || fromIndex === toIndex) return;
    commitState(
      (prev) => {
        const pages = [...prev.pages];
        const [moved] = pages.splice(fromIndex, 1);
        pages.splice(toIndex, 0, moved);
        const oldToNew = new Map<number, number>();
        prev.pages.forEach((p, oldIdx) => {
          oldToNew.set(oldIdx, pages.findIndex((np) => np.uid === p.uid));
        });
        const mapIdx = (idx: number) => oldToNew.get(idx) ?? idx;
        return {
          ...prev,
          pages,
          texts: prev.texts.map((t) => ({ ...t, page_index: mapIdx(t.page_index) })),
          images: prev.images.map((im) => ({ ...im, page_index: mapIdx(im.page_index) })),
          shapes: prev.shapes.map((s) => ({ ...s, page_index: mapIdx(s.page_index) })),
          annotations: prev.annotations.map((a) => ({ ...a, page_index: mapIdx(a.page_index) })),
          links: prev.links.map((l) => ({ ...l, page_index: mapIdx(l.page_index) })),
          form_fields: prev.form_fields.map((f) => ({ ...f, page_index: mapIdx(f.page_index) })),
        };
      },
      `Move page ${fromIndex + 1} to ${toIndex + 1}`
    );
  };

  // Find & Replace
  const handleFind = (query: string, matchCase: boolean) => {
    setSearchQuery(query);
    setSearchMatchCase(matchCase);
    if (!query.trim() || !editorState) {
      setSearchStatus("");
      return;
    }
    const matches = editorState.texts.filter((t) => {
      if (t.deleted) return false;
      return matchCase ? t.text.includes(query) : t.text.toLowerCase().includes(query.toLowerCase());
    });
    if (matches.length === 0) {
      setSearchStatus("No matches found");
      return;
    }
    setSearchStatus(`Found in ${matches.length} text block(s)`);
    const first = matches[0];
    setCurrentPage(first.page_index);
    pageRefs.current.get(first.page_index)?.scrollIntoView({ behavior: "smooth", block: "start" });
    setSelectedId(first.id);
  };

  const replaceInString = (src: string, q: string, rep: string, matchCase: boolean, all: boolean) => {
    const esc = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const flags = (all ? "g" : "") + (matchCase ? "" : "i");
    return src.replace(new RegExp(esc, flags), rep);
  };

  const handleReplaceOne = (query: string, replacement: string, matchCase: boolean) => {
    if (!query || !editorState) return;
    const target =
      editorState.texts.find(
        (t) =>
          t.id === selectedId &&
          !t.deleted &&
          (matchCase ? t.text.includes(query) : t.text.toLowerCase().includes(query.toLowerCase()))
      ) ||
      editorState.texts.find(
        (t) =>
          !t.deleted &&
          (matchCase ? t.text.includes(query) : t.text.toLowerCase().includes(query.toLowerCase()))
      );
    if (!target) {
      setSearchStatus("No matching text to replace");
      return;
    }
    const nextTxt = replaceInString(target.text, query, replacement, matchCase, false);
    handleUpdateText(target.id, { text: nextTxt, modified: true }, true, `Replace "${query}"`);
    setSearchStatus("Replaced 1 occurrence");
  };

  const handleReplaceAll = (query: string, replacement: string, matchCase: boolean) => {
    if (!query || !editorState) return;
    let count = 0;
    commitState(
      (prev) => ({
        ...prev,
        texts: prev.texts.map((t) => {
          if (t.deleted) return t;
          const hit = matchCase
            ? t.text.includes(query)
            : t.text.toLowerCase().includes(query.toLowerCase());
          if (!hit) return t;
          count++;
          return {
            ...t,
            text: replaceInString(t.text, query, replacement, matchCase, true),
            modified: true,
          };
        }),
      }),
      `Replace all "${query}"`
    );
    setSearchStatus(`Updated ${count} text block(s)`);
  };

  // Save / Apply Changes
  const handleConfirmSave = async (opts?: { outputFilename?: string; flatten?: boolean }) => {
    if (!docModel || !editorState) return;
    // Remove untouched "Type your text" placeholder boxes cleanly
    const cleanedState: EditorDocumentState = {
      ...editorState,
      texts: editorState.texts.filter((t) => t.is_existing || t.text.trim() !== "Type your text"),
    };
    setSaving(true);
    try {
      const res = await saveDocumentEdits(docModel, cleanedState, opts);
      setSaveResult(res);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to save document");
    } finally {
      setSaving(false);
    }
  };

  const handleReopenSaved = async () => {
    if (!docModel) return;
    setLoading(true);
    try {
      const prevId = docModel.doc_id;
      const newDoc = await reopenSavedDocument(prevId);
      loadDocument(newDoc, prevId);
      showToast("Reopened modified PDF from disk");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to reopen PDF");
    } finally {
      setLoading(false);
    }
  };

  const pendingChangeCount = useMemo(() => {
    if (!editorState || !docModel) return 0;
    let n = 0;
    n += editorState.texts.filter((t) => (!t.is_existing && !t.deleted) || t.modified || t.deleted).length;
    n += editorState.images.filter((i) => (!i.is_existing && !i.deleted) || i.modified || i.deleted || i.replaced).length;
    n += editorState.shapes.length;
    n += editorState.annotations.filter((a) => !a.is_existing || a.deleted).length;
    n += editorState.links.filter((l) => !l.is_existing || l.modified || l.deleted).length;
    n += editorState.form_fields.filter((f) => !f.is_existing || f.modified || f.deleted).length;
    if (editorState.watermark?.text.trim()) n += 1;
    n += editorState.pages.filter((p) => p.rotation_delta !== 0 || p.source_page_index === null).length;
    if (editorState.pages.length !== docModel.page_count) n += 1;
    return n;
  }, [editorState, docModel]);

  const scannedPagesUnprocessed = useMemo(() => {
    if (!editorState) return [];
    return editorState.pages
      .map((p, idx) => ({ p, idx }))
      .filter(({ p }) => p.is_scanned && !p.has_ocr_layer);
  }, [editorState]);

  return (
    <div>
      {/* Top App Bar */}
      <header className="app-header">
        <div
          className="brand"
          onClick={() => {
            if (!docModel || window.confirm("Close this document and return to Upload screen? Unsaved changes will be cleared.")) {
              if (docModel) closeDocumentSession(docModel.doc_id);
              setDocModel(null);
              setEditorState(null);
            }
          }}
        >
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
            <defs>
              <linearGradient id="pf-grad" x1="0" y1="0" x2="28" y2="28" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#4F46E5" />
                <stop offset="100%" stopColor="#2563EB" />
              </linearGradient>
            </defs>
            <rect width="28" height="28" rx="7" fill="url(#pf-grad)" />
            <path d="M8.5 6.5H16.5L20.5 10.5V21.5H8.5V6.5Z" stroke="white" strokeWidth="1.6" strokeLinejoin="round" />
            <path d="M16.5 6.5V10.5H20.5" stroke="white" strokeWidth="1.6" strokeLinejoin="round" />
            <path d="M10.8 14.5C12.2 13.1 13.7 13.1 15 14.5C16.3 15.9 17.6 15.9 18.8 14.5" stroke="white" strokeWidth="1.6" strokeLinecap="round" />
            <path d="M10.8 18.2H16.2" stroke="white" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
          <span className="brand-name">Paperflow</span>
          <span className="brand-badge">Precision PDF Editor</span>
        </div>

        <div className="header-meta">
          <div className="theme-switcher" role="group" aria-label="Color theme">
            <button
              type="button"
              className={`theme-btn ${theme === "light" ? "active" : ""}`}
              title="Light theme"
              onClick={() => setTheme("light")}
            >
              <Sun size={12} /> <span className="theme-btn-label">Light</span>
            </button>
            <button
              type="button"
              className={`theme-btn ${theme === "dark" ? "active" : ""}`}
              title="Dark studio theme"
              onClick={() => setTheme("dark")}
            >
              <Moon size={12} /> <span className="theme-btn-label">Dark</span>
            </button>
            <button
              type="button"
              className={`theme-btn ${theme === "sepia" ? "active" : ""}`}
              title="Warm paper theme"
              onClick={() => setTheme("sepia")}
            >
              <BookOpen size={12} /> <span className="theme-btn-label">Warm</span>
            </button>
          </div>
          {docModel && (
            <>
              <span className="header-filename" style={{ fontWeight: 500, color: "var(--ff-ink)" }}>
                {docModel.filename}
              </span>
              <span className="header-page-count">
                ({editorState?.pages.length ?? docModel.page_count} pages)
              </span>
              <input
                ref={topFileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                style={{ display: "none" }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleUpload(f);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                className="header-btn"
                onClick={() => topFileInputRef.current?.click()}
              >
                <FileUp size={14} />
                <span className="header-btn-label">Open Another PDF</span>
              </button>
            </>
          )}
        </div>
      </header>

      {toastMsg && <div className="hint-toast">{toastMsg}</div>}

      {!docModel || !editorState ? (
        <UploadScreen
          loading={loading}
          error={errorMsg}
          onUploadFile={handleUpload}
          onCreateBlank={handleBlank}
        />
      ) : (
        <div className="editor-shell">
          <TopToolbar
            activeTool={activeTool}
            selectionMode={selectionMode}
            onChangeSelectionMode={setSelectionMode}
            activeShapeKind={activeShapeKind}
            activeFormKind={activeFormKind}
            annotColor={annotColor}
            showAnnotations={showAnnotations}
            hasWatermark={Boolean(editorState.watermark?.text.trim())}
            zoom={zoom}
            canUndo={undoStack.length > 0}
            canRedo={redoStack.length > 0}
            undoCount={undoStack.length}
            onSelectTool={(t) => {
              setActiveTool(t);
              if (t === "delete-existing-image") {
                showToast("Click any existing image on a page to delete it");
              } else if (t === "blackout") {
                showToast("Drag across sensitive content to permanently redact & blackout");
              } else if (t === "erase") {
                showToast("Drag across unwanted marks to permanently erase content");
              } else if (t === "check" || t === "cross" || t === "circle") {
                showToast(`Click anywhere (or drag) to place ${t} mark`);
              } else if (t === "date") {
                showToast("Click anywhere on a page to insert today's date");
              }
            }}
            onSelectShape={(k) => {
              setActiveShapeKind(k);
              setActiveTool("shape");
              showToast(`Drag on any page to draw ${k} (ESC to cancel)`);
            }}
            onSelectForm={(k) => {
              setActiveFormKind(k);
              setActiveTool("form");
              showToast(`Drag on any page to place ${k} field`);
            }}
            onSelectAnnot={(k, col) => {
              if (col) setAnnotColor(col);
              setActiveTool(k);
              showToast(
                k === "comment"
                  ? "Click anywhere on a page to add a comment"
                  : `Drag on any page to ${k}`
              );
            }}
            onToggleAnnotations={() => setShowAnnotations((v) => !v)}
            onOpenFindReplace={() => setFindOpen(true)}
            onUploadNewImage={handleUploadNewImage}
            onMergePdfFile={handleMergePdfFile}
            onOpenStampModal={() => setStampOpen(true)}
            onOpenSignModal={(mode = "signature") => {
              setSignMode(mode);
              setSignOpen(true);
            }}
            onOpenWatermarkModal={() => setWatermarkOpen(true)}
            onUndo={handleUndo}
            onRedo={handleRedo}
            onOpenUndoHistory={() => setUndoModalOpen(true)}
            onChangeZoom={setZoom}
          />

          {scannedPagesUnprocessed.length > 0 && (
            <div className="scan-banner">
              <ScanText size={16} />
              <span>
                Scanned PDF detected on {scannedPagesUnprocessed.length} page(s) — run offline
                Windows OCR to make scanned text directly editable and searchable.
              </span>
              <button type="button" disabled={ocrBusy} onClick={() => handleRunOcr()}>
                {ocrBusy ? "Running Windows OCR..." : "Run OCR & Make Editable"}
              </button>
            </div>
          )}

          <div className="workspace-body">
            {/* Scrollable Pages Area */}
            <div className="pages-scroller">
              {editorState.pages.map((pState, idx) => (
                <PageCanvas
                  key={pState.uid}
                  docModel={docModel}
                  pageIndex={idx}
                  pageState={pState}
                  totalPages={editorState.pages.length}
                  zoom={zoom}
                  activeTool={activeTool}
                  selectionMode={selectionMode}
                  activeShapeKind={activeShapeKind}
                  activeFormKind={activeFormKind}
                  annotColor={annotColor}
                  showAnnotations={showAnnotations}
                  watermark={editorState.watermark}
                  texts={editorState.texts}
                  images={editorState.images}
                  shapes={editorState.shapes}
                  annotations={editorState.annotations}
                  links={editorState.links}
                  formFields={editorState.form_fields}
                  selectedId={selectedId}
                  editingTextId={editingTextId}
                  searchQuery={searchQuery}
                  searchMatchCase={searchMatchCase}
                  onSelectItem={handleSelectItem}
                  onSnapshotUndo={pushUndoSnapshot}
                  onUpdateText={handleUpdateText}
                  onSplitWord={handleSplitWord}
                  onSplitLine={handleSplitLine}
                  onAddText={handleAddText}
                  onAddDate={handleAddDate}
                  onDuplicateText={handleDuplicateText}
                  onDeleteText={handleDeleteText}
                  onUpdateImage={handleUpdateImage}
                  onReplaceImageFile={handleReplaceImageFile}
                  onDuplicateImage={handleDuplicateImage}
                  onDeleteImage={handleDeleteImage}
                  onAddShape={(shp) => {
                    commitState((prev) => ({ ...prev, shapes: [...prev.shapes, shp] }), `Add ${shp.kind}`);
                    setSelectedId(shp.id);
                    setActiveTool("text");
                  }}
                  onUpdateShape={(id, patch, recordUndo = true, desc = "Style shape") =>
                    commitState(
                      (prev) => ({
                        ...prev,
                        shapes: prev.shapes.map((s) => (s.id === id ? { ...s, ...patch } : s)),
                      }),
                      desc,
                      recordUndo
                    )
                  }
                  onDeleteShape={(id) => {
                    commitState(
                      (prev) => ({ ...prev, shapes: prev.shapes.filter((s) => s.id !== id) }),
                      "Delete shape"
                    );
                    setSelectedId(null);
                  }}
                  onAddAnnotation={(ann) =>
                    commitState(
                      (prev) => ({ ...prev, annotations: [...prev.annotations, ann] }),
                      `Add ${ann.kind}`
                    )
                  }
                  onDeleteAnnotation={(id) =>
                    commitState(
                      (prev) => ({
                        ...prev,
                        annotations: prev.annotations.map((a) =>
                          a.id === id ? { ...a, deleted: true } : a
                        ),
                      }),
                      "Delete annotation"
                    )
                  }
                  onAddLink={(lnk) =>
                    commitState((prev) => ({ ...prev, links: [...prev.links, lnk] }), "Add link")
                  }
                  onDeleteLink={(id) =>
                    commitState(
                      (prev) => ({
                        ...prev,
                        links: prev.links.map((l) => (l.id === id ? { ...l, deleted: true } : l)),
                      }),
                      "Delete link"
                    )
                  }
                  onAddFormField={(ff) =>
                    commitState(
                      (prev) => ({ ...prev, form_fields: [...prev.form_fields, ff] }),
                      "Add form field"
                    )
                  }
                  onUpdateFormField={(id, patch) =>
                    commitState(
                      (prev) => ({
                        ...prev,
                        form_fields: prev.form_fields.map((f) =>
                          f.id === id ? { ...f, ...patch } : f
                        ),
                      }),
                      "Update form field"
                    )
                  }
                  onDeleteFormField={(id) =>
                    commitState(
                      (prev) => ({
                        ...prev,
                        form_fields: prev.form_fields.map((f) =>
                          f.id === id ? { ...f, deleted: true } : f
                        ),
                      }),
                      "Delete form field"
                    )
                  }
                  onPageRotate={handlePageRotate}
                  onPageDelete={handlePageDelete}
                  onPageInsertBlank={handlePageInsertBlank}
                  onChangeZoom={setZoom}
                  registerPageRef={(i, el) => {
                    if (el) pageRefs.current.set(i, el);
                    else pageRefs.current.delete(i);
                  }}
                />
              ))}

              <button
                type="button"
                className="insert-page-btn"
                onClick={() => handlePageInsertBlank(editorState.pages.length)}
              >
                <PlusCircle size={13} /> Insert page here
              </button>
            </div>

            {/* Right Vertical Dock */}
            {!sidePanelMode && (
              <div className="right-dock">
                <button
                  type="button"
                  title="Page thumbnails & navigation"
                  onClick={() => setSidePanelMode("thumbnails")}
                >
                  <Layers size={16} />
                </button>
                <button
                  type="button"
                  title="Comments"
                  onClick={() => setSidePanelMode("comments")}
                >
                  <MessageSquare size={16} />
                </button>
              </div>
            )}

            {/* Collapsible Right Panel */}
            <ThumbnailSidebar
              mode={sidePanelMode}
              docId={docModel.doc_id}
              pages={editorState.pages}
              currentPage={currentPage}
              comments={editorState.annotations}
              onClose={() => setSidePanelMode(null)}
              onJumpToPage={(idx) => {
                setCurrentPage(idx);
                pageRefs.current.get(idx)?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
              onMovePage={handleMovePage}
              onDeleteComment={(id) =>
                commitState(
                  (prev) => ({
                    ...prev,
                    annotations: prev.annotations.map((a) =>
                      a.id === id ? { ...a, deleted: true } : a
                    ),
                  }),
                  "Delete comment"
                )
              }
            />
          </div>

          {/* Sticky Bottom Save Bar */}
          <div className="bottom-fixed-bar">
            <div className="bottom-pill">
              {pendingChangeCount > 0 && (
                <span className="changes-counter">
                  {pendingChangeCount} edit{pendingChangeCount === 1 ? "" : "s"} pending
                </span>
              )}
              <button
                type="button"
                id="save-pdf-btn"
                className="btn-brand-save"
                style={{ padding: "10px 24px", fontSize: 15 }}
                disabled={saving}
                onClick={() => {
                  setSaveResult(null);
                  setExportOpen(true);
                }}
              >
                {saving ? "Exporting PDF..." : "Done & Export"}
                <ChevronRight size={18} />
              </button>
            </div>
          </div>

          {/* Modals */}
          <FindReplaceModal
            open={findOpen}
            matchCount={0}
            statusMsg={searchStatus}
            onClose={() => {
              setFindOpen(false);
              setSearchQuery("");
            }}
            onFind={handleFind}
            onReplaceOne={handleReplaceOne}
            onReplaceAll={handleReplaceAll}
          />

          <StampModal
            open={stampOpen}
            onClose={() => setStampOpen(false)}
            onPlaceStamp={(dataUrl) => {
              const p = editorState.pages[currentPage];
              placeImageAt(currentPage, p ? p.width * 0.3 : 160, p ? p.height * 0.2 : 140, dataUrl);
            }}
          />

          <SignatureModal
            open={signOpen}
            initialMode={signMode}
            savedMarks={savedSignatures}
            onClose={() => setSignOpen(false)}
            onPlaceSignature={(dataUrl, kind) => {
              setSavedSignatures((prev) =>
                prev.some((s) => s.dataUrl === dataUrl)
                  ? prev
                  : [...prev, { id: `sig_${Date.now()}`, kind, dataUrl }]
              );
              const p = editorState.pages[currentPage];
              placeImageAt(currentPage, p ? p.width * 0.3 : 160, p ? p.height * 0.65 : 500, dataUrl);
            }}
          />

          <WatermarkModal
            open={watermarkOpen}
            currentWatermark={editorState.watermark}
            currentPageIndex={currentPage}
            onClose={() => setWatermarkOpen(false)}
            onApply={(wm: WatermarkConfig | null) =>
              commitState((prev) => ({ ...prev, watermark: wm }), wm ? "Apply watermark" : "Remove watermark")
            }
          />

          <UndoHistoryModal
            open={undoModalOpen}
            descriptions={undoStack.map((u) => u.desc)}
            onClose={() => setUndoModalOpen(false)}
            onUndoSteps={handleUndoSteps}
          />

          <FontReplacementModal
            info={fontWarning}
            availableFonts={[
              ...docModel.builtin_fonts.map((b) => b.family),
              ...docModel.system_fonts,
            ]}
            onKeepOriginal={() => setFontWarning(null)}
            onChooseReplacement={(fam) => {
              if (fontWarning) {
                handleUpdateText(
                  fontWarning.blockId,
                  { font_family: fam, use_original_font: false },
                  true,
                  `Replace font with ${fam}`
                );
              }
              setFontWarning(null);
            }}
          />

          <ExportResultModal
            open={exportOpen}
            docId={docModel.doc_id}
            defaultFilename={docModel.filename}
            saving={saving}
            result={saveResult}
            onConfirmSave={(opts) => handleConfirmSave(opts)}
            onClose={() => {
              setExportOpen(false);
              setSaveResult(null);
            }}
            onReopenSaved={() => {
              setExportOpen(false);
              setSaveResult(null);
              handleReopenSaved();
            }}
          />
        </div>
      )}
    </div>
  );
};
