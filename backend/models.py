from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class FontInfoModel(BaseModel):
    id: str
    family: str
    raw_name: str
    xref: int | None = None
    bold: bool = False
    italic: bool = False
    is_embedded: bool = False
    is_subset: bool = False
    source: Literal["document", "builtin", "system"] = "builtin"


class TextWordModel(BaseModel):
    id: str
    text: str
    bbox: list[float]
    origin: list[float]
    font_name: str
    font_family: str
    font_xref: int | None = None
    font_size: float
    color: str
    bold: bool = False
    italic: bool = False


class TextSpanModel(BaseModel):
    id: str
    text: str
    bbox: list[float]  # [x0, y0, x1, y1] in PDF top-down points
    origin: list[float]  # [x, y] baseline origin
    font_name: str
    font_family: str
    font_xref: int | None = None
    font_size: float
    color: str
    bold: bool = False
    italic: bool = False
    flags: int = 0


class TextLineModel(BaseModel):
    id: str = ""
    text: str
    bbox: list[float]
    origin: list[float]
    font_family: str
    font_size: float
    color: str
    bold: bool = False
    italic: bool = False
    spans: list[TextSpanModel] = Field(default_factory=list)
    words: list[TextWordModel] = Field(default_factory=list)


class TableCellModel(BaseModel):
    cell_id: str
    table_id: str
    row_index: int
    col_index: int
    rowspan: int = 1
    colspan: int = 1
    bbox: list[float]
    fill_color: str | None = None
    borders: dict[str, bool] = Field(default_factory=dict)


class TableModel(BaseModel):
    table_id: str
    page_index: int
    bbox: list[float]
    row_count: int
    col_count: int
    row_heights: list[float] = Field(default_factory=list)
    col_widths: list[float] = Field(default_factory=list)
    cells: list[TableCellModel] = Field(default_factory=list)


class TextBlockModel(BaseModel):
    id: str
    page_index: int
    text: str
    bbox: list[float]
    origin: list[float]
    font_name: str
    font_family: str
    font_xref: int | None = None
    font_size: float
    color: str
    bold: bool = False
    italic: bool = False
    align: Literal["left", "center", "right", "justify"] = "left"
    valign: Literal["top", "middle", "bottom"] = "top"
    line_height: float = 1.2
    is_ocr: bool = False
    is_mixed_style: bool = False
    table_id: str | None = None
    cell_id: str | None = None
    cell_bbox: list[float] | None = None
    row_index: int | None = None
    col_index: int | None = None
    rowspan: int = 1
    colspan: int = 1
    cell_padding: list[float] = Field(default_factory=lambda: [2.5, 4.0, 2.5, 4.0])
    orig_span_bboxes: list[list[float]] = Field(default_factory=list)
    lines: list[TextLineModel] = Field(default_factory=list)


class ImageItemModel(BaseModel):
    id: str
    page_index: int
    xref: int
    name: str
    bbox: list[float]
    width: int
    height: int
    rotation: float = 0.0
    has_mask: bool = False
    colorspace: str = "RGB"


class LinkItemModel(BaseModel):
    id: str
    page_index: int
    bbox: list[float]
    kind: Literal["uri", "goto"] = "uri"
    uri: str | None = None
    target_page: int | None = None


class AnnotationItemModel(BaseModel):
    id: str
    page_index: int
    kind: Literal["highlight", "underline", "strikeout", "comment", "ink"]
    bbox: list[float]
    color: str = "#FFD500"
    contents: str = ""
    quads: list[list[float]] = Field(default_factory=list)


class FormFieldItemModel(BaseModel):
    id: str
    page_index: int
    field_name: str
    kind: Literal["text", "textarea", "checkbox", "radio", "dropdown", "signature"]
    bbox: list[float]
    value: str = ""
    checked: bool = False
    options: list[str] = Field(default_factory=list)
    font_size: float = 11.0
    color: str = "#000000"


class PageModel(BaseModel):
    page_index: int
    page_number: int
    width: float
    height: float
    rotation: int = 0
    is_scanned: bool = False
    scan_reason: str | None = None
    has_ocr_layer: bool = False
    tables: list[TableModel] = Field(default_factory=list)
    text_blocks: list[TextBlockModel] = Field(default_factory=list)
    images: list[ImageItemModel] = Field(default_factory=list)
    links: list[LinkItemModel] = Field(default_factory=list)
    annotations: list[AnnotationItemModel] = Field(default_factory=list)
    form_fields: list[FormFieldItemModel] = Field(default_factory=list)


class DocumentModel(BaseModel):
    doc_id: str
    filename: str
    page_count: int
    ws_token: str | None = None
    is_scanned_doc: bool = False
    scanned_pages: list[int] = Field(default_factory=list)
    document_fonts: list[FontInfoModel] = Field(default_factory=list)
    builtin_fonts: list[FontInfoModel] = Field(default_factory=list)
    system_fonts: list[str] = Field(default_factory=list)
    pages: list[PageModel] = Field(default_factory=list)


# --- Edit Operations Payload ---

class EditTextOperation(BaseModel):
    block_id: str
    page_index: int
    action: Literal["edit", "delete"] = "edit"
    text: str = ""
    bbox: list[float]
    origin: list[float] | None = None
    font_family: str = "Helvetica"
    font_xref: int | None = None
    use_original_font: bool = True
    font_size: float = 12.0
    color: str = "#000000"
    bold: bool = False
    italic: bool = False
    align: Literal["left", "center", "right", "justify"] = "left"
    valign: Literal["top", "middle", "bottom"] = "top"
    line_height: float = 1.2
    cell_bbox: list[float] | None = None
    cell_padding: list[float] = Field(default_factory=lambda: [2.5, 4.0, 2.5, 4.0])
    orig_span_bboxes: list[list[float]] = Field(default_factory=list)
    is_ocr: bool = False


class AppendTextOperation(BaseModel):
    id: str
    page_index: int
    text: str
    bbox: list[float]
    font_family: str = "Helvetica"
    font_xref: int | None = None
    font_size: float = 12.0
    color: str = "#000000"
    bold: bool = False
    italic: bool = False
    align: Literal["left", "center", "right", "justify"] = "left"
    line_height: float = 1.2


class ImageOperation(BaseModel):
    id: str
    page_index: int
    action: Literal["add", "transform", "replace", "delete"]
    xref: int | None = None
    name: str | None = None
    orig_bbox: list[float] | None = None
    new_bbox: list[float] | None = None
    rotation: float = 0.0
    image_data_b64: str | None = None
    repeat_all_pages: bool = False


class ShapeOperation(BaseModel):
    id: str
    page_index: int
    kind: Literal[
        "rectangle",
        "ellipse",
        "line",
        "arrow",
        "whiteout",
        "erase",
        "blackout",
        "check",
        "cross",
        "circle",
    ]
    bbox: list[float]  # for line/arrow: [x1, y1, x2, y2]
    stroke_color: str = "#4f46e5"
    fill_color: str | None = None
    stroke_width: float = 2.0
    opacity: float = 1.0


class AnnotationOperation(BaseModel):
    id: str
    page_index: int
    action: Literal["add", "delete"] = "add"
    kind: Literal["highlight", "underline", "strikeout", "comment", "ink"]
    bbox: list[float]
    color: str = "#FFD500"
    contents: str = ""
    stroke_width: float = 2.5
    points: list[list[float]] = Field(default_factory=list)
    orig_annot_id: str | None = None


class LinkOperation(BaseModel):
    id: str
    page_index: int
    action: Literal["add", "edit", "delete"] = "add"
    bbox: list[float]
    orig_bbox: list[float] | None = None
    kind: Literal["uri", "goto"] = "uri"
    uri: str | None = None
    target_page: int | None = None


class FormFieldOperation(BaseModel):
    id: str
    page_index: int
    action: Literal["add", "update", "delete"] = "add"
    field_name: str
    kind: Literal["text", "textarea", "checkbox", "radio", "dropdown", "signature"] = "text"
    bbox: list[float]
    value: str = ""
    checked: bool = False
    options: list[str] = Field(default_factory=list)
    font_size: float = 11.0
    color: str = "#000000"


class PageOperation(BaseModel):
    action: Literal["insert_blank", "delete", "rotate", "reorder"]
    page_index: int
    angle: int = 0
    width: float = 595.0
    height: float = 842.0
    new_order: list[int] = Field(default_factory=list)


class FontCheckRequest(BaseModel):
    font_xref: int | None = None
    font_family: str
    text: str


class FontCheckResponse(BaseModel):
    can_use_original: bool
    missing_chars: list[str] = Field(default_factory=list)
    suggested_replacement: str = "Arial"
    message: str | None = None


class WatermarkConfig(BaseModel):
    text: str
    color: str = "#475569"
    opacity: float = 0.22
    font_size: float = 48.0
    rotation: float = -35.0
    scope: Literal["all", "current"] = "all"
    page_index: int = 0


class SaveDocumentPayload(BaseModel):
    edit_text_ops: list[EditTextOperation] = Field(default_factory=list)
    append_text_ops: list[AppendTextOperation] = Field(default_factory=list)
    image_ops: list[ImageOperation] = Field(default_factory=list)
    shape_ops: list[ShapeOperation] = Field(default_factory=list)
    annotation_ops: list[AnnotationOperation] = Field(default_factory=list)
    link_ops: list[LinkOperation] = Field(default_factory=list)
    form_field_ops: list[FormFieldOperation] = Field(default_factory=list)
    page_ops: list[PageOperation] = Field(default_factory=list)
    watermark: WatermarkConfig | None = None
    flatten: bool = False
    output_filename: str | None = None
