# Requirements Document

## Introduction

PRP-345 (Bug, from QA on PRP-283's "Locked order" test case). The PRP-283 order rule
(Jim, 10 Nov 2026) says: "In Production and On Hold orders can still be edited, but only
Customer Notes, Internal Notes, Customer PO, Delivery Date and Production Timeline. Items
and prices stay locked. Shipped and Complete orders can't be edited."

Today the edit lock follows the status the order was held from, not On Hold itself:

- Backend `editScope(status, heldFrom)` (`pca-backend-v2/src/sales-orders/sales-order-rules.ts`)
  maps On Hold to `heldFrom`. An order held from Pending or Approved gets `all`, so it is
  fully editable (items, prices, shipping, tax, carrier, terms, owner, commission,
  addresses). Only an order held from In Production gets `small`.
- The frontend fixtures copy this in `orderEditScope`
  (`pca-frontend-v2/src/server/fixtures/sales-document-rules.ts`), and the Edit screen's
  locked notes say "This order is in production…" even when the order is On Hold.

This fix makes On Hold take only the small edits, whatever it was held from, and makes the
Edit screen say so. It spans both repos (backend rule + contract text, frontend fixtures +
copy).

## Requirements

### Requirement 1: On Hold takes only the small edits (backend)

**User Story:** As an Org Administrator or Sales member, I want an On Hold order's items
and prices locked, whatever status it was held from, so that a held order can't be
repriced or re-scoped behind the PRP-283 rule.

#### Acceptance Criteria

1. WHEN an order is On Hold THEN the API SHALL treat its edit scope as `small`,
   regardless of `heldFromStatus` (Pending, Approved or In Production).
2. WHEN an On Hold order is read THEN the API SHALL return
   `permissions.canEdit: true` (for a member who can manage orders) and
   `permissions.editLimited: true`.
3. WHEN a revise of an On Hold order changes only Customer Notes, Internal Notes,
   Customer PO, Delivery Date and/or Production Timeline THEN the API SHALL save it,
   keep the status On Hold, and write one History entry.
4. IF a revise of an On Hold order changes anything else (an item, a price, shipping
   cost, tax rate, carrier, payment terms, garment customization, owner, commission, or
   an address) THEN the API SHALL refuse it with 409 `ORDER_LOCKED` and the message
   "This order is On Hold. Only notes, internal notes, customer PO, delivery date and
   production timeline can change.", write no History entry, and not change the
   order's version.
5. WHEN an On Hold order is released back to Pending or Approved THEN the API SHALL
   allow full edits again (`editLimited: false`); released back to In Production, only
   the small edits.
6. The existing scopes SHALL stay as they are: Pending and Approved `all`; In
   Production `small`; Shipped, Complete and Cancelled `none`.
7. Hold, release and cancel moves (`nextStatuses`, `transition`) SHALL keep using
   `heldFromStatus` unchanged.

### Requirement 2: The Edit screen says On Hold (frontend)

**User Story:** As a staff member editing an On Hold order, I want the Edit screen to
show only the fields I can change, with a note naming the order's real status, so that I
know why items and prices are locked.

#### Acceptance Criteria

1. WHEN a member opens Edit on an order with `permissions.editLimited: true` THEN the
   Edit screen SHALL show only the small-edit fields enabled, hide Add Item, Edit item,
   Delete item and Shipping Cost, and show the locked notes. (This already follows
   `editLimited`; it must hold for On Hold too.)
2. WHEN the locked notes show THEN they SHALL name the order's current status, e.g.
   "This order is On Hold: only Customer Notes, Internal Notes, Customer PO, Delivery
   Date and Production Timeline can change." and "This order is On Hold: its items and
   prices can't change." (In Production reads "This order is In Production: …").
3. WHEN a save is refused with `ORDER_LOCKED` THEN the toast SHALL say the rule covers
   orders in production or on hold, and nothing once they ship.

### Requirement 3: Fixtures behave like the API (frontend)

**User Story:** As a frontend developer working on fixtures, I want the fixture order
service to apply the same On Hold rule as the API, so that local previews and tests
match staging.

#### Acceptance Criteria

1. WHEN a fixture order is On Hold THEN `orderEditScope` SHALL return `small`, whatever
   `heldFromStatus` is.
2. WHEN fixture order #100025 (On Hold from Approved) is read THEN it SHALL return
   `permissions { canEdit: true, editLimited: true }`; a save changing an item or the
   shipping cost SHALL be refused with `ORDER_LOCKED`; a notes-only save SHALL succeed.

### Requirement 4: Contract and docs stay in step

**User Story:** As a developer on either repo, I want the API contract and docs to state
the On Hold rule, so that both apps and future specs follow one rule.

#### Acceptance Criteria

1. WHEN the backend change ships THEN the `reviseSalesOrder` OpenAPI description,
   `docs/api-conventions.md` and the backend README order-rules list SHALL say In
   Production and On Hold take only the small edits (whatever On Hold was held from).
2. The frontend's `orderPermissionsSchema` comments SHALL say `editLimited` covers In
   Production or On Hold.
3. The OpenAPI contract version SHALL be bumped (minor: description change only, no
   shape change), noted in the backend README, and synced into the frontend with
   `npm run sync:api-contract`.

## Cross-Cutting Requirements

- **Security / authorization:** No change to permissions. `canEdit` still requires the
  member to manage orders; the backend enforces the lock on save (`ORDER_LOCKED`), and the
  frontend hiding fields is never the control.
- **Data isolation:** N/A. No new queries; the existing RLS-scoped order read/write is
  reused.
- **Performance:** N/A. A pure rule change, no extra reads.
- **Error handling:** Reuses 409 `ORDER_LOCKED` and the frontend's existing conflict
  mapping. A refused save leaves the order, its version and its History untouched.
- **Observability:** N/A beyond the existing audit + History on a successful save.
- **Validation zone:** Touches order money fields (items, prices, shipping) by *locking*
  them. Not a payments change, but flag for human review since it changes what an order
  edit can do.

## Out of Scope

- Changing which statuses can be held, released or cancelled.
- Existing On Hold orders that were already edited before this fix (no data repair).
- Shipped / Complete / Cancelled behaviour (already `none`).
- The set of small-edit fields itself (`SMALL_EDIT_FIELDS` / `SMALL_EDITS`).
- Quote and invoice edit rules.
