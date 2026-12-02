# Requirements Document

## Introduction

PRP-340 (bug, found by QA automation `order-rules.spec.ts` › "Cancel an order - Refused when
money is involved", against PRP-283 cancel rules). On staging, Order #100141 has
Invoice #100024 and two completed **Stripe** card payments. The greyed-out **Cancel order**
action gives this reason:

> Order #100141 has Invoice #100024 and $1,318.98 in payments, so it can't be cancelled.
> Delete its payments and void its invoices first; refunds aren't in the app yet.

Stripe payments can't be deleted (409 `PROVIDER_PAYMENT_LOCKED`, Delete greyed out). The
reason sends staff looking for an action that doesn't exist. It also hides the fact that an
order paid by card can't be cancelled at all until refunds ship (PRP-208).

Ground truth checked in `pca-backend-v2` (branch `PRP-340`, no commits of its own yet, same
as `origin/staging` @ 3e1d0bb):

- The reason is built by one function, `cancelRefusal` in
  `src/sales-orders/sales-order-rules.ts` (lines 160-188). It is used in two places:
  - the order detail's `cancelBlocked` (`sales-order-views.ts:141`), which the frontend
    shows under Cancel order;
  - the 409 `ORDER_NOT_CANCELLABLE` body (`sales-orders-commands.service.ts:1086`).
- It only gets a total (`credited` = completed payments + rebates on the quote, the order
  and its live invoices, from `PaymentStore.credits`). It can't tell a Stripe payment from
  one recorded by hand.
- **The ticket says no payment can be deleted. The code says otherwise.**
  `deletePayment` exists, and `canDelete = access.canManage && payment.provider === null`
  (`src/finance/payment-views.ts:120`). Payments and rebates recorded by hand can be
  deleted. Only payments Stripe took (`provider` set) are locked. So "Delete its payments"
  is wrong only when a Stripe payment is among them.
- The frontend has no copy of this text. It shows `cancelBlocked` as the backend sends it.
  Its only copies are the OpenAPI fixtures under `src/server/api/__fixtures__/`.

## Requirements

### Requirement 1: The reason only names steps staff can take

**User Story:** As staff, I want the Cancel order reason to tell me what I can actually do,
so that I don't go looking for a Delete that doesn't exist.

#### Acceptance Criteria

1. IF any completed payment counted toward the order (on its quote, the order or its live
   invoices) was taken by Stripe THEN the reason SHALL NOT tell staff to delete payments.
2. IF any counted payment was taken by Stripe THEN the reason SHALL say the order was paid
   by card and can't be cancelled until refunds are in the app. Example:
   "Order #100141 has Invoice #100024 and $1,318.98 in payments, so it can't be cancelled.
   It was paid by card through Stripe, and card payments can't be deleted or refunded in
   the app yet."
3. IF any counted payment was taken by Stripe THEN the reason SHALL NOT tell staff to void
   the order's invoices. Voiding them would not make the order cancellable.
4. IF every counted payment and rebate was recorded by hand THEN the reason SHALL stay as
   it is today, including "Delete its payments…" and "Delete the payments recorded on the
   order or its quote first…". Those steps are possible and do unblock the cancel.
5. WHEN the order has live invoices and nothing paid THEN the reason SHALL stay
   "…so it can't be cancelled. Void its invoices first."
6. The opening "Order #N has … so it can't be cancelled." SHALL stay the same in every case
   (invoice list and total in payments).

### Requirement 2: The same reason everywhere

**User Story:** As staff, I want the note under Cancel order and the error from a refused
cancel to agree, so that I'm not told two different things.

#### Acceptance Criteria

1. The order detail's `cancelBlocked` and the 409 `ORDER_NOT_CANCELLABLE` message SHALL
   come from the same function and read the same for the same order.
2. WHEN a Stripe payment counted toward the order is completed (or a hand-recorded one is
   deleted) THEN the next order read SHALL give the reason for the new state.

### Requirement 3: Docs and contract examples match

**User Story:** As a developer, I want the API docs and the README to describe the
real rule, so that the next change doesn't bring the wrong wording back.

#### Acceptance Criteria

1. The `cancelBlocked` example and description in `sales-order.contracts.ts` SHALL match
   the new wording. `openapi/api-v2.json` and `api-v2.d.ts` SHALL be regenerated from it.
2. The README's PRP-283 rule SHALL say that payments recorded by hand can be deleted and
   that an order paid by card through Stripe can't be cancelled until refunds (PRP-208).
3. The frontend's OpenAPI fixtures (`api-v2.sales-orders.json`, `api-v2.quotes.json`) SHALL
   be synced to the regenerated contract.

## Cross-Cutting Requirements

- **Security / authorization:** No change. The reason is read with the order detail, under
  the same permissions. It must not show payment details beyond what it shows today (one
  total, no payment numbers).
- **Data isolation:** Any new payment query SHALL keep the existing
  `organization_id` filter and RLS context, like `PaymentStore.credits`.
- **Performance:** At most one extra indexed query per order read and per cancel attempt,
  or none if folded into `credits`.
- **Error handling:** The 409 code `ORDER_NOT_CANCELLABLE` and its status stay the same.
  Only the message text changes.
- **Observability:** No change. Refusals are already plain 409s.
- **Validation zone:** This reads payments (payments and money zone in `tech.md`). It
  doesn't change any money or payment rule, but the PR needs human sign-off.

## Out of Scope

- Refunds (PRP-208), or any way to cancel an order paid by card.
- Changing which payments can be deleted. Hand-recorded payments stay deletable and Stripe
  payments stay locked.
- Changing when an order can be cancelled (the PRP-283 rules).
- Frontend UI changes. It already shows the backend's text.

## Open Decision (please confirm)

The ticket says "PCA's rule is that no payment can be deleted, card or manual." The code
lets members delete hand-recorded payments, and so does the Delete action in the app.
These requirements follow the code and keep "Delete its payments" when it works.
If the rule really is "never delete", that's a bigger change: the delete endpoint and the
Delete action would go too. That belongs in its own ticket, and here the reason would
never mention deleting.
