# Phase 3 swap: CP Inventory's staff board moves to Supply CRM

Plain steps, in order. Both apps use the same databases, so nothing is copied and nothing is migrated. Patch and its README: `docs/patches/cp-cutover.patch`, `docs/patches/README-cp-cutover.md`.

What moves: the Submissions screen (board, table, card panel, filters, presets, add inventory on behalf) and its actions. Every CP API is copied to `/api/cp/...`; the partner, relay and sync ones stay unused until their later steps (4, 5).

Names used below:
- **Our web** = Render `supply-crm` (`https://ohsupplycrm.onrender.com`). **Our cron** = Render `supply-crm-cp-crons` (`python -m backend.jobs cp`, every 5 minutes).
- **CP web** = Render `cp-inventory-portal` (`https://cp-inventory-portal.onrender.com`, also behind CP's Vercel frontend at `/api/*`). **CP cron** = a Render cron running `python cron_sync_cp_status.py`, if one exists (step 1 checks).
- **CP DB** = CP's `DATABASE_URL` = our `CP_DB_URL`. Our switches: `JOB_CP_VISIT_COMPLETED_SYNC`, `JOB_CP_UNIT_DETAILS_SYNC`, `JOB_CP_STATUS_SYNC` (`1` = on). CP's: the same without `CP_` (`0` = off).
- **Env names.** Our copy of CP's code reads CP's own names, unprefixed (`FORMS_APP_URL`, `SYNC_SECRET_TOKEN`, `OTP_ENABLED`, …), except these five, which go on our web under our names (`backend/cp/config.py`):

| CP web's name | Set it on ours as |
|---|---|
| `DATABASE_URL` (the CP DB) | `CP_DB_URL` |
| `INVENTORY_DATABASE_URL` (the Direct DB) | `DATABASE_URL` |
| `PROPERTIES_DATABASE_URL` | `PROPERTIES_DB_URL` |
| `JWT_SECRET` | `CPP_JWT_SECRET` |
| `FRONTEND_ORIGIN` | `CPP_FRONTEND_ORIGIN` |

  **Never copy those five under CP's names.** Our `DATABASE_URL`, `JWT_SECRET` and `FRONTEND_ORIGIN` are our own: the Direct DB, our sign-in, our frontend. CP's `DATABASE_URL` copied onto ours would point our Direct reads at the CP DB, and CP's `JWT_SECRET` would replace our sign-in secret.

## What the CP patch blocks
Same list as `docs/patches/README-cp-cutover.md`.
- `JOB_<NAME>=0` on CP web (and, for the status sync, the CP cron): that sync stops in CP, on the board load and in the cron. Its log says `── <name>: skipped (JOB_<NAME>=0)`. Unset = runs as today. CP runs all three syncs on every board load, and only the status sync in its cron.
- `EDITS_MOVED=1` on CP web: the board's writes answer 410 `{"error":"This moved to Supply CRM"}`: status and bulk status, counter offer, notes, unit details and photos, change CP, schedule / reschedule / cancel / bulk-schedule visits, reassign RM (one or bulk), add inventory on behalf, filter presets, and the staff writes no screen calls (delete, CP's RM, bulk CP reassign, CP notes).
  Still open: `GET` / `HEAD` / `OPTIONS` (all reads); sign-in and OTP; the partners' app (`/api/submissions...`, `/api/check-duplicate`, `/api/media/upload`); the relay; the sync scripts (`/api/sync/...`); and what did not move: **tickets**, **the Users page** (staff accounts) and **"View as CP"**.

## 1. Before (days ahead)
- [ ] Phase 3 is deployed on Render and Vercel. No migration in this phase.
- [ ] Check which blueprint Render applies (ours is `backend/render.yaml`). The cron and every env var below must really exist in the dashboard.
- [ ] **`CP_DB_URL` is a read/write login**, on our web and our cron. CP staff writes and all three syncs go through it, not through `CP_WRITE_DB_URL`. Compare the two in the dashboard; if they differ, set `CP_DB_URL` to CP web's own `DATABASE_URL` value: CP's code runs on that login today, so it has every grant the copied code needs (beyond status changes it also writes `user_filter_presets` and `society_rm_mappings`, and inserts `submissions`). Copy it dashboard to dashboard, never print it. Quick read-only check (three of those grants), run with Render's `CP_DB_URL`; it must print `t`:
  `SELECT NOT pg_is_in_recovery() AND current_setting('default_transaction_read_only') = 'off' AND has_table_privilege('submissions', 'UPDATE') AND has_table_privilege('submission_events', 'INSERT') AND has_table_privilege('activity_log', 'INSERT')`
- [ ] Our web: copy `FORMS_APP_TIMEOUT_SECONDS` from CP web's Render settings, only if CP sets it (never an empty value: an empty one stops our web from starting). The visit booking is REAL. Leave `GMAIL_FROM_ADDRESS`, `GMAIL_APP_PASSWORD` and `ALERTS_ENABLED` **unset**: the new-listing alert mail reaches nobody in either app (section 7), so they would change nothing.
- [ ] Our web already has `FORMS_APP_URL`, `INTERNAL_API_KEY` (Phase 2) and `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_UPLOAD_PRESET` (Phase 1). CP's code reads the same names. Check that CP web's values are the same (they were locally on 28 Dec). **If one differs, stop**: our app has one value for both copies, so decide which wins first.
- [ ] The three DB pairs from the name table hold the same value: CP web's `DATABASE_URL` = our `CP_DB_URL`, `INVENTORY_DATABASE_URL` = our `DATABASE_URL`, `PROPERTIES_DATABASE_URL` = our `PROPERTIES_DB_URL` (all three were equal locally on 28 Dec). Compare them without showing a value: in each service's Render Shell, print a fingerprint, e.g. on ours `python3 -c "import hashlib, os; print(hashlib.sha256(os.environ['CP_DB_URL'].encode()).hexdigest()[:12])"`, and on CP web the same with `DATABASE_URL`. The two fingerprints must match. **If the CP pair differs**, set `CP_DB_URL` to CP web's own `DATABASE_URL` value (step above); don't carry on with another login. **If another pair differs, stop**: it must at least reach the same database. If CP web has no `INVENTORY_DATABASE_URL` at all, stop too: ours always has `DATABASE_URL`, so our copy's duplicate check would read Direct leads where CP's doesn't.
- [ ] Our web: these stay **unset** for now: `JOB_CP_*`, `CP_PARTNER_API`, `CPP_JWT_SECRET`, `CPP_FRONTEND_ORIGIN`, `FLASK_ENV`, `OTP_ENABLED`, `KALEYRA_*`, `SYNC_SECRET_TOKEN`, `RELAY_API_KEY`. **Never** set `OTP_DEV_BYPASS_PHONES` on Render: the local `.env` has one, and that phone signs in with `000000`.
- [ ] Vercel (our frontend), Production: `VITE_CLOUDINARY_CLOUD_NAME` = CP's Vercel value, then redeploy (a `VITE_*` value only takes effect on a fresh build). Only the CP screen reads it. Without it, photos stored as bare ids load from `res.cloudinary.com/undefined/…`. Check: a card with photos shows them in Supply CRM.
- [ ] Create `supply-crm-cp-crons` and **suspend it**. Set its env: `CP_DB_URL` (the read/write login above), `PROPERTIES_DB_URL`. No `JOB_CP_*` yet.
- [ ] **Resume `supply-crm-cp-crons`** (any day before Day 1; it runs every 5 minutes). With no `JOB_CP_*` set it runs nothing and exits 0. Check: its next run's log reads `no job enabled (set JOB_<NAME>=1), nothing run` and the run is green. **Without this step no sync of ours ever runs**, whatever is switched on later.
- [ ] Find CP's runners in the Render dashboard. CP's code has one cron script (`cron_sync_cp_status.py`, status sync only). A docstring says "every 5 minutes", but it may not be scheduled at all. Note whether a CP cron exists and its name (Day 3 needs it). Any job that calls the script gets the switch from the patch; anything that loads `GET /api/admin/submissions` runs all three syncs on CP web.
- [ ] CP's owner applies `cp-cutover.patch` and deploys CP web (and the CP cron, if any), setting nothing. If `cp-book-visit-block.patch` (Phase 1 swap, step 5) is not deployed yet, it can go in the same deploy, in either order. Check: CP's board loads and its cards update as before. That only proves it still runs: the proof the patch is in is Day 1's `skipped` line. **No `JOB_<NAME>=0` does anything until this is deployed.**
- [ ] **CP staff emails.** Sign-in is Google, `@openhouse.in` only, and a CP page opens only for someone whose email is on an active CP staff row (an `rms` row, or an admin `channel_partners` row). Our admins get no bypass. On 28 Dec, 6 of 6 CP admins and 6 of 35 active `rms` (3 of the 4 managers, 3 RMs) had no email. Who is missing one (CP DB, read only):
  `SELECT 'rm' AS kind, id, name, phone FROM rms WHERE COALESCE(is_active, TRUE) AND COALESCE(lower(email), '') NOT LIKE '%@openhouse.in' UNION ALL SELECT 'admin', id, name, phone FROM channel_partners WHERE role = 'admin' AND is_active = TRUE AND COALESCE(lower(email), '') NOT LIKE '%@openhouse.in'`
  CP admins add the emails on CP's Users page, which stays in CP. ⚠ That page can put **any** email on a staff row, and that email now also decides who signs in to Supply CRM with that CP role. That is for Phase 5 (roles); nothing changes now.
- [ ] Smoke test (read only): a CP RM who has an email signs in and sees the "CP Inventory" section with Submissions. The board and table load; a card's panel opens; Filters opens; a `/cp/<publicId>` link opens. Someone with no CP staff row sees no section, and `/cp/submissions` sends them away. While `MEMBERS_READ_ONLY` is set, a CP RM's save answers "READ ONLY FOR YOU AS OF NOW". With no `JOB_CP_*` on our web, our board load writes nothing (CP's still does).
- [ ] Upload check: CP's photo uploads (up to 5 MB) now go browser → our Vercel `/api` proxy → Render → Cloudinary (CP's frontend called Render directly). A Supply CRM admin with a CP staff row opens a card's Edit, adds one ~5 MB photo, then cancels without saving: the upload itself writes no DB row (Cloudinary only). Check: the photo's preview appears, no error toast.
- [ ] CP DB connections: our web can hold up to 21 per worker (CP's read/write pool 10, our read-only 9, the status-mirror writer 2), so 42 with 2 workers, plus one-off connections when a pool is full, plus our cron; CP web keeps its own 10 per process. Render's `CP_DB_URL` must be a pooled Neon host (`-pooler` in the host name; the local one is). Check in the dashboard without copying the value out.
- [ ] Baseline for the next-day checks: note what this returns (CP DB, read only; the sync texts are the same in both apps):
  `SELECT created_at::date AS day, count(*) FILTER (WHERE text LIKE 'Visit completion synced from properties%') AS visit_completed, count(*) FILTER (WHERE text LIKE 'Unit details synced from properties%') AS unit_details, count(*) FILTER (WHERE kind = 'status_change' AND text = 'Status synced from cp_inventory_status.') AS status FROM submission_events WHERE created_at > now() - interval '14 days' AND actor_cp_id IS NULL AND actor_rm_id IS NULL GROUP BY 1 ORDER BY 1`
- [ ] Tell the team what is **not** in Supply CRM: CP's Home, Logs (use our Logs, app "CP"), Users, Tickets, "View as CP", Profile, and the partners' app with its OTP sign-in. Also tell them the CP bugs copied as they are (section 7).

## 2. Syncs: ONE PER DAY
For each sync, in this order: (a) CP web (and the CP cron, Day 3): set `JOB_<NAME>=0`; (b) our side: set `JOB_CP_<NAME>=1` on **both** our cron **and** our web (our board load runs it too); (c) **same day, within ~10 minutes**: open CP's board once (a read; the syncs not yet moved still run there, as every day). CP web's log shows `── <name>: skipped (JOB_<NAME>=0)` **and** our cron's log shows `[cron_sync_<tag>] done — updated N submission(s)` and then `cp_<name>: done`; (d) check the next day. Don't start the next one until (d) passes.
On Day 1, CP's `skipped` line is also the only proof that the CP patch is deployed. In our cron log a bad sync prints `cp_<name>: FAILED` (with the error). Our job also fails when CP's code logged an error, which CP's own cron would hide.
Ours run more often than CP's did: in CP the visit-completed and unit-details syncs ran only when someone loaded the board; ours also run every 5 minutes from our cron. So in the next-day checks, changes landing sooner (or more of them on the first day) are expected, not a fault. The unit-details sync can, rarely, write the same "Unit details synced …" timeline row twice when our cron and a board load run it at the same moment (its update is keyed on id only, `routes/admin.py:719`); CP has the same race between two board loads. Status and visit-completed can't double up: their updates re-check the old status.
If (c) fails, the sync runs twice or nowhere. No `skipped` line on CP (patch not deployed, or a typo in the name): remove ours (`JOB_CP_<NAME>`, cron and web) until fixed. Ours shows `no job enabled (set JOB_<NAME>=1), nothing run`, `FAILED`, or no run at all (our cron suspended, or the switch missing): remove CP's `JOB_<NAME>=0` at once (CP runs it again), then fix ours and start the day again.

### Day 1: visit-completed sync
- [ ] CP web: `JOB_VISIT_COMPLETED_SYNC=0`.
- [ ] `JOB_CP_VISIT_COMPLETED_SYNC=1` on our cron and our web.
- [ ] Same day: CP web's log shows `── visit-completed-sync: skipped (JOB_VISIT_COMPLETED_SYNC=0)`; ours shows `[cron_sync_visit_completed] done — updated N submission(s)` and `cp_visit_completed_sync: done`.
- [ ] Next day: no `FAILED` in our cron log, and most runs say `updated 0` (N > 0 only after a visit is submitted in Forms). CP web's log has no `[sync_visit_completed] promoted` line since (a). A card that was Visit Scheduled and whose visit was submitted in Forms shows Visit Completed in both apps. The baseline query's `visit_completed` column looks like the days before (if visits were done).

### Day 2: unit-details sync
- [ ] CP web: `JOB_UNIT_DETAILS_SYNC=0`.
- [ ] `JOB_CP_UNIT_DETAILS_SYNC=1` on our cron and our web.
- [ ] Same day: CP web's log shows `── unit-details-sync: skipped (JOB_UNIT_DETAILS_SYNC=0)`; ours shows `[cron_sync_unit_details] done — updated N submission(s)` and `cp_unit_details_sync: done`.
- [ ] Next day: no `FAILED`; most runs say `updated 0`. CP web's log has no `[sync_unit_details] overwrote` line since (a). A tower / unit / floor corrected in Forms shows on its card within 5 minutes. The `unit_details` column looks like the days before.

### Day 3: status sync
- [ ] CP web **and** the CP cron (if step 1 found one): `JOB_STATUS_SYNC=0`.
- [ ] `JOB_CP_STATUS_SYNC=1` on our cron and our web.
- [ ] Same day: CP web's log shows `── status-sync: skipped (JOB_STATUS_SYNC=0)`, and so does the CP cron's next run (with no `[cron_sync_cp_status] done` line); ours shows `[cron_sync_cp_status] done — updated N submission(s)` and `cp_status_sync: done`.
- [ ] Next day: no `FAILED`; most runs say `updated 0`. CP web's log has no `[sync_cp_status] updated` line since (a). The `status` column looks like the days before. After this check the CP cron may be suspended.

## 3. Last: `EDITS_MOVED=1` on CP (a weekday morning)
- [ ] Days 1–3 are all done.
- [ ] **Get the user's (Sahaj's) go-ahead, then lift `MEMBERS_READ_ONLY`** (`""` in `backend/config.py`), deployed. It is his "view only for now" rule, and it is one constant for the whole app: lifting it re-opens EVERY member's writes (Supply Tracker too), not just CP's. If only CP staff should act, a CP-only switch in `backend/cp/auth.py` must be built first (not built). While it is set, only Supply CRM admins (Direct admins) may write, so after this step CP staff who aren't Direct admins could act nowhere (like `DIRECT_ADMINS_ONLY` before Phase 2's swap). Check: a CP RM saves a filter preset in Supply CRM with no "READ ONLY" toast.
- [ ] Everyone who works CP's board has their `@openhouse.in` email on their CP row (step 1's query no longer lists them).
- [ ] Tell the team that board actions are now only in Supply CRM (CP Inventory → Submissions). CP stays for Home, Logs, Users, Tickets and "View as CP"; partners see no change. On the old app a board action, and saving a filter preset, now say "This moved to Supply CRM".
- [ ] CP web: `EDITS_MOVED=1`, redeploy.
- [ ] Checks on the old app: sign-in and the board load; changing a status says "This moved to Supply CRM"; a ticket reply still works; the Users page still saves (when there is a real change to make). Partners' submissions keep coming in: `SELECT max(submitted_at) FROM submissions` (CP DB) keeps moving.
- [ ] Checks on ours: change a status on a card with no Forms link, add a note, schedule a real visit when one is due (it reaches Forms), add inventory on behalf when there is a real one.
- [ ] Next day: logs of both apps have no new errors. **Keep CP web running**: the partners' app, OTP sign-in, the relay, the sync scripts, tickets, Users and "View as CP" still use it.

## 4. Later: re-point the sync scripts and the relay, ONE AT A TIME
These addresses stay open on CP (`EDITS_MOVED` doesn't touch them), so this is not needed for the swap; move each when its owner is ready. Both apps write the same database, so a caller works on either side.
The contract stays as it is: same body, same headers (`X-Sync-Token`; the relay's key header, `X-Broker-Id`, `X-Sales-Id`), same answers. Only the address changes: `https://cp-inventory-portal.onrender.com/api/<path>` → `https://ohsupplycrm.onrender.com/api/cp/<path>`. Set the key on our web **first**, wait for the deploy, then change the caller.
⚠ Wherever `SYNC_SECRET_TOKEN` or `RELAY_API_KEY` is set, those addresses write that environment's CP DB. The local `.env` has CP's real keys and the prod CP DB, so a local backend accepts those calls too and writes prod.

### 4.1 Sync scripts (`X-Sync-Token`)
- [ ] Our web: `SYNC_SECRET_TOKEN` = CP's value. Check: `curl -i -X POST https://ohsupplycrm.onrender.com/api/cp/sync/channel-partners` answers **401** (503 = not set). Don't test with `/collated-data`: it answers 200 to anyone (section 7).
- [ ] Re-point each caller, one at a time:

| CP address | Caller | What to change |
|---|---|---|
| `POST /api/sync/channel-partners` | Apps Script "shift to Neon.gs" (CP list sheet; in CP's repo) | Script Property `CP_SYNC_API_URL` = `https://ohsupplycrm.onrender.com/api/cp/sync/channel-partners`. The path is in the property: no code edit. |
| `POST /api/sync/channel-partners/update` | Apps Script "update CP details.gs" (00:00 and 12:00; in CP's repo) | Script Property `CP_UPDATE_API_URL` = `https://ohsupplycrm.onrender.com/api/cp/sync/channel-partners/update` (it reuses `CP_SYNC_TOKEN`). |
| `POST /api/sync/acquisition-prices` | unknown ("weekly"; no code in any repo) | find the script in Google first; change host and path (`/api/sync/` → `/api/cp/sync/`). Nothing reads that table. |
| `GET /api/sync/submissions` | unknown (export to Sheets, "every 15 minutes"; no code in any repo) | same |
| `POST /api/sync/collated-data`, `GET /api/sync/collated-data/stats` | the Leadsquare sheet's script (no code in any repo) | the POST writes nothing on either side (copied as CP has it): re-point it, or delete its trigger |

- [ ] Check each one: the script's execution log shows HTTP 200 for its next run (only our web has `/api/cp/sync/...`, so a 200 means it reached us; 404 = the path still lacks `/cp`; 401 = the token). Our web log shows its line and CP web's log no longer does: `[cp-update] applied: …`, `[acq-sync] TRUNCATE+INSERT complete …`, `[cp-sync] added CP …` (only when the sheet has a new CP).

### 4.2 The relay (mobile sales app)
Contract: `POST /api/cp/relay/submissions/on-behalf`; header `X-API-Key` (or CP's `RELAY_API_KEY_HEADER`) = `RELAY_API_KEY`, `X-Broker-Id` = the CP's phone, `X-Sales-Id` = the salesperson's phone, `X-Sales-Name` optional; the body as CP takes it. The same answers as CP (503 not configured, 401 wrong key, 400 missing header, 404 unknown broker).
- [ ] No caller was found in any repo. Find it first: CP web's log shows `[relay/on-behalf] sales=… target_cp_id=…` for each call.
- [ ] If that caller also uses the key on partner addresses (the relay acting as a partner: the key plus `X-Broker-Id` on `/api/submissions`, `/api/me`, …), it waits for step 5. Until then ours answers those with 401 / 503.
- [ ] Our web: `RELAY_API_KEY` = CP's value; also `RELAY_API_KEY_HEADER`, `RELAY_SALES_ID_HEADER`, `RELAY_SALES_NAME_HEADER`, but only if CP sets them. Check: `curl -i -X POST https://ohsupplycrm.onrender.com/api/cp/relay/submissions/on-behalf` answers **401** (503 = not set). This key can submit as any CP (CP's design), here as on CP.
- [ ] Re-point the caller's base URL. Check: our web log shows `[relay/on-behalf] …` for its next call, CP web's log doesn't, and the listing appears on the board.

## 5. Later: the partner switch (only when the partners' app moves)
Not part of this swap: the partners' app and OTP sign-in stay on CP (D3). The partners' frontend is not copied here; moving it is its own plan. What our backend needs then:
- [ ] Port the Phase 1 D8 block into `backend/cp/routes/submissions.py` first (it refuses a partner's visit booking on a Forms-linked flat past Visit Requested). It is in neither CP at `1a384fe` nor our copy: copy the hunks of `docs/patches/cp-book-visit-block.patch` (`README-cp.md`), list them as a ruled edit in `backend/tests/test_cp_copy.py` (EDITS), and add a test in `test_cp_partner.py` (409 on such a flat).
- [ ] Our web, copied from CP web: `CPP_JWT_SECRET` (CP's `JWT_SECRET`; must differ from our `JWT_SECRET`), `CPP_FRONTEND_ORIGIN` (the origin the partners' browser uses; the cookie guard falls back to `http://localhost:5173`), `FLASK_ENV=production` (Secure cookies), `OTP_ENABLED=true`, `KALEYRA_API_KEY` (and `KALEYRA_SID`, `KALEYRA_SENDER_ID`, `KALEYRA_TEMPLATE_ID`, `AUTH_COOKIE_*`, `OTP_*` limits only if CP sets them). Still never `OTP_DEV_BYPASS_PHONES`. OTP texts are REAL SMS.
- [ ] Then `CP_PARTNER_API=1`. Our web refuses to start unless CP's `Config.validate()` passes and `OTP_ENABLED=true`; on a failed deploy Render keeps the old one running. Its error names CP's variables (`backend/cp/config.py:122,124`): "`DATABASE_URL`" there means our `CP_DB_URL`, "`JWT_SECRET`" means our `CPP_JWT_SECRET`. **Never** set `DATABASE_URL` or `JWT_SECRET` on our web to fix it: those are our Direct DB and our sign-in. Check: `curl -i https://ohsupplycrm.onrender.com/api/cp/rm-contacts` answers 200 (before it was 503 "switched off until the partners' app moves").
- [ ] Contract: the partner addresses are CP's own with `/cp` added (`/api/auth/send-otp` → `/api/cp/auth/send-otp`, `/api/submissions` → `/api/cp/submissions`, …), same bodies and answers. With the switch on, the "View as CP" address works here too (no screen for it here), and `RELAY_API_KEY` (if set) acts as any partner on those addresses, as in CP.

## 6. Rollback (newest step first)
- Partner switch: remove `CP_PARTNER_API` on our web (its addresses answer "switched off" again).
- Edits: remove `EDITS_MOVED` on CP web, redeploy. If `MEMBERS_READ_ONLY` was lifted for this swap, putting it back is the user's decision too, and it applies to every member app-wide, not just CP's; put it back only after `EDITS_MOVED` is removed, or CP staff can act nowhere.
- A caller: put its old URL back (for the scripts, the Script Property), then remove that key on our web. CP's addresses are never blocked, so this works at any point.
- A sync: **ours off first**: remove `JOB_CP_<NAME>` (cron and web), then remove `JOB_<NAME>` on CP web (and the CP cron). To stop all of ours at once, suspend `supply-crm-cp-crons`, but the web switches still have to be removed (our board load runs them).
- Edits made in Supply CRM stay; both apps write the same tables.

## 7. CP bugs copied as they are (user decision, 28 Dec: fix later, in both apps)
Lines are in our copy, `backend/cp/` (each copies CP at `1a384fe`).
- **Counter offer gives a 500 for an RM or a manager.** `routes/admin.py:1635` reads `g.user["cp_id"]`, and an `rms` session has no `cp_id` (`auth.py:127-138`, the same payload as CP's RM login). Admins can send one.
- **Five actions skip the scope check**, so any RM, manager or admin can act on any card by id: counter offer (`routes/admin.py:1557`), schedule visit (`:2114`), reschedule (`:2532`, which reads through `_load_scheduled_submission` `:2516`), cancel (`:2651`), bulk schedule (`:2725`). Status, bulk status, note, edit and reassign RM do scope (`_scoped_city_filter`).
- **Viewers can edit a card** (unit details, photos): `PATCH /api/cp/admin/submissions/<id>` has `@require_staff` but no `@require_acting_staff` (`routes/admin.py:1729-1735`). Pinned by `test_cp_writes.py:193`. In Supply CRM `MEMBERS_READ_ONLY` refuses it for now. There were no active viewers on 28 Dec.
- **The manual-status lock and the status sync use different keys.** A card with a `forms_uid` can't be moved by hand (`routes/admin.py:1518`; bulk: `:3554`), but the status sync matches `cp_inventory_status.cp_id` to `public_id` (`:476-498`). So a card with a status row but no `forms_uid` can be moved by hand and then moved back by the sync.
- **`/me` ignores `is_viewer`, so viewers come back as `rm`.** `routes/auth_routes.py:446-452` selects no `is_viewer`, so `_resolve_role` (`:160-171`) answers `rm`. So the screens show a viewer an RM's controls; the server still refuses viewers on the `@require_acting_staff` routes.
- **The `cp_notes` table doesn't exist**, so adding or deleting a CP note fails with a 500 (`routes/admin.py:3626-3689`; `INSERT` at `:3648`, `DELETE` at `:3677`). It is in neither CP's `schema.sql` nor its migrations, nor in the throwaway copy of prod's schema. No screen calls these (CP's `api.js` has the methods, unused).
- **`/api/cp/health` shows DB error text to anyone**: no sign-in (`routes/health.py:12-20`), and `db.py:59-108` returns `error: <first 100 characters>` for each DB that fails.
- **`/api/cp/sync/collated-data` answers 200 before its token check and writes nothing** (`routes/sync.py:110-115` returns before `_require_sync_auth` at `:117`; CP turned the inventory writes off on 8 Jul).
- **Force logout doesn't end Supply CRM sessions.** `routes/admin.py:5082` and `:5111` set `force_logout_at`, but `_is_force_logged_out` only runs for CP-signed tokens (`auth.py:182`). Our sign-in is read from the live CP row on every request (`auth.py:164-173`, `iat` = now at `:149`). Deactivating the staff row does end it.
- **A Forms 401 signs the user out of all of Supply CRM.** `_call_forms` (`routes/admin.py:2507-2508`, used by reschedule and cancel) passes Forms' 4xx status straight through, so a Forms 401 (for example a bad `INTERNAL_API_KEY`) reaches the browser as 401, and our shared client ends the session. CP's own frontend also logs out on a 401.
- **The new-listing alert mail reaches nobody.** It goes to `channel_partners` rows with `role = 'rm'` in the listing's city (`services_email.py:170-172`); it never reads `rms`, and the CP DB has no such row (28 Dec, live: the only non-partner rows are the 6 admins). Every alert logs "No RM email … skipping alert" (`:187`). Its link points at CP's old board (`:108`). So our web leaves `GMAIL_*` / `ALERTS_ENABLED` unset (step 1). To fix later in both apps: recipients from `rms`, and a link to Supply CRM.
- **`public_id` numbering breaks after …9999 in a city.** The next number comes from `ORDER BY public_id DESC` (`public_id.py:76`), a text sort, so `…9999` stays the "latest" and every new submission after it asks for `…10000` again. The live unique index `uq_sub_public_id` (made by hand, not in code) turns that into a failed submission, not a duplicate; the same goes for two submissions in one city at the same moment (the lock at `:78` covers only the latest row). Now both apps insert submissions (CP's partners, our "Add inventory on behalf"). Far off: highest on 28 Dec OHLNC 4761, OHLGHC 3516, OHLGC 2595.
- **With the partner switch on, the relay key can act as a CP admin.** `_relay_user_or_none` (`auth.py:231`) takes any active `channel_partners` row by `X-Broker-Id` (`:263`), the 6 admin rows included, on every `@require_auth` route (`:363`). The on-behalf relay route itself refuses admin rows (`:348`). Off while `CP_PARTNER_API` is unset.
