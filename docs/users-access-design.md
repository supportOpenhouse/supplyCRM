# Users page and per-person access: design

28 Dec 2026. Written from the conversation with Sahaj. Lines marked **(my call)** are Claude's proposals, which he can still change.

## Why
Today, access in Supply CRM is set by blanket switches in code:
- `MEMBERS_READ_ONLY`: every RM and manager can look but not change anything;
- `DIRECT_ADMINS_ONLY`: only Direct admins see Direct Inventory;
- page lists hard-coded in `backend/services/access.py` (`PAGES`).

Sahaj wants one **Users page** where he can manage the people and decide, person by person, which pages each RM or manager sees, and whether each page is **read only** or **full**. Supply CRM is replacing Forms, the Tracker, Direct and CP, so this becomes the one place where access is set.

## Goals
- A Users page at `/users` (our page key `users`). It lists and edits the **Properties DB `users` table only** (the Forms users: 62 active).
- **Admins see everything, full, in every section.** Admin = Forms `is_admin` OR `is_super`. Today that's 12 people: the 9 Direct admins plus Manisha, Saransh and Shashank. This replaces "admin = Direct admin" (`people.is_admin`).
- **Managers and RMs: access set per person** (option 2 of 3; the user picked it). For each setting: hidden / read / full.
  - Manager = `is_manager` OR `is_top_manager`; RM = anyone else with a Forms row.
- **Settings, not raw pages** (Sahaj, 28 Dec):
  - **Home** is always on for everyone. It's not a setting, because it has nothing to edit.
  - **Supply Tracker** is ONE setting covering Supply Tracker (`units`), Visits, Price checks and Performance.
  - **Direct Inventory** and **CP Inventory** are one setting each.
  - The remaining admin pages (Match review, Approvals, CP payouts, Channel partners, Analytics, Logs, Team) are a setting each, hidden by default. **(my call)**
- **"Full" on Supply Tracker comes from the Forms role** (Sahaj, 28 Dec). In Supply CRM the old Tracker's user list (`dashboard_users`) is no longer read:
  - Full: an RM acts as a Tracker POC ("commenter": notes, follow-ups, their own flats), a manager as a Tracker manager, an admin as admin.
  - Read: look only (Tracker "viewer").
  - `tracker.role` / `tracker.may` take that role instead of the `dashboard_users` one. The old Tracker app keeps its own list until it is switched off.
- **Admin pages can be granted** (Sahaj): Match review, Approvals, CP payouts, Channel partners, Analytics, Logs and Team.
  - Granted, they show the same company-wide data admins see; there's no per-person filter on them.
  - **Team and Match review can only be granted Read**: Full on Team would let a manager widen their own team, and Match review merges flats for everyone.
- **Deactivating someone here ends all their Supply CRM access** (Sahaj). An inactive Forms row means they can't sign in, whatever Direct, CP or Tracker rows they have (`people.who` returns None).
- **Scope on the four Supply Tracker pages** (Sahaj): an RM sees their own, a manager sees their RMs', an admin sees all.
  - "Their RMs" = the names in the manager's Forms `managed_team`, the Tracker's rule.
  - Performance changes from managers-only and everyone's numbers to the same own / team / all scope.
- **Managers shown as Direct Inventory shows them** (Sahaj): on each RM, a "Managers" multi-select, so more than one can be chosen, like Direct's `manager_ids`.
  - Stored as Forms already stores it: saving adds or removes the RM's name in each chosen manager's `managed_team`.
  - That list is what Forms, the Tracker, TMD and our scope read. **(my call)**: one source of truth, and no new column for it.
  - The Team page keeps working on the same data.
- Read = they may open the page and every read behind it. Full = they may also save, through that page's own rules (the Tracker's `may`, CP's and Direct's own role checks still apply on top).

## Non-goals
- No edits to Direct `users`, CP `rms` / `channel_partners`, or the Tracker's `dashboard_users` from this page.
- No change in Forms', the Tracker's, CP's, Direct's or TMD's code.
- Managed teams stay on the Team page.
- No per-role rule table and no per-person exceptions layer (options 1 and 3, not picked).
- **(my call)** No hard delete. Deactivate instead (`is_active = false`): Forms' delete erases the row and with it the history that names the person.

## Anti-goals (would be a failure even if it works)
- An RM or manager getting a write they weren't given, through an API the page check doesn't cover.
- Locking out Forms, the Tracker or TMD: the role flags and `is_active` on this table drive those apps too.
- Anyone losing access on the day this ships without an admin choosing it. Defaults must equal today's behaviour.

## Constraints
- **The table is Forms' own.** Its flags also drive:
  - Forms itself: admin screens, `allowed_forms` = which forms a person fills;
  - the Tracker's manager scope;
  - TMD's mail CCs.

  The page shows one line saying so. Deactivating someone signs them out of Forms too.
- **Storage:** a new nullable column on Properties `users`, `supplycrm_access jsonb`.
  - Migration `005` on the **Properties DB**; the user runs it.
  - Checked in Forms (local checkout 4d4f226): `users` is read with `SELECT *` only in passport's session load; every other query lists its columns, and the INSERT lists its columns. So a new column is safe there. No `SELECT *` on `users` was found in TMD, the Tracker or Meetings.
- **Shape** `{"<setting>": "read" | "full"}`; settings: `tracker`, `direct`, `cp`, `match_review`, `approvals`, `payouts`, `partners`, `analytics`, `logs`, `team`.
  - A missing key = hidden.
  - `NULL` = never set = **the defaults** (`access.defaults`):
    - an RM has **Full on each dashboard they are an RM of** (Sahaj, later on 28 Dec: "make access of RMs per dashboard to be full for their respective dashboard"), by that app's own role: RM in Forms = Supply Tracker, in Direct = Direct Inventory, in CP = CP Inventory;
    - otherwise (managers, CP viewers, people with no row there): `tracker` read, `cp` read (still needs a CP staff row), `direct` hidden.
  - Saving a person writes their full map. **(my call)**
  - **Saved on production 28 Dec (Sahaj: "run migration to change RMs access too"):** the 46 active Forms RMs now have these defaults as their own map, so a later change of the defaults, or a new Direct / CP role, doesn't reach them: change them on the Users page. New RMs start at `NULL`.
- **What can be granted:** the settings above. `users` is never grantable: admins only.
  - Direct and CP are one setting each, because their APIs are shared across their screens. Inside Direct, Direct's own role still decides which Direct screens show and what they may do, as now (copied as is). The same goes for CP.
- **Section rows are still needed.** Direct screens need a Direct `users` row and CP screens need a CP staff row, because their copied code runs on that identity. Access can't create those rows.
  - **(my call)** An admin with no row in a section sees it **read only** under a stand-in admin identity of that section (CP: role admin, no `cp_id`; Direct: role admin, no `id`). Saving there needs a real row with their email.
  - Today no admin has a CP row, and the 6 CP admin rows have no email yet (a separate open question).
- **People with no Forms row** (a few CP-only and Direct-only staff) get the defaults: Full where they are an RM in Direct or CP, and the Supply Tracker to read. To set their access, add them on this page, which creates their Forms row. Forms then lets them sign in, with no forms to fill (`allowed_forms` empty). **(my call)**
- **Swap days change with this.** Phase 2's "set `DIRECT_ADMINS_ONLY` False" becomes "give Direct staff `direct: full` here". Phase 3's "lift `MEMBERS_READ_ONLY`" becomes "give CP staff `cp: full` here". `docs/phase2-cutover.md` and `docs/phase3-cutover.md` are updated with it. **(my call)**
- **Price checks through the old Tracker** (its `X-Supply-Ticket` calls) keep their own rules (`price_checks.access`, Forms roles) until the Tracker is switched off. This is a listed exception to "every write follows this page". **(my call)**
- **Managers in Direct, CP or the Tracker only** (no Forms manager flag) get the RM scope on the Supply Tracker pages, because the team comes from Forms `managed_team`. Make them managers here to change it. **(my call)**
- **"View as"** (super admin) shows the viewed person's access, and stays read only.

## Approaches considered
1. **One rule table by role.** A table of (role × page → read/full) in the Properties DB. Least to maintain, but everyone in a role is the same.
2. **Access per person (picked by Sahaj).** A map on each person's `users` row. The most flexible; about 60 people to set; adds one column to Forms' table.
3. **Role rules plus per-person exceptions.** The most to build; worth it only once exceptions pile up.

## The page
- **List:** name, email, phone, role (Admin / Top manager / Manager / RM), Forms "super user" badge, active, and a short access summary ("5 pages, 2 full").
  - Filters: search, role, active. They use the filter-box conventions and `styles.css` only.
  - Clicking a row opens a popup.
- **Popup:**
  - Forms' own fields, as Forms' user admin has them (`routes/auth.js` in openhouse-forms): name, phone, role (sets `is_admin`, `is_manager`, `is_top_manager`), `is_super`, `allowed_forms`, `can_assign`, `can_visit`, active.
  - For an RM, a "Managers" multi-select (Direct-style). For a manager, their RMs are shown, read from their `managed_team`.
  - For a manager or RM, the access grid: one row per setting, each Hidden / Read / Full. For an admin: "Everything, full".
- **Add user:** Forms' upsert rule (`ON CONFLICT (email)` brings back an inactive row). Email `@openhouse.in`.
- **Who may use it:** admins may open it read only. Only **Forms super users** may save (Forms' own rule `isSuperUser`: Ashish, Rajnish, Rupali Prasad, Sahaj Dureja, Saransh Khera), plus `config.SUPER_ADMINS`. **(my call)**
- **Saving:**
  - goes through `writes.update` / `writes.insert` with a guard on the values the editor saw (409 if someone changed them meanwhile);
  - logs to Properties `activity_logs` the way Forms' `logUserChange` does: action `user_created` / `user_updated`, category `user_mgmt`, details `{target_email, target_id, changes: {field: {old, new}}}`, dashboard `Supply CRM`;
  - never selects or returns `google_access_token` / `google_refresh_token`.

## Enforcement (replaces the switches)
- `access.level(p, page)` → `None | "read" | "full"`. Admin = full on everything; others = their map, or the defaults.
- `access.can(p, page)` = level is not None (plus the section-row rule for `direct_*` / `cp_*` screens).
- `/me` sends `pages` (as now) and `access` (page → level), so screens can disable actions on a read page. The `ReadOnly` wrapper becomes page-aware.
- **Our API:**
  - `require_page(page)`: a GET needs read; anything else needs full.
  - Every write route that isn't on `require_page` is mapped to the page it serves. For example notes, follow-ups, status, Tracker fields and boxes all serve `units`. The builder lists each one in the plan.
- **`/api/direct/*`:** level of `direct` (hidden = 403; read = GET only; full = writes, then Direct's own rules).
- **`/api/cp/*`:** level of `cp`, the same way. Relay, sync and partner paths are untouched.
- `MEMBERS_READ_ONLY` and `DIRECT_ADMINS_ONLY` are removed. The defaults reproduced them on the first day, except that admins are now the 12 Forms admins; RMs got Full by default later that day (see `NULL` above).

## Left to the builder
- The exact route → page map; the layout within `styles.css`; tests on the throwaway DB.
- How the stand-in identities are built in the Direct and CP auth bridges.
- Making `ReadOnly` page-aware.

## Sidebar: one "Inventory" section opening new tabs (Sahaj, 28 Dec; a separate change, BUILT 28 Dec)
- The sidebar section "Direct Inventory" becomes **Inventory**, with two entries: **CP Inventory** and **Direct Inventory**.
- Each opens in a **new browser tab** showing only that section's pages in the sidebar (Direct's pages, or CP's Submissions), like the old apps.
- An entry shows only to someone who may open a page of that section.

## Teams are part of the Users page (Sahaj, 28 Dec: "merge team view in users view"; BUILT 28 Dec)
- The page has a switch, **People / Teams**. Teams = one card per manager with their people; the separate Team page, its API (`api/team.py`) and the grantable setting `team` are gone. `/team` opens the Teams view.
- A team is saved as the field `team` of the manager (`PATCH /api/users/<id>`), with the same rules as everything else on the page: super users save, others look; a 409 when someone changed it meanwhile; logged as `user_updated`.
- The popup shows both sides: an RM's or manager's Managers, and a manager's, top manager's or admin's Team, each a multi-select.
- This replaces every mention of a Team page or a Team setting above.

## Shipping (built 28 Dec)
1. **Database first.** Run `backend/migrations/005_users_supplycrm_access.sql` on the Properties DB. Sign-in reads the new column on every request, so with the code live and the column missing nobody can sign in. The column alone changes nothing for anyone.
2. **Then deploy**, frontend and backend together. The frontend being live first is fine; the other way round, admins see actions greyed out until the new frontend is served.
3. **Then set people** on the Users page. Until someone is saved there, they keep the defaults (`NULL` above).

From that moment an inactive Forms row means no Supply CRM at all (4 people on 28 Dec: Naman Srivastava, Satish Kumar, Sony Sharma, Sushmita Roy).
**Rollback:** deploy the previous version. It ignores the column, which can stay.
