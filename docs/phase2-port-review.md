# Phase 2 review: is Direct Inventory fully in Supply CRM?

26 Dec 2026. A read-only review of the Phase 2 port (Supply CRM's working tree, **uncommitted**) against Direct Inventory at `5ac2347`, the commit it was copied from. Direct has no newer commits.

Four reviewers each took one area: backend copy, jobs and cutover, sign-in and access, frontend. They read the code, ran the DB-free tests and checks and the frontend build, and changed nothing. Findings marked **(checked)** were re-read in the code after the reviewers reported. The rest come from one reviewer's reading of the code.

## Verdict

**Everything Direct does is in place, apart from what the plan drops on purpose.**
- 74 of Direct's 93 routes are at `/api/direct/<same path>` with the same methods and role lists.
- Every service file is byte-identical, and the five cron jobs are line-for-line copies, run in Direct's order.
- The inbound addresses keep their contracts, and the Bonvoice webhook is now stricter: it refuses when its secret is empty.
- 54 of the 64 frontend files are identical. Every API call and link points into `/direct`, the static assets match, and the build passes.

**What stops it shipping today:**
- The git state (1). A partial commit would break the app at startup.
- Sign-in depends on three databases (2).
- Three checks are missing from the swap-day steps (3).

## Must fix before commit or swap

### 1. The repo is half-staged: a partial commit breaks the app (checked)
- **The state:**
  - Staged: `backend/render.yaml` and three docs.
  - Modified, not staged: `backend/app.py`, `backend/jobs.py`, `backend/services/access.py`, the tests, `frontend/src/App.jsx`, `Layout.jsx`, `styles.css`, `package.json`.
  - Untracked: `backend/direct/`, `backend/switches.py`, `frontend/src/direct/`, the `test_direct_*` files, `frontend/scripts/check-direct-copy.mjs`, `docs/supply-merge-phase2-plan.md`.
- **The trap:**
  - `app.py:18` imports `direct` and `jobs.py:8` imports `switches`.
  - `git commit -a` would ship those two files without the untracked ones, so the web service fails with an ImportError at boot and every cron crashes.
  - Committing only what's staged ships a cron (`python -m backend.jobs direct`) with no code behind it, so it exits 2 every 10 minutes.
- **Also:** `CLAUDE.md:272` says the work is "staged". It isn't.
- **Fix:** `git add` all of the above explicitly, in one commit.

### 2. One CP or Properties DB outage signs everyone out (checked)
- **Cause:**
  - Google login and `/api/auth/me` both call `people.who` (`backend/services/people.py:21-31`), which queries the Direct, Properties **and** CP databases.
  - The frontend drops the token on **any** `/me` error, a 500 included (`frontend/src/contexts/AuthContext.jsx:44-47`).
- **Result:** if the CP or Properties DB is down, every Direct RM is signed out and can't sign back in, even though the Direct pages only need the Direct DB. Direct's own app signs in with the Direct DB alone.
- **Fix, either of:**
  - drop the token only on 401;
  - make `people.who` survive one database being down.

### 3. Three checks missing from the swap-day steps (`docs/phase2-cutover.md`)
- **3a. Check each job about 10 minutes after the switch, not "the next day".**
  - Assign-missing is the only thing that gives scraped leads an RM. An outside feed inserts them hourly; the sheet push has been dead since 29 Aug.
  - A switch-name typo, our cron left suspended, or a failed env deploy would leave a day of leads unassigned.
  - After each flip, check that Direct's cron log says `<name>: skipped (JOB_<NAME>=0)`, then that ours says `direct_<name>: done`.
  - That first check is also the only proof the Direct patch is really deployed. Step 1's "looks as before" proves nothing.
- **3b. On Day 1, check that the number of open leads on the Unallocated user doesn't grow (184 on 22 Dec).** The usual "no lead without an RM" check passes even when matching is broken:
  - if the Properties DB fails, the micro-market lookup is skipped quietly (`direct/services/assignment.py:290-305`);
  - unmatched leads still go to Unallocated, so the count of leads without an RM stays at 0.
- **3c. Confirm `direct-inventory-crons` is Direct's only cron in Render.**
  - The old dashboard crons (Locality Map, multi table sync, auto-assign) were to be deleted by hand.
  - They call `scripts/run_*` directly, so `JOB_<NAME>=0` can't stop them. If any still exist, those jobs keep running on Direct's side after the swap.
  - Not verified: it needs the Render dashboard.

## Should fix

### 4. Three buttons are switched off until swap day, and need the switch on the web service too (checked)
- **Which:** these three routes check the job switches (`backend/switches.py`), which the plan doesn't list:
  - Pipeline's supply-sync on page open (`direct/api/inventory/maintenance.py:28-29`);
  - Assign New Leads and Reassign Leads (`maintenance.py:104-106`);
  - Call Log's "Sync from Bonvoice" (`direct/api/bonvoice.py:580-581`).
- **Until swap day:** they return `switched_off`, and the frontend shows that.
- **On swap day:** set `JOB_DIRECT_*` on the **web** service as well as the cron, or the buttons stay off.
- **One gate isn't needed:** the manual Bonvoice pull upserts on `(call_id, leg)`, so running it from both apps is harmless. It could stay on.
- **Paperwork:** record all three in the plan.

### 5. The Direct client keeps an old token, and its 401 signs out the fresh session (checked)
- **Cause:**
  - `direct/contexts/AuthContext.jsx:13` hands the Direct client the token only once, when the section mounts.
  - Our own client picks up a token signed in from another tab (`src/api/client.js:31-35`). The Direct client doesn't (`direct/api/client.js:31-33`).
- **Scenario:**
  1. The token expires and the user signs in again in tab A.
  2. Tab B, sitting on a `/direct` page, polls a bell and gets a 401.
  3. That fires `auth:expired`, which deletes the new `scrm_token` (`contexts/AuthContext.jsx:58-61`).
  4. Both tabs end up signed out.
- **Fix:** copy our client's "already logged in again" check into the Direct client.

### 6. Direct's log APIs are still reachable (checked)
- **What's live:** `GET /api/direct/activity`, `/activity/export` and `/activity/filters` (`direct/api/activity.py:122, 255, 317`). The blueprint has to stay, because Reports use its `/user-report*` routes.
- **The problem:**
  - Direct admins and managers can call these by URL.
  - Rows that aren't `inventory` rows aren't city-scoped (`activity.py:48`).
  - Those rows now include our login rows for **everyone**, Forms POCs and CP RMs included: email, IP and user agent (`api/auth.py:91-98`).
- **Result:** an unmasked CSV export sits beside our admin-only Logs page.
- **Fix:** remove or admin-gate those three routes, since Direct's Logs page wasn't ported.

### 7. `get_cp_conn` raises instead of returning None (checked)
- **The difference:** `direct/db.py:3` re-exports our `get_cp_conn`, which raises when `CP_DB_URL` is unset (`backend/db.py:176-180`). Direct's returns `None`, and `cp_match.py:275,299` expects that and answers 503.
- **Effect:** where the variable is unset (local, throwaway), the CP-match popups give a 500 instead of a 503. Render sets it.
- **Fix:** one line, wrapping it like `get_meetings_conn` is wrapped.

## Low and cosmetic
- **Home layout:** task cards stack between 900 and 1100 px wide (`direct/pages/Home.jsx:102` adds `home-quad`; `styles.css:1548`). In Direct they sat side by side down to 900 px.
- **CSS leaking into Direct screens:**
  - Our unscoped `.pf-head{margin-bottom:10px}` (`styles.css:2168`) shrinks `/direct/profile`'s header gap from 16 to 10 px.
  - `styles.css:2065` makes Direct's `.filtered-header` wrap below 860 px.
- **Email matching:** the adapter and `people.who` match `lower(email)`; Direct's login matched exactly. A capitalised row Direct could never sign in with now works. Check with `SELECT email FROM users WHERE email <> lower(email)` (probably none).
- **Refusal message:** a deactivated Direct RM with no other row is told "CP staff: ask an admin to add your email to the CP portal". Direct said "account disabled" (`api/auth.py:57,85`).
- **Unused packages:** `leaflet` and `motion` were added but nothing imports them.
- **Leftovers:** `/api/tickets*` cache rules in `direct/api/client.js:103-105`, and comments mentioning tickets in `home.py:16`, `visits.py`, `ExpandPanel.jsx:105` and `Home.jsx:242`.
- **Busy overlay:** both API clients drive one "Saving…" overlay with separate counters, so it can hide early if both write at once. Unlikely.
- **Database load:** each Direct API call now reads the Direct `users` row (pool checkout, ping, query). The two bells poll every 20 s and 60 s. Direct's routes also share our 10-connection app-DB pool, where Direct had 10 of its own. When the pool is full it opens extra connections, so nothing fails.

## Behaviour to confirm, as built on purpose
- **Leads by link:** an RM can open and edit another RM's lead (`records.py:57`, `:389`). The plan's Review Focus #2 expected a refusal. The ruling "keep it exactly as Direct" is pinned in `tests/test_direct_writes.py:76-87` and `CLAUDE.md:272`.
- **Admin role:** a Direct admin is a Supply CRM admin, with every page and every flat (`people.py:47-50`). The copied Users page now makes that one click inside our app.
- **No auto-provisioning:** unknown emails are refused. New hires need "Add user" first, which sets them active (`direct/api/users.py:211-262`).
- **Deactivation is immediate:** Direct honours its 7-day token, Supply CRM doesn't. That's stricter, and fine.
- **Bare OH-ID links:** `/OHLND0001` on Supply CRM lands on our Home. Only `/direct/OHLND0001` opens the lead.

## What stays on Direct after the swap, and what that means
- **The dialer, Live Calls and Tickets did not move.** Direct's web service must keep running for them.
- **Live Calls still changes leads:** `live_calls.py mark_result` moves a lead to `follow_up`, or to `rejected` after 10 missed calls with no answer. So stages still change from the old app. The team note says only "Connected? Yes / No still saves".
- **When Direct's web service finally goes:** nothing updates `miss_count` or does the 10-miss auto-reject any more.
- **After `EDITS_MOVED`, the old app shows small errors.** Reads keep working.
  - Track Tasks posts assign-missing on open and shows a 410 toast to admins.
  - Saving a preset shows a toast.
  - Incoming-call acknowledgements fail silently.
- **The patch's coverage (checked by the reviewer):** it blocks every one of Direct's 37 write routes except the ones the cutover doc leaves open on purpose: sign-in, the webhooks, ingest, sync, tickets, the dialer and Live Calls.

## Verified OK
- **Backend copy:**
  - All `services/*.py` files are byte-identical, and so are `inventory/{__init__,bulk,lists,records}.py`.
  - The other API files differ only by the blueprint line and the planned ticket, forms-webhook and `_token_ok` edits.
  - The 16 config names resolve, the connection close/putback behaviour is identical, and all 34 modules import without opening a connection or starting a thread.
  - Dates come out RFC 822 and Decimals as numbers under `/api/direct`, as in Direct.
  - The 5 DB-free Direct test modules pass.
- **Routes:** apart from what the plan drops (dialer, Live Calls, tickets, forms-webhook, and Google sign-in replaced by ours), every route is present. Every frontend `/api/...` call has a matching backend route.
- **Jobs:**
  - Same functions, order and isolation; exit 1 if any fails, 0 when none is on.
  - The switch names match exactly across code, `render.yaml`, the cutover doc and the Direct patch.
  - Every `JOB_DIRECT_*` is off by default and `sync: false` in Render.
  - The patch applies cleanly to `5ac2347`.
- **Inbound addresses:**
  - Bonvoice webhook: GET and POST, and it refuses an empty secret.
  - AI-calls ingest: header or `?token=`, both payload shapes.
  - `sync/sheet` and `sync/oh-pricing`: `X-Sync-Token`, and `is_first_batch` defaults to true.
  - The doc's old and new Apps Script URLs match the scripts.
- **Sign-in and roles:**
  - The adapter reads the Direct row on every request and refuses inactive users.
  - `g.user` has exactly Direct's keys and types, with no admin bypass on the backend.
  - The 70 sign-in routes keep their byte-identical role lists. The 5 token-authed routes keep their own auth.
  - No Direct row means 403 and no sidebar section.
  - The frontend gates match Direct's `RequireAuth`, and meeting-app calls stay admin-only.
- **Frontend:**
  - `check-direct-copy.mjs` and `parity-direct.mjs` pass, and `npm run build` passes (only a chunk-size warning for the lazy-loaded map).
  - No raw `fetch` or `/api` hrefs, and every link points to `/direct/...`.
  - No polling of routes that weren't ported; only the two bells poll, and both exist.
  - `frontend/public` is byte-identical to Direct's, and the theme and storage keys don't collide.
