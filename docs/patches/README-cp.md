# CP book-visit block patch

For the owner of CP-Inventory-Portal. Made against `main` at `9e154fa` (checked with `git apply --check`).

## What it does
`POST /api/submissions/<id>/book-visit` (the partner "Book visit" button) now answers **409** with
"This flat is already being handled by Openhouse, so a new visit can't be booked here. Please contact your Openhouse RM."
when the submission **has a `forms_uid`** and its status is past "Visit Requested".

Statuses that count as past (CP's board order: Unapproved, Submitted, Visit Requested, Offer, Closure, Visit Scheduled, Visit Completed, then Visit Cancelled from `admin.py`):
**Offer, Closure, Visit Scheduled, Visit Completed, Visit Cancelled.**
Still allowed: Unapproved, Submitted, Visit Requested (a re-request), and any submission with no `forms_uid`. Rejected and Price Rejected were already refused.

Why: Supply CRM owns a Forms-linked flat from then on and mirrors its status to the CP card. A booking here would set the status back to "Visit Requested" (decision D8).

Code: one constant `_PAST_VISIT_REQUESTED`, `forms_uid` added to the SELECT in `_lock_own_submission` (also used by two other routes, harmless), one `if` in `book_visit`.

## Deploy
Apply (`git apply docs/patches/cp-book-visit-block.patch`), commit, deploy the CP backend. No env, no migration.

## Roll back
Revert the commit. If partners complain about re-booking after a cancelled visit, take "Visit Cancelled" out of `_PAST_VISIT_REQUESTED` (that is the one judgement call).
