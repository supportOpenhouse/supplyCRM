# Merging the supply apps into Supply CRM: what each app does

22 Dec 2026. Read from the code of four repos, nothing was run:
Direct Inventory (local copy of 16 Dec), CP Inventory Portal (up to date), Supply Closure Tracker (local copy of 17 Dec), Supply Forms (`ohsupplyforms`, up to date).

**Checked 22 Dec:** four reviewers re-checked every claim against code only (no docs, no comments). Wrong claims are corrected below. A claim that rests only on a comment or docstring is marked *(comment only)*.

**Second round, same day:** each app's own reviewer checked its part, some also against the **live databases (read only)**: `docs/supply-merge-inventory-direct-review.md` (here), `CP-Inventory-Portal/docs/supply-merge-inventory-cp-review.md`, `Supply-Closure-Tracker/supply-dashboard/docs/merge-inventory-tracker-review.md`, `ohsupplyforms/docs/supply-merge-inventory-forms-review.md`. Their corrections are applied below; *(live)* marks a fact seen in a live database, not in code.

The plan this is written for: one app (Supply CRM) takes over the pages and the background work of all four. **The databases stay as they are.** Home is Supply CRM's own. Logs get merged. Tickets are left behind.

Because the databases stay, other services keep reading the same tables. Their data changes in only three ways:
1. **A job stops**, so the tables other apps read go stale.
2. **A job runs twice**: in the old app and in Supply CRM. Then people get two messages, or the same row is written twice.
3. **An address changes**: a service or script that calls an old app's URL must be pointed at Supply CRM.

Most of this report is about those three.

---

## 1. The four apps in one table

| | Direct Inventory | CP Inventory Portal | Supply Closure Tracker | Supply Forms |
|---|---|---|---|---|
| Users | RMs, managers (Direct leads) | Channel partners (PWA) + RMs, managers, admins, read-only viewers | Closure POCs, managers, approvers | Field staff, POCs |
| Hosted | Render web (2 workers) + Render cron every 10 min; Vercel front | Render web (worker count not in the repo); Vercel front; cron set up by hand, if at all | Vercel (functions + 2 crons) | Express, on Render (no config in the repo; the Tracker links to `ohsupplyforms.onrender.com`) |
| Own database | Direct app DB (`DATABASE_URL`) | CP DB | Properties DB (shared) | Properties DB (shared) |
| Also reads | Properties, CP, Meetings DBs | Properties, Direct DBs | Direct DB (`oh_pricing`), CP DB (writes `submissions`) | Transaction Management DB (reads and writes); CP DB only from the retired Form 8 |
| Login | Google, `users` (Direct DB) | Phone OTP (Kaleyra), `rms` + `channel_partners` | Google, `dashboard_users` | Google OAuth, `users` (Properties DB) |
| Activity log | `activity_log` (Direct DB) | `activity_log` + `submission_events` (CP DB) | `activity_logs`, `dashboard='Supply Dashboard'` | `activity_logs`, `dashboard='Forms'` |
| Tickets | `tickets` (leave behind) | `tickets` (leave behind) | `bug_reports` (leave behind) | none |

---

## 2. Pages: what to bring over

Home is ours. Tickets and bug reports are left behind. Dead pages are dropped.

### Direct Inventory
| Bring over | Notes |
|---|---|
| Leads, Qualified, Follow-ups, Rejected, Visit status | Qualified, Follow-ups, Rejected and Visit status are the same board with fixed stages: stage filters on our Units. **Leads is its own page** (expand panel, NEW badge). |
| Pipeline (Supply Closure Tracker page) | We already have Pipeline. Opening Direct's version starts a supply sync (see 3.1): don't copy that. |
| Add lead, edit lead, bulk update, notes, unarchive, society "fix all" | Writes `inventory` and `activity_log`. Note: a society fix is a permanent rule that also renames future feed leads. |
| Schedule / reschedule / cancel visit | Calls Supply Forms' external API (3.4). |
| Reports, My report, Track tasks | Overlaps our Performance and Analytics: merge, don't copy. |
| AI calls inbox | "Add as lead". |
| Call log, Live calls (RM dial list), Dialer schedule + previous campaigns | Bonvoice telephony, places **real calls**. |
| Users (scopes, society lists, reassign leads, clashed societies), Logs, Profile | |
| CP match scan, "Assign new leads" (**any signed-in user, RMs included, can start it, and there is no cooldown today**: `job_runs` doesn't exist in prod *(live)*), bulk unarchive, society-fix list, incoming-call bell, filter presets, map boundaries (Nominatim) | Buttons and small pages also to port. |
| **Drop:** Home, Tickets, `/post-token` (redirect + stub), mock data | |

### CP Inventory Portal
| Bring over | Notes |
|---|---|
| Submissions board (board + table, presets, bulk status / reassign / schedule) | Becomes our Units with CP actions: status, counter-offer, notes, media, change CP, reassign RM. |
| Card actions: schedule / reschedule / cancel visit | Calls Supply Forms' external API. |
| Users (RMs, managers, admins, CPs), Logs, Impersonate CP, Profile | Users, Logs and Impersonate are admin only. |
| Deep link `/OHLNC0042`, CSV export, invalid-RM summary, by-date trend, CP history and notes, Direct lead lookup, force logout | Smaller pieces also to port. |
| **CP app (the PWA channel partners use)** | Different audience: CPs log in by phone OTP, add flats, answer counter-offers, book visits, withdraw, edit asking price, upload media. **Decision needed** (section 7). |
| **Drop:** Home, Tickets, chat (already disabled), aging strip (disabled) | |

### Supply Closure Tracker
| Bring over | Notes |
|---|---|
| Main tracker table | Status override, follow-up dates (+ bulk), pricing comments, offer price (admin), brokerage, POC change, priority star, property / price score (Rahool only). |
| Notes thread (+ Cloudinary attachments) | Writes `property_notes`. A note by the POC (or a commenter) also sets `poc_comments_at`, which **silences the follow-up reminder**: a port must keep that. |
| Token approval (approve / not approved, attention list) | **Conflicts with the current rule "tokens are NOT approved in Supply CRM".** Merging the Tracker means this moves here; see section 7. |
| Mails timeline (reads Gmail), Seller App box and Deal terms (Transaction Management API) | Read-only views, plus seller paper uploads that go to Transaction Management. |
| Priority requests (`direct_demand_priority`), Logs viewer, Users + Team (`users.managed_team`), access requests, force logout | The Team page is the **only writer** of `users.managed_team`, which decides who Forms shows flats to, WhatsApps and CCs. |
| `LEGACY-*` rows (published Sheet + `legacy_edits`) | Part of the table, the reminders and bulk follow-up: a port must handle them. |
| Price check | Ours. The Tracker's own price-check screens (`public/pricecheck.js`, proxy `api/price-check.js`) go on the drop list. |
| **Drop:** bug reports, `public/app.js` (old build), `admin/edit-property` (unused), "One-time sync" button, price-check screens, the old `poc_comments` / `rahool_comments` / `prashant_comments` / `manager_comments` fields | **Keep** `pricing_comments` (a live column) and `poc_comments_at` (silences reminders). |

### Supply Forms
| Bring over | Notes |
|---|---|
| Form 1 Visit schedule, Form 2 Audit, Form 3 Token request, Form 5 Co-owner & loan, Form 9 Key handover | Each writes many `properties` columns. Sends: Form 1 WhatsApp + Calendar; Form 2 WhatsApp + Calendar "done"; Form 3 mail + WhatsApp; Form 5 nothing; Form 9 mail + WhatsApp (3.4). |
| Admin panel (property edit of ~150 columns, replicate, Cancelled pre token, add society, users), My properties | "Cancelled pre token" writes **Transaction Management's** `deals`, `cancel_requests`, `activity_log`. |
| **Drop:** Forms 4, 6, 7, 8 | Closed to everyone with a 403 ("done in the CRM now"). The 17 Dec date is *(comment only)*. |

---

## 3. Background work: every job, and what breaks if it stops

### 3.1 Direct Inventory

| Job | When | Reads | Writes | If it stops |
|---|---|---|---|---|
| **supply-sync** | Render cron, every 10 min (also when someone opens Pipeline) | Properties `cp_inventory_status` (`direct_stage`, `supply_status`, visit date) | `inventory.stage`, `stage_reason` | Closure stages and Forms / Tracker visit changes stop reaching Direct leads. |
| Bonvoice call-log pull (runs inside supply-sync) | every 10 min | Bonvoice PBX | `call_logs` | The webhook still fills `call_logs`; only dropped callbacks and handset calls are lost. |
| **assign-missing** | every 10 min | `users` scopes, `master_societies` | `inventory.assigned_rm_ids`, `assigned_mgr_id`, `activity_log` | **The only thing that gives scraped leads an RM**: every new feed lead is assigned by it 3–4 min after insert *(live)*. Unmatched leads go to the "Unallocated" user (184 open today *(live)*). |
| backfill-locality | every 10 min | `master_societies` | `inventory.locality` (no log), overwriting every value that differs | Localities stay as scraped. |
| **ai-call-push** | every 10 min | `ai_calls` tagged want-to-sell | new `inventory` rows (qualified, auto-assigned) | calling-console (and possibly Bolna) sellers never become leads. |
| meeting-calls | every 10 min | Meetings DB `call_history`, `meetings` | `meeting_app_calls` (also deletes rows), transcripts | New Meetings-app calls and late transcripts stop arriving (old rows stay). `MEETINGS_DATABASE_URL` is set in the Render dashboard (the job ran 22 Dec *(live)*) but not in render.yaml: re-creating the service from the blueprint would drop it, and the job would then skip with no error. |
| **Auto-dialer thread** | every 3 s, inside each web worker; one wins an advisory lock | `dial_queue`, `dial_campaigns` | `dial_queue`, `dial_campaigns` (`call_logs` comes from the webhook and the pull); rings the RM, then the seller | Campaigns stop dialing. `DIALER_ENABLED` defaults to on. Only 2 campaigns ever ran, the last on 18 Aug *(live)*. |
| Live-call rules (on request) | when an RM marks a result | | follow-up +3 h / +6 h, stored as a **date** shifted into 10:00–19:00 IST (a miss after 16:00 lands tomorrow); **10 misses on a never-connected lead = auto-rejected** | |
| **Outside hourly lead feed** (not in any repo) | all day, at :16 past the hour *(live)* | 99acres, housing.com | inserts straight into `inventory` (147 leads in the last 7 days), **using Direct's owner database login** | **Rotating Direct's DB password or moving the DB stops the lead feed silently.** Who runs it is unknown. |
| Sheet push (`/api/sync/sheet`, Apps Script) | trigger still installed daily, but **dead since Aug**: last row synced 29 Aug *(live)* | a Google Sheet | would insert leads (assigned on arrival) and overwrite source, city, locality, society, price and seller name | Nothing today. Its overwrite rules matter only if someone revives it. |
| supply-sync's overwrite | every 10 min | | rewrites `stage` and `stage_reason` on every run for leads with a `direct_stage` or a visit date (valid Direct ids, newest row wins), with **no per-lead log** | (a stage can change with no trace in Logs) |
| DB triggers on `inventory` | on every insert (search index also on update) | | duplicate `listing_link` dropped (a rejected, unarchived lead would be reopened; that has never happened *(live)*), OH-ID, default follow-up, society-fix rename, search index | These live in the database and keep running whatever app writes. |

Who calls Direct (URLs to re-point):
- Bonvoice webhook `/api/bonvoice/webhook`
- calling-console (`DI_AI_CALLS_URL` / `DI_AI_CALLS_TOKEN`): `/api/ai-calls/ingest`. The endpoint also accepts Bolna's raw payload, but no code shows Bolna set up to call it.
- Apps Script: `/api/sync/sheet` (dormant), `/api/sync/oh-pricing` on Fridays plus other runs *(live)*
- Callers may use either hostname: Direct's Vercel front proxies `/api/*` to Render, so both must be re-pointed or redirected.
- `/api/visits/forms-webhook`: no caller found, likely dead

Separate app in the same repo: **OH-Supply_meta** (Vercel) is the Meta lead-ad landing page with SMS OTP (Kaleyra). It writes `meta_ads_responses` and `meta_otp_verifications` **in the Direct DB**, and reads Properties `master_societies`. An Apps Script mirrors the responses to a Sheet every 5 min, **using a raw Direct `DATABASE_URL` stored in the script** (rotating the DB password breaks it). Nothing turns those rows into leads automatically; they were bulk-loaded once by hand (`lead_source='meta'`).

Other services read Direct's `oh_pricing` (filled by the Friday script): the Tracker, direct_demand_portal and the CP portal (board and detail OH price). The sync deletes and refills each sheet's rows, so readers can briefly see a partial table.

Direct also reads Properties `master_societies.category` (L1 / L2 / L3), a column no migration in any repo adds (added by hand on 14 Dec). The Direct DB session time zone is GMT *(live)*: compute day boundaries in IST. On the pooled Neon URL, never run session-level `SET` or `pg_dump`: on 16 Dec an empty `search_path` leaked to other clients.

Assignment rules a port must copy exactly: society, then micro market (via `master_societies`), then city, then Unallocated; among several matches **the lowest user id wins** (two RMs on one society never share its leads); one RM per lead; manager = the RM's first `manager_ids` (the cron keeps the old one if none); an RM sees only leads assigned to them, a manager sees their cities (Noida includes Greater Noida).

### 3.2 CP Inventory Portal

| Job | When | Reads | Writes | If it stops |
|---|---|---|---|---|
| **3 syncs inside `GET /api/admin/submissions`** (board loads, not "load more") | each page load, **viewers included** (a read-only viewer's page load writes) | Properties `properties.visit_submitted_at`, unit fields; `cp_inventory_status` | `submissions.status` / `status_reason` (= the DB's `supply_status`) / tower / unit / floor + `submission_events`. Match keys differ: visit sync `lead_id = public_id`, unit sync `uid = forms_uid`, status sync `cp_id = public_id`. Only Visit Cancelled is final: Rejected can be revived. | CP statuses only update when someone opens the board (or the cron runs). `status_reason` is overwritten on every matched row, final ones included, and a reason-only change writes no event. |
| `cron_sync_cp_status.py` (status sync only) | "every 5 min" *(comment only)*; scheduled by hand on Render if at all: **check** | `cp_inventory_status` | `submissions.status`, `status_reason`, `submission_events` | Same as above. |
| RM auto-assignment | on each new submission | `society_rm_mappings`, `rms` | `submissions.listing_rm_id` | New CP flats have no RM. Order: society mapping (even to an inactive RM), then the lowest-id active manager, then the lowest-id active RM in that city; staff adding on behalf use their own RM id. Reassigning a listing RM changes only that flat, **unless the "society" mode is picked** (off by default); then it rewrites `society_rm_mappings` for future flats in that society, which Meetings also reads. |
| Duplicate detection | on each new submission | Properties `properties`, CP `submissions`, Direct `inventory` | match fields; exact live match = auto-Rejected "Duplicacy" (the row is saved and the CP still gets a 409); fuzzy, unit-less, rejected-match and **any Direct `inventory` match** (society + BHK + floor, rejected leads included) go to Unapproved. The same branch is copied in three places (CP, staff on behalf, relay). | Duplicates get in. |
| Status auto-moves | on actions | | counter-offer → Offer; CP reply → Offer / Price Rejected; book visit → Visit Requested; schedule visit → Visit Scheduled; cancel → Visit Cancelled | |
| New-submission email (Gmail SMTP) | on new submission | legacy `channel_partners` role rm | | **Probably already sends nothing** (RMs moved to `rms`; one DB query would tell). Only sent when the new row is `Submitted`. |
| OTP SMS (Kaleyra) | at CP login | | `otp_tokens` | CPs can't log in. |
| Apps Script: new CPs (schedule set by hand, "daily" *(comment only)*), CP details at 00:00 and 12:00 (if its trigger installer was run) | Google triggers | a Sheet | `channel_partners` (new rows; name, **email**, city, company, micro markets) | CP list goes stale. |
| Unknown callers: acquisition-prices sync ("weekly" *(comment only)*), submissions export to Sheets ("every 15 min" *(comment only)*) | | | `acquisition_prices` (truncated and refilled; nothing reads it) | Sheet mirror stops. |

Who calls CP (URLs to re-point):
- Apps Script: `/api/sync/channel-partners` (inserts new CPs only, no email), `/channel-partners/update`, `/acquisition-prices`, `/submissions` export, and `/collated-data` (answers 200 with no auth and no write: retire it with a 410)
- CP's Vercel front also proxies `/api/*` to Render: both hostnames must be re-pointed or redirected.
- The mobile sales app's relay: `/api/relay/submissions/on-behalf`. No caller found in these repos.

### 3.3 Supply Closure Tracker

| Job | When | Reads | Writes | If it stops |
|---|---|---|---|---|
| **WhatsApp follow-up reminders** (Interakt) | Vercel cron 10:00 and 18:00 IST | `properties.followup_dates`, `poc_comments_at`, `legacy_edits`, `users.phone` | sends 1 message per POC; `activity_logs`, `wa_interakt_id` | POCs get no nudges. **If both apps run it, POCs get every reminder twice.** |
| **`trg_cp_inventory_status`** (database trigger; first created by this repo's SQL, **changed by hand in the live DB this month**) | INSERT on `properties`, or UPDATE of **15** columns *(live)*: `status_override`, `is_token_refunded`, `lead_id`, the 9 `*_submitted_at`, **`is_dead`, `replicated`, `schedule_date`** (any app). A second trigger deletes the row when a property is deleted. | `properties` | `cp_inventory_status`, including `visit_scheduled_date` from `schedule_date`. `direct_stage` and `valid_direct_id` are **generated columns** (`valid_direct_id` = id starts OHLND / OHLGD / OHLGHD; `direct_stage` = `cp_direct_stage_for(supply_status)`) *(live)* | Lives in the database, not the app: keeps running. Live `cp_supply_status` checks `is_dead` first (Visit Cancelled), then `replicated` (OH Rejected). **Never run the repo's `cp-inventory-status-migration.sql` again**: it would put back the old 12-column trigger and drop those rules. |
| Submissions mirror | after a Tracker status change on a live CP lead (`OHLGC`/`OHLGHC`/`OHLNC`; not `LEGACY-*`, not when Forms sets `is_dead`); admin bulk button | `cp_inventory_status` | CP DB `submissions.status`, `status_reason` (matched on `forms_uid`), unconditionally: overwrites CP's final "Visit Cancelled", writes '' when blank, no `submission_events`, no "Duplicate Rejected" remap | CP's own sync covers it only on board load or its cron. Today **two writers** compete for the same columns (CP matches on `public_id`). |
| Polling | browser, every 30 s | `/api/properties` | | |
| Bug report notice | on new bug | | webhook mail to Saransh | (tickets left behind) |

Rules hidden in the Tracker's writes, which a port must keep:
- Every status change on a live flat sets `is_token_refunded = (status = 'Cancelled Post Token')` (on `LEGACY-*` rows it goes to `legacy_edits` and the flag is never set; if the lock check itself fails, the write goes ahead). Transaction Management treats that flag as a post-token cancellation (ledger, pay sheet, AMA requests), and the Tracker then locks the status for good. **Picking Cancelled Post Token cancels the deal in Transaction Management.**
- Token approval is refused until `token_request_email_sent` is true. There's no "someone else decided" check (plain UPDATE). Approvers are three hard-coded emails, not a role. A "not approved" remark is saved as a `property_notes` note.
- Only status, POC, priority, follow-up date and comment changes are logged; **offer price, brokerage and the scores leave no log**.
- Other writes to keep: `legacy_edits` (every edit to a `LEGACY-*` row), `token_approval_reads`, `access_requests`, `dashboard_users` (roles, force logout for everyone).
- A note silences the reminder only when written by a commenter or by the flat's POC (matched on `dashboard_users` name); on `LEGACY-*` rows only a commenter counts.
- Approving a token can make Transaction Management's sync job send the **Deal Terms email to the seller** (₹0-token deals; see 10.6).

Outside services it uses: Gmail read-only (service account impersonating the sender's mailbox; reads the token and Deal Terms threads), Transaction Management API (`X-Supply-Key`: seller app, deal terms, KYC files, paper uploads), published Google Sheet (`LEGACY-*` rows), Cloudinary, Supply CRM (price check).

### 3.4 Supply Forms

Nothing is scheduled. Every effect fires after someone submits a form. The app also **runs DDL on the shared Properties DB every time it boots**: `CREATE TABLE IF NOT EXISTS` for six tables (incl. shared `activity_logs` and `wa_interakt_id`), 19 indexes, `ADD COLUMN IF NOT EXISTS` on `properties`, `users`, `activity_logs`, `master_societies`, `wa_interakt_id`, a **foreign key** from `wa_interakt_id.log_id` to `activity_logs`, the `wa_fill_name` function and trigger, and a one-off `floor` int→text change. Boot also writes data: it makes two hard-coded emails super users if there's none, updates (never creates) about 25 users' phones and roles if no user has a phone, and seeds societies if the table is empty. Any DDL error stops Forms from starting.

| Effect | Trigger | Writes / sends | Notes |
|---|---|---|---|
| **Token request email** (Gmail, **sent from the logged-in person's own mailbox**, with PDF + cheque + KYC attached) | Form 3 "Send" | to `support@`; `txn_mgmt_thread_id`; `activity_logs` `email_token_request` | Transaction Management replies into this thread, uses the first `email_token_request` as the CP cutover date and the **latest** one as the token date on its board, Bird's Eye and pay sheet (so a resend from another app moves that date). Supply CRM uses it for token counts. **The action name must stay the same.** Test UIDs OHGC1001 and OHGD1818 reroute the mail. Refused (400) without the cancelled cheque unless the token is ₹0 or the model is Brokerage. A second send needs `force` (409 otherwise); each form keeps its `*_email_sent` flag. |
| **Key handover email** | Form 9 "Send" | owners + CC supply@, bookings@, accounts@, broker, city head, managers, assigned_by and token_requested_by staff; threads into `email_thread_id` | Transaction Management already sends its own key-handover acknowledgement too (two senders today). |
| **WhatsApp (Interakt)** | visit scheduled / completed / reassigned / cancelled, token request, key handover | staff + all top managers + managers of anyone involved. Key handover instead goes to Saurabh, top managers, the submitter and a fixed number, and **messages `contact_no` (often the CP's number), `co_owner_number` and `cp_phone`**. | In live forms only one hard-coded number and "Saurabh" are used; the others sit in retired Form 6 code. A Form 2 re-submit sends the "visit completed" WhatsApp again. |
| **Google Calendar** | schedule (create), reschedule / reassign (update), visit done ("✅ DONE"), cancel (delete) | `gcal_event_id`, invites with `sendUpdates=all` | Uses the scheduler's Google token, else `assigned_by`'s, else `field_exec`'s (external-API visits start at `assigned_by`); updates and deletes use the creator's token. |
| KYC files | upload | GCS bucket (private and shared with Transaction Management by its env name and setup; not provable from code) | URLs are signed on every response. |
| Cheque OCR | Forms 3 and 5 | Google Vision | |
| Slot guard | any visit write | blocks overlapping 30-min slots per **field exec** (the person visiting), under an advisory lock | Covers 8 write paths, with deliberate exceptions (admin edit only when RM/date/time changes, replicate of a submitted visit, a visit without RM or time). ~110 older overlaps remain. |
| External API `/api/external/{schedule,cancel,reschedule}` | **called by Direct and CP** with `X-Internal-Key` | inserts / updates `properties`; then WhatsApp + Calendar | If Forms goes away, Direct and CP visit buttons break unless Supply CRM takes this API over. Rules to keep: `/schedule` returns the live UID for a `lead_id`, but **mints a new UID when the lead's only row is cancelled** (returns `previous_cancelled_uid`; CP keeps pointing at the dead UID unless it reads that); names checked against active Forms users; inactive societies refused; sources `CP`, `Direct`, `CP Listing`; three city codes only; `/cancel` reason optional (keeps the old one). |
| Cancelled pre token | admin | **Transaction Management DB** `deals`, `cancel_requests`, `activity_log` | |
| Replicate | admin | copies every `properties` column except a reset list (form stamps, mail flags, threads, `status_override`, AMA, key handover, CP bills, `core_home_id`, Calendar ids) under a new UID; source gets `replicated=TRUE` | Other apps' columns outside the reset list are copied. |
| Token re-submit | Form 3 after "not approved", **only while the token isn't paid** (paid = transfer date, NEFT ref, `token_deal_submitted_at`, or a Transaction Management `token_amount` entry) | clears `token_approval*`, logs `token_approval_reopened` | Supply CRM's Approvals and Transaction Management read those columns. |
| Cancellations | Form 2 cancel, admin cancel ticks, Cancelled pre token, external cancel | Forms 2 and admin need a reason and store `"Cancelled : …"` / `"Cancelled Post Token : …"` in `cancel_reason`. **Cancelled pre token writes no `properties` column** (only Transaction Management + a Forms log row). Bug: Replicate copies the old `cancel_reason` onto the new live flat (one-line fix: add it to the reset list). |
| Add society | admin | Properties `master_societies` (all fields required, year 1950–now, coordinates inside NCR, case-insensitive duplicates refused) | Direct's crons and OH-Supply_meta read that table. |
| WhatsApp record | every send | `wa_interakt_id` with `uid` and `log_id` (FK to the `activity_logs` row) | Keep writing it, or delivery checks break. |

Things Transaction Management needs from Forms:
- It sets `token_deal_submitted_at` / `pending_request_submitted_at`, which open Forms 5 and 9 (it also stamps `final_submitted_at`, `ama_submitted_at`, `token_request_email_sent`).
- It reads `txn_mgmt_thread_id`, `email_token_request` (first one = CP cutover, `relay.py`; latest = token date, `properties.py`) and `email_pending_amount`. Its Remarks history reads `dashboard='Forms'` rows only: `token_request_submitted` (`is_draft`), and **any** row whose `details.changes` has `token_remarks` (`token_request_resubmitted`, `admin_edit`). File stamps read every row for the flat and use `dashboard` only as a label.
- Forms also **reads** Transaction Management's DB: the Form 3 token-paid check and the pre-token cancel (refused if a token payment exists).
- **It sends Gmail as Forms users**: it reads `users.google_refresh_token` (Properties DB) and uses the same Google OAuth client as Forms. If Forms' login stops refreshing those tokens, or a new login replaces Forms' client, Transaction Management's token-payment mails break.

---

## 4. Other services whose data this touches

| Service | What it reads or writes that the merge touches | Risk |
|---|---|---|
| **Transaction Management** | Reads `properties.token_approval*`, `is_token_refunded`, `txn_mgmt_thread_id`, `email_token_request` and `dashboard='Forms'` logs; reads Properties `users` (`name`, `email`, `phone`, `is_manager`, `is_top_manager`, `managed_team`, `google_refresh_token`, gated on `is_active`). In the CP DB it touches **only `channel_partners`**: reads and writes PAN / KYC / email / docs, and **runs ALTER TABLE on it at every boot**. Forms writes its `deals`. The Tracker calls its API with one shared key (`SUPPLY_TRACKER_KEY` on their side). It also writes many `properties` columns and runs DDL on the Properties DB at boot: see **section 10**. | **High.** Keep the token email thread, the action names (one `email_token_request` per real send, in IST) and `dashboard='Forms'` on remark rows, or its token dates, CP cutover and remarks break. |
| **Openhouse Meetings** | Reads Direct `inventory` and `users` (price checks, WhatsApp box, micro markets); reads CP `channel_partners`, `cities`, `submissions`, `rms`, `society_rm_mappings`. Direct reads its `call_history`, `meetings`, `users`. | Low, as long as the tables keep being written the same way. |
| **Demand CRM** | Reads `cp_inventory_status`, `properties` (`core_home_id`, `is_token_refunded`, `cancel_reason`). | Low (trigger stays in the DB). |
| **Demand-Dashboard** | Writes CP `channel_partners.email` only. | Medium: `channel_partners.email` has three writers (CP's Apps Script, Demand-Dashboard, Transaction Management); last write wins. |
| **DB-manager** | Creates and edits staff in CP `rms` / `channel_partners`, the Tracker's `dashboard_users` and Forms' Properties `users`. | Medium: another writer of every user table. |
| **direct_demand_portal** | Sets `properties.direct_demand_priority` (Tracker's priority page); reads `cp_inventory_status.supply_status` and Direct `oh_pricing`; **runs ALTER on `properties` at startup**. | Low–medium. |
| **calling-console** (and possibly Bolna) | Pushes calls to Direct `/api/ai-calls/ingest`. | Re-point the URL. |
| **Bonvoice** | Webhook to Direct. | Re-point in Bonvoice's settings. |
| **Google Apps Scripts** | Direct: sheet sync, OH pricing. CP: CP list, CP details, acquisition prices, submissions export. | Re-point each trigger; the code isn't in any repo for two of them. |
| **Mobile sales app (relay)** | CP `/api/relay/submissions/on-behalf`. | Re-point; no caller found. |
| **Core API** | Only from retired forms. | None. |
| **Acquired-property-dashboard, OPENHOUSE-STUDIO, Demand-Dashboard** | Read `properties` columns (`core_home_id`, `is_token_refunded`, `cancel_reason`). Acquired-property-dashboard also creates / alters `wa_interakt_id` and has its own WhatsApp sender. OPENHOUSE-STUDIO prints a fix query (`UPDATE channel_partners SET role='cp'`) that, if run by hand, would strip CP-portal admins. | Low. |
| oh-tickets | No link from any of the four. | None. |

---

## 5. Users and logs: what "one app" has to join

**Users live in five places.** Several other apps read or write each of them, so they can't simply be replaced:

| Table | Database | Used by |
|---|---|---|
| `users` | Direct | Direct, Supply CRM (login), Meetings (reads) |
| `rms`, `channel_partners` | CP | CP, DB-manager (writes both), Meetings (reads both); Transaction Management, Demand-Dashboard and CP's Apps Script write `channel_partners` only |
| `dashboard_users` | Properties | Tracker, DB-manager (writes) |
| `users` (with `managed_team`, `phone`, `allowed_forms`, Google tokens) | Properties | Forms (reads `managed_team`), Tracker (the only writer of `managed_team`), price checks, Transaction Management (reads phone, team, Google tokens), DB-manager (writes) |

People are linked to flats **by display name**: Forms' `assigned_by`, `field_exec` and `token_requested_by`. A rename breaks visibility, WhatsApp and Calendar.

**Logs live in three tables with three shapes:** Direct `activity_log` (field-level before / after), CP `activity_log` plus `submission_events` (timeline), and the shared Properties `activity_logs` (`dashboard` = 'Forms' / 'Supply Dashboard'). Merging them on screen is easy, as one Logs page that reads all three. When Supply CRM writes, it should keep writing to the table and action names that others read, with `dashboard='Supply CRM'`. The exception: rows other apps look for must keep their exact names and details shape (Transaction Management needs `dashboard='Forms'` **only for its Remarks history**; it reads `email_token_request` from any dashboard, so the real risks there are duplicate rows and the time zone, see section 10): for Transaction Management, `email_token_request` and `email_pending_amount` (any dashboard), and `token_request_submitted` (`is_draft`), `token_request_resubmitted` and `admin_edit` (`details.changes.<field> = {old, new}`) with `dashboard='Forms'`; `visit_submitted` / `visit_resubmitted` for our own price checks and units.

---

## 6. What runs twice or stops when an app is switched off

| If Supply CRM takes over… | Must turn off in the old app | Else |
|---|---|---|
| WhatsApp follow-up reminders | Tracker's Vercel crons | double reminders |
| Direct's 10-min cron jobs | Render cron `direct-inventory-crons` | low: assignment re-checks the empty RM list and AI-call push locks the row, so both are safe twice. The risk is the rules drifting between the two copies. |
| Auto-dialer | `DIALER_ENABLED=0` on Direct | **two dialers → one RM rung for two sellers at once** (queue rows are claimed safely, but the "RM is free" check isn't locked across apps, and it only looks at one campaign, so **even one app rings an RM twice** if they're in two running campaigns) |
| CP status sync | the CP cron + the GET-time syncs | two writers (already the case with the Tracker) |
| Forms' sends (mail, WhatsApp, Calendar) | the Forms pages | double mails / invites |
| Forms' external API | point Direct / CP at Supply CRM | visit buttons break |
| Supply Forms boot DDL | (stays in Forms until Forms is off) | |

Jobs that live in the database (inventory triggers, `trg_cp_inventory_status`, `trg_wa_fill_name`) keep running whoever writes. Nothing to move.

---

## 7. Decisions needed before building

1. **The CP-facing app.** Do channel partners log in to Supply CRM (phone OTP through Kaleyra, a phone-sized app), or does the CP PWA stay as it is for now and only the staff side moves?
2. **Token approval.** The current rule says tokens are not approved in Supply CRM. Merging the Tracker means approve / not-approved has to move here sometime. (The tested design is saved in CLAUDE.md.)
3. **Emails sent from people's own Gmail.** Forms sends the token and key-handover mails from each person's mailbox, using their stored Google refresh tokens, and makes Calendar invites. Moving that needs the Gmail and Calendar scopes on Supply CRM's Google login, **with Forms' own Google client (id + secret)**, because Transaction Management sends mail with the refresh tokens that client issued and logs in with the same client id (10.4). Or keep Forms 1, 2, 3, 5 and 9 in Forms until last.
4. **Which user table wins**, given section 5.
5. **The real `trg_cp_inventory_status`.** Settled by the Tracker review *(live)*: 15 columns, `is_dead` and `replicated` branches, generated `direct_stage` / `valid_direct_id`. Live definitions read on 22 Dec: `docs/live-cp-inventory-status.sql`. Never re-run the repo SQL. **The trigger disagrees with the Tracker's screen on 243 flats** *(live)*: 138 refunded flats where an old manual status (e.g. Negotiation) beats Cancelled Post Token, and 105 cancelled visits revived by a later manual status that stay "Visit Cancelled". It also ranks Hold (8) and Price High (3), which the Tracker ranks 0, and turns replicated source rows into OH Rejected. CP and Direct read this table, so they show those flats wrongly today. Supply CRM already uses the Tracker's rule (`units.tracker_status`).
6. **OH-Supply_meta landing page** (Vercel, Meta ads): keep it separate?
7. **Background work on Supply CRM's web service.** Keep-warm already starts per worker in `gunicorn.conf.py` (`post_worker_init`, commit `57f8398`). The dialer must do the same, or run in a separate worker service (Direct starts its dialer at import, in `wsgi.py`). The 21 Dec deadlock came from the app being loaded in gunicorn's parent process: the parent held 362 MB while the workers were idle. That `--preload` comes from Render (`GUNICORN_CMD_ARGS`) is inferred, not seen in any config: check with `echo $GUNICORN_CMD_ARGS` in the Render shell.

## 8. Bugs seen while reading (not fixed, for the owners)
- CP: `OTP_ENABLED` defaults to false. When it isn't set, `/auth/phone-login` logs anyone in with only a phone number, staff and CP admins included. If `KALEYRA_API_KEY` is unset, any 6 digits pass the OTP check. **Check both on Render.**
- CP: the relay key acts as any CP on all CP endpoints.
- CP: counter-offer crashes (500) for RMs and managers, so only admins can send one. Schedule, reschedule, cancel, bulk-schedule and counter-offer skip the RM's scope check. `public_id` generation races under concurrent submissions in one city (the lock only covers the last existing row). The live DB has a unique index (`uq_sub_public_id`, created by hand, not in code) and no duplicates *(live)*, so a clash makes the CP's submission **fail** instead of duplicating. After number 9999 in a city every new submission would fail (the "latest" is found by a text sort, so `…9999` beats `…10000`); highest today: OHLNC 4658, OHLGHC 3424, OHLGC 2558 *(live)*.
- Tracker: `JWT_SECRET` has a hard-coded fallback. Login doesn't check who the Google token was issued for (`aud`) or `email_verified`. The cron secret can go in the URL, and `diag` mode (with the secret) sends a real WhatsApp to any number. Scope matches names by substring, and the reminder cron falls back to the first name to find a phone, so it can WhatsApp the wrong person.
- Forms: the session secret falls back to a fixed string, CORS is fully open, and KYC upload only checks login. **Prefill endpoints return a flat's whole row (bank and KYC included) to any user with form access, with no visibility check**, and `/api/schedule/uids` lists every UID.
- Direct: the JWT carries role and scope, and the database isn't checked again, so deactivating someone takes effect only after up to 7 days. The Bonvoice webhook is open when its secret is empty.

---

## 9. Everything that can go wrong during the merge

Each line: what can happen, then how to avoid it. Grouped by kind. "Old app" = Direct, CP, the Tracker or Forms. "Overlap" = the weeks when the old app and Supply CRM both run.

### 9.1 Jobs running twice (the overlap)
| Problem | How to avoid |
|---|---|
| WhatsApp follow-up reminders sent twice a day to every POC. | Turn off the Tracker's Vercel crons in the same deploy that turns ours on. One switch (env flag) per job, off by default. |
| **Two auto-dialers: one RM rung for two sellers at once.** (A queue row can't go out twice.) Direct's advisory lock only covers Direct's own workers, unless ours uses the same lock number. Port the "RM is free" check across campaigns, not as it is. | Ours uses the same `pg_advisory` lock id (741926305) on the same DB, or Direct's is set to `DIALER_ENABLED=0` first. |
| Auto-assignment run by both crons: safe twice (the UPDATE re-checks the empty RM list, so no double rows); the risk is two copies whose rules drift. | Only one assign job on at a time; port the rules exactly (`services/assignment.py`). |
| AI-call → lead run by both: safe today (the call row is locked `FOR UPDATE` and the stamp checked in the same transaction); a port that drops the lock would make two leads from one call. | One job only; keep the lock and the stamp check in one transaction. |
| CP status written by three writers (CP's sync, the Tracker's mirror, ours): flips back and forth; Tracker writes '' when blank. | Ours replaces all three; switch the others off together. Pick one match key (`public_id` or `forms_uid`). |
| Forms' emails, WhatsApp and Calendar invites fired by both apps when the same form is submitted in both. | A form is either in Forms or in Supply CRM, never both: retire each Forms page (403) the day ours goes live, as Forms 4/6/7/8 were. |
| Bonvoice call-log pull in both: harmless upserts, but double API load. | One job. |

### 9.2 Jobs that stop (gaps)
| Problem | How to avoid |
|---|---|
| **Scraped leads stop getting an RM** if assign-missing stops (it's their only assignment): RMs see nothing new. | Port it before switching off Direct's cron. Check after the switch: the count of open leads on the **Unallocated** user doesn't grow (unmatched leads go there, so an empty-RM count stays 0 even when nothing works). |
| Closure stages stop reaching Direct leads (supply-sync) or CP flats (status sync). | Same: port, then switch, then compare stage counts with the old numbers. |
| AI-call sellers (calling-console, possibly Bolna) stop becoming leads. | Port ai-call-push and re-point the ingest URL on the same day. |
| Meetings calls stop appearing on leads. | Port meeting-calls; it needs `MEETINGS_DATABASE_URL` on our Render service (set in Direct's dashboard today, missing from both render.yaml files; Supply CRM's own service lacked it on 21 Dec). |
| The CP status cron may not even be scheduled today (only a docstring). Switching off CP's board means **nobody** runs those syncs. | Ours must run them on a schedule, not on page load. |
| An Apps Script keeps calling a URL that is gone: CP list / CP details / OH pricing stop updating, **silently** (scripts don't alert). | List every script with its owner; re-point before turning the old URL off; leave the old endpoint answering 410 with a message for a while. |
| Two callers have no code in any repo (acquisition-prices sync, submissions export to Sheets) and the relay caller is unknown. | Find them in Google (script owner's account) before turning CP off. Check the old app's logs for who still calls each URL. |
| **The outside hourly lead feed writes with Direct's owner password.** If the password is rotated or the DB moves, leads stop with no error. | Find who runs it (Neon's connection log, or the scraper's owner) before switching anything off. The sheet push is dormant: low priority. |
| `oh_pricing` stops refreshing if the Friday script's URL dies: the Tracker, direct_demand_portal, the CP portal and our OH price go stale. | Re-point with the others. |

### 9.3 Addresses and keys
| Problem | How to avoid |
|---|---|
| Direct and CP call Forms' `/api/external/*` with `X-Internal-Key`; if Forms goes, their visit buttons fail with an error mid-action (Direct holds a row lock during cancel and reschedule, and an open transaction during schedule). | Ours keeps the same paths and key until both are gone; or switch Direct / CP off first. |
| Bonvoice webhook still points at Direct after Direct's web service is turned off: results arrive late (the dialer asks Bonvoice after 20 s; a stuck slot frees after 7 min) and dropped calls aren't logged. While Direct is up, its webhook writes the same tables, so nothing is lost. | Change it in Bonvoice the day Direct's web service goes. |
| Keys copied wrong between apps (`INTERNAL_API_KEY`, `SYNC_TOKEN`, `AI_CALLS_TOKEN`, `SYNC_SECRET_TOKEN`, `X-Supply-Key`, `BONVOICE_WEBHOOK_SECRET`, `INTERAKT_API_KEY`, CP's `RELAY_API_KEY`, `KALEYRA_API_KEY`, `GMAIL_APP_PASSWORD`, `CLOUDINARY_*`; calling-console's `DI_AI_CALLS_TOKEN`): 401s, or (Bonvoice) an open webhook if left empty. | Same names, values copied, checked with one call each after deploy. |
| Tracker → Transaction Management API uses one shared key (`X-Supply-Key`); Transaction Management trusts whoever holds it. | Reuse the same key from our server (no change on their side); a separate key would need their owner. |
| Google sign-in: our client id must allow the new origins; Forms' mails and invites need Gmail and Calendar scopes, which means a new consent screen for every user and Google's app verification for sensitive scopes. **Transaction Management sends mail with Forms users' stored refresh tokens through Forms' own OAuth client**: if Forms' login goes, those tokens stop being refreshed and its mails break. | Decide (section 7.3); keep Forms' OAuth client (same client id and secret) if we take over login, and plan the consent change ahead: Google verification can take weeks. |
| CP OTP SMS: Kaleyra sender `OHAVAN` and its DLT template are registered for exact text; a different message text is blocked by the carrier. | Send the exact same template. |
| Interakt templates are approved by Meta per name and text. | Reuse the same template names and parameters. |
| Cloudinary unsigned preset and the private GCS KYC bucket's service account. | Copy the same preset / credentials; never make the bucket public. |

### 9.4 Data written differently (same DB, different rules)
| Problem | How to avoid |
|---|---|
| **Status rules drift**: the Tracker's `getStatus` (browser), the live SQL trigger (disagrees with the Tracker on 243 flats, section 7.5), Direct's stage mapping, CP's mapping and ours all compute "stage" differently. A ported page can show or write a different stage than the old app did. | One status function, ported from `helpers.js` getStatus (already in `units.py`), tested row by row against the Tracker on a full copy of live data before switch. |
| The live trigger `trg_cp_inventory_status` isn't the repo version, and our writes to `properties` fire it. | Read: `docs/live-cp-inventory-status.sql` (22 Dec). Re-read it before relying on it, since it was changed by hand once; never re-run the repo SQL. |
| Locks and guards in the old apps get lost in the port: Cancelled Post Token can't change (Tracker, admins included) and sets `is_token_refunded` (cancels the deal in Transaction Management), token approval needs the token mail sent first, a POC note silences reminders, no cancel after AMA signed (Forms), no un-cancel, slot guard per field exec, CP flats with a `forms_uid` can't be moved by hand at all (without one they can go to any stage), 8-second misclick window for follow-up dates. | Make a checklist from each old route; one test per rule. |
| **Flat UID collision**: Forms makes the next UID as `MAX(uid)+1` with no lock; two apps (or two people) scheduling at once get the same UID, and one insert fails. It's already possible today; two apps make it likelier. | One place generates UIDs, under a lock (`SELECT … FOR UPDATE` on a counter, or an advisory lock). |
| CP `public_id` generation races (it locks only the last existing row) and breaks after `…9999` in a city. A live unique index (`uq_sub_public_id`) turns both into **failed submissions**, not duplicates *(live)*. Direct's OH-ID is safe (counter row `FOR UPDATE`, DB trigger; only Gurgaon, Noida, Ghaziabad). | Generate `public_id` in one place under a real lock (counter row or advisory lock), with a numeric sort; don't generate OH-IDs in our code. |
| People linked by display name (`assigned_by`, `field_exec`, `token_requested_by`): a slightly different spelling from our dropdown breaks visibility, WhatsApp, Calendar and CC lists. | Dropdowns read the exact names from Properties `users`; never free text. |
| Forms Replicate copies every column including other apps' columns. | Port with the same reset list, or leave it in Forms. |
| Forms' `COALESCE` / "fill only if empty" rules (co-owner KYC, emails, `deal_bank_*`) replaced by plain writes: data wiped. Owner KYC URLs are already plain overwrites today (a blank wipes them). | Port the exact SQL; fix the owner KYC case on purpose. |
| Money units: Forms prices are LAKHS (some typed in rupees), deposits rupees; Direct pricing has its own units. | Reuse the existing `rupees()` rule; test with real rows. |
| Time zones: the DB sessions run in GMT *(live)*. `activity_logs.created_at` holds naive IST; `status_override_at`, `poc_comments_at`, `legacy_edits.updated_at` hold naive UTC; `token_approval_at` is `timestamptz`; Tracker crons are UTC on Vercel. | Keep each column's convention when writing; schedule crons in UTC on Render. |
| Forms runs `CREATE TABLE` / `ADD COLUMN IF NOT EXISTS` / indexes / an FK on the shared DB on every boot (and Acquired-property-dashboard also alters `wa_interakt_id`): a dropped or renamed column comes back empty under its old name, and any DDL error stops Forms from starting. Transaction Management does the same to CP `channel_partners`, and direct_demand_portal to `properties`. | No schema change to these tables while those apps run; new columns only, never renamed or dropped. |
| Writes to a table another app also writes (`channel_partners` by DB-manager, Transaction Management, Demand-Dashboard and an Apps Script; `rms` and `dashboard_users` and Properties `users` by DB-manager; `users.managed_team` by the Tracker): last write wins, silently. | Write only the columns we own; never full-row updates. |

### 9.5 Logs
| Problem | How to avoid |
|---|---|
| **Transaction Management stops working right** if action names or the details shape change, if `email_token_request` is logged twice, or if `created_at` is written in UTC (`dashboard='Forms'` matters only for its Remarks history): it reads `email_token_request` (CP cutover = first, token date = latest), `email_pending_amount`, and `dashboard='Forms'` `token_request_submitted` rows with `details.changes` / `is_draft` (remark log). | Same action names and details shape; `dashboard='Forms'` on the remark rows; one `email_token_request` per real send; `created_at` in IST. Or Transaction Management is changed first by its owner. |
| Our token counts (performance, analytics) also read `email_token_request` first time. | Same. |
| Logs split by app: an action done in Supply CRM is missing from the old apps' Logs pages during the overlap. | Write into each app's own log table (with our `dashboard` / actor), so both old and new Logs pages show it. |
| Merged Logs page: three shapes, three time zones, and millions of rows; one query across three DBs gets slow. | Page by time, read each table separately, merge in Python; filters pushed into each query. |

### 9.6 Users and access
| Problem | How to avoid |
|---|---|
| Five user tables: someone added or deactivated in one is not in the others; a person can do something in Supply CRM they couldn't in the old app, or the reverse. | Pick the master (section 7.4); until then, each ported page checks the same table the old app checked (we already do this for price checks). |
| Direct's JWT keeps role and scope for 7 days; ours must re-read the role on every request (the Tracker and price checks already do). | Re-read per request. |
| Scope rules differ per app (Direct: city / society / micro-market arrays; CP: recursive manager team, listing RM; Tracker: name match + managed_team; Forms: visible names). A merged table can show RMs flats they shouldn't see. | Port each rule as it is; test with one real user of each role. |
| Hard-coded people (token approvers, Rahool-only scores, city-head CCs, "Saurabh", test UIDs that reroute mail, `test@openhouse.in` as Unallocated). | Copy them deliberately, one list in config; review with you. |
| Weak spots in the old apps (CP phone-only login when `OTP_ENABLED` is unset, CP relay key acts as any CP, open CORS, fallback secrets) copied over as-is. | Fix while porting, not copy. |

### 9.7 Our own server
| Problem | How to avoid |
|---|---|
| **Background threads started while the app loads deadlock the workers** when the app is loaded in gunicorn's parent (21 Dec outage; fixed for keep-warm in `57f8398`). Same trap for the dialer. | Start threads only in `gunicorn.conf.py` `post_worker_init`, or move jobs to a Render cron / worker service. |
| Memory: the live service showed a 512 MB limit on 21 Dec (render.yaml says `standard`, so the dashboard plan differs); each worker holds all caches and keep-warm loads the portals once per worker. Adding CP + Direct data, logs and the dialer can get it OOM-killed. | Watch `memory.current`; jobs in a separate worker / cron service; bigger plan if needed. |
| Database connections: we'd hold 6 pools on 5 databases (Direct, CP, Properties ×2 (read and write), Meetings, Transaction Management) × 2 workers, while the old apps still hold theirs; Neon has a connection limit per compute. No `connect_timeout` anywhere: one sleeping DB hangs a worker. Our pool size isn't a real cap either: when a pool is full, `db.py` opens an extra direct connection. | Small pools, `connect_timeout=10`, pooled (`-pooler`) Neon URLs. |
| Slow syncs inside page requests (as CP does) hit Render's timeout and show the 502 page. | Syncs only in jobs, pages read only. |
| Database bills: keep-warm and 10-min jobs keep every Neon compute awake all day. | Accept, or skip keep-warm at night. |
| One bad deploy now takes down all four apps' work at once (today one app failing leaves the other three). | Health check that only checks the app itself; quick rollback (Render "redeploy previous"); jobs in their own service so a web crash doesn't stop reminders. |

### 9.8 Testing and the switch itself
| Problem | How to avoid |
|---|---|
| **Testing sends real things**: calls (Bonvoice, local .env places real calls), WhatsApp (Interakt), SMS (Kaleyra), Gmail, Calendar invites, writes to Transaction Management's `deals`. | Every sender behind one `SEND_ENABLED`-style flag that is off locally and in tests; test numbers only; throwaway Postgres for writes (never prod). |
| Local copies of the old repos fall behind GitHub (Direct's already misses endpoints added after 16 Dec): we port old code and miss recent fixes. | Pull before porting each module; compare once more right before switch-off. |
| Users keep using bookmarks / installed PWAs of the old apps; the CP PWA's service worker keeps serving the old app for days. | Old apps show a banner, then redirect; CP's `FORCE_RELOAD_AFTER` and `/version` push an update. |
| Big-bang switch: everything changes on one day, and a problem can't be pinned to one module. | One module at a time, each with: port → compare on live data (read only) → switch job off in old app + on in ours in one step → check numbers next day. |
| No way back: if the old app's job was deleted, rolling back means writing it again. | Switch old jobs off with a flag, don't delete, until a month after. |
| People retrained on new screens mid-month (POCs, RMs, CPs, field execs): wrong clicks, double entry in both apps. | Old page read-only from the day ours is live. |
| Numbers look different after the switch (because of the rule differences above), and people stop trusting the new app. | Before switching, show both numbers side by side for a week and explain every difference (as done for analytics). |

---

## 10. Transaction Management: what can go wrong there

Reviewed 22 Dec from code only (HEAD `292d7ad`; nothing run or imported), plus one live read-only check. Transaction Management (TMD) is not being merged, but it reads and writes the same Properties DB, so it feels every change the merge makes.

### 10.1 What decides whether a flat becomes a TMD deal
A flat becomes a deal only when `token_submitted_at` is set **and** `token_request_email_sent` is true **and** it isn't `replicated`, its `city` is exactly `Gurgaon` / `Noida` / `Ghaziabad` (case-sensitive), and `source` lowercased is `cp` or `direct`. Anything else is skipped **with no log or error** (`services.py:584`, `properties.py:302-322`).
- Today every flat matches *(live)*: sources are only "CP" (4,244) and "Direct" (2,310); token flats are 372 Gurgaon, 364 Noida, 190 Ghaziabad.
- Trap: Forms' external API accepts the source "CP Listing" and **stores it as sent** (`external.js:130`; the map only picks the UID letter). Those flats would never become deals. None exist live today (sources are only CP / Direct), so no caller sends it yet; a port must store CP.

### 10.2 TMD writes the same `properties` columns the supply apps write
- **`is_token_refunded` + `cancel_reason`** (post-token cancel). It also cancels the deal **one way, for good**, whenever it sees `is_dead` (pre-token) or `is_token_refunded` (post-token) on a flat: refund pending, deviations closed, Core told `deal.cancelled`, flat dropped from the Demand pool (`services.py:612-683`, `deals.py:350-376`). **A wrong `is_dead` / `is_token_refunded` write anywhere (a test on prod, a status-rule bug) cancels a real deal permanently.**
- The form stamps `token_deal_submitted_at`, `pending_request_submitted_at`, `ama_submitted_at`, `final_submitted_at`, `cp_bill_submitted_at` and every `*_email_sent` flag; the deal payment and bank columns; owner emails; `ama_date`, `signed_ama_url` (also its e-sign loop); tower / unit / floor / area / owner names; `core_home_id`, `guaranteed_sale_price`, `deal_value`; `ap_details`, `demand_details`, `booking_details`.
- Several of these are trigger columns, so TMD's writes also change what CP and Direct show.
- It logs to `activity_logs` as `'Transaction Management Dashboard'` and `'Seller App'`. It doesn't touch `property_notes`, `wa_interakt_id`, `cp_inventory_status`, `dashboard_users` or `legacy_edits`.

### 10.3 Its own table changes when it starts
`create_app` adds columns to `properties` (CP bill fields, `co_owner_*`, **`token_approval`, `token_approval_by`, `token_approval_at`**, `deal_model`, `seller_brokerage_*`), creates `token_approval_reads`, alters `ap_details`, `legacy_properties` and `loan_applications` (plus an UPDATE there), and alters CP `channel_partners`. A renamed or dropped column comes back empty on its next restart.

### 10.4 Mail as staff, and the shared Google client
- TMD sends the token-payment, booking, Deal Terms-thread and acquisition-price mails **as the staff member**, with their `users.google_refresh_token` (Properties DB, only if `is_active`), exchanged with `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` (`gmail.py:35-42, 155-171`). A refresh token works only with the Google client that issued it.
- **The same `GOOGLE_CLIENT_ID` is also TMD's own login check** (`auth.py:85-86`). So TMD can't move its mail to a new client without changing its login too.
- If Forms' login is retired or replaced and tokens stop being refreshed, these mails fail with "Sign in to the supply forms app once".
- It also reads `name`, `email`, `phone`, `is_manager`, `is_top_manager`, `managed_team` for To / CC and WhatsApp: names must match exactly, and someone must keep `managed_team` up to date (today only the Tracker's Team page writes it).

### 10.5 Mail threads
Token-payment replies thread into `txn_mgmt_message_id` / `txn_mgmt_thread_id`, falling back to a search for the subject `"{uid} - Token Request"`. Deal Terms replies use `email_thread_id` / `email_message_id` and `"{uid} - Openhouse Offer"`. A ported Form 3 / 9 must keep both ids and the exact subjects, or replies go out as new, unthreaded mails.

### 10.6 Jobs
`POST /api/jobs/sync-source` (header `X-Job-Token`) creates deals, sends the **₹0-token Deal Terms mail to the seller once `token_approval = 'approved'`**, moves flats to AMA Req and handles Seller App events. Who calls it and how often is not in any config. The deal sync (without that mail) also runs on board loads, at most once a minute.

### 10.7 The ten most likely failures, most serious first
| # | Failure | Severity | How to protect it |
|---|---|---|---|
| 1 | Deals silently never created: a ported Form 3 sends the mail but doesn't set `token_request_email_sent`, or writes `city` / `source` in another spelling | Critical | Port Form 3's exact UPDATE; only the exact city and source values; a test send on a throwaway DB must create a deal |
| 2 | Real deals cancelled for good by a wrong `is_dead` / `is_token_refunded` write | Critical | Never write these on prod while testing; port the Tracker's and Forms' locks exactly |
| 3 | TMD's staff mails stop because Forms' login no longer refreshes `google_refresh_token`, or tokens come from a different Google client | High | Keep Forms' Google client (id + secret) for any login that stores refresh tokens |
| 4 | Token dates move: two apps (or a resend) log `email_token_request`, so the MAX (board, Bird's Eye, pay sheet) moves; a stray earlier row changes the CP cutover (MIN) | High | Exactly one `email_token_request` row per real send, from one app at a time |
| 5 | `activity_logs.created_at` written in UTC (Python `utcnow`, or `now()` in a GMT session): token dates and cutover shift by 5½ hours | High | Write `NOW() AT TIME ZONE 'Asia/Kolkata'` as Forms does |
| 6 | Seller mailed at the wrong time: a ported approval writes another value, approves twice, or flips a ₹0 deal | Medium-high | Only `approved` / `not_approved`; keep the "token mail sent" guard |
| 7 | Mail threads break (different subject, or the message / thread ids not stored) | Medium | Same subjects; store both ids |
| 8 | Remarks history loses rows written under `dashboard='Supply CRM'` | Medium | Log Form 3 and admin edits with `dashboard='Forms'` |
| 9 | POCs and managers dropped from TMD mail CCs and WhatsApps (name spelling, deactivation, `managed_team` not maintained) | Medium | Exact names from Properties `users`; port the Team page |
| 10 | Two writers on the form stamps and mail flags: a port that overwrites instead of `COALESCE` moves the stage backwards and resends mails; TMD's boot re-adds renamed columns; a moved Tracker without the same `SUPPLY_TRACKER_KEY` and upload-ticket format gets 401s | Medium | `COALESCE` stamps; never rename shared columns; copy the key and ticket format exactly |

### 10.8 Also
- **A pre-token cancel ported from Forms would write TMD's database** (`deals`, `cancel_requests`, `activity_log`). That breaks Supply CRM's rule of only reading TMD's DB, and it skips TMD's own cancel steps (no deviation close, no Core `deal.cancelled`). Better: ask TMD's owner for an endpoint, or leave that button in Forms / TMD.
- No supply hostnames are hard-coded in TMD. If TMD's own address changes, the Tracker's `TMD_API_URL` must change with it.
