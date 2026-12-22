"""
Idempotent database seeding for:
1. 7 Engineering Disciplines matching `./UCC_DATASET/` folders.
2. 13 Broader Classifications from `Error Tracking Sheet_Sample.xlsx` (`Sheet1` / `Sheet1 (2)`).
3. 17 Official UCC Error Categories & Codes preserving exact names/codes from `Report -Frequency & Graph`.
4. Initial discipline-specific symbol library (standards & common legends).
5. Default application settings (90% threshold, Scope of Work options, confidence weights).
"""

from __future__ import annotations

import json
import re
import openpyxl
from sqlalchemy.orm import Session

from backend.app.core.auth import hash_secret, mask_join_code
from backend.app.core.config import GPD_TEMPLATE_PATH, PIPE_SUPPORT_TEMPLATE_PATH, get_settings
from backend.app.models.db_models import (
    AppSetting,
    BroadClassification,
    DepartmentJoinCode,
    EngineeringDiscipline,
    ErrorCategory,
    MarkupColourProfile,
    MarkupColourRule,
    SymbolReference,
    User,
)

DISCIPLINES_SEED = [
    (
        "Electrical Engineering",
        "Electrical Engineering",
        "Control panels, wiring schematics, I/O schedules, PLCs, MCCs, terminal blocks.",
        "Understand IEEE/IEC electrical schematic symbols, terminal row numbers, I/O tags, enclosure/nameplate dimensions, and redline deletion notes.",
    ),
    (
        "Piping Engineering",
        "Piping Engineering",
        "Piping plans, isometric/orthographic layouts, line classes, expansion joints, insulation.",
        "Understand pipe line numbers, flow arrows, matchlines, flange/valve/expansion-joint symbols, insulation callouts, and pipe support tag callouts.",
    ),
    (
        "Pipe Support Engineering",
        "Pipe Support Engineering",
        "Pipe support detail drawings (ASD/SD), hangers, U-bolts, weldments, load tags.",
        "Understand AWS weld symbols (shop vs field, fillet size, both sides), slotted holes, plate washers, base plates, HSS/channel sections, and load tags.",
    ),
    (
        "Structural & Physical Design",
        "Structural & Physical Design",
        "Structural steel framing, foundations, chutes, silos, RISA calcs, general arrangements.",
        "Understand steel member callouts (W-shapes, HSS, angles), grid lines, elevations, section/detail bubbles, north arrows, and concrete anchor bolt embedments.",
    ),
    (
        "System Engineering",
        "System Engineering",
        "P&IDs, PFDs, pneumatic/ash/slurry conveying systems, equipment & instrument loops.",
        "Understand P&ID instrumentation bubbles, control valves, piping scope boundaries, DEPAC/system line sizing, and cross-reference sheet flags.",
    ),
    (
        "GPD",
        "GPD",
        "General Product / Mechanical component & assembly manufacturing drawings.",
        "Understand mechanical tolerances, GD&T, scale callouts, hidden/phantom line conventions, torque notes, and fastener/BOM callouts.",
    ),
    (
        "Plakon",
        "Plakon",
        "Bilingual (English/French) boiler/heat-exchanger/pressure-part fabrication drawings.",
        "Understand bilingual drawing titles, weld/NDT codes (RT, MT/PT), prefabricated vs loose parts (P/S/L), and distinguish highlighted labels from actual review notes.",
    ),
]

BROAD_CLASSIFICATIONS_SEED = [
    ("Technical", "Engineering design & specification issues", "Incorrect member size, missing connection, wrong weld, part number wrong, ECN no, missing, machining symbol, incorrect tolerance"),
    ("Drafting", "CAD drafting & view presentation issues", "Line overlap, missing hidden line, incorrect drawing scale, wrong views"),
    ("Dimension", "Dimensional accuracy or completeness issues", "Incorrect dimension, missing dimension"),
    ("Cosmetic", "Formatting, spelling, or alignment issues", "Text alignment, font size, spelling, typo error"),
    ("Standards", "Engineering codes & symbol standards", "Incorrect symbol, codal issue"),
    ("Coordination", "Inter-discipline clashes & interfaces", "Clash with piping/civil/electrical/system"),
    ("Documentation", "Title block & metadata completeness", "Title block incomplete"),
    ("Revision", "Revision control & tracking", "Revision cloud missing, revision table not updated, revision symbol missing"),
    ("Calculation", "Design calculation consistency", "Design inconsistency"),
    ("Feasibility", "Erection, fabrication, or constructability", "Erection / Fabrication Feasibility"),
    ("Material", "Material specification issues", "Incorrect Material Specified"),
    ("Notes", "Drawing notes & callouts", "Incorrect Notes, Update Notes"),
    ("BOM", "Bill of Materials accuracy", "Incorrect Part Number, Quantity, Description"),
]

# Exact 17 UCC Detailed Error Codes from `Report -Frequency & Graph` (names preserved verbatim)
UCC_17_CATEGORIES = [
    (1, "Construction Clearances", "Feasibility", ["clearance", "weld clearance", "bolt clearance", "impossible", "access", "space"], ["Pipe Support Engineering", "Structural & Physical Design", "Electrical Engineering"]),
    (2, "References", "Documentation", ["reference", "ref dwg", "insulation", "concrete description", "cross reference", "see drawing"], ["Pipe Support Engineering", "Piping Engineering", "System Engineering"]),
    (3, "Weld", "Technical", ["weld", "fillet", "field weld", "shop weld", "weld symbol", "both sides", "bevel"], ["Pipe Support Engineering", "Structural & Physical Design", "Plakon"]),
    (4, "Notes", "Notes", ["note", "notes", "torque", "callout", "cut grating", "u-bolt torque"], ["Pipe Support Engineering", "Piping Engineering", "GPD", "System Engineering"]),
    (5, "Drawing Title Block", "Documentation", ["title", "title block", "template", "project name", "unit number", "revision", "rev"], ["Pipe Support Engineering", "Electrical Engineering", "Structural & Physical Design"]),
    (6, "View", "Drafting", ["view", "orientation", "scale", "section", "deformed view", "plan view", "hidden", "phantom"], ["Pipe Support Engineering", "GPD", "Structural & Physical Design"]),
    (7, "Cosmetic error", "Cosmetic", ["cosmetic", "overlapping", "wipeout", "spelling", "font", "date format", "alignment", "tag"], ["Pipe Support Engineering", "Piping Engineering", "GPD"]),
    (8, "Incorrect file/folder", "Documentation", ["file", "folder", "local drive", "x drive", "wrong pdf", "library", "naming"], ["Pipe Support Engineering", "Electrical Engineering"]),
    (9, "Dim error", "Dimension", ["dim", "dimension", "elevation", "tolerance", "turnbuckle", "radial", "1/8", "16th"], ["Pipe Support Engineering", "GPD", "Piping Engineering", "Structural & Physical Design"]),
    (10, "Location", "Dimension", ["location", "grid", "coordinate", "silo", "shift", "locate"], ["Pipe Support Engineering", "Piping Engineering", "Structural & Physical Design"]),
    (11, "Interferences/misalignment", "Coordination", ["interference", "clash", "misaligned", "not aligned", "interface", "brace interferes"], ["Pipe Support Engineering", "Piping Engineering", "Structural & Physical Design"]),
    (12, "BOM", "BOM", ["bom", "bill of material", "part number", "qty", "quantity", "nut", "washer", "description", "clevis"], ["Pipe Support Engineering", "Piping Engineering", "System Engineering"]),
    (13, "Inaccurate model", "Technical", ["model", "inaccurate", "lug", "washer selection", "guide attachment", "grout", "slotted", "hss", "u-bolt"], ["Pipe Support Engineering", "Structural & Physical Design"]),
    (14, "Risa cals design errors", "Calculation", ["risa", "calc", "stiffener", "anchor bolt", "deflection", "base plate", "beam", "oversized"], ["Pipe Support Engineering", "Structural & Physical Design"]),
    (15, "Overwriting load Values", "Calculation", ["load", "overwriting", "cold load", "lateral load", "dead load", "caeser"], ["Pipe Support Engineering"]),
    (16, "Pipe stress design errors", "Calculation", ["pipe stress", "restraint", "caeser", "ice load", "elbow", "thermal"], ["Pipe Support Engineering", "Piping Engineering"]),
    (17, "Load Table Notes/Tittles", "Notes", ["load table", "footer", "pipe type", "gap note", "trademark"], ["Pipe Support Engineering"]),
]

SYMBOLS_SEED = [
    ("Pipe Support Engineering", "Fillet Weld Symbol", "Triangle on reference line indicating fillet weld; flag/circle at junction indicates field weld vs shop weld; both sides indicated by triangles above & below line.", ["fillet", "shop weld", "field weld"], "AWS A2.4 / UCC Pipe Support Std"),
    ("Pipe Support Engineering", "Pipe Support Load Tag", "Boxed tag (e.g., PSA-0141, W100180) identifying support assembly and directional load schedule.", ["load tag", "PSA", "NF"], "UCC Pipe Support Legend"),
    ("Piping Engineering", "Match Line", "Dashed/phantom boundary line referencing continuation on an adjacent piping plan drawing.", ["matchline", "continuation"], "UCC Piping Std"),
    ("Piping Engineering", "North Arrow", "Plan orientation indicator; must align consistently across related piping and structural sheets.", ["N", "north"], "UCC Drawing Std"),
    ("Structural & Physical Design", "Section / Detail Bubble", "Circular callout with section letters (e.g., C-C) and target sheet reference.", ["detail bubble", "section cut"], "AISC / UCC Structural Std"),
    ("Electrical Engineering", "Terminal Block & I/O Tag", "Numbered terminal row circle/box and PLC I/O address marker on schematic sheets.", ["EATB", "I/O", "PLC"], "UCC Electrical Schematic Legend"),
    ("System Engineering", "Instrument Bubble (P&ID)", "Circular instrument tag (e.g., PCV, PSV, PIT) showing field vs panel mounted control devices.", ["PCV", "PSV", "instrument"], "ISA-5.1 / UCC P&ID Legend"),
    ("Plakon", "NDT Inspection Code", "Fabrication inspection callout (RT: Radiographic, MT/PT: Magnetic/Penetrant surface crack test).", ["RT", "MT/PT"], "Plakon Title Block Legend"),
]


def _clean_code_label(raw: str) -> str:
    return re.sub(r"^\d+\.\s*", "", (raw or "").strip()).strip()


PIPE_SUPPORT_BROAD_FALLBACK: list[tuple[int, str]] = [
    (1, "Construction Clearances"),
    (2, "References"),
    (3, "Weld"),
    (4, "Notes"),
    (5, "Drawing Title Block"),
    (6, "View"),
    (7, "Cosmetic error"),
    (8, "Incorrect file/folder"),
    (9, "Dim error"),
    (10, "Location"),
    (11, "Interferences/misalignment"),
    (12, "BOM"),
    (13, "Inaccurate model"),
    (14, "Risa cals issues/errors"),
    (15, "Overwriting load Values"),
    (16, "Pipe stress design errors"),
    (17, "Load Table Notes/Titles/Details"),
    (18, "Missing/Inaccurate detail"),
    (19, "Enhancement/Additional info"),
]

PIPE_SUPPORT_SPECIFIC_FALLBACK: list[tuple[int, str]] = [
    (1, "Support clashing"),
    (2, "Bolt clearances/Guage/Weld Clearance"),
    (3, "Reference dwg"),
    (4, "Shop/field weld"),
    (5, "Concrete Information (existing OR new)"),
    (6, "Notes"),
    (7, "BOM"),
    (8, "Drawing Title Block"),
    (9, "Grid marking"),
    (10, "Weld Size"),
    (11, "Dimensions"),
    (12, "PSA Numbering"),
    (13, "Weld Symbol representation"),
    (14, "X drive path in Load Table (ACC)"),
    (15, "Trademark symbol for conveyor pipes"),
    (16, "Flatten Text in PDF"),
    (17, "Resolution of force components"),
    (18, "Working in ACC"),
    (19, "Insulation"),
    (20, "View (orientation/overlapping/Incorrect)"),
    (21, "Text (Overlapping/Missing/wrong text)"),
    (22, "U-bolt/ Torque"),
    (23, "3D Modelling Missing items"),
    (24, "3D Modelling Support Misalignment"),
    (25, "Risa/Calc"),
    (26, "Ease of welding at site (feasibility)"),
    (27, "Same operating dead load/Plugged load values"),
    (28, "Lateral thermal load for plain support for conveyor pipe"),
    (29, "Revision status & load values for existing supports"),
    (30, "Overwriting values in Load Table for CS lines"),
    (31, "Improper Design"),
    (32, "Existing steel evaluation"),
    (33, "Spring Selection"),
    (34, "Caeser Modelling errors"),
    (35, "Load Table notes"),
    (36, "Missing weld"),
    (37, "3D model Incorrect parts selection"),
    (38, "Drawing template/project name"),
    (39, "Instrument clearance"),
]

GPD_CATEGORIES_FALLBACK: list[tuple[int, str]] = [
    (1, "Overdimensioning or Underdimensioning"),
    (2, "Dimensions inside of view"),
    (3, "Titile block error ( Revision/ECR number/template/date/Scale format)"),
    (4, "Standard drawing notes"),
    (5, "Standard Dimensional requirement (REF/TYP/Straddling centerlines/dimension precision)"),
    (6, "Standard text height and font for dimensions and notes"),
    (7, "Typo errors"),
    (8, "Part details shown are not complete for manufacturing"),
    (9, "Standard requirement for specs"),
    (10, "BOM errors"),
    (11, "ECN lines and stock status errors"),
    (12, "AX errors ( Drawing title, paint code, spares, Obsolete/Directly replaced/FPO)"),
    (13, "Incorrect welding symbols/missing welding"),
    (14, "Fastener part numbers and sizes like bolt length"),
    (15, "Missing hole locating dimensions"),
    (16, "Dimensioning to hidden lines"),
    (17, "non removal of unwanted centerlines"),
    (18, "linetype scale"),
    (19, "Gap of dimension line from arc/ circle"),
    (20, "Text alingment"),
    (21, "Extra views which are not necessary/graphical errors"),
    (22, "Incorrect profile/ Dimensions"),
    (23, "Thickness provided in material section/Missing Material"),
    (24, "View scales not correct"),
    (25, "Part number taken for existing available parts in AX"),
    (26, "Incorrect views or Extra views which are not necessary"),
    (27, "P/N short form used in table"),
    (28, "Estimated weight [LBS] formating"),
    (29, "Short forms used for Bolt Circle, Part Number, Deep"),
    (30, "Incorrect notes callouts"),
    (31, "Dimensional overlap which can be easily removed"),
    (32, "Incorrect views"),
    (33, "Serial numbers on specification sheets"),
    (34, "ECN not written for revised drawing"),
    (35, "Wrong part number callout"),
    (36, "Incorrect material"),
    (37, "Old revision symbols not removed"),
    (38, "Tolerance Error"),
    (39, "In ECN new drawing mentioned for revised drawing"),
    (40, "GD & T called out in notes"),
    (41, "New BOM is not ticked in ECN for newly created BOM"),
]


def _load_pipe_support_categories() -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    broad: list[tuple[int, str]] = []
    specific: list[tuple[int, str]] = []
    if PIPE_SUPPORT_TEMPLATE_PATH.exists():
        wb = openpyxl.load_workbook(PIPE_SUPPORT_TEMPLATE_PATH, data_only=True)
        if "Error Codes" in wb.sheetnames:
            ws = wb["Error Codes"]
            for r in range(6, 60):
                b_code, b_name = ws.cell(r, 2).value, ws.cell(r, 3).value
                if isinstance(b_code, (int, float)) and b_name and str(b_name).strip():
                    broad.append((int(b_code), _clean_code_label(str(b_name))))
                s_code, s_name = ws.cell(r, 8).value, ws.cell(r, 9).value
                if isinstance(s_code, (int, float)) and s_name and str(s_name).strip():
                    specific.append((int(s_code), _clean_code_label(str(s_name))))
    return (broad or list(PIPE_SUPPORT_BROAD_FALLBACK)), (specific or list(PIPE_SUPPORT_SPECIFIC_FALLBACK))


def _load_gpd_categories() -> list[tuple[int, str]]:
    cats: list[tuple[int, str]] = []
    if GPD_TEMPLATE_PATH.exists():
        wb = openpyxl.load_workbook(GPD_TEMPLATE_PATH, data_only=True)
        if "Error Codes & Action Items" in wb.sheetnames:
            ws = wb["Error Codes & Action Items"]
            for r in range(7, 60):
                g_code, g_name = ws.cell(r, 2).value, ws.cell(r, 3).value
                if isinstance(g_code, (int, float)) and g_name and str(g_name).strip():
                    cats.append((int(g_code), _clean_code_label(str(g_name))))
    return cats or list(GPD_CATEGORIES_FALLBACK)


def seed_database(db: Session) -> None:
    """Populate reference tables idempotently on application startup."""
    settings = get_settings(override_env=False)

    # 1. Engineering Disciplines
    if db.query(EngineeringDiscipline).count() == 0:
        for name, folder, desc, guidance in DISCIPLINES_SEED:
            db.add(EngineeringDiscipline(name=name, folder_name=folder, description=desc, symbol_guidance=guidance))

    # 2. Broad Classifications (13)
    broad_map: dict[str, int] = {}
    if db.query(BroadClassification).count() == 0:
        for name, desc, ex in BROAD_CLASSIFICATIONS_SEED:
            bc = BroadClassification(name=name, description=desc, examples=ex)
            db.add(bc)
            db.flush()
            broad_map[name] = bc.id
    else:
        for bc in db.query(BroadClassification).all():
            broad_map[bc.name] = bc.id

    # 3A. 17 General UCC Error Categories (namespaced GENERAL:*)
    existing_general = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GENERAL").all()
    if not existing_general:
        for code, name, broad_name, keywords, disc_list in UCC_17_CATEGORIES:
            db.add(
                ErrorCategory(
                    profile_key="GENERAL",
                    category_uid=f"GENERAL:{code}",
                    category_tier="specific",
                    error_code=code,
                    name=name,
                    description=f"Official UCC Error Code {code}: {name}",
                    examples=", ".join(keywords[:4]),
                    keywords_json=json.dumps(keywords),
                    discipline_mappings_json=json.dumps(disc_list),
                    broad_classification_id=broad_map.get(broad_name),
                    is_active=True,
                    version=1,
                )
            )
    else:
        for cat in existing_general:
            if not cat.category_uid and cat.error_code is not None:
                cat.category_uid = f"GENERAL:{cat.error_code}"
            if not cat.profile_key:
                cat.profile_key = "GENERAL"

    # 3B. Pipe Support Dual Error Code Tables (19 broad + 39 specific, kept separate)
    if db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT").count() == 0:
        ps_broad, ps_spec = _load_pipe_support_categories()
        for code, name in ps_broad:
            db.add(
                ErrorCategory(
                    profile_key="PIPE_SUPPORT",
                    category_uid=f"PIPE_SUPPORT_BROAD:{code}",
                    category_tier="broad",
                    error_code=code,
                    name=name,
                    description=f"Pipe Support Broad Code {code}: {name}",
                    keywords_json=json.dumps([w.lower() for w in re.findall(r"[a-zA-Z0-9-]+", name) if len(w) > 2]),
                    discipline_mappings_json=json.dumps(["Pipe Support Engineering"]),
                    is_active=True,
                    version=1,
                )
            )
        for code, name in ps_spec:
            db.add(
                ErrorCategory(
                    profile_key="PIPE_SUPPORT",
                    category_uid=f"PIPE_SUPPORT:{code}",
                    category_tier="specific",
                    error_code=code,
                    name=name,
                    description=f"Pipe Support Specific Code {code}: {name}",
                    keywords_json=json.dumps([w.lower() for w in re.findall(r"[a-zA-Z0-9-]+", name) if len(w) > 2]),
                    discipline_mappings_json=json.dumps(["Pipe Support Engineering"]),
                    is_active=True,
                    version=1,
                )
            )

    # 3C. GPD Error Categories (41 detailed codes, namespaced GPD:*)
    if db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GPD").count() == 0:
        for code, name in _load_gpd_categories():
            db.add(
                ErrorCategory(
                    profile_key="GPD",
                    category_uid=f"GPD:{code}",
                    category_tier="specific",
                    error_code=code,
                    name=name,
                    description=f"GPD Error Code {code}: {name}",
                    keywords_json=json.dumps([w.lower() for w in re.findall(r"[a-zA-Z0-9-]+", name) if len(w) > 2]),
                    discipline_mappings_json=json.dumps(["GPD"]),
                    is_active=True,
                    version=1,
                )
            )

    # 4. Initial Symbol References
    if db.query(SymbolReference).count() == 0:
        for disc, sym_name, meaning, aliases, src in SYMBOLS_SEED:
            db.add(
                SymbolReference(
                    discipline=disc,
                    symbol_name=sym_name,
                    meaning=meaning,
                    aliases_json=json.dumps(aliases),
                    legend_source=src,
                    is_active=True,
                )
            )

    # 5. Markup Colour Convention Profiles (UCC Confirmed + General Reference)
    if db.query(MarkupColourProfile).count() == 0:
        ucc_prof = MarkupColourProfile(
            name="UCC Confirmed Markup Convention",
            description="Confirmed UCC rule: Green highlights/checkmarks indicate checked/correct elements (no action required).",
            priority_tier="discipline",
            scope_discipline=None,
            is_default_ucc=True,
            is_active=True,
        )
        db.add(ucc_prof)
        db.flush()
        for col, meaning, sem, req_act, notes in [
            ("Green", "Checked / Correct (No action required)", "Checked / No action required", False, "Confirmed UCC drawing convention: green highlight/check means verified OK."),
            ("Red", "To Do / Actionable Error Correction", "Actionable correction", True, "Reviewer correction, strikeout, or actionable instruction."),
            ("Blue", "Informational Note", "Informational note", False, "Determine from text context if corrective action is requested."),
            ("Yellow", "Checked / Highlighted", "Checked / No action required", False, "Highlight alone without review instruction is non-actionable."),
            ("Orange", "Drafter Comment", "Drafter comment", False, "Drafter note/question; review whether actionable."),
        ]:
            db.add(
                MarkupColourRule(
                    profile_id=ucc_prof.id,
                    colour_name=col,
                    meaning=meaning,
                    semantic_classification=sem,
                    requires_action=req_act,
                    is_enabled=True,
                    notes=notes,
                )
            )

        gen_prof = MarkupColourProfile(
            name="General Engineering Reference",
            description="General shared engineering colour convention: Red=To Do, Blue=Notes, Green=Remove, Yellow=Checked, Orange=Drafter Comment.",
            priority_tier="reference",
            is_default_ucc=False,
            is_active=True,
        )
        db.add(gen_prof)
        db.flush()
        for col, meaning, sem, req_act, notes in [
            ("Red", "To Do", "Actionable correction", True, "Standard general redline To-Do item."),
            ("Blue", "Notes", "Informational note", False, "Informational/explanatory note."),
            ("Green", "Remove", "Removal instruction", True, "Under general reference convention, green indicates removal instruction."),
            ("Yellow", "Checked", "Checked / No action required", False, "Checked/verified marking."),
            ("Orange", "Drafter Comment", "Drafter comment", False, "Drafter comment for review."),
        ]:
            db.add(
                MarkupColourRule(
                    profile_id=gen_prof.id,
                    colour_name=col,
                    meaning=meaning,
                    semantic_classification=sem,
                    requires_action=req_act,
                    is_enabled=True,
                    notes=notes,
                )
            )

    # 6. Default App Settings (incl. profile-specific scope options)
    defaults = {
        "auto_approval_threshold": settings.default_auto_approval_threshold,
        "discipline_thresholds": {},
        "confidence_weights": {
            "genuine_detection": 0.25,
            "transcription": 0.25,
            "classification": 0.20,
            "discipline_symbol": 0.15,
            "element_association": 0.15,
        },
        "scope_options": ["2D Drawing", "3D Model", "Load Table", "Calcs", "Design Report", "Risa", "3D Block standard", "LabRest", "Other"],
        "cloud_consent_required": True,
        "retention_days": 90,
        "ai_provider": settings.ai_provider,
        "gemini_model": settings.gemini_model,
        "openai_model": settings.openai_model,
        "anthropic_model": settings.anthropic_model,
        "custom_api_base_url": settings.custom_api_base_url,
        "custom_api_model": settings.custom_api_model,
        "colour_classification_enabled": True,
    }
    for k, val in defaults.items():
        if not db.query(AppSetting).filter(AppSetting.key == k).first():
            db.add(AppSetting(key=k, value_json=json.dumps(val)))

    # 7. Optional Admin Account & Per-Department Join Codes from `.env`
    if settings.admin_email and settings.admin_password:
        existing_admin = db.query(User).filter(User.email == settings.admin_email).first()
        if not existing_admin:
            db.add(
                User(
                    full_name=settings.admin_name,
                    email=settings.admin_email,
                    password_hash=hash_secret(settings.admin_password),
                    role="admin",
                    department=None,
                    is_active=True,
                )
            )
    for dept_name, plain_code in settings.dept_join_codes.items():
        existing_code = db.query(DepartmentJoinCode).filter(DepartmentJoinCode.department == dept_name).first()
        if not existing_code:
            db.add(
                DepartmentJoinCode(
                    department=dept_name,
                    code_hash=hash_secret(plain_code),
                    code_preview=mask_join_code(plain_code),
                    updated_by="ENV",
                )
            )

    db.commit()
