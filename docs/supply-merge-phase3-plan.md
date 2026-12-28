# Phase 3: CP Inventory Portal, copied as it is — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supply CRM gets CP Inventory Portal's Submissions screen and ALL of CP's APIs (staff, partner, relay, sync) and jobs, copied as they are, under a new "CP Inventory" sidebar section.

**Architecture:** CP's backend modules are copied into a `backend/cp/` package, almost byte for byte. CP imports its modules by bare name (`from config import Config`), so the only mechanical edit is to make those imports relative. Three shims make the copies run inside our app:
- `cp/config.py` maps CP's `Config` names to our env names.
- `cp/db.py` serves CP's `get_app_conn` / `put_app_conn` / `get_props_conn` / `get_inv_conn` from our pools.
- `cp/auth.py` is CP's own auth with one change: staff are read from OUR token. Partner tokens (CP's own JWT) work only when the partner switch is on.

Blueprints move to `/api/cp/...`. On the frontend, CP's Submissions screen and its import closure go into `frontend/src/cp/`. They use a second instance of our one API client (`createApi`) that rewrites `/api/` to `/api/cp/`. They render inside a `.cp-scope` wrapper, so CP's CSS can't change our screens.

**Tech Stack:** Flask + psycopg2 pools (`backend/db.py`), React 18 + Vite + react-router 6, Render web + cron.

**Spec:** `docs/supply-merge-our-plan.md` § Phase 3, `docs/supply-merge-build-plan.md` § Phase 3, the source (`../CP-Inventory-Portal` at `1a384fe`), the user's decisions below. Phase 2's plan (`docs/supply-merge-phase2-plan.md`) is the pattern; reuse what it built.

**User decisions (28 Dec 2026):**
- "start phase 3 / only get submissions page / but get all the apis including the relays".
- **Tickets left in CP**: no ticket APIs, and no tickets section in the copied screen.
- **Copy CP as it is; list its bugs for later.** Known bugs stay as CP has them:
  - counter-offer returns 500 for RMs and managers;
  - 5 actions skip the scope check (counter-offer, schedule, reschedule, cancel, bulk schedule);
  - viewers can edit a submission;
  - the manual-status lock keys on `forms_uid`, while the sync keys on `public_id`;
  - a Forms 4xx on reschedule or cancel is passed through, so a Forms 401 signs the user out of all of Supply CRM;
  - the new-listing alert mail reaches nobody (it mails `channel_partners` rows with role 'rm', and there are none);
  - `public_id` numbering fails after …9999 in a city (text sort; the live unique index turns it into a failed submission);
  - with the partner switch on, the relay key can act as a CP admin on partner routes.
- **Partner APIs copied, switched off** until the partners' app moves (OTP sign-in sends real SMS). Relays and syncs stay token-gated, as in CP.
- **Status syncs copied as jobs, switched off**; the board-load triggers obey the same switches (as with Direct).

## Global Constraints
- **Copy, don't rewrite.** A copied file differs from CP's only by the edits listed for it. Any other change needs a reason in the report.
- **Never change anything in `../CP-Inventory-Portal`**, never boot or import CP's app from its folder (read files only). **No change in TMD.** Databases keep their shape; no migration.
- **Never commit, push, stage or touch the git index** (Sahaj commits).
- **Never write test data on a production DB.**
  - Write tests run on the throwaway Postgres (`scrm_cp` / `scrm_direct` / `scrm_props` on :5433, `backend.tests.throwaway.use()`).
  - Every outside HTTP call is patched in tests (`throwaway.no_http()`): Kaleyra SMS, Forms, Cloudinary and Gmail are REAL with the local `.env`.
  - Browser checks click nothing that writes.
- **Never print secrets.** Never select bank / KYC / loan columns beyond what CP's copied code already selects.
- **Tests:** plain-assert modules, `.venv/bin/python -m backend.tests.test_<name>`, ending `print("ok")`. Baseline: every module passes except `test_reminders` (pre-existing, date-pinned).
- **Paths:**
  - Backend: `/api/cp/<CP's path without /api/>`. CP's `/api/admin/x` → `/api/cp/admin/x`, and `/api/submissions` → `/api/cp/submissions`.
  - Frontend: `/cp/submissions` and `/cp/:publicId`.
- **Reuse first** (user, 26 Dec: "check what code can be reused instead of writing those function twice"): extend Phase 2's shared pieces, don't write second copies:
  - `createApi` in `frontend/src/api/client.js`;
  - `frontend/scripts/check-direct-copy.mjs` (generalise it to a per-source config);
  - `backend/tests/throwaway.py` `bearer` / `no_http`;
  - `backend/switches.py` and the `backend/jobs.py` group run;
  - `people.direct_user`'s pattern;
  - the `/api/direct/` JSON rule in `backend/app.py`.
  
  A CP file byte-identical to one of ours becomes a re-export of ours, as in Phase 2.

## Review Focus
1. **A non-CP person** (a Direct RM, a Forms POC, or one of our admins with no CP row) opens `/api/cp/admin/...` or `/cp/submissions` → 403, and no CP section in the sidebar. CP's rule is that only CP staff use CP. Test: Task 1.
2. **A partner endpoint, OTP, relay-as-partner or "View as CP" called on our server before swap day** → "switched off", with no SMS sent and no token minted. Test: Task 3.
3. **The relay and sync addresses with no token set** (a fresh Render deploy) → refused, never accepted. Test: Task 3.
4. **The board loads with the sync switches off** → no status / visit-completed / unit-details write. Test: Task 2.
5. **The copied screen's CSS**:
   - nothing outside `.cp-scope` changes on our own pages;
   - CP's variables and clashing rules apply inside it.
   
   Test: Task 5.

---

## File Structure
```
backend/cp/__init__.py            register(app): every copied blueprint + CP's origin guard for /api/cp/*
backend/cp/config.py              CP's Config class, names mapped to our env (table in Task 1)
backend/cp/db.py                  init_pools() no-op; get/put_app_conn, get/put_props_conn, get/put_inv_conn on our pools
backend/cp/auth.py                CP's auth.py + the staff-from-our-token change and the partner switch
backend/cp/routes/*.py            CP's routes (tickets.py left out)
backend/cp/*.py                   CP's modules the routes import (activity_log, duplicate_check, listing_rm, public_id, utils, on_behalf_submission, services_email, services_otp, …)
backend/cp/jobs.py                the three syncs as job functions
backend/tests/test_cp_*.py        adapter, routes, writes, partner/relay/sync gates, jobs, CP's own tests
frontend/src/cp/                  api/client.js (createApi instance), contexts/AuthContext.jsx (adapter), CpSection.jsx (.cp-scope), cp.css (scoped), pages.js, the Submissions closure
frontend/scripts/check-copy.mjs   generalised from check-direct-copy.mjs: one script, `direct` and `cp` configs
docs/phase3-cutover.md, docs/patches/cp-cutover.patch, docs/patches/README-cp-cutover.md
```

---

### Task 1: The CP package, its config/db/auth shims, page access
**Files:** create `backend/cp/{__init__,config,db,auth}.py`, `backend/cp/routes/__init__.py`. Modify `backend/app.py` (register; and make `/api/cp/` serialize JSON with Flask's default provider, like CP, Decimal included), `backend/db.py` (a CP read/write pool for the app, `maxconn=10`), `backend/services/people.py` (`people.cp_user(email)`, shared with `who`, as `direct_user` is), `backend/services/access.py`. Test: `backend/tests/test_cp_auth.py`.

**Interfaces:** `backend.cp.register(app)`; `backend/cp/auth.py` keeps CP's decorator names and signatures: `require_auth`, `require_staff`, `require_acting_staff`, `require_admin_role`, `require_admin_or_manager`, `require_relay_on_behalf`, `generate_token`, `set_auth_cookie`, `clear_auth_cookie`. Page key `cp_submissions`, audience `cp:staff` (the person has a CP staff row: an rms row, or an admin channel_partner). **Our admin bypass does not apply to `cp:` audiences**: CP's own rule is that only CP staff use CP.

Config mapping:

| CP name | Our env name |
|---|---|
| DATABASE_URL | CP_DB_URL |
| INVENTORY_DATABASE_URL | DATABASE_URL |
| PROPERTIES_DATABASE_URL | PROPERTIES_DB_URL |
| JWT_SECRET | CPP_JWT_SECRET |
| FRONTEND_ORIGIN | CPP_FRONTEND_ORIGIN |
| everything else | the same name |

Check every value with a value-blind comparison against `../CP-Inventory-Portal/backend/.env`, and report any mismatch. Add `CP_PARTNER_API` (switch, off by default).

Auth change, the only behaviour edit:
- A request with OUR bearer token is staff. Build `g.user` exactly as CP's own staff login would issue it, from the live CP row (read CP's staff login code for the payload fields).
- A CP token (CP's JWT secret, header or cookie) is a partner or impersonation session. It is accepted only when `CP_PARTNER_API=1`.
- The relay path is CP's own.

- [ ] Tests first:
  - a CP RM / manager / viewer / admin gets CP's payload shape;
  - a Direct-only person, a Forms-only person and our Direct admin with no CP row get 403 from `require_staff`, and `access.can(p, "cp_submissions")` is False;
  - a CP-signed partner token is refused while `CP_PARTNER_API` is unset, and accepted when set;
  - the JSON from `/api/cp/*` matches Flask's default (http_date, Decimal as string), while ours stays as it is.
- [ ] Implement; run the module tests and every backend module.
- [ ] Hand over.

### Task 2: Staff APIs copied (the board and its actions)
**Files:** copy `routes/{admin,filter_presets,societies,media,meta,health}.py` and every CP module they import. Modify `backend/cp/__init__.py`. Tests: `test_cp_routes.py` (route map = CP's decorators for these modules, prefix rewritten, no stray prefix), `test_cp_writes.py` (throwaway), and CP's own tests (`backend/tests/test_*.py` there), ported like Phase 2 ported Direct's.

Allowed edits in the copies:
1. bare imports made relative;
2. the Blueprint line (`cp_<name>`, `/api/cp/...`);
3. anything that reaches tickets, removed with the smallest cut;
4. the three board-load syncs (`_sync_visit_completed_from_properties`, `_sync_unit_details_from_properties`, `_sync_status_from_cp_inventory`, called near `admin.py:1165`) run only when `switches.enabled("cp_visit_completed_sync")` / `("cp_unit_details_sync")` / `("cp_status_sync")`;
5. `/admin/impersonate-cp/<id>` ("View as CP", mints a partner token) answers "switched off" unless `CP_PARTNER_API=1`.

- [ ] Tests first:
  - the route map;
  - on the throwaway DB, as staff: a status change writes `submissions` plus CP's `submission_events` / `activity_log` rows with CP's action names;
  - a reassign writes the same columns CP writes (Meetings reads them);
  - the board load with the switches unset writes nothing (Review Focus 4);
  - a viewer's edit behaves as CP does today (bug kept, test pins it);
  - CP's own tests pass.
- [ ] Copy, edit, register; a backend copy check (part of `test_cp_routes.py` or `frontend/scripts/check-copy.mjs`'s backend mode): each copy differs from CP's only by the listed edits.
- [ ] Hand over.

### Task 3: Partner APIs, OTP sign-in, relay and sync, copied
**Files:** copy `routes/{auth_routes,submissions,relay,sync}.py` plus `services_otp.py` and anything else they need. Test: `test_cp_partner.py`, `test_cp_inbound.py`.

Allowed edits: the Task 2 kinds, plus:
- with `CP_PARTNER_API` unset, every partner route answers 503 `{"error": "switched off until the partners' app moves"}`: the OTP send/verify, phone-login, logout, the partner `/me`, the partner submissions routes, `meta/my-rm`, and relay-as-partner calls on `require_auth` routes;
- our STAFF token keeps working on the shared `require_auth` routes the Submissions screen uses (`/me`, societies, media upload, `rm-options`, …).
- `/relay/submissions/on-behalf` stays gated by `RELAY_API_KEY`, and `/sync/*` by `SYNC_SECRET_TOKEN`, exactly as CP. With the key unset they refuse; check that and make it fail closed if CP doesn't.

- [ ] Tests first:
  - partner routes and OTP are off without the switch;
  - OTP with the switch on calls the patched Kaleyra, and no real SMS is ever sent;
  - relay and sync refuse without their tokens, and with the right token they write on the throwaway DB as CP does (`/sync/collated-data` writes Direct `inventory`);
  - staff `/me` works.
- [ ] Copy, edit, register.
- [ ] Hand over.

### Task 4: CP's syncs as jobs, each with its own switch
**Files:** create `backend/cp/jobs.py` (the three sync functions, as CP's `cron_sync_cp_status.py` runs the status one). Modify `backend/jobs.py`: `JOBS` gains `cp_visit_completed_sync`, `cp_unit_details_sync`, `cp_status_sync`; the group runner from Phase 2 becomes generic, so `python -m backend.jobs cp` runs the enabled ones in the board's order (visit completed, unit details, status), isolated, exiting 1 if any failed. Modify `backend/render.yaml`: cron `supply-crm-cp-crons`, `*/5 * * * *` (CP's schedule), created SUSPENDED. The web service gets the same three switches, because the board-load triggers read the web env. Test: `test_jobs.py`.
- [ ] Tests (order, switch off, isolation, none enabled), implement, hand over.

### Task 5: Frontend shell, route, sidebar section, scoped CSS
**Files:** create the following in `frontend/src/cp/`:
- `api/client.js`: a `createApi({ url: rewrite /api/ → /api/cp/, … })` instance that exports exactly what CP's copied files import from `api.js`;
- `contexts/AuthContext.jsx`: a CP-shaped `useAuth()` from `/api/cp/me`, with our sign-out;
- `CpSection.jsx`: the provider plus `<div className="cp-scope">`;
- `pages.js`: the page table;
- `cp.css`.

Modify `App.jsx` (lazy routes `/cp/submissions` and `/cp/:publicId`, where the latter does what CP's `PublicIdRoute` does), `Layout.jsx` (section **CP Inventory** with one item, **Submissions**, label as CP has it), and `frontend/scripts/check-copy.mjs`.

CSS: a small script (`frontend/scripts/build-cp-css.mjs`) writes `frontend/src/cp/cp.css` from CP's `styles.css`:
- it keeps only the rules not already identical in ours;
- every selector is prefixed with `.cp-scope`;
- `:root` / `[data-theme=…]` variable blocks become `.cp-scope` / `[data-theme=…] .cp-scope`;
- `@media` and `@keyframes` are handled;
- it is reproducible: committed script plus output.

CP's packages that the closure needs (check `dompurify`; leave `three` and `vite-plugin-pwa` out unless imported) go in at CP's lock versions.
- [ ] `npm run build` passes with a placeholder screen.
- [ ] Read-only headless check (with a write safety net):
  - a CP staff person sees the section;
  - our pages look unchanged (no CSS leak — Review Focus 5);
  - a non-CP person (stubbed `/api/auth/me` and `/api/cp/me`) sees no section and is redirected.
- [ ] Hand over.

### Task 6: The Submissions screen, copied
**Files:** `frontend/src/cp/pages/Submissions.jsx` plus its closure, mirroring CP's folders: `api.js` becomes the shell; also `auth.js`, `format.js`, `matchType.js`, `cloudinary.js`, `hooks/*`, `components/*`, `components/submissions/**`, `cp/AddUnit/*`. Leave out `components/tickets/*` and anything only they use.

Allowed edits:
- in-app paths gain `/cp`;
- the tickets section removed with no layout hole;
- a "switched off until swap day" message wherever a screen acts on a `switched_off` answer;
- byte-identical files re-export ours.

The generalised check script enforces this.
- [ ] Copy, edit.
- [ ] `node frontend/scripts/check-copy.mjs cp` → OK; `direct` still OK.
- [ ] Build passes.
- [ ] Read-only headless pass on real data with the safety net:
  - the board and table views;
  - one card's detail panel;
  - the Filters modal;
  - a `/cp/<publicId>` link;
  - no console errors;
  - screenshots.
- [ ] Hand over.

### Task 7: Swap-day checklist, the patch for CP's owner, notes
**Files:** create `docs/phase3-cutover.md`, `docs/patches/cp-cutover.patch` (against `1a384fe`), and `docs/patches/README-cp-cutover.md`. Modify `backend/render.yaml` (web env CP's code needs, `sync: false`) and `CLAUDE.md`.

**The patch** (CP's owner applies it; we never change their repo):
- per-job switches in CP's cron, defaulting on;
- `EDITS_MOVED=1`: CP's STAFF write routes that moved answer 410.
  - Partner routes, OTP, relay, sync and tickets stay open: they didn't move, or they move only when their callers are re-pointed.
  - It is one `before_request` hook with an explicit allow-list.
- `git apply --check` passes on a scratch copy.

**The checklist:**
- deploy and smoke-test;
- set the web env;
- the cron is created suspended, then RESUMED before Day 1, with its none-enabled log line checked;
- one sync per day, each with a same-day check (CP's log shows `skipped`, ours shows `done`) and a next-day check;
- the partner switch and the relay / sync re-pointing as LATER steps, each with its contract. The relay key header, `X-Broker-Id` and `X-Sales-Id`, and the `X-Sync-Token` header stay as they are. The Apps Script addresses (`/channel-partners`, `/channel-partners/update`, `/acquisition-prices`, `/submissions`, `/collated-data` (+ `/stats`)) need a path edit, as in Phase 2.
- `EDITS_MOVED=1` last;
- rollback;
- the list of CP bugs copied as is (user decision).
- [ ] Write both docs and the patch; YAML parses; hand over.
