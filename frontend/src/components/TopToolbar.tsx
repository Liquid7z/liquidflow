import React, { useEffect, useRef, useState } from "react";
import {
  Calendar,
  Check,
  ChevronDown,
  Circle,
  Droplets,
  Eraser,
  Eye,
  EyeOff,
  FilePlus,
  FormInput,
  Highlighter,
  History,
  Image as ImageIcon,
  Link2,
  MessageSquare,
  PenTool,
  Redo2,
  Search,
  Shapes,
  ShieldAlert,
  Stamp,
  Strikethrough,
  Trash2,
  Type,
  Underline,
  Undo2,
  X as XIcon,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { FormKind, SelectionGranularity, ShapeKind, ToolId } from "../types/editor";

interface TopToolbarProps {
  activeTool: ToolId;
  selectionMode: SelectionGranularity;
  activeShapeKind: ShapeKind;
  activeFormKind: FormKind;
  annotColor: string;
  showAnnotations: boolean;
  hasWatermark: boolean;
  zoom: number;
  canUndo: boolean;
  canRedo: boolean;
  undoCount: number;
  onSelectTool: (tool: ToolId) => void;
  onChangeSelectionMode: (mode: SelectionGranularity) => void;
  onSelectShape: (kind: ShapeKind) => void;
  onSelectForm: (kind: FormKind) => void;
  onSelectAnnot: (kind: "highlight" | "underline" | "strikeout" | "draw" | "comment", color?: string) => void;
  onToggleAnnotations: () => void;
  onOpenFindReplace: () => void;
  onUploadNewImage: (file: File) => void;
  onMergePdfFile: (file: File) => void;
  onOpenStampModal: () => void;
  onOpenSignModal: (mode?: "signature" | "initials") => void;
  onOpenWatermarkModal: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onOpenUndoHistory: () => void;
  onChangeZoom: (z: number) => void;
}

const ANNOT_COLORS = ["#FFD500", "#ef4444", "#22c55e", "#0ea5e9", "#111827"];

export const TopToolbar: React.FC<TopToolbarProps> = ({
  activeTool,
  selectionMode,
  activeShapeKind,
  activeFormKind,
  annotColor,
  showAnnotations,
  hasWatermark,
  zoom,
  canUndo,
  canRedo,
  undoCount,
  onSelectTool,
  onChangeSelectionMode,
  onSelectShape,
  onSelectForm,
  onSelectAnnot,
  onToggleAnnotations,
  onOpenFindReplace,
  onUploadNewImage,
  onMergePdfFile,
  onOpenStampModal,
  onOpenSignModal,
  onOpenWatermarkModal,
  onUndo,
  onRedo,
  onOpenUndoHistory,
  onChangeZoom,
}) => {
  const [openMenu, setOpenMenu] = useState<string | null>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const imgInputRef = useRef<HTMLInputElement>(null);
  const mergeInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (barRef.current && !barRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  return (
    <div className="tools-bar" ref={barRef}>
      <input
        ref={imgInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onUploadNewImage(f);
          e.target.value = "";
        }}
      />
      <input
        ref={mergeInputRef}
        type="file"
        accept=".pdf,application/pdf"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onMergePdfFile(f);
          e.target.value = "";
        }}
      />

      <div className="studio-tool-group" role="group" aria-label="Tools">
        {/* Text + dropdown */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${activeTool === "text" ? "active" : ""}`}
            onClick={() => {
              onSelectTool("text");
              setOpenMenu(null);
            }}
            title="Edit existing text or click page to add text"
          >
            <Type size={15} />
            <span>Text</span>
          </button>
          <button
            type="button"
            className="tool-split-caret"
            onClick={() => setOpenMenu(openMenu === "text" ? null : "text")}
            title="More text tools"
          >
            <ChevronDown size={13} />
          </button>
          {openMenu === "text" && (
            <div className="tool-dropdown">
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  setOpenMenu(null);
                  onOpenFindReplace();
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Search size={14} /> Find &amp; Replace
                </span>
                <span style={{ fontSize: 11, color: "#94a3b8" }}>Ctrl+F</span>
              </button>
            </div>
          )}
        </div>

        {/* Links */}
        <button
          type="button"
          className={`tool-btn ${activeTool === "link" ? "active" : ""}`}
          onClick={() => {
            onSelectTool("link");
            setOpenMenu(null);
          }}
          title="Add or edit PDF hyperlinks"
        >
          <Link2 size={15} />
          <span>Links</span>
        </button>

        {/* Forms */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${activeTool === "form" ? "active" : ""}`}
            onClick={() => setOpenMenu(openMenu === "forms" ? null : "forms")}
            title="Fill existing form fields or add new form fields"
          >
            <FormInput size={15} />
            <span>Forms</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "forms" && (
            <div className="tool-dropdown">
              <div className="dropdown-header">Add Form Field</div>
              {(
                [
                  ["text", "Text Box (Single Line)"],
                  ["textarea", "Multiline Textarea"],
                  ["checkbox", "Checkbox"],
                  ["dropdown", "Drop-down List"],
                ] as [FormKind, string][]
              ).map(([kind, label]) => (
                <button
                  key={kind}
                  type="button"
                  className="dropdown-item"
                  onClick={() => {
                    onSelectForm(kind);
                    setOpenMenu(null);
                  }}
                >
                  <span>{label}</span>
                  {activeTool === "form" && activeFormKind === kind && <span>✓</span>}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Images */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${
              activeTool === "image" || activeTool === "delete-existing-image" ? "active" : ""
            }`}
            onClick={() => setOpenMenu(openMenu === "images" ? null : "images")}
            title="Add, replace, move, resize, or delete images"
          >
            <ImageIcon size={15} />
            <span>Images</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "images" && (
            <div className="tool-dropdown">
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  setOpenMenu(null);
                  imgInputRef.current?.click();
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <ImageIcon size={14} /> + New Image
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectTool("delete-existing-image");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Trash2 size={14} /> Delete existing image
                </span>
              </button>
              <div className="dropdown-divider" />
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  setOpenMenu(null);
                  onOpenStampModal();
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Stamp size={14} /> New Stamp
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Quick Form Marks: Check, Cross, Circle, Date (pdfFiller workflow) */}
        <div className="studio-sep" />
        <button
          type="button"
          className={`tool-btn ${activeTool === "check" ? "active" : ""}`}
          onClick={() => {
            onSelectTool("check");
            setOpenMenu(null);
          }}
          aria-label="Check"
          title="Click page to place checkmark (✓)"
          style={{ padding: "0 8px" }}
        >
          <Check size={15} />
        </button>
        <button
          type="button"
          className={`tool-btn ${activeTool === "cross" ? "active" : ""}`}
          onClick={() => {
            onSelectTool("cross");
            setOpenMenu(null);
          }}
          aria-label="Cross"
          title="Click page to place cross mark (✗)"
          style={{ padding: "0 8px" }}
        >
          <XIcon size={15} />
        </button>
        <button
          type="button"
          className={`tool-btn ${activeTool === "circle" ? "active" : ""}`}
          onClick={() => {
            onSelectTool("circle");
            setOpenMenu(null);
          }}
          aria-label="Circle"
          title="Click or drag to circle an option (○)"
          style={{ padding: "0 8px" }}
        >
          <Circle size={14} />
        </button>
        <button
          type="button"
          className={`tool-btn ${activeTool === "date" ? "active" : ""}`}
          onClick={() => {
            onSelectTool("date");
            setOpenMenu(null);
          }}
          title="Click page to stamp today's date"
        >
          <Calendar size={14} />
          <span>Date</span>
        </button>

        {/* Sign & Initials */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className="tool-btn"
            onClick={() => setOpenMenu(openMenu === "sign" ? null : "sign")}
            title="Place signature or initials"
          >
            <PenTool size={15} />
            <span>Sign</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "sign" && (
            <div className="tool-dropdown">
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  setOpenMenu(null);
                  onOpenSignModal("signature");
                }}
              >
                <span>Signature</span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  setOpenMenu(null);
                  onOpenSignModal("initials");
                }}
              >
                <span>Initials</span>
              </button>
            </div>
          )}
        </div>

        {/* Erase & Permanent Blackout */}
        <div className="studio-sep" />
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${
              activeTool === "erase" || activeTool === "blackout" || activeTool === "whiteout"
                ? "active"
                : ""
            }`}
            onClick={() => setOpenMenu(openMenu === "redact" ? null : "redact")}
            title="True Erase or Permanent Blackout Redaction"
          >
            <Eraser size={15} />
            <span>Redact</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "redact" && (
            <div className="tool-dropdown" style={{ minWidth: 230 }}>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectTool("erase");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Eraser size={14} /> Erase (Remove Content)
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectTool("blackout");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <ShieldAlert size={14} /> Blackout (Permanent Redact)
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Annotate */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${
              ["highlight", "underline", "strikeout", "draw", "comment"].includes(activeTool)
                ? "active"
                : ""
            }`}
            onClick={() => setOpenMenu(openMenu === "annotate" ? null : "annotate")}
            title="Highlight, underline, strike out, freehand draw, or comment"
          >
            <Highlighter size={15} />
            <span>Annotate</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "annotate" && (
            <div className="tool-dropdown" style={{ minWidth: 230 }}>
              <button type="button" className="dropdown-item" onClick={() => onToggleAnnotations()}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  {showAnnotations ? <Eye size={14} /> : <EyeOff size={14} />}
                  {showAnnotations ? "Hide annotations" : "Show annotations"}
                </span>
              </button>
              <div className="dropdown-divider" />
              <div className="dropdown-header">Color</div>
              <div className="color-dots-row">
                {ANNOT_COLORS.map((c) => (
                  <button
                    key={c}
                    type="button"
                    className={`color-dot ${annotColor === c ? "selected" : ""}`}
                    style={{ background: c }}
                    onClick={() => {
                      const k = ["highlight", "underline", "strikeout", "draw", "comment"].includes(
                        activeTool
                      )
                        ? (activeTool as "highlight" | "underline" | "strikeout" | "draw" | "comment")
                        : "highlight";
                      onSelectAnnot(k, c);
                    }}
                  />
                ))}
              </div>
              <div className="dropdown-divider" />
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectAnnot("highlight");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Highlighter size={14} /> Highlight
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectAnnot("underline");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Underline size={14} /> Underline
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectAnnot("strikeout");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Strikethrough size={14} /> Strike out
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectAnnot("draw");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <PenTool size={14} /> Freehand Draw
                </span>
              </button>
              <button
                type="button"
                className="dropdown-item"
                onClick={() => {
                  onSelectAnnot("comment");
                  setOpenMenu(null);
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <MessageSquare size={14} /> Comment
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Shapes */}
        <div className="tool-btn-wrap">
          <button
            type="button"
            className={`tool-btn ${activeTool === "shape" ? "active" : ""}`}
            onClick={() => setOpenMenu(openMenu === "shapes" ? null : "shapes")}
            title="Add rectangles, ellipses, lines, or arrows"
          >
            <Shapes size={15} />
            <span>Shapes</span>
            <ChevronDown size={13} />
          </button>
          {openMenu === "shapes" && (
            <div className="tool-dropdown">
              {(
                [
                  ["rectangle", "Rectangle"],
                  ["ellipse", "Ellipse"],
                  ["line", "Line"],
                  ["arrow", "Arrow"],
                ] as [ShapeKind, string][]
              ).map(([kind, label]) => (
                <button
                  key={kind}
                  type="button"
                  className="dropdown-item"
                  onClick={() => {
                    onSelectShape(kind);
                    setOpenMenu(null);
                  }}
                >
                  <span>{label}</span>
                  {activeTool === "shape" && activeShapeKind === kind && <span>✓</span>}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Watermark & Merge PDF */}
        <div className="studio-sep" />
        <button
          type="button"
          className={`tool-btn ${hasWatermark ? "active" : ""}`}
          onClick={() => {
            setOpenMenu(null);
            onOpenWatermarkModal();
          }}
          title="Add or edit document watermark"
        >
          <Droplets size={15} />
          <span>Watermark</span>
        </button>
        <button
          type="button"
          className="tool-btn"
          onClick={() => {
            setOpenMenu(null);
            mergeInputRef.current?.click();
          }}
          title="Merge pages from another PDF"
        >
          <FilePlus size={15} />
          <span>Merge</span>
        </button>

        {/* Undo / Redo + History */}
        <div className="studio-sep" />
        <button
          type="button"
          className="tool-btn"
          disabled={!canUndo}
          onClick={onUndo}
          title="Undo (Ctrl+Z)"
        >
          <Undo2 size={15} />
          <span>Undo</span>
        </button>
        <button
          type="button"
          className="tool-btn"
          disabled={!canRedo}
          onClick={onRedo}
          title="Redo (Ctrl+Y)"
        >
          <Redo2 size={15} />
        </button>
        <button
          type="button"
          className="tool-btn"
          onClick={onOpenUndoHistory}
          title="View edit history"
        >
          <History size={14} />
          {undoCount > 0 && <span style={{ fontSize: 11 }}>{undoCount}</span>}
        </button>
      </div>

      {/* Selection Granularity Selector */}
      {activeTool === "text" && (
        <div className="granularity-pill" role="group" aria-label="Selection mode">
          {(
            [
              ["smart", "Smart / Cell"],
              ["word", "Word"],
              ["line", "Line"],
              ["paragraph", "Block"],
            ] as [SelectionGranularity, string][]
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              className={selectionMode === mode ? "active" : ""}
              onClick={() => onChangeSelectionMode(mode)}
              title={`Select by ${label.toLowerCase()}`}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {/* Global Zoom Controls */}
      <div className="zoom-pill" title="Zoom document">
        <button
          type="button"
          onClick={() => onChangeZoom(Math.max(0.5, Number((zoom - 0.15).toFixed(2))))}
          title="Zoom out"
        >
          <ZoomOut size={14} />
        </button>
        <select
          value={String(Math.round(zoom * 100))}
          onChange={(e) => onChangeZoom(Number(e.target.value) / 100)}
        >
          {[50, 75, 85, 100, 115, 125, 150, 175, 200].map((pct) => (
            <option key={pct} value={pct}>
              {pct}%
            </option>
          ))}
          {![50, 75, 85, 100, 115, 125, 150, 175, 200].includes(Math.round(zoom * 100)) && (
            <option value={Math.round(zoom * 100)}>{Math.round(zoom * 100)}%</option>
          )}
        </select>
        <button
          type="button"
          onClick={() => onChangeZoom(Math.min(2.5, Number((zoom + 0.15).toFixed(2))))}
          title="Zoom in"
        >
          <ZoomIn size={14} />
        </button>
      </div>
    </div>
  );
};
