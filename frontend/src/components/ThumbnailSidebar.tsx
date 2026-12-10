import React, { useState } from "react";
import { ArrowDown, ArrowUp, MessageSquare, X } from "lucide-react";
import { getPageRenderUrl } from "../api/client";
import type { EditableAnnotationState, PageState } from "../types/editor";

interface ThumbnailSidebarProps {
  mode: "thumbnails" | "comments" | null;
  docId: string;
  pages: PageState[];
  currentPage: number;
  comments: EditableAnnotationState[];
  onClose: () => void;
  onJumpToPage: (pageIndex: number) => void;
  onMovePage: (fromIndex: number, toIndex: number) => void;
  onDeleteComment: (id: string) => void;
}

export const ThumbnailSidebar: React.FC<ThumbnailSidebarProps> = ({
  mode,
  docId,
  pages,
  currentPage,
  comments,
  onClose,
  onJumpToPage,
  onMovePage,
  onDeleteComment,
}) => {
  const [jumpInput, setJumpInput] = useState("");

  if (!mode) return null;

  if (mode === "comments") {
    const activeComments = comments.filter((c) => c.kind === "comment" && !c.deleted);
    return (
      <aside className="side-panel">
        <div className="side-panel-header">
          <span>
            <MessageSquare size={14} style={{ verticalAlign: "-2px", marginRight: 6 }} />
            Comments ({activeComments.length})
          </span>
          <button
            type="button"
            onClick={onClose}
            style={{ background: "none", border: "none", cursor: "pointer" }}
          >
            <X size={16} />
          </button>
        </div>
        <div className="side-panel-list" style={{ alignItems: "stretch" }}>
          {activeComments.length === 0 ? (
            <div style={{ textAlign: "center", color: "#6b7280", fontSize: 13, marginTop: 24 }}>
              No comments yet
            </div>
          ) : (
            activeComments.map((c) => (
              <div
                key={c.id}
                onClick={() => onJumpToPage(c.page_index)}
                style={{
                  background: "#fff",
                  border: "1px solid #e2e8f0",
                  borderRadius: 6,
                  padding: 10,
                  cursor: "pointer",
                  fontSize: 12.5,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    color: "#6b7280",
                    marginBottom: 4,
                  }}
                >
                  <strong>Page {c.page_index + 1}</strong>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteComment(c.id);
                    }}
                    style={{
                      background: "none",
                      border: "none",
                      color: "#dc2626",
                      cursor: "pointer",
                      fontSize: 12,
                    }}
                  >
                    Delete
                  </button>
                </div>
                <div>{c.contents || "(Empty comment)"}</div>
              </div>
            ))
          )}
        </div>
      </aside>
    );
  }

  return (
    <aside className="side-panel" id="navigationSidePanel">
      <div className="side-panel-header">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const n = parseInt(jumpInput, 10);
            if (!Number.isNaN(n) && n >= 1 && n <= pages.length) {
              onJumpToPage(n - 1);
            }
          }}
          style={{ display: "flex", alignItems: "center", gap: 6 }}
        >
          <input
            type="text"
            placeholder={String(currentPage + 1)}
            value={jumpInput}
            onChange={(e) => setJumpInput(e.target.value)}
            style={{
              width: 38,
              height: 24,
              textAlign: "center",
              border: "1px solid #d5c197",
              borderRadius: 4,
              fontSize: 12.5,
            }}
          />
          <span>/ {pages.length}</span>
        </form>
        <button
          type="button"
          onClick={onClose}
          style={{ background: "none", border: "none", cursor: "pointer" }}
          title="Close navigation"
        >
          <X size={16} />
        </button>
      </div>

      <div className="side-panel-list">
        {pages.map((p, idx) => (
          <div
            key={p.uid}
            className={`thumb-card ${currentPage === idx ? "active" : ""}`}
            onClick={() => onJumpToPage(idx)}
          >
            {p.source_page_index !== null ? (
              <img
                src={getPageRenderUrl(docId, p.source_page_index, 42)}
                alt={`Page ${idx + 1}`}
                style={{
                  transform: `rotate(${p.rotation_delta}deg)`,
                }}
              />
            ) : (
              <div
                style={{
                  width: "100%",
                  aspectRatio: `${p.width} / ${p.height}`,
                  background: "#fff",
                  border: "1px solid #cbd5e1",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 11,
                  color: "#94a3b8",
                }}
              >
                Blank Page
              </div>
            )}
            <div className="thumb-card-footer">
              <span>{idx + 1}</span>
              <span style={{ display: "inline-flex", gap: 4 }}>
                <button
                  type="button"
                  disabled={idx === 0}
                  onClick={(e) => {
                    e.stopPropagation();
                    onMovePage(idx, idx - 1);
                  }}
                  title="Move page up"
                  style={{
                    border: "1px solid #dfd2b5",
                    background: "#fff",
                    borderRadius: 3,
                    padding: 2,
                    cursor: idx === 0 ? "not-allowed" : "pointer",
                  }}
                >
                  <ArrowUp size={11} />
                </button>
                <button
                  type="button"
                  disabled={idx === pages.length - 1}
                  onClick={(e) => {
                    e.stopPropagation();
                    onMovePage(idx, idx + 1);
                  }}
                  title="Move page down"
                  style={{
                    border: "1px solid #dfd2b5",
                    background: "#fff",
                    borderRadius: 3,
                    padding: 2,
                    cursor: idx === pages.length - 1 ? "not-allowed" : "pointer",
                  }}
                >
                  <ArrowDown size={11} />
                </button>
              </span>
            </div>
          </div>
        ))}
      </div>
    </aside>
  );
};
