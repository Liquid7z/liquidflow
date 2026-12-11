import React, { useRef, useState } from "react";
import { FilePlus2, Upload } from "lucide-react";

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
      <div className="workbench-card">
        <div className="workbench-kicker">LIQUIDFLOW DOCUMENT WORKBENCH</div>
        <h1 className="upload-hero-title">Open a PDF to edit directly</h1>
        <p className="upload-hero-sub">
          True content-stream text editing, table cell geometry preservation, image transforms, and local OCR.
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

          <div className="upload-actions-row">
            <button
              type="button"
              className="btn-brand-primary"
              disabled={loading}
              onClick={() => inputRef.current?.click()}
            >
              <Upload size={16} />
              {loading ? "Parsing PDF structure..." : "Open PDF Document"}
            </button>

            <button
              type="button"
              className="blank-link"
              disabled={loading}
              onClick={onCreateBlank}
            >
              <FilePlus2 size={15} />
              or start with a blank document
            </button>
          </div>

          <p className="upload-note">
            Drop a file here or browse from disk — transcripts, invoices, forms, certificates, or scans. Workspaces are isolated per session.
          </p>

          {error && (
            <div className="upload-error-box">
              {error}
            </div>
          )}
        </div>

        <div className="workbench-specs">
          <span>Word · Line · Cell Selection</span>
          <span>Embedded Font Analysis</span>
          <span>Live Snap Rulers</span>
          <span>Offline OCR</span>
        </div>
      </div>
    </div>
  );
};
