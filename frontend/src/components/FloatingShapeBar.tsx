import React from "react";
import { Trash2 } from "lucide-react";
import type { EditableShapeState } from "../types/editor";

interface FloatingShapeBarProps {
  shape: EditableShapeState;
  onChange: (patch: Partial<EditableShapeState>) => void;
  onDelete: () => void;
  style?: React.CSSProperties;
}

const STROKE_WIDTHS = [1, 2, 3, 5, 8];

export const FloatingShapeBar: React.FC<FloatingShapeBarProps> = ({
  shape,
  onChange,
  onDelete,
  style,
}) => {
  return (
    <div
      className="floating-props-bar"
      style={style}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      {shape.kind === "blackout" || shape.kind === "erase" || shape.kind === "whiteout" ? (
        <span style={{ fontSize: 12, fontWeight: 600, color: "var(--ff-muted)", padding: "0 6px" }}>
          {shape.kind === "blackout" ? "Permanent Blackout" : shape.kind === "erase" ? "Permanent Erase" : "Whiteout"}
        </span>
      ) : (
        <>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12 }}>
            {["check", "cross", "circle"].includes(shape.kind) ? "Color" : "Border"}
            <input
              type="color"
              value={shape.stroke_color}
              onChange={(e) => onChange({ stroke_color: e.target.value })}
              style={{ width: 24, height: 22, padding: 0, border: "none", cursor: "pointer" }}
            />
          </label>
          {(shape.kind === "rectangle" || shape.kind === "ellipse") && (
            <>
              <div className="props-sep" />
              <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12 }}>
                Fill
                <input
                  type="color"
                  value={shape.fill_color || "#ffffff"}
                  onChange={(e) => onChange({ fill_color: e.target.value })}
                  style={{ width: 24, height: 22, padding: 0, border: "none", cursor: "pointer" }}
                />
              </label>
              <button
                type="button"
                className={`props-btn ${shape.fill_color === null ? "active" : ""}`}
                onClick={() => onChange({ fill_color: shape.fill_color ? null : "#e0e7ff" })}
              >
                {shape.fill_color ? "No fill" : "Fill"}
              </button>
            </>
          )}
          <div className="props-sep" />
          <select
            className="props-select"
            style={{ width: 64 }}
            value={shape.stroke_width}
            onChange={(e) => onChange({ stroke_width: Number(e.target.value) })}
          >
            {STROKE_WIDTHS.map((w) => (
              <option key={w} value={w}>
                {w}px
              </option>
            ))}
          </select>
          <div className="props-sep" />
        </>
      )}
      <button type="button" className="props-btn danger" onClick={onDelete} title="Delete shape">
        <Trash2 size={14} />
      </button>
    </div>
  );
};
