# Design Document

> **Amended during execution (task 2.3).** Measurement showed a width on Description alone
> can't work: the other eight columns were already at their min-content (486px of 701px),
> so Description was capped at ~216-230px at any percentage. The shipped fix is **two
> parts**: Knit cells' side padding 8px → 6px (`px-1.5`, gives back 36px), **and**
> Description's `<col>` at `w-[40%]` (so that room goes to Description instead of being
> spread by content). Measured on fixture Invoice #100010 + a payment, Knit, 701px sheet:
>
> | Variant | Description px | Rows px | Sheet px | Pages |
> |---|---|---|---|---|
> | Before (staging) | 216 | 117, 101 | 949 | 2 |
> | `w-[34%]` only | 216-230 | 117, 101 | 949 | 2 |
> | `w-[40..52%]` only | 230 | 117, 101 | 949 | 2 |
> | 6px padding, no width | (spread out) | — | — | 2 |
> | **6px padding + `w-[40%]`** | **262** | **101, 101** | **933** | **1** |
> | 4-5px padding, 40-50% | 278-294 | 101, 101 | 933 | 1 (no extra gain) |
>
> Decisions 1 and 2 below are superseded by this; Decision 3 shipped as nowrap on the
> figure **cells** only (nowrap on their headings cost Description ~14px).

## Overview

Give the Knit print table's **Description** column a guaranteed share of the sheet's width,
so a line saved under Apparel (name, description, "Color: … · Sizes: …") wraps onto fewer
lines. The change is one `<colgroup>` in the shared `KnitLines`
(`pca-frontend-v2/src/components/shared/sales-document/print/document-lines.tsx`), so the
Quote, Order and Invoice PDFs all get it. No cell, column, heading, data or backend change.

Why it's needed: `KnitLines` is an auto-layout `w-full` table with 9 columns and no widths.
The Description cell has `[overflow-wrap:anywhere]`, so its min-content width is tiny, and
the browser hands it whatever the other 8 columns leave. On an Apparel line those 8 columns
print "—", but their headings ("Color Specs", "Packaging", "Unit Price") and padding still
claim width. The PRP-320 detail text is already one paragraph (`compact`), so the only lever
left is width.

Printable width: Letter 8.5in − 2 × 0.6in margin (`globals.css` `@page`) = 7.3in ≈ 701px.

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | How to give Description room | (a) `<colgroup>` with a width on Description; (b) switch to `table-layout: fixed` with every column sized; (c) shrink the other columns' headings/padding; (d) hide "—"-only columns | **(a)** | Smallest change. Auto layout keeps sizing the other columns from their content, so Knit lines with long Color Specs still get their room. (b) means guessing 9 widths and risks clipping real Knit values. (c) changes the look of every Knit PDF. (d) is out of scope (requirements). |
| 2 | Description's width | A fixed px; a percentage of the table | **A percentage, starting at 34%**, tuned by measurement in task 2 | Scales with the sheet (PDF and the customer's invoice page). 34% ≈ 238px of 701px. Task 2 measures Invoice #100010 on Knit and settles the smallest value that fits 1 page with margin. Recorded in the code comment and in Gotchas. |
| 3 | Protect the figure columns | Leave as is; add `whitespace-nowrap` to Qty, Unit Price, Total | **Add `whitespace-nowrap`** | With Description wider, the figures are the next to get squeezed. Money split over two lines is worse than a slightly narrower Description. Matches Apparel's figures. |
| 4 | Test data for "Apparel lines + a Less: line" on Knit | (a) Record a payment on fixture Invoice #100010 inside the e2e test, then print it on the default Knit layout; (b) give #100010 a completed payment in the fixtures; (c) add a new fixture invoice | **(a)** | Fixtures default to Knit and #100010 already has 2 Apparel lines, so only the payment is missing. (b) changes #100010's balance, the aging tiles and the Apparel invoice's visual baseline (`visual-invoices.spec.ts:105`). (c) shifts list counts and tiles across many specs. (a) touches one test. |
| 5 | Guard against overflow on Knit-line documents | Rely on existing tests; add an e2e width check | **Add a check** that the Knit Items table is no wider than the sheet on a Knit-line quote with materials (#100005) | Decision 1 risks squeezing real Knit columns. A cheap `scrollWidth <= clientWidth` check catches it. |

Override any of these before task 1 starts.

## Architecture

```mermaid
graph TD
  QP[Quote PDF page] --> SDP[SalesDocumentPrint]
  OP[Order PDF page] --> SDP
  IP[Invoice PDF page] --> SDP
  SDP --> DL[DocumentLines layout]
  DL -->|apparel| AL[ApparelLines - unchanged]
  DL -->|knit| KL[KnitLines]
  KL --> CG["colgroup: Description ~34% (new)"]
  KL --> CDC["DOCUMENT_LINE_CELLS.description (unchanged, PRP-320 compact details)"]
```

## Components and Interfaces

### `KnitLines` (changed)

`pca-frontend-v2/src/components/shared/sales-document/print/document-lines.tsx`

- Add a `<colgroup>` with one `<col>` per column (9), in heading order. Only Description's
  `<col>` gets a width class (Tailwind `w-[34%]`, final value from task 2). The others get
  no width, so auto layout still sizes them from content.
- Name the width once: `const KNIT_DESCRIPTION_WIDTH = "w-[34%]"` next to `KNIT_HEADINGS`,
  with a comment pointing at PRP-327 and the measurement.
- Add `whitespace-nowrap` to the three figure cells and their headings (Decision 3).
- `KNIT_HEADINGS`, `KNIT_FIGURES`, `KNIT_COLUMNS`, the cells, and `DstPreviewsRow` stay the
  same. The `<col>` list is built from `KNIT_HEADINGS` + `KNIT_FIGURES`, so it can't drift
  from the headings.

### Unchanged

- `ApparelLines`, `DOCUMENT_LINE_COLUMNS`, `DOCUMENT_LINE_CELLS`, `CustomerDescriptionCell`,
  `ItemDetails`.
- The on-screen items table (`items-card.tsx`) and the quote approval page.
- `pca-backend-v2`.

## Integration Points

- **Depends on:** `DocumentLines` being the one items table for all three PDFs
  (`SalesDocumentPrint`), and the customer invoice page (PRP-284) that reuses the print
  sheet. Both pick up the change; the invoice page's narrower phone view is covered by
  `w-full` plus percentage width (no fixed px).
- **Exposes:** nothing new. No API, route, type or event changes.
- **In-flight specs:** PRP-339 (payments panel sort), PRP-345, PRP-346, PRP-347 don't touch
  `document-lines.tsx`. No overlap.

## Data Models

None. Layout only.

## Security Considerations

N/A. No auth, data, or validation-zone change. Print access rules (for example, Production
has no invoices) are unchanged and still covered by `invoice-print.spec.ts`.

## Migration & Rollout

None. Frontend-only CSS/markup; ships with the next staging deploy. Rollback is reverting
the commit.

## Error Handling

N/A. No new failure paths.

## Testing Strategy

### Unit (Vitest, jsdom)

`pca-frontend-v2/src/components/shared/sales-document/print/sales-document-print.test.tsx`
(or a new `document-lines.test.tsx` next to it):

- A Knit document renders a `<colgroup>` with 9 `<col>`s, and only the Description `<col>`
  (3rd) has the width class.
- An Apparel document renders no `<colgroup>` (Apparel unchanged).
- The figure cells have `whitespace-nowrap`.

jsdom can't lay out, so page count and widths are e2e only.

### E2E (Playwright, `savedPdfPages`)

`pca-frontend-v2/e2e/invoice-print.spec.ts`, new test (Req 1, Req 3.1):

1. Record a completed payment on Invoice #100010 (same flow as `payments.spec.ts` › Record
   Payment), so its PDF has a "Less: Payment …" line.
2. `page.goto(R.invoicePrint("100010"))` on the default Knit layout.
3. Assert the Knit headings, each Apparel line's "Apparel details" list ("Color: …",
   "Sizes: …"), the "Less: Payment" line in Charges, and `savedPdfPages(page) === 1`.

`pca-frontend-v2/e2e/quote-print.spec.ts`, new assertion (Req 2.4, Decision 5): on Knit
Quote #100005, the Items table's `scrollWidth` is ≤ the sheet's `clientWidth`.

Regression (Req 3.2, 3.3): the existing print specs run unchanged:
`quote-print.spec.ts`, `order-print.spec.ts`, `invoice-print.spec.ts`, plus
`visual-*` print baselines. A Knit print visual baseline that moves is expected; review
the diff and update the baseline in the same change, noting it in the PR.

### Manual (after staging deploy, not a task)

Staging Invoice #100023 on Knit prints on 1 Letter page (Req 1.3).

## Gotchas

- **The one-line option is already in.** `ItemDetails` with `compact` (PRP-320,
  `c40719d6`) already runs color and sizes on one line. The 949px reading on staging
  includes it. Don't "fix" it again.
- **Auto layout treats a `<col>` percentage as a request, not a cap.** If the other
  columns' min-content (nowrap materials, nowrap Size, nowrap figures) exceeds what's left,
  the table grows past `w-full` instead of shrinking them. That's why Decision 5's overflow
  check exists. Keep the percentage as small as fits.
- **The fixture margin is thinner than staging's.** Staging was 8px over on #100023. The
  fixture invoice may sit closer to or further from the line, so tune the width until the
  e2e test passes with some slack (aim for a clear 1 page, not 1px under), and confirm on
  staging.
- **CI renders with Playwright's Chromium on Linux; local runs use installed Chrome.** Font
  metrics differ a little. Run the e2e project in CI (or its Docker image) before trusting a
  borderline width.
- **Width alone does nothing here (found in task 2.3).** With all other columns at
  min-content, Description's width is "sheet minus the rest", whatever its `<col>` says.
  Free room first (padding), then direct it (`<col>` width). Either alone stays at 2 pages.
- **Slack is 8px (933 of 941px)**, the same as Order #100134 (931px) on staging. Past
  ~250px the next wrap needs far more width, so tighter padding buys nothing. A longer
  item description can still spill onto page 2; that's a long document, not this bug.
- **Local e2e needs the fixtures.** `pca-frontend-v2/.env.local` points every
  `*_DATA_SOURCE` at the API, and `next start` loads it, so every e2e test lands on Sign
  in. Run Playwright with those variables set to `fixtures` in the shell (Next never
  overrides a shell variable). CI has no `.env.local`.
- **The customer invoice page reuses the print sheet (PRP-284).** A percentage width keeps
  it working on narrow screens; a fixed px width would not.
- **Visual baselines (task 4).** The 9 Knit print snapshots change as intended (quote, order,
  invoice PDF and as-printed, order paid in full, DST preview as printed, and Company
  Settings' Knit layout preview, which renders the same table). Every Apparel snapshot is
  byte-identical to staging. They were not regenerated on the dev Mac (macOS 27.2.1,
  Chrome 158.0.8127.107): there, 57 visual tests already fail on unchanged staging by a
  few pixels, so regenerating would bake that drift into the baselines. Regenerate the 9 on
  the baseline machine.
