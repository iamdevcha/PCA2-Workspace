# Design Document: PRP-345 On Hold order edit lock

## Overview

The edit lock is a pure function of order status. Today it reads the status an On Hold
order was held from, so an order held from Pending or Approved stays fully editable. The
fix changes the rule to "On Hold → small edits" in the backend (the authority) and in the
frontend fixtures (the mirror), then corrects the copy, contract text and docs that still
say "On Hold from it".

No schema, migration, DTO shape or permission change. Every enforcement point already goes
through `editScope` (backend) or `orderEditScope` (fixtures), so the change is one rule in
each repo plus its callers.

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | Scope for On Hold | (a) `small` always; (b) `none`; (c) `small` only from Approved, `all` from Pending | **(a)** | Jim's PRP-283 rule names On Hold with the five small edits, without caring where the hold came from. (b) contradicts the rule; (c) keeps the inconsistency QA flagged. |
| 2 | `editScope` signature | (a) drop `heldFrom`: `editScope(status)`; (b) keep the parameter, ignore it | **(a)** | The scope no longer depends on it; a dead parameter invites the bug back. Callers are two lines in the backend and one function in fixtures. |
| 3 | Locked-note copy | (a) name the status: "This order is {statusLabel}: …"; (b) generic "in production or on hold"; (c) leave "in production" | **(a)** | Accurate for both statuses, reads naturally, and `record.statusLabel` is already on the Edit screen's record. |
| 4 | Contract version | (a) minor bump 2.73.0 → **2.74.0**; (b) no bump | **(a)** | Steering: a contract change bumps the version. Only descriptions change, so minor. 2.73.0 is already taken on `staging`; recheck before merging. |
| 5 | Existing On Hold orders already edited | (a) leave as is; (b) data repair | **(a)** | Out of scope; edits were allowed at the time and History records them. |

## Architecture

```mermaid
graph LR
  subgraph Backend [pca-backend-v2]
    R[sales-order-rules.ts<br/>editScope status] --> V[sales-order-views.ts present<br/>permissions.canEdit / editLimited]
    R --> C[sales-orders-commands.service.ts revise<br/>409 ORDER_LOCKED]
  end
  subgraph Frontend [pca-frontend-v2]
    FR[fixtures/sales-document-rules.ts<br/>orderEditScope] --> FS[fixtures/order-service.ts<br/>read + update]
    API[(/api/v2 sales-orders)] --> P[OrderRecord.permissions.editLimited]
    FS --> P
    P --> E[order-form.tsx<br/>limitedCopy from record.statusLabel]
    E --> SF[save-feedback.ts<br/>headerLimited / itemsLimited / LOCKED]
  end
  V --> API
  C --> API
```

Data flow is unchanged: the backend computes `editLimited`, the Edit screen already
switches to the small-edit form on `editLimited`, and a save beyond the small edits
gets 409 `ORDER_LOCKED`, mapped by the existing conflict table.

## Components and Interfaces

### Backend: `src/sales-orders/sales-order-rules.ts`

```ts
const EDITABLE: readonly OrderStatus[] = ['pending', 'approved'];
/** Once the job runs or is held, only the small edits (PRP-283, PRP-345). */
const SMALL_EDITS_ONLY: readonly OrderStatus[] = ['in_production', 'on_hold'];

/**
 * What an edit may change: everything while Pending or Approved; only the
 * small edits (SMALL_EDIT_FIELDS) while In Production or On Hold, whatever it
 * was held from (PRP-283, PRP-345; release the hold to change more); nothing
 * once Shipped, Complete or Cancelled. Beyond that, 409 ORDER_LOCKED.
 */
export function editScope(status: OrderStatus): OrderEditScope {
  if (EDITABLE.includes(status)) return 'all';
  return SMALL_EDITS_ONLY.includes(status) ? 'small' : 'none';
}
```

`nextStatuses` and `transition` keep `heldFrom` (release still returns to it).

### Backend callers

- `sales-order-views.ts` `present`: `editScope(core.status)`.
- `sales-orders-commands.service.ts` revise: `editScope(stored.state)`. The existing
  small-edit message already uses `ORDER_STATUS_LABELS[stored.state]`, so On Hold reads
  "This order is On Hold. Only notes, internal notes, customer PO, delivery date and
  production timeline can change." with no code change. Update the `// PRP-283: in
  production…` comment and the method doc comment (lines ~643–645).

### Backend contract text

- `sales-order.contracts.ts` `SalesOrderPermissionsDto`:
  - `canEdit`: "orders.manage is granted and the order is Pending, Approved, In
    Production or On Hold (In Production and On Hold: the small edits only, see
    editLimited)."
  - `editLimited`: "The order is In Production or On Hold, whatever it was held from
    (PRP-283, PRP-345), so an edit changes only notes, internal notes, customer PO,
    delivery date and production timeline (409 ORDER_LOCKED otherwise). Release the hold
    to change more. The same small edits as an approved quote."
- `sales-orders.controller.ts` `reviseSalesOrder` description: same rule.
- `src/api-docs/contract-version.ts`: `2.73.0` → `2.74.0`; regenerate
  `openapi/api-v2.json` (`env -u DATABASE_URL npm run generate:api-v2`).

### Frontend: `src/server/fixtures/sales-document-rules.ts`

```ts
/** The API's editScope (PRP-283, PRP-345): On Hold takes the small edits, whatever it was held from. */
export function orderEditScope(o: Pick<FixtureOrder, "status">): "all" | "small" | "none" {
  if (o.status === "pending" || o.status === "approved") return "all";
  if (o.status === "in_production" || o.status === "on_hold") return "small";
  return "none";
}
```

Callers in `order-service.ts` (lines ~237, 238, 445) pass the order unchanged.

### Frontend: copy (`components/order-form/save-feedback.ts`)

```ts
const LOCKED: Toast = [ORDER_COPY.notSaved[0], `Once an order is in production or on hold, only ${SMALL_EDITS} can change, and nothing once it ships.`];

export const ORDER_PAGE_COPY = {
  /** While editing an order In Production or On Hold (PRP-283, PRP-345): over the Order Details card, and over the items. */
  headerLimited: (o: Pick<OrderRecord, "statusLabel">) => `This order is ${o.statusLabel}: only ${SMALL_EDITS} can change.`,
  itemsLimited: (o: Pick<OrderRecord, "statusLabel">) => `This order is ${o.statusLabel}: its items and prices can't change.`,
  // …
};
```

`order-form.tsx` (line 72):

```tsx
limitedCopy={record ? { header: ORDER_PAGE_COPY.headerLimited(record), items: ORDER_PAGE_COPY.itemsLimited(record) } : undefined}
```

`limitedCopy` is only shown when `editLimited` is true, which needs a saved record, so
`undefined` on create/convert is safe. Confirm the shared form's prop is optional.

### Frontend: `src/features/orders/schemas.ts`

Comment only: `editLimited` — "In Production or On Hold (PRP-283, PRP-345): only the small
edits (`SMALL_EDITS`) save." No zod change.

## Integration Points

- **Depends on:** PRP-283 small-edit rule (`SMALL_EDIT_FIELDS` / `changesBeyondSmallEdits`
  in both repos), the shared sales-document form's `limitedCopy`, and the existing
  `ORDER_LOCKED` conflict mapping.
- **Exposes (unchanged shapes):**
  - `GET /api/v2/sales-orders/{id}` → `permissions.editLimited: true` for On Hold.
  - `PUT /api/v2/sales-orders/{id}` (reviseSalesOrder) → 409 `{ code: "ORDER_LOCKED" }`
    for On Hold beyond the small edits.
- **Contract:** `openapi/api-v2.json` 2.74.0 (descriptions only), synced into
  `pca-frontend-v2/src/server/api/__fixtures__/api-v2.sales-orders.json`.
- **Cross-repo order (steering):** backend merged and released first; frontend syncs the
  contract after. The frontend fixture + copy change is safe before the release (the API
  already sends `editLimited`; it simply starts being true for On Hold).

## Data Models

No change. `operations.sales_orders.held_from_state` stays; it still drives release.

## Security Considerations

- Authorization unchanged: `@RequirePermission` on the routes, `canEdit` still requires
  `orders.manage`. The backend check in revise is the control; the frontend hiding fields
  is presentation only.
- Tenant isolation unchanged: no new queries; reads/writes go through the existing
  RLS-scoped transaction.
- This tightens an order-money path (items, prices, shipping can no longer change while
  held). Flag for human review under the "payments and money" validation zone, though it
  only removes ability.

## Migration & Rollout

- No schema or data migration.
- Backward compatible: the response shape is identical; an older frontend gets
  `editLimited: true` for On Hold and already renders the small-edit form (with the old
  "in production" wording until the frontend ships).
- Rollback: revert the backend commit; no data to undo.

## Error Handling

- Beyond-small-edit save on On Hold → 409 `ORDER_LOCKED`, message names "On Hold". The
  transaction throws before `store.update`, audit and History, so the version and History
  stay untouched (same path In Production uses today).
- An unchanged body is still a no-op (checked before the scope).
- Stale version and replay handling unchanged.

## Testing Strategy

- **Backend unit** (`sales-order-rules.spec.ts`): rewrite the `editScope` cases for the
  new one-argument signature: Pending/Approved `all`; In Production/On Hold `small`;
  Shipped/Complete/Cancelled `none`. Remove the `('on_hold','pending'|'approved') → 'all'`
  expectations. `nextStatuses`/`transition` tests untouched.
- **Backend integration on a real database** (`test/database/order-rules.integration.spec.ts`,
  `describe('small edits in production')`): On Hold from Approved and On Hold from
  Pending take only the small edits; a small edit saves and stays On Hold; a price /
  shipping change gets `ORDER_LOCKED` with no History entry and no version bump; release
  restores full edits. Keep the existing In Production test and "still edits everything
  while Pending or Approved" as they are.
- **Backend e2e**: `test/sales-orders.e2e-spec.ts` should pass unchanged.
- **Frontend unit** (`src/server/fixtures/order-service.test.ts`): #100025 reads
  `editLimited: true`; item/shipping save refused with `ORDER_LOCKED`; notes-only save
  succeeds; release to Approved gives `editLimited: false`.
- **Frontend component** (`order-details.test.tsx`): update the In Production notes
  to "This order is In Production: …", update the `ORDER_LOCKED` toast text, add an
  On Hold (#100025) case: On Hold notes shown, Notes/Customer PO enabled, no Shipping Cost,
  no Add Item.
- **Frontend e2e** (`e2e/orders-details.spec.ts`): add "an order on hold takes only the
  small edits (PRP-345)" on #100025, next to the existing PRP-283 In Production test;
  update that test's note text if it asserts it. Existing #100025 tests (cancel, delete,
  Create Invoice) and `visual-orders.spec.ts` should pass unchanged; if a visual baseline
  shows the Edit screen of #100025, expect it to change.

## Gotchas

- **2.73.0 is taken.** The earlier draft of this spec planned 2.72.0 → 2.73.0; `staging`
  is already at 2.73.0. Recheck `staging` right before merging and take the next free minor.
- **Release keeps `heldFrom`.** Only the edit scope drops it. Don't remove
  `heldFromStatus` from `nextStatuses`, `transition`, the DTO or fixtures.
- **Fixture #100025 is shared** by cancel, delete and Create Invoice tests. Those don't
  edit the order, but any test that edits #100025 expecting full edits will now fail and
  needs a Pending/Approved order instead.
- **`headerLimited`/`itemsLimited` become functions.** Grep for every use (today only
  `order-form.tsx` and tests) so none is left rendering a function.
- **Doc strings to sweep** ("On Hold from one of those" / "On Hold from it"):
  `sales-order-rules.ts:76-78`, `sales-orders-commands.service.ts:644-645`,
  `sales-order.contracts.ts:380,385`, `sales-orders.controller.ts:223`,
  `docs/api-conventions.md:781`, `README.md:414`, frontend `schemas.ts:90`,
  `save-feedback.ts:27`.
- **Local e2e needs fixtures.** A `pca-frontend-v2/.env.local` that points data sources at
  the API (as `dev.sh` setups do) is loaded into the e2e build, and every test lands on
  Sign in. Move it aside for `npm run test:e2e`.
- **Pre-existing failures on `staging` (1 Dec 2026), not from this fix:** backend
  `health-readiness.e2e` (auth config locally), `sales-orders.integration` updateSalesOrder
  (expects an order-date change to today's date); frontend unit convert tests
  (`orders/actions`, `orders/form`) and `invoices/actions`; e2e Convert to order; 10
  `visual-orders` screenshots (local Chrome rendering vs the Chrome 155 baselines).
