"""
PDF and image processing utilities built with PyMuPDF (fitz) and Pillow.

Responsibilities:
1. Validate uploaded PDF, PNG, and JPG/JPEG engineering drawings.
2. Extract existing digital PDF annotations (sticky notes, FreeText, callouts, etc.)
   using PyMuPDF before sending pages to Gemini for handwritten/flattened markups.
3. Render PDF pages to PNG images for dashboard preview and large-PDF fallback.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import fitz  # PyMuPDF
from PIL import Image, UnidentifiedImageError

from config import SUPPORTED_EXTENSIONS


class UnsupportedFileError(Exception):
    """Raised when an uploaded file has an unsupported extension or invalid format."""


class FileProcessingError(Exception):
    """Raised when a valid extension file is empty, encrypted, or corrupted."""


@dataclass(frozen=True)
class DigitalAnnotation:
    """Represents a digital PDF annotation extracted deterministically via PyMuPDF."""

    page_number: int
    annot_type: str
    author: str
    content: str


def validate_uploaded_file(file_name: str, file_bytes: bytes) -> tuple[str, str]:
    """
    Validate file extension, non-empty content, and structural readability.

    Returns:
        (extension_lowercase, mime_type)

    Raises:
        UnsupportedFileError: If the extension is not PDF, PNG, JPG, or JPEG.
        FileProcessingError: If the file is empty, password-protected, or corrupted.
    """
    if not file_name:
        raise UnsupportedFileError("Uploaded file is missing a filename.")

    ext = Path(file_name).suffix.lower().lstrip(".")
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(e.upper() for e in SUPPORTED_EXTENSIONS))
        raise UnsupportedFileError(
            f"Unsupported file type '.{ext or 'unknown'}'. Allowed formats: {allowed}."
        )

    if not file_bytes:
        raise FileProcessingError(f"The file '{file_name}' is empty (0 bytes).")

    mime_type = SUPPORTED_EXTENSIONS[ext]

    if ext == "pdf":
        try:
            with fitz.open(stream=file_bytes, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise FileProcessingError(
                        f"The PDF '{file_name}' is password-protected. Please unlock it first."
                    )
                if doc.page_count == 0:
                    raise FileProcessingError(f"The PDF '{file_name}' contains 0 pages.")
        except FileProcessingError:
            raise
        except Exception as exc:
            raise FileProcessingError(
                f"Could not read PDF '{file_name}'. It may be corrupted ({exc})."
            ) from exc
    else:
        try:
            with Image.open(BytesIO(file_bytes)) as img:
                img.verify()
        except (UnidentifiedImageError, Exception) as exc:
            raise FileProcessingError(
                f"Could not read image '{file_name}'. It may be corrupted or mislabeled ({exc})."
            ) from exc

    return ext, mime_type


def get_pdf_page_count(pdf_bytes: bytes) -> int:
    """Return the number of pages in a PDF byte buffer."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return doc.page_count


def extract_digital_pdf_annotations(pdf_bytes: bytes) -> list[DigitalAnnotation]:
    """
    Extract existing digital annotations from a PDF using PyMuPDF.

    Captures Text (sticky notes), FreeText (callouts/text boxes), Stamp, Caret,
    Highlight/Underline comments, etc., while deduplicating linked Popup entries.
    """
    annotations: list[DigitalAnnotation] = []
    seen_keys: set[tuple[int, str]] = set()

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page_index, page in enumerate(doc, start=1):
            page_annots = page.annots()
            if not page_annots:
                continue

            for annot in page_annots:
                annot_type = annot.type[1] if annot.type and len(annot.type) > 1 else "Annotation"
                info = annot.info or {}
                content = (info.get("content") or "").strip()
                author = (info.get("title") or "").strip()

                # Skip empty markups (e.g., pure geometric boxes with no text content)
                if not content:
                    continue

                # Avoid duplicating the same comment from a paired Popup object
                dedupe_key = (page_index, content)
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)

                annotations.append(
                    DigitalAnnotation(
                        page_number=page_index,
                        annot_type=annot_type,
                        author=author or "Reviewer",
                        content=content,
                    )
                )

    return annotations


def render_drawing_previews(
    file_bytes: bytes,
    file_ext: str,
    dpi: int = 160,
    max_pages: int = 15,
) -> list[tuple[int, bytes]]:
    """
    Return a list of (page_number, png_bytes) pairs for displaying drawings in Streamlit
    or passing page images to Gemini when a PDF exceeds direct upload size limits.
    """
    ext = file_ext.lower().lstrip(".")
    if ext != "pdf":
        return [(1, file_bytes)]

    rendered_pages: list[tuple[int, bytes]] = []
    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        total_pages = min(doc.page_count, max_pages)
        for idx in range(total_pages):
            page = doc.load_page(idx)
            pixmap = page.get_pixmap(dpi=dpi, alpha=False)
            rendered_pages.append((idx + 1, pixmap.tobytes("png")))

    return rendered_pages
