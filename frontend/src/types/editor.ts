export type ToolId =
  | "text"
  | "link"
  | "form"
  | "image"
  | "delete-existing-image"
  | "whiteout"
  | "erase"
  | "blackout"
  | "check"
  | "cross"
  | "circle"
  | "date"
  | "highlight"
  | "underline"
  | "strikeout"
  | "draw"
  | "comment"
  | "shape";

export type ShapeKind = "rectangle" | "ellipse" | "line" | "arrow" | "check" | "cross" | "circle";
export type FormKind = "text" | "textarea" | "checkbox" | "dropdown";
export type TextAlign = "left" | "center" | "right" | "justify";
export type VerticalAlign = "top" | "middle" | "bottom";
export type SelectionGranularity = "smart" | "word" | "line" | "paragraph";

export interface FontInfoModel {
  id: string;
  family: string;
  raw_name: string;
  xref: number | null;
  bold: boolean;
  italic: boolean;
  is_embedded: boolean;
  is_subset: boolean;
  source: "document" | "builtin" | "system";
}

export interface TextWordModel {
  id: string;
  text: string;
  bbox: [number, number, number, number];
  origin: [number, number];
  font_name: string;
  font_family: string;
  font_xref: number | null;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
}

export interface TextSpanModel {
  id: string;
  text: string;
  bbox: [number, number, number, number];
  origin: [number, number];
  font_name: string;
  font_family: string;
  font_xref: number | null;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
  flags: number;
}

export interface TextLineModel {
  id: string;
  text: string;
  bbox: [number, number, number, number];
  origin: [number, number];
  font_family: string;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
  spans: TextSpanModel[];
  words: TextWordModel[];
}

export interface TableCellModel {
  cell_id: string;
  table_id: string;
  row_index: number;
  col_index: number;
  rowspan: number;
  colspan: number;
  bbox: [number, number, number, number];
  fill_color: string | null;
  borders: Record<string, boolean>;
}

export interface TableModel {
  table_id: string;
  page_index: number;
  bbox: [number, number, number, number];
  row_count: number;
  col_count: number;
  row_heights: number[];
  col_widths: number[];
  cells: TableCellModel[];
}

export interface TextBlockModel {
  id: string;
  page_index: number;
  text: string;
  bbox: [number, number, number, number];
  origin: [number, number];
  font_name: string;
  font_family: string;
  font_xref: number | null;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
  align: TextAlign;
  valign: VerticalAlign;
  line_height: number;
  is_ocr: boolean;
  is_mixed_style: boolean;
  table_id: string | null;
  cell_id: string | null;
  cell_bbox: [number, number, number, number] | null;
  row_index: number | null;
  col_index: number | null;
  rowspan: number;
  colspan: number;
  cell_padding: [number, number, number, number];
  orig_span_bboxes: [number, number, number, number][];
  lines: TextLineModel[];
}

export interface ImageItemModel {
  id: string;
  page_index: number;
  xref: number;
  name: string;
  bbox: [number, number, number, number];
  width: number;
  height: number;
  rotation: number;
  has_mask: boolean;
  colorspace: string;
}

export interface LinkItemModel {
  id: string;
  page_index: number;
  bbox: [number, number, number, number];
  kind: "uri" | "goto";
  uri: string | null;
  target_page: number | null;
}

export interface AnnotationItemModel {
  id: string;
  page_index: number;
  kind: "highlight" | "underline" | "strikeout" | "comment" | "ink";
  bbox: [number, number, number, number];
  color: string;
  contents: string;
}

export interface FormFieldItemModel {
  id: string;
  page_index: number;
  field_name: string;
  kind: "text" | "textarea" | "checkbox" | "radio" | "dropdown" | "signature";
  bbox: [number, number, number, number];
  value: string;
  checked: boolean;
  options: string[];
  font_size: number;
  color: string;
}

export interface PageModel {
  page_index: number;
  page_number: number;
  width: number;
  height: number;
  rotation: number;
  is_scanned: boolean;
  scan_reason: string | null;
  has_ocr_layer: boolean;
  tables: TableModel[];
  text_blocks: TextBlockModel[];
  images: ImageItemModel[];
  links: LinkItemModel[];
  annotations: AnnotationItemModel[];
  form_fields: FormFieldItemModel[];
}

export interface DocumentModel {
  doc_id: string;
  filename: string;
  page_count: number;
  ws_token?: string | null;
  is_scanned_doc: boolean;
  scanned_pages: number[];
  document_fonts: FontInfoModel[];
  builtin_fonts: FontInfoModel[];
  system_fonts: string[];
  pages: PageModel[];
}

// --- Client-side Editable State Types ---

export interface EditableTextState {
  id: string;
  page_index: number;
  is_existing: boolean;
  deleted: boolean;
  modified: boolean;
  text: string;
  orig_text: string;
  bbox: [number, number, number, number];
  orig_bbox: [number, number, number, number];
  origin: [number, number];
  font_family: string;
  orig_font_family: string;
  font_xref: number | null;
  use_original_font: boolean;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
  align: TextAlign;
  valign: VerticalAlign;
  line_height: number;
  is_ocr: boolean;
  table_id: string | null;
  cell_id: string | null;
  cell_bbox: [number, number, number, number] | null;
  row_index: number | null;
  col_index: number | null;
  rowspan: number;
  colspan: number;
  cell_padding: [number, number, number, number];
  orig_span_bboxes: [number, number, number, number][];
  lines: TextLineModel[];
}

export interface EditableImageState {
  id: string;
  page_index: number;
  is_existing: boolean;
  deleted: boolean;
  modified: boolean;
  xref: number | null;
  name: string | null;
  bbox: [number, number, number, number];
  orig_bbox: [number, number, number, number];
  rotation: number;
  image_data_b64: string | null;
  replaced: boolean;
  repeat_all_pages: boolean;
}

export interface EditableShapeState {
  id: string;
  page_index: number;
  kind: ShapeKind | "whiteout" | "erase" | "blackout";
  bbox: [number, number, number, number];
  stroke_color: string;
  fill_color: string | null;
  stroke_width: number;
  opacity: number;
}

export interface EditableAnnotationState {
  id: string;
  page_index: number;
  is_existing: boolean;
  deleted: boolean;
  kind: "highlight" | "underline" | "strikeout" | "comment" | "ink";
  bbox: [number, number, number, number];
  color: string;
  contents: string;
  stroke_width: number;
  points: [number, number][];
}

export interface EditableLinkState {
  id: string;
  page_index: number;
  is_existing: boolean;
  deleted: boolean;
  modified: boolean;
  bbox: [number, number, number, number];
  orig_bbox: [number, number, number, number] | null;
  kind: "uri" | "goto";
  uri: string;
  target_page: number;
}

export interface EditableFormFieldState {
  id: string;
  page_index: number;
  is_existing: boolean;
  deleted: boolean;
  modified: boolean;
  field_name: string;
  kind: "text" | "textarea" | "checkbox" | "radio" | "dropdown" | "signature";
  bbox: [number, number, number, number];
  value: string;
  checked: boolean;
  options: string[];
  font_size: number;
  color: string;
}

export interface PageState {
  uid: string;
  source_page_index: number | null;
  width: number;
  height: number;
  rotation_delta: number;
  base_rotation: number;
  is_scanned: boolean;
  scan_reason: string | null;
  has_ocr_layer: boolean;
  tables: TableModel[];
}

export interface WatermarkConfig {
  text: string;
  color: string;
  opacity: number;
  font_size: number;
  rotation: number;
  scope: "all" | "current";
  page_index: number;
}

export interface EditorDocumentState {
  pages: PageState[];
  texts: EditableTextState[];
  images: EditableImageState[];
  shapes: EditableShapeState[];
  annotations: EditableAnnotationState[];
  links: EditableLinkState[];
  form_fields: EditableFormFieldState[];
  watermark: WatermarkConfig | null;
}

export interface FontCheckResponse {
  can_use_original: boolean;
  missing_chars: string[];
  suggested_replacement: string;
  message: string | null;
}

export interface SaveResult {
  status: string;
  filename: string;
  page_count: number;
  size_bytes: number;
  download_url: string;
}
