# Excel Template Audit (`EXCEL_TEMPLATE_AUDIT.md`)

**Inspected Source Workbook:** `Error Tracking Sheet_Sample.xlsx` (copied read-only to `reference/Error Tracking Sheet_Sample.xlsx`; original untouched)  
**Total Worksheets:** 5 (1 visible, 4 hidden)

---

## 1. Worksheet Overview

| # | Worksheet Name | Visibility | Used Range (`max_row x max_col`) | Purpose |
|---|---|---|---|---|
| 1 | `Sheet1` | **visible** | `77 x 11` (last content row 40) | Simple UCC Error Tracker template (9 data columns `B4:J4`). |
| 2 | `Sheet1 (2)` | **hidden** | `77 x 15` (last content row 40) | Detailed UCC Error Tracker template (14 data columns `B4:O4`) — **Default official export format**. |
| 3 | `Report Dynamic Sheet` | **hidden** | `8836 x 18` (102 historical records rows `8–109`, pre-filled formulas down to row `1549`) | Historical error log used to populate frequency counts and recurring error metrics. |
| 4 | `Report -Frequency & Graph` | **hidden** | `20 x 5` | Master list of the **17 UCC detailed Error Codes & Categories** with `COUNTIFS` period totals. |
| 5 | `RAW - Pipesupport` | **hidden** | `236 x 10` (190 non-empty rows) | Historical Pipe Support QA/QC observations & Root Cause / Corrective Action summary table. |

---

## 2. Detailed Template Structures (`Sheet1` & `Sheet1 (2)`)

Both tracker sheets start at **Column B** (Column A is a blank left margin) and **Row 4** for column headers:

### `Sheet1` (Simple Export — 9 Columns `B4:J4`)
- **Merged Group Headers (Row 1):** `B1:C1` (`Standard Input Field `), `D1` (`Auto Read by Program` — note: actually Plant Name user input below), `E1:F1` (`Standard Input Field `), `G1:J1` (`Auto Read by Program`).
- **Field Numbers (Row 2):** `1, 2, 3, 4, 6, 7, 8, 9, 10`.
- **Source Guidance (Row 3):** `User Input` (`B3:F3`), `Drawing # from Title Block` (`G3:H3`), `Drawing Commentary ` (`I3`), `Classify Error based on Error Description` (`J3`).
- **Exact Column Headers (Row 4):**
  1. `B4`: `Date` (Yellow fill `FFFFC000`, bold, thin border)
  2. `C4`: `Contract #` (Yellow fill `FFFFC000`)
  3. `D4`: `Plant Name` (Green fill `FF92D050`)
  4. `E4`: `E-Pod WO\n#` (Yellow fill `FFFFC000`)
  5. `F4`: `UCC-I\nDesigner` (Yellow fill `FFFFC000`)
  6. `G4`: `Drawing #` (Green fill `FF92D050`)
  7. `H4`: `Drawing Title` (Green fill `FF92D050`)
  8. `I4`: `Errors Description` (Green fill `FF92D050`)
  9. `J4`: `Category of Error` (Green fill `FF92D050`)

### `Sheet1 (2)` (Default Detailed Export — 14 Columns `B4:O4`)
- **Merged Group Headers (Row 1):** `B1:H1` (`Standard Input Field `), `I1:L1` (`Auto Read by Program`), `M1:O1` (`Identify Needs`).
- **Field Numbers (Row 2):** `1, 2, 3, 4, 5, 6, 7, 8, 8, 9, 10, 11, 12, 13`.
- **Exact Column Headers (Row 4):**
  1. `B4`: `Date`
  2. `C4`: `Contract #`
  3. `D4`: `Plant Name`
  4. `E4`: `E-Pod WO\n#`
  5. `F4`: `Scope of Work`
  6. `G4`: `UCC-I\nDesigner`
  7. `H4`: `UCC-I\nChecker`
  8. `I4`: `Drawing #`
  9. `J4`: `Drawing Title`
  10. `K4`: `Errors Description`
  11. `L4`: `Category of Error`
  12. `M4`: `Error Code`
  13. `N4`: `Number of drawings`
  14. `O4`: `Number of repetitive error`
- **Template Placeholder Values (`F5:F10`):** Rows 5–10 list the 6 Scope of Work options (`2D Drawing`, `3D Model`, `Load Table`, `Calcs`, `Design Report`, `Other`).
- **Critical Data Insertion Rule (Rows 5–10 vs Rows 12–40):**
  - Rows `5–10` are the 6 bordered template data rows.
  - Rows `12–40` contain the embedded reference tables: `Input Files` (`B12:C21`), `Commentary Types` (`B23:C40`), `Comments may relate to:` (`F23:G40` / `G23:G40`), and `Error Classification` (`I23:K37` / `J23:K37` with the 13 broader classifications: `Technical`, `Drafting`, `Dimension`, `Cosmetic`, `Standards`, `Coordination`, `Documentation`, `Revision`, `Calculation`, `Feasibility`, `Material`, `Notes`, `BOM`).
  - **Export Implementation Requirement:** When exporting `N > 6` records, insert `N - 6` rows before Row 11/12 (shifting Rows `12–40` downward cleanly while preserving merges and styles), overwrite `F5:F10` with actual record `Scope of Work` values, and set `Sheet1 (2).sheet_state = "visible"` for detailed exports.

---

## 3. Historical Data & Master Error Codes (`Report Dynamic Sheet`, `Report -Frequency & Graph`, `RAW - Pipesupport`)

### `Report -Frequency & Graph` (17 Official Error Codes)
| Code | Exact Workbook Category Label | Period 1 Formula | Period 2 Formula |
|---:|---|---|---|
| 1 | `1. Construction Clearances` | `=COUNTIFS('Report Dynamic Sheet'!O:O,$B4,'Report Dynamic Sheet'!Q:Q,1)` | `..., 2)` |
| 2 | `2. References ` | Same | Same |
| 3 | `3. Weld` | Same | Same |
| 4 | `4. Notes` | Same | Same |
| 5 | `5. Drawing Title Block ` | Same | Same |
| 6 | `6. View` | Same | Same |
| 7 | `7. Cosmetic error` | Same | Same |
| 8 | `8. Incorrect file/folder` | Same | Same |
| 9 | `9. Dim error` | Same | Same |
| 10 | `10. Location` | Same | Same |
| 11 | `11. Interferences/misalignment` | Same | Same |
| 12 | `12. BOM` | Same | Same |
| 13 | `13. Inaccurate model ` | Same | Same |
| 14 | `14. Risa cals design errors` | Same | Same |
| 15 | `15. Overwriting load Values` | Same | Same |
| 16 | `16. Pipe stress design errors` | Same | Same |
| 17 | `17. Load Table Notes/Tittles` | Same | Same |

### `Report Dynamic Sheet` (102 Populated Historical Observations, Rows `8–109`)
- **Columns (`C7:Q7`):** `Check`, `Date`, `UCW Contract`, `Project`, `E-Pod Work order`, `UCW Rating`, `Scope`, `Type of errors (Root cause)`, `Number of drawings`, `Number of repetitive error`, `UCC-I Designer`, `UCC-I Checker`, `Error Code`, `Category of Error`, `1st Four Months/ Last Four Months`.
- **Historical Variant Labels Observed in Column P (`Category of Error`):**
  - `Load Table notes` (Code 17), `Overwriting load values` (Code 15), `Incorrect file / folder` (Code 8), `Drawing Title block` (Code 5), `Interferences` (Code 11), `Risa calc design errors` (Code 14), `Pipe Stress design errors` (Code 16). Notice consistent mapping to Error Code `1..17` in Column O!
- **Observed Business Meaning of Counts (`K`, `L`):**
  - `Number of drawings` (`K`): Total drawings in that contract/work-order batch (e.g., `68`, `149`, `74`, `39`, `19`, `7`, `1`).
  - `Number of repetitive error` (`L`): Number of occurrences of that error across the batch (`1`, `2`, `5`, `6`, `16`, `20`, `57`, etc.).
- **Formula Audit — `#REF!` Errors Found:**
  - **1,542 cells** in Column C (`C8:C1549`) contain broken formulas: `=IF(D8="","",IF(AND(D8>=$E$6,D8<=#REF!),1,""))` evaluating to `#REF!`.
  - Column Q (`Q8:Q1549`) uses valid period-bucketing formulas `=IF(AND(D8>=$Q$3,D8<=$Q$4),1,IF(AND(D8>=$Q$5,D8<=$Q$6),2,""))` with `Q3=2025-01-01`, `Q4=2025-06-30`, `Q5=2025-07-01`, `Q6==TODAY()`.
  - **Handling Policy:** Preserve the original template untouched; do not blindly propagate broken `#REF!` formulas into new rows or overwrite/repair existing historical formulas silently.

### `RAW - Pipesupport` (190 Non-Empty Rows, `A1:J232`)
- Project blocks list `UCW Contract`, `Project`, `E-Pod Work order`, `UCW Rating`, `Scope` on the block header row, followed by grouped error observations in Column F (`Type of errors`) across subsequent rows until a blank separator row.
- Bottom section (`Rows ~185–232`) contains a 5-row `Root Cause` / `Repetative errors` / `Corrective Action` table (e.g., `Support clash with pipe insulation`, `Bolt clearances/Guage`, `Reference dwgs`).
