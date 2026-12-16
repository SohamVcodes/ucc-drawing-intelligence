"""
Pydantic data models for structured Gemini output and the Drawing Error Tracker.

These schemas guarantee that every extracted reviewer comment conforms to the
required fields:
    - Error ID
    - Drawing number
    - Page number
    - Original comment
    - Error category
    - Interpretation
    - Review required
"""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, field_validator


class ExtractedCommentItem(BaseModel):
    """Single reviewer comment returned by Gemini structured output."""

    drawing_number: str = Field(
        description=(
            "Drawing number read strictly from the drawing title block on this page. "
            "Use 'Not Visible' if missing or illegible. Never invent or guess."
        )
    )
    page_number: int = Field(
        ge=1,
        description="1-based page number of the drawing where this comment appears.",
    )
    original_comment: str = Field(
        description=(
            "Exact verbatim reviewer comment text wherever readable. "
            "If partially or wholly illegible, write '[UNREADABLE]' or preserve only "
            "clearly readable words and mark unreadable portions as '[UNREADABLE]'. "
            "Never fabricate missing text."
        )
    )
    error_category: str = Field(
        description="Best matching category from the user-configured error categories list."
    )
    interpretation: str = Field(
        description=(
            "Clear engineering action or explanation of what the reviewer is requesting. "
            "If the comment is unreadable, explicitly state that manual inspection is required."
        )
    )
    review_required: bool = Field(
        description=(
            "True if the comment is handwritten/ambiguous/partially unreadable, "
            "if drawing number is missing, or if confidence is low."
        )
    )
    is_digital_annotation: bool = Field(
        default=False,
        description=(
            "True if this item corresponds to one of the pre-extracted PyMuPDF digital "
            "annotations; False if detected visually as a handwritten or flattened markup."
        ),
    )

    @field_validator("drawing_number", "original_comment", "error_category", "interpretation")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        """Clean surrounding whitespace while preserving core content."""
        cleaned = value.strip()
        return cleaned if cleaned else "Not Specified"


class GeminiExtractionResponse(BaseModel):
    """Top-level structured JSON payload returned by Gemini for a drawing file."""

    drawing_number_detected: str = Field(
        description=(
            "Primary drawing number found in the title block, or 'Not Visible' if "
            "absent or unreadable. Never fabricate."
        )
    )
    comments: list[ExtractedCommentItem] = Field(
        default_factory=list,
        description="List of all distinct reviewer comments extracted from the drawing.",
    )


class DrawingCommentRecord(BaseModel):
    """
    Application record stored in session state, displayed in the review table,
    exported to structured JSON, and written to the Excel Error Tracker.
    """

    error_id: str = Field(..., description="Unique error identifier (e.g., ERR-001).")
    drawing_number: str = Field(..., description="Drawing number or 'Not Visible'.")
    page_number: int = Field(..., ge=1, description="1-based page number.")
    original_comment: str = Field(..., description="Exact verbatim reviewer comment.")
    error_category: str = Field(..., description="Assigned error category.")
    interpretation: str = Field(..., description="Engineering interpretation / action item.")
    review_required: bool = Field(..., description="Whether human verification is needed.")
    source: str = Field(
        default="Gemini Multimodal (Handwritten/Flattened)",
        description="Origin of extraction (PyMuPDF Digital Annotation vs Gemini Multimodal).",
    )
    approval_status: Literal["Pending Review", "Approved"] = Field(
        default="Pending Review",
        description="Human verification workflow status.",
    )
    file_name: str = Field(default="", description="Uploaded source filename.")

    def to_required_json(self) -> dict:
        """
        Return the exact required structured JSON fields requested by the specification.
        """
        return {
            "Error ID": self.error_id,
            "Drawing number": self.drawing_number,
            "Page number": self.page_number,
            "Original comment": self.original_comment,
            "Error category": self.error_category,
            "Interpretation": self.interpretation,
            "Review required": self.review_required,
        }

    def to_tracker_row(self) -> dict:
        """Return a flat dictionary for Streamlit editor tables and Excel export."""
        return {
            "Error ID": self.error_id,
            "Drawing Number": self.drawing_number,
            "Page Number": self.page_number,
            "Original Comment": self.original_comment,
            "Error Category": self.error_category,
            "Interpretation": self.interpretation,
            "Review Required": self.review_required,
            "Source": self.source,
            "Approval Status": self.approval_status,
            "File Name": self.file_name,
        }
