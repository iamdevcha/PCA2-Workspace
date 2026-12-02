# Implementation Plan

All paths are in `pca-frontend-v2`, branch `PRP-327`. No backend tasks.

- [x] 1. Write the failing e2e check first: a short Knit invoice with Apparel lines and a "Less:" line fits on 1 page
  - In `e2e/invoice-print.spec.ts`, add a test in the "Invoice PDF" describe:
    "a Knit invoice with lines saved under Apparel and a Less: line (PRP-327) prints their
    color and sizes under the Description and fits on one page"
  - Record a completed payment on Invoice #100010 through the Record Payment flow (as in
    `e2e/payments.spec.ts` › "Record Payment"), on the default Knit layout (no `chooseLayout`)
  - `page.goto(R.invoicePrint("100010"))`, then assert:
    - Items headings are the Knit ones: Category, Item #, Description, Color Specs, Size,
      Packaging, Qty, Unit Price, Total
    - each line's "Apparel details" list has "Color: …" and "Sizes: …" (Classic tee: Navy;
      Pullover hoodie: Heather Grey)
    - Charges contains "Less: Payment"
    - `savedPdfPages(page)` is 1
  - If recording a payment through the UI turns out slow or brittle, stop and raise it
    (Decision 4 fallback) rather than changing shared fixtures
  - Test: run it before task 2 and confirm it **fails** with 2 pages. If it already passes,
    the fixture doesn't reproduce staging; stop and report, since the check won't guard
    anything
  - _Requirements: 1.1, 1.2, 3.1_

- [x] 2. Give the Knit Description column its share of the width
  - [x] 2.1 Add the `<colgroup>` to `KnitLines` (shipped at `w-[40%]`, plus Knit cell padding `px-1.5`: see design.md amendment)
    - In `src/components/shared/sales-document/print/document-lines.tsx`, add
      `KNIT_DESCRIPTION_WIDTH` (start at `"w-[34%]"`) beside `KNIT_HEADINGS`, with a comment
      citing PRP-327
    - Render a `<colgroup>` built from `[...KNIT_HEADINGS, ...KNIT_FIGURES]`: one `<col>`
      each, only "Description" gets `KNIT_DESCRIPTION_WIDTH`
    - Leave `ApparelLines`, cells, headings and `DstPreviewsRow` alone
    - Unit test in `src/components/shared/sales-document/print/sales-document-print.test.tsx`:
      on the Knit layout the Items table has 9 `<col>`s and only the 3rd carries the width
      class; on the Apparel layout it has no `<colgroup>`
    - _Requirements: 2.1, 2.2, 3.4_

  - [x] 2.2 Keep the figures on one line
    - Add `whitespace-nowrap` to the Qty, Unit Price and Total headings and cells in
      `KnitLines`
    - Unit test (same file): the Knit figure cells and headings have `whitespace-nowrap`;
      the existing cell-text assertion (`["—", "—", "Knit ankle sock", …, "$3,003.00"]`)
      still passes unchanged
    - _Requirements: 2.3, 2.4, 3.4_

  - [x] 2.3 Tune the width against the e2e check
    - Run task 1's test; lower or raise `KNIT_DESCRIPTION_WIDTH` until it passes with slack
      (a clear 1 page, not on the edge). Keep the smallest value that does
    - Record the final value and the measured height in the code comment and in design.md's
      Gotchas
    - Test: task 1's e2e test passes
    - _Requirements: 1.1_

- [x] 3. Guard against overflow on Knit-line documents
  - In `e2e/quote-print.spec.ts`, in the existing test "the company's Quote Item Layout
    decides the columns, not the lines (PRP-265)" or a new one beside it, on Knit Quote
    #100005: assert the Items table's `scrollWidth` ≤ the sheet article's `clientWidth`,
    and its PDF is still 1 page
  - Test: passes with task 2's width; if it fails, the width is too greedy. Lower it and
    rerun task 1, or stop and raise it if no value satisfies both
  - _Requirements: 2.3, 2.4_

- [x] 4. Regression run and baselines (Knit PDF baselines NOT regenerated: this machine fails 57 visual tests on unchanged staging too; see design.md Gotchas)
  - Run `npm run lint`, `npm run typecheck`, `npm test`
  - Run the print e2e specs: `npx playwright test --project=e2e e2e/quote-print.spec.ts
    e2e/order-print.spec.ts e2e/invoice-print.spec.ts`. All existing one-page and column
    checks (PRP-227, PRP-247, PRP-268, PRP-315, PRP-320, PRP-265) must pass unchanged
  - Run the visual print snapshots in `e2e/visual-quotes.spec.ts`,
    `e2e/visual-orders.spec.ts`, `e2e/visual-invoices.spec.ts`. Apparel PDF baselines must
    not move. A Knit PDF baseline that moves gets reviewed and updated in this change,
    and noted for the PR
  - Test: every suite above green; report anything pre-existing separately
  - _Requirements: 3.2, 3.3, 3.4_

## Coverage check

| Criterion | Task |
|---|---|
| 1.1 Knit invoice + Apparel lines + Less: → 1 page | 1, 2.3 |
| 1.2 Color and sizes still under Description | 1 |
| 1.3 Staging #100023 on 1 page | Manual after deploy (not a code task) |
| 2.1 Fix in shared print kit | 2.1 |
| 2.2 Knit columns/headings unchanged | 2.1, 4 |
| 2.3 Knit-line values print as today | 2.2, 3, 4 |
| 2.4 Figures visible, no overflow | 2.2, 3 |
| 3.1 New e2e check | 1 |
| 3.2 Existing one-page checks pass | 4 |
| 3.3 Existing column/cell assertions pass | 4 |
| 3.4 Unit tests pass and cover the new rule | 2.1, 2.2, 4 |
