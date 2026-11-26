# Design: artwork change resets sent quotes (PRP-347)

## Overview

Backend-only fix in `pca-backend-v2`. Two changes:

1. **Reset on artwork change.** When `replaceFile` or `setThreads` moves an artwork to
   Pending, every live Approval Sent quote with a line using that artwork goes back to
   Draft and its open link is revoked, in the same transaction, with History. Artwork
   can't import quotes (`QuotesModule` already imports `ArtworkModule`), so artwork
   exposes a small registry and quotes registers a listener. This is the same pattern as
   the existing `ArtworkUsageRegistry`.
2. **Gate on customer approval.** `PublicQuoteApprovalsService.decide` checks the quote's
   line artwork before an Approve. If any is Pending or Rejected, it revokes the link,
   moves the quote to Draft, writes History, commits, and then answers 410
   `APPROVAL_REVOKED`.

The frontend needs no code change. The staff quote page renders whatever status the API
returns. The customer page already handles 410 on Approve: `approveQuote` maps it to
`gone` and revalidates (`features/quote-approval/actions.ts`, covered by `actions.test.ts`).

## Key Decisions

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| D1 | How artwork tells quotes about a change | (a) Registry in `ArtworkModule` that quotes registers into. (b) `forwardRef` circular module import. (c) Nest event emitter. | **(a)** | Matches `ArtworkUsageRegistry`, which is already registered from `QuotesCommandsService`'s constructor. It runs in the caller's transaction, which an async event emitter would not guarantee. A circular import is fragile. |
| D2 | Which artwork changes trigger the reset | (a) Only approved → Pending. (b) Any reopen through `replaceFile` / `setThreads` that changes something, including a Pending artwork changing again. | **(b)** | The proof the customer saw is out of date either way (Req 1.3). The unchanged-threads no-op still returns early, so it triggers nothing (Req 1.4). |
| D3 | What the customer approval does when artwork isn't approved (Req 3.2) | (a) A plain 409 with nothing changed. (b) Revoke the link, move the quote to Draft, commit, then 410 `APPROVAL_REVOKED`. | **(b)** | Staff see the quote needs resending, and the customer gets the existing "This quote has expired" page, which the frontend already handles. With (a), the quote would stay Approval Sent with a link that can never succeed. |
| D4 | Locking between an artwork change and quote commands | (a) No new locks: artwork first (existing), then the affected quotes in id order; quote commands keep reading artwork without locking it. (b) Lock Approval Sent quotes before the artwork and add `FOR SHARE` on artwork in send, Mark approved and customer approve. | **(a)** | No lock cycle is possible: quote commands never lock artwork, so nothing holds a quote while waiting on an artwork. The one race (below) is closed by D3's gate. (b) adds deadlock risk with no retry layer (the backend has no 40P01 handling). |
| D5 | Should Rejected quotes also go to Draft | yes / no | **No** | They have no open link, and an edit already moves them to Draft (`statusAfterEdit`). Out of scope. |

**The race D4 accepts.** Suppose Send for approval reads the artwork as approved while an
artwork change is still uncommitted. Send then commits Approval Sent. The artwork change's
query for Approval Sent quotes didn't match the not-yet-committed row, so it misses that
quote. The result is an Approval Sent quote with Pending artwork. The staff page shows it
through the existing PRP-342 notice. If the customer clicks Approve, D3 refuses, revokes
the link and moves the quote to Draft. No order is made on unapproved artwork.

## Architecture

```mermaid
sequenceDiagram
    participant Staff
    participant AC as ArtworkCommandsService
    participant Reg as ArtworkChangeRegistry
    participant QL as SentQuotesOnArtworkChange (quotes)
    participant DB as Postgres (one tx, RLS)
    Staff->>AC: PUT /artwork/{id}/threads | replace file
    AC->>DB: lock artwork FOR UPDATE, replay/version checks
    AC->>DB: save threads / file, state = pending
    AC->>Reg: artworkReopened(tx, org, artworkId, ctx)
    Reg->>QL: onReopened(...)
    QL->>DB: SELECT approval_sent quotes using artwork ORDER BY id FOR UPDATE OF q
    loop each quote
        QL->>DB: setState draft (row_version+1)
        QL->>DB: QuoteApprovalLinks.revoke (link_revoked history)
        QL->>DB: quote history "Back to Draft"
    end
    AC->>DB: audit + artwork history (unchanged), remember command
```

```mermaid
sequenceDiagram
    participant Cust as Customer (public link)
    participant PQ as PublicQuoteApprovalsService.decide
    participant DB as Postgres
    Cust->>PQ: POST approve
    PQ->>DB: lock quote, lock link, assertUsable, status open
    PQ->>DB: unapprovedArtworkCount(quoteId)
    alt count > 0 and decision = approved
        PQ->>DB: revoke link, setState draft, history (System)
        PQ-->>Cust: (after commit) 410 APPROVAL_REVOKED + contact
    else
        PQ->>DB: existing decide + convertApproved
    end
```

## Components and Interfaces

### `ArtworkChangeRegistry` (new, `src/artwork/artwork-change.registry.ts`)

```ts
export interface ArtworkReopenedContext {
  artworkId: string;
  artworkNumber: string;
  name: string;
  /** e.g. "thread colours changed", "file replaced" */
  why: string;
  actorMembershipId: string;
  correlationId: string;
}

export interface ArtworkChangeListener {
  readonly name: string; // unique, e.g. 'sent quotes'
  onReopened(tx: Tx, organizationId: string, change: ArtworkReopenedContext): Promise<void>;
}

@Injectable()
export class ArtworkChangeRegistry {
  register(listener: ArtworkChangeListener): void; // throws on duplicate name
  /** Listeners run one after another on the caller's tx. */
  reopened(tx: Tx, organizationId: string, change: ArtworkReopenedContext): Promise<void>;
}
```

- Provided and exported by `ArtworkModule`, next to `ArtworkUsageRegistry`.
- `ArtworkCommandsService.setThreads` calls `reopened` right after `store.threadsChanged`.
  The early `return null` for unchanged threads stays above it.
- `ArtworkCommandsService.replaceFile` calls `reopened` right after `store.replaceFile`.
- A replay never reaches either callback (`command()` returns the stored answer first),
  so Req CC idempotency holds without extra code.

### Quotes listener (in `QuotesCommandsService` constructor, beside the existing `artworkUsage.registerUsage`)

Registers `{ name: 'sent quotes', onReopened }`. That calls a new method,
`QuoteArtworkReset.resetSentQuotes(tx, org, change)`, in
`src/quotes/quote-artwork-reset.ts`. It's a small `@Injectable` in `QuotesModule` that
reuses `QuoteStore`, `QuoteApprovalLinks` and `RecordHistoryWriter`.

1. `QuoteStore.lockSentUsingArtwork(tx, org, artworkId)` returns
   `{ id, quoteNumber }[]` (new, see Data Models).
2. For each quote:
   - `QuoteStore.setState(tx, org, id, 'draft')` (bumps `row_version`, Req 1.7)
   - `QuoteApprovalLinks.revoke(tx, org, { quoteId, why: \`artwork #${n} ${name} ${why}\`, status: 'draft', ... })`
     (Req 2.1, 4.2)
   - History: `entryType: 'updated'`, activity
     `Back to Draft: artwork #${artworkNumber} ${name} ${why}`, change
     `Status: Approval Sent → Draft` (Req 4.1)

### `PublicQuoteApprovalsService.decide` (changed)

After `assertUsable` and the `link.status !== 'open'` check, and only for an approve
(Req 3.3):

```ts
if (decision.status === 'approved' &&
    (await this.store.unapprovedArtworkCount(tx, organizationId, link.quoteId)) > 0) {
  await this.approvals.revokeOpen(...)      // via QuoteApprovalLinks.revoke, System actor
  await this.store.setState(tx, organizationId, link.quoteId, 'draft');
  await this.history.writeWithoutActor(tx, { ... 'Customer approval refused: artwork not approved; back to Draft' ... });
  return REFUSED;                           // sentinel, no throw inside the tx
}
```

After the transaction, `if (page === REFUSED) throw new ApiGoneError('APPROVAL_REVOKED', {...})`
with the same `contact` / `company` / `EXPIRED_MESSAGE` payload as `assertUsable` (Req 2.2,
3.4). The throw must come **after** the transaction, because a throw inside it rolls back the
revoke. That payload builder is pulled out of `assertUsable` into a helper so both call
sites share it.

`QuoteApprovalLinks.revoke` takes `actorMembershipId: string`. The customer path has no
member, so the System variant writes `link_revoked` with `writeWithoutActor`. Implementation
choice: add `revokeAsSystem` or make `actorMembershipId` nullable. Prefer making it nullable
and branching inside, which keeps one place for the history text.

## Integration Points

- **Depends on:** `ArtworkCommandsService.command()` (transaction, lock, replay),
  `QuoteStore.setState`, `QuoteApprovalLinks.revoke`, `RecordHistoryWriter`,
  `sales.quote_item_artworks` and its index `quote_item_artworks_artwork_ix
  (organization_id, artwork_id)`.
- **Exposes:** `ArtworkChangeRegistry` (exported from `ArtworkModule`). Orders could
  register later, but that's out of scope.
- **API contract:** no new routes or fields. Behaviour changes, which the descriptions need
  to reflect:
  - `PUT /artwork/{id}/threads` and replace file: "an Approval Sent quote using it goes back
    to Draft and its link stops working (PRP-347)".
  - `POST /public/quote-approvals/{token}/approve`: "410 APPROVAL_REVOKED also when a line
    artwork isn't approved; the quote goes back to Draft (PRP-347)".
  - `openapi/api-v2.json` / `.d.ts` regenerate. The contract version gets a minor bump, and
    the frontend syncs it (`chore(api): sync API contract`) with no code change.
- **History registry:** this adds no new `entryType` (`updated` and `link_revoked` already
  exist), so `HISTORY_SOURCES` ↔ `RECORD_HISTORY_REGISTRY` stays in step.

## Data Models

No schema change and no migration. New store queries:

```sql
-- QuoteStore.lockSentUsingArtwork
SELECT q.id, q.quote_number AS "quoteNumber"
FROM sales.quotes q
WHERE q.organization_id = $org AND q.archived_at IS NULL AND q.state = 'approval_sent'
  AND EXISTS (
    SELECT 1 FROM sales.quote_item_artworks qia
    JOIN sales.quote_items qi ON qi.organization_id = qia.organization_id AND qi.id = qia.quote_item_id
    WHERE qia.organization_id = $org AND qia.artwork_id = $artworkId AND qi.quote_id = q.id
  )
ORDER BY q.id
FOR UPDATE OF q;

-- QuoteStore.unapprovedArtworkCount
SELECT count(DISTINCT a.id)::int
FROM sales.quote_items qi
JOIN sales.quote_item_artworks qia ON qia.organization_id = qi.organization_id AND qia.quote_item_id = qi.id
JOIN crm.artworks a ON a.organization_id = qia.organization_id AND a.id = qia.artwork_id
WHERE qi.organization_id = $org AND qi.quote_id = $quoteId
  AND a.state <> 'approved';
```

Quote items have no soft-delete column; a save replaces the item set, so every
`quote_items` row is live. The quote itself is soft-deleted (`archived_at`).

## Security Considerations

- **Tenant isolation:** all queries filter on `organization_id` and run inside the RLS
  transaction from `ArtworkCommandSupport.run` / `transactions.run(organizationId)`.
- **Authorization:** the reset is a side effect of an artwork command the actor is already
  allowed to run, so no `quotes.manage` check is added. Flagged for review (Cross-cutting).
- **Public route (validation zone):** the refusal reuses the existing 410 payload (owner
  contact, company, `EXPIRED_MESSAGE`). It never exposes artwork numbers or statuses
  (Req 3.4). It runs after the existing per-IP and per-link rate limits.
- **No PII in logs:** the History text names the artwork, not customer data.

## Migration & Rollout

- There's no schema change. Deploying the backend is enough, and the frontend only syncs
  contract text.
- **Existing bad data:** quotes on staging or production that are already Approval Sent
  with Pending artwork aren't touched by deploy. D3 protects them at approve time.
  [Decision for you: run a one-off report or backfill? Recommended: a read-only report
  query in the PR description, with no backfill.]
- **Rollback:** revert the backend release. Quotes already reset stay Draft, which is safe.

## Error Handling

- Any failure in the listener fails the whole artwork command, because it's one
  transaction (Req 1.6).
- Concurrency (D4): artwork lock → quote locks in id order. Staff quote commands lock the
  quote and only read artwork, so there's no cycle. If the customer approves while an
  artwork change is uncommitted, the approval commits first, and the artwork change then
  sees the quote Approved and skips it ("approval wins"). If the artwork change commits
  first, the approval sees Pending and is refused.
- A stale staff screen after the reset gets 409 `STALE_VERSION` because `row_version` was
  bumped.

## Testing Strategy

- **Unit:** `ArtworkChangeRegistry` (register, duplicate name throws, listeners run in
  order on the given tx), modelled on `artwork-usage.registry.spec.ts`.
- **DB integration** (`test/database/quotes.integration.spec.ts`, real PG):
  `lockSentUsingArtwork` ignores Draft, Rejected, Approved, archived quotes, archived
  lines, and other organizations. `unapprovedArtworkCount` counts Pending and Rejected and
  dedupes.
- **E2E** (`test/quotes.e2e-spec.ts`), which mirrors the PRP-347 repro:
  1. Approve DST → send → set threads (changed) → quote Draft, version bumped, History has
     "Back to Draft" and `link_revoked`, GET public link → 410 `APPROVAL_REVOKED`, POST
     approve → 410, no order.
  2. Same with replace file.
  3. Unchanged threads → quote stays Approval Sent and the link still works.
  4. Draft, Rejected and Approved quotes using the artwork are unchanged.
  5. Replayed `setThreads` (same requestId) → one reset and one History entry.
  6. Defence in depth: put the artwork in Pending directly in the DB under an Approval
     Sent quote → customer approve → 410, quote Draft, History "Customer approval
     refused", no order. Customer **reject** on the same setup still succeeds.
- **Frontend:** no new tests. The existing `actions.test.ts` covers 410 on approve.
  Rerun the QA Playwright case "Staff - Sent quote after a DST colour change" against
  staging after release.

## Gotchas

- Throw the public 410 **after** the transaction returns. Throwing inside it rolls back
  the revoke and the Draft reset.
- Keep the unchanged-threads `return null` **before** the listener call, so a no-op save
  can't reset quotes.
- Only lock quotes **after** the artwork. Never add `FOR SHARE` on artwork to quote
  commands without revisiting D4, because that creates a lock cycle.
- The History `status` on `link_revoked` should be the **new** status (Draft), matching
  how `quotes-commands.service.ts` passes `state` after an edit.
- Quote number vs id: History and activity text use the artwork number;
  `lockSentUsingArtwork` returns `quoteNumber` only for logging or tests.
