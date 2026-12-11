from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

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
    weight: int = 400
    ttc_index: int = 0


_BOLD_NAME_RE = re.compile(
    r"(bold|heavy|black|demibold|demi|semibold|extrabold|ultrabold|xbold|"
    r"[,_-]bd(?:it|ob)?$|[-_]bx\d*$|cmbx|cmssbx|cmbsy|[-_]w[6-9]$|[-_](600|700|800|900)$)",
    re.IGNORECASE,
)
_ITALIC_NAME_RE = re.compile(
    r"(italic|oblique|slant|[,_-]it$|[-_]ob$|bdit|cmti|cmsl)",
    re.IGNORECASE,
)


def strip_subset_prefix(name: str) -> str:
    return SUBSET_PREFIX_RE.sub("", name or "").strip()


def classify_font_category(family: str, flags: int = 0) -> str:
    """Return 'serif', 'mono', or 'sans' from PDF flags and font family name."""
    low = (family or "").lower()
    if (flags & int(pymupdf.TEXT_FONT_MONOSPACED)) or any(
        k in low for k in ("courier", "mono", "consolas", "menlo", "monaco", "fira code", "jetbrains", "inconsolata", "source code", "cmtt")
    ):
        return "mono"
    if (flags & int(pymupdf.TEXT_FONT_SERIFED)) or any(
        k in low for k in ("times", "serif", "georgia", "cambria", "garamond", "palatino", "bookman", "baskerville", "minion", "charter", "century", "cmr")
    ):
        return "serif"
    return "sans"


def normalize_pdf_font_name(raw_name: str, flags: int = 0) -> tuple[str, bool, bool]:
    clean = strip_subset_prefix(raw_name)
    key = clean.lower().replace(" ", "")
    if key in PDF_FONT_ALIASES:
        fam, b, i = PDF_FONT_ALIASES[key]
        return fam, b or bool(flags & int(pymupdf.TEXT_FONT_BOLD)), i or bool(flags & int(pymupdf.TEXT_FONT_ITALIC))

    is_bold = bool(flags & int(pymupdf.TEXT_FONT_BOLD)) or bool(_BOLD_NAME_RE.search(clean))
    is_italic = bool(flags & int(pymupdf.TEXT_FONT_ITALIC)) or bool(_ITALIC_NAME_RE.search(clean))

    # Strip trailing style markers for clean family display
    fam = re.sub(
        r"(?:[-_,]?(?:BoldItalic|BoldOblique|ExtraBoldItalic|SemiBoldItalic|"
        r"ExtraBold|UltraBold|SemiBold|DemiBold|Bold|Heavy|Black|Medium|"
        r"Italic|Oblique|Regular|Roman|Book|Light|Thin|Condensed|BdIt|Bd|It|Ob|"
        r"W[1-9]|(?:[1-9]00)|Std|Pro|MT|PSMT|PS))+$",
        "",
        clean,
        flags=re.IGNORECASE,
    ).strip(" -_,")
    if not fam:
        fam = clean or "Helvetica"
    # Normalize common PostScript camelCase names
    fam_low = fam.lower().replace(" ", "")
    if fam_low == "timesnewroman":
        fam = "Times New Roman"
    elif fam_low == "couriernew":
        fam = "Courier New"
    elif fam_low == "segoeui":
        fam = "Segoe UI"
    elif fam_low == "trebuchetms":
        fam = "Trebuchet MS"
    elif fam_low == "helveticaneue":
        fam = "Helvetica Neue"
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
            if ext not in (".ttf", ".otf", ".ttc"):
                continue
            font_indices = range(8) if ext == ".ttc" else range(1)
            for fnum in font_indices:
                try:
                    tt = TTFont(str(entry), lazy=True, fontNumber=fnum)
                except Exception:
                    break
                try:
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
                    if not family:
                        continue
                    sub_lower = subfamily.lower()
                    weight = int(getattr(os2, "usWeightClass", 0) or 0) if os2 is not None else 0
                    mac_bold = bool(head is not None and (getattr(head, "macStyle", 0) & 1))
                    is_bold = (
                        mac_bold
                        or weight >= 600
                        or any(k in sub_lower for k in ("bold", "heavy", "black", "demi", "semibold"))
                    )
                    if weight <= 0:
                        weight = 700 if is_bold else 400
                    is_italic = (
                        "italic" in sub_lower
                        or "oblique" in sub_lower
                        or bool(head is not None and (getattr(head, "macStyle", 0) & 2))
                    )
                    key = family.lower()
                    self._system_variants.setdefault(key, []).append(
                        SystemFontVariant(
                            family=family,
                            path=entry,
                            bold=is_bold,
                            italic=is_italic,
                            weight=weight,
                            ttc_index=fnum,
                        )
                    )
                except Exception:
                    continue
                finally:
                    try:
                        tt.close()
                    except Exception:
                        pass

    def list_system_families(self) -> list[str]:
        self.ensure_scanned()
        fams = {variants[0].family for variants in self._system_variants.values() if variants}
        # Put common families first, then alphabetical
        priority = [f for f in BUILTIN_FONT_FAMILIES if f.lower() in self._system_variants]
        rest = sorted(f for f in fams if f not in priority)
        return priority + rest

    def _find_family_variants(self, family: str, flags: int = 0) -> list[SystemFontVariant]:
        self.ensure_scanned()
        alias_key = (family or "").lower().replace(" ", "")
        if alias_key in PDF_FONT_ALIASES:
            family = PDF_FONT_ALIASES[alias_key][0]
        elif (family or "").lower() == "helvetica":
            family = "Arial"

        variants = self._system_variants.get((family or "").lower())
        if not variants and family:
            for k, v in self._system_variants.items():
                if family.lower() in k or k in family.lower():
                    variants = v
                    break
        if not variants:
            cat = classify_font_category(family, flags)
            fallback_order = (
                ("times new roman", "liberation serif", "dejavu serif", "georgia")
                if cat == "serif"
                else ("courier new", "liberation mono", "dejavu sans mono", "consolas")
                if cat == "mono"
                else ("arial", "liberation sans", "dejavu sans", "segoe ui", "calibri")
            )
            for fb in fallback_order:
                if fb in self._system_variants:
                    variants = self._system_variants[fb]
                    break
        return variants or []

    def _pick_best_variant(
        self, family: str, bold: bool = False, italic: bool = False, flags: int = 0
    ) -> SystemFontVariant | None:
        variants = self._find_family_variants(family, flags)
        if not variants:
            return None
        target_weight = 700 if bold else 400
        return min(
            variants,
            key=lambda v: (
                int(v.bold != bold) * 1000
                + int(v.italic != italic) * 500
                + abs(v.weight - target_weight)
            ),
        )

    def resolve_system_font_path(
        self, family: str, bold: bool = False, italic: bool = False, flags: int = 0
    ) -> Path | None:
        alias_key = (family or "").lower().replace(" ", "")
        if alias_key in PDF_FONT_ALIASES:
            mapped_fam, mb, mi = PDF_FONT_ALIASES[alias_key]
            family = mapped_fam
            bold = bold or mb
            italic = italic or mi
        best = self._pick_best_variant(family, bold=bold, italic=italic, flags=flags)
        return best.path if best else None

    def inspect_pdf_font_xref(
        self,
        doc: pymupdf.Document,
        xref: int | None,
        raw_name: str = "",
        flags: int = 0,
        xref_cache: dict[tuple[int | None, str], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Inspect PDF font name, /FontDescriptor (including Type0 /DescendantFonts CIDFonts),
        and embedded TTF/OTF/CFF metadata for accurate weight & style. Uses optional per-doc
        `xref_cache` keyed by `(xref, raw_name)` so shared document fonts are parsed once.
        """
        cache_key = (xref, raw_name)
        base = xref_cache.get(cache_key) if xref_cache is not None else None
        if base is None:
            fam, is_bold, is_italic = normalize_pdf_font_name(raw_name, 0)
            weight = 700 if is_bold else 400
            desc_flags = 0

            if xref is not None and xref > 0:
                try:
                    obj_str = doc.xref_object(xref, compressed=False)
                    # For Type0 / CIDFont wrappers, resolve first descendant CIDFont dictionary
                    desc_match = re.search(r"/DescendantFonts\s*(?:\[\s*)?(\d+)\s+0\s+R", obj_str)
                    font_dict_str = obj_str
                    if desc_match:
                        try:
                            cid_str = doc.xref_object(int(desc_match.group(1)), compressed=False)
                            if cid_str:
                                font_dict_str = cid_str
                        except Exception:
                            pass

                    fd_match = re.search(r"/FontDescriptor\s+(\d+)\s+0\s+R", font_dict_str) or re.search(
                        r"/FontDescriptor\s+(\d+)\s+0\s+R", obj_str
                    )
                    fd_str = font_dict_str
                    if fd_match:
                        fd_str = doc.xref_object(int(fd_match.group(1)), compressed=False)

                    m_fn = re.search(r"/FontName\s*/([^\s/>\[\]]+)", fd_str) or re.search(
                        r"/BaseFont\s*/([^\s/>\[\]]+)", font_dict_str
                    )
                    if m_fn:
                        cand_name = m_fn.group(1)
                        fam2, b2, i2 = normalize_pdf_font_name(cand_name, 0)
                        if not raw_name or re.match(r"^(?:[TF]\d+|CIDFont\+\w+)$", raw_name, re.I):
                            fam = fam2
                        is_bold = is_bold or b2
                        is_italic = is_italic or i2

                    m_fw = re.search(r"/FontWeight\s+(\d+(?:\.\d+)?)", fd_str)
                    if m_fw:
                        fw = int(float(m_fw.group(1)))
                        weight = max(weight, fw) if fw >= 600 else (fw if not is_bold else weight)
                        if fw >= 600:
                            is_bold = True
                    m_sv = re.search(r"/StemV\s+(-?\d+(?:\.\d+)?)", fd_str)
                    if m_sv and float(m_sv.group(1)) >= 102.0:
                        is_bold = True
                        weight = max(weight, 700)
                    m_ia = re.search(r"/ItalicAngle\s+(-?\d+(?:\.\d+)?)", fd_str)
                    if m_ia and float(m_ia.group(1)) <= -2.0:
                        is_italic = True
                    m_fl = re.search(r"/Flags\s+(\d+)", fd_str)
                    if m_fl:
                        df_val = int(m_fl.group(1))
                        if df_val & (1 << 18):  # ForceBold
                            is_bold = True
                            weight = max(weight, 700)
                        if df_val & (1 << 6):  # Italic
                            is_italic = True
                        if df_val & (1 << 1):  # Serif
                            desc_flags |= int(pymupdf.TEXT_FONT_SERIFED)
                        if df_val & (1 << 0):  # FixedPitch
                            desc_flags |= int(pymupdf.TEXT_FONT_MONOSPACED)
                except Exception:
                    pass

                # Extract embedded font buffer only if bold or italic is still unresolved,
                # avoiding repeated multi-hundred-KB TTF decompression/parsing on known styles.
                if not (is_bold and is_italic):
                    extracted = self.get_embedded_font_buffer(doc, xref)
                    if extracted:
                        ext, buf = extracted
                        if ext in ("ttf", "otf", "ttc"):
                            try:
                                tt = TTFont(io.BytesIO(buf), lazy=True, fontNumber=0)
                                os2 = tt.get("OS/2")
                                head = tt.get("head")
                                name_tbl = tt.get("name")
                                if os2 is not None:
                                    usw = int(getattr(os2, "usWeightClass", 0) or 0)
                                    if usw >= 600:
                                        is_bold = True
                                        weight = max(weight, usw)
                                if head is not None:
                                    ms = int(getattr(head, "macStyle", 0) or 0)
                                    if ms & 1:
                                        is_bold = True
                                        weight = max(weight, 700)
                                    if ms & 2:
                                        is_italic = True
                                if name_tbl:
                                    for rec in name_tbl.names:
                                        if rec.nameID in (2, 17) and rec.platformID in (3, 1):
                                            sub = rec.toUnicode().lower()
                                            if any(w in sub for w in ("bold", "heavy", "black", "demi", "semibold")):
                                                is_bold = True
                                            if "italic" in sub or "oblique" in sub:
                                                is_italic = True
                                tt.close()
                            except Exception:
                                pass
                        elif ext == "cff":
                            head_txt = buf[:2048].decode("latin1", errors="ignore").lower()
                            if any(w in head_txt for w in ("bold", "heavy", "black", "semibold", "demibold")):
                                is_bold = True
                                weight = max(weight, 700)
                            if "italic" in head_txt or "oblique" in head_txt:
                                is_italic = True

            base = {
                "family": fam,
                "bold": is_bold,
                "italic": is_italic,
                "weight": weight,
                "flags": desc_flags,
            }
            if xref_cache is not None:
                xref_cache[cache_key] = base

        merged_flags = flags | int(base["flags"])
        out_bold = bool(base["bold"]) or bool(merged_flags & int(pymupdf.TEXT_FONT_BOLD))
        out_italic = bool(base["italic"]) or bool(merged_flags & int(pymupdf.TEXT_FONT_ITALIC))
        return {
            "family": base["family"],
            "bold": out_bold,
            "italic": out_italic,
            "weight": max(int(base["weight"]), 700) if out_bold else int(base["weight"]),
            "flags": merged_flags,
        }

    def extract_document_fonts(
        self,
        doc: pymupdf.Document,
        xref_cache: dict[tuple[int | None, str], dict[str, Any]] | None = None,
    ) -> list[FontInfoModel]:
        seen_xrefs: set[int] = set()
        seen_names: set[tuple[str, bool, bool]] = set()
        result: list[FontInfoModel] = []
        cache = xref_cache if xref_cache is not None else {}

        for page in doc:
            for f in page.get_fonts(full=True):
                # (xref, ext, type, basefont, name, encoding, referencer)
                xref, ext, ftype, basefont, res_name = f[0], f[1], f[2], f[3], f[4]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                raw = basefont or res_name or f"Font_{xref}"
                is_subset = bool(SUBSET_PREFIX_RE.match(raw))
                style_info = self.inspect_pdf_font_xref(doc, xref, raw, xref_cache=cache)
                fam = style_info["family"]
                bold = style_info["bold"]
                italic = style_info["italic"]
                is_embedded = ext not in ("n/a", "")
                if (fam, bold, italic) in seen_names and not is_embedded:
                    continue
                seen_names.add((fam, bold, italic))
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

    @staticmethod
    def _load_variant_font(var: SystemFontVariant) -> pymupdf.Font:
        if var.path.suffix.lower() == ".ttc" and var.ttc_index > 0:
            buf = io.BytesIO()
            tt = TTFont(str(var.path), fontNumber=var.ttc_index)
            tt.save(buf)
            tt.close()
            return pymupdf.Font(fontbuffer=buf.getvalue())
        return pymupdf.Font(fontfile=str(var.path))

    def resolve_pymupdf_font(
        self,
        doc: pymupdf.Document,
        font_family: str,
        bold: bool,
        italic: bool,
        text: str,
        font_xref: int | None = None,
        use_original_font: bool = True,
        xref_cache: dict[tuple[int | None, str], dict[str, Any]] | None = None,
    ) -> tuple[str, pymupdf.Font, bool, bool]:
        """
        Returns (fontname_key, pymupdf.Font, resolved_bold, resolved_italic) suitable for
        page.insert_font() / insert_text().
        Preserves embedded original PDF fonts when style & glyph coverage match; otherwise uses
        matching system TTF/OTF/TTC or Base-14 with explicit resolved style flags so the caller
        can apply synthetic emboldening when no true bold face is installed.
        """
        chars = [ch for ch in text if not ch.isspace()]
        if use_original_font and font_xref is not None:
            extracted = self.get_embedded_font_buffer(doc, font_xref)
            if extracted:
                ext, buf = extracted
                try:
                    info = self.inspect_pdf_font_xref(doc, font_xref, xref_cache=xref_cache)
                    # Allow reusing original non-bold embedded font if only bold was synthetic (`2 Tr`),
                    # signaling resolved_bold=False so caller applies matching 2 Tr stroke weight!
                    italic_matches = info["italic"] == italic
                    style_matches = (info["bold"] == bold) and italic_matches
                    if (style_matches or (bold and not info["bold"] and italic_matches)) and ext in ("ttf", "otf", "cff"):
                        fobj = pymupdf.Font(fontbuffer=buf)
                        if all(fobj.has_glyph(ord(c)) for c in chars):
                            safe_name = f"OrigFont_{font_xref}"
                            return safe_name, fobj, info["bold"], info["italic"]
                except Exception:
                    pass

        # Use standard PDF Base-14 fonts for WinAnsi Base-14 families so bold/italic always match cleanly
        low = (font_family or "").lower().strip()
        cat = classify_font_category(font_family)
        is_latin_winansi = all(0x20 <= ord(c) <= 0xFF or c in ("\n", "\r", "\t") for c in text)
        if is_latin_winansi:
            if low in ("helvetica", "arial", "sans-serif"):
                code = "hebi" if (bold and italic) else "hebo" if bold else "heit" if italic else "helv"
                return code, pymupdf.Font(code), bold, italic
            if low in ("times new roman", "times", "times-roman", "serif"):
                code = "tibi" if (bold and italic) else "tibo" if bold else "tiit" if italic else "tiro"
                return code, pymupdf.Font(code), bold, italic
            if low in ("courier new", "courier", "monospace"):
                code = "cobi" if (bold and italic) else "cobo" if bold else "coit" if italic else "cour"
                return code, pymupdf.Font(code), bold, italic

        # Resolve matching system font (.ttf / .otf / .ttc)
        best = self._pick_best_variant(font_family, bold=bold, italic=italic)
        if best and best.path.exists():
            try:
                fobj = self._load_variant_font(best)
                if all(fobj.has_glyph(ord(c)) for c in chars):
                    safe_key = re.sub(r"[^A-Za-z0-9_]", "_", f"Sys_{best.family}_{int(best.bold)}_{int(best.italic)}")
                    return safe_key, fobj, best.bold, best.italic
                fb_order = (
                    ("Times New Roman", "Liberation Serif", "Georgia")
                    if cat == "serif"
                    else ("Courier New", "Liberation Mono", "Consolas")
                    if cat == "mono"
                    else ("Segoe UI", "Arial", "Liberation Sans", "Times New Roman")
                )
                for fallback in fb_order:
                    fb_var = self._pick_best_variant(fallback, bold=bold, italic=italic)
                    if fb_var and fb_var.path.exists():
                        fb_font = self._load_variant_font(fb_var)
                        if all(fb_font.has_glyph(ord(c)) for c in chars):
                            safe_key = re.sub(
                                r"[^A-Za-z0-9_]", "_", f"Fb_{fb_var.family}_{int(fb_var.bold)}_{int(fb_var.italic)}"
                            )
                            return safe_key, fb_font, fb_var.bold, fb_var.italic
                safe_key = re.sub(r"[^A-Za-z0-9_]", "_", f"Sys_{best.family}_{int(best.bold)}_{int(best.italic)}")
                return safe_key, fobj, best.bold, best.italic
            except Exception:
                pass

        # Base-14 built-in fallback preserving serif/mono/sans classification
        if cat == "serif":
            code = "tibi" if (bold and italic) else "tibo" if bold else "tiit" if italic else "tiro"
        elif cat == "mono":
            code = "cobi" if (bold and italic) else "cobo" if bold else "coit" if italic else "cour"
        else:
            code = "hebi" if (bold and italic) else "hebo" if bold else "heit" if italic else "helv"
        return code, pymupdf.Font(code), bold, italic


font_manager = FontManager()
