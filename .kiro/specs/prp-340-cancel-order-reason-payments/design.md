# Design Document

## Overview

The Cancel order reason is built in one place, `cancelRefusal`
(`pca-backend-v2/src/sales-orders/sales-order-rules.ts`). It only gets a total, so it can't
tell whether the money was taken by Stripe. The fix:

1. Ask the payment store one more question: did Stripe take any completed payment counted
   toward this order? The scope is the same as `credits` (the quote, the order and its
   live invoices).
2. Pass that to `cancelRefusal`. When it's true, the reason says the order was paid by card
   and can't be cancelled until refunds are in the app. It doesn't mention deleting or
   voiding.
3. Every other case keeps today's text.

Backend only, apart from syncing the API description into the frontend's fixtures. The
frontend shows `cancelBlocked` and the 409 message as it gets them.

All work is on the `PRP-340` branches (both at `origin/staging`).

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|----------|---------|----------------|-----|
| 1 | How the rule finds out a Stripe payment is involved | (a) Add a field to `DocumentCredits` / `credits()` (b) A new `PaymentStore.hasProviderPayment` query (c) Read the ledger rows and check `provider` | **(b)** | `DocumentCredits` has 11 call sites, plus `NO_CREDITS` and test fixtures, so (a) touches a lot for one boolean. (c) loads every row. (b) is one `EXISTS` query with the same scope SQL `credits` uses (`documentScopeSql` + `COUNTED`), so the two can't disagree on what counts. |
| 2 | The card wording | (a) The ticket's: "…Void its invoices first. Paid orders can't be cancelled until refunds are in the app (PRP-208)." (b) Card only, no void step, no ticket number | **(b)** | Voiding invoices doesn't unblock a card-paid order, so the void step would have staff void for nothing. Staff shouldn't see ticket numbers. Approved in requirements 1.2-1.3. |
| 3 | Mixed payments (card + recorded by hand) | (a) Card wording (b) Name both | **(a)** | Deleting the hand-recorded ones still leaves the order blocked. One sentence that's true beats two steps that don't finish the job. |
| 4 | `cancelRefusal` signature | (a) A positional `cardPaid: boolean` (b) Widen `credited` to `{ total, byCard }` | **(a)** | It's a pure function with two callers and tests. One more positional boolean, with a doc comment, is the smallest change. |
| 5 | Contract version | 2.73.1 (patch) vs 2.74.0 (minor) | **2.73.1** | Only an example and a description change. No new field or shape. The repo uses patch bumps for that (2.71.1, 2.71.2). `generate:api-v2` won't write a changed contract under the same version. |

## Architecture

```mermaid
graph TD
  V[SalesOrderViews.detail] --> C[PaymentStore.credits]
  V --> B[PaymentStore.billing]
  V --> H[PaymentStore.hasProviderPayment  NEW]
  K[SalesOrdersCommands.assertCancellable] --> C
  K --> B
  K --> H
  V --> R[cancelRefusal order, billing, credited, cardPaid]
  K --> R
  R --> D[detail.cancelBlocked]
  R --> E[409 ORDER_NOT_CANCELLABLE publicMessage]
  D --> F[Frontend: note under Cancel order]
```

The view and the command already call `credits` and `billing` inside the same transaction.
The new query goes next to them. In the command the order row is locked, so payments
can't change between the check and the message.

## Components and Interfaces

### `PaymentStore.hasProviderPayment` (new) in `src/finance/payment-store.ts`

```ts
/**
 * Whether a payment processor (Stripe) took any live completed payment counted on
 * the document: same scope as `credits` (an order: its quote's, its own and its
 * live non-void invoices'). Such payments can't be deleted (PROVIDER_PAYMENT_LOCKED),
 * so they hold a cancel until refunds (PRP-208, PRP-340).
 */
async hasProviderPayment(
  tx: Tx,
  organizationId: string,
  type: 'quote' | 'order',
  documentId: string,
): Promise<boolean>
```

SQL:

```sql
SELECT EXISTS (
  SELECT 1 FROM finance.payments p
  WHERE p.organization_id = $org::uuid AND p.state = 'completed' AND p.archived_at IS NULL
    AND p.provider IS NOT NULL
    AND <documentScopeSql('p', org, type, documentId, COUNTED)>
) AS found
```

- It uses the same `COUNTED` scope as `credits`, so a Stripe payment on a voided invoice
  doesn't count, just as its amount doesn't.
- Only `type` `'order'` is needed now. Taking `'quote' | 'order'` keeps the API like
  `credits` without adding the invoice-application join that `credits` needs for invoices.
- Tenant-scoped like every store query: the `organization_id` filter plus the RLS context
  of `tx`.

### `cancelRefusal` (changed) in `src/sales-orders/sales-order-rules.ts`

```ts
export function cancelRefusal(
  orderNumber: string,
  billing: OrderBilling,
  /** Completed payments and rebates on the job: its quote, itself and its invoices. */
  credited: string,
  /** Stripe took one of them: it can't be deleted, so nothing staff do now unblocks the cancel (PRP-340). */
  cardPaid: boolean,
): string | null
```

| invoices | paid > 0 | cardPaid | steps sentence |
|----------|----------|----------|----------------|
| none | no | – | (null, cancel allowed) |
| yes | no | – | `Void its invoices first.` (unchanged) |
| any | yes | **yes** | `It was paid by card through Stripe, and card payments can't be deleted or refunded in the app yet.` **(new)** |
| none | yes | no | `Delete the payments recorded on the order or its quote first; refunds aren't in the app yet.` (unchanged) |
| yes | yes | no | `Delete its payments and void its invoices first; refunds aren't in the app yet.` (unchanged) |

The opening `Order #N has {has}, so it can't be cancelled.` is unchanged. A `cardPaid` of
true with `credited` 0 can't happen (a Stripe payment is completed and positive). If it
did, `paid` would be false and the function would act as today. It never shows the card
sentence without money.

Full example (the ticket's order):
> Order #100141 has Invoice #100024 and $1,318.98 in payments, so it can't be cancelled.
> It was paid by card through Stripe, and card payments can't be deleted or refunded in
> the app yet.

### Callers

- `SalesOrderViews` (`sales-order-views.ts:~63-141`): call `hasProviderPayment(tx, org,
  'order', order.id)` and pass it in. Run it only when Cancelled is a next status, the
  same condition that already guards `cancelRefusal`, so other order reads pay nothing.
- `SalesOrdersCommands.assertCancellable` (`sales-orders-commands.service.ts:~1076`): call
  it and pass it in. The JSDoc gets a line about card payments.

## Integration Points

- **Depends on:** `PaymentStore.credits` / `billing` (PRP-92, PRP-283), and the meaning of
  `finance.payments.provider` (PRP-213). That rule is: non-null means Stripe recorded it,
  and then `created_by_membership_id IS NULL`, `state = 'completed'` and `method = 'card'`
  (`payments_provider_ck`, `payments_provider_method_ck`). The delete lock is
  `PROVIDER_PAYMENT_LOCKED` in `payments-commands.service.ts`, and `canDelete` is in
  `payment-views.ts:120`.
- **Exposes (unchanged shapes):** `SalesOrderDetailDto.cancelBlocked: string | null` and
  409 `ORDER_NOT_CANCELLABLE { publicMessage }`. Only the text changes.
- **Contract:** `API_CONTRACT_VERSION` goes from `2.73.0` to `2.73.1`. In the
  `cancelBlocked` `@ApiProperty`, the example becomes the card wording and the description
  gains "a card payment taken through Stripe holds it until refunds (PRP-208)".
- **Frontend:** `npm run sync:api-contract` refreshes
  `src/server/api/__fixtures__/api-v2.*.json`. No code change. Its tests only assert the
  invoices-only text, which is unchanged.
- **Other specs:** PRP-345 and PRP-347 are merged. Whichever PR merges second has to
  rebase the contract version. If another branch takes 2.73.1 first, take the next patch.

## Data Models

No schema change. The query reads `finance.payments.provider`, `state`, `archived_at` and
the document FK columns that `documentScopeSql` uses. All of them already exist and are
indexed by organization.

## Security Considerations

- **Authorization:** No change. `cancelBlocked` is read under the order-detail permission,
  and the cancel under the status-change permission. The reason doesn't show payment
  numbers, methods or amounts beyond the total it shows today. "Paid by card through
  Stripe" is already visible on the order's Payments panel to the same users.
- **Tenant isolation:** `organization_id` filter plus RLS on the `finance` schema, the same
  as `credits`. The integration test runs as a tenant through `inTenant`.
- **Validation zone:** This reads payments (payments and money zone). No payment, invoice
  or cancel rule changes. The PR needs human sign-off.

## Migration & Rollout

- No DB migration.
- Backward compatible. The field shapes are unchanged, and the frontend shows any string
  it gets. The order of release doesn't matter, but steering still says backend first,
  then the frontend fixture sync.
- Rollback: revert the backend commit. The fixture sync can stay. It's an example string.

## Error Handling

- The 409 code, status and body shape stay the same.
- `hasProviderPayment` runs in the caller's transaction. A DB error fails the read or the
  cancel the way a `credits` error does today (500 through the existing filter). No new
  failure mode.

## Testing Strategy

- **Unit** (`sales-order-rules.spec.ts` › "cancelling an order (PRP-283)"):
  - every row of the table above, including card with invoices, card without invoices,
    and the unchanged cases with `cardPaid: false`;
  - `cardPaid: true` with `credited` `'0.00'` and no invoices still returns null;
  - the card text never contains "Delete" or "void".
- **DB integration** (`test/database/order-rules.integration.spec.ts` › "cancelling an
  order with money on it"):
  - add a test that puts a Stripe-recorded payment on the order (or its quote), then
    checks `cancelBlocked` and the 409 message both give the card wording.
    The row must satisfy `payments_provider_ck`: `provider 'stripe'`, a `cs_…` session id,
    `created_by_membership_id NULL`, `state 'completed'`, `method 'card'`. Insert it with the
    `admin` client the suite already has (see the shape asserted in
    `stripe-payments.integration.spec.ts:~688`);
  - existing tests keep their current strings (cases recorded by hand).
- **Store**: the integration test covers `hasProviderPayment`. No mocked-SQL unit test.
- **Contract:** `openapi-drift.spec.ts` and `api-docs.service.spec.ts` pass after
  `npm run generate:api-v2` with the bumped version.
- **Frontend:** `npm test && npm run typecheck` after the fixture sync. No new tests.

## Follow-up (not in this spec)

The Void invoice refusal has the same bug: "This invoice has 1 payment, so it can't be
voided. Delete it first." (`invoices-commands.service.ts:803`). It's wrong when that
payment was taken by Stripe. That's worth its own ticket so PRP-340 stays scoped to the
Cancel order reason.

## Gotchas

- (Found in execution) Sales orders don't call `PaymentStore` directly. They read payments
  through the `DocumentPayments` port (`src/sales-documents/document-payments.ts`), which
  finance's `Receivables` registers on start. So `hasProviderPayment` is added in three
  places: `DocumentCreditsReader` and `DocumentPayments` (`false` with no reader), then
  `Receivables` passes it to `PaymentStore`. Test fakes of the reader
  (`document-ledger.spec.ts`) need the method too.
- (Found in execution) `npm run test:database` needs a host `psql`. Without one, every test
  fails with `spawn psql ENOENT` before running. Install `libpq`, or put a stand-in for
  `psql` on PATH that runs psql in `postgres:17-alpine`.
- (Found in execution) The frontend's `sync:api-contract` downloads the contract from the
  backend's Apply Release artifact. Task 4 can only run after the backend is released.

- `credited` includes rebates. Rebates are always recorded by hand (`provider` NULL), so
  they never make `cardPaid` true.
- A Stripe payment counts only while `state = 'completed'`. The CHECK constraint forces
  that, but keep the `state` filter so the scope reads the same as `credits`.
- Run the new query only when Cancelled is a next status, or every order detail read pays
  for it.
- An invoice with its own live payments can't be voided (`invoices-commands.service.ts:803`),
  so a Stripe payment on a voided invoice can't happen. The `COUNTED` scope is still reused
  for consistency, not for that case.
- The README rule at line ~410 says "delete its payments first". Update it to the
  card/hand-recorded split, or the next change will bring the wrong text back.
