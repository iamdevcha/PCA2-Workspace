# Implementation Plan

Work is in `pca-backend-v2` on branch `PRP-340`, then a fixture sync in `pca-frontend-v2`
on branch `PRP-340`. No migration.
Verification per backend task: the named Jest files, then `npm run lint`.
Before the backend PR: `npm test && npm run lint && npm run format:check && npm run build`
and `npm run test:database` (Docker + host psql).
Before the frontend PR: `npm test && npm run typecheck && npm run lint && npm run lint:unused`.

Validation zone: this reads payments (payments and money zone). No payment, invoice or
cancel rule changes, but the PR needs a human reviewer's sign-off before merge.

- [x] 1. Card wording in `cancelRefusal`
  - In `src/sales-orders/sales-order-rules.ts`, add a 4th parameter `cardPaid: boolean`
    with the doc comment from the design ("Stripe took one of them: it can't be deleted,
    so nothing staff do now unblocks the cancel (PRP-340)")
  - When money is paid and `cardPaid` is true, the steps are
    `It was paid by card through Stripe, and card payments can't be deleted or refunded in the app yet.`
    (whether or not there are invoices). All other branches stay exactly as they are
  - Extend the JSDoc above `NO_REFUNDS` with one line on card payments
  - Update both callers to pass `false` for now (`sales-order-views.ts:141`,
    `sales-orders-commands.service.ts:~1086`), so this task builds on its own
  - Unit tests (`src/sales-orders/sales-order-rules.spec.ts` › "cancelling an order (PRP-283)"):
    - card with an invoice: `"Order #100141 has Invoice #100024 and $1,318.98 in payments, so it can't be cancelled. It was paid by card through Stripe, and card payments can't be deleted or refunded in the app yet."`
    - card with no invoice: `"Order #100142 has $250.00 in payments, so it can't be cancelled. It was paid by card through Stripe, …"`
    - the card text contains neither "Delete" nor "void"
    - `cardPaid: true` with `'0.00'` and no invoices returns null; with an invoice and
      `'0.00'` it is still "Void its invoices first."
    - the existing three cases pass unchanged with `cardPaid: false`
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [x] 2. Find out whether Stripe took a counted payment
  - [x] 2.1 Add `PaymentStore.hasProviderPayment`
    - In `src/finance/payment-store.ts`, next to `credits`: `hasProviderPayment(tx,
      organizationId, type: 'quote' | 'order', documentId): Promise<boolean>`, with the
      doc comment from the design
    - `SELECT EXISTS (...) AS found` over `finance.payments p` with
      `p.organization_id = …`, `p.state = 'completed'`, `p.archived_at IS NULL`,
      `p.provider IS NOT NULL` and `documentScopeSql('p', organizationId, type,
      documentId, COUNTED)`, the same scope as `credits`
    - Test: covered by the integration test in 2.3 (store SQL is tested against real PG
      here, not mocked)
    - _Requirements: 1.1, Cross-cutting data isolation, performance_

  - [x] 2.2 Pass it to `cancelRefusal` from both callers
    - `SalesOrderViews` (`src/sales-orders/sales-order-views.ts`): only when
      `nextStatuses(...)` includes `'cancelled'`, await
      `this.payments.hasProviderPayment(tx, organizationId, 'order', order.id)` and pass it
      as `cardPaid`. Keep the existing ternary so other reads skip the query
    - `SalesOrdersCommands.assertCancellable`
      (`src/sales-orders/sales-orders-commands.service.ts`): call it in the same
      transaction (the order is already locked) and pass it. Add a line to the JSDoc about
      card payments
    - Unit tests: update any mocked `payments` object in the views and commands spec files
      so it has `hasProviderPayment` (default `false`). Add one view-level case where it
      returns `true` and `cancelBlocked` has the card wording, if those specs already cover
      `cancelBlocked`
    - _Requirements: 1.1, 1.2, 2.1, 2.2_

  - [x] 2.3 DB integration test for a Stripe-paid order
    - In `test/database/order-rules.integration.spec.ts` › "cancelling an order with money
      on it", add "refuses with the card reason while Stripe took a payment on it":
      - create an order and an invoice, then insert a completed Stripe payment on the
        order with the `admin` client. The row must satisfy `payments_provider_ck` and
        `payments_provider_method_ck`: `provider 'stripe'`, `provider_session_id 'cs_test_prp340'`,
        `created_by_membership_id NULL`, `state 'completed'`, `method 'card'`. Copy the
        other required columns from `payment-method-migration.integration.spec.ts:~52`
      - expect `readOrder(...).cancelBlocked` and the 409 `ORDER_NOT_CANCELLABLE` message
        both to equal the card wording, with the right invoice number and total
      - add a hand-recorded payment as well (`pay(...)`): still the card wording
    - Keep the two existing tests and their strings unchanged (recorded by hand)
    - Run: `npm run test:database -- order-rules`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, Cross-cutting data isolation_

- [x] 3. Contract, docs and generated files
  - In `src/sales-orders/sales-order.contracts.ts`, set the `cancelBlocked` example to the
    card wording (Order #100142 / Invoice #100025 / $1,349.81). Add "a payment taken by
    card through Stripe holds it until refunds (PRP-208)" to the description
  - Bump `API_CONTRACT_VERSION` in `src/api-docs/contract-version.ts` to `2.73.1`. If
    staging has moved on, take the next free patch
  - `npm run generate:api-v2` to regenerate `openapi/api-v2.json` and `api-v2.d.ts`
  - README (~line 410, PRP-283 rules): replace "void its invoices and delete its payments
    first, as there are no refunds yet" with the split: payments recorded by hand can be
    deleted, but a payment Stripe took can't, so an order paid by card isn't cancelled
    until refunds (PRP-208). Note "(PRP-340, contract 2.73.1)"
  - Tests: `src/api-docs/openapi-drift.spec.ts` and `api-docs.service.spec.ts` pass. Run
    the full backend suite listed at the top
  - _Requirements: 3.1, 3.2_

- [ ] 4. Frontend fixture sync (`pca-frontend-v2`, after the backend contract is merged)
  - `npm run sync:api-contract` to refresh `src/server/api/__fixtures__/api-v2.sales-orders.json`
    and `api-v2.quotes.json`. Check that the diff is only the version and the
    `cancelBlocked` example and description
  - No code change. Existing tests assert only the invoices-only text, which is unchanged
  - Tests: `npm test && npm run typecheck && npm run lint && npm run lint:unused`
  - _Requirements: 3.3_

## Coverage

| Requirement | Tasks |
|-------------|-------|
| 1.1-1.3 card wording, no delete/void | 1, 2.1, 2.2, 2.3 |
| 1.4-1.6 unchanged cases | 1, 2.3 |
| 2.1-2.2 same text in detail and 409 | 2.2, 2.3 |
| 3.1-3.2 contract and README | 3 |
| 3.3 frontend fixtures | 4 |
| Cross-cutting isolation and performance | 2.1, 2.2, 2.3 |
