# Phase 3 review: is CP Inventory Portal's Submissions board fully in Supply CRM?

28 Dec 2026. A review of the Phase 3 port (Supply CRM's working tree, **uncommitted**) against CP Inventory Portal at `1a384fe`. That is the commit it was copied from, and still CP's latest. Every claim was checked in code bodies (queries, branches, decorators), not comments. Nothing in either repo was changed, apart from this file and the build's gitignored `frontend/dist/`.

**Left out on purpose** (plan, 28 Dec), so not reported as gaps:
- every CP screen except Submissions: Home, Users, Logs, Profile, "View as CP", and the partners' app;
- tickets;
- the partner APIs, which are copied but switched off;
- the known CP bugs, copied as they are (cutover §7).

## Verdict

**The Submissions board and every CP API are in place.**
- **Routes:** all 72 of CP's routes (tickets aside) are at `/api/cp/<same path>` with the same methods, and there are no extras. One more GET appears in CP's file, but it is commented out there too. Our own routes are unchanged.
- **Backend files:** 21 of CP's modules are copied.
  - Five are byte-identical.
  - Thirteen differ only by relative imports and the blueprint's name and prefix.
  - `admin.py` also has the three sync switches and the "View as CP" switch.
  - `config.py` and `auth.py` carry exactly the planned shim edits.
  - Nothing else differs.
- **Frontend files:** 53 in all: 41 identical, 5 edited (ticket cuts, portal wrappers, upload transport) and 7 shell.
  - The screen calls 24 API helpers, all of them staff or admin routes.
  - It has no in-app link outside `/cp`.
- **Checks:** all 18 test modules pass, the copy checks and the CSS check pass, and the build passes.

**Before it can go live:** commit it as one unit (1), and get both CP patches into CP (2).

---

## Must do

### 1. Commit the port as one unit
- **The state:** nothing is staged. 19 tracked files are modified and 96 are untracked (all of `backend/cp/`, `frontend/src/cp/`, the `test_cp_*` files, two scripts, four docs).
- **The trap:** tracked files already import the untracked ones:
  - `backend/app.py:18` (`from . import config, cp, direct`) and `:110` (`cp.register`);
  - `frontend/src/App.jsx:10` and `components/Layout.jsx:11-12`.
- **What breaks:** `git commit -a` ships those imports without the code they point to.
  - The web service fails at boot with an ImportError.
  - The Vercel build fails.
  - The cron only fails once a `JOB_CP_*` is set (`backend/jobs.py:32` imports `cp` lazily).
- `__pycache__/` is gitignored, so `git add backend/cp frontend/src/cp` picks up no `.pyc` files.

### 2. Neither CP-side patch is in CP yet
Both `docs/patches/cp-cutover.patch` and `docs/patches/cp-book-visit-block.patch` pass `git apply --check` against CP's HEAD (`1a384fe`), so neither has been applied.
- **Without `cp-cutover.patch` deployed on CP, Day 1 can't start.** No `JOB_<NAME>=0` does anything on CP, so turning a sync on here makes it run in both apps.
- `cp-book-visit-block.patch` is still open from Phase 1 (swap step 5). It can go in the same CP deploy.
- I checked the patch's `EDITS_MOVED` allow-list against every write in CP's `api.js` and the screen that calls it.
  - Every write made by a screen that stays in CP is still open: Users, "View as CP", tickets, sign-in, and everything the partners' app calls.
  - Everything it blocks either belongs to the moved board or has no caller.

---

## Should fix or decide

### 3. The new-listing alert mail reaches nobody, in CP and in our copy
- **Recipients:** `services_email.py:170-172` takes them from `channel_partners` rows with `role = 'rm'`, matched on city. It never reads `rms`.
- **Live check (read-only, 28 Dec):** the CP DB has **no `role='rm'` row at all**, active or not. Every alert is skipped with "No RM email … skipping alert".
- **The docs assume it sends.** Cutover step 1, and `render.yaml` ("REAL mail"), ask for CP's Gmail variables to be copied for this mail. Copying them changes nothing.
- **The link:** the mail body links to CP's old board, `https://cp-inventory-portal.vercel.app` (`services_email.py:108`).
- **Decide:** leave it dead (and drop the Gmail step), or fix it later in both apps (recipients from `rms`, and a link to Supply CRM).

### 4. Add three copied CP issues to the cutover's bug list (§7)
They are copied as they are, which is the decision, but §7 doesn't list them:
- **`public_id` numbering.**
  - The next number is read with `ORDER BY public_id DESC`, a text sort (`cp/public_id.py:73-78`). After `…9999` every new id would come out as `…10000` again.
  - The live maximum is OHLNC 4761 (OHLGHC 3515, OHLGC 2595), so this is far off.
  - Today's real risk is the one in the inventory doc §8: the lock covers only the latest row, and there is no unique index. Now both apps insert submissions: CP's partners, and our "Add inventory on behalf".
- **Relay key as a CP admin.** With `CP_PARTNER_API=1` and `RELAY_API_KEY` set, the relay-as-partner path (`cp/auth.py:363` → `_relay_user_or_none`) acts as any active `channel_partners` row. That includes the 6 admin rows, on every `@require_auth` route. The on-behalf relay route itself refuses admin rows.
- **The dead alert mail** (3).

### 5. Nit: `validate()` names CP's variables, not ours
`cp/config.py:119` reports a missing `DATABASE_URL` or `JWT_SECRET`, but on our side the variables are `CP_DB_URL` and `CPP_JWT_SECRET`. This only shows when the partner switch is turned on. The message points at the wrong variable, and "set `DATABASE_URL`" on our service would break Direct.

---

## Worth knowing (no change needed)
- **The syncs run more often than in CP.**
  - In CP, visit-completed and unit-details ran only when someone loaded the board.
  - Ours also run every 5 minutes from `supply-crm-cp-crons`.
  - So the Day 1 and Day 2 "looks like the days before" checks may show changes landing earlier, or in larger numbers. That is not a fault.
- **Unit-details can log a change twice.** If the cron and a board load run the unit-details sync at the same moment, both can write the same "Unit details synced …" timeline row.
  - The update itself isn't guarded (`cp/routes/admin.py:719` is keyed on id only).
  - CP has the same race between two people loading the board at once.
  - Status and visit-completed can't double up: their updates re-check the old status.
- **Our Supply Tracker mirror and CP's status sync agree.** The existing mirror (`services/cp_mirror.py`) and the ported status sync both write `submissions.status`. Their rules match line for line: the same final stage (Visit Cancelled), the same reason rules, and the same re-check of the old status. So neither undoes the other.

## Check on Render / Vercel (not visible in code)
- **Connections to the CP DB.**
  - Our web can hold up to 21 per worker: CP's read/write pool (10), our read-only pool (9) and the status-mirror writer (2).
  - With 2 workers that is 42, plus one-off connections when a pool is full (`db.py:137-141`), plus the cron.
  - CP's own web keeps its pool of 10 per process.
  - Check that `CP_DB_URL` is a pooled (`-pooler`) URL, or that the DB's limit leaves room.
- **Uploads through Vercel.** CP's staff photo uploads (up to 5 MB) now go browser → our Vercel `/api` rewrite → Render → Cloudinary. CP's frontend could call Render directly. Upload one ~5 MB photo once after deploy.
- The rest is already in the cutover doc: `CP_DB_URL` must be the read/write login, `VITE_CLOUDINARY_CLOUD_NAME` must be on Vercel, and CP staff need `@openhouse.in` emails.
  - On access: the only active non-partner `channel_partners` rows are the 6 admins (live, read-only). No legacy staff row signs in to CP's board but would be refused here.

---

## What is in place (checked)

**Backend**
- **Not copied:**
  - CP's `app.py`, `db.py` and `cron_sync_cp_status.py`, replaced by `cp/__init__.py`, `cp/db.py` and `cp/jobs.py`;
  - `routes/tickets.py`;
  - the gitignored `local_bypass.py`. Absent means no OTP dev bypass.
  - Also nine one-off scripts (`import_*`, `backfill_*`, the reports). They still run from CP's repo.
- **App-level hooks** (`cp/__init__.py`), each limited to `/api/cp/*`:
  - CP's origin guard;
  - the 110 MB body cap;
  - CP's JSON error answers (400 / 404 / 405 / 500);
  - Flask's default JSON (dates as RFC 822, Decimal as a string), as CP's app answers.
- **DB:** CP's code gets our pools.
  - Its own read/write pool (`cpapp`, CP's size, 10) is keyed apart from the read-only one, so a read-only session never leaks into it.
  - Dict rows, no autocommit (CP's transactions, `FOR UPDATE` and savepoints work as in CP), a ping on checkout, and rollback when a connection goes back.
  - Properties is read-only (CP only reads it). Inventory is the Direct DB, as CP's `INVENTORY_DATABASE_URL` is.
- **Sign-in:** `_staff_user` (`cp/auth.py:120`) builds the same payload CP's own login signs, field by field.
  - Role order: viewer, then manager, then rm.
  - It reads the live CP row on every request.
  - `who()` now uses the same `cp_user`, so a person `who` refuses is refused by CP's routes too.
  - CP-signed tokens and relay-as-partner are refused while the switch is off.
  - While `MEMBERS_READ_ONLY` is set, only Supply CRM admins can write.
- **Partner gate:**
  - Off, it answers 503 on all of `routes/submissions.py`, the OTP and phone sign-in, logout, `/my-rm` and `/rm-contacts`.
  - "View as CP" answers 503 too (`admin.py:3864`).
  - The staff screen uses none of these: `createSubmission` is only on Step1's partner branch.
- **Relay and sync:** they refuse with their key unset. The one exception is `/sync/collated-data`, which answers 200 with no write, as in CP (§7).
- **Turning the partner switch on:** start-up refuses without `OTP_ENABLED=true`, and without Kaleyra when OTP is on.
- **Jobs:**
  - The three syncs run in the board's order, each behind its own `JOB_CP_*` switch, on both the web (`admin.py:1166-1175`) and the cron.
  - A sync counts as failed when CP's code logged an error.
  - `python -m backend.jobs cp` with nothing on prints "no job enabled" and exits 0. I ran it.
  - The cron env (`CP_DB_URL`, `PROPERTIES_DB_URL`) is all the import needs: every setting has a default.

**Frontend**
- **Imports:** the import closure of CP's `Submissions.jsx` is complete. The only files not copied are:
  - the ticket files (cut, with no layout hole);
  - `DottedSurface`, which only CP's own sign-in curtain used.
- **API calls:**
  - The shell keeps CP's helper names, paths, bodies and cache rules.
  - Cache keys are the rewritten `/api/cp/...` address, so CP's cache reset only clears CP's entries.
  - CP's `Toast` is mounted, so its success toasts and "Update failed" toasts still show.
  - Preset save errors show inline.
- **Routes:** `/cp/submissions`, `/cp/:publicId` (same `OHL…C<digits>` rule as CP) and a `/cp/*` catch-all. The sidebar section shows only with a `cp_` page.
  - On the server, `access.can` and CP's routes both come down to "has a CP staff row". Our admins get no bypass.
- **CSS:**
  - Every one of `cp.css`'s 1,330 lines is under `.cp-scope`, and the build script's `--check` says the file is up to date.
  - None of its 24 `@keyframes` names clashes with ours.
  - The `data-theme` attribute and values match.
  - The only three portals (topbar Select/CSV, the multi-select menu, Add Inventory) each carry their own `.cp-scope`.
  - The page wrapper animates opacity only, so fixed-position modals stay on the viewport.
- **Browser storage:** CP's keys (`oh_user`, `oh_token`, `ohf:*`) don't collide with ours (`scrm_*`, `di_*`).

## What I ran
- **Tests,** on the localhost throwaway DB with outside HTTP patched (all `ok`):
  - `test_cp_copy`, `_routes`, `_contract`, `_whatsapp_removed`, `_fuzzy_match`, `_boot`, `_auth`, `_writes`, `_partner`, `_inbound`, `_home_trend`, `_select_all`, `_mirror`, `_behaviour`;
  - `test_jobs`, `test_access`, `test_people`, `test_auth`.
  - I read each module first: every DB test goes through `throwaway.use()`, which refuses any non-localhost host.
- **Checks:**
  - `node frontend/scripts/check-copy.mjs cp` and `… direct`: OK;
  - `node frontend/scripts/build-cp-css.mjs --check`: up to date;
  - `npm run build`: passes, with the CP screens as their own lazy chunks.
- **Route map:** our app's `/api/cp/*` rules compared with CP's decorators, read from its files (CP's app was not started).
- **`git apply --check`** of both patches in CP's repo.
- **Three read-only queries on the CP DB,** on a read-only session:
  - non-partner `channel_partners` rows by role;
  - `role='rm'` rows;
  - the highest `public_id` per city.
