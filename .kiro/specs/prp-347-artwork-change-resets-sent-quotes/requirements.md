# Requirements Document

## Introduction

PRP-347 (bug, found against PRP-342). PRP-342 made approved artwork a precondition for a
quote reaching the customer: Send / Resend for approval and Mark approved refuse with
409 `QUOTE_ARTWORK_NOT_APPROVED` while any line artwork is Pending or Rejected.

The gate only runs at send time. When the artwork changes **after** the quote was sent,
nothing happens to the quote:

- Editing a DST's thread colours (`PUT /artwork/{id}/threads`) or replacing the artwork
  file (`replaceFile`) moves the artwork back to Pending, but a quote in **Approval Sent**
  that uses it stays Approval Sent.
- The customer's open approval link keeps working, still shows the old proof, and the
  customer can click Approve Quote. On staging this approved Quote #100581 and
  auto-converted it to Order #100581 while its DST was Pending.

Expected behaviour (dev answer on PRP-342): when artwork on a sent quote goes back to
Pending, the quote returns to Draft and the customer's link stops working, so a quote
can't be approved while its artwork is Pending.

Ground truth checked in `pca-backend-v2` (`staging` @ 42616d1):
- Only two commands move artwork to Pending: `ArtworkCommandsService.replaceFile` and
  `ArtworkCommandsService.setThreads` (both via `ArtworkStore`). Approve and reject work
  only from Pending, so no other path reopens approved artwork.
- Editing a quote already does "Approval Sent → Draft + revoke the open link"
  (`statusAfterEdit` + `QuoteApprovalLinks.revoke`, PRP-193 / PRP-285).
- The public decide path (`PublicQuoteApprovalsService.decide`) checks the link only,
  never the artwork.

## Requirements

### Requirement 1: Artwork change returns sent quotes to Draft

**User Story:** As staff, I want a quote that is waiting on the customer to go back to
Draft when its artwork changes, so that I can't lose track of a quote whose proof is out
of date.

#### Acceptance Criteria

1. WHEN a DST artwork's thread colours are saved with a real change AND the artwork moves
   to Pending THEN the system SHALL move every non-deleted quote of the same organization
   that is in Approval Sent and has a line using that artwork back to Draft.
2. WHEN an artwork's file is replaced THEN the system SHALL apply the same Draft reset as
   1.1 to every affected Approval Sent quote.
3. WHEN the artwork is already Pending before the change (it was never approved) THEN the
   system SHALL still apply 1.1 / 1.2, because the proof the customer saw is no longer the
   current one.
4. WHEN thread colours are saved unchanged (the existing no-op) THEN the system SHALL NOT
   change any quote.
5. IF a quote using the artwork is Draft, Rejected or Approved THEN the system SHALL NOT
   change its status (Approved quotes and their orders are frozen; Draft and Rejected have
   no open link).
6. WHEN the reset happens THEN the system SHALL make it in the same transaction as the
   artwork change, so the artwork can never be Pending while a quote using it is still
   Approval Sent.
7. WHEN a quote is reset THEN the system SHALL bump its version so a staff screen holding
   the old version gets 409 `STALE_VERSION` instead of acting on Approval Sent.

### Requirement 2: The customer's open link stops working

**User Story:** As staff, I want the customer's old approval link to stop working when the
artwork changes, so that the customer can't approve a proof we no longer stand behind.

#### Acceptance Criteria

1. WHEN a quote is reset by Requirement 1 THEN the system SHALL revoke its open approval
   link the same way a quote edit does (`QuoteApprovalLinks.revoke`).
2. WHEN the customer opens a revoked link THEN the system SHALL answer 410 `APPROVAL_REVOKED`
   and the page SHALL show the existing "This quote has expired" view with the quote
   owner's contact (no new customer-facing copy).
3. WHEN the customer submits Approve or Reject on a revoked link THEN the system SHALL
   answer 410 `APPROVAL_REVOKED` and SHALL NOT change the quote or create an order.
4. WHEN staff later send the quote again with the artwork re-approved THEN the system SHALL
   issue a new link as today (PRP-212), unaffected by this change.

### Requirement 3: Customer approval re-checks the artwork (defence in depth)

**User Story:** As the business, I want the customer approval itself to refuse Pending or
Rejected artwork, so that no future path that forgets the reset can produce an order on
unapproved artwork.

#### Acceptance Criteria

1. WHEN a customer approves through an open link AND any line artwork of the quote is
   Pending or Rejected THEN the system SHALL refuse, SHALL NOT change the quote, the link or
   the artwork, and SHALL NOT create an order.
2. WHEN 3.1 refuses THEN the system SHALL revoke the link and move the quote to Draft
   (as Requirement 1/2), so staff see it needs resending and the customer gets the
   standard "This quote has expired" answer (410 `APPROVAL_REVOKED`) rather than an
   artwork-specific message. [Decision for design: refuse-and-revoke vs. a plain 409;
   see design Key Decisions.]
3. WHEN a customer **rejects** through an open link THEN the system SHALL NOT apply the
   artwork check (rejecting is always safe).
4. The customer-facing response SHALL NOT expose artwork numbers, statuses or any staff-only
   data.

### Requirement 4: History and audit

**User Story:** As staff, I want the quote's History to say why it went back to Draft, so
that I know the artwork change caused it and which artwork it was.

#### Acceptance Criteria

1. WHEN a quote is reset by Requirement 1 THEN the system SHALL write a quote History entry
   with the status change Approval Sent → Draft and an activity naming the artwork
   (e.g. "Back to Draft: artwork #100057 qa-p342-dst changed").
2. WHEN the link is revoked THEN the system SHALL write the existing `link_revoked` History
   entry with a reason naming the artwork change.
3. WHEN Requirement 3 refuses a customer approval THEN the system SHALL write History
   saying the customer's approval was refused because artwork was not approved.
4. The artwork's own History entry for the thread / file change SHALL stay as today.

### Requirement 5: Staff quote screen

**User Story:** As staff, I want the quote screen to show Draft after the artwork change,
so that the actions I see match what I can do.

#### Acceptance Criteria

1. WHEN staff open the quote after the reset THEN the frontend SHALL show Draft with the
   Draft actions (Edit, Send for approval greyed out by the PRP-342 artwork notice until the
   artwork is approved again). This comes from the API status; no new frontend logic is
   expected, only verification.
2. WHEN the quote's History panel is opened THEN it SHALL show the entries from
   Requirement 4.

## Cross-Cutting Requirements

- **Authorization:** the reset runs inside the artwork command and needs no extra
  permission; staff who can edit artwork can cause it. The quote change is a side effect,
  not a quote command (no `quotes.manage` check). Called out for review.
- **Tenant isolation:** every query is scoped by `organization_id` and runs in the
  organization's RLS transaction, like the rest of the artwork command.
- **Concurrency:** lock order must match the existing rule "the quote first, then the link"
  and must not deadlock with a quote command or a public decide running at the same time on
  the same quote. Either the public approval wins and the quote is Approved (artwork was
  still approved when it committed), or the artwork change wins and the link is revoked.
  Never both.
- **Idempotency:** a replayed artwork command (same requestId) returns the first answer and
  does not reset or write History again.
- **Performance:** affected quotes are found by one indexed query per artwork change; an
  artwork used on many quotes must not cause N+1 queries per line.
- **Error handling:** if the reset fails, the whole artwork change fails (one transaction).
- **Observability:** existing audit for the artwork command; the quote History entries are
  the user-visible trail.
- **Validation zone:** Requirement 2 and 3 touch a **public token-link route**
  (quote approval), which steering lists as needing human sign-off.

## Out of Scope

- Orders and invoices already made from an Approved quote (frozen; not changed by an
  artwork edit).
- Rejected quotes using the artwork (no open link; they already return to Draft when edited).
- Warning staff in the Edit DST / Replace file dialog how many sent quotes will go back to
  Draft (possible follow-up; noted in design).
- Emailing the customer that their link was withdrawn.
- Changes to the PRP-342 send-time gate itself.
