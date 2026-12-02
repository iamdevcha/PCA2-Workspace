# Design Document

## Overview

Make the Payments / Expenses panel's Amount column sortable by giving each ledger row a
numeric, signed sort value and pointing the Amount column at it. The cell keeps showing
today's text through the column's existing `text` option.

This is a frontend-only change in `pca-frontend-v2`, touching two files and their tests:

- `src/lib/sales-documents/payments.ts`: `LedgerRow` gets `amountValue: number`.
- `src/components/shared/sales-document/payments-panel.tsx`: the Amount column becomes
  `{ key: "amountValue", text: (r) => r.amount, ... }` with no `sortable: false`.

No shared table component changes. `applyListQuery` already sorts numbers numerically
with a stable sort, so ties keep the ledger's date order.

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | Where the numeric value comes from | **A.** A numeric `amountValue` field on `LedgerRow`, used as the column key, with `text` for the shown amount. **B.** A new `sortValue?: (row) => number \| string` on the shared `Column<R>`, honoured by `ClientTable` / `applyListQuery`. **C.** A `kind: "money"` sort that parses "$1,000.00" / "−$50.00" back into numbers. | **A** | Smallest change, no shared-table surface touched, uses features that already exist (`key` sorts, `text` shows and searches). B is a reasonable general feature, but no other table needs it today. C parses display text back into money, which is fragile (Unicode minus, locale). |
| 2 | Sign of a rebate's sort value | Signed (rebate negative), or unsigned (raw server amount). | **Signed** | Requirement 1.4: sort what staff see. "−$50.00" sorts below "$10.00". Expenses stay positive, as shown (PRP-282). |
| 3 | First-click direction | Keep the shared toggle (first click descending, then toggle), or force ascending first for Amount. | **Keep shared** | Requirement 1.2: same toggle as the other columns. The ticket's "ascending, then descending" describes two clicks, not a required first direction. |
| 4 | Parsing precision | `Number(e.amount)`, or a decimal library / integer cents. | **`Number`** | Amounts are numeric(12,2), at most 10 digits before the point, well inside a double's exact range. The value only orders rows; it's never shown, summed or sent anywhere. |
| 5 | Unparseable amount | Throw, `NaN`, or 0. | **0** | Cross-cutting error handling: `NaN` breaks the comparator (`NaN - x`), so the order would be undefined. 0 keeps the table working; the cell still shows the server's text. |

## Architecture

```mermaid
graph LR
  L[DocumentLedger from the server] --> R[ledgerRows]
  R -->|amount: '−$50.00'<br/>amountValue: -50| C[PaymentsPanel COLUMNS]
  C --> T[ClientTable]
  T -->|sort key amountValue| Q[applyListQuery: numeric compare, stable]
  T -->|cell: column.text = row.amount| B[TableBody]
  T -->|search: cellSearchText = row.amount| Q
```

The page passes the same `ledger` as today. Only the row shape and one column definition
change.

## Components and Interfaces

### `ledgerRows` / `LedgerRow` (`src/lib/sales-documents/payments.ts`)

```ts
/** ...existing doc...; `amountValue` is the signed number the Amount column sorts by (a rebate negative, as shown). */
export type LedgerRow = {
  key: string;
  date: string;
  type: (typeof LEDGER_TYPES)[LedgerEntry["kind"]];
  description: string;
  status: string;
  method: string;
  amount: string;        // unchanged: "$505.00", "−$50.00"
  amountValue: number;   // new: 505, -50
  entry: LedgerEntry;
};

/** The signed number a row's Amount sorts by: a rebate negative, as shown; an unreadable amount 0. */
const signedAmount = (e: LedgerEntry): number => {
  const n = Number(e.amount);
  if (!Number.isFinite(n)) return 0;
  return e.kind === "rebate" ? -n : n;
};

// in ledgerRows:
amountValue: signedAmount(e),
```

`signedAmount` stays module-private; it is tested through `ledgerRows`.

### `PaymentsPanel` columns (`src/components/shared/sales-document/payments-panel.tsx`)

```ts
const COLUMNS: Column<LedgerRow>[] = [
  // ...Date, Type, Description, Status, Method unchanged...
  // Sorts by the signed number (PRP-339); shows and searches the server's amount as text.
  { key: "amountValue", label: "Amount", align: "right", text: (r) => r.amount },
];
```

Why this works with what exists today:

- `TableBody` draws `cellText(column, row)`, which returns `column.text(row)` when set, so
  the cell is unchanged ("$505.00", "−$50.00").
- `columnsText` → `cellSearchText` uses `column.text` when set, so search matches the same
  text it matches today (the old column searched the `amount` string).
- `ClientTable` passes `sort: { key: "amountValue", dir }` with no `kind` (the column has
  no `type: "date"`). `applyListQuery` sees two numbers and compares `x - y`.
- Without `sortable: false`, `TableFrame` draws the normal toggle, labelled
  "Sort by Amount", with `aria-sort`.

### Not changed

- `DocumentPaymentsCard` keeps its own `{ key: "amount" }` column on a `StaticTable` (no
  sorting). The new field is ignored there.
- `Column<R>`, `ClientTable`, `TableFrame`, `applyListQuery`, `SORT_UNAVAILABLE`.

## Integration Points

- **Consumers of `PaymentsPanel`:** Quote, Order and Invoice Details pages. Their props are
  unchanged.
- **Consumers of `LedgerRow`:** `PaymentsPanel` and `DocumentPaymentsCard`. The change only
  adds a field, so both stay compatible.
- **API contract:** none. `DocumentLedger.entries[].amount` is still read as the decimal
  string the server sends.

## Data Models

Only `LedgerRow` gains `amountValue: number` (signed). `LedgerEntry` and `DocumentLedger`
are unchanged.

## Security Considerations

- No new data, route, permission or server call. The panel's rows are already limited to
  what the member can read.
- Payments area (a declared validation zone): the change doesn't touch any amount the
  server computes, any total, or any write. `amountValue` is used only to order rows in
  the browser. It's still worth having a reviewer sign off, because the panel is on the
  money screens.

## Migration & Rollout

N/A. No schema, contract, env var or infrastructure change. Ships as a normal frontend PR
to `staging`; rollback is reverting the PR.

## Error Handling

- An `amount` that isn't a finite number sorts as 0 (decision 5). The cell still shows
  `usdText`'s output for it, as today.
- No new failure paths. `ledger: null` (read failed) still shows the "couldn't be loaded"
  note, with no table.

## Testing Strategy

Unit (Vitest), beside the code:

- `src/lib/sales-documents/payments.test.ts` › `ledgerRows`
  - `amountValue` is the signed number: payment 505, expense 60, rebate −50.
  - A carried-over deposit uses the row's own `amount` (what counts here).
  - An unparseable amount gives 0.
  - `amount` text unchanged (the existing assertions stay).

Component (Testing Library):

- `src/components/shared/sales-document/payments-panel.test.tsx`
  - The "Sort by Amount" toggle is enabled: no `aria-disabled`, no
    "Sorting not available yet" title.
  - Clicking it orders rows by amount numerically, and a second click reverses the order.
    The fixture includes $1,000.00 and $200.00, so a text sort would fail.
  - A rebate (−$50.00) sorts below the payments and expenses in ascending order.
  - The cells still read "$1,000.00" / "−$50.00".
  - Searching "1,000" with Amount sort on keeps the match. Paging with page size 5 over
    more than 5 rows keeps the order across pages.
  - Read-only (`readOnly`) and blocked (`blocked`) panels also have an enabled Amount
    toggle.

Existing suites that must stay green: `client-table.test.tsx` (still covers
`sortable: false` → "Sorting not available yet"), `payments-panel.test.tsx`, the
document-payments card tests, and the Quote / Order / Invoice details tests.

E2E: no new Playwright spec is required. QA's `expenses-panel.spec.ts` "Panel - Sort and
paging" is the acceptance check on staging.

## Gotchas

- **Don't just delete `sortable: false`.** With `key: "amount"` the column would sort the
  display strings: "$1,000.00" before "$200.00", and "−" (U+2212) collates apart from
  "$". It would look fixed and sort wrong.
- **The minus is U+2212**, not "-". Anything that parses or searches the shown text has to
  allow for it. That's another reason to sort on the number, not the text.
- **`applyListQuery` compares numbers only when both are `typeof number`.** `amountValue`
  must be a real number, never a numeric string, or it falls back to text collation.
- **Ties rely on `Array.prototype.sort` being stable** (guaranteed since ES2019), so rows
  with the same amount keep the ledger's date order.
- **`DocumentPaymentsCard` reuses `LedgerRow`.** Add the field; don't rename or retype
  `amount`.
- **`usdText` shows an unreadable amount as "$0.00"** (`usd(Number("abc"))`), not "$NaN".
  So such a row both shows and sorts as zero. The test asserts against `usdText(...)`
  rather than a hard-coded string. (Found while doing task 1.)
