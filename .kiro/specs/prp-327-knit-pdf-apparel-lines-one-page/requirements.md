# Requirements Document

## Introduction

PRP-327 (bug, found 18 Nov 2026 while checking PRP-315 and PRP-320 on staging). On the
**Knit** Quote Item Layout, a short invoice whose lines were saved under **Apparel** prints
on 2 Letter pages. Invoice #100023 (Test Customer Co, 2 Apparel lines, one "Less: Payment"
line) measured 949px. One Letter page holds 941px at the default margins, so it runs 8px
over. The same invoice on Apparel measures 894px. Order #100134 on Knit fits at 931px, and
Quote #100137 at 870px.

Cause: on Knit, each Apparel line prints its color and sizes under the Description
(PRP-320). The Knit Description column is narrow, so that text wraps onto extra lines.
Before PRP-320 the invoice measured 960px, so it already ran onto a second page.

Ground truth checked in `pca-frontend-v2` (branch `PRP-327`, no commits of its own yet,
same as `staging` @ a03c120b). `pca-backend-v2`'s `PRP-327` branch is also equal to
staging. No backend change is needed.

- All three PDFs (Quote, Order, Invoice) draw their items with the shared print kit's
  `DocumentLines` (`src/components/shared/sales-document/print/document-lines.tsx`).
  `KnitLines` renders 9 columns (Category, Item #, Description, Color Specs, Size,
  Packaging, Qty, Unit Price, Total) in an auto-layout `w-full` table, with no `<colgroup>`
  or column widths. The browser gives Description only what's left over.
- An Apparel line on a Knit document has no Category, Color Specs, Size or Packaging, so
  those cells print "—". They still take up width (header text plus padding) that
  Description could use.
- The Description cell is `CustomerDescriptionCell`
  (`src/components/shared/sales-document/line-cells.tsx:193`): name, description, then
  `ItemDetails` with `compact`. The one-line option from the ticket ("Color: Navy ·
  Sizes: S 10, M 20, ...") **already shipped** with PRP-320 (`c40719d6`, 18 Nov). The 949px
  measurement was taken with it. The remaining option is more room for Description.
- The Knit print table is shared with the Knit Quote and Order PDFs. Today's Knit and
  Apparel one-page e2e checks live in `e2e/quote-print.spec.ts`, `e2e/order-print.spec.ts`
  and `e2e/invoice-print.spec.ts`, measured with `savedPdfPages` (`e2e/helpers.ts:355`).
  No check covers a Knit **invoice** with Apparel lines and a "Less:" line.

## Requirements

### Requirement 1: A short Knit invoice with Apparel lines fits on one Letter page

**User Story:** As staff on a Knit company, I want a short invoice whose lines were saved
under Apparel to print on one Letter page, so that I can send the customer a clean
one-page PDF like I can on Apparel.

#### Acceptance Criteria

1. WHEN a Knit company saves as PDF an invoice with 2 lines saved under Apparel (each with
   a color and sizes), one "Less:" line, and the invoice's usual detail rows and notes
   THEN the PDF SHALL be 1 Letter page at the default margins, with "Page 1 of 1".
2. WHEN the same invoice is printed on Knit THEN each Apparel line SHALL still show its
   name, its description, and its "Color: …" and "Sizes: …" under the Description, as
   PRP-320 requires. Nothing SHALL be dropped or truncated to make it fit.
3. Staging's Invoice #100023 on Knit SHALL print on 1 Letter page. (Checked by hand on
   staging after deploy; the e2e check in Requirement 3 stands in for it in CI.)

### Requirement 2: The fix lives in the shared print kit

**User Story:** As staff, I want the Knit Quote, Order and Invoice PDFs to lay out their
items the same way, so that a short document of any kind fits one page.

#### Acceptance Criteria

1. The change SHALL be made in the shared Knit print table (`KnitLines` and/or the shared
   cells it uses), so the Quote, Order and Invoice PDFs all get it. No per-document fork.
2. WHEN a Knit document prints THEN its columns, their order and their headings SHALL stay
   as today: Category, Item #, Description, Color Specs, Size, Packaging, Qty, Unit Price,
   Total.
3. WHEN a Knit document prints lines saved under Knit (with Category, Color Specs, Size and
   Packaging values) THEN those values SHALL print as today: Color Specs one material per
   line ("Role: colour"), Size not wrapped, figures right-aligned.
4. WHILE a Knit document's Description is wider THEN Qty, Unit Price and Total SHALL stay
   fully visible on the page, with no column clipped or overflowing the sheet.

### Requirement 3: Tests cover it and nothing else regresses

**User Story:** As a developer, I want an automated check for this case, so that a future
change to the print kit can't push a short Knit invoice onto 2 pages again unnoticed.

#### Acceptance Criteria

1. An e2e check SHALL save as PDF a short Knit invoice with Apparel lines and a "Less:"
   line, and SHALL assert 1 page, alongside the Apparel lines' color and sizes under the
   Description.
2. The existing one-page checks SHALL still pass: the Apparel Quote, Order and Invoice
   PDFs (PRP-247, PRP-315), the Knit quote with an Apparel line (PRP-320), the Apparel
   quote with an older Knit line (PRP-268), and the short-document checks (PRP-227).
3. The existing Knit column and cell assertions (headings, Knit details, Apparel details)
   SHALL still pass unchanged.
4. Unit tests for the print kit (`sales-document-print.test.tsx`, the invoice, order and
   quote print tests) SHALL still pass, and SHALL cover any new layout rule this fix adds
   (for example, which column gets the extra room).

## Cross-Cutting Requirements

- **Security / authorization:** N/A. Print access stays as today (Production still has no
  invoice access). This is layout only.
- **Data isolation:** N/A. No data read or written changes.
- **Performance:** N/A. Static CSS / markup on a print page.
- **Error handling:** N/A. No new failure paths.
- **Observability:** N/A.
- **Validation zones:** None touched. The PDFs show the server's figures; no money,
  auth or migration logic changes.

## Out of Scope

- The on-screen items table (Quote / Order / Invoice Details), the line editor and the
  quote approval page. Only the printed PDFs change.
- The Apparel print table. It already fits (894px) and must not change.
- Long documents that legitimately need 2+ pages. This is about short documents only.
- Changing the print margins, the sheet's font size or the page size.
- Dropping, hiding or reordering Knit columns, or merging the "—" columns away.
- Backend or API changes.
