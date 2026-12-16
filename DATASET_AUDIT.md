# UCC Engineering Drawing Dataset Audit (`DATASET_AUDIT.md`)

**Inspected Directory:** `./UCC_DATASET/` (extracted from `UCC DATASET .zip`)  
**Total Entries:** 82 files across 7 engineering discipline folders (80 PDFs, 1 JPG, 1 `Thumbs.db` system file)  
**Total Pages:** 1,315 pages  
**Total Digital PDF Annotations (raw PyMuPDF count, including CAD `AutoCAD SHX Text`, stamps, shapes, and highlights):** 10,367 annotations

---

## 1. Discipline-Wise Summary

| Discipline Folder | Files | Total Pages | PDF / Image Formats | Raw Digital Annots | Vector / Hybrid / Scanned Mix | Key Processing Challenges Observed |
|---|---:|---:|---|---:|---|---|
| **Electrical Engineering** | 11 | 323 | 11 PDF | 7,604 | Vector PDF, Hybrid, Scanned PDF | Large multi-page combine packages (`E-54880-13-XXX.pdf`: 120 pages / 58.5 MB, `Z-54880-13-XXX.pdf`: 98 pages / 67.7 MB); 30-page pure scanned packet (`Xerox Scan_10092025083530.pdf`); CAD `ESTCODE` / grid letters stored as `FreeText` annotations (`55141-32_combined RJY.pdf`). |
| **GPD** | 8 | 10 | 8 PDF | 543 | Vector PDF | Dense ANSI C/D/E & Tabloid mechanical drawings with mixed `FreeText`, `Ink`, `Line`, `Circle`, `Polygon`, and `Highlight` annotations; some short tokens (`typ`, `16`) require surrounding arrow/target context. |
| **Pipe Support Engineering** | 16 | 17 | 16 PDF | 70 | Vector PDF, Hybrid | Standardized `ASD-*` and `SD-*` pipe support drawings; `FreeText` QA comments alongside `Stamp` annotations; `SD-55767-03-445_A_.pdf` has a non-fatal PDF xref warning (`cannot find object in xref (62 0 R)`). |
| **Piping Engineering** | 11 | 11 | 11 PDF | 560 | Vector PDF, Scanned PDF | A0 and A1 piping plans; `C-55752-09-011/012/013_A_.pdf` are scanned/image-based A1 sheets (~10 MB each) with `FreeText` and `Ink` overlays; `C-54718-*` contain rich `FreeText` + `Polygon` clouds with reviewer initials (`-MWR`, `-BEK`, `-JDM`). |
| **Plakon** | 6 | 9 | 6 PDF | 584 | Scanned PDF, Hybrid | Bilingual English/French drawings (`U_EPK_232_*`); `*_Commented.pdf` files are scanned image-only PDFs (0 extractable text, 0 digital annotations) requiring multimodal vision; `018020160_V01.pdf` has 584 `Highlight` annotations on ordinary drawing titles/labels (high false-positive risk if highlights are treated blindly). |
| **Structural & Physical Design** | 5 | 905 | 3 PDF, 1 JPG, 1 `Thumbs.db` | 214 | Vector PDF, Hybrid, Raster JPG | Includes a 902-page, 106.8 MB mixed-size structural calculation & drawing report (`SC-55767-03-001_MJP_TK.pdf`, mixing A4/Letter portrait & ANSI E/Tabloid landscape pages); `D-55905-01-001_A_.jpg` (3886x2685 px raster drawing); `G-55905-01-002_Pre_.pdf` contains `AutoCAD SHX Text` `Square` annotations that must be filtered as CAD text, not reviewer markups. |
| **System Engineering** | 25 | 40 | 25 PDF | 792 | Hybrid (Vector + Raster) | P&ID / system A0 drawings (`M-70086-01-*`); nearly every sheet contains a `FreeText` review checklist block (`Review done by Yes/No ...`) and `YES`/`Yes` status tokens that must be classified as review status rather than errors, alongside real reviewer comments (`Check the cross referencing...`). |

---

## 2. Representative Document Inspection Findings

1. **`Electrical Engineering/54719-24_COMBINE_Comments.pdf`** (16 pages, ANSI E `3024x2160 pt`, Hybrid): Contains 300 digital annotations (`FreeText`, `Polygon`, `Square`) by reviewer `TimDeP` (e.g., `"Call this PLC Panel?"`, `"Show interior pushbutton. Change to the 60mm diameter nameplate"`).
2. **`Electrical Engineering/Xerox Scan_10092025083530.pdf`** (30 pages, Tabloid Portrait `792x1224 pt`, Scanned): `0` extractable text characters, `0` digital annotations, colored markups detected — requires high-resolution page rendering and Gemini multimodal extraction.
3. **`GPD/2-192805_A_ 2.pdf`** (1 page, ANSI C `1440x1080 pt`, Vector): 33 digital annotations (`FreeText`, `Ink`, `Line`, `Square`) by `shyrak` (`"use standard scale"`, `"why precission difference?"`).
4. **`Pipe Support Engineering/ASD-55333-08-151_0_.pdf`** (1 page, ANSI E `3024x2160 pt`, Vector): Multi-reviewer comments (`BreKol`, `ADIBAR`) plus `Stamp` and `Polygon` clouds (`"WHAT IS THE PURPOSE OF FIELD WELDING THIS?"`, `"WHERE IS SECTION C-C?"`).
5. **`Pipe Support Engineering/SD-55767-03-445_A_.pdf`** (1 page, Tabloid `1224x792 pt`, Vector): Triggers MuPDF stderr warning `cannot find object in xref (62 0 R)` — must be opened with non-fatal error logging and fallback rendering.
6. **`Piping Engineering/C-54718-31-007_A_.pdf`** (1 page, A0 `3312x1976 pt`, Vector): 155 annotations (`FreeText`, `Highlight`, `Ink`, `Line`, `Polygon`) including reviewer `Matt Rapp` (`"GENERAL COMMENT: PIPE SUPPORT TAG LOWER BOX SHOULD SHOW \"NF\""`, `"SPELLING"`).
7. **`Piping Engineering/C-55752-09-011_A_.pdf`** (1 page, A1 `2600x1728 pt`, Scanned): Raster image PDF with 20 `FreeText` + `Ink` annotations (`JonHom`).
8. **`Plakon/U_EPK_232_EXE_EQ_3_A00_018020150_V01_Commented.pdf`** (1 page, A2 Portrait `1188x1735 pt`, Scanned): Scanned drawing with flattened/handwritten markups and 0 digital annotations.
9. **`Plakon/U_EPK_232_EXE_EQ_3_A00_018020160_V01.pdf`** (1 page, A0 `3370x2384 pt`, Hybrid): 584 `Highlight` annotations (`MegMaha`) over original title/header text (`1ST PASS - LEFT SIDE WALL - OUTLET HEADER`) — classic false-positive test case.
10. **`Structural & Physical Design/G-55905-01-002_Pre_.pdf`** (1 page, ANSI E `3024x2160 pt`, Hybrid): Mixes genuine `visbho` review comments with `AutoCAD SHX Text` `Square` annotations.
11. **`Structural & Physical Design/SC-55767-03-001_MJP_TK.pdf`** (902 pages, 106.84 MB, mixed A4/Letter/Tabloid/ANSI E, Portrait + Landscape): Requires page-range selection, page-wise processing, and memory-safe streaming.
12. **`System Engineering/M-70086-01-036_B_.pdf`** (2 pages, A0 `3370x2384 pt`, Hybrid): Contains review status table (`SAMKUL`: `Review done by Yes/No...`) alongside actionable `Samit Mehta` comments (`"Show screen like this. Shift this arrow near to screen"`).

---

## 3. Derived Processing Requirements

- **Non-drawing file exclusion:** Ignore `Thumbs.db` and unsupported OS artifacts during folder/batch ingestion.
- **Resilient PDF parsing:** Tolerate non-fatal xref warnings (`SD-55767-03-445_A_.pdf`).
- **Digital annotation filtering (False-positive defense):** Exclude `AutoCAD SHX Text` author entries, repeated CAD boilerplate tokens (`ESTCODE`, single grid letters), review status check-boxes (`YES`/`Yes`/`Review done by Yes/No`), and plain `Highlight` annotations that lack accompanying review instruction text.
- **Large & mixed-page document handling:** Never send a full multi-hundred-page PDF in one Gemini request. Support page-range selection, adaptive DPI rendering based on page size (e.g., higher effective DPI or tiled crops for A0/ANSI E drawings), and pause/resume/retry per page.
- **Coordinate preservation:** Store normalized PDF/image bounding boxes `[x1, y1, x2, y2]` (`0.0–1.0`) alongside pixel/page dimensions so overlays stay aligned across A4–A0, portrait/landscape, rotation, and PDF.js zoom levels.

---

## 4. Complete File Inventory (82 Entries)

| Folder | File Name | Type | Size (MB) | Pages | Page Dimensions | Orientation | Classification | Digital Annots | Extractable Text Chars (Sampled) | Colored Markup Hint | Status |
|---|---|---|---:|---:|---|---|---|---:|---:|---|---|
| Electrical Engineering | `5-3552-12_COMBINE.pdf` | PDF | 2.36 | 7 | ANSI E (1067x762mm) | Landscape | Vector PDF | 671 (FreeText, Highlight, Line, Polygon, Square) | 15018 | Yes | OK |
| Electrical Engineering | `54719-24_COMBINE_Comments.pdf` | PDF | 7.23 | 16 | ANSI E (1067x762mm) | Landscape | Hybrid (Vector + Raster) | 300 (FreeText, Polygon, Square) | 15883 | No | OK |
| Electrical Engineering | `55141-32_combined RJY.pdf` | PDF | 5.49 | 12 | ANSI E (1067x762mm) | Landscape | Vector PDF | 1647 (FreeText, Line, Square) | 19562 | Yes | OK |
| Electrical Engineering | `55905-01_Combine_TJD Comments.pdf` | PDF | 3.90 | 9 | ANSI E (1067x762mm) | Landscape | Hybrid (Vector + Raster) | 34 (FreeText, Highlight, Ink, Square) | 13416 | Yes | OK |
| Electrical Engineering | `E-54880-13-XXX.pdf` | PDF | 58.52 | 120 | ANSI E (1067x762mm) | Landscape | Vector PDF | 532 (FreeText, Highlight, Ink, Line, PolyLine, Polygon, Square, Stamp, StrikeOut) | 13472 | No | OK |
| Electrical Engineering | `E-55141-32-002_A_RJY redlines.pdf` | PDF | 1.10 | 3 | ANSI E (1067x762mm) | Landscape | Hybrid (Vector + Raster) | 2 (FreeText, Square) | 11238 | Yes | OK |
| Electrical Engineering | `S-190-1 RJY.pdf` | PDF | 0.18 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 448 (FreeText, Line, Square) | 766 | Yes | OK |
| Electrical Engineering | `SPLITTER CONTROL PANEL KILNS 1-2 RJY.pdf` | PDF | 6.67 | 13 | ANSI E (1067x762mm) | Landscape | Vector PDF | 51 (FreeText, Ink, Line, Polygon, Square) | 15759 | No | OK |
| Electrical Engineering | `Xerox Scan_10092025083530.pdf` | PDF | 10.44 | 30 | Tabloid/B (279x432mm) | Portrait | Scanned / Image-based PDF | 0 | 0 | Yes | OK |
| Electrical Engineering | `Z-54254-48-COMBINE.pdf` | PDF | 5.75 | 14 | ANSI E (1067x762mm) | Landscape | Vector PDF | 59 (FreeText, Line, Polygon, Square) | 15286 | No | OK |
| Electrical Engineering | `Z-54880-13-XXX.pdf` | PDF | 67.74 | 98 | ANSI E (1067x762mm) | Landscape | Vector PDF | 3860 (Circle, FreeText, Ink, Line, Polygon, Square, Text) | 18327 | Yes | OK |
| GPD | `1-70086-01-192817-10_A_.pdf` | PDF | 0.04 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 2 (FreeText, Line) | 1650 | Yes | OK |
| GPD | `2-192805_A_ 2.pdf` | PDF | 0.08 | 1 | ANSI C (508x381mm) | Landscape | Vector PDF | 33 (FreeText, Ink, Line, Square) | 1891 | Yes | OK |
| GPD | `2-70086-01-192805_A_ 1.pdf` | PDF | 0.07 | 1 | ANSI C (508x381mm) | Landscape | Vector PDF | 29 (FreeText, Ink, Line, Square) | 2777 | Yes | OK |
| GPD | `3-381031_A_.pdf` | PDF | 0.15 | 1 | ANSI D (762x508mm) | Landscape | Vector PDF | 25 (FreeText, Ink, Line, Square) | 123 | Yes | OK |
| GPD | `3-55400-493057_A_.pdf` | PDF | 0.13 | 1 | ANSI D (762x508mm) | Landscape | Vector PDF | 70 (Circle, FreeText, Highlight, Ink, Line) | 2049 | Yes | OK |
| GPD | `3-70086-01-00325-8_A_ 1.pdf` | PDF | 0.65 | 2 | ANSI D (762x508mm) | Landscape | Vector PDF | 32 (FreeText, Ink, Line) | 7074 | Yes | OK |
| GPD | `4-55400-4920-211_A_.pdf` | PDF | 0.25 | 1 | A1 (914x610mm) | Landscape | Vector PDF | 56 (FreeText, Ink, Line, Square) | 211 | Yes | OK |
| GPD | `5-192788_A_ 2.pdf` | PDF | 0.63 | 2 | ANSI E (1067x762mm) | Landscape | Vector PDF | 296 (Circle, FreeText, Highlight, Ink, Line, Polygon, Square) | 8364 | Yes | OK |
| Pipe Support Engineering | `ASD-55333-08-141_0_.pdf` | PDF | 0.64 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 4 (FreeText, Polygon, Stamp) | 4413 | Yes | OK |
| Pipe Support Engineering | `ASD-55333-08-142_0_.pdf` | PDF | 0.68 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 3 (FreeText, Polygon, Stamp) | 5656 | Yes | OK |
| Pipe Support Engineering | `ASD-55333-08-151_0_.pdf` | PDF | 0.64 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 5 (FreeText, Polygon, Stamp) | 4152 | Yes | OK |
| Pipe Support Engineering | `ASD-55333-08-161_0_.pdf` | PDF | 0.64 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 4 (FreeText, Polygon, Stamp) | 4444 | Yes | OK |
| Pipe Support Engineering | `ASD-55333-08-171_0_.pdf` | PDF | 0.62 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 7 (FreeText, Line, Polygon, Stamp) | 3470 | Yes | OK |
| Pipe Support Engineering | `CL-55027-14-006_C_.pdf` | PDF | 0.21 | 2 | Letter (216x279mm) | Portrait | Hybrid (Vector + Raster) | 7 (FreeText, Line, Stamp) | 4354 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-075_0_.pdf` | PDF | 0.41 | 1 | Tabloid/B (432x279mm) | Landscape | Hybrid (Vector + Raster) | 2 (FreeText, Stamp) | 2556 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-171_A_.pdf` | PDF | 0.38 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 2 (Line, Stamp) | 2363 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-180_A_.pdf` | PDF | 0.38 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 2 (FreeText, Stamp) | 2517 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-318_A_.pdf` | PDF | 0.35 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 5 (FreeText, Line, Stamp) | 2299 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-319_A_.pdf` | PDF | 0.38 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 3 (FreeText, Line, Stamp) | 2106 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-440_A_.pdf` | PDF | 0.40 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 3 (FreeText, Polygon, Stamp) | 2859 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-441_A_.pdf` | PDF | 0.40 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 3 (FreeText, Polygon, Stamp) | 2837 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-443_A_.pdf` | PDF | 0.40 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 2 (FreeText, Stamp) | 2781 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-445_A_.pdf` | PDF | 0.36 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 15 (Line, Stamp) | 2580 | Yes | OK |
| Pipe Support Engineering | `SD-55767-03-447_A_.pdf` | PDF | 0.35 | 1 | Tabloid/B (432x279mm) | Landscape | Vector PDF | 3 (Line, Stamp) | 2566 | Yes | OK |
| Piping Engineering | `C-54718-31-007_A_.pdf` | PDF | 0.68 | 1 | A0 (1168x697mm) | Landscape | Vector PDF | 155 (FreeText, Highlight, Ink, Line, Polygon) | 10122 | Yes | OK |
| Piping Engineering | `C-54718-31-009_A_.pdf` | PDF | 0.50 | 1 | A0 (1168x697mm) | Landscape | Vector PDF | 86 (FreeText, Highlight, Ink, Line, Polygon, Square) | 5763 | Yes | OK |
| Piping Engineering | `C-54718-31-010_A_.pdf` | PDF | 0.84 | 1 | A0 (1168x697mm) | Landscape | Vector PDF | 79 (FreeText, Highlight, Ink, Line, Polygon, Square) | 5237 | Yes | OK |
| Piping Engineering | `C-54718-31-011_A_.pdf` | PDF | 0.32 | 1 | A0 (1168x697mm) | Landscape | Vector PDF | 47 (FreeText, Highlight, Ink, Line, Polygon) | 4904 | Yes | OK |
| Piping Engineering | `C-55752-09-011_A_.pdf` | PDF | 10.46 | 1 | A1 (917x610mm) | Landscape | Scanned / Image-based PDF | 20 (FreeText, Ink) | 58 | No | OK |
| Piping Engineering | `C-55752-09-012_A_.pdf` | PDF | 9.53 | 1 | A1 (918x610mm) | Landscape | Scanned / Image-based PDF | 10 (FreeText, Ink) | 115 | No | OK |
| Piping Engineering | `C-55752-09-013_A_.pdf` | PDF | 9.37 | 1 | A1 (919x610mm) | Landscape | Scanned / Image-based PDF | 3 (FreeText) | 60 | No | OK |
| Piping Engineering | `C-55767-03-010_A_.pdf` | PDF | 0.78 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 40 (FreeText, Highlight, Ink, Line, Polygon, Stamp) | 6653 | Yes | OK |
| Piping Engineering | `C-55767-03-012_A_.pdf` | PDF | 0.65 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 52 (FreeText, Highlight, Ink, Line, Polygon) | 5975 | Yes | OK |
| Piping Engineering | `C-55767-03-013_A_.pdf` | PDF | 0.69 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 22 (FreeText, Ink, Polygon) | 4129 | Yes | OK |
| Piping Engineering | `C-55767-03-014_A_.pdf` | PDF | 0.72 | 1 | ANSI E (1067x762mm) | Landscape | Vector PDF | 46 (FreeText, Highlight, Ink, Line, Polygon) | 5787 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020150_V01_Commented.pdf` | PDF | 17.12 | 1 | A2 (419x612mm) | Portrait | Scanned / Image-based PDF | 0 | 0 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020151_V01_Commented.PDF` | PDF | 0.54 | 2 | A4 (297x210mm) | Landscape | Scanned / Image-based PDF | 0 | 0 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020152_V01_Commented.PDF` | PDF | 0.32 | 1 | A4 (297x210mm) | Landscape | Scanned / Image-based PDF | 0 | 0 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020160_V01.pdf` | PDF | 1.66 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 584 (FreeText, Highlight, Ink, Line, Polygon) | 13984 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020161.pdf` | PDF | 0.24 | 3 | Letter (279x216mm) | Landscape | Hybrid (Vector + Raster) | 0 | 4673 | Yes | OK |
| Plakon | `U_EPK_232_EXE_EQ_3_A00_018020162.pdf` | PDF | 0.23 | 1 | Letter (279x216mm) | Landscape | Hybrid (Vector + Raster) | 0 | 2241 | Yes | OK |
| Structural & Physical Design | `D-55905-01-001_A_.jpg` | JPG | 2.23 | 1 | 3886x2685px | Landscape | Raster Image | 0 | 0 | Yes | OK |
| Structural & Physical Design | `D-55905-01-004_Pre_.pdf` | PDF | 0.39 | 1 | A1 (914x610mm) | Landscape | Vector PDF | 46 (FreeText, Highlight, Ink, Line, Polygon) | 3056 | Yes | OK |
| Structural & Physical Design | `G-55905-01-002_Pre_.pdf` | PDF | 0.93 | 1 | ANSI E (1067x762mm) | Landscape | Hybrid (Vector + Raster) | 128 (Circle, FreeText, Highlight, Ink, Line, Polygon, Square) | 4409 | Yes | OK |
| Structural & Physical Design | `SC-55767-03-001_MJP_TK.pdf` | PDF | 106.84 | 902 | A4 (210x297mm), A4 (333x215mm), ANSI E (1067x762mm), ANSI E (1069x762mm), ANSI E (1070x762mm), ANSI E (1071x762mm), Letter (216x279mm), Tabloid/B (432x279mm) | Landscape, Portrait | Hybrid (Vector + Raster) | 40 (FreeText, Line, Polygon) | 2765 | Yes | OK |
| Structural & Physical Design | `Thumbs.db` | DB | 0.01 | 0 | - | - | unknown | 0 | 0 | No | Non-drawing system file (Thumbs.db) |
| System Engineering | `M-70086-01-004_B_.pdf` | PDF | 1.58 | 3 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 47 (FreeText, Line, PolyLine, Polygon, Square) | 28206 | No | OK |
| System Engineering | `M-70086-01-005_B_.pdf` | PDF | 1.82 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 87 (FreeText, Line, Polygon, Square) | 21559 | Yes | OK |
| System Engineering | `M-70086-01-007_B_.pdf` | PDF | 1.48 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 29 (FreeText, Line, Polygon, Square) | 21753 | Yes | OK |
| System Engineering | `M-70086-01-009_B_.pdf` | PDF | 1.37 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 10 (FreeText, Line, Square) | 11330 | Yes | OK |
| System Engineering | `M-70086-01-011_B_.pdf` | PDF | 1.12 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 26 (FreeText, Line, Polygon) | 8594 | Yes | OK |
| System Engineering | `M-70086-01-013_B_.pdf` | PDF | 1.90 | 3 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 22 (FreeText, Line, Polygon, Square) | 20981 | Yes | OK |
| System Engineering | `M-70086-01-015_B_.pdf` | PDF | 1.53 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 61 (Circle, FreeText, Line, PolyLine, Polygon) | 13558 | Yes | OK |
| System Engineering | `M-70086-01-017_B_.pdf` | PDF | 1.25 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 36 (Circle, FreeText, Line, PolyLine, Polygon) | 8373 | Yes | OK |
| System Engineering | `M-70086-01-019_B_.pdf` | PDF | 1.42 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 66 (Circle, FreeText, Line, PolyLine, Polygon, Square) | 9380 | Yes | OK |
| System Engineering | `M-70086-01-021_B_.pdf` | PDF | 1.01 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 27 (FreeText, Line, PolyLine, Polygon, Square) | 6600 | Yes | OK |
| System Engineering | `M-70086-01-023_B_.pdf` | PDF | 1.31 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 50 (FreeText, Line, Polygon, Square) | 7555 | Yes | OK |
| System Engineering | `M-70086-01-025_B_.pdf` | PDF | 0.99 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 20 (FreeText, PolyLine, Polygon) | 6610 | Yes | OK |
| System Engineering | `M-70086-01-027_B_.pdf` | PDF | 1.64 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 33 (FreeText, Line, Polygon) | 11693 | Yes | OK |
| System Engineering | `M-70086-01-029_B_.pdf` | PDF | 2.09 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 40 (FreeText, Line, PolyLine, Polygon, Square) | 18756 | Yes | OK |
| System Engineering | `M-70086-01-030_A_.pdf` | PDF | 1.18 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 35 (FreeText, Line, PolyLine, Polygon, Square) | 4891 | Yes | OK |
| System Engineering | `M-70086-01-031_A_.pdf` | PDF | 1.04 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 24 (FreeText, Polygon, Square) | 5362 | Yes | OK |
| System Engineering | `M-70086-01-032_B_.pdf` | PDF | 1.02 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 21 (FreeText, Line, Polygon) | 5496 | Yes | OK |
| System Engineering | `M-70086-01-033_B_.pdf` | PDF | 1.46 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 61 (FreeText, Line, PolyLine, Polygon, Square) | 6448 | Yes | OK |
| System Engineering | `M-70086-01-034_B_.pdf` | PDF | 1.05 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 22 (FreeText, Line, Polygon, Square) | 5551 | Yes | OK |
| System Engineering | `M-70086-01-036_B_.pdf` | PDF | 1.48 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 52 (FreeText, Line, PolyLine, Polygon) | 8020 | Yes | OK |
| System Engineering | `M-70086-01-037_B_.pdf` | PDF | 1.04 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 1 (FreeText) | 21126 | Yes | OK |
| System Engineering | `M-70086-01-038_B_.pdf` | PDF | 0.98 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 6 (FreeText, Line, Polygon) | 8559 | Yes | OK |
| System Engineering | `M-70086-01-039_B_.pdf` | PDF | 0.96 | 1 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 5 (FreeText) | 7119 | Yes | OK |
| System Engineering | `M-70086-01-040_B_.pdf` | PDF | 2.27 | 4 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 3 (FreeText) | 30150 | Yes | OK |
| System Engineering | `M-70086-01-041_B_.pdf` | PDF | 1.31 | 2 | A0 (1189x841mm) | Landscape | Hybrid (Vector + Raster) | 8 (Circle, FreeText, Line) | 11918 | Yes | OK |
