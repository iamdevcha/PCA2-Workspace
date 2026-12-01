# Design Document

## Overview

PRP-345 fixes one rule in two places. Each repo has a single pure function that decides
how much of an order an edit may change:

- Backend: `editScope(status, heldFrom)` in `src/sales-orders/sales-order-rules.ts`
- Frontend fixtures: `orderEditScope(o)` in `src/server/fixtures/sales-document-rules.ts`

Both map On Hold to the status it was held from. The fix makes On Hold its own case,
`small`, like In Production. Everything else follows from these two functions:

- `permissions.canEdit` and `permissions.editLimited` (backend `sales-order-views.ts`
  `present`, fixtures `order-service.ts`)
- the save check that throws 409 `ORDER_LOCKED` (backend `sales-orders-commands.service.ts`,
  fixtures `order-service.ts`)
- the frontend's limited form (`SalesDocumentForm`, driven by `mode.limited =
  permissions.editLimited`)

So no new branching is needed outside the two functions. The rest of the change is copy,
docs, the contract description and tests.

Ground truth: backend `staging` @ fb68a25 (contract 2.72.0), frontend `staging` @ 34e4f19a.

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | Where the rule changes | (a) in `editScope` / `orderEditScope`; (b) in the callers (views, commands) | **(a)** | One function already feeds both the permissions and the save check. Changing only the callers would leave the two out of step. |
| 2 | Keep the `heldFrom` parameter of `editScope`? | (a) drop it: `editScope(status)`; (b) keep it and ignore it | **(a)** drop it | It no longer affects the answer. Keeping an unused argument invites someone to bring back the "held from" exception. There are two callers, both in `sales-orders`. |
| 3 | On Hold from Pending | (a) `small`, like every On Hold; (b) `all` | **(a)** | Approved in requirements (Req 1.1). Releasing the hold restores full editing. |
| 4 | Locked-note copy on the Edit screen | (a) name the status: "This order is On Hold: …" / "This order is In Production: …"; (b) one neutral line: "This order is in production or on hold: …" | **(a)** | It says exactly why the order is locked, and matches the backend's 409 message, which already names the status (`This order is On Hold. Only … can change.`). `OrderForm` already has the record and its `statusLabel`. |
| 5 | `ORDER_LOCKED` toast copy | (a) a static line covering both; (b) show the backend's `publicMessage` | **(a)** static: "Once an order is in production or on hold, only {SMALL_EDITS} can change, and nothing once it ships." | The frontend maps 409 codes to its own copy through one error path (tech steering). Changing that path for one code is out of scope. |
| 6 | Contract version | (a) minor, 2.73.0; (b) patch | **(a)** | `src/api-docs/contract-version.ts` defines only minor (additive) and major (breaking) bumps, and `generate:api-v2` refuses a changed contract under the same version. No shapes change; it's a description and behaviour clarification. **This amends Req 4.3, which said "patch".** |
| 7 | Fixture order #100025 (On Hold from Approved) | (a) keep it; it now shows the limited form; (b) add a second held order | **(a)** | Req 3.2 uses it as the local check. Its existing tests (cancel, delete, invoice, visual) don't edit items, so they're unaffected. |

## Architecture

```mermaid
graph TD
  subgraph Backend [pca-backend-v2 / sales-orders]
    R["editScope(status)<br/>sales-order-rules.ts"]
    V["present()<br/>sales-order-views.ts"]
    C["revise()<br/>sales-orders-commands.service.ts"]
    R --> V
    R --> C
    V -->|"permissions.canEdit / editLimited"| API[(GET /api/v2/sales-orders/:id)]
    C -->|"409 ORDER_LOCKED"| PUT[(PUT /api/v2/sales-orders/:id)]
  end
  subgraph Frontend [pca-frontend-v2]
    FR["orderEditScope(o)<br/>fixtures/sales-document-rules.ts"]
    FS["fixtures order-service.ts"]
    FR --> FS
    AD["api adapter"] --> D["order-details.tsx"]
    FS --> D
    D -->|"mode.limited = editLimited"| F["OrderForm → SalesDocumentForm"]
    F -->|"limitedCopy(statusLabel)"| N["locked notes"]
  end
  API --> AD
  PUT --> AD
```

## Components and Interfaces

### Backend: `editScope` (`src/sales-orders/sales-order-rules.ts`)

```ts
/** Orders the small edits only (PRP-283, PRP-345). */
const SMALL_EDITS_ONLY: readonly OrderStatus[] = ['in_production', 'on_hold'];

/**
 * What an edit may change: everything while Pending or Approved; only the small
 * edits (SMALL_EDIT_FIELDS) while In Production or On Hold, whatever it was held
 * from (PRP-283, PRP-345; release the hold to edit more); nothing once Shipped,
 * Complete or Cancelled. Beyond that, 409 ORDER_LOCKED.
 */
export function editScope(status: OrderStatus): OrderEditScope {
  if (EDITABLE.includes(status)) return 'all';
  return SMALL_EDITS_ONLY.includes(status) ? 'small' : 'none';
}
```

Callers change from `editScope(x.status, x.heldFrom…)` to `editScope(x.status)`:
- `sales-order-views.ts` `present` (`core.status`)
- `sales-orders-commands.service.ts` revise (`stored.state`)

`nextStatuses` and `transition` still use `heldFrom` and don't change.

The 409 message needs no change. It already reads
`This order is ${ORDER_STATUS_LABELS[stored.state]}. Only ${SMALL_EDITS_TEXT} can change.`,
which gives "This order is On Hold. Only … can change."

### Backend: contract and docs

- `sales-orders.controller.ts` `reviseSalesOrder` description: "Allowed while the order is
  Pending or Approved. In Production or On Hold, whatever it was held from, only notes,
  internal notes, customer PO, delivery date and production timeline change (PRP-283,
  PRP-345; release the hold to change more) …".
- `API_CONTRACT_VERSION` → `2.73.0`; `npm run generate:api-v2` regenerates
  `openapi/api-v2.json`.
- `docs/api-conventions.md` (orders **Updates** bullet) and `README.md` (the PRP-283 order
  rules list): drop "or On Hold from one of those" / "or On Hold from it" and state the
  On Hold rule. Add a README line for PRP-345 / contract 2.73.0, matching how other
  contract bumps are noted.

### Frontend: fixtures (`src/server/fixtures/sales-document-rules.ts`)

```ts
/** How much of an order its edits may touch (the API's `editScope`, PRP-345): everything, only the small edits, or nothing. */
export function orderEditScope(o: Pick<FixtureOrder, "status">): "all" | "small" | "none" {
  if (o.status === "pending" || o.status === "approved") return "all";
  if (o.status === "in_production" || o.status === "on_hold") return "small";
  return "none";
}
```

Update the `createFixtureOrderService` doc comment in `order-service.ts` to match.

### Frontend: copy (`src/features/orders/components/order-form/save-feedback.ts`)

```ts
const LOCKED: Toast = [ORDER_COPY.notSaved[0], `Once an order is in production or on hold, only ${SMALL_EDITS} can change, and nothing once it ships.`];

export const ORDER_PAGE_COPY = {
  // …
  /** While editing an order In Production or On Hold (PRP-283, PRP-345): over the Order Details card, and over the items. */
  headerLimited: (o: Pick<OrderRecord, "statusLabel">) => `This order is ${o.statusLabel}: only ${SMALL_EDITS} can change.`,
  itemsLimited: (o: Pick<OrderRecord, "statusLabel">) => `This order is ${o.statusLabel}: its items and prices can't change.`,
};
```

`order-form.tsx` passes the record:
`limitedCopy={record ? { header: ORDER_PAGE_COPY.headerLimited(record), items: ORDER_PAGE_COPY.itemsLimited(record) } : undefined}`.
On Add Order, `record` is null and `limited` is always false, so no copy is needed there.

Shown text: "This order is In Production: …" and "This order is On Hold: …". The status
label is capitalised, as in the existing `editLocked` note ("Cancelled orders can't be
edited").

### Frontend: schema comments (`src/features/orders/schemas.ts`)

`orderPermissionsSchema` comments: `canEdit`: "Pending, Approved, In Production or On
Hold"; `editLimited`: "In Production or On Hold (PRP-283, PRP-345)". The zod shape doesn't
change.

## Integration Points

- **Depends on:** PRP-283 `SMALL_EDIT_FIELDS` / `changesBeyondSmallEdits` (backend
  `src/sales-documents/sales-document-rules.ts`, frontend fixtures equivalent), unchanged.
- **Exposes (unchanged shapes):**
  - `GET /api/v2/sales-orders/{id}` → `permissions.canEdit`, `permissions.editLimited`.
    Only their values change: On Hold from Pending/Approved now returns `editLimited: true`.
  - `PUT /api/v2/sales-orders/{id}` → 409 `ORDER_LOCKED` now also covers On Hold orders
    held from Pending or Approved.
- **Contract:** 2.72.0 → 2.73.0 (description only). After the backend release, the frontend
  runs `npm run sync:api-contract` to pick up `api-v2.sales-orders.json`.
- **Module map:** Orders (`sales-orders` ↔ `orders`), already registered. No steering change.

## Data Models

No schema or data change. `operations.sales_orders.held_from_state` stays, and so does
its check constraint. It's still needed to release a hold.

## Security Considerations

- Authorization unchanged: `orders.manage` to edit, `quotes.commission_edit` for
  commission. The change only narrows what an edit may touch.
- Tenant isolation unchanged: no new queries; RLS transaction as today.
- The frontend's limited form is a convenience. The backend 409 is the real guard, which
  matches the steering rule "never relies on hiding for access control".
- No validation zone touched: not auth, permissions, payments, public routes, migrations,
  or a breaking contract change.

## Migration & Rollout

1. **Backend first** (cross-repo change order): rule, callers, tests, docs, contract
   2.73.0, PR to `staging` (merge commit), release.
2. **Frontend:** `sync:api-contract`, fixtures rule, copy, tests, PR to `staging`.
3. **Compatibility while the two are out of step:** if the backend ships first, the current
   frontend already shows the limited form from `editLimited: true`; only the copy still
   says "in production". If the frontend shipped first against the old backend, fixtures and
   API would disagree, which is why the order matters.
4. **Existing data:** orders already On Hold from Approved become limited on their next read.
   An Edit form left open from before the deploy gets 409 `ORDER_LOCKED` if it changes items
   (or `STALE_VERSION` if the order moved). Both paths exist today.
5. **Rollback:** revert the backend PR. The function change is self-contained and there's
   no data to undo.

## Error Handling

- Refused save: existing 409 `ORDER_LOCKED`, backend message "This order is On Hold. Only
  notes, internal notes, customer PO, delivery date and production timeline can change.";
  frontend toast "Changes not saved" with the new LOCKED line (Decision 5).
- No History is written on a refused save (unchanged).
- A save that changes only the small edits on an On Hold order succeeds with a version bump
  and History, as for In Production.

## Testing Strategy

**Backend**
- Unit (`sales-order-rules.spec.ts`): rewrite the `editScope` cases. Pending/Approved →
  `all`; In Production and On Hold → `small`; Shipped/Complete/Cancelled → `none`. Drop
  the `('on_hold', 'pending'|'approved') → 'all'` expectations.
- Integration (`test/database/order-rules.integration.spec.ts`, real PG): add "On Hold
  straight from Approved takes only the small edits". Create → approve → hold; expect
  `permissions { canEdit: true, editLimited: true }`; a `deliveryDate` change saves; an item
  price change and a `shippingCost` change get 409 `ORDER_LOCKED` with the On Hold message;
  release to Approved → `editLimited: false` and a `shippingCost` change saves. Add the
  same check for On Hold from Pending. Update the "still edits everything while Pending or
  Approved" title if it mentions On Hold.
- Any other spec asserting the old rule: `sales-orders.e2e-spec.ts` mocks the conflict, so
  it should pass as is. Confirm with a run.
- Gate: `npm test && npm run lint && npm run format:check && npm run build`, then
  `npm run test:database`.

**Frontend**
- Unit (`order-service.test.ts`): #100025 (On Hold from Approved) reads
  `permissions { canEdit: true, editLimited: true }`; a save changing an item is
  refused with `ORDER_LOCKED`; a save changing only notes succeeds; releasing to Approved
  restores `editLimited: false`. Add an `orderEditScope` unit case if the rules have their
  own test file.
- Component (`order-details.test.tsx`): an On Hold record (held from Approved) opens the
  limited form with "This order is On Hold: …" notes and no Shipping Cost field. Update
  the In Production note text to "This order is In Production: …" and the `ORDER_LOCKED`
  toast text.
- e2e (`e2e/orders-details.spec.ts`): Edit on #100025 shows the On Hold locked note and no
  Add Item. Existing #100025 tests (cancel, delete, invoice) are unaffected. Check
  `visual-orders.spec.ts`; it views #100025 without editing, so its snapshot shouldn't change.
- Gate: `npm test && npm run typecheck && npm run lint && npm run lint:unused`, then
  `npm run test:e2e`.

## Gotchas

- The old rule is written down in five places (rule comment, controller description,
  `api-conventions.md`, README, frontend `schemas.ts`). Miss one and the "held from"
  exception will look intentional to the next reader.
- `generate:api-v2` refuses a changed contract under an unchanged version. Bump
  `API_CONTRACT_VERSION` before regenerating. Another in-flight backend branch may also
  claim 2.73.0, so check `staging` before opening the PR and rebump on conflict.
- The status label is capitalised ("On Hold", "In Production"). Existing tests matching
  "This order is in production: …" must change with the copy.
- `editScope` loses its second argument. TypeScript will flag every caller; there should be
  exactly two.
