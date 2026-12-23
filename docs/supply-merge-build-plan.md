# Supply merge: build plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build what Supply CRM needs to take over the Tracker, Direct Inventory (staff side), CP Inventory Portal (staff side) and Supply Forms, without changing any database's shape or anything in Transaction Management (TMD).

**Architecture:** Phase 0 adds the shared parts every port needs: one person read from the four user tables, page access and scope on every API, a jobs runner with per-job switches, per-channel send switches, one write helper that writes exactly like the old apps and logs in the same transaction, and a combined Logs page. Phases 1–4 then port one app each on top of those parts. Phase 0 is broken into tasks here. Each later phase is a milestone list and gets its own detailed plan when it starts, because its exact interfaces depend on Phase 0's.

**Tech Stack:** Flask + psycopg2 pools (`backend/db.py`), `backend/cached.py`, React 18 + Vite, Render (web + cron), a local throwaway Postgres for write tests.

**Spec:** `docs/supply-merge-our-plan.md`. Background on every app: `docs/supply-merge-inventory.md`. TMD's reply: `docs/supply-merge-tmd-reply-sahaj.md`.

## Global Constraints

- **No change in TMD**, ever. We adapt to TMD as it is. TMD's database is read only.
- **Databases keep their shape.** Never rename or drop a shared column. Our own tables are named `supplycrm_*`. Migrations go in `backend/migrations/NNN_*.sql`, and the user runs them.
- **Never commit or push.** Every task ends with "hand over for review"; Sahaj commits.
- **Never write test data on a production database.** Every write test runs on the throwaway Postgres (Task 1). One wrong `is_dead` / `is_token_refunded` cancels a real TMD deal for good.
- **Never select bank, KYC or loan columns**, except where D11 allows it.
- **On screen, the person on a flat is "POC"**, never "Owner".
- **CSS:** only our `styles.css` classes. Wrap table text that can overflow in `SlideText`.
- **Background threads:** start them in `backend/gunicorn.conf.py` `post_worker_init`, never in `create_app`.
- **Tests:** plain-assert modules, run as `.venv/bin/python -m backend.tests.test_<name>`, ending in `print("ok")`.
- **Time zones per column:** `activity_logs.created_at` comes from the column default (naive IST). `status_override_at`, `poc_comments_at` and `legacy_edits.updated_at` = `NOW()` (naive UTC). Direct and CP tables keep their own defaults.

## Review Focus

1. **A non-admin opens an API by URL.** Expect 403 for pages they don't have, and on pages they do have, only the flats in their scope. Tests: Task 4.
2. **A person in two tables** (for example a Direct RM who is also a Forms POC). Expect the union of their scopes, never only the first table found. Test: Task 2.
3. **A guard fails halfway through a write.** Expect no column changed and no log row. Test: Task 7.
4. **A write on one worker, the next read on the other.** Expect the second worker to show the change on its next request. Test: Task 8.
5. **A deactivated person still holding a valid token.** Expect 401 on their next request, not after 7 days. Test: Task 3.

---

## Phase 0: Foundations

### Task 1: Throwaway database

**Files:**
- Create: `backend/scripts/throwaway_db.sh`
- Create: `backend/tests/throwaway.py`

**Interfaces:**
- Produces: `throwaway.use() -> None`. It points `db.get_conn`, `get_props_conn`, `get_props_write_conn` and `get_cp_conn` at local databases `scrm_direct`, `scrm_props` and `scrm_cp` on port 5433, and refuses to run if any URL's host isn't `localhost`.
- Produces: `throwaway.reset() -> None`. It truncates every table in the three local databases.

- [ ] **Step 1:** Write `throwaway_db.sh`. It runs `initdb` into `$TMPDIR/scrm-pg` if missing, starts Postgres on 5433, then for each of `DATABASE_URL`, `PROPERTIES_DB_URL` and `CP_DB_URL` pipes `pg_dump --schema-only --no-owner` into the matching local database. Reading schemas from prod is read-only. Never dump data.
- [ ] **Step 2:** Run `bash backend/scripts/throwaway_db.sh`. Expected: three databases exist, and `psql -p 5433 scrm_props -c '\d properties'` lists the columns, including `cp_inventory_status`'s trigger.
- [ ] **Step 3:** Write `throwaway.py` with `use()` and `reset()`. Add the self-check `test_throwaway_guard`: with `PROPERTIES_DB_URL` pointing anywhere but localhost, `use()` raises.
- [ ] **Step 4:** Run `.venv/bin/python -m backend.tests.throwaway`. Expected: `ok`.
- [ ] **Step 5:** Hand over for review.

### Task 2: One person from four tables

**Files:**
- Create: `backend/services/people.py`
- Test: `backend/tests/test_people.py` (throwaway DB)

**Interfaces:**
- Produces: `people.who(email: str) -> dict | None`. It returns `None` when no table has an active row for that email.
  ```
  {"email", "name",
   "direct": {"id", "role", "cities"} | None,          # Direct users, is_active
   "tracker": {"role"} | None,                          # Properties dashboard_users
   "forms": {"id", "name", "is_admin", "is_manager", "is_top_manager", "managed_team"} | None,  # Properties users, is_active
   "cp": {"kind": "rm" | "admin", "id", "role"} | None} # CP rms by email / channel_partners role='admin' by email
  ```
- Produces: `people.is_admin(p: dict) -> bool`. True when the person is a Direct admin, a Tracker admin or a Forms super/admin.

- [ ] **Step 1: Write the failing test**

```python
def test_union():
    throwaway.use(); throwaway.reset()
    seed_direct_user("a@openhouse.in", role="rm", cities=["Noida"])
    seed_forms_user("a@openhouse.in", name="Asha K", managed_team=[])
    p = people.who("A@openhouse.in")
    assert p["direct"]["role"] == "rm" and p["forms"]["name"] == "Asha K" and p["cp"] is None

def test_inactive_everywhere():
    seed_direct_user("b@openhouse.in", role="rm", active=False)
    assert people.who("b@openhouse.in") is None

def test_cp_admin_without_email_not_found():
    seed_cp_admin(phone="9000000001", email=None)
    assert people.who("c@openhouse.in") is None
```

- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_people`. Expected: it fails because `people` doesn't exist.
- [ ] **Step 3:** Implement `who` with one query per database: Direct, Properties (both tables) and CP. Match emails case-insensitively.
- [ ] **Step 4:** Run the test. Expected: `ok`.
- [ ] **Step 5:** Hand over for review.

### Task 3: Token = email; person read on every request

**Files:**
- Modify: `backend/api/auth.py`, in `_issue_jwt`, `require_auth`, `google_login`, `dev_login` and `me`
- Test: `backend/tests/test_auth.py` (throwaway DB, Flask test client)

**Interfaces:**
- Consumes: `people.who`, `people.is_admin`
- Produces: `g.user = {"email", "name", "role": "admin" | "member", "person": <people.who result>}`. Existing code that reads `g.user["role"] == "admin"` keeps working.
- Produces: `require_auth(*allowed_roles)` with the same signature. `"admin"` now means `people.is_admin`.

- [ ] **Step 1: Write the failing tests**

```python
def test_token_has_no_role():
    tok = auth._issue_jwt({"email": "a@openhouse.in", "name": "A"})
    assert set(jwt.decode(tok, config.JWT_SECRET, algorithms=["HS256"])) == {"sub", "email", "name", "exp"}

def test_deactivated_is_401_at_once():
    seed_direct_user("a@openhouse.in", role="admin"); tok = auth._issue_jwt({"email": "a@openhouse.in", "name": "A"})
    deactivate("a@openhouse.in")
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401
```

- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_auth`. Expected: FAIL.
- [ ] **Step 3:** Implement the token and per-request changes. Login still lets **only admins** in at this step; Task 5 opens it. `/me` returns `g.user` read from the database. The login log row stays in Direct `activity_log`, with `actor_user_id` set to the Direct id or `NULL`. Check on the throwaway schema that the column allows NULL. If it doesn't, log only people who have a Direct id.
- [ ] **Step 4:** Run the test. Then run every existing test module. Expected: all print `ok`.
- [ ] **Step 5:** Hand over for review.

### Task 4: Page access and scope on every API

**Files:**
- Create: `backend/services/access.py`
- Modify: every `backend/api/*.py` handler that uses `require_auth` (26 handlers)
- Modify: `frontend/src/App.jsx` and the nav in `frontend/src/components/Layout.jsx`
- Test: `backend/tests/test_access.py`

**Interfaces:**
- Produces: `access.PAGES: dict[str, set[str]]`, mapping a page key to who may open it. The default is below; Sahaj may change it.
  - `"home" | "units" | "pipeline" | "visits" | "price_checks"`: everyone signed in.
  - `"performance"`: managers and admins.
  - `"analytics" | "approvals" | "payouts" | "partners" | "match_review"`: admins.
- Produces: `access.can(person: dict, page: str) -> bool`.
- Produces: `access.sees(person: dict, flat: dict) -> bool`. True for an admin, or when any of these matches:
  - a Direct record has the person's Direct id in `assigned_rm_ids`, or the person is a Direct manager for that city (Noida also covers Greater Noida);
  - the CP record is in the person's CP team or is their listing RM;
  - the Forms record's `assigned_by` **equals** (not contains) the person's Forms name or a name in their `managed_team`.
- Produces: `require_page(page: str)`, a decorator in `api/auth.py` that returns 403 unless `access.can`.
- Produces: `/api/auth/me` adds `"pages": [...]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_rm_sees_only_own():
    p = person(direct={"id": 7, "role": "rm", "cities": []})
    assert access.sees(p, flat(direct={"assigned_rm_ids": [7]}))
    assert not access.sees(p, flat(direct={"assigned_rm_ids": [8]}))

def test_exact_name_not_substring():
    p = person(forms={"name": "Ravi", "managed_team": []})
    assert not access.sees(p, flat(forms={"assigned_by": "Ravi Kumar"}))

def test_union_of_roles():
    p = person(direct={"id": 7, "role": "rm"}, forms={"name": "Asha K", "managed_team": []})
    assert access.sees(p, flat(forms={"assigned_by": "Asha K"}))

def test_payouts_forbidden_for_rm():
    assert client.get("/api/payouts", headers=bearer_for(rm)).status_code == 403
```

- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_access`. Expected: FAIL.
- [ ] **Step 3:** Implement `access.py`. Replace every `require_auth("admin")` with `require_page(<page>)`. Filter the flats list with `access.sees` **before** any counting, so home counts, stage boxes and pagers match what the person can open. In the frontend, `RequireAuth` reads `user.pages` and the nav hides missing pages.
- [ ] **Step 4:** Run the tests. Then open each page as a seeded RM against the throwaway DB: counts must equal the number of rows they can open.
- [ ] **Step 5:** Hand over for review.

### Task 5: Open sign-in

**Files:**
- Modify: `backend/api/auth.py`, in `google_login`
- Test: `backend/tests/test_auth.py` (add to it)

**Interfaces:**
- Consumes: `people.who`

- [ ] **Step 1:** Write `test_poc_can_sign_in`: a Forms-only active user signs in, and `/me` returns `"pages"` without `"payouts"`. Write `test_unknown_refused`: 403. Write `test_cp_phone_only_refused`: 403, with the message "Ask an admin to add your email to the CP portal".
- [ ] **Step 2:** Run it. Expected: FAIL (only admins get in).
- [ ] **Step 3:** Let anyone in for whom `people.who` returns a person. Unknown emails are refused, as today. Direct's auto-create of inactive `rm` rows is not copied.
- [ ] **Step 4:** Run all tests. Expected: `ok`.
- [ ] **Step 5:** Hand over for review. **Do not deploy Task 5 before Task 4 is live.**

### Task 6: Jobs runner and send switches

**Files:**
- Create: `backend/jobs.py`
- Create: `backend/senders.py`
- Modify: `backend/render.yaml`, replacing the `supply-crm-price-checks` cron with `supply-crm-jobs` (every 10 minutes, `python -m backend.jobs`)
- Test: `backend/tests/test_jobs.py`

**Interfaces:**
- Produces: `jobs.JOBS: dict[str, Callable[[], dict]]`. Starts with `{"price_checks": price_checks.save_new}` (today run by `price_checks.main` with `--save`); each phase adds its jobs.
- Produces: `jobs.enabled(name) -> bool`. True only when env `JOB_<NAME>` is `"1"`.
- Produces: `python -m backend.jobs [name]`. It runs every enabled job, or the named one, logs each result, and keeps going after one fails.
- Produces: `senders.allowed(channel: str) -> bool`, for channels `"whatsapp" | "gmail" | "calendar" | "bonvoice"`. Env `SEND_<CHANNEL>=1`; off by default.
- Produces: `senders.route(channel, to, uid) -> str | None`. Returns `None` when the channel is off. For the test UIDs `OHGC1001` and `OHGD1818` it returns `TEST_<CHANNEL>_TO` on **every** channel.

- [ ] **Step 1:** Write tests: with no env set, a job doesn't run and `route` returns `None`; with `SEND_WHATSAPP=1`, test UID `OHGC1001` routes to `TEST_WHATSAPP_TO`, never to the real number.
- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_jobs`. Expected: FAIL.
- [ ] **Step 3:** Implement. Call `save_new` exactly as `price_checks.main` does with `--save`, keeping its `PRICE_CHECKS_FROM` refusal, and set `JOB_PRICE_CHECKS=1` in render.yaml so it keeps running.
- [ ] **Step 4:** Run the test. Then run `python -m backend.jobs price_checks` locally with `PROPERTIES_DB_URL` on the throwaway DB. Expected: it saves there, and prints the same counts `python -m backend.services.price_checks` previews.
- [ ] **Step 5:** Hand over for review. **Before deploying, Sahaj checks which blueprint Render applies** (ours is `backend/render.yaml`).

### Task 7: Write helper

**Files:**
- Create: `backend/writes.py`
- Test: `backend/tests/test_writes.py` (throwaway DB)

**Interfaces:**
- Produces: `writes.update(db: "props" | "direct" | "cp", table: str, key: dict, changes: dict, *, guard: Callable[[dict], str | None] | None, logs: list[Log]) -> dict`.
  - In one transaction: `SELECT … FOR UPDATE` the row, then `guard(row)`, which returns an error text to refuse with. Then `UPDATE` **only** the keys of `changes`, then insert each log, then commit.
  - Raises `writes.Refused(text)` from the guard, or `LookupError` when there's no row.
  - Returns the updated row.
- Produces: `Log` constructors, each writing its app's own table with its exact columns:
  - `writes.props_log(uid, action, category, actor_email, actor_name, details, dashboard="Supply CRM")`. Leaves `created_at` to the default.
  - `writes.direct_log(entity_id, action, actor_user_id, actor_email, metadata)`.
  - `writes.cp_event(submission_id, kind, actor_cp_id | actor_rm_id, from_status, to_status, note)`.
- Produces: `writes.changes_shape(old: dict, new: dict) -> dict`. Returns `{field: {"old", "new"}}` for changed fields only (TMD reads this shape).

- [ ] **Step 1: Write the failing tests**

```python
def test_only_changed_columns():
    seed_property("U1", city="Noida", cp_name="X")
    writes.update("props", "properties", {"uid": "U1"}, {"cp_name": "Y"}, guard=None, logs=[])
    assert row("U1")["city"] == "Noida" and row("U1")["cp_name"] == "Y"

def test_guard_refuses_and_nothing_written():
    seed_property("U1", token_request_email_sent=False)
    try:
        writes.update("props", "properties", {"uid": "U1"}, {"token_approval": "approved"},
                      guard=lambda r: None if r["token_request_email_sent"] else "Token mail not sent",
                      logs=[writes.props_log("U1", "token_approved", "token_approval", "a@x", "A", {})])
        assert False
    except writes.Refused:
        pass
    assert row("U1")["token_approval"] is None and count_logs("U1") == 0

def test_log_created_at_is_ist_default():
    ...  # the inserted activity_logs row's created_at is within a minute of now() AT TIME ZONE 'Asia/Kolkata'
```

- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_writes`. Expected: FAIL.
- [ ] **Step 3:** Implement. Column names go through `psycopg2.sql.Identifier`, never string formatting.
- [ ] **Step 4:** Run the test. Expected: `ok`.
- [ ] **Step 5:** Hand over for review.

### Task 8: Fresh flats after a write, on every worker

**Files:**
- Create: `backend/migrations/004_supplycrm_changes.sql` (Direct app DB)
- Modify: `backend/writes.py` (record a change), `backend/services/units.py` (add `fetch_one`), `backend/api/units.py` (`_current`)
- Test: `backend/tests/test_units.py` (add to it)

**Interfaces:**
- Produces: table `supplycrm_changes(id BIGSERIAL PRIMARY KEY, ref TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT now())`. `writes.update` inserts the record's ref **after** its commit.
- Produces: `units.fetch_one(ref: str) -> dict`, the raw records for one flat. It's built from the same SQL as `fetch` with a `WHERE` on the ref.
- Produces: in `api/units.py`, each worker keeps `last_change_id`. On every read, if `max(id)` is higher, it re-reads only those refs with `fetch_one`, patches them into `raw`, and re-runs `assemble`. This replaces the `decisions.version()` check, and match answers also insert a change.

- [ ] **Step 1:** Write `test_patch_one`: given `raw` with flat R1 at stage Visit and a patched R1 at stage Token, `assemble(patch(raw, R1))` shows Token, and every other flat is unchanged.
- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_units`. Expected: FAIL.
- [ ] **Step 3:** Implement. Sahaj runs migration 004.
- [ ] **Step 4:** Run the test. Then run two local gunicorn workers on the throwaway DB, write through worker A, and read through worker B. Expected: B shows the change on its next request.
- [ ] **Step 5:** Hand over for review.

### Task 9: Combined Logs page and pool sizes

**Files:**
- Create: `backend/services/logs.py`, `backend/api/logs.py`, `frontend/src/pages/Logs.jsx`
- Modify: `backend/app.py` (register the blueprint), `backend/db.py` (pool sizes), `frontend/src/App.jsx`
- Test: `backend/tests/test_logs.py`

**Interfaces:**
- Produces: `logs.page(before: datetime | None, limit: int, filters: dict) -> list[dict]`. It reads `limit` rows from each of Direct `activity_log`, CP `activity_log` + `submission_events`, and Properties `activity_logs` (times converted to IST), merges them, sorts newest first, and returns the first `limit`.
  - Row shape: `{"at", "app", "action", "actor", "ref", "details"}`.
  - Filters: `action`, `actor`, `app`, `dashboard`.
- Produces: `GET /api/logs?before=&limit=50&…`, page key `"logs"`, admins only.
- Pool sizes in `db.py`: `maxconn = 4 + 3 + 2` per process for each pool (request threads + keep-warm + refreshes). Keep the overflow connection.

- [ ] **Step 1:** Write `test_merge_order`: three lists with interleaved times merge into one newest-first list. A naive-UTC CP time and a naive-IST Properties time for the same moment come out equal.
- [ ] **Step 2:** Run `.venv/bin/python -m backend.tests.test_logs`. Expected: FAIL.
- [ ] **Step 3:** Implement. The page uses the shared table classes, `SlideText` for details, and "Load older" paging.
- [ ] **Step 4:** Run the test. Then open `/logs` locally on prod read-only and check that the newest rows of each app appear.
- [ ] **Step 5:** Hand over for review.

**Phase 0 is done when:** a Forms-only POC can sign in, sees only their flats on Home, Units, Pipeline, Visits and Price checks, gets 403 on Payouts, and the Logs page shows all three apps.

---

## Phases 1–5: milestones

Each phase gets its own detailed plan (same format) when it starts. Its tasks use the Phase 0 interfaces: `people`, `access`, `writes`, `jobs`, `senders`, `supplycrm_changes`. Spec sections are in `docs/supply-merge-our-plan.md`.

### Phase 1: Supply Closure Tracker
**Needs first:** Phase 0 live; decisions D2 (token approval), D8 (CP status writer), D11 (KYC link).
1. **Parity harness:** `python -m backend.parity tracker` compares our stage, POC and follow-up per flat with the Tracker's `getStatus` on live data (read only).
2. **Team page** (`managed_team`), compared row by row, using both manager flags.
3. **Table actions:** notes (Cloudinary, edit own note), follow-ups (8-second window, bulk), POC change, priority star, pricing comments, offer price, brokerage, scores. Each is one `writes.update` with the Tracker's exact log action and the time zone for that column.
4. **Boxes:** Mails timeline (service account), Deal Terms, Seller App with uploads. Our server signs tickets exactly like the Tracker's `_tmd.js`, reuses the Tracker's TMD key, and runs `access.sees` before every TMD call.
5. **`LEGACY-*` rows** from the Sheet plus `legacy_edits`, loaded into units.
6. **Lists:** priority requests, access requests, `dashboard_users` admin, force logout, bug reports, CSV.
7. **Status override**, failing closed. The Cancelled Post Token lock is a `guard`. CP status writes need a CP write pool (D8). Both Tracker mirror paths are switched off the same day.
8. **Token approval** (D2), using the design in CLAUDE.md with the section 1 fixes.
9. **Reminders job** (`JOB_TRACKER_REMINDERS`) through `senders`. Swap between 10:00 and 18:00 IST, unset the Tracker's `CRON_SECRET`, and list the expected count drops beforehand.
10. **Block the Tracker's server writes; check with TMD** (Seller App box). Remove `SUPPLY_CRM_KEY` and the ticket path from price checks.

### Phase 2: Direct Inventory, staff side
**Needs first:** every outside writer of `inventory` found (CP's `/collated-data` first); D5, D12.
1. **Addresses re-pointed** (oh-pricing, Bonvoice, calling-console), each with its exact contract. Direct's web service stays up meanwhile.
2. **Leads pages** (Leads, Follow-ups, Qualified, Rejected), with Direct's scope and `oh_id_counter` for new leads.
3. **Visit Scheduled page** through Forms' external API.
4. **Users page, AI Calls page, Reports, society-fix tool, CP match scan.**
5. **Jobs, one per swap:** assign-missing (watch leads with no RM), supply-sync together with the Bonvoice pull, ai-call-push, meeting-calls, backfill-locality.
6. **Telephony:** call log, click-to-call, incoming alerts, webhook. Widen Bonvoice's "ours" phone list.
7. **Block Direct's server writes and its job buttons.**

### Phase 3: CP Inventory Portal, staff side
**Needs first:** D3, D8, D13. A CP write pool. CP staff emails filled in.
1. **Board and actions:** status, bulk status, counter-offer, edit, archive, notes, media, change CP, reassign. Fix the scope and viewer gaps. Write to `submission_events` only what a CP may read.
2. **Visit booking through Forms:** schedule, reschedule, cancel, bulk.
3. **Staff Users page** (`rms`, admin `channel_partners`).
4. **The three status syncs as one job;** switch CP's cron off.
5. **"Add on behalf" through CP's relay.**
6. **Block CP's staff routes server-side.** The partners' app stays.

### Phase 4: Supply Forms
**Needs first:** D4 (Forms' Google client), D9, D11. Phone screens designed. Our Google login follows TMD's token rules: scope check, never revoke, same client.
1. **Google login with refresh tokens;** check `tokeninfo`, then one real TMD mail as that user.
2. **Forms 1, 2, 3, 5, 9**, one at a time, from Forms `main` at `abb9a32` or later. Form 3's TMD ingest WHERE clause is run on the throwaway rows. Fix the `key_handover_date` overwrite.
3. **External visit API** at the same paths and key. 'CP Listing' is stored as CP.
4. **Admin panel:** edit (with its cancel path), replicate (reset `cancel_reason`), add society, user admin. Pre-token cancel links to TMD's own deal page.
5. **Each Forms page closes (403) the day ours opens.** Forms' service stays up until Direct and CP call our external API.

### Phase 5: Roles and portal access (after Phases 1–4; released last)
**Why:** today a person's rights come from whichever old table they are in, and only Direct admins are Supply CRM admins (`people.is_admin`, user, Dec 23); Tracker, Forms and CP admins sign in as members. Once every portal lives here, each person needs one set of roles saying which portals (modules) they can open and what they may do in each (user, Dec 23).
**Needs first:** Phases 1–4 live; D1 (master user table).
1. **Role model:** a role per module, not one global admin. Modules = the old portals plus ours: Direct (leads, telephony), CP (submissions, partners), Tracker (closure, approvals), Forms (visit / token / AMA / handover forms), Supply CRM (home, units, analytics, payouts, logs, match review). Levels per module: none / view / member (own scope) / manager (team or cities) / admin. Example: Tracker admin + Direct none.
2. **New role "view all":** sees every flat and page of a module, changes nothing (leadership, audit). Also a global "view all" across modules.
3. **Storage:** one `supplycrm_roles` table (person email × module × level, plus scope fields where a level needs them), in the Direct app DB like the other `supplycrm_*` tables. First fill = what each person has today in each old table (a one-off script, compared with the old apps before switching).
4. **Code:** `people.who` returns the roles; `access.PAGES` maps each page to a module + minimum level; every write checks the module's level (view-only can't write). `people.is_admin` (Direct admins only until then) goes away.
5. **Users page:** admins of each module grant and remove that module's roles; every change logged.
6. **Release:** one switch-over after Phases 1–4, with a list of every person's old vs new access for Sahaj to approve first.
