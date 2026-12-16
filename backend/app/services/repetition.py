"""
Repetitive error clustering & analytical count calculation (Part 14).
"""

from __future__ import annotations

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from backend.app.models.db_models import Document, DrawingPage, ExtractedCandidate, SimilarityGroup
from backend.app.services.feedback import APPROVED_STATES


def rebuild_similarity_groups(
    db: Session, similarity_threshold: float = 82.0, profile_key: str | None = None
) -> list[dict]:
    q = db.query(ExtractedCandidate).filter(
        ExtractedCandidate.approval_status.in_(APPROVED_STATES),
        ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
        ExtractedCandidate.is_actionable_error == True,  # noqa: E712
    )
    if profile_key:
        q = q.filter(ExtractedCandidate.profile_key == profile_key)
    approved = q.order_by(ExtractedCandidate.id.asc()).all()

    if not approved:
        return []

    clusters: list[dict] = []
    for cand in approved:
        text = (cand.normalized_interpretation or cand.original_comment).strip().lower()
        cand_prof = cand.profile_key or "GENERAL"
        placed = False
        for cl in clusters:
            if cand.error_code != cl["error_code"] or cand_prof != cl["profile_key"]:
                continue
            score = fuzz.token_sort_ratio(text, cl["canonical_lower"])
            if score >= similarity_threshold:
                cl["members"].append(cand)
                placed = True
                break
        if not placed:
            clusters.append(
                {
                    "canonical": cand.normalized_interpretation or cand.original_comment,
                    "canonical_lower": text,
                    "profile_key": cand_prof,
                    "ecr_number": cand.ecr_number or "",
                    "discipline": cand.engineering_discipline,
                    "error_code": cand.error_code,
                    "category_name": cand.error_category_name,
                    "members": [cand],
                }
            )

    for cl in clusters:
        members: list[ExtractedCandidate] = cl["members"]
        dwg_set = {m.drawing_number for m in members if m.drawing_number and m.drawing_number != "Not Visible"}
        proj_set = {m.project_id for m in members}
        if len(members) == 1:
            scope = "Single Observation"
        elif len(proj_set) > 1:
            scope = "Across Projects"
        elif len(dwg_set) > 1:
            scope = "Across Multiple Drawings"
        else:
            scope = "Repeated Within Same Drawing"

        existing_gid = next((m.similarity_group_id for m in members if m.similarity_group_id), None)
        grp = db.query(SimilarityGroup).filter(SimilarityGroup.id == existing_gid).first() if existing_gid else None
        if grp is None:
            grp = SimilarityGroup(
                group_name=cl["canonical"][:100],
                canonical_description=cl["canonical"],
                profile_key=cl["profile_key"],
                ecr_number=cl["ecr_number"],
                discipline=cl["discipline"],
                error_code=cl["error_code"],
                category_name=cl["category_name"],
                repetition_scope=scope,
                user_confirmed=False,
            )
            db.add(grp)
            db.flush()
        elif not grp.user_confirmed:
            grp.repetition_scope = scope
            grp.profile_key = cl["profile_key"]

        for m in members:
            m.similarity_group_id = grp.id

    db.commit()
    return get_similarity_summary(db, profile_key=profile_key)


def get_similarity_summary(db: Session, profile_key: str | None = None) -> list[dict]:
    gq = db.query(SimilarityGroup)
    if profile_key:
        gq = gq.filter(SimilarityGroup.profile_key == profile_key)
    groups = gq.all()
    results = []
    for grp in groups:
        members = (
            db.query(ExtractedCandidate)
            .filter(
                ExtractedCandidate.similarity_group_id == grp.id,
                ExtractedCandidate.approval_status.in_(APPROVED_STATES),
                ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
                ExtractedCandidate.is_actionable_error == True,  # noqa: E712
            )
            .all()
        )
        if not members:
            continue
        drawings = sorted({m.drawing_number for m in members if m.drawing_number and m.drawing_number != "Not Visible"})
        projects = sorted({m.project.plant_name for m in members if m.project})
        ecrs = sorted({m.ecr_number for m in members if m.ecr_number})
        disciplines = sorted({m.engineering_discipline for m in members})
        results.append(
            {
                "group_id": grp.id,
                "profile_key": grp.profile_key or "GENERAL",
                "ecr_number": ecrs[0] if ecrs else (grp.ecr_number or ""),
                "group_name": grp.group_name,
                "canonical_description": grp.canonical_description,
                "error_code": grp.error_code,
                "category_name": grp.category_name,
                "repetition_scope": grp.repetition_scope,
                "user_confirmed": grp.user_confirmed,
                "repetitive_count": len(members),
                "drawing_count": len(drawings) if drawings else None,
                "drawings": drawings,
                "projects": projects,
                "disciplines": disciplines,
                "member_ids": [m.id for m in members],
            }
        )
    results.sort(key=lambda r: r["repetitive_count"], reverse=True)
    return results


def get_gpd_ecr_repetitive_summary(db: Session) -> list[dict]:
    """Group approved actionable GPD errors by ECR + confirmed repetitive cluster/category."""
    cands = (
        db.query(ExtractedCandidate)
        .filter(
            ExtractedCandidate.profile_key == "GPD",
            ExtractedCandidate.approval_status.in_(APPROVED_STATES),
            ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
            ExtractedCandidate.is_actionable_error == True,  # noqa: E712
        )
        .order_by(ExtractedCandidate.id.asc())
        .all()
    )
    buckets: dict[tuple[str, int | str], list[ExtractedCandidate]] = {}
    for c in cands:
        ecr = c.ecr_number or (c.document.folder_ecr_hint if c.document else "") or (c.project.ecr_number if c.project else "") or "UNASSIGNED"
        key_id: int | str = c.similarity_group_id if c.similarity_group_id else f"cat:{c.error_code or c.error_category_name}:{c.id}"
        buckets.setdefault((ecr, key_id), []).append(c)

    rows: list[dict] = []
    for (ecr, _), members in buckets.items():
        first = members[0]
        doc = first.document
        proj = first.project
        dwgs = {m.drawing_number for m in members if m.drawing_number and m.drawing_number != "Not Visible"}
        rows.append(
            {
                "ecr_number": ecr,
                "repetitive_error": first.error_category_name or first.original_comment,
                "sample_comment": first.original_comment,
                "number_of_drawings": len(dwgs) if dwgs else len({m.document_id for m in members}),
                "number_of_repetitive_error": len(members),
                "ucc_i_lead": (doc.designer_override if doc and doc.designer_override else (proj.ucc_i_designer if proj else "")),
                "ucc_i_checker": (doc.checker_override if doc and doc.checker_override else (proj.ucc_i_checker if proj else "")),
                "error_code": first.error_code,
                "category_of_error": f"{first.error_code}. {first.error_category_name}" if first.error_code else first.error_category_name,
                "group_id": first.similarity_group_id,
                "user_confirmed": bool(first.similarity_group_id and db.query(SimilarityGroup.user_confirmed).filter(SimilarityGroup.id == first.similarity_group_id).scalar()),
            }
        )
    return rows


def compute_tracker_counts_for_candidate(db: Session, candidate: ExtractedCandidate):
    if candidate.approval_status not in APPROVED_STATES:
        return None, None

    proj_cands = (
        db.query(ExtractedCandidate)
        .filter(
            ExtractedCandidate.project_id == candidate.project_id,
            ExtractedCandidate.approval_status.in_(APPROVED_STATES),
        )
        .all()
    )
    proj_pages = (
        db.query(DrawingPage)
        .join(Document, DrawingPage.document_id == Document.id)
        .filter(Document.project_id == candidate.project_id)
        .all()
    )
    known_dwgs = {
        dn
        for dn in (
            [c.drawing_number for c in proj_cands]
            + [p.drawing_number for p in proj_pages]
        )
        if dn and dn != "Not Visible"
    }
    num_drawings = len(known_dwgs) if known_dwgs else None

    if candidate.similarity_group_id:
        rep_count = (
            db.query(ExtractedCandidate)
            .filter(
                ExtractedCandidate.similarity_group_id == candidate.similarity_group_id,
                ExtractedCandidate.approval_status.in_(APPROVED_STATES),
                ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
            )
            .count()
        )
    else:
        rep_count = 1

    return num_drawings, rep_count


def build_tracker_count_lookup(
    db: Session,
    candidates: list[ExtractedCandidate],
    document_id: int | None = None,
) -> dict[int, tuple[int | None, int | None]]:
    """Precompute (number_of_drawings, number_of_repetitive_error) per candidate ID."""
    if not candidates:
        return {}

    project_ids = {c.project_id for c in candidates if c.project_id is not None}
    group_ids = {c.similarity_group_id for c in candidates if c.similarity_group_id is not None}

    dwg_counts_by_scope: dict[int, int | None] = {}
    if document_id is not None:
        doc_cands = (
            db.query(ExtractedCandidate.drawing_number)
            .filter(
                ExtractedCandidate.document_id == document_id,
                ExtractedCandidate.approval_status.in_(APPROVED_STATES),
            )
            .all()
        )
        doc_pages = (
            db.query(DrawingPage.drawing_number)
            .filter(DrawingPage.document_id == document_id)
            .all()
        )
        known = {
            row[0]
            for row in (doc_cands + doc_pages)
            if row[0] and row[0] != "Not Visible"
        }
        doc_dwg_count = len(known) if known else None
        for pid in project_ids:
            dwg_counts_by_scope[pid] = doc_dwg_count
    else:
        for pid in project_ids:
            proj_cands = (
                db.query(ExtractedCandidate.drawing_number)
                .filter(
                    ExtractedCandidate.project_id == pid,
                    ExtractedCandidate.approval_status.in_(APPROVED_STATES),
                )
                .all()
            )
            proj_pages = (
                db.query(DrawingPage.drawing_number)
                .join(Document, DrawingPage.document_id == Document.id)
                .filter(Document.project_id == pid)
                .all()
            )
            known = {
                row[0]
                for row in (proj_cands + proj_pages)
                if row[0] and row[0] != "Not Visible"
            }
            dwg_counts_by_scope[pid] = len(known) if known else None

    rep_counts_by_group: dict[int, int] = {}
    if group_ids:
        grouped = (
            db.query(ExtractedCandidate.similarity_group_id)
            .filter(
                ExtractedCandidate.similarity_group_id.in_(group_ids),
                ExtractedCandidate.approval_status.in_(APPROVED_STATES),
                ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
            )
            .all()
        )
        for (gid,) in grouped:
            rep_counts_by_group[gid] = rep_counts_by_group.get(gid, 0) + 1

    lookup: dict[int, tuple[int | None, int | None]] = {}
    for cand in candidates:
        if cand.approval_status not in APPROVED_STATES:
            lookup[cand.id] = (None, None)
        else:
            num_dwgs = dwg_counts_by_scope.get(cand.project_id)
            rep_cnt = rep_counts_by_group.get(cand.similarity_group_id, 1) if cand.similarity_group_id else 1
            lookup[cand.id] = (num_dwgs, rep_cnt)
    return lookup
