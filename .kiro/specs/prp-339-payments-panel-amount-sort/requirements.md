# Requirements Document

## Introduction

PRP-339 (bug, found by QA automation `expenses-panel.spec.ts` › "Panel - Sort and paging",
against PRP-205 "sort and paging"). On staging, the **Amount** column of the Payments /
Expenses panel can't be sorted. Its header is greyed out, the tooltip says "Sorting not
available yet", and clicking it does nothing. This happens on every panel: Quote, Order and
Invoice Details. Date, Type, Description, Status and Method all sort both ways.

Ground truth checked in `pca-frontend-v2` (branch `PRP-339`, no commits of its own yet,
same as `main` @ a03c120b):

- All three pages render the one shared `PaymentsPanel`
  (`src/components/shared/sales-document/payments-panel.tsx`). Its `COLUMNS` set Amount to
  `sortable: false` (line 42). `TableFrame` turns that into the disabled toggle with
  `SORT_UNAVAILABLE` ("Sorting not available yet").
- The panel is a `ClientTable`, so rows are sorted in the browser by `applyListQuery`
  (`src/lib/list-query.ts`). It sorts numbers numerically, dates chronologically and
  everything else as en-US text.
- `ledgerRows` (`src/lib/sales-documents/payments.ts`) stores `amount` as display text:
  `usdText(...)` ("$1,000.00") or, for a rebate, `minusUsd(...)` ("−$50.00"). Sorting that
  text gives the wrong order ("$1,000.00" before "$200.00"). That is why the column was
  turned off, and why just removing `sortable: false` is not a fix.
- The ledger entry's own `amount` is a decimal string from the server ("505.00"),
  numeric(12,2), always positive. Rebates are shown as a minus; expenses are shown
  positive (PRP-282).
- No backend or API contract change is needed. The panel already has every row; the sort
  is client-side.

## Requirements

### Requirement 1: Amount sorts like the other columns

**User Story:** As staff, I want to sort the Payments / Expenses panel by Amount, so that I
can find the largest or smallest payments, rebates and expenses on a document quickly.

#### Acceptance Criteria

1. The Amount header in the Payments / Expenses panel SHALL be an enabled sort toggle,
   with no "Sorting not available yet" tooltip and no disabled state.
2. WHEN the Amount header is clicked THEN the panel SHALL sort the rows by amount, and a
   second click SHALL reverse the order, with the same toggle behaviour (first direction,
   arrow, `aria-sort`) as the panel's other columns.
3. The panel SHALL sort Amount by its numeric value, never by its text. For example,
   $1,000.00 SHALL sort above $200.00 in descending order.
4. The panel SHALL sort a rebate by the signed value it shows (−$50.00 counts as −50), so
   rebates sort below every payment and expense in ascending order, matching what staff
   see.
5. WHERE two rows have the same amount, the panel SHALL keep their existing (date) order,
   as the other columns do.
6. The Amount cell SHALL look exactly as today: "$1,000.00" for payments and expenses,
   "−$50.00" for rebates, right-aligned.

### Requirement 2: Same behaviour on every panel

**User Story:** As staff, I want Amount sorting to work wherever the Payments / Expenses
panel appears, so that I don't have to remember which page supports it.

#### Acceptance Criteria

1. Amount sorting SHALL work on Quote Details, Order Details and Invoice Details,
   including Quote Details' read-only panel (PRP-302) and a panel whose money actions are
   blocked (PRP-280).
2. WHEN Amount sort is active AND staff search the panel THEN the panel SHALL search the
   shown amount text ("1,000", "−$50.00" still match) and keep the Amount sort on the
   matching rows.
3. WHEN Amount sort is active THEN paging (5/10/20/50) SHALL page the sorted list, so
   page 2 continues the order of page 1.

### Requirement 3: Nothing else changes

**User Story:** As staff, I want the rest of the panel to work as it does today, so that
this fix doesn't break anything I rely on.

#### Acceptance Criteria

1. Date, Type, Description, Status and Method SHALL sort, search and page as today.
2. The row Edit actions, the panel's actions (Request Payment, Record payment, Add
   expense), the footer totals (Paid, Requested, Rebates, Expenses) and the empty state
   SHALL be unchanged.
3. "Payments on this {document}" on Payment Details (`DocumentPaymentsCard`, a
   `StaticTable` with no sorting) SHALL be unchanged.
4. Other tables that mark a column `sortable: false` SHALL keep showing "Sorting not
   available yet".

## Cross-Cutting Requirements

- **Security / authorization:** N/A. No new data is read or shown; rows the member can't
  read are already left out of the ledger by the server.
- **Data isolation (multi-tenancy):** N/A. No server call changes.
- **Money / validation zone:** The panel is in the payments area, but this change only
  reorders rows the browser already has. No amount, total or write path changes. The
  server still owns every figure; the sort value is parsed only to order rows, never
  shown or summed.
- **Performance:** A panel holds a document's ledger (tens of rows). Sorting in the
  browser is fine; no paging or server sort is needed.
- **Error handling:** An amount that can't be parsed as a number SHALL NOT break the
  table; it sorts as 0 and still shows its text.
- **Accessibility:** The Amount toggle SHALL keep the shared header's accessible name
  ("Sort by Amount") and `aria-sort`, like the other columns.
- **Observability:** N/A.

## Out of Scope

- Server-side sorting or a new API parameter.
- Changing the default row order (by date) or the panel's first-click sort direction.
- Sorting on Payment Details' "Payments on this {document}" card.
- Enabling sort on other tables' `sortable: false` columns.
- The QA automation suite itself (`expenses-panel.spec.ts` lives outside this repo).
