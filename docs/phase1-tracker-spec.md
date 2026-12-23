# Phase 1: Supply Closure Tracker porting spec (code-only)

Source: `Supply-Closure-Tracker/supply-dashboard` (local checkout, read 23 Dec 2026). Only code bodies were used; comments, `.md` files and CLAUDE.md were ignored. `new-view/` and `public/app.js` are dead and were skipped. Paths below are relative to `supply-dashboard/`.

## 0. Ground rules that apply to every write

- **One database.** `api/_db.js:3-8`: `getDB()` = `neon(process.env.DATABASE_URL)` = the Properties / Forms DB. Every table below (`properties`, `activity_logs`, `property_notes`, `legacy_edits`, `dashboard_users`, `access_requests`, `users`, `bug_reports`, `token_approval_reads`, `wa_interakt_id`, `cp_inventory_status`, `master_societies`) is in it. `getInventoryDB()` = `DIRECT_INVENTORY_DB_URL` (read-only, `oh_pricing`). `api/_submissions-db.js` = `SUBMISSIONS_DATABASE_URL` = CP portal DB (`submissions`).
- **No transactions anywhere.** The Neon HTTP driver runs every `sql\`...\`` as its own autocommit statement. Multi-statement actions (note + poc_comments_at, approval + note) can half-succeed.
- **"Fire-and-forget"** = the promise is not awaited before `res.status(...).json(...)`. On Vercel the function can be frozen after the response, so these writes can be lost without any error.
- **`timestamp_ist`** in every log = `new Date().toLocaleString("en-IN", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })`, i.e. `"23/12/2026, 14:05:09"`. Python equivalent: `datetime.now(IST).strftime("%d/%m/%Y, %H:%M:%S")`. Check a few live rows around midnight: some ICU builds print hour `24` with `hour12:false`.
- **`details`** is always passed as `JSON.stringify(obj)` (compact, no spaces; keys whose value is `undefined` are dropped). Into a jsonb column the key order stops mattering. Into a TEXT column (`legacy_edits.value`) the bytes do matter: in Python use `json.dumps(x, separators=(",", ":"), ensure_ascii=False)`.
- **`NOW()`** values are server-side and use the session time zone. `status_override_at`, `legacy_edits.updated_at` (TIMESTAMP, no tz per `scripts/legacy-edits-migration.sql`) and the other `*_at` columns therefore get naive UTC from Neon's default session. A psycopg port must keep the session at UTC (no `SET TIME ZONE 'Asia/Kolkata'`), or it will write different values.
- **ISO strings made in JS** (`new Date().toISOString()`) look like `2026-12-23T08:30:12.345Z` (milliseconds, `Z`). In Python: `datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")`.
- **The actor.** `requireAuth` (`api/_auth.js:64-79`) returns the JWT payload `{email, name, role, iat, exp}`, with `role` replaced by the live `dashboard_users.role` and `dbName` = live `dashboard_users.name`. `user.email` is lower-cased at login (`auth/login.js:20`). `user.name` = the **Google profile name** from login time, not the DB name. Which name goes into a log varies by endpoint (listed per item).
- **The `dashboard` column** is `'Supply Dashboard'` on every Tracker log row.

---

## 1. Notes

### 1a. List: `GET /api/notes?uid=X`
`api/notes.js:31-40`. Any logged-in role. **No visibility check**: any user can read any uid's thread.
```sql
SELECT id, kind, note_date, note, author_name, author_email, source, author_source, created_at, updated_at, attachment
FROM property_notes
WHERE uid = ${uid} AND deleted_at IS NULL
ORDER BY created_at, id
```
UI (`public/notes.js:223-262`): the thread loads when the row is expanded, and again whenever `p.notes.count` (from `/api/properties`) differs from the loaded length. Imported notes (`source='imported'`) show `note_date` (or "undated") plus an "imported" tag carrying `kind` and `author_source`. Dashboard notes show `created_at` in en-IN 24h format. When `updated_at` is set, "(edited)" is shown. Pipe tables written in markdown are drawn as tables. When the attachment's name equals the note text, the body is hidden. Images are drawn from the Cloudinary URL with `/upload/f_auto,q_auto,c_limit,w_600/` (and `w_1800` in the zoom view).

Row preview in the list (`api/properties.js:197-201`):
```sql
SELECT DISTINCT ON (uid) uid, note, author_name, created_at,
       count(*) OVER (PARTITION BY uid) AS count
FROM property_notes WHERE deleted_at IS NULL
ORDER BY uid, created_at DESC, id DESC
```
→ `p.notes = {count, note, author, at}`.

### 1b. Add: `POST /api/notes {uid, note, attachment?}`
`api/notes.js:42-82`.
- **Who:** `CAN_POST = ["admin","manager","commenter"]` (`:11`). Viewers get 403 `"Your role cannot add notes"`. **No visibility check.**
- **Attachment check** (`:15-20`): when `attachment` is set, `url` must start with `"https://res.cloudinary.com/" + process.env.CLOUDINARY_CLOUD_NAME + "/"`, otherwise 400 `"Invalid attachment"`. Stored as `{url, name: String(name||"file").slice(0,200), size: Number(size)||0, image: image===true}`. The server does not check file size; the browser stops at 10 MB (`public/notes.js:35`).
- `note = trim(body.note) || attachment.name`. 400 `"uid is required"` / `"Note is empty"`.
- `authorName = user.dbName || user.name || user.email`.
- Insert (awaited):
```sql
INSERT INTO property_notes (uid, note_date, note, author_email, author_name, source, attachment)
VALUES (${uid}, (NOW() AT TIME ZONE 'Asia/Kolkata')::date, ${note}, ${user.email}, ${authorName}, 'dashboard', ${attachment ? JSON.stringify(attachment) : null})
RETURNING id, kind, note_date, note, author_name, author_email, source, author_source, created_at, updated_at, attachment
```
  `kind` = NULL, `created_at` = column default, `note_date` = today's IST date.
- **poc_comments_at** (awaited, a separate statement after the insert), `:62-73`:
  - `pocTouch = user.role === "commenter"`.
  - LEGACY-* uid: only when `pocTouch`:
    ```sql
    INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES (${uid}, 'poc_comments', '', NOW())
    ON CONFLICT (uid, field) DO UPDATE SET updated_at = NOW()
    ```
    (A legacy POC who is not a commenter never moves it. The browser mirror at `public/notes.js:111` assumes they do, so the screen and the DB disagree until the next reload.)
  - Live uid:
    ```sql
    UPDATE properties SET poc_comments_at = NOW()
    WHERE uid = ${uid} AND (${pocTouch} OR LOWER(BTRIM(assigned_by)) = LOWER(BTRIM(${authorName})))
    ```
    **Who counts:** any commenter, on any lead; or any role (admin/manager included) whose `authorName` is **exactly** the lead's `assigned_by` after trim + lower-case. This is not the loose `matchesName`.
- **Log** (fire-and-forget, `:75-79`): `activity_logs (uid, action='note_added', category='comment', actor_email=user.email, actor_name=authorName, dashboard='Supply Dashboard')`, `details = {field:"notes", old:"", new:note, note_id:row.id, attachment:<url or omitted>, source:"supply_dashboard", timestamp_ist}`.
- Returns the inserted row.

### 1c. Upload ticket: `POST /api/note-upload`
`api/note-upload.js`. Same `CAN_POST`. 500 `"File uploads are not configured"` when `CLOUDINARY_CLOUD_NAME`/`CLOUDINARY_UPLOAD_PRESET` is missing. Returns `{url: "https://api.cloudinary.com/v1_1/<cloud>/auto/upload", fields: {upload_preset, folder: "supply-notes"}}`. The browser posts the file straight to Cloudinary (unsigned preset), then sends `{url: secure_url, name, size, image: resource_type==="image" && format!=="pdf"}` to `/api/notes` (`public/notes.js:53-65`). Nothing is written by this endpoint.

### 1d. Edit own note: `PATCH /api/notes {id, note}`
`api/notes.js:84-112`. Any role, viewers included (no `CAN_POST` check).
- 400 `"id is required"` / `"Note is empty"` (after trim).
- `SELECT uid, note, author_email FROM property_notes WHERE id = ${id} AND deleted_at IS NULL` → 404 `"Note not found"`.
- 403 `"You can only edit your own notes"` unless `author_email` is non-empty and equals the login email (case-insensitive). Imported notes have no email, so they can't be edited.
- Same text → re-select and return; nothing is written and nothing is logged.
- ```sql
  UPDATE property_notes SET note = ${note}, updated_at = NOW() WHERE id = ${id}
  RETURNING id, kind, note_date, note, author_name, author_email, source, author_source, created_at, updated_at, attachment
  ```
  `poc_comments_at` is NOT touched. The attachment can't be changed.
- Log (fire-and-forget): `action='note_edited', category='comment', actor_name = user.dbName || user.name || user.email`, `details = {field:"notes", old:cur.note, new:note, note_id, source:"supply_dashboard", timestamp_ist}`.
- No delete endpoint exists (`deleted_at` is only read).

### 1e. Where poc_comments_at is read
- Yellow "follow-up pending" row (`public/helpers.js:311-326`) and the WhatsApp cron (§10). The rule: latest follow-up date (IST) ≤ today (IST), AND (`poc_comments_at` is empty OR its IST date < the follow-up date). A comment on or after the follow-up day clears it.
- LEGACY rows get `pocCommentsAt` from `legacy_edits(field='poc_comments').updated_at` (`api/properties.js:254-278`).
- Other writers of `poc_comments_at`: `update.js` when field = `poc_comments` (§3, unused by the UI).

---

## 2. Follow-up dates

Storage: `properties.followup_dates` (jsonb array). LEGACY rows: `legacy_edits(uid, 'followup_dates')` (TEXT holding a JSON array). Entry = `{date, set_by, set_at}` in that key order. `date` = `"YYYY-MM-DD"` or `""` (cleared). `set_by` = `user.email`. `set_at` = `new Date().toISOString()`. **The latest entry is the last array element**, not the newest `set_at`.

### 2a. Single set / clear: `PATCH /api/update {uid, field:"followup_date", value}`
`api/update.js`. **Who:** commenter, manager, admin (`followup_date` ∈ COMMENT_FIELDS). Viewers get 403 `"Viewers cannot make edits"` (`:56-58`). **No visibility check, and the date format is not validated** (any string is stored).
- **The 8-second window happens twice:**
  1. Browser (`public/handlers.js:363-385`): every change waits 8 s (`setTimeout(..., 8000)`) and only the last value in that time is sent. Meanwhile a `pending` entry is shown.
  2. Server (`update.js:205-218` live, `:130-141` legacy): when the array's last entry has `set_at` < 8000 ms before now, **that entry is replaced** instead of a new one being appended. This applies whoever made the last entry, so a second user within 8 s overwrites the first user's entry.
- Live (`:197-220`): `SELECT followup_dates FROM properties WHERE uid = ${uid}` (a string is JSON.parsed; anything that isn't an array becomes `[]`), then
  ```sql
  UPDATE properties SET followup_dates = $1::jsonb WHERE uid = $2 RETURNING uid
  ```
  with `$1 = JSON.stringify(dates)`. No rows → 404 `"Property not found"`.
- Live log (fire-and-forget): `oldValue` is always `""` for this field (`:180`), so `shouldLog = "" !== (value||"")`. **Clearing a date on a live row writes no log.** Row: `action='followup_date_changed', category='date', actor_name = user.name || user.email` (Google name, not the DB name), `details={field:"followup_date", old:"", new:value||"", source:"supply_dashboard", timestamp_ist}`.
- LEGACY (`:121-157`): reads `SELECT value FROM legacy_edits WHERE uid = ${uid} AND field = 'followup_dates'`. **If the read fails, the error is swallowed and `dates = []`, so the write then replaces the whole history with one entry.** Then
  ```sql
  INSERT INTO legacy_edits (uid, field, value, updated_at)
  VALUES (${uid}, ${'followup_dates'}, ${JSON.stringify(dates)}, NOW())
  ON CONFLICT (uid, field) DO UPDATE SET value = ${JSON.stringify(dates)}, updated_at = NOW()
  ```
  The log is **always** written, clears included, with the same details shape (`old:""`).
- Response `{success:true, uid, field, value}`.

### 2b. Bulk: `POST /api/bulk-followup {uids[], date}`
`api/bulk-followup.js`. **Admin only** (`requireAdmin`). 400s: `"uids array is required"`, `"Max 50 uids per request"`, `"date must be YYYY-MM-DD"` (`/^\d{4}-\d{2}-\d{2}$/`). Non-string or empty uids are dropped. No visibility or existence check for LEGACY uids (an entry is created for any `LEGACY-*` string).
- One `entry = {date, set_by:user.email, set_at:new Date().toISOString()}` is shared by the whole request. **There is no 8-second replace.**
- Live (awaited):
  ```sql
  UPDATE properties
  SET followup_dates = COALESCE(followup_dates, '[]'::jsonb) || jsonb_build_array($1::jsonb)
  WHERE uid = ANY($2::text[])
  RETURNING uid
  ```
- LEGACY: per uid, the same read-then-upsert as 2a (append only). The same "read fails → history wiped" risk applies.
- Logs: one statement, awaited but with `.catch` (a failure is only printed to the console):
  ```sql
  INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, details, dashboard)
  SELECT u, 'followup_date_changed', 'date', $2, $3, $4::jsonb, 'Supply Dashboard'
  FROM unnest($1::text[]) AS u
  ```
  `$2 = user.email`, `$3 = user.name || user.email`, `$4 = {"field":"followup_date","old":"","new":date,"source":"supply_dashboard_bulk","timestamp_ist":...}`. Only uids that were actually updated get a row.
- Browser (`public/handlers.js:393-447`, `public/render.js:181-199`): admin only. Enabled only while a filter is on. Sends ALL currently filtered rows, 50 per request, after a confirm dialog that counts how many already have a date ("overwrite"). Stops at the first failing request (earlier requests stay applied).

### 2c. UI read
`public/render.js:356-377`: shows the latest entry's `date`. The tooltip lists history when there is more than one entry, and "N changes" is printed. Commenter/manager/admin get a date input; everyone else sees text. Filter buckets (`helpers.js:391-411`) are computed in **browser local time**, not IST.

---

## 3. Single-field edits through `PATCH /api/update`

`api/update.js`. Body `{uid, field, value}`. Permission check order (`:56-88`):
1. `role === "viewer"` → 403 `"Viewers cannot make edits"` (Rahool included, if he were a viewer).
2. `field ∈ ["property_score","price_score"]` → allowed only for `email === "rahool@openhouse.in"`, any role. Otherwise 403 `"Only Rahool can edit Property Score / Price Score"`. The role lists below are skipped.
3. Otherwise: `offer_price` and not admin → 403 `"Only admins can edit offer price"`. Commenter and field ∉ COMMENT_FIELDS → 403 `"Commenters can only edit comments and status"`. Manager and field ∉ MANAGER_FIELDS → 403 `"Managers can edit comments, status, and POC only"`.
4. field ∉ ALL_ALLOWED → 400 `"Invalid field: …"`.

| field | commenter | manager | admin | Rahool (non-viewer) | SQL (live) | log |
|---|---|---|---|---|---|---|
| `status_override` | ✓ | ✓ | ✓ | ✓ | §5 | status_changed |
| `offer_price` | ✗ | ✗ | ✓ | only if admin | `UPDATE properties SET offer_price = $1 WHERE uid = $2 RETURNING uid` | none |
| `supply_dash_brokerage` | ✓ | ✓ | ✓ | ✓ | `UPDATE properties SET supply_dash_brokerage = $1 WHERE uid = $2 RETURNING uid` | none |
| `followup_date` | ✓ | ✓ | ✓ | ✓ | §2 | followup_date_changed |
| `poc_comments` / `rahool_comments` / `prashant_comments` / `manager_comments` | ✓ | ✓ | ✓ | ✓ | `UPDATE properties SET ${field} = $1, ${field}_at = NOW() WHERE uid = $2 RETURNING uid` | comment_changed |
| `pricing_comments` | ✓ | ✓ | ✓ | ✓ | `UPDATE properties SET pricing_comments = $1, pricing_comments_at = NOW() WHERE uid = $2 RETURNING uid` | comment_changed |
| `assigned_by` (POC) | ✗ | ✓ | ✓ | n/a | `UPDATE properties SET assigned_by = $1 WHERE uid = $2 RETURNING uid` | poc_changed |
| `is_high_priority` | ✗ | ✗ | ✓ | n/a | `UPDATE properties SET is_high_priority = $1 WHERE uid = $2 RETURNING uid` ($1 = `value === true \|\| value === "true"`) | priority_changed |
| `property_score`, `price_score` | Rahool only | | | ✓ | `UPDATE properties SET ${field} = $1 WHERE uid = $2 RETURNING uid` | none |

- Every text value is written as `value || ""`, so a cleared field becomes `''`, never NULL. No values are validated (offer, brokerage and scores are free text).
- **No visibility check on any field.** A commenter can edit a lead they can't see.
- 0 rows → 404 `"Property not found"`.
- **Old value for the log** (`:179-185`): `sql(\`SELECT ${field} as val FROM properties WHERE uid = $1\`, [uid])`, run before the update. Errors are swallowed, leaving `""`.
- **Log rows** (fire-and-forget, `:43-47`, `:243-262`), only when `oldValue !== (value||"")`: `activity_logs(uid, action, category, actor_email=user.email, actor_name=user.name || user.email, details, 'Supply Dashboard')`.
  - `assigned_by`: action `poc_changed`, category `assignment`, details `{field:"poc", old, new, source:"supply_dashboard", timestamp_ist}`.
  - comments: action `comment_changed`, category `comment`, details `{field:"<poc|rahool|prashant|manager|pricing>_comments", old, new, …}`.
  - `is_high_priority`: logged when the boolean flips. Category `flag`, details `{flagged: <bool>, source:"supply_dashboard", timestamp_ist}` (no field/old/new).
- **LEGACY rows** (`:111-175`): every field (except `followup_date`, §2) is upserted as TEXT:
  ```sql
  INSERT INTO legacy_edits (uid, field, value, updated_at)
  VALUES (${uid}, ${field}, ${valueToStore}, NOW())
  ON CONFLICT (uid, field) DO UPDATE SET value = ${valueToStore}, updated_at = NOW()
  ```
  `valueToStore = value || ""`. For `is_high_priority`, `true` is stored as `'true'` and false as `''`. Old value = `SELECT value FROM legacy_edits WHERE uid = ${uid} AND field = ${field}`. The generic details shape `{field: meta.field, old, new: value||"", …}` is used for every logged field, priority included (`new` is then the boolean `true` or `""`).
- **Browser:**
  - Pricing comments: a textarea in the table for commenter/manager/admin. Saves 800 ms after the last keystroke (`api.js:122-126`). Shows `pricing_comments_at` as "time ago".
  - Offer: an input for admins only (`render.js:380-385`). Brokerage: an input for commenter/manager/admin. Both use the 800 ms debounce.
  - Scores: only in the expanded row. Inputs for rahool@ only. Deal Multiplier = `parseFloat(propertyScore) × parseFloat(priceScore)`, rounded to 2 dp, blank unless both are numbers (`helpers.js:155-161`).
  - Star: admins only, the first column. Optimistic; rolled back on error (`handlers.js:56-86`). The status filter `_priority_` adds every starred row whatever its status.
  - Change POC: expanded row, admin + manager (`render.js:449-470`). The dropdown = `/api/poc-options` ∪ every distinct `assignedBy` in the data. An empty choice is ignored in the browser.
- **The unused fields:** `poc_comments`, `rahool_comments`, `prashant_comments` and `manager_comments` are still writable through the API, but no live screen sends them (the comment boxes were replaced by Notes). `/api/properties` selects only their `*_at` columns, not the text. `logs.html:381` still has labels for them. Writing `poc_comments` through the API would also move `poc_comments_at` and clear the follow-up highlight. **Recommendation: do not port.**

### 3a. POC options: `GET /api/poc-options`
`api/poc-options.js`. Admin or manager, else 403 `"Access denied"`.
```sql
SELECT email, name FROM dashboard_users WHERE role IN ('commenter', 'manager')
```
→ `trim(name) || nameFromEmail(lower(email))`, de-duplicated, sorted with `localeCompare`. `nameFromEmail` (`_auth.js:52-62`) splits the local part on `.`, drops digits, capitalises each piece and joins with spaces (`"rahul.singh2@"` → `"Rahul Singh"`).

---

## 4. Team page: `GET|PATCH /api/admin/team`
`api/admin/team.js`. **Admin only** (`requireAuth` + `role !== "admin"` → 403 `"Access denied"`). This is not about `dashboard_users`: it reads and writes the Forms **`users.managed_team`**.

- **GET** (`:33-69`):
  ```sql
  SELECT u.name, u.email, u.managed_team
  FROM users u
  JOIN dashboard_users du ON LOWER(du.email) = LOWER(u.email)
  WHERE du.role = 'manager'
  ```
  Rows with an empty `name` are skipped. `employees = parseTeam(managed_team)` (array, or JSON string parsed; each name trimmed; empty ones dropped). Sorted by name. **Only Tracker managers are listed**: admins and commenters with a `managed_team` exist but never show here, even though visibility honours them.
  Candidates:
  ```sql
  SELECT DISTINCT u.name
  FROM users u
  LEFT JOIN dashboard_users du ON LOWER(du.email) = LOWER(u.email)
  WHERE u.name IS NOT NULL AND btrim(u.name) <> ''
    AND (du.role IS NULL OR du.role NOT IN ('manager', 'admin'))
  ORDER BY u.name
  ```
  (`users.is_active` is not checked.)
- **PATCH `{managerEmail, employee, action:"add"|"remove"}`** (`:71-105`): 400 when fields are missing. `SELECT role FROM dashboard_users WHERE LOWER(email) = ${target} LIMIT 1` must be `'manager'`, else 400 `"Target user is not a manager"`. `SELECT managed_team FROM users WHERE LOWER(email) = ${target} LIMIT 1`, else 404 `"Manager not found"`. Add appends when no name matches case-insensitively; remove filters case-insensitively. Then
  ```sql
  UPDATE users SET managed_team = ${JSON.stringify(team)} WHERE LOWER(email) = ${target}
  ```
  The value is a JSON **string** param (cast by Postgres to the column type). **No activity log at all.** The names are free text and are not checked against anything.
- **Effect:** `managed_team` feeds visibility (§9) in the Tracker, and in anything else that reads `users.managed_team` (Forms, price checks).

---

## 5. Status override

### 5a. Write: `PATCH /api/update {uid, field:"status_override", value}`
`api/update.js`. **Who:** commenter, manager, admin (Rahool too if not a viewer). **No visibility check. `value` is not validated**: any string is accepted, auto stages included.
- **Cancelled Post Token lock** (`:92-108`), only when `value !== "Cancelled Post Token"`:
  - LEGACY: `SELECT value FROM legacy_edits WHERE uid = ${uid} AND field = 'status_override'` → locked if the value is `'Cancelled Post Token'`. (A sheet row whose own status is CPT is not locked server-side; only the browser's getStatus locks it.)
  - Live: `SELECT status_override, is_token_refunded FROM properties WHERE uid = ${uid}` → locked if `is_token_refunded === true || status_override === 'Cancelled Post Token'`.
  - **If the lookup throws, it fails open** (`catch (e) {}`, `:104`) and the write goes ahead.
  - Locked → 403 `"This lead is Cancelled Post Token — its stage is locked and cannot be changed."`
- **Live write** (`:224-227`):
  ```sql
  UPDATE properties SET status_override = $1, status_override_at = NOW(), is_token_refunded = $2 WHERE uid = $3 RETURNING uid
  ```
  `$1 = value || ""`, `$2 = (value === "Cancelled Post Token")`. **Every status change rewrites `is_token_refunded`.** It is normally already false because of the lock, but when the lock lookup failed this clears a refund. `status_override_at` = `NOW()` (naive UTC in the column). `trg_cp_inventory_status` fires synchronously (status_override is one of its columns).
- **LEGACY write:** the generic legacy upsert (§3) with field `status_override`. Its `updated_at` becomes `statusOverrideAt` on read. `is_token_refunded` does not exist for legacy rows.
- **Log:** `status_changed`, category `status`, details `{field:"status", old:<old status_override>, new, source:"supply_dashboard", timestamp_ist}`. Fire-and-forget. Skipped when old === new.
- **No 8-second window.** The browser sends immediately (`handlers.js:301-318`). When the shown status is "Visit Cancelled", a confirm dialog comes first ("moves it out of Visit Cancelled…").
- **Choices in the UI** (`public/config.js:1-9`): `MANUAL_STATUSES` = ALL_STATUSES minus AUTO_STAGE_STATUSES = **`Dead - Legal`, `Dead - Not Interested`, `Dead - Sold`, `Duplicacy`, `Followup`, `Future Prospect`, `Negotiation`, `OH Rejected`, `Seller Rejected`**. "Cancelled Post Token" is in AUTO_STAGE_STATUSES, so **the UI can never set it**; only an API call (or another app) can. When the current status isn't manual, it is shown as an extra selected option. The dropdown is hidden for viewers and when the shown status is CPT (🔒 badge).

### 5b. Mirror to the CP portal: `syncOne(uid)`
`update.js:267-269`: called fire-and-forget after a **live** `status_override` write only (no other field, never for LEGACY). `api/_submissions-sync.js:8-25`:
```sql
SELECT supply_status, cp_status
FROM cp_inventory_status
WHERE uid = ${uid} AND valid_cp_id = true
```
No row → returns 0 (silent). Otherwise, on the CP DB:
```sql
UPDATE submissions
SET status = ${r.cp_status || ""}, status_reason = ${r.supply_status || ""}
WHERE forms_uid = ${uid}
RETURNING forms_uid
```
**Key** `submissions.forms_uid = properties.uid`. **Columns** `status` ← `cp_inventory_status.cp_status`, `status_reason` ← `cp_inventory_status.supply_status` (the trigger's copy, the one Supply CRM never reads for display; the mirror must still copy it byte-for-byte). NULL → `''`. Errors only go to `console.error`.

### 5c. Bulk mirror: `POST /api/admin/sync-submissions`
`api/admin/sync-submissions.js` + `_submissions-sync.js:30-65`. Admin only. A button in the admin panel ("One-time sync"). Reads `SELECT uid, supply_status, cp_status FROM cp_inventory_status WHERE valid_cp_id = true`, then in batches of 200:
```sql
UPDATE submissions s
SET status = v.status, status_reason = v.reason
FROM (VALUES ($1::text, $2::text, $3::text),($4, $5, $6),...) AS v(forms_uid, status, reason)
WHERE s.forms_uid = v.forms_uid
RETURNING s.forms_uid
```
Params per row: `uid, cp_status || "", supply_status || ""`. Returns `{eligible, matched}`. No log.

### 5d. The status shown: `getStatus` (`public/helpers.js:3-87`), copy exactly
```js
const STAGE_RANK = { "—":0, "Visit Scheduled":1, "Visit Completed":2, "Followup":3, "Future Prospect":3,
  "Negotiation":4, "Token Requested":5, "Token Transferred":6, "AMA Req":7, "AMA Signed":9, "Key Handover":10, "Listed":11 };
const TERMINAL_STATUSES = ["Dead - Legal","Dead - Sold","Dead - Not Interested","Cancelled Post Token","Duplicacy","OH Rejected","Seller Rejected"];

function getStage(p) {
  if (p.isTokenRefunded)              return 'Cancelled Post Token';
  if (p.listingSubmittedAt)           return 'Listed';
  if (p.finalSubmittedAt)             return 'Key Handover';
  if (p.cpBillSubmittedAt)            return 'AMA Signed';
  if (p.pendingRequestSubmittedAt)    return 'AMA Signed';
  if (p.amaSubmittedAt)               return 'AMA Req';
  if (p.tokenDealSubmittedAt)         return 'Token Transferred';
  if (p.tokenSubmittedAt)             return 'Token Requested';
  if (p.visitSubmittedAt)             return 'Visit Completed';
  if (p.scheduleSubmittedAt)          return 'Visit Scheduled';
  return '—';
}
function visitCancelledAt(p) { var vh = p.visitDateHistory; return (vh && typeof vh === "object" && vh.cancelled_on) || ""; }
function isVisitCancelled(p) {
  if (!p.isDead) return false;
  if (!p.statusOverride || !p.statusOverrideAt) return true;
  var cancelled = new Date(visitCancelledAt(p)).getTime();
  var overridden = new Date(p.statusOverrideAt).getTime();
  if (isNaN(overridden)) return true;
  if (isNaN(cancelled)) return false;
  return overridden <= cancelled;
}
function getStatus(p) {
  if (isVisitCancelled(p)) return 'Visit Cancelled';
  var autoStage = getStage(p);
  var manual = p.statusOverride || "";
  if (autoStage === "Cancelled Post Token" || manual === "Cancelled Post Token") return "Cancelled Post Token";
  if (!manual) return autoStage;
  if (TERMINAL_STATUSES.indexOf(manual) >= 0) return manual;
  var autoRank = STAGE_RANK[autoStage] || 0;
  var manualRank = STAGE_RANK[manual] || 0;
  return manualRank >= autoRank ? manual : autoStage;
}
```
Inputs (from `transformRow`, `api/properties.js:390-483`): `isTokenRefunded=is_token_refunded`, `listingSubmittedAt=listing_submitted_at`, `finalSubmittedAt=final_submitted_at`, `cpBillSubmittedAt=cp_bill_submitted_at`, `pendingRequestSubmittedAt=pending_request_submitted_at`, `amaSubmittedAt=ama_submitted_at`, `tokenDealSubmittedAt=token_deal_submitted_at`, `tokenSubmittedAt=token_submitted_at`, `visitSubmittedAt=visit_submitted_at`, `scheduleSubmittedAt=schedule_submitted_at`, `isDead=is_dead`, `statusOverride=status_override`, `statusOverrideAt=status_override_at`, `visitDateHistory=visit_date_history` (jsonb object). Points to note:
- `status_override_at` is naive UTC, so in JS `new Date("2026-12-23 08:00:00")` is read as **browser-local** time while `cancelled_on` carries its own offset. A port that compares in UTC can disagree with the Tracker by 5h30m near a cancellation. Decide which one to match.
- Statuses missing from STAGE_RANK and not terminal (none of the manual list) rank 0.
- LEGACY rows: `visitSubmittedAt` is the sheet's `"Yes"` or `""`, the rest are empty, `statusOverride` comes from the sheet, overridden by `legacy_edits`.

Timestamp under the status (`helpers.js:92-109`): `statusOverrideAt` when the shown status equals the manual one; otherwise the stage's `*_submitted_at` (AMA Signed = cpBill || pendingRequest; Visit Cancelled = cancelled_on || statusOverrideAt).

Tabs (`render.js:20`): Visit Scheduled, Visit Completed, Followup, Negotiation, Token Requested, Token Transferred, AMA Req, AMA Signed, Key Handover, Listed (plus the other statuses in a dropdown). Counts come from `getStatus` over all visible rows.

---

## 6. The boxes in the expanded row (non-legacy only)

### 6a. Mails timeline: `GET /api/token-thread?uid=X`
`api/token-thread.js`. Any role. **Visibility:** `canSeeProperty` (§9), else 403 `"Not your property"`. 404 when no such uid. Shown only when `hasMailThread = (txn_mgmt_thread_id IS NOT NULL OR email_thread_id IS NOT NULL)`.
```sql
SELECT uid, assigned_by, field_exec, token_requested_by, txn_mgmt_thread_id, email_thread_id
FROM properties WHERE uid = ${uid}
```
Threads, in order: `token` (col `txn_mgmt_thread_id`, log action `email_token_request`), then `deal` (col `email_thread_id`, action `email_deal_terms`). For each thread that has an id:
1. Mailbox order: (a) `SELECT actor_email FROM activity_logs WHERE uid = ${uid} AND action = ${t.action} AND actor_email IS NOT NULL AND actor_email <> '' ORDER BY created_at DESC LIMIT 1`; (b) `emailOfName(assigned_by)`; (c) `emailOfName(token_requested_by)`. `emailOfName` = `SELECT email FROM users WHERE LOWER(name) = LOWER(${name.trim()}) AND is_active = true LIMIT 1`. Lower-cased and de-duplicated.
2. For each mailbox, a service-account JWT: `GOOGLE_SERVICE_ACCOUNT_JSON`, RS256, header `kid = private_key_id`, `iss = client_email`, `sub = mailbox`, `aud = token_uri || https://oauth2.googleapis.com/token`, `scope = https://www.googleapis.com/auth/gmail.readonly`, valid 1 h. It is exchanged with `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`. The access token is cached per mailbox until 60 s before expiry. **A failed token exchange throws and fails the whole request (502); it does not move on to the next mailbox.**
3. `GET https://gmail.googleapis.com/gmail/v1/users/me/threads/{id}?format=full`. 404 → next mailbox. Any other non-2xx → throw (502 `"Couldn't load the mails: …"`). If no mailbox has it: `{found:false, reason:"Not found in the sender's mailbox (it may have been deleted)"}`. No id: `{found:false, reason:"Not sent yet"}`.
4. Message shape: `{from, to, cc, date (internalDate → ISO), subject, body, attachments[filenames], thread, threadLabel}`. Body = first text/plain part, else text/html stripped to text, else snippet. Every message after the first has its quoted reply removed (`On … wrote:` or a `>` block). Bodies are cut at 8000 chars + `"\n…"`.
5. All messages are sorted by date into one timeline. Response `{messages, threads}`. **Nothing is written.**

### 6b. Deal Terms & Bank: `GET /api/deal-terms?uid=X`
`api/deal-terms.js`. Any role + `canSeeProperty` (reads `SELECT uid, assigned_by, field_exec FROM properties WHERE uid = ${uid}`). 503 when `TMD_API_URL`/`TMD_SUPPLY_KEY` is missing. Calls `GET {TMD_API_URL}/api/supply/deal-terms?ohid={uid}` with headers `X-Supply-Key: TMD_SUPPLY_KEY`, `Accept: application/json`. TMD 404 → 404, other non-2xx → 502 with TMD's `error`. The body `{ohid, has_deal, terms:[{label,value,muted,note,hint}], bank:[…]}` is passed through unchanged. UI (`public/dealterms.js`): a list of terms, then **"Seller & Bank" rows (the seller's bank details)**. **The token approval block is drawn under this box** (`dealterms.js:52`). Nothing is written.

### 6c. Seller App: `GET|POST /api/seller-app`
`api/seller-app.js` + `api/_tmd.js`. **Who:** any role, viewers included, + `canSeeProperty` on `SELECT uid, assigned_by, field_exec FROM properties WHERE uid = ${uid}`. 503 when TMD isn't configured.
- **GET `?uid=X`** → `GET {base}/api/supply/seller-app?ohid={uid as given}` with `X-Supply-Key`. Passed through (`summary, last_seller_action, has_deal, on_app, on_app_since, ended, steps[], papers[], papers_error, not_copied[], kyc{co_owner,status,status_label,submitted_at,fix_reason,files[{id,label,filename}]}`).
- **GET `?uid=X&kyc=N`** → `kyc = String(parseInt(N,10) || "")` → `GET {base}/api/supply/seller-app/kyc-file?ohid={uid}&id={kyc}&viewer={user.email}`. TMD returns `{url}` (a short-lived link; TMD logs the open with `viewer`). The Tracker writes nothing for a KYC open. (Supply CRM decision D11: allow only the link.)
- **POST `{uid, slot, file_name, file_size}`**: start an upload. `ohid = String(p.uid).toUpperCase()`. `slot` ∈ UPLOAD_SLOTS = `sale_deed, builder_agreement, allotment_letter, parking_allotment, possession_letter, loan_statement, maintenance_bill, electricity_bill, property_tax, additional_documents, maintenance_proof, electricity_proof`, else 400 `"Unknown paper"`. `file = {file_name: String(...).slice(0,200), file_size: Number(...) || null}`.
  1. **Log first, awaited; if it fails, no ticket**: `activity_logs(uid=p.uid, action='seller_app_upload_started', category='seller_app', actor_email=user.email||"", actor_name=user.dbName||user.name||user.email||"", dashboard='Supply Dashboard')`, `details = {stage:"started", field:"seller_app_paper", slot, paper:PAPER_LABELS[slot], file_name, file_size, ohid, source:"supply_dashboard", timestamp_ist}`. On failure → 503 `"Couldn't record the upload in Logs, so it wasn't started. Try again."`
  2. Ticket (`_tmd.js:35-40`): `body = base64url(JSON.stringify({ohid, slot, by:user.email||"", name:actorName, exp}))`, `exp = floor(now/1000) + 600`. `ticket = body + "." + hex(HMAC_SHA256(TMD_SUPPLY_KEY, "tmd-supply-upload." + body))`. Key order: ohid, slot, by, name, exp.
  3. Response `{upload_url: base + "/api/supply/seller-app/papers/" + slot + "/files?ohid=" + ohid, ticket, expires_in_minutes: 10}`. The browser posts multipart `ticket` + `file` straight to TMD (PDF/JPG/PNG, ≤ 30 MB, after a confirm).
- **POST `{uid, receipt}`**: the upload went through. `verifyReceipt` (`_tmd.js:46-55`): `body.sig`, where `sig` must be 64 hex chars and timing-safe-equal to `HMAC_SHA256(key, "tmd-supply-receipt." + body)`. JSON `{ohid, slot, by, file_id, file_name, size, verified, at}` with numeric `at` within ±15 min. Also `r.ohid === ohid` and `lower(r.by) === lower(user.email)`, else 400 `"Not a valid upload receipt"`. Log (awaited): `action='seller_app_paper_uploaded'`, `details = {stage:"uploaded", field:"seller_app_paper", slot:r.slot, paper:PAPER_LABELS[r.slot]||r.slot, file_name:r.file_name, file_size:r.size, file_id:r.file_id, verified:!!r.verified, uploaded_at:new Date(r.at*1000).toISOString(), ohid, source, timestamp_ist}`. Failure → 500 `"The upload went through, but the tracker couldn't record it in Logs"`.
- **POST `{uid, slot, file_name, file_size, failed}`**: TMD refused it or the network dropped. Log `seller_app_upload_failed` with `{stage:"failed", field:"seller_app_paper", slot, paper, file_name, file_size, error:String(failed).slice(0,300), ohid, source, timestamp_ist}`. Awaited with `.catch` (a failure is swallowed). Always `{ok:true}`.
- `PAPER_LABELS`: sale_deed "Sale deed", builder_agreement "Builder agreement", allotment_letter "Allotment letter", parking_allotment "Parking allotment", possession_letter "Possession letter", loan_statement "Loan statement", maintenance_bill "Maintenance bill", electricity_bill "Electricity bill", property_tax "Property tax", additional_documents "Other papers", maintenance_proof "Maintenance proof", electricity_proof "Electricity proof".
- No TMD-side change is needed: reuse `TMD_API_URL` + the Tracker's `TMD_SUPPLY_KEY` (= TMD's `SUPPLY_TRACKER_KEY`). TMD labels the uploads as coming from the supply tracker.

---

## 7. LEGACY-* rows

- **Source** (`api/properties.js:4-48`): `fetch(process.env.LEGACY_SHEET_URL)` → `res.json()`. It must be a **JSON array** of row objects already keyed like the dashboard rows (`uid: "LEGACY-0001"`, `assignedBy`, `statusOverride`, …; shape of `scripts/convert-legacy.js:105-162`). It is not CSV parsing. Normalisation per row: `isLegacy:true`; `balconyDetails`, `documentsAvailable`, `furnishingDetails` JSON-parsed to arrays; `pocComments = pocComments || closureTeamComments || ""`; `managerComments = managerComments || demandTeamComments || ""`. In-memory cache for 5 min. On fetch error, a stale cache is used, else `require("./_legacy.json")` (**not in the repo**), else `[]`. With no `LEGACY_SHEET_URL` → `_legacy.json` or `[]`.
- **Edits** (`:190`, `:206-281`): `SELECT uid, field, value, updated_at FROM legacy_edits` (failure → `[]`, silent). Applied per `FIELD_TO_KEY` (status_override, offer_price, property_score, price_score, supply_dash_brokerage, pricing_comments, society_name→society, locality, tower_no→towerNo, unit_no→unitNo, configuration, demand_price, area_sqft, floor, source, exit_facing, first_name→ownerName, contact_no, assigned_by, field_exec, bathrooms, balconies, parking, furnishing, registry_status, occupancy_status, video_link, guaranteed_sale_price, performance_guarantee, initial_period, grace_period, outstanding_loan, bank_name_loan, exit_compass_image, balcony_details, followup_dates, is_high_priority). `balconyDetails`/`followupDates` are JSON-parsed (bad → `[]`). `isHighPriority = value === "true"`. Timestamps from `updated_at` (`COMMENT_TS_MAP`): poc_comments → pocCommentsAt, rahool/prashant/manager/pricing_comments → *At, status_override → statusOverrideAt.
- **Merge:** `[...liveRows (ORDER BY created_at DESC), ...legacyRows]`. Then the same notes, affordable, micro-market and OH price enrichment, and the same visibility filter (on the sheet's/edited `assignedBy`, and on `fieldExec`, which is empty for legacy).
- In the UI, legacy rows get no Mails, Seller App, Deal Terms or token line (`isLegacy` checks).
- Writers of `legacy_edits`: update.js (§3, §5), bulk-followup (§2b), notes POST (`poc_comments` timestamp), and admin/edit-property (unused, §8).

---

## 8. Lists and admin

### 8a. The main list: `GET /api/properties`
`api/properties.js:144-368`. Any role. In parallel: the live query (`:159-188`, columns as written there, `ORDER BY created_at DESC`), the legacy sheet, `legacy_edits`, `master_societies`, `oh_pricing`, the note summaries. Every one of them except the live query and the note summaries falls back silently on error. The visibility filter is in §9.

**Affordable / micro-market** (`:50-68`, `:293-299`): `SELECT society_name, affordable, micro_market FROM master_societies` (5-min cache). Key = `normSociety` = `trim().toLowerCase().replace(/\s+/g," ")` on `society_name`. `affordable = (affordable === true)`; no match → `false`, `microMarket ""`. Shown in the expanded row to **admin + manager only** (`render.js:466-469`). The Yes/No filter is open to all.

**OH price** (`:70-132`), Direct Inventory DB:
```sql
SELECT society, area_sqft, acq_price
FROM oh_pricing
WHERE acq_price IS NOT NULL AND area_sqft IS NOT NULL
```
Key `normSociety(society) + "|" + parseInt(area_sqft)`. When several rows share a key, the **max** `acq_price` is kept. Match = same normalised society + **exact** area (`Math.round(parseFloat(areaSqft))`). **BHK is ignored.** States: `no_match` (society has no priced areas), `no_area`, `match {price, area}`, `area_off {offBy = nearest |Δ|}`. Display (`helpers.js:186-210`): match → `Math.round(price/100000)` lakhs in green. Otherwise "Check Price" plus "no area"/"area off"/"no match". **This differs from Supply CRM's OH price rule** (Direct's: BHK + nearest within 50 sqft). Decide which rule the ported column follows.

**CSV export** (`public/api.js:40-79`, any role, current filtered rows). Columns in order: UID `uid`; Lead ID `leadId`; Date Added `scheduleSubmittedAt` (raw); Society; City; Location `locality`; Tower; Unit No.; Config; Ask (Lakhs) `demandPrice`; Area (Sqft); Floor; Source; CP Name `cpName`; Seller Name `ownerName`; Phone `contactNo`; **Status = `statusOverride || "New"`** (the raw override, NOT getStatus); Exit Facing; Balcony View = distinct `balconyDetails[].view` joined ", " or legacy `balconyView`; POC `assignedBy`; Offer Price; Property Score; Price Score; Deal Multiplier; Brokerage `supplyDashBrokerage`; Key Handover Date `keysHandoverDate` (raw `key_handover_date`); Internal Remarks `tokenRemarks`; Token Approval (`Approved`/`Rejected`/blank); Latest Note = `note + " — " + author + ", " + dd Mon yyyy`. Every value is double-quoted, `"` doubled, newlines turned into spaces. Rows joined with `\n`, no BOM. File `supply-closure-tracker-YYYY-MM-DD.csv` (UTC date).

**Priority requests** (`notifications.html`): `properties.direct_demand_priority` (boolean) is **read only**; the Tracker never writes it. The bell in the header counts visible rows with it. `/notifications.html` lists them from `/api/properties` (so visibility-filtered), with the columns UID (+lead id), Society, City, Location, Tower, Unit, Config, Ask, POC, **Status = raw `statusOverride`**, and "Open in tracker →" (`/?search=<uid>`, which clears filters and expands the row; `init.js:38-50`). Rows get the `direct-demand` highlight.

### 8b. Access requests
- `POST /api/auth/request-access {email, name, picture}` (`api/auth/request-access.js`), **no auth**, CORS `*`. If `SELECT id, status FROM access_requests WHERE LOWER(email) = ${lower} AND status = 'pending'` finds a row → `"Access request already pending"`. Else:
  ```sql
  INSERT INTO access_requests (email, name, picture, status)
  VALUES (${email.toLowerCase()}, ${name || ''}, ${picture || ''}, 'pending')
  ```
  The browser sends the `{email, name, picture}` that the login 403 returned. The server doesn't re-check them, so anyone can file a request for any email.
- `GET /api/admin/requests` (admin): `SELECT id, email, name, picture, status, created_at FROM access_requests ORDER BY CASE WHEN status='pending' THEN 0 ELSE 1 END, created_at DESC`.
- `PATCH /api/admin/requests {id, action}` (admin), `api/admin/requests.js:31-95`:
  - `approve`: `SELECT email, name FROM access_requests WHERE id = ${id}` (404 `"Request not found"`). `storedName = nameFromEmail(email) || name || ""`. Then
    ```sql
    INSERT INTO dashboard_users (email, name, role, added_by)
    VALUES (${email}, ${storedName}, 'viewer', ${admin.email})
    ON CONFLICT (email) DO NOTHING
    RETURNING email
    ```
    (`email` as stored, not re-lower-cased.) When a row was inserted, a log (fire-and-forget) `uid=lower(email), action='user_added', category='admin', actor_name=admin.name||admin.email`, `details={target_email, target_name:storedName, source:"access_request_approved", changes:{role:{old:null,new:"viewer"}}}`. Then `UPDATE access_requests SET status = 'approved', reviewed_by = ${admin.email}, reviewed_at = NOW() WHERE id = ${id}`. An existing user keeps their role.
  - **Any other action** (including typos) = reject: `UPDATE access_requests SET status = 'rejected', reviewed_by = ${admin.email}, reviewed_at = NOW() WHERE id = ${id}` + log `access_request_rejected`, `details={target_email, target_name, source:"access_request_rejected"}`.

### 8c. Users: `/api/admin/users` (admin only, `api/admin/users.js`)
- GET: `SELECT id, email, name, role, added_by, created_at FROM dashboard_users ORDER BY created_at DESC`.
- POST `{email, name?, role?}`: `normalizedEmail = lower(email)`. `storedName = trim(name) || nameFromEmail(normalizedEmail) || ""`. `newRole = role || "viewer"` (**not validated**). `SELECT role, name FROM dashboard_users WHERE email = ${normalizedEmail}` (**case-sensitive**). Then
  ```sql
  INSERT INTO dashboard_users (email, name, role, added_by)
  VALUES (${normalizedEmail}, ${storedName}, ${newRole}, ${admin.email})
  ON CONFLICT (email) DO UPDATE SET role = ${newRole}, name = ${storedName}
  ```
  then `UPDATE access_requests SET status = 'approved', reviewed_by = ${admin.email}, reviewed_at = NOW() WHERE LOWER(email) = ${normalizedEmail} AND status = 'pending'`. Log (fire-and-forget, category `admin`, uid = email): new user → `user_added` `{target_email, target_name, source:"manual", changes:{role:{old:null,new}}}`. Existing → `user_updated` `{target_email, changes:{role?, name?}}`, only when something changed.
  **The role dropdown (`handlers.js:205-213`) posts `{email, role}` without a name, so every role change also resets `name` to `nameFromEmail(email)`**, which can change what that person sees (§9) and is logged as a name change.
- DELETE `{email}`: 400 `"Cannot remove yourself"`. `SELECT role … WHERE email = ${target}` (case-sensitive), `DELETE FROM dashboard_users WHERE LOWER(email) = ${target}`. Log `user_removed` `{target_email, changes:{role:{old,new:null}}}`, written only when the case-sensitive select found the row.
- PATCH `{action:"force_logout_all"}`: `UPDATE dashboard_users SET force_logout_at = NOW()` (every row, the admin's own included). Log `uid='all', action='users_force_logout', category='admin'`, `details={source:"manual", scope:"all_users"}`. Any other action → 400 `"Unknown action"`. There is no per-user force logout.
- Roles offered in the UI: `viewer, commenter, manager, admin`.

### 8d. How sessions check force logout
`_auth.js:32-48` (every API call through `requireAuth`) and `auth/me.js:13-27`: `SELECT role, name, force_logout_at FROM dashboard_users WHERE LOWER(email) = …`. No row → 401 (cookie cleared). `force_logout_at` set and `jwt.iat < floor(force_logout_at/1000)` → 401 `"Session expired. Please log in again."`. A token issued in the same second survives. `requireAuth` treats a DB error as "user removed" (401). **`/api/auth/me` swallows DB errors and returns the JWT's role** (`me.js:30`).

### 8e. Bug reports: `/api/admin/bugs`
- POST (any logged-in role): `title` required (400 `"Title is required"`).
  ```sql
  INSERT INTO bug_reports (reported_by, title, description, steps_to_reproduce, severity, screenshot_url, page, browser_info, screen_size)
  VALUES (${user.email}, ${title.trim()}, ${description || ""}, ${steps_to_reproduce || ""}, ${severity || "medium"}, ${screenshot_url || ""}, ${page || ""}, ${browser_info || ""}, ${screen_size || ""})
  RETURNING id
  ```
  When `BUG_NOTIFY_WEBHOOK` is set, a fire-and-forget POST with JSON `{to:"saransh.khera@openhouse.in", subject:"[Bug #<id>] <title>", reported_by, title, screenshot:url||"None", browser, screen, timestamp:ISO}`. Errors are swallowed.
- GET (admin): `SELECT * FROM bug_reports ORDER BY CASE WHEN status = 'open' THEN 0 WHEN status = 'in_progress' THEN 1 ELSE 2 END, CASE WHEN severity = 'critical' THEN 0 WHEN severity = 'high' THEN 1 WHEN severity = 'medium' THEN 2 ELSE 3 END, created_at DESC`.
- PATCH (admin) `{id, status?, admin_notes?}`: `resolved`/`closed` → `UPDATE bug_reports SET status = ${status}, resolved_by = ${admin.email}, resolved_at = NOW() WHERE id = ${id}`; any other status → `SET status`. `admin_notes` → `UPDATE bug_reports SET admin_notes = ${admin_notes} WHERE id = ${id}`. The UI statuses are `open, in_progress, resolved, closed`. No log.

### 8f. Activity logs page: `GET /api/admin/activity-logs` (admin)
`mode=options` → DISTINCT action / category / actor_email / actor_name / dashboard. Otherwise filters `uid ILIKE %x%`, `action|category|actor_email|actor_name|dashboard = ANY(...)`, `created_at >= from`, `created_at < (to::date + 1 day)`, `ORDER BY created_at DESC LIMIT min(limit,2000)` (default 500). A non-numeric `limit` gives `LIMIT NaN` → 500. This covers every dashboard, not only the Tracker's.

### 8g. `PATCH /api/admin/edit-property` (unused)
Admin only. Live: whitelisted columns (`society_name … balcony_details`), `UPDATE properties SET … WHERE uid = $n RETURNING uid`. LEGACY: upserts **any** field name. **No log.** No live screen calls it: the "Edit Property" button links to `https://ohsupplyforms.onrender.com/admin?uid=…` (Supply Forms).

---

## 9. Auth and visibility

### 9a. Login: `POST /api/auth/login {credential}`
`api/auth/login.js`. CORS `*`.
- `fetch("https://oauth2.googleapis.com/tokeninfo?id_token=" + credential)`. Non-2xx → 401 `"Invalid Google token"`. **There is no `aud` check against `GOOGLE_CLIENT_ID`, and no `email_verified` / `hd` check**, so any valid Google ID token for an email on the list logs in.
- `SELECT email, role FROM dashboard_users WHERE LOWER(email) = ${email}`. None → 403 `{error:"Access not granted", email, name, picture, message}` (the page then offers "Request access").
- JWT HS256 `{email, name: google name || local part, role, iat: floor(now/1000)}`, `exp 7d`, secret `JWT_SECRET` **or the hard-coded fallback `"openhouse-dashboard-secret-change-me"`** (`_auth.js:3`).
- Cookie `oh_session=<jwt>; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800; Secure`. Logout (`/api/auth/logout`, any method) sets it to empty with `Max-Age=0`.
- `GET /api/auth/config` → `{googleClientId}`. This is the same `GOOGLE_CLIENT_ID` that TMD uses for its login.
- Nothing is logged for login or logout.

### 9b. Role per request
`requireAuth` re-reads `role` and `name` from `dashboard_users` on every call (§8d). Roles: `viewer` (read only), `commenter`, `manager`, `admin`. Email-based exceptions: `rahool@openhouse.in` (scores); `rahool@`, `prashant@`, `saransh.khera@openhouse.in` (token decisions); `sahaj.dureja@openhouse.in` (sees the "Test Sahaj" POC).

### 9c. The list filter: `/api/properties` (`api/properties.js:305-363`)
- `admin` → every row.
- Otherwise `ownName = trim(dashboard_users.name || nameFromEmail(email))`. `managedNames` = `SELECT managed_team FROM users WHERE LOWER(name) = ${ownName.toLowerCase()} LIMIT 1` (array or JSON string; names trimmed and lower-cased; errors swallowed → `[]`). **This is matched on the Forms `users.name`, not the email.**
- `overrides = ["test sahaj"]` only when the role ∈ {viewer, commenter, manager} and the email is `sahaj.dureja@openhouse.in`.
- No names at all → `[]`.
- A row is kept when `matchesName(lower(assignedBy), ownName)`, or `matchesName(lower(assignedBy), override)`, or, for any managed name, `matchesName(lower(assignedBy), n) || matchesName(lower(fieldExec), n)`.
- `matchesName(target, name)`: `target === name || target.includes(name)`, or with all whitespace removed `tns === nns || tns.includes(nns)`. **This is a substring match**: own name "aman" also matches POC "Ramandeep …", and "rahul" matches every Rahul.
- Own name matches POC only; team names match POC **or** field exec.

### 9d. `canSeeProperty` (`api/_people.js`), used by token-thread, deal-terms, seller-app and price-check
`whoIs` builds the same `ownName` / `managedNames`. `canSeeProperty(user, who, row)` = admin, or `matchesName(poc, ownName)`, or a managed name matching POC or field exec. **The difference from the list:** there is no "test sahaj" override, so Sahaj sees Test Sahaj rows in the list but gets 403 on their boxes. `isPocOrManager` (token attention) = POC only, own or managed, with no field-exec match.

### 9e. Where there is no visibility check (fail-open authorisation)
`PATCH /api/update` (every field), `GET/POST /api/notes`, `POST /api/token-approval {action:"read"}`, `bulk-followup` (admin only). Anyone allowed to edit can write to any uid by calling the API.

---

## 10. WhatsApp follow-up reminders (cron)

`api/cron/whatsapp-followups.js` + `vercel.json` crons: `?type=morning` at `30 4 * * *` (10:00 IST) and `?type=evening` at `30 12 * * *` (18:00 IST).
- **Auth:** 500 when `CRON_SECRET` is unset. `Authorization: Bearer <CRON_SECRET>` **or `?secret=<CRON_SECRET>`** in the query string, else 401.
- `type` ∈ {morning, evening}, else 400. Templates: morning `supply_tracker_auto_reminder`, evening `supply_tracker_pending_message`. `dry = 1|true`.
- **`?diag=1|true&phone=…[&name=&count=]`**: sends one template straight to `normalizePhone(phone)` (400 when the number is bad) with `bodyValues = [name||"TestUser", count||"1"]`. Recorded in `wa_interakt_id` with `uid`/`log_id` NULL. No activity_logs row.
- **Who is selected:**
  1. ```sql
     SELECT uid, assigned_by, followup_dates, poc_comments_at
     FROM properties
     WHERE assigned_by IS NOT NULL AND assigned_by != ''
     ```
     **No status filter**: dead, cancelled, sold and closed leads are reminded too.
  2. ```sql
     SELECT uid, field, value, updated_at
     FROM legacy_edits
     WHERE field IN ('followup_dates', 'poc_comments', 'assigned_by')
     ```
     LEGACY rows are built **only from legacy_edits** (`LEGACY-` uids). They need an edited `assigned_by`; the sheet's own POC is not used. `poc_comments_at = updated_at` of the `poc_comments` edit.
  3. Pending = the latest entry's `.date` is non-empty, `istDate(date) ≤ istDate(now)`, and NOT (`istDate(poc_comments_at) ≥ istDate(date)`). `istDate(v) = new Date(new Date(v).getTime() + 5.5h).toISOString().slice(0,10)`. For a plain `"YYYY-MM-DD"` that is the same date. For naive `poc_comments_at` values the driver's parsing decides.
  4. Grouped by `trim(assigned_by)` exactly, so case and spacing variants are separate groups. `?poc=Name` keeps one POC (case-insensitive equality).
- **Phone match:** `SELECT name, email, phone FROM users WHERE phone IS NOT NULL AND phone != ''` (**no `is_active` filter**). Maps: `phoneByName[lower(trim(name))]` (last row wins); `phoneByName[first word]` only when that key is still empty (first row wins); `phoneByEmail[lower(email)]`. Lookup: `phoneByName[lower(poc)] || phoneByName[first word of poc] || phoneByEmail[lower(poc)]`. So "Rahul" goes to whichever Rahul came first.
  - `normalizePhone`: digits only. 10 → prefix `91`. 12 starting with `91` → keep. 11 starting with `0` → `91` + rest. Anything else → skipped (`skipped_bad_phone`). No phone → `skipped_no_phone`.
- **Send** (not in dry run), per POC, one after another:
  1. Log first (awaited, returns its id or null): `activity_logs(uid = first uid, action='whatsapp_followup_reminder', category='whatsapp', actor_email='system@openhouse.in', actor_name='Auto Reminder Bot', dashboard='Supply Dashboard')`, `details = {template, type, poc, phone, count, uids:[…], recipients:[{name:poc, phone, ok:null}]}` (**no `timestamp_ist`, no `source`**).
  2. `POST https://api.interakt.ai/v1/public/message/`, header `Authorization: (INTERAKT_API_KEY starts with "Basic ") ? key : "Basic " + key`, body `{countryCode:"+91", phoneNumber:<10 digits>, callbackData:"supply_tracker_followup", type:"Template", template:{name, languageCode:"en", bodyValues:[pocName, String(count)]}}`. `pocName` is the trimmed `assigned_by` as stored.
  3. `wa_interakt_id` (fire-and-forget): `INSERT INTO wa_interakt_id (phone, result, id, template, uid, log_id) VALUES (${phone /*12-digit 91…*/}, ${body.result if boolean else null}, ${body.id as string or null}, ${templateName}, ${uid}, ${logId})`. `name` is left to the `trg_wa_fill_name` trigger. A network failure records `{error:"fetch_failed"}` → result/id NULL.
  4. `UPDATE activity_logs SET details = ${JSON.stringify(details)} WHERE id = ${logId}`, where details now has `recipients:[{name, phone, ok:send.ok}]` and `interakt_status: <http status>`. Errors swallowed.
- Response `{ok, type, template, total_followup_rows, poc_count, results:[{poc, phone, count, status: sent|failed|error|dry_run|skipped_*}]}`. There is no de-duplication: every manual `?secret=` call sends again.

---

## 11. Token approval (stays in the Tracker; listed only so we know what keeps running)

`api/token-approval.js`.
- **Reads:** `properties.token_submitted_at, token_approval, token_request_email_sent` (guards); `token_approval / _by / _at, society_name, tower_no, unit_no, assigned_by` (attention list); `token_approval_reads`; `property_notes` (for the remark: `note LIKE 'Token not approved: %'`, the latest per uid). The list's `tokenApproval*` and `tokenMailSent` come from `/api/properties`.
- **POST `{uid, decision, remark}`**: only `rahool@`, `prashant@`, `saransh.khera@openhouse.in`, else 403 `"Only Rahool, Prashant or Saransh can approve tokens"`. `decision ∈ {approved, not_approved}`; `not_approved` needs a remark. 404 / 400 `"No token has been requested on this property"` (no `token_submitted_at`) / 400 `"The token request mail has not been sent yet"` (`token_request_email_sent !== true`). **There is no "seen" / conflict check**: the latest click wins. Writes, with no transaction:
  ```sql
  UPDATE properties SET token_approval = ${decision}, token_approval_by = ${email},
         token_approval_at = NOW(), updated_at = NOW()
  WHERE uid = ${uid}
  RETURNING token_approval, token_approval_by, token_approval_at
  ```
  for not_approved also `INSERT INTO property_notes (uid, note_date, note, author_email, author_name, source) VALUES (${uid}, (NOW() AT TIME ZONE 'Asia/Kolkata')::date, ${"Token not approved: " + remark}, ${user.email}, ${actorName}, 'dashboard')`, then a fire-and-forget log `action='token_approved'|'token_not_approved', category='token_approval'`, `details={field:"token_approval", old, new, remark?, source:"supply_dashboard", timestamp_ist}`, `dashboard='Supply Dashboard'`. It does not touch `poc_comments_at`, and it sends no mail.
- **GET `?view=attention`**: the decided leads where the caller is POC or the POC's manager (`isPocOrManager`), unread since the latest decision:
  ```sql
  SELECT p.uid, p.society_name, p.tower_no, p.unit_no, p.assigned_by,
         p.token_approval, p.token_approval_by, p.token_approval_at
  FROM properties p
  LEFT JOIN token_approval_reads r ON r.uid = p.uid AND r.user_email = ${email}
  WHERE p.token_approval IS NOT NULL
    AND (r.read_at IS NULL OR r.read_at < p.token_approval_at)
  ORDER BY p.token_approval_at DESC
  ```
- **POST `{uid, action:"read"}`** (any role, no check that the uid exists): `INSERT INTO token_approval_reads (uid, user_email, read_at) VALUES (${uid}, ${email}, NOW()) ON CONFLICT (uid, user_email) DO UPDATE SET read_at = NOW()`.
- **Mails it sends:** none. TMD reads `properties.token_approval` itself.
- **What must stay alive in the Tracker for approvals:** `GET /api/auth/config`, `POST /api/auth/login`, `GET /api/auth/me`, `/api/auth/logout`, `/api/auth/request-access` + `/api/admin/requests` + `/api/admin/users` (so people can still get in), `GET /api/properties` (approvers find the lead; the attention/token line reads its fields), `GET/POST /api/token-approval`, `GET /api/deal-terms` (the approval block sits under that box and approvers read the terms first), `GET /api/token-thread` (the token mail in the same row), `GET /api/notes` (the rejection remark appears in the thread). The page itself (`public/*`) stays. No cron is needed for approvals.

---

## 12. Price-check screens

`api/price-check.js` (server proxy) + `public/pricecheck.js`. Env `SUPPLY_CRM_URL`, `SUPPLY_CRM_KEY`; 503 when either is missing. Every call except `/status` carries `X-Supply-Ticket` = `base64url(JSON {email, name: dbName||name||email, uid|null, exp: now+120s})` + `"." + hex HMAC_SHA256(SUPPLY_CRM_KEY, "supplycrm-price-check." + body)`. Supply CRM 401 → shown as 502 `"Supply CRM refused the key …"`. Network or JSON errors → 502 `"Couldn't reach Supply CRM"`.

| Tracker call | Supply CRM call |
|---|---|
| `GET /api/price-check` | `GET {CRM}/api/price-checks/status` with **`X-Supply-Key`** (not a ticket) → `{uid: check}`. Then the Tracker keeps the uids that `canSeeProperty` allows (`SELECT uid, assigned_by, field_exec FROM properties WHERE uid = ANY(…)`). `mine` = checks with `state==="open" && !shared_from && poc === users.name` (the caller's active Forms name), and `late` = those with `overdue`. |
| `GET ?list=1&queue=&page=` | `GET /api/price-checks?queue=todo\|unassigned\|done&page=N` (ticket, uid null) |
| `GET ?check=ID&uid=FLAT` | the Tracker first runs `canSeeProperty` on FLAT (403/404), then `GET /api/price-checks/ID` (ticket with uid) |
| `GET ?check=ID` | `GET /api/price-checks/ID` (ticket, uid null) |
| `GET ?check=ID&phone=&url=` | `GET /api/price-checks/ID/seen?phone=&url=` |
| `POST {check, action:"listing", …}` | `POST /api/price-checks/ID/listings`, or with `listing_id`, `PUT /api/price-checks/ID/listings/LID`. Body `{url, broker_name, broker_phone, area_sqft, asking_price, quoted_price (rupees = lakhs × 100000), best_towers, best_views, negatives, recent_deals, gist}` |
| `POST {check, action:"assign", user_id}` | `POST /api/price-checks/ID/assign` |
| `POST {check, action:"submit", psf_low, psf_high, confidence, reason}` | `POST /api/price-checks/ID/submit` |

The Tracker writes nothing for price checks. In Supply CRM this is already native; nothing to port.

---

## (a) Every Tracker endpoint and cron

| Endpoint / cron | Verdict | Reason |
|---|---|---|
| `GET /api/auth/config` | stays (approvals) | Tracker login for approvers |
| `POST /api/auth/login` | stays (approvals) | same; Supply CRM has its own sign-in |
| `GET /api/auth/me` | stays (approvals) | session check for the page |
| `* /api/auth/logout` | stays (approvals) | |
| `POST /api/auth/request-access` | stays (approvals) | new Tracker users still need a way in |
| `GET /api/properties` | port in Phase 1 (the list rules: getStatus, OH price/affordable, follow-up highlight, CSV) **and** stays (approvals) | approvers find leads here |
| `PATCH /api/update` | port in Phase 1 | status, POC, star, follow-up, pricing comments, offer, brokerage, scores. Turn it off in the Tracker at cutover, or both apps write the same columns |
| `POST /api/bulk-followup` | port in Phase 1 | admin bulk follow-up |
| `GET /api/notes` | port in Phase 1 **and** stays (approvals) | the rejection remark is a note |
| `POST/PATCH /api/notes` | port in Phase 1 | add / edit own note + poc_comments_at |
| `POST /api/note-upload` | port in Phase 1 | Cloudinary attachments |
| `GET /api/poc-options` | port in Phase 1 | Change POC list (its source, `dashboard_users`, is Tracker-only; Supply CRM needs its own rule) |
| `GET /api/token-thread` | port in Phase 1 **and** stays (approvals) | Mails box |
| `GET /api/deal-terms` | stays (approvals); port is a decision | the approval block sits under it; it shows the seller's bank rows (clashes with the no-bank rule) |
| `GET/POST /api/seller-app` | port in Phase 1 | Seller App box, KYC link only (D11), uploads + 3 logs |
| `GET/POST /api/token-approval` | stays (approvals) | Supply CRM does not approve tokens |
| `GET/POST /api/price-check` | no port (already native in Supply CRM); stays while the Tracker UI lives | proxy only |
| `GET/PATCH /api/admin/team` | port in Phase 1 | `users.managed_team` drives visibility everywhere |
| `GET/POST/DELETE/PATCH /api/admin/users` | stays (approvals) | Tracker logins; Supply CRM has its own users |
| `GET/PATCH /api/admin/requests` | stays (approvals) | |
| `GET /api/admin/activity-logs` | stays; already covered by Phase 0 Logs page | |
| `GET/POST/PATCH /api/admin/bugs` | stays / left behind | Tracker-only tooling (like tickets) |
| `POST /api/admin/sync-submissions` | drop (unused) | a one-time bulk mirror; the per-change mirror (5b) is what gets ported |
| `PATCH /api/admin/edit-property` | drop (unused) | no screen calls it; editing is in Supply Forms admin |
| cron `whatsapp-followups` morning `30 4 * * *` / evening `30 12 * * *` | port in Phase 1 | it reads the follow-ups we will write. Remove both `vercel.json` crons at the same moment we start ours, or POCs get every reminder twice |

## (b) Where a Tracker write can fail silently or fail open

| file:line | what happens |
|---|---|
| `api/_auth.js:3` | `JWT_SECRET` unset → a public hard-coded secret signs and accepts sessions (fail open) |
| `api/auth/login.js:16-20` | tokeninfo with no `aud` / `email_verified` check (fail open) |
| `api/auth/me.js:30` | DB error swallowed → the JWT's (possibly stale) role is returned (fail open) |
| `api/update.js:56-88` | no `canSeeProperty`: any non-viewer can write any uid (fail open) |
| `api/update.js:94-108` | `status_override` value never validated; the lock lookup `catch {}` → the write proceeds (fail open) and then `is_token_refunded = false` can clear a refund (`:225-227`) |
| `api/update.js:113-118`, `:179-185` | old-value read errors swallowed → `old:""` in the log, and spurious log rows |
| `api/update.js:43-47` | every field log is fire-and-forget (can be lost on Vercel freeze) |
| `api/update.js:180`, `:252` | clearing a live follow-up date writes no log (old is always `""`) |
| `api/update.js:121-129` | legacy follow-up read error → `dates=[]` → history overwritten |
| `api/update.js:205-218` | the 8 s replace overwrites another user's entry |
| `api/update.js:267-269` | CP mirror is fire-and-forget; `_submissions-sync.js:15` returns 0 silently when there is no `valid_cp_id` row; there is no retry and no record of a failed mirror |
| `api/bulk-followup.js:59-65` | same legacy read-error wipe as above |
| `api/bulk-followup.js:84` | bulk log failure only printed to the console |
| `api/notes.js:31-40`, `:42-50` | GET and POST have no visibility check (fail open) |
| `api/notes.js:53-73` | note insert and `poc_comments_at` update are separate; an update failure → 500 after the note was saved → the user resends → duplicate note |
| `api/notes.js:75-79`, `:105-109` | note logs fire-and-forget |
| `api/notes.js:18` | `CLOUDINARY_CLOUD_NAME` unset → the prefix contains `undefined` → every attachment refused |
| `api/notes.js:62-68` + `public/notes.js:111` | legacy POC note: the browser shows the follow-up cleared, the DB doesn't record it |
| `api/_people.js:16-18`, `api/properties.js:326-328` | `managed_team` lookup error → team rows hidden (fails closed, silently) |
| `api/properties.js:42-46`, `:191-195` | sheet / legacy_edits / master_societies / oh_pricing errors → legacy rows vanish or lose edits, affordable shows No, OH price shows "no match", with no error shown |
| `api/properties.js:333-337` vs `api/_people.js:42-48` | "test sahaj" visible in the list, but its boxes give 403 |
| `api/properties.js:343-349` | substring name match shows other people's leads (fail open) |
| `api/admin/users.js:39`, `:100` | case-sensitive `email =` lookups → wrong add/update log, or no remove log |
| `api/admin/users.js:34` + `public/handlers.js:205-210` | a role change silently resets `name` to the email-derived name (changes visibility) |
| `api/admin/users.js:35` | role not validated (any string can be stored) |
| `api/admin/users.js:5-8`, `api/admin/requests.js:4-7` | admin logs fire-and-forget |
| `api/admin/requests.js:49-54` | approving an existing user does nothing to their role, and the request is still marked approved |
| `api/admin/requests.js:76` | any non-"approve" action rejects |
| `api/admin/team.js:99` | `managed_team` written with no log at all |
| `api/admin/edit-property.js` | writes with no log (unused) |
| `api/admin/bugs.js:28-44` | webhook fire-and-forget, errors swallowed |
| `api/token-approval.js:89-101` | decision saved, then the note insert can fail → 500 but the decision stands with no remark |
| `api/token-approval.js:103-107` | approval log fire-and-forget |
| `api/token-approval.js:71-75` | read marks accepted for any uid string |
| `api/seller-app.js:73-77` | failure log swallowed |
| `api/token-thread.js:120` | a token-exchange error for one mailbox aborts the whole timeline (no fallback) |
| `api/cron/whatsapp-followups.js:12-24` | log insert failure → `logId=null` → the message is still sent, with no log |
| `api/cron/whatsapp-followups.js:42-53`, `:29-36` | `wa_interakt_id` insert and details update fire-and-forget / swallowed |
| `api/cron/whatsapp-followups.js:143-149` | the secret can be passed in the URL; no de-dupe, so a repeat call re-sends |
| `api/cron/whatsapp-followups.js:185-189` | no status filter: reminders for dead and closed leads |
| `api/cron/whatsapp-followups.js:262-273` | first-name fallback and no `is_active` filter → a reminder can reach the wrong person |
| `api/admin/activity-logs.js:44` | `limit=abc` → `LIMIT NaN` → 500 |
