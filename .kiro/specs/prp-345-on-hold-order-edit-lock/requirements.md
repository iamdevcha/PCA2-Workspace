# Requirements Document

## Introduction

PRP-345 is a bug found against PRP-283 (order rules). The rule (Jim on PRP-283, 10 Nov):

> "In Production and On Hold orders can still be edited, but only Customer Notes, Internal
> Notes, Customer PO, Delivery Date and Production Timeline. Items and prices stay locked.
> Shipped and Complete orders can't be edited."

Today the edit lock for an On Hold order depends on the status it was held **from**, not
on On Hold itself:

- Approved → Put on hold → Edit: fully editable (items, prices, shipping, tax, carrier,
  payment terms, owner, commission, addresses), with no locked note.
- Approved → Start production → Put on hold → Edit: only the five small edits, with the
  locked note.

Expected: every On Hold order takes only the five small edits, the same as In Production.

Ground truth checked on `staging` (backend @ fb68a25, frontend @ 34e4f19a):

- Backend `editScope(status, heldFrom)` in
  `pca-backend-v2/src/sales-orders/sales-order-rules.ts` maps On Hold to its `heldFrom`
  status: Pending/Approved → `all`, In Production → `small`. It drives both
  `permissions.canEdit` / `permissions.editLimited` (`sales-order-views.ts` `present`) and
  the save check that throws 409 `ORDER_LOCKED` (`sales-orders-commands.service.ts`).
- The frontend fixtures copy that rule in `orderEditScope`
  (`pca-frontend-v2/src/server/fixtures/sales-document-rules.ts`). The fixture order #100025
  is On Hold from Approved.
- The frontend's limited-edit form needs no new logic: it already follows
  `permissions.editLimited`. Its copy reads "This order is in production: …", which is
  wrong for an On Hold order.
- The "On Hold from Pending/Approved = full edit" rule is written down in the backend's
  `docs/api-conventions.md`, its `README.md`, the `reviseSalesOrder` OpenAPI description and
  the frontend's `schemas.ts` comments. All of these need to change.

## Requirements

### Requirement 1: On Hold orders take only the small edits

**User Story:** As staff, I want any order on hold to lock its items and prices, so that a
held order can't be changed beyond what the PRP-283 rule allows, however it got on hold.

#### Acceptance Criteria

1. WHILE an order is On Hold, whatever status it was held from, the system SHALL treat it
   as limited to the small edits (`notes`, `internalNotes`, `customerPo`, `deliveryDate`,
   `productionTimelineCode`).
2. WHEN staff with `orders.manage` read an On Hold order THEN the API SHALL return
   `permissions.canEdit = true` and `permissions.editLimited = true`.
3. WHEN a save of an On Hold order changes anything beyond the small edits (items,
   prices, shipping cost, tax rate, carrier, payment terms, garment customization, owner,
   commission, either address, or anything else outside the five fields) THEN the API
   SHALL refuse with 409 `ORDER_LOCKED` and SHALL NOT change the order or write History.
4. WHEN a save of an On Hold order changes only small-edit fields THEN the API SHALL save
   it as it does today for In Production (version bump, History entry).
5. The rules for other statuses SHALL NOT change: Pending and Approved stay fully
   editable, In Production stays limited, and Shipped, Complete and Cancelled stay
   locked (`canEdit = false`).
6. WHEN an order is released from On Hold back to Pending or Approved THEN it SHALL be
   fully editable again. This is how staff change items on a held order.

### Requirement 2: The Edit screen shows the lock for On Hold orders

**User Story:** As staff, I want the Edit screen of an On Hold order to show which fields
I can change and why, so that I'm not surprised when items and prices are locked.

#### Acceptance Criteria

1. WHEN staff click Edit on an On Hold order THEN the frontend SHALL open the limited form
   (only the five fields editable, no Add Item / Edit item / Delete item, no header
   fields outside the five), the same as for In Production. This comes from
   `permissions.editLimited`; no new branching on status in the form.
2. WHEN the limited form is shown THEN the locked notes over the Order Details card and
   over the items SHALL read correctly for both In Production and On Hold orders. They
   must not say "in production" for an order held before production.
3. WHEN a save is refused with 409 `ORDER_LOCKED` THEN the frontend's toast SHALL read
   correctly for an On Hold order as well.

### Requirement 3: Fixtures behave like the API

**User Story:** As a developer, I want the frontend fixtures to apply the same On Hold
rule, so that local runs and tests match staging.

#### Acceptance Criteria

1. WHEN the fixtures order service reads or saves an On Hold order THEN `orderEditScope`
   SHALL return `small` whatever `heldFromStatus` is, matching the backend's `editScope`.
2. WHEN fixture order #100025 (On Hold from Approved) is opened for edit THEN it SHALL
   show the limited form.

### Requirement 4: The rule is written down once and correctly

**User Story:** As a developer, I want the docs and the API contract to state the On Hold
rule as it now works, so that nobody brings back the "held from" exception.

#### Acceptance Criteria

1. The backend's `docs/api-conventions.md`, `README.md`, the `editScope` doc comment and
   the `reviseSalesOrder` OpenAPI description SHALL say: Pending and Approved take
   everything; In Production and On Hold take only the small edits; Shipped, Complete and
   Cancelled take none.
2. The frontend's `schemas.ts` (`editLimited`, `canEdit` comments), the fixtures service
   comment and `ORDER_PAGE_COPY` comments SHALL say the same.
3. WHEN the OpenAPI description changes THEN the contract SHALL be regenerated and its
   version bumped as tech steering requires. The response shapes don't change, so this
   is a minor bump (2.72.0 → 2.73.0); `contract-version.ts` allows only minor and major
   bumps.

## Cross-Cutting Requirements

- **Authorization:** unchanged. Editing still needs `orders.manage`; commission still needs
  `quotes.commission_edit`. Only the edit scope for On Hold narrows.
- **Tenant isolation:** unchanged. No new queries; the rule is a pure function of the
  order's own status.
- **Data:** no migration. `heldFromState` is still stored and still used to release a hold
  (`nextStatuses`); only `editScope` stops reading it.
- **Concurrency / idempotency:** unchanged. `expectedVersion` and `requestId` behave as
  today. A save from a tab opened before the order was put on hold gets 409
  `STALE_VERSION`. If the version matches (the order was put on hold from that tab), a
  bigger change gets 409 `ORDER_LOCKED`.
- **Performance:** N/A (pure rule change).
- **Error handling:** the existing 409 `ORDER_LOCKED` path, with its message naming the
  status ("This order is On Hold. Only … can change.").
- **Observability:** N/A. Refused saves write no History, same as today.
- **Validation zone:** none of the steering zones is touched. The contract change is a
  description-only patch, not a breaking change.

## Out of Scope

- Changing what In Production, Shipped, Complete or Cancelled orders may edit.
- Changing the status matrix (who can put on hold, release or cancel).
- Quotes' edit rules (approved quotes already take only the small edits).
- Invoices of an On Hold order (the existing "total can't drop below billed" rule stays).
- Warning staff, when they put an order on hold, that items will lock. This could be a
  follow-up; the confirm dialog copy is unchanged.

## Open Question

- **On Hold from Pending:** read literally, the PRP-283 rule ("On Hold orders can still be
  edited, but only …") limits these too, so Requirement 1 does. A Pending order isn't
  approved yet, so confirm with Jim that a held Pending order should lock its items. The
  alternative is to limit only On Hold from Approved or In Production. Either way,
  releasing the hold (Requirement 1.6) restores full editing.
