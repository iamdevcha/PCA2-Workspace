# Implementation Plan

Branches: `fix/prp-345-on-hold-order-edit-lock` in each repo, off `staging`. Commit messages
are prefixed `fix(PRP-345):`. Backend merges and releases before the frontend starts task 4
(cross-repo change order).

- [ ] 1. [backend] Make On Hold take only the small edits in `editScope`
  - [ ] 1.1 Change the rule and its callers
    - `src/sales-orders/sales-order-rules.ts`: add `'on_hold'` to `SMALL_EDITS_ONLY`, drop the
      `heldFrom` parameter from `editScope`, and rewrite its doc comment (Pending/Approved all;
      In Production/On Hold small, whatever it was held from, release the hold to edit more;
      Shipped/Complete/Cancelled none)
    - `src/sales-orders/sales-order-views.ts` `present`: `editScope(core.status)`
    - `src/sales-orders/sales-orders-commands.service.ts` revise: `editScope(stored.state)`;
      update the `// PRP-283: in production…` comment to include On Hold
    - Leave `nextStatuses` / `transition` and their `heldFrom` use untouched
    - Unit tests (`src/sales-orders/sales-order-rules.spec.ts`): rewrite the `editScope`
      cases. Pending and Approved → `all`; In Production and On Hold → `small`; Shipped,
      Complete and Cancelled → `none`. Remove the `('on_hold', 'pending'|'approved') → 'all'`
      expectations
    - _Requirements: 1.1, 1.5_

  - [ ] 1.2 Integration tests on a real database
    - `test/database/order-rules.integration.spec.ts`, in `describe('small edits in production')`:
      add "On Hold straight from Approved takes only the small edits". Create, approve and
      hold the order. Expect `permissions { canEdit: true, editLimited: true }`. A
      `deliveryDate` change saves with `status: 'on_hold'`. An item `unitPrice` change gets
      409 `ORDER_LOCKED` with "This order is On Hold. Only notes, internal notes, customer
      PO, delivery date and production timeline can change.", and a `shippingCost` change
      gets 409 `ORDER_LOCKED`. Release to Approved: expect `editLimited: false`, and a
      `shippingCost` change saves
    - Add "On Hold from Pending takes only the small edits" (create → hold → limited; a
      `shippingCost` change gets `ORDER_LOCKED`; release to Pending → full edit)
    - Check that a refused save writes no History entry and doesn't bump the version
    - Keep "still edits everything while Pending or Approved" as is (it doesn't mention On Hold)
    - _Requirements: 1.2, 1.3, 1.4, 1.6_

- [ ] 2. [backend] Contract and docs
  - [ ] 2.1 Contract description and version
    - `src/sales-orders/sales-orders.controller.ts` `reviseSalesOrder` description: "Allowed
      while the order is Pending or Approved. In Production or On Hold, whatever it was held
      from, only notes, internal notes, customer PO, delivery date and production timeline
      change (PRP-283, PRP-345; release the hold to change more; permissions.editLimited)…"
    - `src/api-docs/contract-version.ts`: `2.72.0` → `2.73.0` (check `staging` for a branch
      that already claimed it)
    - Run `env -u DATABASE_URL npm run generate:api-v2` to regenerate `openapi/api-v2.json`
    - Test: the existing contract check (`generate:api-v2` refuses a stale version) passes,
      and `npm run build` passes
    - _Requirements: 4.1, 4.3_

  - [ ] 2.2 Docs
    - `docs/api-conventions.md` orders **Updates** bullet: drop "or On Hold from one of those"
      / "or On Hold from it" and state that In Production and On Hold take only the small edits
    - `README.md` PRP-283 order-rules list: same change, plus a PRP-345 / contract 2.73.0 note
      in the style of the other contract bumps
    - Test: `npm run format:check` and `npm run lint` pass. Grep for "On Hold from" in
      `src/`, `docs/` and `README.md`: the only hits left are about releasing a hold
    - _Requirements: 4.1_

  - [ ] 2.3 Backend verification gate
    - `npm test && npm run lint && npm run format:check && npm run build`
    - `npm run test:e2e`; `npm run test:database` (needs Docker and host psql)
    - Confirm `test/sales-orders.e2e-spec.ts` passes unchanged (it mocks the conflict)
    - _Requirements: 1.1–1.6, 4.1, 4.3_

- [ ] 3. [frontend] Fixtures behave like the API
  - [ ] 3.1 Change `orderEditScope`
    - `src/server/fixtures/sales-document-rules.ts`: `orderEditScope(o: Pick<FixtureOrder, "status">)`.
      Pending/Approved → `all`; In Production/On Hold → `small`; otherwise `none`. Update its
      doc comment to cite PRP-345
    - `src/server/fixtures/order-service.ts`: update the `createFixtureOrderService` doc
      comment ("everything while Pending or Approved, only the small edits In Production or
      On Hold…")
    - Unit tests (`src/server/fixtures/order-service.test.ts`): #100025 (On Hold from
      Approved) reads `permissions { canEdit: true, editLimited: true }` (extend the existing
      expectation at the `read("100025")` check). A save changing an item or the shipping
      cost is refused with `ORDER_LOCKED`. A save changing only notes succeeds. Releasing
      to Approved gives `editLimited: false`
    - _Requirements: 3.1, 3.2_

- [ ] 4. [frontend] Contract sync, Edit screen copy and schema comments (after the backend release)
  - [ ] 4.1 Sync the contract
    - `npm run sync:api-contract` to pick up 2.73.0 in
      `src/server/api/__fixtures__/api-v2.sales-orders.json`
    - Test: `npm run typecheck` passes (no shape change expected)
    - _Requirements: 4.3_

  - [ ] 4.2 Locked notes and the `ORDER_LOCKED` toast
    - `src/features/orders/components/order-form/save-feedback.ts`: `LOCKED` reads "Once an
      order is in production or on hold, only {SMALL_EDITS} can change, and nothing once it
      ships."; `headerLimited` and `itemsLimited` become functions of
      `Pick<OrderRecord, "statusLabel">` ("This order is {statusLabel}: only … can change." /
      "This order is {statusLabel}: its items and prices can't change."); update their comments
    - `src/features/orders/components/order-form/order-form.tsx`: pass `limitedCopy` built
      from `record` (undefined when `record` is null)
    - Component tests (`src/features/orders/components/details/order-details.test.tsx`):
      - Update the In Production test to "This order is In Production: …" for both notes
      - Update the `ORDER_LOCKED` toast expectation to the new line
      - Add "an order on hold from Approved edits only the small edits, with a note saying
        so (PRP-345)": the On Hold notes are shown, Notes and Customer PO are enabled, and
        there's no Shipping Cost field and no Add Item
    - _Requirements: 2.1, 2.2, 2.3_

  - [ ] 4.3 Schema comments
    - `src/features/orders/schemas.ts`: `orderPermissionsSchema` comments. `canEdit` covers
      Pending, Approved, In Production or On Hold; `editLimited` covers In Production or On
      Hold (PRP-283, PRP-345). No zod change
    - Test: `npm run typecheck` and `npm run lint` pass
    - _Requirements: 4.2_

  - [ ] 4.4 End-to-end check
    - `e2e/orders-details.spec.ts`: add "an order on hold edits only the small edits
      (PRP-345)". Open #100025, then Actions › Edit. The note "This order is On Hold: only
      Customer Notes, Internal Notes, Customer PO, Delivery Date and Production Timeline can
      change." is visible, and there's no Add Item and no Shipping Cost. A Customer PO change
      saves
    - Confirm the existing #100025 tests (cancel, delete, Create Invoice) and
      `visual-orders.spec.ts` pass unchanged
    - _Requirements: 2.1, 2.2, 3.2_

  - [ ] 4.5 Frontend verification gate
    - `npm test && npm run typecheck && npm run lint && npm run lint:unused`
    - `npm run test:e2e` (needs Google Chrome)
    - _Requirements: 2.1–2.3, 3.1, 3.2, 4.2_

## Coverage

| Requirement | Tasks |
|---|---|
| 1.1 | 1.1, 2.3 |
| 1.2 | 1.2 |
| 1.3 | 1.2 |
| 1.4 | 1.2 |
| 1.5 | 1.1 |
| 1.6 | 1.2, 3.1 |
| 2.1 | 4.2, 4.4 |
| 2.2 | 4.2, 4.4 |
| 2.3 | 4.2 |
| 3.1 | 3.1 |
| 3.2 | 3.1, 4.4 |
| 4.1 | 2.1, 2.2 |
| 4.2 | 4.3 |
| 4.3 | 2.1, 4.1 |
