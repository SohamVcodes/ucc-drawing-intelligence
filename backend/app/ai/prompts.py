"""
Discipline-aware, profile-aware, symbol-aware, colour-aware, and false-positive-guarded prompt builder.
"""

from __future__ import annotations

from typing import Sequence
from backend.app.services.pdf_engine import DigitalAnnotationCandidate


def build_drawing_analysis_prompt(
    file_name: str,
    page_number: int,
    discipline_hint: str,
    discipline_guidance: str,
    categories: Sequence[dict],
    symbols: Sequence[dict],
    historical_examples: Sequence[dict],
    digital_annotations: Sequence[DigitalAnnotationCandidate],
    colored_regions: Sequence[tuple[float, float, float, float]],
    native_text_snippet: str,
    ocr_snippet: str,
    reference_docs: Sequence[dict] = (),
    correction_lessons: Sequence[dict] = (),
    profile_key: str = "GENERAL",
    scope_of_work: str = "2D Drawing",
    colour_rules_text: str = "",
    colored_regions_with_colours: Sequence[dict] = (),
    context_text_blocks: Sequence = (),
) -> str:
    cat_lines = "\n".join(
        f"- [{profile_key}:{c.get('tier', 'specific')}] Code {c['error_code'] if c['error_code'] is not None else 'Custom'}: {c['name']} "
        f"(Examples: {c.get('examples', '')})"
        for c in categories
    )
    sym_lines = (
        "\n".join(
            f"- {s['symbol_name']} [{s['discipline']}]: {s['meaning']} "
            f"(Aliases: {', '.join(s.get('aliases', [])) or 'None'} | Source: {s['legend_source']})"
            for s in symbols
        )
        if symbols
        else "- Use visible drawing legend first; never invent unknown symbol standards."
    )
    ref_lines = (
        "\n".join(
            f"- [{r['doc_type']}] {r['title']} ({r['file_name']}): {r.get('notes', '')}"
            for r in reference_docs
        )
        if reference_docs
        else "- None attached for this discipline."
    )
    hist_lines = (
        "\n".join(
            f"- [{h.get('profile_key', profile_key)} | {h.get('source_sheet', 'History')} | {h.get('discipline', '')} | {h.get('annotation_type') or 'Markup'} -> {h.get('referenced_element') or 'Element'}] "
            f"{h['original_comment']!r} -> {h.get('normalized_comment') or ''} | Category: {h['category_name']} (Code {h['error_code']})"
            + (f" [Colour={h['markup_colour']}]" if h.get("markup_colour") else "")
            for h in historical_examples
        )
        if historical_examples
        else "- None matched yet."
    )
    lesson_lines = (
        "\n".join(
            f"- Confirmed Human Feedback ({l.get('discipline', '')} | {l.get('markup_type') or 'Markup'}): {l['comment']!r} -> "
            f"Corrected {l.get('previous_category') or 'AI'} -> {l.get('corrected_category')} ({l.get('corrected_status')})"
            + (f" | Interpretation: {l['corrected_interpretation']}" if l.get("corrected_interpretation") else "")
            + (f" — {l['notes']}" if l.get("notes") else "")
            for l in correction_lessons
        )
        if correction_lessons
        else "- No prior AI-to-human corrections logged yet."
    )
    annot_lines = (
        "\n".join(
            f"- [{a.annot_type} by {a.author} | colour={a.colour or 'Unknown'} | pre-label={a.pre_label} | bbox=({a.bbox[0]:.3f},{a.bbox[1]:.3f},{a.bbox[2]:.3f},{a.bbox[3]:.3f})]: {a.content!r}"
            for a in digital_annotations
        )
        if digital_annotations
        else "- None found on this page (VISUAL / SCANNED DRAWING — inspect every corner visually!)."
    )
    if colored_regions_with_colours:
        color_lines = ", ".join(
            f"{item['colour']}@({item['bbox'][0]:.2f},{item['bbox'][1]:.2f},{item['bbox'][2]:.2f},{item['bbox'][3]:.2f})"
            for item in colored_regions_with_colours
        )
    else:
        color_lines = (
            ", ".join(f"({b[0]:.2f},{b[1]:.2f},{b[2]:.2f},{b[3]:.2f})" for b in colored_regions)
            if colored_regions
            else "None detected"
        )

    colour_section = colour_rules_text.strip() or (
        "- Red is a strong indicator of a review comment, but colour is a SUPPORTING SIGNAL ONLY — NEVER a mandatory condition or automatic exclusion.\n"
        "- Green, Blue, Black, Yellow, Orange, Cyan, or uncoloured annotations MUST ALL be evaluated by meaning, placement, and visual context.\n"
        "- ONLY bare green/yellow tick marks, checkmarks, or highlights with NO corrective, instructional, referencing, or modifying text are `Checked / No action required`."
    )

    if context_text_blocks:
        context_block_lines = "\n".join(
            f"- [font={getattr(tb, 'font_colour', '') or 'Black/Unknown'} | bbox=({tb.bbox[0]:.3f},{tb.bbox[1]:.3f},{tb.bbox[2]:.3f},{tb.bbox[3]:.3f})]: {tb.text!r}"
            for tb in context_text_blocks
        )
    else:
        context_block_lines = "- No extra contextual digital text blocks extracted (rely on visual scan, digital annotations, and OCR)."

    return f"""You are a senior UCC (United Conveyor Corporation) engineering document reviewer and QA/QC specialist.
Analyze Page {page_number} of file '{file_name}'.

1. TRACKER PROFILE, ENGINEERING DISCIPLINE & SCOPE CONTEXT:
- Active Tracker Profile: {profile_key} (use ONLY categories from this profile below)
- Scope of Work Context: {scope_of_work} (interpret errors appropriately for {scope_of_work}, e.g., 3D Model clashes vs 2D Drawing dimensions)
- Tentative Discipline: {discipline_hint}
- Discipline Guidance: {discipline_guidance}
- Confirm the true engineering discipline from the title block, drawing prefix, symbols, and page content.

1B. MARKUP COLOUR CONTEXT (Supporting Signal ONLY — NEVER a Mandatory Filter or Blind Exclusion!):
- IMPORTANT: Although many comments are Red, real UCC engineering review comments frequently appear in GREEN, BLUE, BLACK, ORANGE, or uncoloured text (including black text inside coloured boxes/callouts).
- Always prioritize SEMANTIC MEANING, PLACEMENT, ARROWS, BOXES, CLOUDS, AND SURROUNDING CONTEXT over ink colour.
{colour_section}

2. SYMBOL REFERENCE LIBRARY & APPROVED REFERENCE DOCUMENTS (Do NOT fabricate standards; use visible legend + this approved reference):
{sym_lines}
Reference Legends / Docs:
{ref_lines}

3. ACTIVE {profile_key} ERROR CATEGORIES (Choose ONLY from these active categories):
{cat_lines}

4. LEARNED PATTERNS FROM {profile_key} HISTORY & EARLIER PDFs (Reference guidance — do NOT force a category if meaning differs):
{hist_lines}

4B. PAST AI MISTAKES CORRECTED BY UCC ENGINEERS ON EARLIER PDFs (Avoid repeating these classification/false-positive mistakes):
{lesson_lines}

5. PRE-EXTRACTED DIGITAL PDF ANNOTATIONS (PyMuPDF, with stroke/fill colours):
{annot_lines}

6. OPENCV VISUAL MARKUP HINT REGIONS [Colour@(x1,y1,x2,y2)] (Supporting hints ONLY — NOT exhaustive! Do NOT ignore black/uncoloured comments outside these regions!):
{color_lines}

7. FULL-PAGE COLOUR-INDEPENDENT DIGITAL TEXT CANDIDATES (Margins, corners, title block, and interior — verify visually whether each is a genuine comment vs original drawing text):
{context_block_lines}

8. SUPPORTING TEXT / OCR SNIPPET (for title block / context verification only):
Native PDF Text: {native_text_snippet[:1200] if native_text_snippet else 'None (scanned/image-only PDF — do NOT skip! Inspect visually at full resolution.)'}
Supporting OCR: {ocr_snippet[:1200] if ocr_snippet else 'Not used'}

CRITICAL RULES — COLOUR-INDEPENDENT, CONTEXT-BASED FULL-PAGE ANALYSIS:
A. Colour-Independent, Whole-Image & High-Res Detail Scan:
   - Read EVERY visible text element on the drawing regardless of colour (RED, GREEN, BLUE, BLACK, ORANGE, YELLOW, CYAN, or uncoloured).
   - Visually inspect ALL quadrants, cropped zoom regions, margins, corners, tables, BOM, dimensions, Title Block, Revision Block, Material Notes, and densely populated engineering areas.
   - Support ALL commentary/markup styles: Manual handwritten comments, Digital text comments, Callouts, Revision clouds, Highlighted text, Circled items, Cross marks (X), Tick marks, Arrows, Dimension corrections, Leader notes, Stamps, Strikethrough text (deletion), Replacement text, Added text, Deleted symbols, Hand sketches, Rectangular/square annotation boxes (even black text inside green/blue/black boxes!), and Reviewer-drawn enclosures.
   - Identify the specific related drawing element (`drawing_element_referenced`): Text, Dimensions, Weld symbols, Structural members, Sections, Detail bubbles, Grid lines, Levels, Notes, Leaders, North arrows, Match lines, Symbols, Tables, BOM, Revision block, or Layers.
   - IMPORTANT — Small Single-Character & Graphical-Only Markups (Do NOT ignore, regardless of colour!):
     * Single-character additions (e.g. a small red, green, or black `"` inches mark added after `.1197` or beside a dimension): extract as actionable unit/dimension correction (`Added inches symbol (")`), explain in `normalized_interpretation`.
     * Cross marks (`X`) / slashes over parentheses, brackets, or valves (e.g., red or green `X` drawn over a valve or over `(` `)` flanking `(REF)`): inspect WHICH exact character/element each `X` covers! When `X` crosses only the brackets `(` `)` and leaves `REF` uncrossed, do NOT write `"X REF X"` or claim to remove `REF`; extract `"Cross marks (X) over brackets/parentheses around REF"` and explain `"Remove brackets/parentheses around REF (keep REF)."`
     * Replacement redlines in Title Block / Approval / Revision cells (e.g., `RJB` struck through in `APP'D.` with `rbb` written directly below, or `SEE ABOVE` crossed out with `1.5` written beside it): pair the struck-through original text and replacement text into ONE `Replacement text` actionable correction explaining `<old> crossed out and replaced with <new>`.
     * Strikethrough deletions WITHOUT written prose (e.g. line crossing out `TYP` under `11/16" TYP` or `1 5/16" TYP`): extract EACH distinct crossed-out location! Set `markup_type = "Strikethrough text"`, `semantic_classification = "Removal instruction"`, `is_actionable_error = true`, `original_comment_transcription = "TYP text crossed out (strikethrough)"` (NEVER invent fake written prose!), and `normalized_interpretation = "Remove the TYP designation from the associated dimension."`.
     * Title Block / Revision Block / Material / Name redlines (even 1-2 char edits): extract verbatim and explain what it replaces/deletes.
B. Context-Based Comment Identification (Extract by Meaning & Placement, NOT Colour!):
   - Identify ALL text elements containing:
     * Correction requests (e.g. `"Correct diameter is 13.7 m"`, `"KKS wrong."`)
     * Design modifications & simplification requests (e.g. `"Just show like this no need to take all the way long to silo area, similarly show water line"`)
     * Engineering recommendations & guidance (e.g. `"An instrument valve can be eliminated only when the instrument is mounted directly on the tapping point with a root valve."` — even if black text inside a coloured box pointing to an X'd valve!)
     * Verification instructions & cross-references (e.g. `"Please verify with piping, it should be sch 80, if yes then pipe scops summary to be updated"`, `"Check how we show mounting of FS..."`, `"See M-005."`, `"Refer comment on M-005"`)
     * Added or missing specifications / flow calculations (e.g. `"Total cooling water flow is..."`, `"Show vent filter fan, flow is 10000 m3/hr @ 250 mm WC"`, `"1.5 kw [2 hp],"`)
     * Reviewer observations and questions (e.g. `"Do we need to change the rating...?"`, `"We need to Hold..."`)
     * Requests to add, remove, replace, rearrange, or update drawing elements (e.g. `"Add ball valve manual (open) for isolation"`, `"This newly added details are interfering..."`)
     * Short annotations and numerical corrections whose surrounding context (box, arrow, callout, valve/line markup) indicates a modification (e.g. `"This line is 8\", see DEPAC program."`, `"3\", ANSI Flange."`, `"8\""`, `"6\""`, `"85 psig"`, `"gal"`, `"Gr. B (Typ)"`).
   - Do NOT skip a comment simply because it is green, blue, black, or lacks explicit verbs like "check" or "change".
C. Differentiate Original Drawing Text from Review Comments (No Blind Extraction!):
   - Do NOT blindly classify every coloured text element OR every block in Section 7 as a comment.
   - Distinguish ORIGINAL DRAWING CONTENT (`is_genuine_comment = false`, `is_actionable_error = false`, `candidate_type = "Original drawing content"`) — unedited equipment names/ID tags, standard pipe dimensions/labels, boilerplate title-block legal notices, legend items, general unedited notes, and workflow stamps (`APPROVED`, `REVISE`, `IFC`, `YES`/`NO` review status tables) — from ACTUAL REVIEWER COMMENTS using annotation boxes, arrows, callouts, revision clouds, strike-through marks, cross-marks (`X`), placement, formatting, and semantic meaning.
   - When a text element is ambiguous (could be a genuine comment or an original/informational note), DO NOT silently discard it: set `candidate_type = "Uncertain — human verification required"`, `is_genuine_comment = true`, `semantic_classification = "Uncertain markup"`, lower `association_clarity` (<75), and explain in `uncertainty_reason` so it goes to manual human review!
D. Context-Aware Multi-Component Grouping (No Duplicate Counting!):
   - When a revision cloud, circle, rectangular box, or arrow clearly belongs to a nearby explanatory comment describing ONE physical correction (e.g., revision cloud around `10 3/4"` + `"this will not fit. do calculations"`, OR circled `(2) 460399-4` + arrow + `"suggested 5/16 nut"`, OR green box `"8) An instrument valve can be eliminated..."` + arrow to green-X'd valve), combine them into ONE error record! Set `drawing_element_referenced` clearly and reference the enclosure/arrow in `normalized_interpretation`.
   - Combine split text lines/boxes forming one logical comment (`"suggested 3/8"` + `"holes"` -> ONE comment).
   - Keep DISTINCT identical short corrections at DIFFERENT drawing locations (e.g., three separate `"8\""` valve markups at different valves) as SEPARATE candidates with their own bboxes!
   - If association between a graphic and nearby text is ambiguous, lower `association_clarity` (<75) and explain in `uncertainty_reason` so it goes to human review.
   - Preserve verification questions (`"SIZE OF SLOT?"`, `"HOLES"`, `"is tab nut positioning correct?..."`) conservatively — NEVER invent numerical dimensions, specs, or unstated engineering calculations!
E. Colour Reporting vs Actionable Meaning:
   - Set `detected_colour` based on the primary colour of THAT comment/markup ink itself (`Red`, `Blue`, `Green`, `Yellow`, `Orange`, `Cyan`, `Black`, or `None`) — do not confuse an adjacent checkmark with the comment's ink!
   - BARE green/yellow tick marks or checkmarks over verified dimensions/labels with NO corrective, modifying, or referencing text are `Checked / No action required` -> set `is_actionable_error = false`, `is_genuine_comment = false`.
   - ANY green, blue, black, orange, or other-coloured annotation that contains a correction, modification, recommendation, verification request, cross-reference, or value change MUST be `is_genuine_comment = true`, `is_actionable_error = true`!
   - Original unedited CAD titles, legends, or workflow stamps (`APPROVED`, `REVISE`, `IFC`) with no error note: set `is_actionable_error = false`, `is_genuine_comment = false`.
F. Verbatim Preservation & Zero Fabrication:
   - Preserve exact spelling and wording in `original_comment_transcription` when written text exists; for graphical-only markups with no written comment, describe ONLY the observed graphical markup concisely (`e.g. "TYP text crossed out"`, `"Added inches symbol (\")"`). Never invent fake reviewer text or dimensions.
   - For unreadable/smudged handwriting, preserve legible parts and use `[UNREADABLE]`.
   - Extract `drawing_number`, `drawing_title`, and `revision` strictly from the title block; use `"Not Visible"` if missing.
G. Exact Linked Bounding Box (`bbox`):
   - Normalized `[0.0..1.0]` coordinates `(x1, y1, x2, y2)` relative to the FULL uploaded drawing image (`(0,0)` top-left, `(1,1)` bottom-right).
   - EVERY `bbox` MUST tightly enclose the actual visible comment/markup/added character and its immediate target — never place a box in empty blank space."""
