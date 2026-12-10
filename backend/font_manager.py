from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pymupdf
from fontTools.ttLib import TTFont

from .models import FontCheckResponse, FontInfoModel


SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")

BUILTIN_FONT_FAMILIES = [
    "Helvetica",
    "Arial",
    "Times New Roman",
    "Courier New",
    "Georgia",
    "Verdana",
    "Calibri",
    "Cambria",
    "Segoe UI",
    "Consolas",
    "Tahoma",
    "Trebuchet MS",
]

# Maps common PDF Base-14 / PostScript font names to Windows family names
PDF_FONT_ALIASES: dict[str, tuple[str, bool, bool]] = {
    "helvetica": ("Arial", False, False),
    "helvetica-bold": ("Arial", True, False),
    "helvetica-oblique": ("Arial", False, True),
    "helvetica-boldoblique": ("Arial", True, True),
    "helveticaneue": ("Arial", False, False),
    "arial": ("Arial", False, False),
    "arialmt": ("Arial", False, False),
    "arial-boldmt": ("Arial", True, False),
    "arial-italicmt": ("Arial", False, True),
    "arial-bolditalicmt": ("Arial", True, True),
    "times-roman": ("Times New Roman", False, False),
    "times-bold": ("Times New Roman", True, False),
    "times-italic": ("Times New Roman", False, True),
    "times-bolditalic": ("Times New Roman", True, True),
    "timesnewroman": ("Times New Roman", False, False),
    "timesnewromanpsmt": ("Times New Roman", False, False),
    "timesnewromanps-boldmt": ("Times New Roman", True, False),
    "timesnewromanps-italicmt": ("Times New Roman", False, True),
    "timesnewromanps-bolditalicmt": ("Times New Roman", True, True),
    "courier": ("Courier New", False, False),
    "courier-bold": ("Courier New", True, False),
    "courier-oblique": ("Courier New", False, True),
    "courier-boldoblique": ("Courier New", True, True),
    "couriernewpsmt": ("Courier New", False, False),
    "couriernewps-boldmt": ("Courier New", True, False),
    "couriernewps-italicmt": ("Courier New", False, True),
    "couriernewps-bolditalicmt": ("Courier New", True, True),
    "helv": ("Arial", False, False),
    "hebo": ("Arial", True, False),
    "heit": ("Arial", False, True),
    "hebi": ("Arial", True, True),
    "tiro": ("Times New Roman", False, False),
    "tibo": ("Times New Roman", True, False),
    "tiit": ("Times New Roman", False, True),
    "tibi": ("Times New Roman", True, True),
    "cour": ("Courier New", False, False),
    "cobo": ("Courier New", True, False),
    "coit": ("Courier New", False, True),
    "cobi": ("Courier New", True, True),
}


@dataclass
class SystemFontVariant:
    family: str
    path: Path
    bold: bool
    italic: bool
    ttc_index: int = 0


def strip_subset_prefix(name: str) -> str:
    return SUBSET_PREFIX_RE.sub("", name or "").strip()


def normalize_pdf_font_name(raw_name: str, flags: int = 0) -> tuple[str, bool, bool]:
    clean = strip_subset_prefix(raw_name)
    key = clean.lower().replace(" ", "")
    if key in PDF_FONT_ALIASES:
        fam, b, i = PDF_FONT_ALIASES[key]
        return fam, b or bool(flags & 16), i or bool(flags & 2)

    lower = clean.lower()
    is_bold = bool(flags & 16) or any(w in lower for w in ("bold", "heavy", "black", "demi", "semibold"))
    is_italic = bool(flags & 2) or any(w in lower for w in ("italic", "oblique", "slant"))

    # Strip trailing style markers for clean family display
    fam = re.sub(
        r"[-_,]?(BoldItalic|BoldOblique|Bold|Italic|Oblique|Regular|Medium|SemiBold|Light|MT|PS|PSMT)+$",
        "",
        clean,
        flags=re.IGNORECASE,
    ).strip(" -_,")
    if not fam:
        fam = clean or "Helvetica"
    # Insert spaces in CamelCase like TimesNewRoman -> Times New Roman if known
    if fam.lower() == "timesnewroman":
        fam = "Times New Roman"
    elif fam.lower() == "couriernew":
        fam = "Courier New"
    elif fam.lower() == "segoeui":
        fam = "Segoe UI"
    elif fam.lower() == "trebuchetms":
        fam = "Trebuchet MS"
    return fam, is_bold, is_italic


class FontManager:
    """Manages embedded PDF fonts, glyph coverage checking, and Windows system fonts."""

    def __init__(self) -> None:
        self._system_variants: dict[str, list[SystemFontVariant]] = {}
        self._scanned = False

    def ensure_scanned(self) -> None:
        if self._scanned:
            return
        self._scanned = True
        scan_entries: list[Path] = []
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if win_fonts.exists():
            scan_entries.extend(win_fonts.iterdir())
        for unix_dir in (Path("/usr/share/fonts"), Path("/usr/local/share/fonts")):
            if unix_dir.exists():
                scan_entries.extend(unix_dir.rglob("*"))

        for entry in scan_entries:
            if not entry.is_file():
                continue
            ext = entry.suffix.lower()
            if ext not in (".ttf", ".otf"):
                continue
            try:
                tt = TTFont(str(entry), lazy=True, fontNumber=0)
                name_table = tt.get("name")
                os2 = tt.get("OS/2")
                head = tt.get("head")
                if not name_table:
                    continue
                family = ""
                subfamily = ""
                for rec in name_table.names:
                    if rec.nameID in (16, 1) and rec.platformID in (3, 1):
                        val = rec.toUnicode().strip()
                        if val and (rec.nameID == 16 or not family):
                            family = val
                    elif rec.nameID in (17, 2) and rec.platformID in (3, 1):
                        val = rec.toUnicode().strip()
                        if val and (rec.nameID == 17 or not subfamily):
                            subfamily = val
                tt.close()
                if not family:
                    continue
                sub_lower = subfamily.lower()
                is_bold = "bold" in sub_lower or (os2 is not None and getattr(os2, "usWeightClass", 400) >= 600)
                is_italic = "italic" in sub_lower or "oblique" in sub_lower or bool(
                    head is not None and (getattr(head, "macStyle", 0) & 2)
                )
                key = family.lower()
                self._system_variants.setdefault(key, []).append(
                    SystemFontVariant(family=family, path=entry, bold=is_bold, italic=is_italic)
                )
            except Exception:
                continue

    def list_system_families(self) -> list[str]:
        self.ensure_scanned()
        fams = {variants[0].family for variants in self._system_variants.values() if variants}
        # Put common families first, then alphabetical
        priority = [f for f in BUILTIN_FONT_FAMILIES if f.lower() in self._system_variants]
        rest = sorted(f for f in fams if f not in priority)
        return priority + rest

    def resolve_system_font_path(self, family: str, bold: bool = False, italic: bool = False) -> Path | None:
        self.ensure_scanned()
        # Map PDF Base-14 aliases to installed Windows fonts
        alias_key = family.lower().replace(" ", "")
        if alias_key in PDF_FONT_ALIASES:
            mapped_fam, mb, mi = PDF_FONT_ALIASES[alias_key]
            family = mapped_fam
            bold = bold or mb
            italic = italic or mi
        elif family.lower() == "helvetica":
            family = "Arial"

        variants = self._system_variants.get(family.lower())
        if not variants:
            # Fuzzy prefix/substring match
            for k, v in self._system_variants.items():
                if family.lower() in k or k in family.lower():
                    variants = v
                    break
        if not variants:
            variants = self._system_variants.get("arial") or self._system_variants.get("segoe ui")
        if not variants:
            return None

        # Best match on (bold, italic)
        best = min(
            variants,
            key=lambda v: (int(v.bold != bold) * 2 + int(v.italic != italic)),
        )
        return best.path

    def extract_document_fonts(self, doc: pymupdf.Document) -> list[FontInfoModel]:
        seen_xrefs: set[int] = set()
        seen_names: set[str] = set()
        result: list[FontInfoModel] = []

        for page in doc:
            for f in page.get_fonts(full=True):
                # (xref, ext, type, basefont, name, encoding, referencer)
                xref, ext, ftype, basefont, res_name = f[0], f[1], f[2], f[3], f[4]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                raw = basefont or res_name or f"Font_{xref}"
                is_subset = bool(SUBSET_PREFIX_RE.match(raw))
                fam, bold, italic = normalize_pdf_font_name(raw)
                is_embedded = ext not in ("n/a", "")
                if fam in seen_names and not is_embedded:
                    continue
                seen_names.add(fam)
                result.append(
                    FontInfoModel(
                        id=f"docfont_{xref}",
                        family=fam,
                        raw_name=raw,
                        xref=xref,
                        bold=bold,
                        italic=italic,
                        is_embedded=is_embedded,
                        is_subset=is_subset,
                        source="document",
                    )
                )
        return result

    def list_builtin_fonts(self) -> list[FontInfoModel]:
        self.ensure_scanned()
        items: list[FontInfoModel] = []
        for fam in BUILTIN_FONT_FAMILIES:
            items.append(
                FontInfoModel(
                    id=f"builtin_{fam.lower().replace(' ', '_')}",
                    family=fam,
                    raw_name=fam,
                    xref=None,
                    source="builtin",
                )
            )
        return items

    def get_embedded_font_buffer(self, doc: pymupdf.Document, xref: int) -> tuple[str, bytes] | None:
        try:
            name, ext, _, buf = doc.extract_font(xref)
            if buf and ext.lower() in ("ttf", "otf", "cff", "pfb", "pfa"):
                return ext.lower(), buf
        except Exception:
            pass
        return None

    def _tounicode_codepoints(self, doc: pymupdf.Document, xref: int) -> set[int]:
        codepoints: set[int] = set()
        try:
            ktype, val = doc.xref_get_key(xref, "ToUnicode")
            if ktype != "xref":
                return codepoints
            tu_xref = int(val.split()[0])
            stream = doc.xref_stream(tu_xref).decode("latin1", errors="ignore")
            # Parse beginbfchar blocks: <src> <dst>
            for blk in re.findall(r"beginbfchar\s*(.*?)\s*endbfchar", stream, flags=re.DOTALL):
                for _, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                    if len(dst) <= 8:
                        codepoints.add(int(dst, 16))
            # Parse beginbfrange blocks: <start> <end> <dst_start>
            for blk in re.findall(r"beginbfrange\s*(.*?)\s*endbfrange", stream, flags=re.DOTALL):
                for s_hex, e_hex, d_hex in re.findall(
                    r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk
                ):
                    s_val = int(s_hex, 16)
                    e_val = int(e_hex, 16)
                    d_val = int(d_hex, 16)
                    count = min(4096, max(0, e_val - s_val + 1))
                    for offset in range(count):
                        codepoints.add(d_val + offset)
        except Exception:
            pass
        return codepoints

    def check_font_coverage(
        self,
        doc: pymupdf.Document,
        font_xref: int | None,
        font_family: str,
        text: str,
    ) -> FontCheckResponse:
        chars = [ch for ch in text if not ch.isspace()]
        if not chars:
            return FontCheckResponse(can_use_original=True, suggested_replacement=font_family)

        if font_xref is not None:
            supported: set[int] = set()
            extracted = self.get_embedded_font_buffer(doc, font_xref)
            if extracted:
                _, buf = extracted
                try:
                    fobj = pymupdf.Font(fontbuffer=buf)
                    for ch in chars:
                        if fobj.has_glyph(ord(ch)):
                            supported.add(ord(ch))
                except Exception:
                    pass
            # Subsetted PDFs often strip the embedded TTF cmap and store mappings in /ToUnicode
            if not supported:
                supported = self._tounicode_codepoints(doc, font_xref)
            if supported or extracted:
                missing = sorted({ch for ch in chars if ord(ch) not in supported})
                if not missing:
                    return FontCheckResponse(
                        can_use_original=True,
                        suggested_replacement=font_family,
                    )
                replacement = self._suggest_replacement_family(font_family)
                return FontCheckResponse(
                    can_use_original=False,
                    missing_chars=missing,
                    suggested_replacement=replacement,
                    message=(
                        f"The embedded font '{font_family}' is a subset missing "
                        f"{len(missing)} character(s): {''.join(missing[:12])}"
                    ),
                )

        # Fallback: check against resolved system font or builtin
        sys_path = self.resolve_system_font_path(font_family)
        if sys_path:
            return FontCheckResponse(
                can_use_original=True,
                suggested_replacement=font_family,
            )
        return FontCheckResponse(
            can_use_original=True,
            suggested_replacement="Arial",
        )

    def _suggest_replacement_family(self, orig_family: str) -> str:
        low = orig_family.lower()
        if any(k in low for k in ("times", "serif", "georgia", "cambria", "garamond")):
            return "Times New Roman"
        if any(k in low for k in ("courier", "mono", "consolas", "code")):
            return "Courier New"
        if self.resolve_system_font_path(orig_family):
            return orig_family
        return "Arial"

    def resolve_pymupdf_font(
        self,
        doc: pymupdf.Document,
        font_family: str,
        bold: bool,
        italic: bool,
        text: str,
        font_xref: int | None = None,
        use_original_font: bool = True,
    ) -> tuple[str, pymupdf.Font]:
        """
        Returns (fontname_key, pymupdf.Font) suitable for page.insert_font() / TextWriter.
        Prefers the embedded PDF font ONLY if use_original_font=True, style matches, and all glyphs exist.
        Otherwise uses clean Base-14 for WinAnsi standard families or embeds the matching Windows TrueType font.
        """
        chars = [ch for ch in text if not ch.isspace()]
        if use_original_font and font_xref is not None:
            extracted = self.get_embedded_font_buffer(doc, font_xref)
            if extracted:
                ext, buf = extracted
                try:
                    info = [f for f in self.extract_document_fonts(doc) if f.xref == font_xref]
                    style_matches = True
                    if info:
                        style_matches = (info[0].bold == bold) and (info[0].italic == italic)
                    if style_matches and ext in ("ttf", "otf"):
                        fobj = pymupdf.Font(fontbuffer=buf)
                        if all(fobj.has_glyph(ord(c)) for c in chars):
                            safe_name = f"OrigFont_{font_xref}"
                            return safe_name, fobj
                except Exception:
                    pass

        # Use standard PDF Base-14 fonts when text is pure Latin/WinAnsi for universal ASCII spacing
        low = font_family.lower().strip()
        is_latin_winansi = all(0x20 <= ord(c) <= 0xFF or c in ("\n", "\r", "\t") for c in text)
        if is_latin_winansi:
            if low in ("helvetica", "arial", "sans-serif"):
                code = "hebi" if (bold and italic) else "hebo" if bold else "heit" if italic else "helv"
                return code, pymupdf.Font(code)
            if low in ("times new roman", "times", "times-roman", "serif"):
                code = "tibi" if (bold and italic) else "tibo" if bold else "tiit" if italic else "tiro"
                return code, pymupdf.Font(code)
            if low in ("courier new", "courier", "monospace"):
                code = "cobi" if (bold and italic) else "cobo" if bold else "coit" if italic else "cour"
                return code, pymupdf.Font(code)

        # Resolve matching Windows system font (.ttf / .otf)
        sys_path = self.resolve_system_font_path(font_family, bold=bold, italic=italic)
        if sys_path and sys_path.exists():
            try:
                fobj = pymupdf.Font(fontfile=str(sys_path))
                if all(fobj.has_glyph(ord(c)) for c in chars):
                    safe_key = re.sub(r"[^A-Za-z0-9_]", "_", f"Sys_{font_family}_{int(bold)}_{int(italic)}")
                    return safe_key, fobj
                for fallback in ("Segoe UI", "Arial", "Times New Roman"):
                    fb_path = self.resolve_system_font_path(fallback, bold=bold, italic=italic)
                    if fb_path:
                        fb_font = pymupdf.Font(fontfile=str(fb_path))
                        if all(fb_font.has_glyph(ord(c)) for c in chars):
                            safe_key = re.sub(r"[^A-Za-z0-9_]", "_", f"Fb_{fallback}_{int(bold)}_{int(italic)}")
                            return safe_key, fb_font
                safe_key = re.sub(r"[^A-Za-z0-9_]", "_", f"Sys_{font_family}_{int(bold)}_{int(italic)}")
                return safe_key, fobj
            except Exception:
                pass

        # Base-14 built-in fallback
        if "times" in low or "serif" in low:
            code = "tibi" if (bold and italic) else "tibo" if bold else "tiit" if italic else "tiro"
        elif "courier" in low or "mono" in low:
            code = "cobi" if (bold and italic) else "cobo" if bold else "coit" if italic else "cour"
        else:
            code = "hebi" if (bold and italic) else "hebo" if bold else "heit" if italic else "helv"
        return code, pymupdf.Font(code)


font_manager = FontManager()
