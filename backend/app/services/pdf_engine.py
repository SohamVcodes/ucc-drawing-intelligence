"""
Core PDF & Image Processing Engine built on PyMuPDF (fitz), OpenCV, Pillow, and optional Tesseract OCR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import cv2
import fitz
import numpy as np
from PIL import Image

from backend.app.core.config import RENDER_CACHE_DIR
from backend.app.services.colour_engine import classify_hsv_colour_name, detect_annotation_colour

try:
    import pytesseract
    _TESSERACT_AVAILABLE = True
except Exception:
    _TESSERACT_AVAILABLE = False


@dataclass
class DigitalAnnotationCandidate:
    page_number: int
    annot_type: str
    author: str
    content: str
    bbox: tuple[float, float, float, float]
    pre_label: str = "Genuine candidate"
    colour: str = ""
    colour_rgb: dict = field(default_factory=dict)


@dataclass
class PageMetadata:
    page_number: int
    width_pt: float
    height_pt: float
    paper_size: str
    orientation: str
    is_scanned: bool
    text_length: int
    digital_annot_count: int
    raw_text_snippet: str
    digital_annotations: list[DigitalAnnotationCandidate] = field(default_factory=list)
    has_embedded_images: bool = False


@dataclass
class ContextTextBlock:
    text: str
    bbox: tuple[float, float, float, float]
    font_colour: str = ""
    score: float = 0.0


def classify_paper_size(w_pt: float, h_pt: float) -> str:
    w_mm = w_pt * 25.4 / 72.0
    h_mm = h_pt * 25.4 / 72.0
    short_mm, long_mm = sorted((w_mm, h_mm))
    sizes = [
        ("A4", 210, 297), ("Letter", 216, 279), ("A3", 297, 420), ("Tabloid/B", 279, 432),
        ("A2", 420, 594), ("ANSI C", 432, 559), ("A1", 594, 841), ("ANSI D", 559, 864),
        ("A0", 841, 1189), ("ANSI E", 864, 1118),
    ]
    best = min(sizes, key=lambda s: abs(s[1] - short_mm) + abs(s[2] - long_mm))
    return f"{best[0]} ({round(w_mm)}x{round(h_mm)}mm)"


def guess_discipline_from_context(file_name: str, folder_hint: str = "", text_snippet: str = "") -> str:
    combined_folder = folder_hint.lower()
    for disc in (
        "Electrical Engineering", "Pipe Support Engineering", "Piping Engineering",
        "Structural & Physical Design", "System Engineering", "GPD", "Plakon",
    ):
        if disc.lower() in combined_folder:
            return disc

    upper_name = file_name.upper()
    if upper_name.startswith(("ASD-", "SD-", "CL-")):
        return "Pipe Support Engineering"
    if upper_name.startswith(("C-",)):
        return "Piping Engineering"
    if upper_name.startswith(("M-",)):
        return "System Engineering"
    if upper_name.startswith(("E-", "Z-", "S-", "SPLITTER", "XEROX")):
        return "Electrical Engineering"
    if upper_name.startswith(("U_EPK_",)):
        return "Plakon"
    if upper_name.startswith(("SC-", "G-", "D-")):
        return "Structural & Physical Design"
    if re.match(r"^[1-5]-\d+", upper_name):
        return "GPD"

    lower_txt = text_snippet.lower()
    if any(k in lower_txt for k in ("wiring by ucc", "plc", "terminal row", "mcc")):
        return "Electrical Engineering"
    if any(k in lower_txt for k in ("load tag", "psa-", "pipe support", "u-bolt")):
        return "Pipe Support Engineering"
    if any(k in lower_txt for k in ("downcomer", "expansion joint", "pipe", "insulation")):
        return "Piping Engineering"
    if any(k in lower_txt for k in ("p&id", "depac", "nuva feeder", "hcsd")):
        return "System Engineering"
    if any(k in lower_txt for k in ("asce", "concrete", "anchor bolt", "structural")):
        return "Structural & Physical Design"
    return "Unknown"


def _classify_digital_annotation(annot_type: str, author: str, content: str, colour: str = "") -> str:
    if author.strip().lower() == "autocad shx text":
        return "CAD Artifact"
    stripped = content.strip()
    upper = stripped.upper()
    if not stripped:
        return "Graphical Markup"
    if upper in {"ESTCODE", "YES", "NO", "TYP", "REV", "DETAIL", "SHEET", "DRAWING NO."}:
        return "Boilerplate / Status"
    if upper.startswith("REVIEW DONE BY YES/NO"):
        return "Review Status Table"
    if annot_type == "Stamp" or upper in {"APPROVED", "REVISE", "IFC", "FOR REVIEW", "ISSUED FOR CONSTRUCTION"}:
        return "Review Stamp"
    if annot_type == "Highlight" and len(stripped.split()) <= 6:
        return "Highlight Only"
    alnum_only = re.sub(r"[^A-Za-z0-9]", "", stripped)
    if not alnum_only:
        # Colour-independent: keep meaningful short markup symbols regardless of ink colour
        # (filter bare uncoloured punctuation such as standalone '"')
        if colour and colour != "White" and any(sym in stripped for sym in ('"', "'", "±", "Ø", "°", "?")):
            return "Short Markup Tag"
        return "Punctuation / Symbol Fragment"
    if len(stripped) <= 2 or len(alnum_only) <= 2:
        return "Short Markup Tag"
    return "Genuine candidate"


def inspect_document_pages(file_path: Path, file_ext: str) -> list[PageMetadata]:
    ext = file_ext.lower().lstrip(".")
    if ext in ("jpg", "jpeg", "png"):
        with Image.open(file_path) as im:
            w, h = im.size
        return [
            PageMetadata(
                page_number=1, width_pt=float(w), height_pt=float(h),
                paper_size=f"Image ({w}x{h}px)",
                orientation="Landscape" if w >= h else "Portrait",
                is_scanned=True, text_length=0, digital_annot_count=0,
                raw_text_snippet="", digital_annotations=[],
            )
        ]

    pages_meta: list[PageMetadata] = []
    fitz.TOOLS.mupdf_display_errors(False)
    with fitz.open(file_path) as doc:
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            w_pt, h_pt = float(rect.width), float(rect.height)
            txt = page.get_text("text").strip()
            images = page.get_images(full=False)
            has_embedded_images = len(images) > 0
            is_scanned = len(txt) < 80 and has_embedded_images

            rot_mat = page.rotation_matrix
            annots_list: list[DigitalAnnotationCandidate] = []
            seen_keys: set[tuple[str, str]] = set()
            graphical_types = {"Line", "StrikeOut", "Circle", "Square", "Polygon", "PolyLine", "Ink", "Caret"}
            graphical_added = 0
            green_ticks_added = 0
            for annot in (page.annots() or []):
                annot_type = annot.type[1] if annot.type and len(annot.type) > 1 else "Annotation"
                info = annot.info or {}
                author = (info.get("title") or "").strip()
                content = (info.get("content") or "").strip()

                cols = annot.colors or {}
                c_name, c_rgb = detect_annotation_colour(cols.get("stroke"), cols.get("fill"))

                pre_label = _classify_digital_annotation(annot_type, author, content, colour=c_name)
                if pre_label in ("CAD Artifact", "Boilerplate / Status", "Punctuation / Symbol Fragment"):
                    continue

                ar = annot.rect * rot_mat
                nx1 = max(0.0, min(1.0, (float(ar.x0) - float(rect.x0)) / w_pt)) if w_pt > 0 else 0.0
                ny1 = max(0.0, min(1.0, (float(ar.y0) - float(rect.y0)) / h_pt)) if h_pt > 0 else 0.0
                nx2 = max(0.0, min(1.0, (float(ar.x1) - float(rect.x0)) / w_pt)) if w_pt > 0 else 0.0
                ny2 = max(0.0, min(1.0, (float(ar.y1) - float(rect.y0)) / h_pt)) if h_pt > 0 else 0.0

                if not content:
                    if annot_type not in graphical_types:
                        continue
                    # Capture structural graphical markups colour-independently (boxes, clouds, circles, strikethroughs).
                    # Cap only bare textless green Ink/Line/PolyLine marks so heavily checked sheets don't crowd the prompt.
                    if c_name == "Green" and annot_type in ("Ink", "Line", "PolyLine"):
                        if green_ticks_added >= 15:
                            continue
                        green_ticks_added += 1
                    if graphical_added >= 80:
                        continue
                    pad_pt = 6.0 if annot_type in ("Line", "StrikeOut", "Ink") else 4.0
                    probe_rect = fitz.Rect(
                        annot.rect.x0 - pad_pt,
                        annot.rect.y0 - pad_pt,
                        annot.rect.x1 + pad_pt,
                        annot.rect.y1 + pad_pt,
                    )
                    under_txt = " ".join(page.get_textbox(probe_rect).split())[:80]
                    content = f"[Graphical {annot_type} on/near: {under_txt}]" if under_txt else f"[Graphical {annot_type}]"
                    pre_label = "Graphical Markup"
                    graphical_added += 1

                dedupe_key = (annot_type, content, f"{round(nx1,3)}:{round(ny1,3)}")
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)

                annots_list.append(
                    DigitalAnnotationCandidate(
                        page_number=idx, annot_type=annot_type,
                        author=author or "Reviewer", content=content,
                        bbox=(nx1, ny1, nx2, ny2), pre_label=pre_label,
                        colour=c_name, colour_rgb=c_rgb,
                    )
                )

            if len(txt) < 80 and len(annots_list) == 0:
                is_scanned = True

            pages_meta.append(
                PageMetadata(
                    page_number=idx, width_pt=w_pt, height_pt=h_pt,
                    paper_size=classify_paper_size(w_pt, h_pt),
                    orientation="Landscape" if w_pt >= h_pt else "Portrait",
                    is_scanned=is_scanned, text_length=len(txt),
                    digital_annot_count=len(annots_list),
                    raw_text_snippet=" ".join(txt.split())[:1200],
                    digital_annotations=annots_list,
                    has_embedded_images=has_embedded_images,
                )
            )
    return pages_meta


def _file_render_signature(file_path: Path) -> str:
    """Return a short content hash so stale cached renders from a different file are never reused."""
    h = hashlib.sha256()
    try:
        with file_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()[:10]
    except Exception:
        return hashlib.sha256(str(file_path).encode("utf-8")).hexdigest()[:10]


def render_page_to_png(file_path: Path, file_ext: str, page_number: int, document_id: int, dpi: int = 160) -> Path:
    out_dir = RENDER_CACHE_DIR / f"doc_{document_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    sig = _file_render_signature(file_path)
    out_path = out_dir / f"page_{page_number}_dpi{dpi}_{sig}.png"
    if out_path.exists():
        return out_path

    ext = file_ext.lower().lstrip(".")
    if ext in ("jpg", "jpeg", "png"):
        with Image.open(file_path) as im:
            rgb = im.convert("RGB")
            if max(rgb.size) > 4500:
                rgb.thumbnail((4500, 4500))
            rgb.save(out_path, format="PNG")
        return out_path

    fitz.TOOLS.mupdf_display_errors(False)
    with fitz.open(file_path) as doc:
        page = doc[page_number - 1]
        max_dim_pt = max(page.rect.width, page.rect.height)
        effective_dpi = dpi
        if max_dim_pt > 2000:
            effective_dpi = min(dpi, max(140, int(4500 * 72 / max_dim_pt)))
        pix = page.get_pixmap(dpi=effective_dpi, alpha=False)
        pix.save(str(out_path))
    return out_path


def _dominant_colour_from_hsv_pixels(pixels: np.ndarray) -> str:
    """Determine dominant canonical markup colour via frequency histogram (avoids Red 0/180 wraparound distortion)."""
    if len(pixels) == 0:
        return ""
    step = max(1, len(pixels) // 1500)
    sampled = pixels[::step]
    counts: dict[str, int] = {}
    for h_v, s_v, v_v in sampled:
        name = classify_hsv_colour_name(float(h_v), float(s_v), float(v_v))
        if name:
            counts[name] = counts.get(name, 0) + 1
    if not counts:
        return ""
    # Prefer clear chromatic ink (Red/Blue/Orange/Green/Yellow/Cyan) over generic 'Other'
    best_specific = max(
        ((k, v) for k, v in counts.items() if k != "Other"),
        key=lambda kv: kv[1],
        default=None,
    )
    if best_specific and best_specific[1] >= max(3, int(counts.get("Other", 0) * 0.25)):
        return best_specific[0]
    return max(counts.items(), key=lambda kv: kv[1])[0]


def sample_bbox_dominant_colour(image_path: Path, bbox: tuple[float, float, float, float]) -> str:
    """Sample dominant reviewer ink colour inside an extracted bounding box, prioritizing inner core pixels."""
    x1, y1, x2, y2 = bbox
    if x2 <= x1 or y2 <= y1 or not image_path.exists():
        return ""
    img = cv2.imread(str(image_path))
    if img is None:
        return ""
    h, w = img.shape[:2]
    # Sample inner 80% core first to avoid neighbor green tick marks skewing text boxes
    pad_w = (x2 - x1) * 0.10
    pad_h = (y2 - y1) * 0.10
    for ix1, iy1, ix2, iy2 in ((x1 + pad_w, y1 + pad_h, x2 - pad_w, y2 - pad_h), (x1, y1, x2, y2)):
        px1 = max(0, int(ix1 * w))
        py1 = max(0, int(iy1 * h))
        px2 = min(w, int(ix2 * w))
        py2 = min(h, int(iy2 * h))
        if px2 - px1 < 2 or py2 - py1 < 2:
            continue
        roi = img[py1:py2, px1:px2]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([0, 45, 40]), np.array([180, 255, 255]))
        nz = hsv[mask > 0]
        if len(nz) >= 4:
            col = _dominant_colour_from_hsv_pixels(nz)
            if col:
                return col
    return ""


def detect_colored_markup_regions_with_colours(
    image_path: Path, max_regions: int = 32
) -> list[dict]:
    """Detect coloured markup regions across ALL hues (Red, Green, Blue, Orange, Yellow, Cyan, Other) as supporting visual hints."""
    img = cv2.imread(str(image_path))
    if img is None:
        return []
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0, 40, 35]), np.array([180, 255, 255]))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 9))
    dilated = cv2.dilate(mask, kernel, iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes: list[tuple[float, dict]] = []
    min_area = max(64.0, (w * h) * 0.00003)
    max_area = (w * h) * 0.45
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        if min_area <= area <= max_area:
            roi_mask = mask[y : y + bh, x : x + bw]
            roi_hsv = hsv[y : y + bh, x : x + bw]
            nz = roi_hsv[roi_mask > 0]
            col_label = _dominant_colour_from_hsv_pixels(nz) or "Other"
            # Mildly prioritize Red as a strong indicator without starving Green/Blue/Cyan/Yellow/Other markups
            weight = float(area) * (1.25 if col_label == "Red" else 1.0)
            boxes.append(
                (
                    weight,
                    {
                        "bbox": (round(x / w, 4), round(y / h, 4), round((x + bw) / w, 4), round((y + bh) / h, 4)),
                        "colour": col_label,
                    },
                )
            )
    boxes.sort(key=lambda b: b[0], reverse=True)
    return [b[1] for b in boxes[:max_regions]]


def detect_colored_markup_regions(image_path: Path, max_regions: int = 18) -> list[tuple[float, float, float, float]]:
    return [item["bbox"] for item in detect_colored_markup_regions_with_colours(image_path, max_regions=max_regions)]


_REVIEW_INTENT_PATTERN = re.compile(
    r"\b(please|verify|check|confirm|update|change|revise|modify|correct|wrong|missing|add|added|remove|delete|"
    r"replace|rearrange|eliminat\w*|interfer\w*|clash\w*|should\s+be|need\s+to|needs?\s+\w+|no\s+need|"
    r"just\s+show|show\s+\w+|refer|see\s+[a-z0-9]|hold|per\s+\w+|suggest\w*|recommend\w*|clarif\w*|"
    r"comment|depac|risa|bom|scope|summary|pipe\s+scops?|sizing|size\s+to|as\s+per|note\s*:|question|"
    r"can\s+be|could\s+be|instead|move|shift|align|fix|issue|error|typo|tbd|later)\b|\?",
    re.IGNORECASE,
)


def _int_rgb_to_colour_name(color_int: int) -> str:
    """Convert PyMuPDF 24-bit integer span color (0xRRGGBB) to canonical colour name."""
    from backend.app.services.colour_engine import classify_pdf_rgb

    r = ((color_int >> 16) & 0xFF) / 255.0
    g = ((color_int >> 8) & 0xFF) / 255.0
    b = (color_int & 0xFF) / 255.0
    return classify_pdf_rgb((r, g, b))


def extract_contextual_text_blocks(
    file_path: Path,
    file_ext: str,
    page_number: int,
    max_blocks: int = 60,
) -> list[ContextTextBlock]:
    """
    Colour-independently scan ALL digital PDF text blocks across the entire page
    (margins, corners, title block, and interior) and prioritize comment-like,
    instructional, cross-reference, coloured, or margin text blocks so the AI
    never misses black/green/blue/other-coloured notes outside the first 500 chars.
    """
    if file_ext.lower().lstrip(".") != "pdf" or not file_path.exists():
        return []

    fitz.TOOLS.mupdf_display_errors(False)
    candidates: list[ContextTextBlock] = []
    seen_texts: set[str] = set()
    try:
        with fitz.open(file_path) as doc:
            if page_number < 1 or page_number > len(doc):
                return []
            page = doc[page_number - 1]
            rect = page.rect
            w_pt, h_pt = float(rect.width), float(rect.height)
            if w_pt <= 0 or h_pt <= 0:
                return []
            rot_mat = page.rotation_matrix
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                if block.get("type") != 0:
                    continue
                lines_txt: list[str] = []
                colour_counts: dict[str, int] = {}
                for line in block.get("lines", []):
                    l_parts: list[str] = []
                    for span in line.get("spans", []):
                        st = (span.get("text") or "").strip()
                        if not st:
                            continue
                        l_parts.append(st)
                        c_name = _int_rgb_to_colour_name(int(span.get("color", 0) or 0))
                        if c_name:
                            colour_counts[c_name] = colour_counts.get(c_name, 0) + len(st)
                    if l_parts:
                        lines_txt.append(" ".join(l_parts))
                full_txt = " ".join(lines_txt).strip()
                if len(full_txt) < 3:
                    continue
                # Skip pure CAD grid/number tokens
                alnum = re.sub(r"[^A-Za-z0-9]", "", full_txt)
                if len(alnum) <= 2:
                    continue
                upper = full_txt.upper()
                if upper in {"YES", "NO", "REV", "DETAIL", "SECTION", "TYP", "NOTE", "NOTES", "SHEET"}:
                    continue
                norm_key = re.sub(r"\s+", " ", full_txt.lower())[:120]
                if norm_key in seen_texts:
                    continue
                seen_texts.add(norm_key)

                br = fitz.Rect(block["bbox"]) * rot_mat
                nx1 = max(0.0, min(1.0, (float(br.x0) - float(rect.x0)) / w_pt))
                ny1 = max(0.0, min(1.0, (float(br.y0) - float(rect.y0)) / h_pt))
                nx2 = max(0.0, min(1.0, (float(br.x1) - float(rect.x0)) / w_pt))
                ny2 = max(0.0, min(1.0, (float(br.y1) - float(rect.y0)) / h_pt))

                dom_colour = max(colour_counts.items(), key=lambda kv: kv[1])[0] if colour_counts else ""
                # Context-based priority score (colour is a gentle supporting signal, never required)
                score = 0.0
                if _REVIEW_INTENT_PATTERN.search(full_txt):
                    score += 5.0
                if re.match(r"^\d+[\)\.]\s+", full_txt):
                    score += 2.0
                if dom_colour and dom_colour not in ("Black", "White", ""):
                    score += 2.0
                if dom_colour == "Red":
                    score += 1.0
                # Slightly boost longer explanatory prose and margin/top/bottom notes
                if 20 <= len(full_txt) <= 350:
                    score += 1.5
                if nx1 <= 0.10 or nx2 >= 0.90 or ny1 <= 0.10 or ny2 >= 0.90:
                    score += 1.0
                if score >= 2.0:
                    candidates.append(
                        ContextTextBlock(
                            text=full_txt[:220],
                            bbox=(round(nx1, 3), round(ny1, 3), round(nx2, 3), round(ny2, 3)),
                            font_colour=dom_colour,
                            score=score,
                        )
                    )
    except Exception:
        return []

    candidates.sort(key=lambda b: (b.score, len(b.text)), reverse=True)
    return candidates[:max_blocks]


def run_supporting_ocr(image_path: Path) -> str:
    if not _TESSERACT_AVAILABLE:
        return ""
    try:
        text = pytesseract.image_to_string(Image.open(image_path))
        return " ".join(text.split())[:3000]
    except Exception:
        return ""


def extract_markup_crops(
    image_path: Path,
    regions: list[tuple[float, float, float, float]],
    document_id: int,
    page_number: int,
    max_crops: int = 4,
    extra_regions: list[tuple[float, float, float, float]] | None = None,
) -> list[tuple[str, Path]]:
    """Save zoomed crops of top visual/colour regions, uncoloured digital annotation regions, and title block."""
    combined_regions: list[tuple[float, float, float, float]] = list(regions or [])
    if extra_regions:
        for ex in extra_regions:
            ecx, ecy = (ex[0] + ex[2]) / 2.0, (ex[1] + ex[3]) / 2.0
            if not any(r[0] <= ecx <= r[2] and r[1] <= ecy <= r[3] for r in combined_regions):
                combined_regions.append(ex)

    img = cv2.imread(str(image_path))
    if img is None:
        return []
    h, w = img.shape[:2]
    crop_dir = RENDER_CACHE_DIR / f"doc_{document_id}" / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    crops: list[tuple[str, Path]] = []

    # Independently check bottom-right Title Block & Revision Block quadrant for redlines/edits
    # (colour-independent: include when coloured markups OR extra annotation regions fall in title block)
    tb_y1, tb_x1 = int(h * 0.72), int(w * 0.56)
    tb_slice = img[tb_y1:h, tb_x1:w]
    has_tb_color = False
    if tb_slice.size > 0:
        tb_hsv = cv2.cvtColor(tb_slice, cv2.COLOR_BGR2HSV)
        tb_mask = cv2.inRange(tb_hsv, np.array([0, 50, 40]), np.array([180, 255, 255]))
        has_tb_color = int(cv2.countNonZero(tb_mask)) >= 80
    has_tb_annot = any(r[2] >= 0.56 and r[3] >= 0.72 for r in (extra_regions or []))
    include_tb = has_tb_color or has_tb_annot

    if not combined_regions and not include_tb:
        return []

    top_limit = max(1, max_crops - (1 if include_tb else 0)) if combined_regions else 0

    for idx, (x1, y1, x2, y2) in enumerate(combined_regions[:top_limit], start=1):
        pad_x = int(max(40, (x2 - x1) * w * 0.15))
        pad_y = int(max(40, (y2 - y1) * h * 0.15))
        px1 = max(0, int(x1 * w) - pad_x)
        py1 = max(0, int(y1 * h) - pad_y)
        px2 = min(w, int(x2 * w) + pad_x)
        py2 = min(h, int(y2 * h) + pad_y)
        if px2 - px1 < 40 or py2 - py1 < 40:
            continue
        crop = img[py1:py2, px1:px2]
        out_path = crop_dir / f"{image_path.stem}_crop_{idx}.png"
        cv2.imwrite(str(out_path), crop)
        crops.append((f"Region {idx} bbox=({x1:.2f},{y1:.2f},{x2:.2f},{y2:.2f})", out_path))

    if include_tb:
        tx1, ty1, tx2, ty2 = 0.56, 0.72, 1.0, 1.0
        px1, py1, px2, py2 = int(tx1 * w), int(ty1 * h), w, h
        if px2 - px1 >= 40 and py2 - py1 >= 40:
            tb_crop = img[py1:py2, px1:px2]
            tb_path = crop_dir / f"{image_path.stem}_crop_titleblock.png"
            cv2.imwrite(str(tb_path), tb_crop)
            crops.append((f"Title Block / Revision Block Area bbox=({tx1:.2f},{ty1:.2f},{tx2:.2f},{ty2:.2f})", tb_path))
    return crops


def extract_quadrant_crops(
    image_path: Path,
    document_id: int,
    page_number: int,
) -> list[tuple[str, Path]]:
    """Save 4 overlapping quadrant crops for dense/large drawings so every corner gets full zoom fidelity."""
    img = cv2.imread(str(image_path))
    if img is None:
        return []
    h, w = img.shape[:2]
    if max(w, h) < 1000:
        return []
    crop_dir = RENDER_CACHE_DIR / f"doc_{document_id}" / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    quads = [
        ("Quadrant Top-Left", 0.0, 0.0, 0.55, 0.55),
        ("Quadrant Top-Right", 0.45, 0.0, 1.0, 0.55),
        ("Quadrant Bottom-Left", 0.0, 0.45, 0.55, 1.0),
        ("Quadrant Bottom-Right", 0.45, 0.45, 1.0, 1.0),
    ]
    out: list[tuple[str, Path]] = []
    for idx, (label, x1, y1, x2, y2) in enumerate(quads, start=1):
        crop = img[int(y1 * h) : int(y2 * h), int(x1 * w) : int(x2 * w)]
        if crop.size == 0:
            continue
        p = crop_dir / f"{image_path.stem}_quad_{idx}.png"
        cv2.imwrite(str(p), crop)
        out.append((f"{label} global bbox=({x1:.2f},{y1:.2f},{x2:.2f},{y2:.2f})", p))
    return out


def render_candidate_evidence_bytes(
    image_path: Path,
    bbox: tuple[float, float, float, float],
) -> bytes:
    """Return PNG bytes of the candidate's drawing region with a highlight box for human verification."""
    img = cv2.imread(str(image_path))
    if img is None:
        return image_path.read_bytes()
    h, w = img.shape[:2]
    x1, y1, x2, y2 = bbox

    if x2 > x1 and y2 > y1:
        bx1 = max(0, int(x1 * w))
        by1 = max(0, int(y1 * h))
        bx2 = min(w - 1, int(x2 * w))
        by2 = min(h - 1, int(y2 * h))
        cv2.rectangle(img, (bx1, by1), (bx2, by2), (0, 0, 230), max(2, int(min(w, h) * 0.003)))

        margin_x = max(180, int((bx2 - bx1) * 0.85))
        margin_y = max(140, int((by2 - by1) * 0.85))
        cx1 = max(0, bx1 - margin_x)
        cy1 = max(0, by1 - margin_y)
        cx2 = min(w, bx2 + margin_x)
        cy2 = min(h, by2 + margin_y)
        crop = img[cy1:cy2, cx1:cx2]
    else:
        crop = img

    ok, buf = cv2.imencode(".png", crop)
    if not ok:
        return image_path.read_bytes()
    return buf.tobytes()
