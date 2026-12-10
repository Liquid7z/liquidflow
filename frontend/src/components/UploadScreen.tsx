import React, { useRef, useState } from "react";
import { FilePlus2, FileText, Grid, ScanText, Upload } from "lucide-react";

interface UploadScreenProps {
  loading: boolean;
  error: string | null;
  onUploadFile: (file: File) => void;
  onCreateBlank: () => void;
}

export const UploadScreen: React.FC<UploadScreenProps> = ({
  loading,
  error,
  onUploadFile,
  onCreateBlank,
}) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    onUploadFile(files[0]);
  };

  return (
    <div className="upload-screen">
      <h1 className="upload-hero-title">Paperflow — Precision PDF Editor</h1>
      <p className="upload-hero-sub">
        Direct content-stream editing, precision table cell layout, and secure isolated temporary workspaces across desktop, tablet &amp; mobile
      </p>

      <div
        className={`upload-dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          style={{ display: "none" }}
          onChange={(e) => handleFiles(e.target.files)}
        />

        <button
          type="button"
          className="btn-brand-primary"
          disabled={loading}
          onClick={() => inputRef.current?.click()}
        >
          <Upload size={19} />
          {loading ? "Analyzing PDF structure..." : "Open PDF Document"}
        </button>

        <div>
          <button
            type="button"
            className="blank-link"
            disabled={loading}
            onClick={onCreateBlank}
          >
            <FilePlus2 size={14} style={{ verticalAlign: "-2px", marginRight: 5 }} />
            or start with a blank document
          </button>
        </div>

        <p className="upload-note">
          Drag &amp; drop or tap to choose a PDF — academic transcripts, invoices, certificates, multi-column reports, or scanned documents. Your files stay private to your browser session and auto-expire.
        </p>

        {error && (
          <div
            style={{
              marginTop: 14,
              padding: "10px 14px",
              borderRadius: 8,
              background: "#fef2f2",
              border: "1px solid #fecaca",
              color: "#b91c1c",
              fontSize: 13,
            }}
          >
            {error}
          </div>
        )}
      </div>

      <div className="feature-grid">
        <div className="feature-card">
          <h4>
            <Grid size={15} color="#4f46e5" />
            Table &amp; Cell Precision
          </h4>
          <p>Detects rows, columns, merged cells, padding, and alignment. Edits stay cleanly bounded inside cells without breaking borders.</p>
        </div>
        <div className="feature-card">
          <h4>
            <FileText size={15} color="#4f46e5" />
            Word, Line &amp; Block Modes
          </h4>
          <p>Select individual words, lines, paragraphs, or table cells while preserving original fonts, sizes, weights, and baselines.</p>
        </div>
        <div className="feature-card">
          <h4>
            <ScanText size={15} color="#4f46e5" />
            Images &amp; Offline OCR
          </h4>
          <p>Replace, move, resize, rotate, or delete embedded images, and turn scanned PDFs into editable text with Windows OCR.</p>
        </div>
      </div>
    </div>
  );
};
