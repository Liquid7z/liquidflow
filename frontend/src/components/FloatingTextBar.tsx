import React, { useState } from "react";
import {
  AlignCenter,
  AlignJustify,
  AlignLeft,
  AlignRight,
  ArrowDownToLine,
  ArrowUpToLine,
  Bold,
  Copy,
  Italic,
  MoveVertical,
  Trash2,
} from "lucide-react";
import type { EditableTextState, FontInfoModel, TextAlign, VerticalAlign } from "../types/editor";

interface FloatingTextBarProps {
  item: EditableTextState;
  documentFonts: FontInfoModel[];
  builtinFonts: FontInfoModel[];
  systemFonts: string[];
  style?: React.CSSProperties;
  onChange: (patch: Partial<EditableTextState>) => void;
  onDuplicate: () => void;
  onDelete: () => void;
}

const FONT_SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 60, 72];
const COLOR_SWATCHES = ["#000000", "#334155", "#dc2626", "#4f46e5", "#059669", "#7c3aed", "#d97706"];

export const FloatingTextBar: React.FC<FloatingTextBarProps> = ({
  item,
  documentFonts,
  builtinFonts,
  systemFonts,
  style,
  onChange,
  onDuplicate,
  onDelete,
}) => {
  const [showColorMenu, setShowColorMenu] = useState(false);

  const uniqueFamilies = new Set<string>();
  const docFamilies: string[] = [];
  for (const df of documentFonts) {
    if (!uniqueFamilies.has(df.family)) {
      uniqueFamilies.add(df.family);
      docFamilies.push(df.family);
    }
  }
  const builtFamilies: string[] = [];
  for (const bf of builtinFonts) {
    if (!uniqueFamilies.has(bf.family)) {
      uniqueFamilies.add(bf.family);
      builtFamilies.push(bf.family);
    }
  }
  const extraSystem = systemFonts.filter((f) => !uniqueFamilies.has(f));

  return (
    <div
      className="floating-props-bar"
      style={style}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      {item.row_index !== null && item.row_index !== undefined && item.col_index !== null && item.col_index !== undefined && (
        <span
          className="props-cell-pill"
          title={`Table cell Row ${item.row_index + 1}, Column ${item.col_index + 1}`}
        >
          R{item.row_index + 1}·C{item.col_index + 1}
        </span>
      )}
      <button
        type="button"
        className={`props-btn ${item.bold ? "active" : ""}`}
        title="Bold"
        onClick={() => onChange({ bold: !item.bold, use_original_font: false })}
      >
        <Bold size={14} />
      </button>
      <button
        type="button"
        className={`props-btn ${item.italic ? "active" : ""}`}
        title="Italic"
        onClick={() => onChange({ italic: !item.italic, use_original_font: false })}
      >
        <Italic size={14} />
      </button>

      <div className="props-sep" />

      <input
        type="number"
        min={5}
        max={144}
        step={0.5}
        className="props-size-input"
        title="Font size (pt)"
        value={Number(item.font_size.toFixed(1))}
        onChange={(e) => {
          const val = parseFloat(e.target.value);
          if (!Number.isNaN(val) && val >= 5 && val <= 144) {
            onChange({ font_size: val });
          }
        }}
      />
      <select
        className="props-select"
        style={{ width: 54 }}
        title="Font size presets"
        value={FONT_SIZES.includes(Math.round(item.font_size)) ? Math.round(item.font_size) : ""}
        onChange={(e) => {
          if (e.target.value) onChange({ font_size: Number(e.target.value) });
        }}
      >
        <option value="" disabled>
          pt
        </option>
        {FONT_SIZES.map((sz) => (
          <option key={sz} value={sz}>
            {sz}
          </option>
        ))}
      </select>

      <select
        className="props-select"
        title="Font family"
        value={item.font_family}
        onChange={(e) =>
          onChange({
            font_family: e.target.value,
            use_original_font: e.target.value === item.orig_font_family,
          })
        }
      >
        {docFamilies.length > 0 && (
          <optgroup label="Document Fonts">
            {docFamilies.map((f) => (
              <option key={`doc-${f}`} value={f}>
                {f}
              </option>
            ))}
          </optgroup>
        )}
        <optgroup label="Standard Fonts">
          {builtFamilies.map((f) => (
            <option key={`built-${f}`} value={f}>
              {f}
            </option>
          ))}
        </optgroup>
        {extraSystem.length > 0 && (
          <optgroup label="Windows Fonts">
            {extraSystem.map((f) => (
              <option key={`sys-${f}`} value={f}>
                {f}
              </option>
            ))}
          </optgroup>
        )}
      </select>

      <div className="props-sep" />

      <div style={{ position: "relative" }}>
        <button
          type="button"
          className="props-btn"
          title="Text color"
          onClick={() => setShowColorMenu(!showColorMenu)}
        >
          <span
            style={{
              width: 15,
              height: 15,
              borderRadius: 3,
              background: item.color,
              border: "1px solid rgba(0,0,0,0.25)",
              display: "inline-block",
            }}
          />
        </button>
        {showColorMenu && (
          <div
            style={{
              position: "absolute",
              top: "115%",
              left: 0,
              background: "var(--ff-surface)",
              border: "1px solid var(--ff-border)",
              borderRadius: 7,
              padding: 8,
              boxShadow: "0 8px 20px rgba(0,0,0,0.15)",
              display: "flex",
              alignItems: "center",
              gap: 6,
              zIndex: 60,
            }}
          >
            {COLOR_SWATCHES.map((c) => (
              <button
                key={c}
                type="button"
                className={`color-dot ${item.color.toLowerCase() === c ? "selected" : ""}`}
                style={{ background: c }}
                onClick={() => {
                  onChange({ color: c });
                  setShowColorMenu(false);
                }}
              />
            ))}
            <input
              type="color"
              value={item.color}
              onChange={(e) => onChange({ color: e.target.value })}
              style={{ width: 26, height: 22, padding: 0, border: "none", cursor: "pointer" }}
              title="Custom color"
            />
          </div>
        )}
      </div>

      {/* Horizontal Alignment */}
      {(
        [
          ["left", AlignLeft, "Align left"],
          ["center", AlignCenter, "Align center"],
          ["right", AlignRight, "Align right"],
          ["justify", AlignJustify, "Justify"],
        ] as [TextAlign, typeof AlignLeft, string][]
      ).map(([al, Icon, label]) => (
        <button
          key={al}
          type="button"
          className={`props-btn ${item.align === al ? "active" : ""}`}
          title={label}
          onClick={() => onChange({ align: al })}
        >
          <Icon size={13} />
        </button>
      ))}

      {/* Vertical Alignment when inside a table cell */}
      {item.cell_bbox && (
        <>
          <div className="props-sep" />
          {(
            [
              ["top", ArrowUpToLine, "Vertical top"],
              ["middle", MoveVertical, "Vertical middle"],
              ["bottom", ArrowDownToLine, "Vertical bottom"],
            ] as [VerticalAlign, typeof ArrowUpToLine, string][]
          ).map(([va, Icon, label]) => (
            <button
              key={va}
              type="button"
              className={`props-btn ${item.valign === va ? "active" : ""}`}
              title={label}
              onClick={() => onChange({ valign: va })}
            >
              <Icon size={13} />
            </button>
          ))}
        </>
      )}

      <select
        className="props-select"
        style={{ width: 58 }}
        title="Line spacing"
        value={String(item.line_height)}
        onChange={(e) => onChange({ line_height: Number(e.target.value) })}
      >
        {[1.0, 1.15, 1.2, 1.35, 1.5, 1.8, 2.0].map((lh) => (
          <option key={lh} value={String(lh)}>
            {lh}x
          </option>
        ))}
        {![1.0, 1.15, 1.2, 1.35, 1.5, 1.8, 2.0].includes(item.line_height) && (
          <option value={String(item.line_height)}>{item.line_height}x</option>
        )}
      </select>

      <div className="props-sep" />

      <button type="button" className="props-btn" title="Duplicate text" onClick={onDuplicate}>
        <Copy size={13} />
      </button>
      <button type="button" className="props-btn danger" title="Delete text" onClick={onDelete}>
        <Trash2 size={13} />
      </button>
    </div>
  );
};
