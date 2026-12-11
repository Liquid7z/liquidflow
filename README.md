# LiquidFlow — Precision PDF Editor

**Where precision meets simplicity.**

LiquidFlow is a modern PDF editing experience crafted to transform the way you work with documents. Featuring a crisp Swiss studio workspace, true PDF content-stream editing, table cell preservation, and live alignment rulers, it brings a seamless desktop-grade workflow to viewing, editing, and managing PDFs.

### Experience LiquidFlow
**[Launch LiquidFlow →](https://paperflow-gvmw.onrender.com/)**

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
  - `LIQUIDFLOW_SECRET_KEY` *(or legacy `PAGESENSE_SECRET_KEY` / `PAPERFLOW_SECRET_KEY`)*
  - `LIQUIDFLOW_COOKIE_SECURE=true`
  - `LIQUIDFLOW_COOKIE_SAMESITE=none`
  - `LIQUIDFLOW_ALLOWED_ORIGINS=https://paperflow-umber.vercel.app`
  - `LIQUIDFLOW_ALLOWED_ORIGIN_REGEX=^https://(liquidflow|pagesense|paperflow)-[a-zA-Z0-9-]+\.vercel\.app$`

### Built With
React · TypeScript · Python · FastAPI · PyMuPDF

---

<p align="center">
  <sub>DESIGNED FOR CLARITY. BUILT FOR PRECISION.</sub>
  <br/>
  <strong>LIQUIDFLOW © 2026</strong>
</p>
