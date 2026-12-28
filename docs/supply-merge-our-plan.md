# Merging the supply apps into Supply CRM: our plan

22 Dec 2026. Built on `supply-merge-inventory.md` (what the four apps do, checked against code and the live databases) and the team's `supply-merge-plan.md`. We keep that plan's order (Tracker → Direct → CP staff side → Forms) and its rule for each module (port → compare on live data → switch in one step → check next day → old job off by flag, deleted a month later). The changes below come from the detailed research. Each one says why.

Reviewed against the code of all five apps on 22 Dec (code only, comments and docs ignored); corrections applied. TMD's reply (`supply-merge-tmd-reply-sahaj.md`, Saransh, 22 Dec) applied too: its claims were checked against TMD's, Forms' and the Tracker's code. **No change will be made in TMD (user, 22 Dec): we adapt to TMD as it is.** The changes TMD offered (own key, read-only login, 'Supply CRM' log rows, pre-token cancel endpoint, new login error text) are not counted on.

**The rule that runs through every phase:** the databases stay the same, so every write we take over must look exactly like the old app's write: same columns, same values, same log rows, same time zone. Many apps read those tables: the four supply apps, Transaction Management (TMD), Meetings, Demand CRM, direct_demand_portal and Acquired-property-dashboard. A write that looks different breaks one of them.

---

## 1. What changed from the team's plan, and why

| Team plan | Ours | Why |
|---|---|---|
| Phase 0: "roles beyond admin" | **Rebuild login and scope first.** Today only active Direct Inventory admins can sign in (`api/auth.py:83`), our token carries the role, every API is `require_auth("admin")`, every frontend route bounces non-admins, and **no read API applies a scope** | Loosening the decorator alone would show RMs every city, Payouts and Approvals |
| Write rule: "timestamps in IST" | **Each column keeps its own convention** (table in 2.4) | `status_override_at`, `poc_comments_at`, `legacy_edits.updated_at` hold UTC. IST there breaks the reminders |
| Write rule: "fill form stamps only when empty" | **Decided per column** (D9) | Forms re-stamps `visit_submitted_at`, `token_submitted_at` (non-draft) and `final_submitted_at` on every re-submit; TMD stamps `final_submitted_at` with COALESCE, so the two already disagree |
| Switch reminder crons "in the same deploy" | **Swap between 10:00 and 18:00 IST**, our switch turned on explicitly | Vercel and Render are two deploys; every switch starts off |
| "Make the pool limit real" | **Size the pools per process; keep the overflow connection** | psycopg2's pool raises at once when full: a hard limit turns busy moments into errors |
| `connect_timeout` everywhere | **Dropped** | The supply databases have sleep turned off (user, 22 Dec) |
| Phase 1: notes, follow-ups, POC, priority, pricing comments, reminders, status, approval | **Plus everything else the Tracker does** (full list in Phase 1) | Otherwise the Tracker can't be retired |
| Phase 3: port duplicate detection and RM assignment | **Leave both in CP** while the CP partners' app stays. Staff "add on behalf" runs them too (`admin.py:3930-4008`), so ours calls CP's relay `POST /api/relay/submissions/on-behalf` instead of copying them (D13) | Two copies of the rules would drift |
| Phase 3: ask for a unique index on `public_id` | **Not needed**: it exists live (`uq_sub_public_id`). But CP's code doesn't catch the clash: it is a 500 for the CP | Highest number 4,658; the 9999 bug (text sort) is far off |
| (not in plan) | **A step to re-point every address** other services call, before any old web service goes | Direct's `/api/sync/oh-pricing` alone feeds OH prices to four apps |
| (not in plan) | **Decision on the live status trigger** (243 flats show differently in CP and Direct than in the Tracker) | Our status writes fire it |
| (not in plan) | **One record per action**: every edit names the lead / submission / Forms record it changes | Units shows one row per flat; a flat can have several records |
| (not in plan) | **The old app is blocked on the server, not by a banner** | A banner protects nothing; old APIs and buttons (e.g. Direct's Pipeline page running supply-sync) stay live |
| (not in plan) | **Phone screens** for Forms and the field | Forms is filled on phones |
| "Token approval design … not in this repo" | It is in `CLAUDE.md` (gitignored, local). **Fix it before use:** add the Tracker's guard (refuse until `token_request_email_sent`), reuse the existing `db.get_props_write_conn` (the saved copy re-adds it and calls `_checkout(pool_name=)`, but the argument is `name=`), keep the Tracker's read marks (`token_approval_reads`), and expect Forms as a third writer (a re-submitted rejected token clears the approval) | The saved design would crash and miss cases |

---

## 2. Phase 0: Foundations

### 2.1 Login and roles
- **Login token = who you are only** (email). Role, scope and team are read from the database on every request, as the Tracker and price checks already do. `/api/auth/me` must then read the database, not echo the token. Tokens live 7 days today.
- **Who may sign in** comes from the table each old app used, until D1 picks one master:
  - Direct RMs, managers, admins: Direct `users`. Direct creates unknown emails as inactive `rm` rows and an admin activates them; ours refuses unknown emails. Keep Direct's flow or replace it on the Users page.
  - Tracker POCs, managers, approvers: Properties `dashboard_users`
  - Forms users (field execs, POCs): Properties `users` (`is_active`, `allowed_forms`)
  - CP RMs, managers, viewers: CP `rms`; CP admins: `channel_partners.role='admin'` (+ `is_admin`). **CP identities are phones**; admin rows have no email and RM emails are optional, so a Google login can't match them until emails are filled in.
- **Each page checks the same scope rule its old app checked.**
  - Direct: admin all; manager by `cities` (Noida covers Greater Noida); RM only leads where they are in `assigned_rm_ids`; `consider_deleted` hidden except for admins and managers who ask. The society and micro-market arrays only drive assignment.
  - CP: recursive manager team and listing RM.
  - Tracker: name match + `managed_team`. Use an exact match, **not** the Tracker's substring match, which is a known leak. Tracker POC names come from `dashboard_users` (a blank name falls back to one built from the email); switching to `users.name` changes which leads a POC sees: compare first.
  - Forms: visible names.
  - **Every write checks scope too.** The Tracker's writes and CP's five visit/counter-offer actions don't; we don't copy that.
- **Our token's `sub` is a Direct `users.id`** and the login writes Direct `activity_log`. POCs, Forms users and CP RMs have no Direct id: the login log needs another home.
- **Who did it:** every ported write must record the old app's actor. CP needs a `channel_partners` / `rms` id (`submission_events.actor_*`, `activity_log.actor_id`), Direct a `users.id`, Forms a name. Map each Supply CRM person to those ids, or ported actions show as "System".
- **This ends the "Direct admins only" rule.** Your call, as part of D1.

### 2.2 Jobs
- **A separate jobs service** on Render: a cron runner like Direct's `run_all_crons`, not threads in the web workers (the 21 Dec deadlock). Each job has its own env switch, off by default. Fold the existing `supply-crm-price-checks` cron into it.
- **Turning one on is a deliberate act**, logged in the deploy notes, never a side effect of a deploy.
- **Cached flats:** `Cached.replace` only updates one worker; with 2 workers a person's edit can vanish on the next request. Use the pattern match answers already use: every write (web or job) bumps a version row, and each worker re-merges when it changes (`decisions.version()` in `api/units.py`). This also removes the "jobs show 10 minutes late" gap.

### 2.3 Senders
- One switch per channel: Bonvoice calls, Interakt WhatsApp, Kaleyra SMS (CP only), Gmail, Calendar. Off locally, in tests and in preview.
- **In production each one is turned on explicitly on its swap day.**
- Test numbers and test UIDs only. Forms reroutes only the **Gmail** of OHGC1001 and OHGD1818; their WhatsApps and Calendar invites still reach real staff, so ours must reroute every channel.

### 2.4 Write rules (one helper, used by every ported write)
| Rule | Detail |
|---|---|
| Checks read the database | Every check that guards a write (Cancelled Post Token lock, anything setting `is_dead` / `is_token_refunded`, token mail sent before approval, token paid before a Form 3 reopen, Form 3 "already submitted") reads the row inside the same transaction, never our cache (TMD, from its reply) |
| Update only the columns the action changes | Never whole rows. `channel_partners`: TMD, Demand-Dashboard, Apps Script, Forms (cp-bill) and CP's own pages write it. Properties `users`: Forms (login stores Google tokens; user admin) and the Tracker's Team page (`managed_team`); TMD only reads it |
| Time zone per column | `activity_logs.created_at`: leave it to the column default (naive IST), as the Tracker does. `status_override_at`, `poc_comments_at`, `legacy_edits.updated_at` = `NOW()` (naive UTC, DB session is GMT). `token_approval_at` = `timestamptz`. Direct and CP tables keep their own defaults |
| Form stamps | Forms re-stamps `visit_submitted_at`, `token_submitted_at` (non-draft) and `final_submitted_at` (D9). TMD's stamps (`token_deal_submitted_at`, `ama_submitted_at`, `_stamp_supply`) use COALESCE, `pending_request_submitted_at` is re-stamped by TMD: **never write any TMD stamp**; they gate Forms 5 and 9 |
| Log rows | Each app's own log table and exact action names, written **in the same transaction** as the change (the Tracker's are fire-and-forget and can be lost). `dashboard='Supply CRM'`, **except** any write that changes `token_remarks` (Form 3, admin edit), which logs `dashboard='Forms'` with `details.changes.token_remarks {old,new}` (TMD's Remarks history) **for good**: TMD's Remarks history and file stamps read only 'Forms', and TMD won't change. Action names and the `details.changes.<field> = {old,new}` shape stay either way. Cancellations log `cancelled_pre_token` / `cancelled_post_token` with `actor_name` (TMD shows who cancelled). Upload logs carry the new file URL in `details.changes` (TMD's file stamps search for it). Exactly **one `email_token_request` row per real send** (TMD: first = CP cutover, latest = token date). CP's `activity_log.dashboard` is fixed to 'CP Inventory'. **CP shows every `submission_events` row to the partner**, staff comments included: write there only what a CP may read |
| Values other apps match on | `city` exactly Gurgaon / Noida / Ghaziabad; `source` exactly CP / Direct (Forms stores 'CP Listing' as sent, and TMD would silently skip those flats; none exist live yet); `token_approval` `approved` / `not_approved`; status names exactly as the Tracker's list; KYC columns hold `gs://` references, never signed links; `cancel_reason` exactly "Cancelled : reason", "Cancelled Post Token : reason", "Cancelled Pre Token : reason" (TMD strips the prefix) |
| People | Names come from dropdowns filled from Properties `users`, never free text. Flats are linked to people by name. Never change Properties `users.id` (Calendar stores it as `gcal_creator_id`) or Direct `users.id` (lead arrays, CP, Meetings and Bonvoice key on it) |
| Shared schema | Never rename or drop a shared column. Forms, TMD and direct_demand_portal re-add columns at boot; a renamed one comes back empty |
| New IDs | Direct leads take `oh_id` from `oh_id_counter` (or leave it to the trigger); CP `public_id` only through CP's backend |

### 2.5 Database connections
- **Properties DB:** a write pool already exists (`db.get_props_write_conn`, price checks).
- **Direct DB:** read/write for our `supplycrm_*` tables and the login's `activity_log` row today. Writes to `inventory` and the other Direct tables get their own small pool from Phase 2.
- **CP DB:** read-only today, on purpose. Writing CP's `submissions` from Phase 1 needs a write pool and **ends the "CP is read-only" rule**: part of D8.
- **TMD DB:** read only, always, through the `TMD_DATABASE_URL` we have, with the read-only session `db.get_tmd_conn` already sets (no separate login from TMD). Small pool: it is TMD's production database. TMD may change its columns without telling us, so read as few as possible and let a missing column fail loudly. What we read: payouts, and Form 3's "token paid" (`finance_entries` `kind='token_amount'`, `booking_id IS NULL`, non-empty `reference`).
- **Pool sizes, per process:** 4 request threads + 3 keep-warm threads + background refreshes (the CP pool's 3 is already below 4); total per database = that × workers. Keep the overflow connection; don't make the limit hard.

### 2.6 Safety net
- **A throwaway Postgres with the schema of all three supply databases** (`pg_dump --schema-only` into a local copy) for every write test. Never write test data on prod: one wrong `is_dead` / `is_token_refunded` cancels a real TMD deal for good.
- **TMD can't be booted for a test** (its `.env` points at prod and its startup alters tables). Check "this flat becomes a TMD deal" by running TMD's ingest WHERE clause (`properties.py:312-319` + `services.py:580-584`) against the throwaway rows.
- **Parity checks**, one per module, run daily during the overlap: our numbers vs the old app's on live data (read only). Examples: stage counts, leads with no RM, reminders sent per POC, CP status per submission.
- **Combined Logs page** (read only): Direct `activity_log`, CP `activity_log` + `submission_events`, Properties `activity_logs`. Paged by time, one query per table, merged in Python. Same filters as the Tracker's Logs page (action, category, actor, dashboard).

---

## 3. Phases

Each phase: build → test on the throwaway DB → compare on live data (read only) → swap → check next day. The day ours goes live, **the old app's writes are blocked on its server** (a flag in its auth, or everyone made viewer) and its background triggers switched off; a banner alone is not enough.

### Phase 1: Supply Closure Tracker (first to retire)

**Before the swap:** POCs reach price checks only through the Tracker (`X-Supply-Ticket`). Phase 0 login must let them into ours first; remove `SUPPLY_CRM_KEY` and the ticket path afterwards.

**Build, safest first:**
1. **Table actions:**
   - notes, with Cloudinary attachments, and editing your own note (`note_edited`); a POC's or commenter's note sets `poc_comments_at`, and on `LEGACY-*` rows only a commenter counts;
   - follow-up dates, with the 8-second misclick window, and bulk follow-up;
   - POC change, priority star (admin), pricing comments;
   - offer price (admin) and brokerage, plus scores (Rahool only). These currently leave **no log**; ours should log them.
   - the old `rahool_/prashant_/manager_comments` fields are unused: drop them.
2. **The Team page.** It's the only writer of `users.managed_team`, which decides who Forms shows flats to and who gets Forms', TMD's and Acquired-property-dashboard's CCs and WhatsApps (our price checks read it too). The Team page picks managers by `dashboard_users.role='manager'`, TMD by `users.is_manager`: compare both.
3. **Boxes:**
   - Mails timeline: Gmail service account with domain-wide delegation, `GOOGLE_SERVICE_ACCOUNT_JSON`.
   - Deal Terms (read only).
   - Seller App view plus paper uploads through TMD's API (writes three `seller_app_*` log rows; today any role may upload, viewers included: limit it). Settings `TMD_API_URL` + `TMD_SUPPLY_KEY`. The co-owner KYC link: D11. TMD's rules:
     - **TMD trusts the key completely: we check the person may see the flat before every call and before signing a ticket** (exact name match, scope from 2.1);
     - the key stays on our server (`X-Supply-Key`, GETs server to server), never in the browser;
     - `viewer` on the KYC link = the real person's email (TMD logs every opening);
     - ticket and receipt signed exactly as the Tracker's `api/_tmd.js` (`uploadTicket`, `verifyReceipt`); log `seller_app_paper_uploaded` only after the receipt checks out and is under 15 minutes old;
     - **we reuse the Tracker's key** (TMD's `SUPPLY_TRACKER_KEY`, copied from the Tracker's Vercel settings, never in docs or repos). TMD will keep labelling uploads and KYC openings "(Supply tracker)" on the deal log; the person's email still shows. Shutting the Tracker doesn't switch the key off.
   - OH price column: the Tracker's rule (max `acq_price`, same society and exact area, any BHK) differs from ours (same BHK, nearest area within 50 sqft). Pick one and tell users.
   - Affordable flag and micro market from `master_societies`.
4. **`LEGACY-*` rows:** the published Sheet (`LEGACY_SHEET_URL`) plus `legacy_edits`, everywhere the Tracker handles them. Our units code doesn't load them yet.
5. **Lists and admin:** priority requests (read-only list of flats direct_demand_portal flags in `direct_demand_priority`), access requests (today an open, unauthenticated form), user admin (`dashboard_users` add / change / remove, with logs), force logout, bug reports (table + webhook), CSV export. The "Edit property" link opens Forms admin until Phase 4.
6. **WhatsApp follow-up reminders:**
   - keep writing `wa_interakt_id` with `log_id` linked to the `activity_logs` row;
   - match phones by **full name only**, not the Tracker's first-name fallback, which can message the wrong person;
   - count `LEGACY-*` rows from `legacy_edits`, as the Tracker does.
7. **Status override:**
   - keep the Cancelled Post Token lock, which sets `is_token_refunded`; every other status clears it. **Fail closed**: the Tracker writes anyway when the lock lookup fails;
   - becomes the only writer of the status CP takes from the supply status (Forms-linked rows). CP's own actions keep writing status: partner book-visit, counter-offer, schedule / cancel visit, manual status (see D8);
   - turn off **both** Tracker mirror paths the same day: after every status edit (`update.js`) and the admin "sync all" button (`admin/sync-submissions`).
8. **Token approval** (D2): the saved design with the fixes in section 1, plus the "needs attention" list and read marks.

**Check with TMD before the swap** (test homes OHGC1001, OHGD1818): open the Seller App box, Deal Terms and one KYC file from ours; upload one paper; TMD's deal log must show the upload ("(Supply tracker)" label) and the KYC opening under the right person's email.

**Swap day for reminders:** between 10:00 and 18:00 IST, remove the Tracker's Vercel crons (redeploy) and unset its `CRON_SECRET` (anyone with it can still trigger sends), then turn our switch on. Check the 18:00 run: one message per POC. Counts drop by design for POCs whose `assigned_by` is a first name only: list those beforehand.

**What can go wrong in each app during Phase 1:**

| App | What can go wrong | Protection |
|---|---|---|
| TMD | Cancelled Post Token **cancels the deal for good** (refund pending, Core told) | Port the lock exactly, fail closed; test on the throwaway DB only |
| TMD | An approval mails the seller Deal Terms (₹0-token deals) on TMD's next sync | Only `approved` / `not_approved`; the token-mail guard |
| TMD, Forms, Acquired-property-dashboard, our price checks | `managed_team` wrong or stale: managers drop out of CCs, WhatsApps and Forms visibility | Team page ported first, compared row by row with both manager flags |
| CP | Status flips back and forth: a partner books a visit on a linked flat (→ Visit Requested), the next sync puts it back | One sync writer from the swap day; D8 decides whether partner book-visit is limited on linked flats |
| CP | `status_reason` text changes if our writer uses `tracker_status` instead of the trigger's `supply_status` | D8; tell CP staff |
| CP, Direct, Demand CRM, direct_demand_portal | They read the trigger's status, which differs from ours on 243 flats | D7 |
| direct_demand_portal | Its priority flags are seen only on the Tracker's Notifications page | Priority list live before the Tracker is blocked |
| POCs | Price checks unreachable once the Tracker goes | Phase 0 login first |
| Tracker | Users keep editing there | Server-side block |
| Meetings | Nothing in this phase | — |

### Phase 2: Direct Inventory, staff side

**Before anything else:**
- **Find who writes leads from outside.** Check CP's backend first: `POST /api/sync/collated-data` inserts into Direct's `inventory` through CP's `INVENTORY_DATABASE_URL`. Something else turns `meta_ads_responses` into `lead_source='meta'` leads (no code in any repo). The OH-Supply_meta landing page writes `meta_ads_responses` with Direct's `DATABASE_URL`. A password change on Direct's DB stops all of them with no error.
- **Re-point the addresses**, keeping Direct's web service up until every caller has moved:

  | Caller | Address | Keep |
  |---|---|---|
  | Bonvoice | webhook | the secret is a `?token=` query parameter |
  | calling-console | `DI_AI_CALLS_URL` | same `X-AI-Calls-Token` value, one object or a list, upsert on `call_id`; it retries until it gets a 2xx |
  | Pricing sheet's Apps Script | `/api/sync/oh-pricing` (feeds OH prices to the Tracker, CP, direct_demand_portal and us) | same `SYNC_TOKEN`, `is_first_batch` delete-then-insert, the two `source_sheet` names; change its `BACKEND_URL` Script Property |
  | Apps Script | `/api/sync/sheet` | dormant since Aug (live check); its code still has a daily 11:00 trigger |
  | Meta responses script | holds a raw Direct DB URL | only a password change breaks it |
  | nobody | `/api/visits/forms-webhook` | no caller anywhere: drop it |

  Both the Vercel and the Render hostnames need re-pointing or redirecting.

**Build:**
- **Leads pages** on our Units: Leads (expand panel, NEW badge), Follow-ups, Qualified, Rejected, Home task counts. Every action names the `oh_id` it changes. Create lead, notes, edit, bulk update, archive / unarchive, export, filter presets.
- **Visit Scheduled page** (schedule / reschedule / cancel through Forms' external API). Without it Direct can't be retired before Phase 4.
- **Users page:** create / edit, scope arrays, recompute societies, clashes. `users.phone` is what click-to-call rings.
- **AI Calls page** (list, convert), **Reports**, **society-fix tool** (feeds `society_name_fixes`, applied by a DB trigger on every insert), **CP match scan** (writes `inventory.cp_match`).
- **Jobs, one at a time, each swapped and checked the next day.** Direct's runner has no per-job switch: turning off one old job means a Direct code change and deploy.
  1. assign-missing. Check: **leads with no RM at all** (`cardinality(assigned_rm_ids)=0 AND NOT consider_deleted`, the job's own "remaining") stay at zero; Unallocated (184 on 22 Dec) as a second check. Copy the rules exactly: society → micro market → city → Unallocated; only active `role='rm'`; lowest user id wins; one RM per lead; Noida RMs cover Greater Noida; manager = the RM's first `manager_ids`, an existing manager kept; Unallocated = the user named 'unallocated' or `test@openhouse.in`; skip `consider_deleted` and rows with neither society nor city; one `auto_assign` log row per lead, actor `system:auto-assign`.
  2. supply-sync. It also runs the Bonvoice call-log pull (10 min, 1-day lookback, which backfills dropped webhooks): move both together.
  3. ai-call-push (independent of calling-console's move).
  4. meeting-calls. `MEETINGS_DATABASE_URL` on the jobs service; check it is set on Direct's cron too (unset = silently skipped).
  5. backfill-locality.
- **Which side wins** (D12): supply-sync rewrites `inventory.stage` / `stage_reason` from the trigger every run, and backfill-locality rewrites `locality` for every row whose society is in `master_societies`, both without a log. A stage or locality edit on those leads reverts within 10 minutes.
- **Telephony** after that: call log, click-to-call, incoming-call alerts, the Bonvoice webhook. Bonvoice counts a call as "ours" by `users.phone` + the DID: POCs or CP RMs calling through Supply CRM need that list widened.
- **Auto-dialer:** drop or postpone (D5). Live Calls only works on dialer queue rows, so dropping the dialer drops Live Calls too. If kept: a `post_worker_init` thread or a Render worker (it ticks every 3 s forever, a cron can't host it), the same advisory lock id, "RM is free" across campaigns, a log row for every result (Direct's write none), and `DIALER_ENABLED=0` on Direct.
- **Fix while porting:** "Assign new leads" is open to any signed-in user; its cooldown silently does nothing when `job_runs` is missing (it is, in prod).
- **Block Direct's UI, not just its cron:** every Pipeline page load runs supply-sync for any user; Track Tasks, "Assign new leads" and "Reassign Leads" run assign-missing.

| App | What can go wrong | Protection |
|---|---|---|
| Direct | Leads get no RM and vanish from every RM's view (Unallocated doesn't grow) | Watch leads with empty `assigned_rm_ids` |
| Direct | Outside lead writers stop | Writers found; no password change |
| Direct | Old jobs still run from Direct's buttons | Server-side block |
| Direct | Our edits reverted by supply-sync / backfill-locality | D12 |
| Tracker, CP, direct_demand_portal, us | OH prices go stale | oh-pricing address re-pointed before Direct's web service goes |
| CP | Duplicate check and OH price read Direct's `inventory` and `oh_pricing`; CP joins `users` on `assigned_rm_ids[1]` | Same columns, nothing renamed, one RM per lead |
| Meetings | Reads Direct `inventory`, `users` (incl. `cities`) and `assigned_mgr_id` | Same columns; Direct `users` ids never change |
| Bonvoice | Calls lost | Webhook and call-log pull moved together |
| Feeds | `oh_id` clashes | `oh_id_counter` only |

### Phase 3: CP Inventory Portal, staff side

**Build:**
- **The submissions board and its actions:** status and bulk status, counter-offer, edit submission, archive / delete, notes (CP notes can be written but CP never shows them), media, change CP, reassign RM ("society" mode off by default; listing mode also changes what Meetings shows).
- **Visit booking through Forms:** schedule, reschedule, cancel, bulk schedule, the field-exec list and the "units already in this society" warning. These write `forms_uid` (the key for the mirror, the unit-details sync and the "linked, can't move by hand" lock). `assigned_by` comes from Forms `users`, matched on the last 10 phone digits.
- **Staff Users page:** `rms` and admin `channel_partners` rows, roles, managers, active, force logout. Partner OTP login, "my RM" and Meetings read `rms`.
- **Read-only screens:** CSV export, by-date trend, invalid-RM card, CP history, Direct lead popup, CP search, `/:publicId` deep links. Logs go to the combined page.
- **Fix while porting:**
  - counter-offer returns 500 for RMs and managers;
  - five actions skip the scope check (counter-offer, schedule, reschedule, cancel, bulk schedule);
  - edit submission lacks the staff check, so viewers can edit;
  - the manual-status lock keys on `forms_uid` but the sync keys on `public_id`: a flat with a status row but no `forms_uid` can be rejected by hand and brought back by the sync.
- **The three status syncs** (visit completed, unit details, status) as scheduled jobs, run by one writer. CP's own cron script runs only the status sync; the other two run only on board loads, so they stop once staff stop opening CP's board. Check whether the cron is scheduled on Render and switch it off.
- **Staff "add on behalf"** through CP's relay (D13).
- **Left in CP:** "View as CP" (needs CP's JWT secret), tickets, the new-submission alert mail (it goes to legacy `channel_partners` RM rows, likely nobody).

**Stays in CP while its partners' app stays (D3):** OTP login, CP submissions, duplicate detection, RM auto-assignment, `public_id`, the relay.

**Re-point (only if CP's backend ever goes):** the Apps Script addresses `/channel-partners`, `/api/sync/channel-partners/update`, `/acquisition-prices` (nothing reads that table), `/submissions`, `/collated-data` (+ `/stats`). Only two of those scripts are in the repo.

| App | What can go wrong | Protection |
|---|---|---|
| CP | Status rules drift between our sync and CP's own actions | Port CP's mapping exactly; parity check per submission |
| CP partners | They see staff comments and edit text we write to `submission_events` | Write there only what a CP may read |
| CP | A flat linked to Forms can't be moved by hand | Keep the rule; show why |
| CP | Ported actions show as "System" | Actor ids mapped (2.1) |
| TMD, Demand-Dashboard, Apps Script, Forms | Several writers of `channel_partners` (email, KYC, bills) | Update only the columns the action changes |
| Meetings | Reads `rms`, `society_rm_mappings` and `submissions.listing_rm_id` | Both reassign modes keep writing the same columns |
| CP staff and partners | OTP login is open if `OTP_ENABLED` / `KALEYRA_API_KEY` are unset, and staff log in by phone too | Checked now (section 4) |

### Phase 4: Supply Forms (last)

**Before building:**
- **D4: Google login.** Ported forms send Gmail from each person's mailbox and make Calendar invites. That needs **Forms' own Google client (id + secret)**, with `gmail.send`, `gmail.readonly`, `calendar.events`, offline access, `prompt: consent`, and the refresh token stored in Properties `users.google_refresh_token`. TMD exchanges those tokens with its single client, so a token from another client breaks TMD's mails. TMD's rules for **any** login that writes `google_refresh_token`:
  - same client; add our redirect URI, never remove Forms' or TMD's URIs / origins;
  - same scopes, `access_type=offline`, `prompt=consent`;
  - **save the token only if the granted `scope` includes `gmail.send` and `gmail.readonly`** (people can untick scopes); otherwise ask them to sign in again;
  - never save an empty token (Forms already keeps the old one); same column, plus `google_access_token`, on the row matching the email, latest wins;
  - **logout and force logout never call Google's revoke** (it kills TMD's and Calendar's token for that person);
  - never rotate the client secret or change the consent screen's type / publishing status without TMD ("Testing" expires every token in 7 days);
  - `users.is_active` and `users.email` stay right (TMD uses a token only for an active row with the email they sign in to TMD with).
  - **Check before Forms' login goes off:** for one user who signed in through ours, exchange the stored token and read `tokeninfo` (scopes must include both Gmail ones); then that user sends one real TMD mail on a test deal. Both logins can run side by side meanwhile.
  - TMD's error "Sign in to the supply forms app once" stays as it is: tell staff it now means signing in to Supply CRM.
- **Phone screens.**
- **Bank, KYC and loan columns:** Form 3 attaches KYC and cheque files, Form 5 writes cheque, `deal_bank_*` and loan columns. Our rule says never select them (D11).

**Build, with Forms' exact SQL:**
- **Form 1:** next UID, society check (duplicate warning), busy slots, the past-date block, `visit_date_history`, `schedule_submitted_at`, the slot guard per field exec, Calendar, WhatsApp. UID made in one place under a lock is new: Forms has none.
- **Form 2:** done, reassign, reschedule, combined update, resend WhatsApp; cancel as `Cancelled : <reason>`, refused after the visit and after AMA; Calendar "✅ DONE —"; the visit_completed / reassigned / cancelled WhatsApps.
- **Form 3, ported from ohsupplyforms `main` at `abb9a32` or later** (changed 18–22 Dec; our local copy is older):
  - submit works once (a second plain submit is 409, except admins); "Send for approval" saves changes, then sends the mail; no Draft and no PDF button (the PDF is still attached);
  - `deal_model` `Brokerage` / `Existing` (kept when a page doesn't send it). Brokerage: `seller_brokerage_pct` (0–100], `seller_brokerage_gst_inclusive`, token / deposits / PG ₹0 or empty, rent `N/A`, maintenance and electricity Seller or OH, cheque taken on Form 5. Existing: token defaults to ₹10,000, co-owner KYC on Form 5 only;
  - the seller's PDF says "Service Fee", never "Brokerage", and doesn't name the model; TMD's Deal Terms PDF matches its look;
  - TMD only creates a deal when `token_submitted_at` is set, `token_request_email_sent` is true and `replicated` is not: keep those writes exactly;
  - subject `{uid} - Token Request | {tower} {unit} - {society} | {owner}` (TMD searches the first part), mail To support@openhouse.in; store both thread ids, `txn_mgmt_message_id` as the RFC822 Message-ID read back from Gmail;
  - receipt PDF attached, KYC and cheque files attached;
  - one `email_token_request` row per send;
  - update-owner and update-co-owner (TMD copies seller and CP fields onto its units);
  - brokerage-model rules (₹0 token, brokerage %), keep-if-blank on identity fields, owner email required;
  - the cancelled cheque rule, `force` resend, and the approval reopen rule (only while unpaid, reads TMD's `finance_entries`, logs `token_approval_reopened`);
  - **fix:** `key_handover_date` has no keep-if-blank, so a Form 3 re-submit after Form 9 overwrites the confirmed date TMD uses for rent and the Demand pool.
- **Form 5:** opens only once TMD set `token_deal_submitted_at`; no sends.
- **Form 9:** opens only once TMD set `pending_request_submitted_at`; subject `{uid} - Openhouse Offer | …` in TMD's Deal Terms thread (`email_thread_id` written only if empty); sets `final_email_sent`, `remaining_amount`, `key_handover_date` (= `ama_date` when the owner stays); invoice PDF; key-handover WhatsApp. TMD also sends its own acknowledgement.
- **KYC uploads** to the private bucket (`OPENHOUSE_TMD_SELLER_KYC_JSON`), stored as `gs://` references and signed on the way out. Cheque OCR (Google Vision). Cloudinary uploads.
- **The external visit API** at the same paths with the same `X-Internal-Key`, so Direct's and CP's buttons keep working. Keep: a new UID whenever a lead has no live row; inactive societies refused. **Store 'CP Listing' as CP** (Forms stores it as sent today, and TMD skips those flats).
- **The admin panel:** property edit (each column shown once; it is also a cancel path: `is_dead` / `is_token_refunded` with a reason, the AMA lock, the slot guard, and it can flip every `*_email_sent` flag), replicate (**reset `cancel_reason`** too), add society (same checks), user admin (Properties `users` flags, `user_mgmt` logs), My Properties.
- **Dropped, not ported:** Forms 4/6/7/8 (closed today).
- **Cancelled pre token: not ported; done in TMD's own deal page.** Forms' box writes TMD's `deals`, `cancel_requests` and `activity_log` directly and never tells Core (`deal.cancelled`), so the Seller App doesn't hear of it; porting it would also break our "TMD read only" rule. TMD's own cancel (`POST /deals/<id>/cancel`, stage "token request" → pre token) sets the same deal fields **and** tells Core. Neither touches the flat's Properties row. Ours shows the TMD deal's status and links admins to TMD's deal page. Loss: TMD's deal page shows the supply-side "who cancelled" only from the `cancelled_pre_token` row Forms' box wrote; a cancel made in TMD shows in TMD's own deal log instead (D10).
- **Fix while porting:** prefill returns whole rows, bank and KYC included, with no visibility check.

**Checks with TMD at the swap** (OHGC1001, OHGD1818): TMD's ingest WHERE clause on the throwaway rows (TMD can't be booted for a test); the Google check above; the row shows in the deal's Remarks history; mail replies thread into the original token request mail.

**Swap:** form by form. Each Forms page closes (403, as Forms 4/6/7/8 did) the day ours opens. Forms' web service stays up for its external API until Direct and CP point at ours. When Forms' service finally stops, its boot steps stop too, which is harmless: the columns exist, and its `wa_fill_name` trigger stays in the database.

| App | What can go wrong | Protection |
|---|---|---|
| TMD | **Deals silently never created** (`token_submitted_at` / `token_request_email_sent` missing, `replicated`, wrong city / source text, 'CP Listing') | Exact UPDATE; TMD's ingest WHERE clause run on the throwaway rows |
| TMD | Token dates and CP cutover move (two `email_token_request` rows, UTC times) | One row per send, column default (IST) |
| TMD | Staff mails stop (new Google client, tokens not refreshed, user deactivated) | Forms' client, same column |
| TMD | Mail threads break | Same subjects, RFC822 Message-ID, Deal Terms thread written only if empty |
| TMD | Remarks history and file stamps lose rows | `dashboard='Forms'` + `details.changes.token_remarks`; file URLs in log details |
| TMD | Stage moves backwards, mails resent | Never write TMD's stamps or `*_email_sent` flags |
| TMD | Rent clock and Demand pool wrong | `key_handover_date` kept on Form 3 re-submit |
| TMD | KYC files unreadable | `gs://` references only |
| TMD | A check on cached data approves too early (₹0 deal mails Deal Terms) or cancels for good | Guards read the row inside the write (2.4) |
| TMD, Seller App | A pre-token cancel Core never hears of | Cancel only in TMD's deal page, never a direct write |
| TMD | Cancelled deals show no reason or name | Exact `cancel_reason` prefixes and cancel log rows |
| Direct, CP | Visit buttons break | Same external API paths and key until they point at us |
| Demand CRM, Acquired-property-dashboard | Read `cancel_reason`, `is_token_refunded` | Same text formats ("Cancelled : …", "Cancelled Post Token : …") |
| Interakt | Messages blocked | Same template names and parameters |

---

### Phase 5: Roles and portal access (released after Phases 1–4)
Until then rights come from each old app's table, and only Direct admins are Supply CRM admins (Tracker, Forms and CP admins sign in as members). At the end every person gets roles **per portal** (Direct, CP, Tracker, Forms, Supply CRM): none / view / member / manager / admin, plus a **"view all"** role (sees everything, changes nothing). A Tracker admin is not a Direct admin. Stored once in `supplycrm_roles`, filled from today's tables, released in one switch-over after Sahaj approves an old-vs-new access list (user, Dec 23). Build steps: build plan, Phase 5.

---

## 4. Do now, whatever the order

| What | Why |
|---|---|
| Size the connection pools per process (section 2.5) | Overflow connections hide the real need |
| **Check which blueprint Render applies** | Ours is `backend/render.yaml` (none at the root). The service showed 512 MB while that file says `standard`: Render may not be reading it at all |
| `echo $GUNICORN_CMD_ARGS` in the Render shell | Confirms where `--preload` comes from |
| Check `MEETINGS_DATABASE_URL` is set on our live service and on Direct's cron | It is in our render.yaml already; unset on Direct's cron = meeting-calls silently off |
| **Find every outside writer of Direct's `inventory`** (CP's `/collated-data` first) | They use Direct's or CP's DB passwords |
| **List every Apps Script with its owner and target address** | Most have no code in any repo; scripts fail silently |
| Tell TMD (Saransh) the Phase 1 and Phase 4 dates, and the TMD tables / columns we read | Nothing changes on their side; it only warns them, so a column change of theirs doesn't break us unnoticed |
| Pass to CP's owner | `OTP_ENABLED` and `KALEYRA_API_KEY` on Render (phone-only login / any 6 digits, staff too); edit submission open to viewers; `public_id` clash = 500 |
| Pass to Forms' owner | Prefill leak; replicate copies `cancel_reason`; Form 3 overwrites `key_handover_date`; 'CP Listing' stored as sent |
| Pass to the Tracker's owner | `JWT_SECRET` fallback; login doesn't check `aud`, `email_verified` or the domain; open access-request form; status lock fails open |

---

## 5. Decisions needed

| # | Decision | Blocks | Suggestion |
|---|---|---|---|
| D1 | Which user table is the master; who may sign in to Supply CRM | Final user merge and Phase 5 roles (Phase 0 can start with each app's own table) | Properties `users` (it already holds phone, team, Google tokens and is read by TMD). Direct `users` rows stay, ids unchanged |
| D2 | Token approval moves into Supply CRM | Phase 1, step 8 | **Changed (user, Dec 28): super admins and Rahool approve in Supply CRM** (`config.TOKEN_APPROVERS`; Approvals page and the flat's Closure tab), the Tracker keeps working beside it on the same record. Before (Dec 23): NO. Token approval stays in the Tracker; Phase 1 step 8 is dropped, so the Tracker keeps running for approvals only |
| D3 | CP partners' app: move or keep | Phase 3 scope | Keep the PWA for now |
| D4 | Gmail and Calendar from people's own accounts | Phase 4 | Forms' Google client (id + secret) for any login that stores refresh tokens |
| D5 | Auto-dialer (and with it Live Calls): port or drop | Phase 2 telephony | Drop for now (2 campaigns ever) |
| D6 | OH-Supply_meta landing page | Nothing | Keep it separate |
| D7 | Fix the live status trigger to the Tracker's rule (243 flats) | Nothing blocks, but CP / Direct / Demand CRM / direct_demand_portal show those flats wrongly | Yes, once Phase 1's status writes are live; a migration you run, read back after |
| D8 | CP status writer: write CP's DB from Supply CRM, with whose rules. Tracker's mirror: keyed on `forms_uid`, overwrites "Visit Cancelled", logs nothing, writes '' on null. CP's sync: keyed on `public_id`, keeps "Visit Cancelled", maps "Duplicate Rejected", brings flats back from Rejected, logs only stage changes. Both copy the trigger's `supply_status` into `status_reason`. Also: may a partner still book a visit on a Forms-linked flat? | Phase 1, step 7 | **Decided (user, Dec 23): yes, with CP's rules**: small CP write pool, update only when the status changes, keep Visit Cancelled, a `submission_events` row; status and reason from the trigger's `cp_inventory_status` (the same source CP's own sync uses, so no flip-flop; the 243-flat gap is D7's); partner book-visit blocked on Forms-linked flats past Visit Requested (a change in CP's partner backend) |
| D9 | Re-stamp `visit_submitted_at` / `token_submitted_at` / `final_submitted_at` on re-submit (as Forms) or keep the first | Phase 4 | Keep Forms' behaviour (TMD and our counts already date from logs); but `final_submitted_at` is also stamped by TMD with COALESCE: ask TMD's owner which wins |
| D10 | Cancelled pre token | Phase 4 | Settled: done in TMD's own deal page (tells Core); ours links there. Forms' box isn't ported |
| D11 | Bank, KYC and loan data (Seller App co-owner KYC link, Form 3 attachments, Form 5 columns) vs our "never select" rule | Phase 1 step 3, Phase 4 | **Decided (user, Dec 23) for Phase 1: allow the Seller App co-owner KYC link only**, shown only to people who can see that flat, never in lists, logs or caches (TMD logs every opening). Form 3 / Form 5 data: decide in Phase 4 |
| D12 | Direct leads: does supply-sync's stage and backfill-locality's locality win over a person's edit? | Phase 2 | Trigger stage wins (as today); backfill-locality with `--blanks-only` |
| D13 | Staff "add on behalf": through CP's relay (the society's default RM owns the listing, not the acting RM) or left in CP | Phase 3 | The relay |
