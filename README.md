# PAPERFLOW

Your Documents. Your Control.

A premium, privacy-conscious document workspace.

## Milestones Completed

- [x] **Milestone 1**: Foundation — Project structure, design system, responsive homepage, navigation, tools directory
- [x] **Milestone 2**: Core PDF Engine — Upload system, PDF preview, Merge, Split tools
- [x] **Milestone 3**: Advanced PDF Utilities — 7 new tools (Compression, Rotation, Delete, Reorder, Extract, Watermark, Page Numbers)

## Tech Stack

- **Framework**: Next.js 14 (App Router)
- **Language**: TypeScript (strict mode)
- **Styling**: Tailwind CSS with custom design system
- **Animations**: Framer Motion
- **Icons**: Lucide React
- **PDF Processing**: pdf-lib, pdfjs-dist
- **ZIP Generation**: jszip

## Available Tools (9 Total)

### Organize & Split
1. **Merge PDF** — Combine multiple PDFs into one
2. **Split PDF** — Extract pages or split into separate documents
3. **Rotate PDF** — 90°, 180°, 270° rotation
4. **Delete Pages** — Remove selected pages from PDF
5. **Reorder Pages** — Drag-and-drop page reordering
6. **Extract Pages** — Extract custom page ranges

### Convert Formats
7. **PDF to Word** — Convert to editable .docx
8. **Word to PDF** — Convert .docx to PDF
9. **PDF to JPG** — Extract pages as images
10. **JPG to PDF** — Convert images to PDF

### Optimize
11. **Compress PDF** — Low/Medium/High compression levels

### Edit & Security
12. **Add Watermark** — Text watermark with opacity/size/rotation
13. **Add Page Numbers** — Custom position/font/starting number
14. **Edit PDF** — Add text, shapes, highlights, annotations

### OCR
15. **OCR PDF** — Extract text from scanned documents

## Quick Start

1. `npm install`
2. `npm run dev`
3. Open [http://localhost:3000](http://localhost:3000)

## Build

- `npm run build` — Production build
- `npm run lint` — Linting checks

## Design Philosophy

PAPERFLOW is a premium, privacy-conscious document workspace. Key principles:

- **Local-first processing**: Documents stay in your browser; nothing is uploaded externally unless necessary
- **Professional aesthetics**: Minimalist, spacious layouts with strong typography
- **Consistent UI**: All tools share the same visual language (upload → preview → process → download)
- **No registration for basic tools**: Use all core functionality instantly
- **Privacy by design**: Files transmitted over HTTPS, permanently deleted after processing

## Privacy

- Files are encrypted in transit (HTTPS)
- Files are permanently deleted from temporary storage after processing
- No documents are stored on our servers
- No account required for basic PDF operations

## License

© 2026 PAPERFLOW Workspace. All rights reserved. Your Documents. Your Control.
