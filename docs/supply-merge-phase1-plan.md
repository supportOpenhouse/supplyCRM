# Supply merge Phase 1 (Supply Closure Tracker): build plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supply CRM takes over every Tracker action except token approval: notes, follow-ups, field edits, status override (with the CP mirror), the Team page, the Mails and Seller App boxes, `LEGACY-*` rows, priority list and the WhatsApp reminders. The Tracker keeps running for token approval only (D2).

**Architecture:** One rules module (`services/tracker.py`) holds the Tracker's exact rules (who may edit what, log shapes, `timestamp_ist`, the LEGACY upsert). Every write goes through Phase 0's `writes.update` (or a sibling `writes.insert`), so it is one transaction with its log row and records a change so both workers refresh. Actions target the flat's **current Forms record** (its `uid`, or `LEGACY-*`). The UI lives only in the Supply Tracker list's row dropdown (`UnitDropdown`: Status and Followup Date on every tab, plus the Notes, Closure edits, Seller App and Mails tabs); the shared unit page stays read-only, as at a4bc230 (user, Dec 23: the task lists below still name the unit page from the first build). The Team page is new. The reminders become a job in `jobs.py` that sends through `senders.py`.

**Tech Stack:** as Phase 0. New env on Render: `GOOGLE_SERVICE_ACCOUNT_JSON`, `TMD_API_URL`, `TMD_SUPPLY_KEY`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_UPLOAD_PRESET`, `LEGACY_SHEET_URL`, `INTERAKT_API_KEY`, `CP_WRITE_DB_URL` (= CP DB, read/write). Copy the values from the Tracker's Vercel settings.

**Spec:** `docs/phase1-tracker-spec.md` (the Tracker's exact behaviour, code-only, 23 Dec). Background: `docs/supply-merge-our-plan.md` Phase 1 and decisions D2 / D8 / D11.

## Global Constraints

- Everything in Phase 0's Global Constraints (`docs/supply-merge-build-plan.md`): no commits, no TMD change, throwaway DB for every write test, no bank/KYC/loan columns, "POC" on screen, `styles.css` classes only, threads only in `gunicorn.conf.py`, plain-assert tests, time zone per column.
- **Writes are byte-for-byte the Tracker's** (spec section numbers in brackets) except where a line below says "fix". Same columns, values (`value || ""`, never NULL), the same JSON key order in `legacy_edits.value` (`json.dumps(x, separators=(",", ":"), ensure_ascii=False)`), the same `action` / `category` / `details` keys incl. `source` and `timestamp_ist` (`datetime.now(IST).strftime("%d/%m/%Y, %H:%M:%S")`).
- **Our own differences, on purpose:** `dashboard='Supply CRM'` on every log row (TMD reads none of these); `source:"supply_crm"` instead of `"supply_dashboard"`; every log in the same transaction as its change; every write checks `access.sees` on the flat; the Cancelled Post Token lock fails CLOSED; follow-up clears are logged.
- **Who may edit** = the person's Tracker role (`person.tracker.role`: viewer / commenter / manager / admin), with Supply CRM admins (Direct admins) treated as Tracker admins; Rahool's scores = `rahool@openhouse.in`. No Tracker role = read only. (Phase 5 replaces this.)
- **Actor name** in logs and notes = the person's Forms name if they have one, else `person.name` (POC matching uses Forms names).
- **NOW()** columns stay naive UTC: never `SET TIME ZONE` on a session.
- Token approval, access requests, `dashboard_users` admin, force logout, bug reports, the Deal Terms box and the activity-log page stay in the Tracker (spec table (a)).

## Rulings already made (by the controller, before execution)

1. **Deal Terms box is not ported:** it shows the seller's bank rows (no-bank rule) and approvers use it next to the approval, which stays in the Tracker.
2. **CP mirror = CP's own rules (D8):** status and reason come from the trigger's `cp_inventory_status.cp_status` / `supply_status` (the same source CP's own board sync and the Tracker's mirror use), so there is no flip-flop with CP's sync. `tracker_status` is NOT used for CP (that's D7's job). Update only when the status changes; never move a submission out of `Visit Cancelled`; one `submission_events` row per change. Key `submissions.forms_uid = uid` (the Tracker's key). Runs after our commit (another database); a failure is logged and healed by CP's own board sync.
3. **OH price column = ours** (Direct's rule, user Dec 16), not the Tracker's exact-area rule.
4. **Reminders:** full-name phone match only, active Forms users only (fixes the wrong-person risk). The Tracker's "no status filter" is kept for parity: dead and closed leads are still reminded. (Change later if wanted.)
5. **8-second window:** server replaces the last follow-up entry only when the SAME person wrote it under 8 s ago (fix: the Tracker replaced anyone's).
6a. **POC options use Forms names** (Task 5 review): `dashboard_users` commenters/managers joined to Forms `users` by email, label = Forms name, else dashboard name, else nameFromEmail. Otherwise a chosen POC can fall outside our scope (exact Forms-name match).
6b. **Small differences kept:** a NULL old value counts as "" (NULL→"" logs nothing); a non-string value for a text field is a 400.
6. **The Tracker and CP code changes are patches, not edits in their repos:** `docs/patches/tracker-cutover.patch` and `docs/patches/cp-book-visit-block.patch`, with a README each, for their owners to apply (our local checkouts are stale).

## Review Focus

1. **A POC edits a flat outside their scope through the API.** Expect 403 for every write endpoint. Test: Task 2.
2. **Status change while the lock lookup errors.** Expect refusal, no write, `is_token_refunded` untouched. Test: Task 6.
3. **Two people set a follow-up within 8 s.** Expect two entries, not one replaced. Test: Task 4.
4. **A LEGACY row edit when the `legacy_edits` read fails.** Expect the write refused, history intact. Test: Task 4.
5. **The reminder job run twice in a day.** Expect the second run to send nothing for the same type and day. Test: Task 9.

---

### Task 1: CP write pool and CP writes

**Files:** Modify `backend/db.py`, `backend/config.py`, `backend/writes.py`; Test `backend/tests/test_writes.py`, `backend/tests/throwaway.py`.

**Interfaces:**
- Produces: `db.get_cp_write_conn()` on `config.CP_WRITE_DB_URL` (maxconn 2, read/write; raises RuntimeError when unset). throwaway.use() patches it to scrm_cp.
- Produces: `writes.update("cp", ...)` and `writes.cp_event(submission_id: int, kind: str, from_status: str | None, to_status: str | None, note: str | None, actor_cp_id: int | None, actor_rm_id: int | None)` → a log callable inserting CP `submission_events` with the exact columns CP writes (read `CP-Inventory-Portal/backend/routes/admin.py` `_sync_status_from_cp_inventory` and its event insert).

- [ ] Test: `update("cp", "submissions", {"id": s}, {"status": "Offer"}, logs=[cp_event(s, "status_change", "Visit Completed", "Offer", None, None, None)])` writes both; a failing event rolls back the status.
- [ ] Run `.venv/bin/python -m backend.tests.test_writes` → FAIL; implement; → `ok`.
- [ ] Hand over for review.

### Task 2: Tracker rules module and LEGACY rows

**Files:** Create `backend/services/tracker.py`, `backend/tests/test_tracker.py`; Modify `backend/services/units.py` (load LEGACY rows), `backend/config.py`.

**Interfaces:**
- Produces: `tracker.role(person) -> str` ("viewer" | "commenter" | "manager" | "admin"; Supply CRM admin → "admin"; no Tracker row → "viewer").
- Produces: `tracker.may(person, field) -> str | None` → None or the Tracker's exact refusal text (spec §3 permission order and messages).
- Produces: `tracker.target(person, ref) -> dict` → the flat's current Forms record (`{"uid", "legacy": bool, "assigned_by", "field_exec"}`); raises `LookupError` (404) when the flat has no Forms record and `PermissionError` (403) when `access.sees` is false.
- Produces: `tracker.actor(person) -> tuple[str, str]` (email, name per Global Constraints); `tracker.stamp() -> str` (`timestamp_ist`); `tracker.log(uid, action, category, details) -> Callable` (wraps `writes.props_log` with `dashboard='Supply CRM'`, adds `source` and `timestamp_ist`).
- Produces: `tracker.legacy_upsert(uid, field, value) -> Callable` (the spec §3 upsert, `updated_at = NOW()`), and `tracker.legacy_value(cur, uid, field) -> str | None` (read inside the same transaction; an error propagates).
- Produces: LEGACY rows in `units.fetch()` as kind "F" records with `ref` `LEGACY-*` and `legacy: True`, built from `LEGACY_SHEET_URL` (JSON array, spec §7) with `legacy_edits` applied (FIELD_TO_KEY). No sheet URL → none (no `_legacy.json` fallback). A sheet fetch error fails the load loudly.

- [ ] Tests: role/may for every row of the spec §3 table (incl. Rahool scores, viewer, offer admin-only, commenter limits); `target` 403 for a flat outside `access.sees` (Review Focus 1); LEGACY record built from a fake sheet + one `legacy_edits` row.
- [ ] RED → implement → GREEN (`test_tracker`, `test_units`).
- [ ] Hand over for review.

### Task 3: Notes

**Files:** Create `backend/api/notes.py`; Modify `backend/app.py`, `frontend/src/components/units/UnitDropdown.jsx`, `frontend/src/pages/UnitPage.jsx`; Test `backend/tests/test_notes.py`.

**Interfaces:** `GET /api/notes/<ref>`, `POST /api/notes/<ref> {note, attachment?}`, `PATCH /api/notes/<id> {note}`, `POST /api/notes/upload-ticket`. Rules exactly spec §1 (who, attachment prefix check, `note_date` IST, `poc_comments_at` rule incl. LEGACY `legacy_edits`, edit-own-only, no poc touch on edit), with Global Constraints' differences. Insert note + `poc_comments_at` + log in ONE transaction (fixes the Tracker's duplicate-note risk). Records a change for the flat.

- [ ] Tests: commenter adds → note + `poc_comments_at` + log in one go; manager whose name ≠ `assigned_by` → no `poc_comments_at`; edit by another email → 403; LEGACY note by commenter → `legacy_edits poc_comments`; bad attachment URL → 400.
- [ ] RED → implement → GREEN. UI: the thread in the dropdown and unit page (newest last, "(edited)", attachments as links/thumbnails via the Cloudinary `/upload/f_auto,q_auto,c_limit,w_600/` URL), add box for commenter+.
- [ ] Hand over for review.

### Task 4: Follow-up dates (single and bulk)

**Files:** Create `backend/api/followups.py`; Modify `backend/app.py`, the dropdown / unit page, `frontend/src/pages/Units.jsx` (bulk, admin); Test `backend/tests/test_followups.py`.

**Interfaces:** `PUT /api/followups/<ref> {date}` (date `YYYY-MM-DD` or "" to clear — fix: validated), `POST /api/followups/bulk {refs[], date}` (admin, ≤ 50). Entries `{date, set_by, set_at}` in that order, `set_at` JS-style ISO (spec §0). 8-second replace only for the same `set_by` (ruling 5). LEGACY: read `legacy_edits` inside the transaction; a read error refuses the write (fix). Logs per spec §2 incl. clears (fix). Bulk logs `source:"supply_crm_bulk"`.

- [ ] Tests: two people within 8 s → two entries (Review Focus 3); same person within 8 s → replaced; clear logged; LEGACY read failure → refused, history intact (Review Focus 4); bulk > 50 → 400; bulk skips flats outside scope.
- [ ] RED → implement → GREEN. UI: date input (commenter+), history tooltip, a 8-second "saving…" delay in the browser like the Tracker; bulk button on Units for admins when a filter is on.
- [ ] Hand over for review.

### Task 5: Field edits

**Files:** Create `backend/api/tracker_fields.py`; Modify `backend/app.py`, dropdown / unit page; Test `backend/tests/test_tracker_fields.py`.

**Interfaces:** `PUT /api/tracker/<ref>/<field> {value}` for `assigned_by` (POC), `is_high_priority`, `pricing_comments` (+ `pricing_comments_at = NOW()`), `offer_price`, `supply_dash_brokerage`, `property_score`, `price_score`. Exact SQL / logs per spec §3 (offer, brokerage and scores get a log too — fix: `field_changed`, category `edit`, `{field, old, new, source, timestamp_ist}`). The unused `*_comments` fields are not ported. `GET /api/tracker/poc-options` (admin + manager; spec §3a). LEGACY via `legacy_upsert`.

- [ ] Tests: each field's SQL value (`value || ""`; star `value is True or value == "true"`); permission matrix via `tracker.may`; POC change logs `poc_changed`; LEGACY star stores `'true'` / `''`.
- [ ] RED → implement → GREEN. UI: POC select (admin+manager), star (admin), pricing comments (800 ms debounce), offer (admin), brokerage, scores (Rahool) with Deal Multiplier.
- [ ] Hand over for review.

### Task 6: Status override and the CP mirror

**Files:** Create `backend/api/status.py`, `backend/services/cp_mirror.py`; Modify `backend/app.py`, dropdown / unit page; Test `backend/tests/test_status.py`, `backend/tests/test_cp_mirror.py`.

**Interfaces:**
- `PUT /api/status/<ref> {value}`: value must be one of the spec §5a MANUAL_STATUSES (fix: validated). Guard (inside the transaction, `guard_cols=("status_override", "is_token_refunded")`): locked → the Tracker's exact 403 text; a guard error refuses (fix: fail closed). SQL exactly `status_override = value, status_override_at = NOW(), is_token_refunded = (value == "Cancelled Post Token")`. Log `status_changed` (spec §5a). LEGACY: `legacy_upsert(uid, "status_override", value)` with the LEGACY lock check.
- `cp_mirror.sync(uid) -> str` after the commit (ruling 2): reads `cp_inventory_status` `WHERE uid AND valid_cp_id`; finds the CP submission by `forms_uid`; when its status differs and it isn't `Visit Cancelled`, `writes.update("cp", "submissions", {"id": …}, {"status": cp_status or "", "status_reason": supply_status or ""}, logs=[cp_event(…, "status_change", old, new, …)])`. Returns "updated" / "same" / "kept_cancelled" / "no_cp". Any error → `logging.exception`, never raised to the user.
- UI: the status select (commenter+), with the Tracker's confirm when the shown status is "Visit Cancelled"; 🔒 when CPT.

- [ ] Tests: lock refuses; lock lookup error refuses and nothing written (Review Focus 2); CPT never selectable; mirror updates with an event; mirror keeps Visit Cancelled; mirror `no_cp`; mirror failure doesn't fail the request.
- [ ] RED → implement → GREEN.
- [ ] Hand over for review.

### Task 7: Team page

**Files:** Create `backend/api/team.py`, `frontend/src/pages/Team.jsx`; Modify `backend/app.py`, `backend/services/access.py` (page "team": admins), `App.jsx`, `Layout.jsx`; Test `backend/tests/test_team.py`.

**Interfaces:** `GET /api/team`, `PATCH /api/team {managerEmail, employee, action}` — spec §4 exactly (managers = `dashboard_users.role='manager'`, candidates query, case-insensitive add/remove, JSON string param), plus a log (fix: `team_changed`, category `admin`, `{manager, employee, action, source, timestamp_ist}`, uid = manager email).

- [ ] Tests: add / remove / duplicate add / non-manager 400 / log written.
- [ ] RED → implement → GREEN. UI: one card per manager with names and add/remove.
- [ ] Hand over for review.

### Task 8: Mails and Seller App boxes

**Files:** Create `backend/services/gmail_thread.py`, `backend/services/tmd_supply.py`, `backend/api/boxes.py`; Modify `backend/app.py`, `UnitPage.jsx`; Test `backend/tests/test_boxes.py`.

**Interfaces:**
- `GET /api/boxes/<ref>/mails`: spec §6a exactly (mailbox order, service-account JWT with `kid`, `gmail.readonly`, thread fetch, body cleanup, 8000-char cut, sorted timeline). Only when the flat is visible (`access.sees`).
- `GET /api/boxes/<ref>/seller-app`, `GET …/seller-app/kyc/<n>` (D11: link only, `viewer` = the person's email, never cached or logged by us beyond the Tracker's logs), `POST …/seller-app/upload` / `…/receipt` / `…/failed` — spec §6c exactly (UPLOAD_SLOTS, PAPER_LABELS, the three logs, ticket + receipt HMAC with `TMD_SUPPLY_KEY`, key order). Viewers may not upload (fix). The key never reaches the browser.
- Use `requests` (already installed) or `urllib`; no new dependency for JWT signing if `PyJWT` + `cryptography` are installed (check `requirements.txt`).

- [ ] Tests (no network: patch the HTTP call): ticket bytes equal a Tracker-made ticket for the same input; receipt verify accepts a good one and refuses wrong `by` / old `at`; upload by a viewer → 403; mails box for an invisible flat → 403.
- [ ] RED → implement → GREEN. UI: two boxes on the unit page (non-LEGACY only).
- [ ] Hand over for review.

### Task 9: WhatsApp follow-up reminders job

**Files:** Create `backend/services/reminders.py`; Modify `backend/jobs.py` (add `reminders_morning`, `reminders_evening`), `backend/render.yaml` (a cron at `30 4 * * *` and `30 12 * * *` UTC running the two jobs, switches off); Test `backend/tests/test_reminders.py`.

**Interfaces:** `reminders.run(kind: "morning" | "evening", now: datetime | None = None, dry: bool = False) -> dict` — spec §10 selection (incl. LEGACY from `legacy_edits`), grouping, templates, Interakt body, the log row first, `wa_interakt_id` row, the details update — with ruling 4 (full name only, active users) and **once per (kind, IST date)** (fix: a second run sends nothing; keyed on the `whatsapp_followup_reminder` log rows of that day). Sends only through `senders.route("whatsapp", phone, uid)`.

- [ ] Tests: selection on seeded rows (pending vs cleared by comment); first-name-only POC → skipped_no_phone; inactive user → skipped; second run same day → nothing sent (Review Focus 5); `senders` off → dry.
- [ ] RED → implement → GREEN. Report the expected count drop vs the Tracker (first-name-only POCs) from a read-only prod preview: counts only.
- [ ] Hand over for review.

### Task 10: Lists and parity check

**Files:** Modify `backend/api/units.py` + `frontend/src/components/units/unitFilters.js` (filters: starred, follow-up pending, priority requests), `backend/services/units.py` (carry `is_high_priority`, `direct_demand_priority`, offer, brokerage, scores, pricing comments onto the record); Create `backend/parity_tracker.py`; Test `backend/tests/test_units.py`.

**Interfaces:**
- Unit filters `starred`, `pending_followup`, `priority_request` through the existing FilterModal config; the header bell count of visible priority requests (Home attention item).
- `python -m backend.parity_tracker` (read-only, prod): for every live Forms uid, compare our status / POC / latest follow-up / pending flag with the Tracker's rules (spec §5d `getStatus`, §1e), printing counts and up to 20 differing uids.

- [ ] Tests: the three filters on hand-made flats.
- [ ] RED → implement → GREEN; run the parity check, report counts only.
- [ ] Hand over for review.

### Task 11: Cutover patches

**Files:** Create `docs/patches/tracker-cutover.patch` + `docs/patches/README-tracker.md`, `docs/patches/cp-book-visit-block.patch` + `docs/patches/README-cp.md`, `docs/phase1-cutover.md`.

**Interfaces:**
- Tracker patch: env `EDITS_MOVED=1` makes `PATCH /api/update`, `POST /api/bulk-followup`, `POST|PATCH /api/notes`, `PATCH /api/admin/team`, `POST /api/seller-app` return 403 `"This moved to Supply CRM"`; removes both crons from `vercel.json`. Token approval, login, users, requests, lists, Deal Terms, Mails, notes GET stay.
- CP patch: partner book-visit refuses a submission with a `forms_uid` whose status is past `Visit Requested` (D8).
- `docs/phase1-cutover.md`: the swap-day order (env on Render, migration 004 check, our switches, the Tracker patch deploy between 10:00 and 18:00 IST, reminders switch, checks next day), and the rollback.

- [ ] Each patch applies cleanly with `git apply --check` against the local checkouts (report if stale).
- [ ] Hand over for review.

**Phase 1 is done when:** every Tracker edit except token approval works in Supply CRM on the throwaway DB, the parity check shows the same status and follow-up for every live uid, and the cutover doc and patches are ready.
