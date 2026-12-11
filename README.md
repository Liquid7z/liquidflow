# PageSense — Precision PDF Editor

**Where precision meets simplicity.**

PageSense is a modern PDF editing experience crafted to transform the way you work with documents. Featuring a crisp Swiss studio workspace, true PDF content-stream editing, table cell preservation, and live alignment rulers, it brings a seamless desktop-grade workflow to viewing, editing, and managing PDFs.

### Experience PageSense
**[Launch PageSense →](https://paperflow-gvmw.onrender.com/)**

**Highlights**
- Direct content-stream text & bold-weight preservation
- Table & cell geometry detection with constrained editing
- Universal element move with live snap rulers & per-line guides
- Paper, Dark, and Warm Archival studio themes
- Responsive workspace across desktop, tablet & mobile
- Isolated per-session document workspaces & offline OCR

### Vercel + Backend Environment Variables
- **Vercel (`VITE_API_BASE_URL`)**: `https://paperflow-gvmw.onrender.com`
- **Backend (`Render` / Docker via [render.yaml](render.yaml))**:
  - `PAGESENSE_SECRET_KEY` *(or `PAPERFLOW_SECRET_KEY`)*
  - `PAGESENSE_COOKIE_SECURE=true`
  - `PAGESENSE_COOKIE_SAMESITE=none`
  - `PAGESENSE_ALLOWED_ORIGINS=https://paperflow-umber.vercel.app`
  - `PAGESENSE_ALLOWED_ORIGIN_REGEX=^https://(pagesense|paperflow)-[a-zA-Z0-9-]+\.vercel\.app$`

### Built With
React · TypeScript · Python · FastAPI · PyMuPDF

---

<p align="center">
  <sub>DESIGNED FOR CLARITY. BUILT FOR PRECISION.</sub>
  <br/>
  <strong>PAGESENSE © 2026</strong>
</p>
