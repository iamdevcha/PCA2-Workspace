# Implementation Plan

All work is in `pca-frontend-v2` on branch `PRP-339`. No backend change.
Verification per task: the named Vitest files, then `npm run typecheck && npm run lint`.
Before the PR: `npm test && npm run typecheck && npm run lint && npm run lint:unused`.

Validation zone: the panel is on the payments screens. The change only reorders rows in
the browser, but the PR needs a human reviewer's sign-off before merge.

- [x] 1. Signed sort value on each ledger row
  - In `src/lib/sales-documents/payments.ts`, add `amountValue: number` to `LedgerRow`
    and extend its doc comment ("the signed number the Amount column sorts by: a rebate
    negative, as shown")
  - Add a module-private `signedAmount(e: LedgerEntry): number`: `Number(e.amount)`,
    negated for `kind: "rebate"`, 0 when not finite
  - Set `amountValue: signedAmount(e)` in `ledgerRows`. Leave `amount` (the text)
    unchanged
  - Unit tests (`src/lib/sales-documents/payments.test.ts` › `ledgerRows`):
    - the existing four-row ledger gives `amountValue` `[505, 60, 100, -50]`
      (payment, expense positive, pending payment, rebate negative)
    - a carried-over deposit uses its own `amount`
    - an unparseable amount (e.g. `"abc"`) gives 0, and its text is still `usdText`'s
    - the existing `amount` text assertions still pass unchanged
  - _Requirements: 1.3, 1.4, 1.6, Cross-cutting error handling_

- [x] 2. Make the panel's Amount column sort on the number
  - [x] 2.1 Point the Amount column at `amountValue`
    - In `src/components/shared/sales-document/payments-panel.tsx` `COLUMNS`, replace
      `{ key: "amount", label: "Amount", align: "right", sortable: false }` with
      `{ key: "amountValue", label: "Amount", align: "right", text: (r) => r.amount }`
      and a one-line comment citing PRP-339
    - Do not touch `DocumentPaymentsCard`, `Column<R>`, `ClientTable` or `TableFrame`
    - Component tests (`src/components/shared/sales-document/payments-panel.test.tsx`):
      - "Sort by Amount" is enabled: no `aria-disabled`, no title
        "Sorting not available yet"
      - extend or add a fixture with $1,000.00, $200.00, $60.00 and a −$50.00 rebate;
        clicking Amount once and twice gives the two numeric orders (descending first,
        per the shared toggle): `$1,000.00, $200.00, $60.00, −$50.00` and the reverse.
        A text sort would put $1,000.00 after $200.00, so this would catch it
      - `aria-sort` on the Amount header follows the clicks, like the Date header
      - cells still read "$1,000.00" and "−$50.00", right-aligned
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.6_

  - [x] 2.2 Sort with ties, search and paging
    - Component tests (same file):
      - two rows with the same amount keep their ledger (date) order under both
        directions
      - with Amount sort on, searching "1,000" leaves the $1,000.00 row, and searching
        "−$50.00" leaves the rebate
      - with more than 5 rows and page size 5, Amount sort orders across pages: page 2
        continues page 1's order
    - No code change expected. If a test fails, stop and report rather than changing
      shared table code
    - _Requirements: 1.5, 2.2, 2.3_

  - [x] 2.3 Every panel variant
    - Component tests (same file): a `readOnly` panel and a `blocked` panel
      (`moneyActionsBlock` reason) both have an enabled "Sort by Amount" that sorts
      numerically
    - Confirm Quote, Order and Invoice Details all render `PaymentsPanel` (a grep in the
      PR notes is enough). Run their existing details tests
    - _Requirements: 2.1_

- [x] 3. Regression checks on the rest of the panel and other tables
  - Run, unchanged and green: `src/components/shared/client-table/client-table.test.tsx`
    (still asserts `sortable: false` → "Sorting not available yet"),
    `payments-panel.test.tsx` (existing actions, Edit, footer and empty-state cases),
    the `DocumentPaymentsCard` tests under `src/features/payments/`, and the Quote /
    Order / Invoice details tests
  - Add one component assertion in `payments-panel.test.tsx` that Date, Type,
    Description, Status and Method headers are still enabled sort toggles
  - Then the full gate: `npm test && npm run typecheck && npm run lint && npm run lint:unused`
  - _Requirements: 3.1, 3.2, 3.3, 3.4_
