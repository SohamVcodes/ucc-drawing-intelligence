"""
Synthetic sample generator for testing without confidential UCC engineering drawings.

Generates clearly labelled SYNTHETIC engineering drawing files:
1. `SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf` (2-page PDF with real digital PyMuPDF annotations
   AND flattened/handwritten-style red/blue reviewer comments + a partially smudged note)
2. `SYNTHETIC_DWG-UCC-204_Piping_GA.png` (PNG with CAD geometry & flattened markups)
3. `SYNTHETIC_DWG-UCC-309_Structural_Detail.jpg` (JPG with CAD detail & reviewer markups)

Also provides a clearly labelled synthetic sample extraction dataset for offline UI/analytics testing.
"""

from __future__ import annotations

from pathlib import Path
import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont

from config import BASE_DIR
from models import DrawingCommentRecord

SAMPLES_DIR = BASE_DIR / "samples"


def _get_font(size: int = 16):
    """Load a clean default TrueType font if available on Windows/Linux, else fallback."""
    for font_name in ("arial.ttf", "DejaVuSans.ttf", "calibri.ttf"):
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_title_block(draw: ImageDraw.ImageDraw, width: int, height: int, dwg_no: str, title: str, rev: str):
    """Draw a standard engineering drawing border and title block."""
    font_lg = _get_font(20)
    font_md = _get_font(15)
    font_sm = _get_font(12)

    # Outer border
    draw.rectangle([20, 20, width - 20, height - 20], outline="black", width=3)

    # Synthetic disclaimer banner at top
    draw.rectangle([30, 26, 480, 56], fill="#fff3cd", outline="#856404", width=1)
    draw.text((40, 33), "SYNTHETIC SAMPLE DATA - NOT A REAL UCC DRAWING", fill="#856404", font=font_sm)

    # Title block bottom-right
    tb_x1, tb_y1 = width - 440, height - 140
    tb_x2, tb_y2 = width - 20, height - 20
    draw.rectangle([tb_x1, tb_y1, tb_x2, tb_y2], fill="white", outline="black", width=2)
    draw.line([tb_x1, tb_y1 + 40, tb_x2, tb_y1 + 40], fill="black", width=1)
    draw.line([tb_x1, tb_y1 + 80, tb_x2, tb_y1 + 80], fill="black", width=1)
    draw.line([tb_x1 + 270, tb_y1 + 80, tb_x1 + 270, tb_y2], fill="black", width=1)

    draw.text((tb_x1 + 12, tb_y1 + 10), "UCC ENGINEERING (SYNTHETIC)", fill="black", font=font_md)
    draw.text((tb_x1 + 12, tb_y1 + 50), f"TITLE: {title}", fill="black", font=font_md)
    draw.text((tb_x1 + 12, tb_y1 + 92), f"DWG NO: {dwg_no}", fill="black", font=font_lg)
    draw.text((tb_x1 + 285, tb_y1 + 92), f"REV: {rev}", fill="black", font=font_lg)


def _draw_revision_cloud(draw: ImageDraw.ImageDraw, x1: int, y1: int, x2: int, y2: int, color: str = "#d62728"):
    """Draw a simple scalloped revision cloud around an area."""
    step = 24
    for x in range(x1, x2, step):
        draw.arc([x, y1 - 10, x + step, y1 + 10], start=180, end=360, fill=color, width=3)
        draw.arc([x, y2 - 10, x + step, y2 + 10], start=0, end=180, fill=color, width=3)
    for y in range(y1, y2, step):
        draw.arc([x1 - 10, y, x1 + 10, y + step], start=90, end=270, fill=color, width=3)
        draw.arc([x2 - 10, y, x2 + 10, y + step], start=270, end=90, fill=color, width=3)


def generate_synthetic_png(path: Path) -> None:
    """Create a synthetic Piping GA PNG with flattened red/blue reviewer markups."""
    width, height = 1400, 950
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font_md = _get_font(18)
    font_note = _get_font(19)

    _draw_title_block(draw, width, height, "SYNTH-UCC-PIP-204", "SYNTHETIC PIPING GA - PUMP BAY", "A")

    # Original black CAD geometry (pipes, pump, dimensions)
    draw.rectangle([180, 320, 320, 440], outline="black", width=3)
    draw.text((215, 370), "P-201A", fill="black", font=font_md)
    draw.line([320, 380, 880, 380], fill="black", width=4)
    draw.line([620, 380, 620, 620], fill="black", width=4)
    draw.line([620, 620, 1020, 620], fill="black", width=4)
    draw.text((420, 350), "4\"-P-1042-CS150", fill="black", font=font_md)
    draw.text((700, 590), "EL. +4250 mm", fill="black", font=font_md)

    # Flattened Red Reviewer Markup 1 (Routing clash)
    _draw_revision_cloud(draw, 580, 345, 760, 460, color="#cc0000")
    draw.line([760, 380, 860, 260], fill="#cc0000", width=3)
    draw.text(
        (865, 235),
        "HOLD: Clash with cable tray CT-12!\nReroute 4\" line to EL +4550 mm.",
        fill="#cc0000",
        font=font_note,
    )

    # Flattened Blue Reviewer Markup 2 (Material spec)
    draw.line([460, 355, 550, 220], fill="#0044cc", width=3)
    draw.text(
        (300, 175),
        "Spec mismatch: Change CS150 to SS316L\nper corrosion study rev 2.",
        fill="#0044cc",
        font=font_note,
    )

    # Flattened Red Markup 3 (Missing flange detail)
    draw.ellipse([295, 355, 345, 405], outline="#cc0000", width=3)
    draw.line([300, 405, 190, 560], fill="#cc0000", width=3)
    draw.text(
        (90, 570),
        "Add WNRF 150# flange & gasket callout\nat P-201A discharge nozzle.",
        fill="#cc0000",
        font=font_note,
    )

    img.save(path, format="PNG")


def generate_synthetic_jpg(path: Path) -> None:
    """Create a synthetic Structural Detail JPG with flattened reviewer comments."""
    width, height = 1400, 950
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font_md = _get_font(18)
    font_note = _get_font(19)

    _draw_title_block(draw, width, height, "SYNTH-UCC-STR-309", "SYNTHETIC PIPE RACK BENT B-04", "0")

    # CAD structural columns & beam
    draw.rectangle([260, 220, 300, 720], outline="black", width=3)
    draw.rectangle([940, 220, 980, 720], outline="black", width=3)
    draw.rectangle([300, 340, 940, 390], outline="black", width=3)
    draw.text((540, 305), "W12x40 BEAM (TYP.)", fill="black", font=font_md)
    draw.text((550, 740), "SPAN = 6400 mm", fill="black", font=font_md)

    # Dimension error markup
    draw.line([540, 755, 680, 755], fill="#cc0000", width=4)  # strikethrough
    draw.text((520, 685), "VERIFY: Grid A-B is 6800 mm, not 6400 mm!", fill="#cc0000", font=font_note)

    # Missing weld symbol markup
    _draw_revision_cloud(draw, 250, 325, 340, 415, color="#006622")
    draw.line([260, 340, 140, 240], fill="#006622", width=3)
    draw.text((60, 185), "Missing 6mm fillet weld symbol\nboth sides at gusset plate.", fill="#006622", font=font_note)

    img.save(path, format="JPEG", quality=92)


def generate_synthetic_pdf(path: Path) -> None:
    """
    Create a 2-page synthetic PFD PDF containing BOTH:
    - Real digital PDF annotations (Text & FreeText) extractable by PyMuPDF
    - Flattened red/blue reviewer comments rendered into the drawing image
    - One intentionally smudged/unreadable comment to verify no-fabrication handling
    """
    # Page 1 image
    width, height = 1400, 950
    p1 = Image.new("RGB", (width, height), "white")
    d1 = ImageDraw.Draw(p1)
    font_md = _get_font(18)
    font_note = _get_font(19)
    _draw_title_block(d1, width, height, "SYNTH-UCC-PFD-101", "SYNTHETIC PROCESS FLOW DIAGRAM", "B")

    # Vessel & pump CAD graphics
    d1.rounded_rectangle([320, 250, 460, 560], radius=35, outline="black", width=3)
    d1.text((365, 390), "V-101", fill="black", font=font_md)
    d1.line([460, 490, 760, 490], fill="black", width=3)
    d1.ellipse([760, 460, 820, 520], outline="black", width=3)
    d1.text((762, 535), "P-102A", fill="black", font=font_md)
    d1.line([820, 490, 1080, 490], fill="black", width=3)
    d1.text((540, 460), "3\"-HC-101-A1", fill="black", font=font_md)

    # Flattened red handwritten-style comment on Page 1
    _draw_revision_cloud(d1, 305, 235, 480, 320, color="#cc0000")
    d1.line([480, 260, 620, 180], fill="#cc0000", width=3)
    d1.text((625, 155), "Update PSV-101 set pressure to 12.5 barg\nper relief valve datasheet.", fill="#cc0000", font=font_note)

    # Partially smudged/unreadable comment on Page 1
    d1.text((120, 640), "Check [###illegible###] bypass size", fill="#cc0000", font=font_note)
    d1.rectangle([185, 636, 330, 668], fill="#cc0000")  # Heavy red smudge obscuring middle word

    # Page 2 image
    p2 = Image.new("RGB", (width, height), "white")
    d2 = ImageDraw.Draw(p2)
    _draw_title_block(d2, width, height, "SYNTH-UCC-PFD-101", "SYNTHETIC PFD - UTILITY HEADER (SH 2)", "B")
    d2.line([200, 400, 1050, 400], fill="black", width=4)
    d2.text((520, 368), "2\"-IA-205-B2 (INSTRUMENT AIR)", fill="black", font=font_md)
    d2.line([400, 400, 400, 580], fill="black", width=3)
    d2.text((340, 595), "TO PCV-201", fill="black", font=font_md)

    # Flattened blue comment on Page 2
    d2.line([420, 510, 580, 580], fill="#0044cc", width=3)
    d2.text((585, 565), "Tag mismatch: P&ID shows PCV-204,\nnot PCV-201. Confirm instrument index.", fill="#0044cc", font=font_note)

    # Build PDF via PyMuPDF and add real digital PDF annotations
    doc = fitz.open()
    for page_img in (p1, p2):
        from io import BytesIO
        buf = BytesIO()
        page_img.save(buf, format="PNG")
        page = doc.new_page(width=width * 0.6, height=height * 0.6)
        page.insert_image(page.rect, stream=buf.getvalue())

    # Add real digital PDF annotations on Page 1 and Page 2
    page1 = doc[0]
    annot1 = page1.add_text_annot(
        fitz.Point(510, 290),
        "Digital Note: Pump P-102A should show standby pump P-102B in parallel.",
    )
    annot1.set_info(title="QA Reviewer (Digital)")
    annot1.update()

    page2 = doc[1]
    annot2 = page2.add_freetext_annot(
        fitz.Rect(140, 140, 460, 190),
        "Digital Callout: Add isolation ball valve upstream of PCV-201.",
        fontsize=11,
        text_color=(0.75, 0, 0),
        fill_color=(1, 0.96, 0.85),
    )
    annot2.set_info(title="Process Lead (Digital)")
    annot2.update()

    doc.save(path)
    doc.close()


def ensure_synthetic_samples_exist() -> list[Path]:
    """Generate the synthetic sample drawings in `samples/` if they do not yet exist."""
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = SAMPLES_DIR / "SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf"
    png_path = SAMPLES_DIR / "SYNTHETIC_DWG-UCC-204_Piping_GA.png"
    jpg_path = SAMPLES_DIR / "SYNTHETIC_DWG-UCC-309_Structural_Detail.jpg"

    if not pdf_path.exists():
        generate_synthetic_pdf(pdf_path)
    if not png_path.exists():
        generate_synthetic_png(png_path)
    if not jpg_path.exists():
        generate_synthetic_jpg(jpg_path)

    return [pdf_path, png_path, jpg_path]


def get_synthetic_demo_records() -> list[DrawingCommentRecord]:
    """
    Return clearly labelled synthetic sample records so students/evaluators can
    test the Review/Edit/Approve/Pareto/Excel workflow even before adding an API key.
    """
    return [
        DrawingCommentRecord(
            error_id="ERR-001",
            drawing_number="SYNTH-UCC-PFD-101",
            page_number=1,
            original_comment="Digital Note: Pump P-102A should show standby pump P-102B in parallel.",
            error_category="Missing Detail / Callout",
            interpretation="Add standby pump P-102B in parallel with P-102A on the PFD.",
            review_required=False,
            source="Digital PDF Annotation (PyMuPDF)",
            approval_status="Approved",
            file_name="SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf",
        ),
        DrawingCommentRecord(
            error_id="ERR-002",
            drawing_number="SYNTH-UCC-PFD-101",
            page_number=1,
            original_comment="Update PSV-101 set pressure to 12.5 barg per relief valve datasheet.",
            error_category="Safety / Code Compliance",
            interpretation="Revise PSV-101 set pressure value to 12.5 barg matching datasheet.",
            review_required=False,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Pending Review",
            file_name="SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf",
        ),
        DrawingCommentRecord(
            error_id="ERR-003",
            drawing_number="SYNTH-UCC-PFD-101",
            page_number=1,
            original_comment="Check [UNREADABLE] bypass size",
            error_category="Unreadable / Needs Clarification",
            interpretation="Middle portion of handwritten note is obscured; manual check required on Sheet 1.",
            review_required=True,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Pending Review",
            file_name="SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf",
        ),
        DrawingCommentRecord(
            error_id="ERR-004",
            drawing_number="SYNTH-UCC-PFD-101",
            page_number=2,
            original_comment="Tag mismatch: P&ID shows PCV-204, not PCV-201. Confirm instrument index.",
            error_category="Tag / Equipment ID Mismatch",
            interpretation="Reconcile control valve tag between PFD (PCV-201) and P&ID/index (PCV-204).",
            review_required=True,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Pending Review",
            file_name="SYNTHETIC_DWG-UCC-101_PFD_Markup.pdf",
        ),
        DrawingCommentRecord(
            error_id="ERR-005",
            drawing_number="SYNTH-UCC-PIP-204",
            page_number=1,
            original_comment='HOLD: Clash with cable tray CT-12! Reroute 4" line to EL +4550 mm.',
            error_category="Routing / Clash / Alignment",
            interpretation='Resolve clash with CT-12 by raising 4"-P-1042-CS150 routing to EL +4550 mm.',
            review_required=False,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Approved",
            file_name="SYNTHETIC_DWG-UCC-204_Piping_GA.png",
        ),
        DrawingCommentRecord(
            error_id="ERR-006",
            drawing_number="SYNTH-UCC-PIP-204",
            page_number=1,
            original_comment="Spec mismatch: Change CS150 to SS316L per corrosion study rev 2.",
            error_category="Material / Specification Issue",
            interpretation="Update line piping class specification from CS150 to SS316L.",
            review_required=False,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Approved",
            file_name="SYNTHETIC_DWG-UCC-204_Piping_GA.png",
        ),
        DrawingCommentRecord(
            error_id="ERR-007",
            drawing_number="SYNTH-UCC-STR-309",
            page_number=1,
            original_comment="VERIFY: Grid A-B is 6800 mm, not 6400 mm!",
            error_category="Dimension / Tolerance Error",
            interpretation="Correct span dimension between Grid A and B from 6400 mm to 6800 mm.",
            review_required=False,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Approved",
            file_name="SYNTHETIC_DWG-UCC-309_Structural_Detail.jpg",
        ),
        DrawingCommentRecord(
            error_id="ERR-008",
            drawing_number="SYNTH-UCC-STR-309",
            page_number=1,
            original_comment="Missing 6mm fillet weld symbol both sides at gusset plate.",
            error_category="Missing Detail / Callout",
            interpretation="Add 6 mm fillet weld symbol (both sides) at the gusset plate connection.",
            review_required=False,
            source="Gemini Multimodal (Handwritten/Flattened)",
            approval_status="Pending Review",
            file_name="SYNTHETIC_DWG-UCC-309_Structural_Detail.jpg",
        ),
    ]
