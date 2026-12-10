import React, { useRef } from "react";
import { Copy, RefreshCw, RotateCw, Trash2 } from "lucide-react";
import type { EditableImageState } from "../types/editor";

interface FloatingImageBarProps {
  item: EditableImageState;
  onReplaceImage: (file: File) => void;
  onRotate: () => void;
  onToggleRepeatAll: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  style?: React.CSSProperties;
}

export const FloatingImageBar: React.FC<FloatingImageBarProps> = ({
  item,
  onReplaceImage,
  onRotate,
  onToggleRepeatAll,
  onDuplicate,
  onDelete,
  style,
}) => {
  const fileRef = useRef<HTMLInputElement>(null);

  return (
    <div
      className="floating-props-bar"
      style={style}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      <input
        ref={fileRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onReplaceImage(f);
          e.target.value = "";
        }}
      />
      <button
        type="button"
        className="props-btn"
        title="Replace with another image"
        onClick={() => fileRef.current?.click()}
      >
        <RefreshCw size={13} />
        <span>Replace</span>
      </button>
      <button
        type="button"
        className="props-btn"
        title="Rotate 90° clockwise"
        onClick={onRotate}
      >
        <RotateCw size={14} />
        <span>90°</span>
      </button>
      {!item.is_existing && (
        <label
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 4,
            fontSize: 12,
            padding: "0 6px",
            cursor: "pointer",
            color: "var(--ff-ink-secondary)",
          }}
        >
          <input
            type="checkbox"
            checked={item.repeat_all_pages}
            onChange={onToggleRepeatAll}
          />
          All pages
        </label>
      )}
      <div className="props-sep" />
      <button type="button" className="props-btn" title="Duplicate image" onClick={onDuplicate}>
        <Copy size={14} />
      </button>
      <button
        type="button"
        className="props-btn danger"
        title="Delete image"
        onClick={onDelete}
      >
        <Trash2 size={14} />
      </button>
    </div>
  );
};
