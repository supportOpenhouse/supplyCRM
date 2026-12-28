# Users page and per-person access: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** one Users page in Supply CRM that edits the Properties DB `users` table and decides, per person, which settings are hidden, read or full, replacing the two blanket switches.

**Architecture:** each person's access is a jsonb map on their Forms row. `services/access.py` turns it into a level per page; `require_page` and the Direct / CP auth bridges enforce that level (GET needs read, anything else needs full). The Users page writes through `writes.py` and logs as Forms does.

**Tech Stack:** Flask, psycopg2, Postgres; React / Vite. No new packages.

**Spec:** `docs/users-access-design.md` (approved by Sahaj, 28 Dec 2026). It is the authority; this plan is its argument.

## Global Constraints
- Edit only the Properties DB `users` table from this feature. Never write Direct `users`, CP `rms` / `channel_partners` or `dashboard_users`.
- Never select or return `google_access_token` / `google_refresh_token`.
- Copied files (`backend/direct/`, `backend/cp/`, `frontend/src/direct/`, `frontend/src/cp/`) stay copies: change only the auth bridges (`backend/direct/api/auth.py`, `backend/cp/auth.py`), and pin any CP edit in `test_cp_copy.py`.
- Relay, sync, partner-token and `X-Supply-Ticket` paths keep their own rules.
- Tests: plain-assert modules on the throwaway Postgres (`python -m backend.tests.test_<name>`, ending `print("ok")`), outside HTTP blocked. Never write to a production DB. Baseline: all pass except `test_reminders`.
- On screen the person on a flat is "POC", never "Owner". Only `styles.css` classes; reuse `Toolbar`, `FilterModal`, `SearchableMultiSelect`, `SortHead`, `useModalExit`.
- No speculative fallbacks. No commits, no staging of the user's index.
- **The migration runs before the code is deployed**: `people.who` reads the new column on every request.

## Facts read on 28 Dec (live, read only)
- 12 Forms admins: 9 are Direct admins, Saransh is a Direct rm, Shashank a Direct manager, Manisha has no Direct row. None has a CP row.
- `managed_team` holds 13 names that match no active Forms user. They must survive every save.
- No duplicate emails or active names in Forms `users`.

## Review Focus
1. **Renaming someone.** Flats (`assigned_by`) and teams match on the name. Teams must follow the rename; a name another active person has is refused; the popup warns that flats stay under the old name. (Task 3, Task 4)
2. **Locking yourself out.** A super user can't turn off their own active, admin or super flag. (Task 3)
3. **Two people editing the same person.** The second save gets a 409 and nothing is saved. (Task 3)
4. **An admin with no row in Direct or CP.** Every read the screens make answers 200, every write 403, never a 500. (Task 2)
5. **Access cut while someone is working.** Their next request is a 403 and they stay signed in; a deactivated person gets 401 and is signed out. (Task 1)

## File Structure
| File | Responsibility |
|---|---|
| `backend/migrations/005_users_supplycrm_access.sql` | the column, on the Properties DB |
| `backend/services/people.py` | who someone is: Forms role, access map, inactive = nobody |
| `backend/services/access.py` | settings, levels, scope: the only place that knows the rules |
| `backend/api/auth.py` | enforces levels on our pages; `/me` sends them |
| `backend/direct/api/auth.py`, `backend/cp/auth.py` | enforce the section level; admin identities |
| `backend/services/users.py`, `backend/api/users.py` | the Users page's reads and saves |
| `frontend/src/pages/Users.jsx`, `frontend/src/components/ReadOnly.jsx` | the page; page-aware read-only wrapper |

---

### Task 1: Levels: who someone is and what they may open

**Files:**
- Create: `backend/migrations/005_users_supplycrm_access.sql`
- Modify: `backend/scripts/throwaway_db.sh` (apply 005 to `scrm_props`, next to 004), `backend/services/people.py`, `backend/services/access.py`, `backend/services/tracker.py:31-34`, `backend/services/performance.py`, `backend/api/performance.py`, `backend/api/price_checks.py:_access`, `backend/api/auth.py`, `backend/config.py`
- Test: `test_people`, `test_access`, `test_auth`, `test_performance`, `test_price_checks`, and the modules that set `config.MEMBERS_READ_ONLY = ""` (`test_status`, `test_notes`, `test_followups`, `test_tracker_fields`, `test_boxes`): seed people with Forms access instead of flipping the switch

**Interfaces (produces):**
- `people.who(email)`: `p["forms"]` gains `"is_super": bool` and `"access": dict | None` (the column). Returns `None` when the email has a Forms row and none of its rows is active. `people.everyone()` leaves those people out too.
- `people.is_admin(p) -> bool`: Forms `is_admin` or `is_super`.
- `access.SETTINGS: dict[str, dict]`: ordered `{key: {"label": str, "pages": tuple[str, ...], "max": "read" | "full"}}`.
  - `tracker` "Supply Tracker" (`units`, `visits`, `price_checks`, `performance`); `direct` "Direct Inventory" (all `direct_*`); `cp` "CP Inventory" (`cp_submissions`); then `match_review`, `approvals`, `payouts`, `partners`, `analytics`, `logs`, `team`, one page each.
  - `max` is `"read"` for `team` and `match_review`, else `"full"`.
- `access.DEFAULTS = {"tracker": "read", "cp": "read"}`.
- `access.granted(p, setting) -> None | "read" | "full"`: admin = `"full"`; otherwise the map (or `DEFAULTS` when the column is NULL), capped at `max`.
- `access.level(p, page) -> None | "read" | "full"`:
  - `home`: `"read"` for everyone. `users`: admins only, `"full"` when `forms.is_super` or the email is in `config.SUPER_ADMINS`, else `"read"`.
  - `direct_*`: `granted(p, "direct")`; a non-admin also needs a Direct row whose role opens that page (today's `direct:*` sets, kept). An admin with no Direct row: `"read"`.
  - `cp_submissions`: `granted(p, "cp")`; a non-admin also needs a CP staff row. An admin with no CP row: `"read"`.
- `access.can(p, page) = level is not None`; `access.pages(p) -> list[str]` as today; `access.levels(p) -> dict[str, str]` (page → level, for `/me`).
- `access.is_manager(p) -> bool`: Forms `is_manager` or `is_top_manager`.
- `config.READ_ONLY_TEXT = "READ ONLY FOR YOU AS OF NOW"`. `MEMBERS_READ_ONLY` and `DIRECT_ADMINS_ONLY` stay until Task 2 deletes them; nothing outside the two bridges reads them after this task.

**Rules this task pins:**
- `require_page(page)`: level `None` → 403 "You don't have access to this page"; a non-GET/HEAD/OPTIONS with level `"read"` → 403 `READ_ONLY_TEXT`. `require_auth` no longer blocks members' writes itself.
- `/me` user gains `"access": access.levels(p)`; `read_only` becomes `VIEWING_READ_ONLY` while viewing as someone, else `READ_ONLY_TEXT` (the text to show wherever a level is `"read"`).
- `tracker.role(p)`: admin → `"admin"`; `access.level(p, "units") != "full"` → `"viewer"`; `is_manager` → `"manager"`; else `"commenter"`. `dashboard_users` is no longer read for rights (`who()` still reads it: sign-in and names).
- `access.visible(p, flats)` returns `[]` when `granted(p, "tracker")` is `None`, so Home shows no flats to someone without Supply Tracker.
- Performance for a non-admin counts only records whose POC is in `access.forms_names(p)` (themselves and their team): totals, places and people. `svc.report` takes the names as a parameter; `None` = everyone.
- Price checks for someone signed in here: a non-admin's `boss` is `False` and `manager` is `access.is_manager(p)`, so a top manager sees their team's (and unassigned ones), not all. The ticket path is unchanged.

- [ ] **Step 1: Write the failing tests.** In `test_access`:
```python
def test_levels():
    rm = person(forms=forms(access=None))
    assert access.levels(rm) == {"home": "read", "units": "read", "visits": "read", "price_checks": "read", "performance": "read"}
    assert access.level(person(forms=forms(access={})), "units") is None               # saved, nothing given
    assert access.level(person(forms=forms(access={})), "home") == "read"              # always on
    m = person(forms=forms(access={"tracker": "full", "team": "full", "match_review": "full", "logs": "full"}))
    assert [access.level(m, k) for k in ("performance", "team", "match_review", "logs", "users")] == ["full", "read", "read", "full", None]
    a = person(forms=forms(is_admin=True, access={}))                                  # a map never limits an admin
    assert access.level(a, "payouts") == "full" and access.level(a, "users") == "read"
    assert access.level(a, "direct_users") == "read" and access.level(a, "cp_submissions") == "read"   # no rows there
    assert access.level(person(forms=forms(is_admin=True, is_super=True)), "users") == "full"
```
  Also: a non-admin with `direct: full` and a Direct rm row opens `direct_leads` and not `direct_users`; without a Direct row, nothing in Direct; `cp: full` without a CP row, nothing.
  In `test_people`: an inactive Forms row plus an active Direct, CP or Tracker row → `who()` is `None`, and they are not in `everyone()`; an inactive and an active row for one email → the active one.
  In `test_auth`: read level → GET 200 and POST 403 with `READ_ONLY_TEXT`; full → both pass; a map cut between two requests → 403, a deactivation → 401.
  In `test_performance`: an RM's report holds only their own records; a manager's holds their team's and their own; an admin's holds all.
- [ ] **Step 2: Run them, see them fail** (`test_access`, `test_people`, `test_auth`, `test_performance`).
- [ ] **Step 3: Write the migration** (`ALTER TABLE users ADD COLUMN IF NOT EXISTS supplycrm_access jsonb;` with `SET lock_timeout = '5s'`, and a header naming the Properties DB, the shape, and "run before deploying the code"), apply it in `throwaway_db.sh`, implement the interfaces above.
- [ ] **Step 4: Move the write-rule tests** off the switch by seeding Forms rows with a role and `supplycrm_access`.
- [ ] **Step 5: Run the whole backend suite.** Expected: all pass except `test_reminders`. CP and Direct modules still pass on the old switches.

### Task 2: Direct and CP follow the same levels

**Files:**
- Modify: `backend/direct/api/auth.py`, `backend/cp/auth.py`, `backend/config.py` (delete both switches), `docs/phase2-cutover.md`, `docs/phase3-cutover.md`
- Test: `test_direct_auth`, `test_direct_writes`, `test_direct_inbound`, `test_cp_auth`, `test_cp_writes`, `test_cp_partner`, `cp_conftest`, `test_cp_copy` (the pinned edit)

**Interfaces (consumes):** `people.who`, `people.is_admin`, `access.granted(p, "direct" | "cp")`, `config.READ_ONLY_TEXT`.

**Rules this task pins:**
- Both bridges: no person or `granted` is `None` → 403 with the section's own text ("No Direct Inventory access" / "No CP Inventory access"); a write with `"read"` → 403 `READ_ONLY_TEXT`; "view as" refusals stay as they are.
- Identity in a section:
  - a non-admin acts on their own row there, exactly as today; no row → the 403 above;
  - an admin with a row there acts on that row's id **with the role admin** (Saransh and Shashank in Direct);
  - an admin with no row gets a stand-in admin with no id (Direct: `id: None, role: "admin"`, empty areas; CP: `cp_id: None, role: "admin", is_admin: True`), and any write is a 403: `"To make changes here, your email needs a row in <Direct Inventory | CP Inventory>"`.
- `/api/direct/auth/me` and `/api/cp/me` answer 200 for a stand-in. If CP's copied `/me` can't, answer it in the bridge, not by editing the copied route.

- [ ] **Step 1: Write the failing tests.** For each section: hidden → 403 on GET; read → GET 200, write 403 `READ_ONLY_TEXT`; full → a write reaches the section's own rules (its own role refusal still applies); no row → 403; an admin with a non-admin row sees everything and writes under that row's id; an admin with no row.
- [ ] **Step 2: The stand-in sweep** (Review Focus 4): list every GET route under `/api/direct/` and `/api/cp/` that a copied screen calls (from `frontend/src/direct` and `frontend/src/cp`), call each as an admin with no row on seeded data, and assert 200 (or the route's own 404 for a missing record), never a 500.
- [ ] **Step 3: Run, see them fail; implement; delete `MEMBERS_READ_ONLY` and `DIRECT_ADMINS_ONLY`** and every remaining mention in code and tests.
- [ ] **Step 4: Update both cutover docs.** Phase 2: before swap day, give Direct staff Direct Inventory = Full on the Users page (adding anyone who has no Forms row). Phase 3: step 3's "lift `MEMBERS_READ_ONLY`" and its rollback line become "give CP staff CP Inventory = Full on the Users page" / "set them back to Read"; the smoke test and §7 wording follow. No mention of either switch is left.
- [ ] **Step 5: Whole backend suite**, plus `node frontend/scripts/check-copy.mjs direct` and `cp`.

### Task 3: The Users page's API

**Files:**
- Create: `backend/services/users.py`, `backend/api/users.py` (blueprint `/api/users`, registered in `backend/app.py`), `backend/tests/test_users.py`
- Modify: `backend/api/team.py` and `backend/api/tracker_fields.py:52-66` (who counts as a manager / a POC)
- Test: `test_team`, `test_tracker_fields`

**Interfaces:**
- Consumes: `access.SETTINGS`, `access.granted`, `require_page("users")`, `writes.run("props", fn)`, `writes.props_log`, `team.parse_team`.
- Produces, for Task 4:
  - `GET /api/users` → `{"people": [...], "settings": [{"key", "label", "max"}], "forms": [{"key", "label"}], "can_save": bool}`. A person: `{id, name, email, phone, role, is_super, is_active, allowed_forms, can_assign, can_visit, managers: [id], team: [name], access: {setting: level} | null, levels: {setting: level}}`. `role` is `"admin" | "top_manager" | "manager" | "rm"`; `access` is the raw column; `levels` is what they have now, defaults included.
  - `PATCH /api/users/<id>` body `{"changes": {...}, "seen": {...}}` → the saved person. Fields: `name, phone, role, is_super, is_active, allowed_forms, can_assign, can_visit, managers, access`. `seen` holds the value the editor was shown for each changed field.
  - `POST /api/users` body `{email, name, phone, role, managers, access, ...}` → the saved person.
  - Errors as `{"error": text}`: 400 invalid, 403, 404, 409.

**Rules this task pins:**
- Forms' own list of forms (key and label) comes from its user admin page in `../ohsupplyforms/openhouse-forms`; read it there, copy the list.
- Role change writes all three flags (`is_admin`, `is_top_manager`, `is_manager`), exactly one true, or none for an RM. An unchanged role leaves the flags alone. `is_super` is its own field.
- `managers` = the managers whose `managed_team` holds this person's name (trimmed, any case). Saving adds or removes only this person's name in the chosen managers' rows and keeps every other name and the order.
- A manager = an active Forms user with `is_manager` or `is_top_manager`, or with a non-empty `managed_team` (four admins have teams). `team.py` uses the same rule for its list and its save check instead of `dashboard_users`.
- POC options (`/poc-options`) = active Forms users who aren't admins, instead of `dashboard_users` commenters and managers. After this nothing in `backend/` reads `dashboard_users` except `people.py`.
- `access`: only keys in `SETTINGS`, only `"read"` / `"full"`, never above `max`; anything else is a 400. Saved as the full map. Not accepted for an admin.
- Name: required, trimmed; a name another active person has (any case) is a 409. A rename changes the name in every `managed_team` in the same transaction.
- Add: email lower-cased, must end `@` + `config.ALLOWED_EMAIL_DOMAIN`. An inactive row for that email is brought back with the new values; an active one is a 409 "already here".
- You can't turn off your own `is_active` or `is_super`, or change your own role: 400.
- One transaction per save, rows locked, `seen` compared with the locked row: a difference is a 409 "Someone has just changed this person. Reload to see it", nothing saved.
- Log per save, as Forms' `logUserChange`: uid NULL, action `user_created` / `user_updated`, category `user_mgmt`, details `{"target_email", "target_id", "changes": {field: {"old", "new"}}}`, dashboard `Supply CRM`. A save that changes nothing writes and logs nothing.

- [ ] **Step 1: Write the failing tests**, one per rule above. Include: a team name that matches nobody survives a managers save; the response and the SQL never hold a `google_` column; an admin who isn't a super user gets 200 on GET and 403 `READ_ONLY_TEXT` on PATCH; a manager or RM gets 403 on GET.
- [ ] **Step 2: Run, see them fail; implement; run again.**
- [ ] **Step 3: Whole backend suite.**

### Task 4: The Users page and page-aware read-only

**Files:**
- Create: `frontend/src/pages/Users.jsx`
- Modify: `frontend/src/components/ReadOnly.jsx`, its call sites (`components/units/UnitDropdown.jsx`, `Notes.jsx`, `Boxes.jsx`, `pages/PriceChecks.jsx`), `frontend/src/contexts/AuthContext.jsx` (`canOpen`), `frontend/src/App.jsx`, `frontend/src/components/Layout.jsx`, `frontend/src/pages/Profile.jsx` if it names the old rules, `frontend/src/styles.css`, `backend/scripts/seed_staging.py`

**Interfaces (consumes):** Task 3's API; `/me`'s `pages`, `access`, `read_only`, `viewing_as`.

**Rules this task pins:**
- `canOpen(user, page) = user.pages.includes(page)`: the server already gives admins everything.
- `lookOnly(user, page) -> string`: `user.read_only` when viewing as someone or `user.access[page] !== 'full'`, else `''`. `<ReadOnly page="units">` uses it; so does the Notes edit button. Actions wrapped: units = `units`, price checks = `price_checks`. Match review and Team actions are wrapped too (`match_review`, `team`), because they can now be granted Read.
- Sidebar: "Users" next to Team, page key `users`, route `/users`, title "Users".
- The list: Name, Email, Phone, Role, Managers, Access, Active. Filters: search, role, active (default: active only). Table rules as the other pages (`un-table`, one line, `SlideText`). Access reads "Everything" for an admin, else e.g. "3 pages, 1 full"; "Default" when `access` is null.
- One line above the table: "This is Forms' own user list. Role and Active also apply in Forms, the Tracker and Transaction Management."
- A row opens a popup (add uses the same one):
  - name, phone, email (fixed once added), role, Managers multi-select (RMs and managers; not themselves), a manager's team as text, `is_super`, allowed forms, can assign, can visit, active;
  - the access grid: one row per setting, Hidden / Read / Full (no Full where `max` is read); for an admin, "Everything, full";
  - changing the name shows: "Flats are matched by name. Flats already under the old name will stay there.";
  - turning Active off shows: "They will lose Supply CRM and Forms.";
  - Save sends only changed fields with `seen`. Without `can_save` the popup is read only.
- Seed staging with a Forms super user (the dev-login person), a plain admin, two managers sharing one RM, an RM on defaults, one with a saved map, one inactive.

- [ ] **Step 1: Build it.** `npm run build` passes.
- [ ] **Step 2: Browser pass on local staging** (throwaway DBs, own ports; the user's servers on 5070 and 5174 are left alone), with screenshots looked at in light and dark:
  - change an RM's access, then "view as" them: sidebar, read-only buttons and a full page behave as set;
  - pick two managers for one RM, reload, both are there; the managers' teams show the RM;
  - rename, deactivate, add, bring back an inactive person; a 409 shows its text;
  - as a plain admin the page is read only; as an RM it is absent and `/users` redirects;
  - an admin with no Direct or CP row opens both sections and their screens load;
  - no console errors.
- [ ] **Step 3: Whole backend suite, both copy checks, `build-cp-css.mjs --check`, build.**
