# Implementation Plan: PRP-347 artwork change resets sent quotes

Repo: `pca-backend-v2`, branch `fix/prp-347-crm-quote-status-reset-dst-colour`.
The frontend only gets a contract sync (task 7).
Verification commands: `npm test`, `npm run test:database` (Docker + psql),
`npm run test:e2e`, `npm run typecheck`, `npm run lint`.

- [x] 1. `ArtworkChangeRegistry` in the artwork module
  - Create `src/artwork/artwork-change.registry.ts` with `ArtworkReopenedContext`,
    `ArtworkChangeListener` and `ArtworkChangeRegistry` (`register` throws on a duplicate
    name; `reopened(tx, org, change)` runs listeners one after another on the given tx)
  - Provide and export it from `src/artwork/artwork.module.ts`
  - Unit test `src/artwork/artwork-change.registry.spec.ts` (modelled on
    `artwork-usage.registry.spec.ts`): no listeners is a no-op; listeners run in
    registration order with the same tx and context; a duplicate name throws; an error
    in a listener propagates
  - _Requirements: 1.6, design D1_

- [x] 2. Call the registry from the two reopen paths
  - [x] 2.1 `setThreads`: in `src/artwork/artwork-commands.service.ts`, call
    `changes.reopened(...)` right after `store.threadsChanged` with
    `why: 'thread colours changed'`, the artwork number and name from `before`, the actor
    membership and the correlation id. The unchanged-threads `return null` stays above it
    - Unit or e2e assertion (in `test/artwork.e2e-spec.ts` or a service spec with a fake
      listener): a changed save calls the listener once; an unchanged save doesn't call
      it; a replay with the same requestId doesn't call it again
    - _Requirements: 1.1, 1.3, 1.4, CC idempotency_
  - [x] 2.2 `replaceFile`: the same call right after `store.replaceFile`, with
    `why: 'file replaced'`
    - Test: replacing the file calls the listener once; a replay doesn't call it again
    - _Requirements: 1.2, 1.3_

- [x] 3. Quote store queries
  - Add `QuoteStore.lockSentUsingArtwork(tx, org, artworkId)` → `{ id, quoteNumber }[]`,
    live Approval Sent quotes with a line using the artwork, `ORDER BY q.id FOR UPDATE OF q`
  - Add `QuoteStore.unapprovedArtworkCount(tx, org, quoteId)` → distinct line artworks
    whose state isn't `approved`
  - DB integration tests in `test/database/quotes.integration.spec.ts`:
    `lockSentUsingArtwork` returns only Approval Sent quotes and skips Draft, Rejected,
    Approved, archived quotes, quotes without the artwork, and another organization's quote
    (RLS); `unapprovedArtworkCount` counts Pending and Rejected, ignores Approved, and
    counts an artwork used on two lines once
  - _Requirements: 1.1, 1.5, 3.1, CC tenant isolation, CC performance_

- [x] 4. `QuoteApprovalLinks.revoke` without a member (System)
  - Make `actorMembershipId` nullable in `src/quotes/quote-approval-links.ts`; when null,
    write `link_revoked` with `history.writeWithoutActor`
  - Unit test (or the existing quotes e2e History assertions): the member path is
    unchanged; the null path writes a System `link_revoked` entry
  - _Requirements: 4.2, 4.3_

- [x] 5. Quotes listener: reset sent quotes
  - Create `src/quotes/quote-artwork-reset.ts` (`QuoteArtworkReset.resetSentQuotes`):
    for each quote from `lockSentUsingArtwork`, call `setState(draft)`, then
    `links.revoke` (`why: artwork #n name <why>`, status Draft), then the History entry
    `updated` with "Back to Draft: artwork #n name <why>" and the change
    `Status: Approval Sent → Draft`
  - Add it to `QuotesModule` providers; register `{ name: 'sent quotes' }` on
    `ArtworkChangeRegistry` in `QuoteArtworkReset.onModuleInit` (done there rather than
    in `QuotesCommandsService`, so the six DB specs that build that service by hand
    don't change)
  - Tests live in `test/database/quotes.integration.spec.ts` (real Postgres), not
    `test/quotes.e2e-spec.ts`, which mocks the services; the artwork → registry half is
    in `test/database/artwork.integration.spec.ts`
  - E2E in `test/quotes.e2e-spec.ts` (the PRP-347 repro):
    1. Approve DST → send → change threads → quote Draft, version bumped, History has
       "Back to Draft…" and `link_revoked`; public GET → 410 `APPROVAL_REVOKED`; public
       approve → 410; no order created
    2. The same with replace file
    3. Unchanged threads → quote stays Approval Sent and the link still loads
    4. Draft, Rejected and Approved quotes using the artwork keep their status
    5. Two Approval Sent quotes on the same artwork → both reset
    6. Staff PUT with the pre-reset `expectedVersion` → 409 `STALE_VERSION`
    7. Resend after re-approving the artwork → a new working link (PRP-212 unaffected)
  - _Requirements: 1.1–1.7, 2.1–2.4, 4.1, 4.2, 4.4, 5.2_

- [x] 6. Customer approval artwork gate (public route, **validation zone: sign-off needed**)
  - In `src/quotes/public-quote-approvals.service.ts` `decide`: after the open check, and
    only for an approve, if `unapprovedArtworkCount > 0` then revoke as System,
    `setState(draft)`, write History "Customer approval refused: artwork not approved;
    back to Draft" (with the status change) and return a sentinel. After the transaction,
    throw `ApiGoneError('APPROVAL_REVOKED', …)`
  - Pull the 410 payload (contact, company, `EXPIRED_MESSAGE`) out of `assertUsable` into
    a shared helper
  - E2E in `test/quotes.e2e-spec.ts`: an Approval Sent quote whose artwork was set to
    Pending directly in the DB (bypassing task 5) → approve → 410 with the same body as a
    revoked link and no artwork details; the quote is Draft; History shows the refusal and
    `link_revoked`; no order; a second approve → 410. A customer **reject** on the same
    setup still succeeds (Rejected)
  - _Requirements: 3.1–3.4, 4.3, design D3_

- [ ] 7. API contract text and version (backend done; frontend sync waits for the backend release artifact)
  - Update the route descriptions: `PUT /artwork/{id}/threads` and replace file
    (`artwork.controller.ts`), and public approve (`public-quote-approvals.controller.ts`)
    for the PRP-347 behaviour
  - Bump `API_CONTRACT_VERSION` in `src/api-docs/contract-version.ts` (2.72.0 → 2.73.0,
    or the next free minor on `staging`), then run `npm run generate:api-v2`
  - Test: `src/api-docs/openapi-drift.spec.ts` passes with the regenerated
    `openapi/api-v2.json` / `.d.ts`
  - Frontend (`pca-frontend-v2`, same branch): `npm run sync:api-contract`, commit as
    `chore(api): sync API contract 2.73.0 (PRP-347)`; `npm test` stays green
    (`features/quote-approval/actions.test.ts` already covers 410 on approve)
  - _Requirements: 2.2, 5.1_

- [x] 8. Full verification gate
  - Backend: `npm test && npm run typecheck && npm run lint && npm run test:database && npm run test:e2e`
  - Add a read-only report query to the PR description that finds existing Approval Sent
    quotes with non-approved artwork (no backfill, per design Rollout)
  - _Requirements: all (coverage check)_

## Coverage check

| Requirement | Tasks |
|---|---|
| 1.1, 1.2, 1.3 | 2.1, 2.2, 3, 5 |
| 1.4 | 2.1, 5 (case 3) |
| 1.5 | 3, 5 (case 4) |
| 1.6 | 1, 5 |
| 1.7 | 5 (case 6) |
| 2.1–2.3 | 5 (case 1) |
| 2.4 | 5 (case 7) |
| 3.1–3.4 | 6 |
| 4.1, 4.2 | 4, 5 |
| 4.3 | 4, 6 |
| 4.4 | 5 (artwork History unchanged) |
| 5.1 | 7 (status comes from the API; contract sync) |
| 5.2 | 5 (History assertions) |
| CC idempotency | 2.1, 2.2 |
| CC tenant isolation | 3 |
