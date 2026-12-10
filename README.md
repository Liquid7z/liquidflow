# Paperflow — Precision PDF Editor

A locally runnable, Windows-optimized PDF studio featuring **true PDF content-stream editing** (never covering text with white rectangles), **table & grid-cell geometry preservation**, and **word/line/cell-level direct editing**.

## Features
- **Advanced Table & Cell Detection**: Automatically detects tables, grid lines, cell boundaries, background shading, merged cells (`colspan`/`rowspan`), horizontal alignment (`left`/`center`/`right`), vertical alignment (`top`/`middle`/`bottom`), cell padding, and multiline cell wrapping while preserving table borders and row/column dimensions.
- **Direct Existing PDF Text Editing**: Click any existing word, line, paragraph, or table cell (`Smart / Cell`, `Word`, `Line`, `Block` modes) to edit content directly in place; change font family (Document embedded fonts, Standard Base-14, or Windows System Fonts), font size (including auto-fit shrink inside table cells), color, bold, italic, horizontal/vertical alignment, line spacing, and drag to reposition inside page bounds.
- **True PDF Content-Stream Rewriting**: Uses MuPDF (`PyMuPDF`) content-stream redaction (`fill=None`, `PDF_REDACT_IMAGE_NONE`, `PDF_REDACT_LINE_ART_NONE`) to strip replaced text operators cleanly while preserving underlying backgrounds, borders, vectors, and unrelated text.
- **Embedded Subset Font Detection**: Inspects embedded font buffers and `/ToUnicode` CMaps via `fontTools`/`PyMuPDF` and warns when newly typed characters are missing from a subsetted font, offering instant font replacement.
- **Existing & New Image Manipulation**: Select existing PDF raster images to **replace, move, resize, rotate, duplicate, or delete** them directly in the PDF content stream.
- **Scanned PDF Detection & Offline Windows OCR**: Automatically detects image-only scans and runs native `Windows.Media.Ocr` to extract editable text blocks with OpenCV background inpainting and an embedded searchable OCR layer.
- **Full Editing Suite**: Links, Form fields (text, multiline, checkbox, dropdown), Signatures (type, draw, upload), Stamps, Whiteout, Shapes (rectangle, ellipse, line, arrow), Annotations (highlight, underline, strikeout, freehand ink, comments), Find & Replace, Page Thumbnails & Reorder/Rotate/Insert/Delete, Zoom at any time, Undo/Redo & Edit History, and Save / Download / Reopen round-trip verification.

## Quick Start (Local)
1. Install Python 3.11+ dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Build the frontend if needed:
   ```bash
   cd frontend && npm ci && npm run build
   ```
3. Launch locally:
   ```bash
   python run.py
   ```
   Or double-click `run.bat` on Windows to open at `http://127.0.0.1:8765`.

## Public Web & Vercel + Backend Deployment
Because Vercel Serverless Functions enforce a 4.5 MB upload payload cap and cannot package native PDF/image libraries cleanly, deploy the **FastAPI PDF backend** on a container/Python host (Render, Railway, Fly.io, Google Cloud Run, or Docker) and deploy the **React frontend** on Vercel:

### Backend Environment Variables (Render / Railway / Docker / Cloud Run)
Deploy the backend Docker container (or one-click via [render.yaml](render.yaml)) and set:
- `PAPERFLOW_SECRET_KEY`: Long random signing secret (e.g., `openssl rand -hex 32`)
- `PAPERFLOW_COOKIE_SECURE=true`
- `PAPERFLOW_COOKIE_SAMESITE=none`
- `PAPERFLOW_ALLOWED_ORIGINS=https://paperflow-umber.vercel.app`
- `PAPERFLOW_ALLOWED_ORIGIN_REGEX=^https://paperflow-[a-zA-Z0-9-]+\.vercel\.app$` *(allows production + Vercel preview deployments)*
- `PAPERFLOW_MAX_UPLOAD_MB=50`
- `PAPERFLOW_SESSION_TTL_SECONDS=3600`

### Vercel Frontend Environment Variables
- `VITE_API_BASE_URL=https://<your-deployed-backend-host>` *(e.g., `https://paperflow-api.onrender.com` — no trailing slash; if omitted, browser POST `/api/*` requests hit Vercel's static CDN rewrite and return HTTP 405 Method Not Allowed)*.

### Docker Compose
```bash
docker compose up --build -d
```
Or launch directly with Uvicorn:
```bash
uvicorn backend.app:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers
```

## Tests
```bash
python -m pytest -v backend/tests
```
