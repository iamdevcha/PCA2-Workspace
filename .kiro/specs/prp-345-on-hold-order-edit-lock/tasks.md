# Implementation Plan

Branches: `fix/prp-345-on-hold-order-edit-lock` in each repo, off `staging` (both repos
currently sit on a local `PRP-345` branch at `staging`; rename or recreate it). Commit
messages are prefixed `fix(PRP-345):`. Backend merges and releases before the frontend
starts task 5 (cross-repo change order).

- [x] 1. [backend] On Hold takes only the small edits in `editScope`
  - [x] 1.1 Change the rule and its callers
    - `src/sales-orders/sales-order-rules.ts`: add `'on_hold'` to `SMALL_EDITS_ONLY`, drop
      the `heldFrom` parameter from `editScope` (`editScope(status)`), rewrite its doc
      comment (Pending/Approved all; In Production/On Hold small, whatever it was held
      from, release the hold to edit more; Shipped/Complete/Cancelled none)
    - `src/sales-orders/sales-order-views.ts` `present`: `editScope(core.status)`
    - `src/sales-orders/sales-orders-commands.service.ts` revise: `editScope(stored.state)`;
      update the method doc comment (~L643-645) and the `// PRP-283: in production…`
      comment to include On Hold
    - Leave `nextStatuses` / `transition` and their `heldFrom` use untouched
    - Unit tests (`src/sales-orders/sales-order-rules.spec.ts`): rewrite the `editScope`
      cases for one argument. Pending and Approved → `all`; In Production and On Hold →
      `small`; Shipped, Complete and Cancelled → `none`. Remove the
      `('on_hold', 'pending'|'approved') → 'all'` expectations; keep the transition tests
    - _Requirements: 1.1, 1.6, 1.7_

  - [x] 1.2 Integration tests on a real database
    - `test/database/order-rules.integration.spec.ts`, in `describe('small edits in production')`:
      add "On Hold straight from Approved takes only the small edits (PRP-345)". Create,
      approve and hold the order. Expect `permissions { canEdit: true, editLimited: true }`.
      A `deliveryDate` change saves with `status: 'on_hold'` and one History entry. An
      item `unitPrice` change gets 409 `ORDER_LOCKED` with "This order is On Hold. Only
      notes, internal notes, customer PO, delivery date and production timeline can
      change."; a `shippingCost` change gets 409 `ORDER_LOCKED`. Neither writes History
      or bumps `rowVersion`. Release to Approved: `editLimited: false`, a `shippingCost`
      change saves
    - Add "On Hold from Pending takes only the small edits (PRP-345)": create → hold →
      limited; a `shippingCost` change gets `ORDER_LOCKED`; release to Pending → full edit
    - Keep the existing In Production / On Hold-from-it test and "still edits everything
      while Pending or Approved" as they are
    - _Requirements: 1.2, 1.3, 1.4, 1.5_

- [x] 2. [backend] Contract text and version
  - [x] 2.1 Descriptions and version bump
    - `src/sales-orders/sales-order.contracts.ts` `SalesOrderPermissionsDto`: `canEdit` and
      `editLimited` descriptions per design.md (In Production or On Hold, whatever it was
      held from; release the hold to change more)
    - `src/sales-orders/sales-orders.controller.ts` `reviseSalesOrder` description: same
      rule, cite PRP-283 and PRP-345
    - `src/api-docs/contract-version.ts`: `2.73.0` → `2.74.0` (check `origin/staging`
      first; take the next free minor if 2.74.0 is claimed)
    - Regenerate: `env -u DATABASE_URL npm run generate:api-v2`
    - Test: the contract check (`generate:api-v2` refuses a stale version) passes, and
      `npm run build` passes
    - _Requirements: 4.1, 4.3_

  - [x] 2.2 Docs
    - `docs/api-conventions.md` (~L781) orders **Updates** bullet: drop "or On Hold from
      one of those" / "or On Hold from it"; state In Production and On Hold take only the
      small edits
    - `README.md` (~L414) PRP-283 order-rules list: same change, plus a PRP-345 / contract
      2.74.0 note in the style of the other contract bumps
    - Test: `npm run format:check` and `npm run lint` pass. `grep -rn "On Hold from" src docs README.md`
      leaves only hits about releasing a hold
    - _Requirements: 4.1, 4.3_

  - [x] 2.3 Backend verification gate
    - `npm test && npm run lint && npm run format:check && npm run build`
    - `npm run test:e2e`; `npm run test:database` (needs Docker and host psql)
    - Confirm `test/sales-orders.e2e-spec.ts` passes unchanged
    - _Requirements: 1.1-1.7, 4.1, 4.3_

- [x] 3. [frontend] Fixtures behave like the API
  - [x] 3.1 Change `orderEditScope`
    - `src/server/fixtures/sales-document-rules.ts`: `orderEditScope(o: Pick<FixtureOrder, "status">)`.
      Pending/Approved → `all`; In Production/On Hold → `small`; otherwise `none`. Doc
      comment cites PRP-345
    - `src/server/fixtures/order-service.ts`: update the `createFixtureOrderService` doc
      comment if it describes the old rule; callers (~L237, 238, 445) stay as they are
    - Unit tests (`src/server/fixtures/order-service.test.ts`): extend the `read("100025")`
      expectation (~L155) to `permissions { canEdit: true, editLimited: true }`. Add: a
      save of #100025 changing an item price or the shipping cost is refused with
      `ORDER_LOCKED`; a notes-only save succeeds and stays On Hold; after release to
      Approved, `editLimited: false`. Fix any existing test that edits #100025 expecting
      full edits (switch it to a Pending/Approved order)
    - _Requirements: 3.1, 3.2_

- [x] 4. [frontend] Edit screen copy and schema comments
  - [x] 4.1 Locked notes and the `ORDER_LOCKED` toast
    - `src/features/orders/components/order-form/save-feedback.ts`: `LOCKED` reads "Once
      an order is in production or on hold, only {SMALL_EDITS} can change, and nothing
      once it ships."; `headerLimited` and `itemsLimited` become functions of
      `Pick<OrderRecord, "statusLabel">` ("This order is {statusLabel}: only … can
      change." / "This order is {statusLabel}: its items and prices can't change.");
      update their comments
    - `src/features/orders/components/order-form/order-form.tsx` (~L72): build
      `limitedCopy` from `record` (`undefined` when `record` is null); confirm the
      shared form's `limitedCopy` prop is optional
    - Component tests (`src/features/orders/components/details/order-details.test.tsx`):
      - Update the In Production test (~L332-336) to "This order is In Production: …" for
        both notes
      - Update the `ORDER_LOCKED` toast expectation (~L328) to the new line
      - Add "an order on hold from Approved edits only the small edits, with a note saying
        so (PRP-345)" on #100025: both On Hold notes shown, Notes and Customer PO enabled,
        no Shipping Cost field and no Add Item
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 4.2 Schema comments
    - `src/features/orders/schemas.ts` (~L90): `editLimited` covers In Production or On
      Hold (PRP-283, PRP-345); update the `canEdit` / block comment above if it lists
      statuses. No zod change
    - Test: `npm run typecheck` and `npm run lint` pass
    - _Requirements: 4.2_

  - [x] 4.3 End-to-end check
    - `e2e/orders-details.spec.ts`: add "an order on hold takes only the small edits
      (PRP-345)" next to the PRP-283 test (~L282). Open #100025, Actions › Edit. The note
      "This order is On Hold: only Customer Notes, Internal Notes, Customer PO, Delivery
      Date and Production Timeline can change." is visible, there's no Add Item and no
      Shipping Cost, and a Customer PO change saves
    - Update the PRP-283 In Production test's note text if it asserts it
    - Confirm the existing #100025 tests (cancel, delete, Create Invoice) and
      `visual-orders.spec.ts` pass; update a baseline only if it shows #100025's Edit screen
    - _Requirements: 2.1, 2.2, 3.2_

- [ ] 5. [frontend] Contract sync and verification gate (after the backend release)
  - [ ] 5.1 Sync the contract
    - `npm run sync:api-contract` to pick up 2.74.0 in
      `src/server/api/__fixtures__/api-v2.sales-orders.json`
    - Test: `npm run typecheck` passes (no shape change expected)
    - _Requirements: 4.3_

  - [ ] 5.2 Frontend verification gate
    - `npm test && npm run typecheck && npm run lint && npm run lint:unused`
    - `npm run test:e2e` (needs Google Chrome)
    - _Requirements: 2.1-2.3, 3.1, 3.2, 4.2, 4.3_

## Coverage

| Requirement | Tasks |
|---|---|
| 1.1 | 1.1, 2.3 |
| 1.2 | 1.2 |
| 1.3 | 1.2 |
| 1.4 | 1.2 |
| 1.5 | 1.2 |
| 1.6 | 1.1 |
| 1.7 | 1.1 |
| 2.1 | 4.1, 4.3 |
| 2.2 | 4.1, 4.3 |
| 2.3 | 4.1 |
| 3.1 | 3.1 |
| 3.2 | 3.1, 4.3 |
| 4.1 | 2.1, 2.2 |
| 4.2 | 4.2 |
| 4.3 | 2.1, 2.2, 5.1 |
