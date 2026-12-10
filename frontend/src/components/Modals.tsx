import React, { useEffect, useRef, useState } from "react";
import { CheckCircle2, Download, FileArchive, FolderOpen, Printer, Search, X } from "lucide-react";
import { exportImagesZipUrl, getDownloadUrl } from "../api/client";
import type { FontCheckResponse, SaveResult, WatermarkConfig } from "../types/editor";

/* --- Find & Replace Modal --- */
interface FindReplaceModalProps {
  open: boolean;
  matchCount: number;
  statusMsg: string;
  onClose: () => void;
  onFind: (query: string, matchCase: boolean) => void;
  onReplaceOne: (query: string, replacement: string, matchCase: boolean) => void;
  onReplaceAll: (query: string, replacement: string, matchCase: boolean) => void;
}

export const FindReplaceModal: React.FC<FindReplaceModalProps> = ({
  open,
  statusMsg,
  onClose,
  onFind,
  onReplaceOne,
  onReplaceAll,
}) => {
  const [query, setQuery] = useState("");
  const [replacement, setReplacement] = useState("");
  const [matchCase, setMatchCase] = useState(false);

  if (!open) return null;
  return (
    <div
      style={{
        position: "fixed",
        top: 112,
        left: 24,
        width: 390,
        background: "#fff",
        border: "1px solid #cbd5e1",
        borderRadius: 10,
        boxShadow: "0 14px 36px rgba(0,0,0,0.2)",
        zIndex: 180,
      }}
    >
      <div className="modal-header" style={{ padding: "10px 14px", fontSize: 14.5 }}>
        <span>Find &amp; Replace</span>
        <button
          type="button"
          onClick={onClose}
          style={{ background: "none", border: "none", cursor: "pointer" }}
        >
          <X size={16} />
        </button>
      </div>
      <div className="modal-body" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            type="text"
            placeholder="Find"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: 1, padding: "7px 10px", borderRadius: 5, border: "1px solid #cbd5e1" }}
          />
          <input
            type="text"
            placeholder="Replace"
            value={replacement}
            onChange={(e) => setReplacement(e.target.value)}
            style={{ flex: 1, padding: "7px 10px", borderRadius: 5, border: "1px solid #cbd5e1" }}
          />
        </div>
        <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={matchCase}
            onChange={(e) => setMatchCase(e.target.checked)}
          />
          Match case
        </label>
        {statusMsg && <div style={{ fontSize: 12.5, color: "#047857", fontWeight: 500 }}>{statusMsg}</div>}
      </div>
      <div className="modal-footer" style={{ padding: "10px 14px" }}>
        <button type="button" className="btn-secondary" onClick={() => onFind(query, matchCase)}>
          <Search size={13} style={{ verticalAlign: "-2px", marginRight: 4 }} />
          Find
        </button>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => onReplaceOne(query, replacement, matchCase)}
        >
          Replace
        </button>
        <button
          type="button"
          className="btn-primary"
          onClick={() => onReplaceAll(query, replacement, matchCase)}
        >
          Replace all
        </button>
      </div>
    </div>
  );
};

/* --- Font Replacement Modal --- */
interface FontReplacementModalProps {
  info: {
    blockId: string;
    origFamily: string;
    check: FontCheckResponse;
  } | null;
  availableFonts: string[];
  onKeepOriginal: () => void;
  onChooseReplacement: (family: string) => void;
}

export const FontReplacementModal: React.FC<FontReplacementModalProps> = ({
  info,
  availableFonts,
  onKeepOriginal,
  onChooseReplacement,
}) => {
  const [selected, setSelected] = useState("");

  useEffect(() => {
    if (info) setSelected(info.check.suggested_replacement || "Arial");
  }, [info]);

  if (!info) return null;
  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="modal-header">
          <span>Font Replacement</span>
          <button
            type="button"
            onClick={onKeepOriginal}
            style={{ background: "none", border: "none", cursor: "pointer" }}
          >
            <X size={16} />
          </button>
        </div>
        <div className="modal-body">
          <p style={{ marginTop: 0 }}>
            The embedded font <strong>{info.origFamily}</strong> is missing some characters you typed (
            <code>{info.check.missing_chars.join(" ")}</code>).
          </p>
          <p style={{ marginBottom: 8 }}>Choose a replacement font with full character coverage:</p>
          <select
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            style={{ width: "100%", padding: "8px 10px", borderRadius: 6, border: "1px solid #cbd5e1" }}
          >
            {availableFonts.slice(0, 40).map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn-secondary" onClick={onKeepOriginal}>
            Keep original
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={() => onChooseReplacement(selected || info.check.suggested_replacement)}
          >
            Use {selected || info.check.suggested_replacement}
          </button>
        </div>
      </div>
    </div>
  );
};

/* --- Create Stamp Modal --- */
interface StampModalProps {
  open: boolean;
  onClose: () => void;
  onPlaceStamp: (dataUrl: string) => void;
}

const STAMP_COLORS = ["#2B5329", "#2B4B8D", "#C41E3A", "#8B4513", "#4B0082", "#D35400", "#000000"];

export const StampModal: React.FC<StampModalProps> = ({ open, onClose, onPlaceStamp }) => {
  const [subject, setSubject] = useState("Approved");
  const [author, setAuthor] = useState("Reviewer");
  const [includeDate, setIncludeDate] = useState(true);
  const [color, setColor] = useState("#2B5329");

  if (!open) return null;
  const dateStr = new Date().toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
  const subText = includeDate ? `By ${author} on ${dateStr}` : `By ${author}`;

  const handleSave = () => {
    const canvas = document.createElement("canvas");
    canvas.width = 520;
    canvas.height = 120;
    const ctx = canvas.getContext("2d")!;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = color;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.roundRect(10, 10, 500, 100, 18);
    ctx.stroke();
    ctx.fillStyle = color;
    ctx.font = "bold 40px Arial, sans-serif";
    ctx.fillText(subject || "Stamp", 28, 56);
    ctx.font = "19px Arial, sans-serif";
    ctx.fillText(subText, 28, 88);
    onPlaceStamp(canvas.toDataURL("image/png"));
    onClose();
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="modal-header">
          <span>Create Stamp</span>
          <button type="button" onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <div className="modal-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div>
              <label style={{ fontSize: 12, color: "#64748b" }}>Subject</label>
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                style={{ width: "100%", padding: "7px 10px", borderRadius: 6, border: "1px solid #cbd5e1" }}
              />
            </div>
            <div>
              <label style={{ fontSize: 12, color: "#64748b" }}>Author</label>
              <input
                type="text"
                value={author}
                onChange={(e) => setAuthor(e.target.value)}
                style={{ width: "100%", padding: "7px 10px", borderRadius: 6, border: "1px solid #cbd5e1" }}
              />
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <label style={{ fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6 }}>
              <input type="checkbox" checked={includeDate} onChange={(e) => setIncludeDate(e.target.checked)} />
              Include date
            </label>
            <div style={{ display: "flex", gap: 6 }}>
              {STAMP_COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  className={`color-dot ${color === c ? "selected" : ""}`}
                  style={{ background: c, width: 20, height: 20 }}
                  onClick={() => setColor(c)}
                />
              ))}
            </div>
          </div>
          <div
            style={{
              border: `3px solid ${color}`,
              borderRadius: 12,
              padding: "12px 18px",
              color,
              marginTop: 6,
            }}
          >
            <div style={{ fontSize: 26, fontWeight: 700 }}>{subject || "Stamp"}</div>
            <div style={{ fontSize: 13 }}>{subText}</div>
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn-brand-save" style={{ padding: "8px 18px", fontSize: 13.5 }} onClick={handleSave}>
            Place Stamp
          </button>
        </div>
      </div>
    </div>
  );
};

/* --- Create Signature & Initials Modal --- */
export interface SavedSignatureEntry {
  id: string;
  kind: "signature" | "initials";
  dataUrl: string;
}

interface SignatureModalProps {
  open: boolean;
  initialMode?: "signature" | "initials";
  savedMarks: SavedSignatureEntry[];
  onClose: () => void;
  onPlaceSignature: (dataUrl: string, kind: "signature" | "initials") => void;
}

const SIGN_FONTS = [
  "Brush Script MT, cursive",
  "Segoe Script, cursive",
  "Lucida Handwriting, cursive",
  "Georgia, serif",
];

export const SignatureModal: React.FC<SignatureModalProps> = ({
  open,
  initialMode = "signature",
  savedMarks,
  onClose,
  onPlaceSignature,
}) => {
  const [markKind, setMarkKind] = useState<"signature" | "initials">(initialMode);
  const [tab, setTab] = useState<"type" | "draw" | "upload">("type");
  const [typedName, setTypedName] = useState("Alex Morgan");
  const [typedInitials, setTypedInitials] = useState("AM");
  const [fontIdx, setFontIdx] = useState(0);
  const [color, setColor] = useState("#0f172a");
  const padRef = useRef<HTMLCanvasElement>(null);
  const drawingRef = useRef(false);

  useEffect(() => {
    if (open) setMarkKind(initialMode);
  }, [open, initialMode]);

  if (!open) return null;

  const activeText = markKind === "initials" ? typedInitials : typedName;

  const startDraw = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = padRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const ctx = canvas.getContext("2d")!;
    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(e.clientX - rect.left, e.clientY - rect.top);
    drawingRef.current = true;
  };

  const moveDraw = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current || !padRef.current) return;
    const rect = padRef.current.getBoundingClientRect();
    const ctx = padRef.current.getContext("2d")!;
    ctx.lineTo(e.clientX - rect.left, e.clientY - rect.top);
    ctx.stroke();
  };

  const endDraw = () => {
    drawingRef.current = false;
  };

  const handleSave = () => {
    if (tab === "draw" && padRef.current) {
      onPlaceSignature(padRef.current.toDataURL("image/png"), markKind);
      onClose();
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = markKind === "initials" ? 220 : 480;
    canvas.height = 130;
    const ctx = canvas.getContext("2d")!;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = color;
    ctx.font = `italic 52px ${SIGN_FONTS[fontIdx]}`;
    ctx.textBaseline = "middle";
    ctx.fillText(activeText || (markKind === "initials" ? "AM" : "Signature"), 18, 68);
    onPlaceSignature(canvas.toDataURL("image/png"), markKind);
    onClose();
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 580 }}>
        <div className="modal-header">
          <span>Sign &amp; Initials</span>
          <button type="button" onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <div className="modal-body">
          {/* Signature vs Initials Switch */}
          <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
            <button
              type="button"
              className={markKind === "signature" ? "btn-primary" : "btn-secondary"}
              onClick={() => setMarkKind("signature")}
            >
              Full Signature
            </button>
            <button
              type="button"
              className={markKind === "initials" ? "btn-primary" : "btn-secondary"}
              onClick={() => setMarkKind("initials")}
            >
              Initials
            </button>
          </div>

          {/* Saved Marks for quick reuse */}
          {savedMarks.filter((m) => m.kind === markKind).length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 11.5, fontWeight: 600, color: "#64748b", marginBottom: 6 }}>
                Saved {markKind === "signature" ? "Signatures" : "Initials"} (click to place)
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {savedMarks
                  .filter((m) => m.kind === markKind)
                  .map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => {
                        onPlaceSignature(m.dataUrl, m.kind);
                        onClose();
                      }}
                      style={{
                        border: "1px solid #cbd5e1",
                        background: "#f8fafc",
                        borderRadius: 6,
                        padding: "4px 10px",
                        cursor: "pointer",
                        height: 44,
                      }}
                    >
                      <img src={m.dataUrl} alt={m.kind} style={{ height: 34, maxWidth: 130, objectFit: "contain" }} />
                    </button>
                  ))}
              </div>
            </div>
          )}

          <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
            {(["type", "draw", "upload"] as const).map((t) => (
              <button
                key={t}
                type="button"
                className={tab === t ? "btn-primary" : "btn-secondary"}
                onClick={() => setTab(t)}
              >
                {t === "type" ? "Type" : t === "draw" ? "Draw" : "Upload Image"}
              </button>
            ))}
            <div style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center" }}>
              {["#0f172a", "#1d4ed8", "#1e3a8a", "#374151"].map((c) => (
                <button
                  key={c}
                  type="button"
                  className={`color-dot ${color === c ? "selected" : ""}`}
                  style={{ background: c }}
                  onClick={() => setColor(c)}
                />
              ))}
            </div>
          </div>

          {tab === "type" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <input
                type="text"
                value={activeText}
                placeholder={markKind === "initials" ? "e.g. AM" : "Full name"}
                onChange={(e) =>
                  markKind === "initials" ? setTypedInitials(e.target.value) : setTypedName(e.target.value)
                }
                style={{ padding: "8px 12px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: 15 }}
              />
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                {SIGN_FONTS.map((f, i) => (
                  <div
                    key={f}
                    onClick={() => setFontIdx(i)}
                    style={{
                      border: `2px solid ${fontIdx === i ? "#4f46e5" : "#e2e8f0"}`,
                      borderRadius: 6,
                      padding: "12px 10px",
                      fontFamily: f,
                      fontSize: 26,
                      color,
                      cursor: "pointer",
                      textAlign: "center",
                    }}
                  >
                    {activeText || (markKind === "initials" ? "AM" : "Signature")}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "draw" && (
            <div>
              <canvas
                ref={padRef}
                width={530}
                height={175}
                onMouseDown={startDraw}
                onMouseMove={moveDraw}
                onMouseUp={endDraw}
                onMouseLeave={endDraw}
                style={{
                  border: "1px dashed #94a3b8",
                  borderRadius: 8,
                  background: "#fafafa",
                  cursor: "crosshair",
                }}
              />
              <div style={{ marginTop: 6, textAlign: "right" }}>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    const ctx = padRef.current?.getContext("2d");
                    if (ctx && padRef.current) {
                      ctx.clearRect(0, 0, padRef.current.width, padRef.current.height);
                    }
                  }}
                >
                  Clear Pad
                </button>
              </div>
            </div>
          )}

          {tab === "upload" && (
            <input
              type="file"
              accept="image/*"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const reader = new FileReader();
                reader.onload = () => {
                  if (typeof reader.result === "string") {
                    onPlaceSignature(reader.result, markKind);
                    onClose();
                  }
                };
                reader.readAsDataURL(file);
              }}
            />
          )}
        </div>
        {tab !== "upload" && (
          <div className="modal-footer">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="button" className="btn-brand-save" style={{ padding: "8px 18px", fontSize: 13.5 }} onClick={handleSave}>
              Place {markKind === "initials" ? "Initials" : "Signature"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

/* --- Watermark Modal --- */
interface WatermarkModalProps {
  open: boolean;
  currentWatermark: WatermarkConfig | null;
  currentPageIndex: number;
  onClose: () => void;
  onApply: (wm: WatermarkConfig | null) => void;
}

export const WatermarkModal: React.FC<WatermarkModalProps> = ({
  open,
  currentWatermark,
  currentPageIndex,
  onClose,
  onApply,
}) => {
  const [text, setText] = useState(currentWatermark?.text ?? "CONFIDENTIAL");
  const [color, setColor] = useState(currentWatermark?.color ?? "#475569");
  const [opacity, setOpacity] = useState(currentWatermark?.opacity ?? 0.22);
  const [fontSize, setFontSize] = useState(currentWatermark?.font_size ?? 48);
  const [rotation, setRotation] = useState(currentWatermark?.rotation ?? -35);
  const [scope, setScope] = useState<"all" | "current">(currentWatermark?.scope ?? "all");

  useEffect(() => {
    if (open && currentWatermark) {
      setText(currentWatermark.text);
      setColor(currentWatermark.color);
      setOpacity(currentWatermark.opacity);
      setFontSize(currentWatermark.font_size);
      setRotation(currentWatermark.rotation);
      setScope(currentWatermark.scope);
    }
  }, [open, currentWatermark]);

  if (!open) return null;

  return (
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 460 }}>
        <div className="modal-header">
          <span>Document Watermark</span>
          <button type="button" onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <div className="modal-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: "#475569", marginBottom: 4 }}>Presets</div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {["CONFIDENTIAL", "DRAFT", "APPROVED", "INTERNAL ONLY", "COPY"].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className={text === preset ? "btn-primary" : "btn-secondary"}
                  style={{ padding: "4px 10px", fontSize: 11.5 }}
                  onClick={() => setText(preset)}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label style={{ fontSize: 12.5, fontWeight: 600, display: "block", marginBottom: 4 }}>Watermark Text</label>
            <input
              type="text"
              value={text}
              onChange={(e) => setText(e.target.value)}
              style={{ width: "100%", padding: "8px 10px", borderRadius: 6, border: "1px solid #cbd5e1" }}
            />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <label style={{ fontSize: 12.5 }}>
              Opacity: <strong>{Math.round(opacity * 100)}%</strong>
              <input
                type="range"
                min={0.08}
                max={0.65}
                step={0.02}
                value={opacity}
                onChange={(e) => setOpacity(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </label>
            <label style={{ fontSize: 12.5 }}>
              Size: <strong>{fontSize}pt</strong>
              <input
                type="range"
                min={24}
                max={80}
                step={2}
                value={fontSize}
                onChange={(e) => setFontSize(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </label>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <label style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
              Color
              <input type="color" value={color} onChange={(e) => setColor(e.target.value)} />
            </label>
            <label style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
              Angle
              <select
                value={rotation}
                onChange={(e) => setRotation(Number(e.target.value))}
                style={{ padding: "4px 8px", borderRadius: 5, border: "1px solid #cbd5e1" }}
              >
                <option value={-45}>Diagonal (-45°)</option>
                <option value={-35}>Soft Diagonal (-35°)</option>
                <option value={0}>Horizontal (0°)</option>
              </select>
            </label>
            <label style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
              Pages
              <select
                value={scope}
                onChange={(e) => setScope(e.target.value as "all" | "current")}
                style={{ padding: "4px 8px", borderRadius: 5, border: "1px solid #cbd5e1" }}
              >
                <option value="all">All pages</option>
                <option value="current">Current page</option>
              </select>
            </label>
          </div>
        </div>
        <div className="modal-footer">
          {currentWatermark && (
            <button
              type="button"
              className="btn-secondary"
              style={{ marginRight: "auto", color: "#dc2626" }}
              onClick={() => {
                onApply(null);
                onClose();
              }}
            >
              Remove
            </button>
          )}
          <button type="button" className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-brand-save"
            onClick={() => {
              if (!text.trim()) return;
              onApply({
                text: text.trim(),
                color,
                opacity,
                font_size: fontSize,
                rotation,
                scope,
                page_index: currentPageIndex,
              });
              onClose();
            }}
          >
            Apply Watermark
          </button>
        </div>
      </div>
    </div>
  );
};

/* --- Undo History Modal --- */
interface UndoHistoryModalProps {
  open: boolean;
  descriptions: string[];
  onClose: () => void;
  onUndoSteps: (count: number) => void;
}

export const UndoHistoryModal: React.FC<UndoHistoryModalProps> = ({
  open,
  descriptions,
  onClose,
  onUndoSteps,
}) => {
  if (!open) return null;
  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="modal-header">
          <span>Edit History</span>
          <button type="button" onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <div className="modal-body" style={{ maxHeight: 340, overflowY: "auto" }}>
          {descriptions.length === 0 ? (
            <div style={{ color: "var(--ff-muted)", textAlign: "center", padding: 16 }}>No edits recorded yet.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {[...descriptions].reverse().map((desc, idx) => (
                <div
                  key={idx}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "7px 10px",
                    borderRadius: 6,
                    background: "var(--ff-panel)",
                    border: "1px solid var(--ff-border-subtle)",
                    fontSize: 13,
                  }}
                >
                  <span>{desc}</span>
                  <button
                    type="button"
                    className="btn-secondary"
                    style={{ padding: "3px 8px", fontSize: 11.5 }}
                    onClick={() => {
                      onUndoSteps(idx + 1);
                      onClose();
                    }}
                  >
                    Revert to before
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};

/* --- Export & Done Options Modal --- */
interface ExportResultModalProps {
  open: boolean;
  docId: string;
  defaultFilename: string;
  saving: boolean;
  result: SaveResult | null;
  onConfirmSave: (opts: { outputFilename: string; flatten: boolean }) => void;
  onClose: () => void;
  onReopenSaved: () => void;
}

export const ExportResultModal: React.FC<ExportResultModalProps> = ({
  open,
  docId,
  defaultFilename,
  saving,
  result,
  onConfirmSave,
  onClose,
  onReopenSaved,
}) => {
  const [filename, setFilename] = useState(defaultFilename);
  const [flatten, setFlatten] = useState(false);

  useEffect(() => {
    if (open) {
      const stem = defaultFilename.replace(/\.pdf$/i, "") || "document";
      setFilename(`${stem}_edited.pdf`);
    }
  }, [open, defaultFilename]);

  if (!open) return null;

  return (
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 500 }}>
        <div className="modal-header">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8, color: result ? "var(--ff-accent)" : "var(--ff-ink)" }}>
            {result ? <CheckCircle2 size={20} /> : null}
            {result ? "Document Export Ready" : "Export & Save PDF"}
          </span>
          <button type="button" onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <div className="modal-body" style={{ padding: "20px 22px" }}>
          {!result ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <label style={{ fontSize: 12.5, fontWeight: 600, color: "var(--ff-ink-secondary)", display: "block", marginBottom: 4 }}>
                  Output Filename
                </label>
                <input
                  type="text"
                  value={filename}
                  onChange={(e) => setFilename(e.target.value)}
                  style={{ width: "100%", padding: "8px 10px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: 13.5 }}
                />
              </div>
              <label
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  gap: 8,
                  padding: 10,
                  borderRadius: 7,
                  border: "1px solid var(--ff-border-subtle)",
                  background: "var(--ff-panel)",
                  cursor: "pointer",
                  fontSize: 12.5,
                }}
              >
                <input
                  type="checkbox"
                  checked={flatten}
                  onChange={(e) => setFlatten(e.target.checked)}
                  style={{ marginTop: 2 }}
                />
                <span>
                  <strong>Flatten annotations &amp; form fields</strong>
                  <br />
                  <span style={{ color: "var(--ff-muted)" }}>
                    Bakes filled form values and markups permanently into the PDF content so they cannot be altered.
                  </span>
                </span>
              </label>
            </div>
          ) : (
            <div style={{ textAlign: "center" }}>
              <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 4 }}>{result.filename}</div>
              <div style={{ fontSize: 13, color: "var(--ff-muted)", marginBottom: 18 }}>
                {result.page_count} page(s) · {(result.size_bytes / 1024).toFixed(1)} KB
              </div>
              <div style={{ display: "flex", gap: 8, justifyContent: "center", flexWrap: "wrap" }}>
                <a
                  href={getDownloadUrl(result.download_url)}
                  download={result.filename}
                  className="btn-brand-save"
                  style={{ textDecoration: "none", padding: "9px 18px", fontSize: 13.5 }}
                >
                  <Download size={16} /> Download PDF
                </a>
                <a
                  href={exportImagesZipUrl(docId)}
                  className="btn-secondary"
                  style={{ textDecoration: "none", padding: "9px 14px", fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6 }}
                >
                  <FileArchive size={15} /> Export PNGs (.zip)
                </a>
                <button
                  type="button"
                  className="btn-secondary"
                  style={{ padding: "9px 14px", display: "inline-flex", alignItems: "center", gap: 6 }}
                  onClick={() => window.open(getDownloadUrl(result.download_url), "_blank")}
                >
                  <Printer size={15} /> Print / Open
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  style={{ padding: "9px 16px", display: "inline-flex", alignItems: "center", gap: 6 }}
                  onClick={onReopenSaved}
                >
                  <FolderOpen size={15} /> Reopen Modified PDF
                </button>
              </div>
            </div>
          )}
        </div>
        <div className="modal-footer">
          {!result ? (
            <>
              <button type="button" className="btn-secondary" onClick={onClose}>
                Cancel
              </button>
              <button
                type="button"
                id="confirm-save-pdf-btn"
                className="btn-brand-save"
                disabled={saving}
                onClick={() => onConfirmSave({ outputFilename: filename, flatten })}
              >
                {saving ? "Exporting PDF..." : "Save & Generate PDF"}
              </button>
            </>
          ) : (
            <button type="button" className="btn-secondary" onClick={onClose}>
              Continue Editing
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
