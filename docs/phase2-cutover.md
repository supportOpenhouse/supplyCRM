# Phase 2 swap: Direct Inventory's work moves to Supply CRM

Plain steps, in order. Both apps use the same databases, so nothing is copied and nothing is migrated. Patch and its README: `docs/patches/direct-cutover.patch`, `docs/patches/README-direct.md`.

Names used below:
- **Our web** = Render `supply-crm` (`https://ohsupplycrm.onrender.com`). **Our cron** = Render `supply-crm-direct-crons`.
- **Direct web** = Render `direct-inventory-portal` (`https://direct-inventory.onrender.com`, also behind `https://direct-inventory-portal.vercel.app/api/*`). **Direct cron** = Render `direct-inventory-crons`.
- Direct app DB = `DATABASE_URL`.

## What the Direct patch blocks
Same list as `docs/patches/README-direct.md`.
- `JOB_<NAME>=0` on the Direct cron: that one job is skipped (its log says `── <name>: skipped (JOB_<NAME>=0)`). Unset = runs as today.
- `EDITS_MOVED=1` on Direct web: every `POST` / `PUT` / `PATCH` / `DELETE` answers 410 `{"error":"This moved to Supply CRM"}`. So it blocks: add / edit / assign / bulk / notes / unarchive / society fix, CP match scan, supply-sync, assign-missing, visits schedule / reschedule / cancel, presets, AI-call convert, click-to-call, call sync, incoming-call acknowledge (and any write route added later).
  Still open: `GET` / `HEAD` / `OPTIONS` (all reads); `POST /api/auth/google` (sign-in); `POST /api/bonvoice/webhook`; `POST /api/ai-calls/ingest`; `POST /api/sync/sheet` and `/api/sync/oh-pricing`; `POST /api/visits/forms-webhook`; and what did not move: **tickets** (`/api/tickets`, `/api/tickets/...`), **the dialer** (`/api/dialer/...`), **Live Calls** (`/api/live-calls/...`) and **Users** (`/api/users...`: adding someone, their phone, role, active or not).
- The dialer has its own switch, `DIALER_ENABLED` (already in Direct). The swap does not change it.

## 1. Before (days ahead)
- [ ] Phase 2 is deployed on Render and Vercel. No migration in this phase.
- [ ] Check which blueprint Render applies (ours is `backend/render.yaml`). The cron and every env var below must really exist in the dashboard.
- [ ] Our web: copy from Direct web's Render settings: `FORMS_APP_URL`, `INTERNAL_API_KEY`, `BONVOICE_BASE_URL`, `BONVOICE_USERNAME`, `BONVOICE_PASSWORD`, `BONVOICE_TOKEN`, `BONVOICE_DID`, `BONVOICE_CHANNEL_ID`, `CP_INVENTORY_TABLE`. Leave unset what Direct leaves unset (don't add an empty value). `CP_DB_URL` and `MEETINGS_DATABASE_URL` must be set too. These place REAL calls and book REAL visits.
- [ ] Our web: `BONVOICE_WEBHOOK_SECRET`, `AI_CALLS_TOKEN`, `SYNC_TOKEN`, `JOB_DIRECT_SUPPLY_SYNC`, `JOB_DIRECT_ASSIGN_MISSING` stay **unset** for now.
- [ ] Create `supply-crm-direct-crons` and **suspend it**. Set its env (same values as Direct): `DATABASE_URL`, `PROPERTIES_DB_URL`, `CP_DB_URL`, `MEETINGS_DATABASE_URL`, `BONVOICE_BASE_URL`, `BONVOICE_USERNAME`, `BONVOICE_PASSWORD`, `BONVOICE_TOKEN`, `BONVOICE_DID`, `BONVOICE_SYNC_LOOKBACK_DAYS`. No `JOB_DIRECT_*` yet.
- [ ] **Resume `supply-crm-direct-crons`** (any day before Day 1; it runs every 10 minutes). With no `JOB_DIRECT_*` set it runs nothing and exits 0. Check: its next run's log reads `no job enabled (set JOB_<NAME>=1), nothing run` and the run is green. **Without this step no job of ours ever runs**, whatever is switched on later.
- [ ] Direct's owner applies `direct-cutover.patch` and deploys web and cron, setting nothing. Check: the next Direct cron run looks as before (that only proves it still runs: the proof the patch is in is Day 1's `skipped` line). **No `JOB_<NAME>=0` does anything until this is deployed.**
- [ ] In the Render dashboard, `direct-inventory-crons` is Direct's **only** cron job. The older dashboard crons (Locality Map, multi table sync, auto-assign) call `scripts/run_*` directly, so `JOB_<NAME>=0` cannot stop them: delete or suspend any that still exist, or that job keeps running on Direct after its day.
- [ ] **Everyone who works in Direct needs Direct Inventory = Full.** Direct's RMs have it by default (`access.defaults`, 28 Dec), and our admins have everything. **Direct's managers don't: give each Full on the Users page** (`/users`; only Forms super users can save there): it is hidden for them by default, and Read = look only. Full lets them save, and Direct's own role (RM / manager / admin) still decides what. It works at once, no deploy, and it is safe before the swap (both apps write the same database).
  Who needs it by hand (Direct DB, read only): `SELECT lower(email) AS email, name, role FROM users WHERE is_active AND role <> 'rm' ORDER BY 1` (skip our admins). Whose access is saved, so the default no longer counts for them (the 46 active RMs were saved on 28 Dec with Full on the dashboards they were an RM of that day) (Properties DB, read only): `SELECT lower(email) AS email, supplycrm_access FROM users WHERE is_active AND supplycrm_access IS NOT NULL ORDER BY 1`: each of them who works in Direct must say `"direct": "full"`.
  Someone with no Forms row: add them on the Users page. That creates their Forms row, so they can also sign in to Forms, with no forms to fill. Someone **inactive** in Forms can't use Supply CRM at all, whatever their Direct user says.
  The other half is their active row in Direct's `users`, added on the **old Direct app's** Users page (our Lead areas page only sets areas and managers): Full opens nothing without it. An admin of ours without one sees everything and can't save ("To make changes here, your email needs a row in Direct Inventory").
- [ ] Smoke test (read only unless it is real work): an admin opens Direct Inventory from the sidebar (Inventory section, a new tab); Home, a lead list, a lead popup, Lead areas and Call Log load; an RM sees their leads and saves a filter preset; an RM set to Read gets "READ ONLY FOR YOU AS OF NOW" for the same; someone without a Direct user (and not an admin of ours) doesn't see it; "Assign New Leads" says it is switched off until swap day.
- [ ] Tell the team what is **not** in Supply CRM: auto-dialer (Schedule Campaign, Previous Campaigns), Live Calls, Tickets (still raised on the old app), Direct's Logs page (use our Logs), and Direct's user accounts: a new RM is added, and one who leaves is switched off, on the old app's Users page (someone left active there keeps getting leads). Live Calls still moves leads from the old app: a call result moves the lead to follow-up (or call not received), and 10 missed calls on a never-connected lead reject it.
- [ ] Tell the team two things Direct already does and we copied as is: an RM can open and edit another RM's lead through its link; the status popup pre-fills an invalid follow-up date (re-pick the date before saving).

## 2. Jobs: ONE PER DAY
For each job, in this order: (a) Direct cron: set `JOB_<NAME>=0`; (b) our side: set `JOB_DIRECT_<NAME>=1`; (c) **same day, within ~10 minutes** (each cron's next run): Direct's cron log shows `── <name>: skipped (JOB_<NAME>=0)` **and** ours shows `direct_<name>: done`, next to the `done` lines of the jobs switched on before it; (d) check the next day. Don't start the next one until (d) passes.
On Day 1, Direct's `skipped` line is also the only proof that the Direct patch is deployed. In our cron log a bad job prints `direct_<name>: FAILED` (with the error).
If (c) fails, the job runs twice or nowhere. No `skipped` line on Direct (patch not deployed, or a typo in the name): remove ours (`JOB_DIRECT_<NAME>`) until fixed. Ours shows `no job enabled (set JOB_<NAME>=1), nothing run`, or no run at all (our cron suspended, or the switch missing): remove Direct's `JOB_<NAME>=0` at once (Direct runs it again), then fix ours and start the day again.

### Day 1: assign-missing
This job is the only thing that assigns the outside scraped-lead feed's leads (see "Not callers"): a day without it = new scraped leads stay with no RM.
- [ ] Direct cron: `JOB_ASSIGN_MISSING=0`.
- [ ] `JOB_DIRECT_ASSIGN_MISSING=1` on **both** our cron **and** our web (web = Assign New Leads, Reassign Leads, Track Tasks).
- [ ] Before (a): note the open leads sitting on the Unallocated user (184 on 22 Dec). Read only:
  `SELECT count(*) FROM inventory WHERE NOT consider_deleted AND (SELECT id FROM users WHERE lower(trim(name)) = 'unallocated' OR lower(email) = 'test@openhouse.in' ORDER BY id LIMIT 1) = ANY(assigned_rm_ids)`
- [ ] Same day, within ~10 minutes: Direct's cron log shows `── assign-missing: skipped (JOB_ASSIGN_MISSING=0)`; ours shows `assign-missing: updated=… scanned=… remaining=…` and then `direct_assign_missing: done`.
- [ ] Next day: this returns 0: `SELECT count(*) FROM inventory WHERE cardinality(assigned_rm_ids)=0 AND NOT consider_deleted`. Our cron log shows `assign-missing: updated=… scanned=… remaining=0`.
- [ ] Next day: the Unallocated count above has **not grown**. The check before can pass while matching is broken: if our Properties DB read fails, the micro-market match is skipped quietly and leads drop to Unallocated, so "no lead without an RM" still reads 0. If it grew: switch back (rollback, a job) and find out why first.
  (Direct's own Assign / Reassign buttons still work until step 4; same rules, same DB.)

### Day 2: supply-sync (and the Bonvoice call-log pull)
- [ ] Direct cron: `JOB_SUPPLY_SYNC=0`.
- [ ] `JOB_DIRECT_SUPPLY_SYNC=1` on **both** our cron **and** our web (web = the Pipeline page's sync on open, Sync from Bonvoice).
- [ ] Same day, within ~10 minutes: Direct's cron log shows `── supply-sync: skipped (JOB_SUPPLY_SYNC=0)`; ours shows `supply-sync: source_rows=…` and then `direct_supply_sync: done`.
- [ ] Next day: our cron log shows `supply-sync: source_rows=… matched=… updated=…` with `matched` like Direct's last runs, and `bonvoice: synced …` with no `call-log sync failed`. A stage changed in the Supply Tracker shows on the lead within 10 minutes. Call Log has yesterday's calls.

### Day 3: backfill-locality
- [ ] Direct cron: `JOB_BACKFILL_LOCALITY=0`. Our cron: `JOB_DIRECT_BACKFILL_LOCALITY=1`.
- [ ] Same day, within ~10 minutes: Direct's cron log shows `── backfill-locality: skipped (JOB_BACKFILL_LOCALITY=0)`; ours shows `direct_backfill_locality: done`.
- [ ] Next day: our cron log shows `master_societies: … distinct societies`, and on later runs `inventory rows that would change: 0` / `updated 0 inventory rows` (unless a society changed).

### Day 4: ai-call-push
- [ ] Direct cron: `JOB_AI_CALL_PUSH=0`. Our cron: `JOB_DIRECT_AI_CALL_PUSH=1`.
- [ ] Same day, within ~10 minutes: Direct's cron log shows `── ai-call-push: skipped (JOB_AI_CALL_PUSH=0)`; ours shows `direct_ai_call_push: done`.
- [ ] Next day: our cron log shows `ai-call-push: candidates=… added=… skipped=…` with no error. A new AI call tagged want-to-sell appears as a lead (or has its skip reason in the log).

### Day 5: meeting-calls
- [ ] Our cron has `MEETINGS_DATABASE_URL`. **If it is unset the job is silently skipped** and still prints `done`.
- [ ] Direct cron: `JOB_MEETING_CALLS=0`. Our cron: `JOB_DIRECT_MEETING_CALLS=1`.
- [ ] Same day, within ~10 minutes: Direct's cron log shows `── meeting-calls: skipped (JOB_MEETING_CALLS=0)`; ours shows `meeting-calls: {…}` and then `direct_meeting_calls: done`.
- [ ] Next day: our cron log shows `meeting-calls: {…}` and **not** `'skipped': True`; `SELECT max(received_at) FROM meeting_app_calls` is recent (if RMs made calls).

## 3. Re-point the callers: ONE AT A TIME, before `EDITS_MOVED`
Set the token on our web **first**, wait for the deploy, then change the caller. Each caller may be using either Direct hostname (Render or Vercel): replace whichever it has. After each one, run that step's own check: neither web service logs each request (both run gunicorn without an access log), so each check names an app log line, the caller's own log or a query.

### 3.1 Bonvoice webhook
- [ ] If POCs or CP RMs will call through Supply CRM: Bonvoice calls count as "ours" only when a number matches a phone in the Direct `users` table or `BONVOICE_DID`. Add their phones there first, or their calls are dropped from the log.
- [ ] Our web: `BONVOICE_WEBHOOK_SECRET` = Direct's value. **If Direct's is empty, make a new one**: Direct accepts everything then, ours refuses everything.
- [ ] `GET https://ohsupplycrm.onrender.com/api/direct/bonvoice/webhook?token=<secret>` answers `{"status":"ok"}`.
- [ ] In the Bonvoice account set the call-log webhook to that same URL.
- [ ] Check: place one test call to your own number; our web log shows `bonvoice callback type=…` lines for it, Direct web's log shows none for it (the same code logs the same line there), and the call appears in Call Log with its recording.

### 3.2 calling-console (AI calls)
- [ ] Our web: `AI_CALLS_TOKEN` = the console's `DI_AI_CALLS_TOKEN` (same as Direct's `AI_CALLS_TOKEN`).
- [ ] `curl -i -X POST https://ohsupplycrm.onrender.com/api/direct/ai-calls/ingest` answers **401** (503 = token not set).
- [ ] calling-console: `DI_AI_CALLS_URL=https://ohsupplycrm.onrender.com/api/direct/ai-calls/ingest`, same `X-AI-Calls-Token`. Body is one object or a list, upserted on `call_id`; it retries until it gets a 2xx.
- [ ] Check: the console's push report for its next run shows every push to the new URL answered 2xx (a 401 there = the token differs; it keeps retrying), and a new call shows under AI Call Leads.
- [ ] If Bolna's own dashboard has a webhook to Direct (none found in code), point it at the same URL with `?token=`.

### 3.3 OH pricing sheet (Apps Script `sync_oh_pricing.gs`)
It feeds the OH prices the Tracker, CP, the demand portal and we read. Who does it: the pricing sheet's owner (the script lives in that sheet). Not on a Friday around 10:00 (its trigger).
- [ ] Our web: `SYNC_TOKEN` = Direct's `SYNC_TOKEN`.
- [ ] **A property change alone is not enough**: our path has `/direct` in it. In the pricing sheet: Extensions > Apps Script, function `OHP_postBatch_`, change this one line and save.
  Old: ``const resp = UrlFetchApp.fetch(`${backendUrl}/api/sync/oh-pricing`, {``
  New: ``const resp = UrlFetchApp.fetch(`${backendUrl}/api/direct/sync/oh-pricing`, {``
- [ ] Project Settings > Script Properties: `BACKEND_URL` = `https://ohsupplycrm.onrender.com` (no trailing slash, no `/api`). `SYNC_TOKEN` stays. Do both edits together: one without the other fails.
- [ ] Before: note `SELECT source_sheet, count(*), max(last_synced_at) FROM oh_pricing GROUP BY 1`.
- [ ] Push once by hand (run `OHP_runPricingSync`). (The first batch, `is_first_batch`, deletes that sheet's rows and the rest add to them: if a later batch fails, run it again.)
- [ ] Check it landed: the Apps Script execution log shows HTTP 200 for every batch of both sheets (only our web has `/api/direct/sync/oh-pricing`, so a 200 means both edits are in and it reached us; 404 = one of the two edits is missing, 401 = `SYNC_TOKEN`); the query above has `max(last_synced_at)` = now and counts as before (unless the sheet changed).
- [ ] After the next Friday trigger, check the same two again.

### 3.4 Sheet sync (`sync_direct_inventory.gs`, `/sync/sheet`)
Dormant since August, but its daily 11:00 trigger may still be installed.
- [ ] Delete the trigger (the sheet's owner). If the sheet is to stay in use instead, edit its one line and the same two Script Properties as 3.3:
  Old: ``const resp = UrlFetchApp.fetch(`${backendUrl}/api/sync/sheet`, {``
  New: ``const resp = UrlFetchApp.fetch(`${backendUrl}/api/direct/sync/sheet`, {``

### 3.5 Forms webhook
No caller was found, so Supply CRM does not have this address.
- [ ] `SELECT max(created_at) FROM activity_log WHERE actor_email = 'system:forms-webhook'` shows nothing recent, and Forms' settings hold no `/api/visits/forms-webhook` URL. If either does, stop: we need to add it first.

### Not callers (nothing to change)
CP's `POST /api/sync/collated-data` and the Meta responses script write Direct's database directly, and Meetings, the Tracker and others read it. They keep working because the database doesn't change. **A DB password change would stop them.**
The **outside hourly scraped-lead feed** (in no repo) also writes new leads straight into Direct's `inventory`, with Direct's owner DB password, and leaves them unassigned: **assign-missing is their only assignment**. Nothing to re-point, but from Day 1 our cron is what assigns them (Day 1 checks), and rotating that password stops the feed.

## 4. Last: `EDITS_MOVED=1` on Direct (a weekday morning)
- [ ] Steps 2 and 3 are all done.
- [ ] Everyone who works in Direct has Direct Inventory = Full (step 1: the managers set by hand, nobody else set to less). From this step on, someone without it can't change a lead anywhere.
- [ ] Tell the team that edits and click-to-call are now in Supply CRM; tickets, the dialer, Live Calls and Direct's user accounts stay on the old app.
  - Live Calls' Connected? Yes / No still saves, and **still moves the lead** (to follow-up or call not received, rejected after 10 misses on a never-connected lead). Any other change to the lead (Change status, booking a visit) must be done in Supply CRM.
  - The old app then shows small errors, all harmless: Track Tasks may show a "Not saved — This moved to Supply CRM" toast when it opens (its assign-missing call); saving a filter preset shows the same toast; acknowledging an incoming call fails silently (the call comes back in the bell).
- [ ] Direct web: `EDITS_MOVED=1`, redeploy.
- [ ] Checks on the old app: sign-in and lists work; saving a note says "This moved to Supply CRM"; a ticket reply still works.
- [ ] Checks on ours: add a note, change a status, book a real visit when one is due (it reaches Forms), place a call from a lead.
- [ ] Next day: logs of both apps have no new errors. Once all five jobs say `skipped` on the Direct cron, it can be suspended. **Keep Direct web running** (tickets, dialer, Live Calls, Users).

## 5. Rollback (newest step first)
- Edits: remove `EDITS_MOVED` on Direct web, redeploy. Direct's staff can keep Direct Inventory = Full (both apps write the same database). To stop them saving here, set them back to Read on the Users page, but only after `EDITS_MOVED` is removed, or they can act nowhere.
- A caller: put its old URL back (for the scripts, the line and the property), then remove that token on our web. Direct's addresses are never blocked, so this works at any point.
- A job: **ours off first**: remove `JOB_DIRECT_<NAME>` (cron, and web for assign-missing / supply-sync), then remove `JOB_<NAME>` on the Direct cron. To stop all of ours at once, suspend `supply-crm-direct-crons`, but the web switches still have to be removed.
- Edits made in Supply CRM stay; both apps write the same tables.
