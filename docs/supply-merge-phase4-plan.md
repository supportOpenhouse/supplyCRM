# Phase 4: Supply Forms into Supply CRM

Source: `../ohsupplyforms/openhouse-forms` at `4d4f226` (read only; never boot it: its boot changes the shared database).
Background: `docs/supply-merge-our-plan.md` Phase 4, `docs/supply-merge-inventory.md` 3.4 and section 10 (what Transaction Management, "TMD", reads).

## Decisions (Sahaj, 28 Dec 2026)
- **Screens:** the same fields, order, wording and rules, drawn in Supply CRM's look, usable on a phone. Own section "Supply Forms", own tab.
- **Google:** sign-in moves to Forms' Google client and asks everyone for Gmail and Calendar. It starts the day both `FORMS_GOOGLE_*` settings are on the server.
- **Bank / KYC / loan:** only inside Form 3, Form 5 and their mails, only for people who have the form AND see that flat. Never in lists, caches or our Logs page.
- **Go-live:** everything on one swap day = the deploy (28 Dec: switched on in the code for our Render web service).
- Settled before: Forms 4, 6, 7, 8 not ported; "Cancelled pre token" not ported (done in TMD's deal page); token approval as it is; no change in TMD, only read.

- **28 Dec, after the build:** Form 1 (Visit Schedule) and its box on the Users page are removed. Visits are booked in Direct and CP.

## Rulings (mine)
- Who may fill which form = Forms' own `allowed_forms`, as set on our Users page. The panel is look-only for non-admins, as in Forms.
- D9: `*_submitted_at` are stamped again on a re-submit, as Forms does (TMD and our counts date from the logs).
- Log rows keep `dashboard = 'Forms'` and Forms' action names: TMD's remarks history and our counts read them.
- Same `/api` paths and bodies as Forms, under `/api/forms/` (external: `/api/external/`, the address Direct and CP call).
- A flat not visible to the person answers "UID not found" everywhere (Forms sent the whole record). Every rule is checked on the locked row.
- Mail: refused before anything is saved when sending is off or the person has no Google permission. WhatsApp / Calendar off = skipped.
- PDF by headless Chromium (Playwright), as Forms (Puppeteer): the templates are HTML and must look the same.
- Fixed while porting: `key_handover_date` is no longer overwritten by a Form 3 re-submit; Replicate resets `cancel_reason`; external 'CP Listing' is stored as 'CP'; UID numbers are given under a lock at save (two people can't get the same one); full-record leaks in prefill.

## Shared pieces (built)
`backend/forms/`: `auth.py` (me, sees, visible_sql), `store.py` (read / lock / run / save / note / note_submit / diff / later / query, Stop), `google.py` (access_token, NotConnected), `kycstore.py`, `options.py`. `services/access.py` FORMS. `frontend/src/forms/`: `pages.js`, `kit.jsx`, `forms.css`. Test example: `backend/tests/test_forms_base.py`.

## Tasks (side by side, each owns only its files)
| # | Backend | Frontend |
|---|---|---|
| A | `schedule.py` `visit.py` `external.py` `slots.py` `history.py` `calendar.py` `whatsapp.py` | |
| B | `token_request.py` `mail.py` `pdf.py` + `templates/`, OCR | |
| C | `co_owner.py` `final.py` | `CoOwner.jsx` `KeyHandover.jsx` |
| D | `admin.py` (+ My Properties) | `Admin.jsx` `MyProperties.jsx` |
| E | | `Schedule.jsx` `Visit.jsx` |
| F | | `TokenRequest.jsx` |

Interfaces between them:
- A `whatsapp.py`: `visit_scheduled(prop, actor)`, `visit_completed(prop, actor)`, `visit_reassigned(prop, new_exec, actor)`, `visit_cancelled(prop, by, actor)`, `token_request(prop, actor)`, `key_handover(prop, submitter, actor)`; `prop` = a dict of properties columns, `actor` = `auth.me()`. `calendar.py`: `sync(uid, action, actor_id=None)`, action create / update / done / delete. `slots.py`: `check(cur, field_exec, date, time, exclude_uid=None)` raises `store.Stop` (409, Forms' body). `history.py`: `initial`, `rescheduled`, `cancelled`, `date_str`. Call the first two through `store.later`.
- B `mail.py`: `ready(user_id)` raises Stop when a mail can't go out (channel off, no Google permission); `send(user, *, uid, to, cc, subject, html, pdfs=(), attachments=(), thread_id=None, references=None) -> {gmail_id, thread_id, message_id}`; `collect_docs`, `doc_line`, `staff_cc` and the other address helpers of `utils/email-sender.js`. `pdf.py`: `render(html) -> bytes`, `receipt_html(p)`, `invoice_html(p)`.
- Answers = Forms' own bodies (`{success: true, …}` / `{error}`), dates as ISO text.
