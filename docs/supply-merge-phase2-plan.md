# Phase 2: Direct Inventory, copied as it is — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supply CRM gets Direct Inventory's screens, APIs, jobs and inbound addresses, copied as they are, as separate pages under a new "Direct Inventory" section in the sidebar.

**Architecture:** Direct's backend is the same Flask skeleton as ours (ours was copied from it), so its `api/` and `services/` files are copied into a `backend/direct/` package almost byte for byte. Three shims make them run inside our app: `direct/config.py` and `direct/db.py` re-export ours plus Direct's own settings, and `direct/api/auth.py` turns our signed-in person into Direct's `g.user`. The blueprints move to `/api/direct/...`, because `/api/auth`, `/api/home` and `/api/visits` are already ours. On the frontend, Direct's `src/` is copied into `frontend/src/direct/`, its API client rewrites `/api/` to `/api/direct/`, so the screen files stay Direct's. They render inside our Layout, under their own sidebar section.

**Tech Stack:** Flask + psycopg2 pools (`backend/db.py`), React 18 + Vite + react-router 6, leaflet / maplibre-gl / motion (Direct's map and animation packages), Render web + cron.

**Spec:** `docs/supply-merge-our-plan.md` § Phase 2, `docs/supply-merge-build-plan.md` § Phase 2, the source itself (`../Direct_Inventory` at `5ac2347`), and the user's decisions below. Background: `docs/supply-merge-inventory.md` (Direct sections).

**User decisions (26 Dec 2026):**
- "copy direct inventory as it is / screens should be copied as it is / in the sidebar create a separate category for this".
- D5: **drop** the auto-dialer (Schedule Campaign, Previous Campaigns) and Live Calls.
- **No Tickets page** here: Tickets page, ticket bell, the Home ticket card and the lead panel's Tickets section are all left out.
- **Copy Direct's Home** (as a page in the new section), **not Direct's Logs** (our combined Logs page already reads Direct's `activity_log`).
- **Copy the jobs and the inbound addresses now, all switched off** until swap day.
- D12 (not asked; "as it is"): Direct's behaviour stays: supply-sync's stage and backfill-locality's locality win, exactly as today.

## Global Constraints

- **Copy, don't rewrite.** A copied file differs from Direct's only by the edits this plan lists for it. Any other change needs a reason in the task report.
- **Never change anything in `../Direct_Inventory`.** Never boot or import Direct's app from its own folder (its web service starts the dialer's daemon thread). Read its files only.
- **No change in TMD**, ever. Databases keep their shape; no migration is needed in this phase.
- **Never commit or push.** Each task ends with "hand over for review"; Sahaj commits.
- **Never write test data on a production database.** Write tests run on the throwaway Postgres (`bash backend/scripts/throwaway_db.sh`, `backend.tests.throwaway.use()`). The local `backend/.env` points at prod and its Bonvoice values place REAL calls; its `FORMS_APP_URL` books REAL visits: in tests every outside HTTP call is patched, and browser checks click nothing that writes.
- **Never select bank, KYC or loan columns** beyond what Direct's copied code already selects.
- **Tests:** plain-assert modules, `.venv/bin/python -m backend.tests.test_<name>`, ending in `print("ok")`.
- **Background threads** only in `backend/gunicorn.conf.py` `post_worker_init`, never in `create_app` (none is needed: the dialer is dropped).
- **Paths:** backend `/api/direct/<Direct's prefix without /api/>`; frontend `/direct/<Direct's path>`; Direct's `/` = `/direct`.
- **On our own screens** the person on a flat is "POC"; the copied Direct screens keep Direct's own words (they are Direct's screens).

## Review Focus

1. **Someone without a Direct `users` row** (a Forms POC, a CP RM) opens `/api/direct/inventory` by URL or `/direct/leads` in the browser: expect 403 and no Direct section in the sidebar. Test: Task 1.
2. **A Direct RM opens another RM's lead** by URL (`/api/direct/inventory/<oh_id>`): expect Direct's own scope answer (not found / forbidden), never the lead. Test: Task 2.
3. **The Bonvoice webhook with no secret configured** (Render on day one): expect it refused, not accepted. Direct accepts everything when the secret is empty. Test: Task 3.
4. **One Direct job crashes or is switched off:** expect the others still run in Direct's order, the switched-off one never runs, and the cron exits 1 when any failed. Test: Task 4.
5. **A copied screen links to another screen** (Home card, NEW badge, report row): expect it to land on `/direct/...`, never on one of our pages or a blank route. Test: Task 6.

---

## Rulings made during execution

Decided while building and reviewing (26 Dec). Each one changes or adds to the tasks below; the ledger
(`.superpowers/sdd/supply-merge-phase2-plan/progress.md`) has the reasoning.
- **Three routes obey the job switches** (`backend/switches.py`): Pipeline's supply-sync on open (`direct_supply_sync`), Assign New Leads and Reassign Leads (`direct_assign_missing`), Call Log's "Sync from Bonvoice" (`direct_supply_sync`). Off = a 200 with `switched_off: true` and the screen says so. **The web service needs `JOB_DIRECT_SUPPLY_SYNC` / `JOB_DIRECT_ASSIGN_MISSING` too**, not only the cron (render.yaml, cutover Days 1–2).
- **Dates like Direct under `/api/direct/*`**: Flask's RFC 822 form (our provider skips ISO there), else naive Properties times would shift 5h30 on Direct's screens.
- **Detail scope = Direct's**: an RM can open and edit another RM's lead by its link, as in Direct (Review Focus 2's expectation was wrong). Pinned in `test_direct_writes.test_scope_is_directs`.
- **Routes left out on purpose**: `POST /visits/forms-webhook` (no caller), and `GET /activity`, `/activity/export`, `/activity/filters` (Direct's Logs page was not ported; our admin-only, masked Logs page is the one view of the log). The `/activity/user-report*` routes stay (Reports). `test_direct_routes` lists them.
- **Bonvoice webhook fails closed**: no `BONVOICE_WEBHOOK_SECRET` = every callback refused (403, Direct's bad-token answer). Direct accepts everything when its secret is empty.
- **One client, one token**: Direct's screens use an instance of our client core, so a sign-in in another tab is picked up by both, and they share one "Saving…" counter and one cache. The Direct AuthContext no longer hands over a token.
- **Seven byte-identical copies re-export ours**: frontend `utils/format.js`, `components/icons.jsx`, `components/TruckLoader.jsx`, `utils/useModalExit.js`, `utils/toast.js`, `utils/festive.js`; backend `services/activity.py`. `check-direct-copy.mjs` fails if one of ours stops being Direct's file byte for byte (that would change Direct's screens).
- Also: Home's tickets slot is filled by Direct's own `home-quad` grid (and a CSS rule keeps it two columns down to 900px); the lead popup's empty Tickets quarter is one CSS rule in the Direct block; screens show "Switched off until swap day" on a `switched_off` answer (edit kind 4).

---

## File Structure

As built (26 Dec, after the final fix waves):

```
backend/direct/__init__.py          register(app): every copied blueprint
backend/direct/config.py            Direct-only settings (names + defaults from Direct's config.py); every other name is ours, read
                                    from backend.config when asked for (module __getattr__)
backend/direct/db.py                our get_conn / get_props_conn; get_cp_conn, get_meetings_conn = None when their URL is unset (as Direct's)
backend/direct/api/auth.py          ADAPTER: require_auth(*roles) → Direct's g.user (api/auth.bearer_email + people.direct_user); GET /api/direct/auth/me
backend/direct/api/*.py, inventory/ copies of Direct's api/ (blueprint line edited; the rulings below list every other edit)
backend/direct/services/*.py        copies of Direct's services/ (dialer.py left out); activity.py re-exports ours (byte-identical)
backend/direct/jobs.py              the 5 job mains from Direct's scripts/, as functions (backfill_locality on our pools)
backend/switches.py                 enabled(name): JOB_<NAME>=1 (jobs and the three switched-off routes)
backend/jobs.py                     + the 5 direct jobs and the `direct` group
backend/services/access.py          + direct_* pages and "direct:<role>" audiences
backend/app.py                      + direct.register(app); dates like Direct under /api/direct/
backend/render.yaml                 + cron supply-crm-direct-crons (created suspended); Direct's env + the two web switches on the web service
backend/tests/test_direct_*.py      adapter, routes, write smoke, inbound, Direct's own 4 test modules; jobs in test_jobs
frontend/src/api/client.js          ONE client core, createApi(): one token, cache, busy counter; `api` = ours
frontend/src/direct/api/client.js   SHELL: Direct's instance of it (/api/ → /api/direct/, Direct's TTL rules, no veil, quiet on switched_off)
frontend/src/direct/pages.js        SHELL: the page table (routes in App.jsx, sidebar + titles in Layout.jsx, the check script's screen list)
frontend/src/direct/contexts/AuthContext.jsx   ADAPTER: Direct's useAuth() on top of ours
frontend/src/direct/contexts/ThemeContext.jsx  re-exports ours
frontend/src/direct/DirectSection.jsx          provider + Direct's topbar buttons and bells (lazy-loaded)
frontend/src/direct/{pages,components,utils}/   copies (only what the kept screens import); 6 byte-identical ones re-export ours
frontend/scripts/check-direct-copy.mjs         every copy = Direct's file + the listed edits; re-exports point at a file still equal to Direct's
frontend/src/App.jsx, components/Layout.jsx, styles.css, package.json
docs/phase2-cutover.md, docs/patches/direct-cutover.patch, docs/patches/README-direct.md
```

---

### Task 1: The Direct package, its sign-in adapter and page access

**Files:**
- Create: `backend/direct/__init__.py`, `backend/direct/config.py`, `backend/direct/db.py`, `backend/direct/api/__init__.py`, `backend/direct/api/auth.py`
- Modify: `backend/app.py` (call `direct.register(app)` after our blueprints), `backend/services/access.py`
- Test: `backend/tests/test_direct_auth.py`

**Interfaces:**
- Produces: `backend.direct.register(app: Flask) -> None` (later tasks add their blueprints to its list); `backend.direct.api.auth.require_auth(*allowed_roles: str)` with Direct's exact semantics (`allowed_roles` empty = any Direct user; else the role must be listed, admin is NOT implied — Direct's backend rule); `g.user = {id, email, name, role, cities, society, micro_market}` read live from Direct `users`; blueprint `direct_auth` at `/api/direct/auth` with `GET /me` → `{"user": g.user}`.
- Produces: access page keys and audiences (used by Tasks 5–6):

| key | route | audience |
|---|---|---|
| direct_home, direct_leads, direct_qualified, direct_follow_ups, direct_visits, direct_pipeline, direct_rejected, direct_my_report, direct_profile | `/direct`, `/direct/leads`, `/direct/qualified-leads`, `/direct/follow-ups`, `/direct/visit-scheduled`, `/direct/pipeline`, `/direct/rejected`, `/direct/my-report` + `/direct/report/detail`, `/direct/profile` | `direct:any` |
| direct_call_log | `/direct/call-log` | `direct:rm`, `direct:manager` |
| direct_report | `/direct/report` | `direct:manager` |
| direct_track_tasks, direct_users, direct_ai_calls | `/direct/track-tasks`, `/direct/users`, `/direct/ai-calls` | admins |

  `access.can`: `direct:any` = the person has a Direct row (`p["direct"]`); `direct:<role>` = `p["direct"]["role"] == <role>`; our admins (= Direct admins) pass every page, as Direct's frontend lets admins through.

- [ ] **Step 1: Write the failing tests** (throwaway DB; seed with `backend.tests.test_people.seed_direct_user`):
  - `test_direct_me_shape`: an active Direct RM with `cities=['Noida']`, `society=['X']` calls `GET /api/direct/auth/me` with our token → 200, `user == {id, email, name, role:'rm', cities:['Noida'], society:['X'], micro_market:[]}`.
  - `test_no_direct_row_refused`: a person found only in Forms `users` → 403 on `/api/direct/auth/me`, and `access.can(p, "direct_leads") is False`.
  - `test_inactive_direct_row_refused`: Direct row with `is_active=false` → 403.
  - `test_role_rule_is_directs`: a route wrapped `require_auth("manager")` refuses an `admin` (Direct backend rule) and accepts a `manager`.
  - `test_pages`: RM can `direct_call_log`, not `direct_report` or `direct_users`; manager can `direct_report`; Direct admin can all `direct_*`.
- [ ] **Step 2: Run them, expect FAIL** (`ModuleNotFoundError: backend.direct`). `.venv/bin/python -m backend.tests.test_direct_auth`
- [ ] **Step 3: Implement.** The adapter verifies our token exactly like `backend/api/auth.py` (same secret, same 401 texts), then one query: `SELECT id, email, name, role, cities, society, micro_market FROM users WHERE lower(email) = %s AND is_active ORDER BY id LIMIT 1` (Direct DB, `get_conn`); no row → 403 `{"error": "No Direct Inventory access"}`. `direct/config.py` copies, verbatim, every setting in Direct's `backend/config.py` that ours lacks (SYNC_TOKEN, AI_CALLS_TOKEN, FORMS_APP_URL, FORMS_APP_TIMEOUT_SECONDS, INTERNAL_API_KEY, CP_INVENTORY_TABLE, all BONVOICE_*, …), with Direct's defaults. `register(app)` only registers `direct_auth` in this task.
- [ ] **Step 4: Run the tests, expect PASS**; run every backend test module (`for t in backend/tests/test_*.py; …`), expect no FAIL.
- [ ] **Step 5: Hand over for review.**

### Task 2: Leads, users, visits and Home APIs, copied

**Files:**
- Create (copies of `../Direct_Inventory/backend/`): `direct/api/activity.py`, `geo.py`, `home.py`, `post_token.py`, `presets.py`, `users.py`, `visits.py`, `direct/api/inventory/{__init__,_common,bulk,lists,maintenance,records}.py`, `direct/services/{activity,assignment,cp_match,oh_id,society_scope,supply_sync,meeting_calls}.py` and any other service the copied files import (except `dialer.py`)
- Modify: `backend/direct/__init__.py`
- Test: `backend/tests/test_direct_routes.py`, `backend/tests/test_direct_writes.py`, `backend/tests/test_direct_oh_id.py`, `backend/tests/test_direct_cp_match.py` (Direct's own `test_oh_id.py` / `test_cp_match.py`, imports re-pointed)

**Interfaces:**
- Consumes: Task 1's `require_auth`, `config`, `db`, `register`.
- Produces: every route of these modules at `/api/direct/<prefix>/...` with Direct's methods, bodies and answers.

Edits allowed in the copies, and only these:
1. Each `Blueprint("<name>", __name__, url_prefix="/api/<p>")` → `Blueprint("direct_<name>", __name__, url_prefix="/api/direct/<p>")`.
2. Relative imports that must reach our shims keep their form (`from ..db import`, `from .. import config`, `from .auth import require_auth` resolve inside `backend/direct/`); fix only an import that would otherwise escape the package.
3. `home.py`: remove the `tickets` import and the ticket count from its answer (no Tickets here).
4. `visits.py`: remove `POST /forms-webhook` (no caller anywhere, per our plan).

- [ ] **Step 1: Write the failing tests.**
  - `test_direct_routes.py`: build the app; the set of `(rule, methods)` under `/api/direct/` for these modules equals a literal list taken from Direct's code (prefix rewritten, the dropped routes absent). Also: no route of ours changed (snapshot of our non-direct rules before/after equal).
  - `test_direct_writes.py` (throwaway DB, Direct RM A, RM B, admin): admin creates a lead through `POST /api/direct/inventory` → row with an `oh_id` from `oh_id_counter` and one `activity_log` row with Direct's action name; RM A edits their own lead → saved and logged; RM A `GET /api/direct/inventory/<B's oh_id>` → Direct's scope refusal (same status code Direct returns; read it from `records.py`); RM A's list shows only leads with A in `assigned_rm_ids`.
  - Direct's `test_oh_id` and `test_cp_match`, unchanged except imports.
- [ ] **Step 2: Run, expect FAIL** (routes missing).
- [ ] **Step 3: Copy the files, apply only the listed edits, add the blueprints to `register`.** `diff -r` each copy against Direct's file must show only those edits.
- [ ] **Step 4: Run these tests and every backend test module, expect PASS.**
- [ ] **Step 5: Hand over for review** (report: the `diff` of each copied file against Direct's).

### Task 3: Telephony, AI calls and the inbound addresses

**Files:**
- Create (copies): `direct/api/bonvoice.py`, `direct/api/ai_calls.py`, `direct/api/sync.py`, `direct/services/{bonvoice,ai_calls,ai_call_push,oh_pricing_sync,sheet_sync}.py`
- Modify: `backend/direct/__init__.py`
- Test: `backend/tests/test_direct_inbound.py`, `backend/tests/test_direct_ai_calls.py`, `backend/tests/test_direct_oh_pricing_sync.py` (Direct's own, imports re-pointed)

**Interfaces:**
- Produces: `/api/direct/bonvoice/*` (click-to-call, webhook, call log, incoming alerts), `/api/direct/ai-calls/*` (ingest, list, facets, convert), `/api/direct/sync/{sheet,oh-pricing}` — same contracts as Direct (tokens, payloads, answers).

Edits allowed: the Blueprint line (as Task 2), and **one behaviour change**: `bonvoice._token_ok()` returns False when `BONVOICE_WEBHOOK_SECRET` is empty (Direct accepts everything then). That makes every inbound address switched off until its token is set on Render: ai-calls already answers 503 without `AI_CALLS_TOKEN`, sync refuses without `SYNC_TOKEN`.

- [ ] **Step 1: Write the failing tests** (`requests` patched in every test; nothing leaves the machine):
  - `test_webhook_refused_without_secret`: secret `""` → the webhook does not upsert a call row (and answers as Direct does for a bad token).
  - `test_webhook_accepts_with_secret`: secret set, right `?token=` → one call row upserted on the throwaway DB.
  - `test_ingest_off_without_token`: `AI_CALLS_TOKEN` empty → 503; set + right `X-AI-Calls-Token` → upsert on `call_id` (one object and a list both accepted).
  - `test_oh_pricing_needs_token`: no `SYNC_TOKEN` → refused; with it, `is_first_batch` deletes then inserts (Direct's own test covers the maths).
  - `test_click_to_call_uses_patched_http`: `POST /api/direct/bonvoice/call` for an RM with a phone → the patched Bonvoice call receives the RM's `users.phone` and `BONVOICE_DID`; the real host is never contacted.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Copy, apply the edits, register.**
- [ ] **Step 4: Run these and every backend test module, expect PASS.**
- [ ] **Step 5: Hand over for review** (with the per-file diff against Direct's).

### Task 4: Direct's jobs, each with its own switch

**Files:**
- Create: `backend/direct/jobs.py`
- Modify: `backend/jobs.py`, `backend/render.yaml`
- Test: `backend/tests/test_jobs.py` (extend)

**Interfaces:**
- Produces: `backend.direct.jobs.supply_sync() -> int`, `assign_missing() -> int`, `backfill_locality() -> int`, `ai_call_push() -> int`, `meeting_calls() -> int` — the bodies of Direct's `scripts/run_supply_sync.py` (it also runs the Bonvoice call-log pull), `run_assign_missing.py`, `backfill_locality_from_master.py`, `run_ai_call_push.py`, `run_meeting_calls_sync.py` `main()`s, without their `sys.path` bootstrapping; return codes as Direct's.
- `backend/jobs.py`: `JOBS` gains `direct_supply_sync`, `direct_assign_missing`, `direct_backfill_locality`, `direct_ai_call_push`, `direct_meeting_calls` (switches `JOB_DIRECT_SUPPLY_SYNC=1` …). `python -m backend.jobs direct` runs the enabled ones **in Direct's order** (supply-sync, assign-missing, backfill-locality, ai-call-push, meeting-calls), each isolated as in Direct's `run_all_crons` (a crash is logged, the rest still run), exit 1 if any failed, exit 0 with a printed note when none is enabled.
- `render.yaml`: cron `supply-crm-direct-crons`, `*/10 * * * *`, `cd .. && python -m backend.jobs direct`, env (all `sync: false`): `DATABASE_URL`, `PROPERTIES_DB_URL`, `CP_DB_URL`, `MEETINGS_DATABASE_URL`, `BONVOICE_*`, the five `JOB_DIRECT_*`. Comment: create it suspended; turn each job on only on its swap day (docs/phase2-cutover.md).

- [ ] **Step 1: Write the failing tests:** `test_direct_group_order` (all five on, each patched to record its name → order equals Direct's), `test_direct_switch_off` (one switch unset → it never runs), `test_direct_isolation` (the second job raises → the rest run, exit 1), `test_direct_none_enabled` (exit 0, nothing run), and the existing `price_checks` / `reminders` tests still pass.
- [ ] **Step 2: Run, expect FAIL.** **Step 3: Implement.** **Step 4: Run, expect PASS** (+ every backend module).
- [ ] **Step 5: Hand over for review.**

### Task 5: Frontend shell: client, sign-in adapter, routes, sidebar section, CSS

**Files:**
- Create: `frontend/src/direct/api/client.js`, `frontend/src/direct/contexts/AuthContext.jsx`, `frontend/src/direct/contexts/ThemeContext.jsx`, `frontend/src/direct/DirectSection.jsx`
- Modify: `frontend/src/App.jsx`, `frontend/src/components/Layout.jsx`, `frontend/src/styles.css`, `frontend/package.json` (+ lock)

**Interfaces:**
- Consumes: Task 1's page keys and `/api/direct/auth/me`.
- Produces for Task 6: Direct's own import paths keep working from inside `frontend/src/direct/` — `../api/client.js` (Direct's `api` object, `setAuthToken`, `invalidate`, same signatures), `../contexts/AuthContext.jsx` (`useAuth()` → `{ user, loading, logout }` with `user` = Direct's user shape from `/api/direct/auth/me`), `../contexts/ThemeContext.jsx` (= ours).

Rules:
- `client.js` = Direct's file minus the mock branch, with every request path `/api/...` sent to `/api/direct/...`; token = our `scrm_token`; a 401 calls our sign-out.
- `DirectSection` wraps each Direct route: provides the adapter, and portals Direct's `IncomingCallBell` and `NotificationBell` into our topbar (Direct showed both on every page).
- Routes: the table in Task 1, each `<RequireAuth page="direct_...">`; plus `/direct/:ohId` doing what Direct's `CatchAll` does for an OH ID link.
- Sidebar: a new section labelled **Direct Inventory**, after our sections, items in Direct's order with Direct's labels and icons: Home, Leads, Qualified Leads, Follow Ups, Visit Status, Supply Closure Tracker, Rejected, Call Log, Report (managers) / My Report (others), Track Tasks, Users, AI Calls, My Profile. Hidden items follow `canOpen`. Topbar titles = Direct's `TITLES` for `/direct/*`.
- CSS: append the 18 rules Direct has and we lack (`.soc-cat*`, `.soc-name-*`, `.inv-td-society .society-cell`, `.modal-head-row .soc-cat`, `.inv-society-yellow/red [class*='soc-name-']`, `.soc-fix*`, `.sp-*`), copied verbatim, in one block headed "Direct Inventory screens". Nothing else in styles.css changes.
- Packages: `leaflet`, `maplibre-gl`, `motion` at Direct's versions.

- [ ] **Step 1:** `cd frontend && npm run build` passes with a placeholder page on `/direct` (Task 6 fills the screens).
- [ ] **Step 2:** headless check (read only): signed in as the local admin, the sidebar shows the Direct Inventory section; as a person without a Direct row (mint a token for a Forms-only email on the throwaway backend, or stub `/api/auth/me`), it doesn't, and `/direct/leads` redirects away.
- [ ] **Step 3: Hand over for review.**

### Task 6: The screens, copied

**Files:**
- Create: `frontend/src/direct/pages/{Home,Leads,QualifiedLeads,FollowUps,VisitScheduled,SupplyClosureTracker,Rejected,CallLog,Report,ReportDetail,MyProfile,TrackTasks,Users,AiCalls}.jsx`, and under `frontend/src/direct/{components,utils,data}/` exactly the files those pages plus `IncomingCallBell` and `NotificationBell` import (follow the imports; leave out Layout, Login, Logs, Tickets, Dialer, DialerPrevious, LiveCalls, CreateTicketButton, CreateTicketModal, TicketModal, and anything only they use)
- Modify: `frontend/src/App.jsx` (real pages instead of the placeholder)
- Create: `frontend/scripts/check-direct-copy.mjs`

Edits allowed in the copies, and only these:
1. In-app paths gain `/direct`: `'/'` → `'/direct'`, `/leads` → `/direct/leads`, and so on for every route in Task 1's table (Links, `navigate()`, `href`, template strings).
2. Tickets removed: Home's `TicketTaskCard` and its count, `ExpandPanel`'s `TicketsSection` and its `show` entry.
3. Anything that only reaches the dialer or Live Calls removed (e.g. a `MissReasonModal` use), with the smallest cut.

- [ ] **Step 1: Write `check-direct-copy.mjs`** (local check, reads `../Direct_Inventory`): for every copied file, the diff against Direct's file contains only the three kinds of edit above (it prints every other changed line and exits 1); and no copied file still has an in-app absolute path that doesn't start with `/direct` (Review Focus 5).
- [ ] **Step 2:** copy, edit, `node frontend/scripts/check-direct-copy.mjs` → exit 0; `npm run build` passes.
- [ ] **Step 3: Headless check, read only** (clicks only open panels, tabs and filters; no save, no call, no schedule): every Direct page loads with no console error and shows rows; Home's cards open `/direct/...`; one lead's expand panel opens; screenshots of each page in the scratchpad for the review.
- [ ] **Step 4: Hand over for review** (screenshots + the check's output).

### Task 7: Swap-day checklist and the patch for Direct's owner

**Files:**
- Create: `docs/phase2-cutover.md`, `docs/patches/direct-cutover.patch`, `docs/patches/README-direct.md`
- Modify: `CLAUDE.md` (Phase 2 notes)

Content:
- **The patch** (for Direct's owner to apply; we never change their repo): per-job env switches in Direct's `run_all_crons` (each job skipped unless `JOB_<NAME>=1`, defaults on, so the patch alone changes nothing), `EDITS_MOVED=1` that answers 410 "This moved to Supply CRM" on Direct's write routes and job buttons (the Pipeline page's supply-sync, Track Tasks, "Assign new leads", "Reassign Leads"), and `DIALER_ENABLED=0` respected. Built against `5ac2347`; `git apply --check` passes on a scratch copy (`git archive` into the scratchpad).
- **The checklist**, in order: deploy and smoke-test Phase 2; for each job, one per day: set our `JOB_DIRECT_<X>=1`, set Direct's `JOB_<X>=0`, check the next day (assign-missing: leads with no RM stay at zero — `cardinality(assigned_rm_ids)=0 AND NOT consider_deleted`; supply-sync: stages move; …); re-point each inbound caller with its exact contract (Bonvoice webhook `?token=`, calling-console `DI_AI_CALLS_URL` + `X-AI-Calls-Token`, the pricing sheet's Apps Script `BACKEND_URL` Script Property + `SYNC_TOKEN`), setting the matching token on Render first; widen Bonvoice's "ours" phone list if needed; then `EDITS_MOVED=1` on Direct. Outside writers of `inventory` (CP's `/collated-data`, the Meta script) keep working because the database doesn't change; a DB password change would stop them.
- [ ] **Step 1:** write both docs and the patch; `git apply --check` on the scratch copy.
- [ ] **Step 2: Hand over for review.**
