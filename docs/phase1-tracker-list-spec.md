# Supply Closure Tracker: main list screen, exact spec (from code, Dec 23 2026)

Source: `Supply-Closure-Tracker/supply-dashboard/public/` (loaded by `index.html:15-27`: config, helpers, notes, tokenapproval, sellerapp, dealterms, pricecheck, api, render, overlays, handlers, admin, init). `app.js` and `new-view/` are not loaded and were ignored. Judged by code only; comments and docs ignored.
Short names below: `R` = render.js, `H` = helpers.js, `C` = config.js, `HD` = handlers.js, `I` = init.js, `A` = api.js, `T` = tokenapproval.js, `P` = pricecheck.js, `O` = overlays.js, `N` = notes.js, `S` = sellerapp.js, `D` = dealterms.js, `CSS` = styles.css, `API` = `api/properties.js`.

Strings in `code` are verbatim.

---

## 1. Page title, header, nav

- Browser title: `Supply Closure Tracker - Openhouse` (index.html:6). Loading text: `Loading dashboard...` (index.html:12).
- Load failure: `Failed to load data. Check your API connection.` + error message (I:58).
- Header left (R:28): logo, then `Supply Closure Tracker` and the subline `All Cities · {N} Properties`. N = all rows the user can see (`DATA.length`), not the filtered count. The text says "All Cities" whatever the city filter is.
- There is **no nav menu**. The right side of the header is a user bar (R:31-51), left to right:
  1. The user's name, else email (R:32).
  2. Token-attention icon, an SVG "!" in a circle with a red count when there is something (T:230-235). Tooltip `Token approvals needing your attention`. It opens a popup titled `Token approvals`, empty text `Nothing needs your attention`, and a `Mark read` button on each item (T:245-256).
  3. `Price checks` button, with a bold count when price checks are assigned to you. It turns red (`late`) when one is overdue. Tooltip `Price checks assigned to you` (P:52-56).
  4. Bell button: `🔔` when any row has `directDemandPriority`, else `🔕`, with a red count badge. Tooltip `Direct Demand priority requests`. It opens `/notifications.html` in a new tab (R:39-42).
  5. Admin only: `Logs` (opens `/logs.html`, R:45) and `Manage Users`, with a badge counting pending access requests (R:46-48).
  6. `Logout` (R:50).
- A floating `🐛 Report Bug` button is shown to everyone (O ~237).
- Toolbar right side (R:195-203): `{n} results · Page {p}/{max(pages,1)}`, then the last-refresh time (`hh:mm`, en-IN, A:25), then `Reset columns` (only when a custom column order is saved; tooltip `Restore the default column order`), then `↻` (refresh; it reads `Refreshing...` while running, A:83), then admin only `⤓ CSV` (tooltip `Download CSV`).
- The page polls silently every 30 s. It pauses while the user is typing or has unsaved edits, while a modal is open, or while the tab is hidden (I:62-141).

## 2. Status tabs

- Tabs, in this order (R:20, R:55-58): `Visit Scheduled`, `Visit Completed`, `Followup`, `Negotiation`, `Token Requested`, `Token Transferred`, `AMA Req`, `AMA Signed`, `Key Handover`, `Listed`.
- Each tab reads `{Status} {count}`, with the count in bold. The count is `getCounts()` = the number of rows per `getStatus`, over **all visible data**. It ignores every other filter (H:439-443).
- The tabs are **multi-toggle**. A click adds or removes that status in `state.statusFilter` (HD:2-7). They share that array with the Status multi-select below, so a tab is lit when its status is picked in either place. No tab is on by default (`statusFilter: []` = all statuses, C:51). There is no "All" tab.
- Turning `Token Requested` off also clears the token sub-filter (HD:4).
- **Token Requested sub-tabs**. These only show while `Token Requested` is in the status filter (T:57-72). The row is labelled `Token Requested:` (uppercased by CSS, CSS:12), then `Approved {n}`, `Rejected {n}`, `Pending {n}` (values `approved` / `not_approved` / `pending`, T:54).
  - The counts cover rows whose status is Token Requested, grouped by `tokenApprovalBucket` (T:48-52): `""` when the lead is legacy or has no `tokenSubmittedAt`, or when it has no decision and `tokenMailSent === false`. Otherwise it is the decision, else `pending`. A row in the `""` bucket shows under the tab but under none of the three sub-tabs.
  - Clicking a sub-tab selects it. Clicking it again clears it (T:75-79).
  - Matching (H:364-365): only rows whose status is Token Requested are narrowed, and starred rows that came in through `_priority_` are not narrowed.
- **There is no "more statuses" dropdown on the tab row.** The other statuses are reached through the `All Status` multi-select in the filter bar (§3). `_priority_` lives there too, as `★ Marked Priority`.
- Every status `getStatus` can return (H:66-87, C:1, H:42): the 19 in `ALL_STATUSES` (C:1), plus `—` (U+2014) for a row with no stage:
  `AMA Req`, `AMA Signed`, `Cancelled Post Token`, `Dead - Legal`, `Dead - Not Interested`, `Dead - Sold`, `Duplicacy`, `Followup`, `Future Prospect`, `Key Handover`, `Listed`, `Negotiation`, `OH Rejected`, `Seller Rejected`, `Token Requested`, `Token Transferred`, `Visit Cancelled`, `Visit Completed`, `Visit Scheduled`.
  - Auto stage (H:31-43), first match wins: `isTokenRefunded` → Cancelled Post Token, `listingSubmittedAt` → Listed, `finalSubmittedAt` → Key Handover, `cpBillSubmittedAt` or `pendingRequestSubmittedAt` → AMA Signed, `amaSubmittedAt` → AMA Req, `tokenDealSubmittedAt` → Token Transferred, `tokenSubmittedAt` → Token Requested, `visitSubmittedAt` → Visit Completed, `scheduleSubmittedAt` → Visit Scheduled, else `—`.
  - The final status (H:66-87):
    - `isDead`, with no manual status set after `visit_date_history.cancelled_on`, gives Visit Cancelled (H:56-64).
    - Cancelled Post Token (auto or manual) always wins.
    - With no manual status, the auto stage stands.
    - A manual status in TERMINAL (`Dead - Legal`, `Dead - Sold`, `Dead - Not Interested`, `Cancelled Post Token`, `Duplicacy`, `OH Rejected`, `Seller Rejected`, H:20) wins.
    - Otherwise the manual status wins when its rank is ≥ the auto rank. Ranks (H:4-17): `—`0, Visit Scheduled 1, Visit Completed 2, Followup 3, Future Prospect 3, Negotiation 4, Token Requested 5, Token Transferred 6, AMA Req 7, AMA Signed 9, Key Handover 10, Listed 11. Unranked statuses count as 0.

## 3. Filter controls (top to bottom, left to right)

### 3a. Date bar (R:63-76): filters on `scheduleSubmittedAt` ("Date Added")
- Label `DATE:`. Buttons: `All` (all), `Today` (today), `Yesterday` (yesterday), `This Week` (week), `This Month` (month), `Custom` (custom). The default is `all` (C:58).
- `Custom` shows two `<input type="date">` with `to` between them (R:71-75).
- Logic (H:331-355), in browser local time:
  - Any mode other than all drops rows that have no `scheduleSubmittedAt`.
  - today = [local midnight, +1 day).
  - yesterday = [−1 day, today).
  - week = on or after the **Sunday** of this week (`getDay()`).
  - month = on or after the 1st of this month.
  - custom: `d >= new Date(dateFrom)` and `d < new Date(dateTo)+1 day`. `new Date("YYYY-MM-DD")` is UTC midnight, so in IST the range runs from 05:30 on the from-date to 05:30 on the day after the to-date.
- Choosing any non-custom mode clears the custom from/to dates (HD:88-93).

### 3b. Filter bar (R:79-204)
1. **Search**, a text input, placeholder `Search any lead eg: OHGD1709 Sahaj` (R:80). Debounced 200 ms (HD:234-245). It is a case-insensitive substring match on `uid, society, city, ownerName, towerNo, unitNo, fieldExec, locality, contactNo` (H:412-415). It does **not** search lead ID, POC or CP name.
2. **City**, a single select: `All Cities` (value `All`) + the distinct `p.city` values sorted (R:81-83). Exact match. Changing the city drops picked micromarkets that don't exist in the new city; `_blank_` stays (HD:246-259).
3. **Micromarket**, a multi-select. The button reads `All Micromarkets` when nothing is picked, else `Micromarket` + a count chip (R:86-106).
   - Options: `(Blank)` (value `_blank_`), then the distinct trimmed `microMarket` values A–Z of the chosen city (all cities when `All`), then `Clear all` when any is picked.
   - Values come from `master_societies.micro_market` matched on the normalised society name (API:60-64, 296-297).
   - Shown to **every role**.
4. **Status**, a multi-select: `All Status` / `Status` + count (R:108-129).
   - Options: `(No Stage / Other)` (`_nostage_`), `★ Marked Priority` (`_priority_`), then all 19 `ALL_STATUSES` in C:1 order (alphabetical), then `Clear all`.
   - Matching (H:359-362): a row passes when its `getStatus` is in the list, or when `_priority_` is picked and `isHighPriority === true`.
   - ⚠️ `_nostage_` has **no matching code**: picked alone it shows 0 rows, and `—` rows can't be filtered.
5. **POC**, a multi-select: `All POC` / `POC` + count (R:132-150).
   - Options: `(Blank)` (`_blank_`), then the distinct `assignedBy` values A–Z (from the visible data), then `Clear all`.
   - Matching: exact match on the trimmed `assignedBy`. Blank matches an empty value (H:375-379).
   - There is no team filter. Team scoping is done server-side, by role (see §4 "rows per role").
6. **Source**, a select: `All Sources` (All), `CP`, `Direct` (R:151). `CP` = `source.toLowerCase() === "cp"`. `Direct` = **anything else**, blank included (H:380-384).
7. **Affordable**, a select: `Affordable: Yes, No` (value `All`, the default), `Affordable: Yes` (Yes), `Affordable: No` (No) (R:152). Yes = `affordable === true`, No = `affordable === false` (H:385-388). The flag comes from `master_societies.affordable`; a society with no match counts as `false` (API:296).
   - Shown to **every role**. Only the expanded-row "Affordable:" text is limited to admin and manager.
8. **`-ve value floors`**, a toggle button that turns red when on (R:153). It keeps floors equal (case-insensitive, trimmed) to `Top`, `Ground` or `13` (H:24-29, 389).
9. **Followup**, a multi-select: `All Followup` / `Followup` + count (R:155-170).
   - Options in order: `Past Due` (past_due), `Today` (today), `Tomorrow` (tomorrow), `Within 7 Days` (week), `Future (>7 Days)` (future), `(No Followup Date)` (none), then `Clear all`.
   - Logic (H:391-411): the latest entry of `followupDates[]` (its `.date`, a `YYYY-MM-DD` string) is parsed with `new Date()` = UTC midnight and compared with **browser-local** midnight.
     - No date → none.
     - d < today → past_due.
     - [today, +1) → today.
     - [+1, +2) → tomorrow.
     - d ≥ today and ≤ today+7 local midnight → week (in IST that is days +2..+6, because day +7 parses to 05:30).
     - Otherwise future.
   - A row passes if its bucket is any of the picked ones.
10. **`× Clear`** (R:171-174). It shows when any of these is set: search, city, status, POC, micromarket, source, sort, date, followup or neg-floor. **Affordable is left out**, so with only Affordable set the button doesn't appear.
    - `clearAllFilters` (HD:37-54) resets search, city, status, POC, micromarket, source, date (+custom), followup, neg-floor, sort and page, and closes any open dropdown.
    - It does **not** reset `affordableFilter`. The token sub-filter clears itself once Token Requested is no longer picked (T:58).
11. Admin only, **bulk follow-up** (R:183-194): a date input + a `Set Followup` button.
    - Disabled unless a real filter is on (the same list as Clear, plus affordable, minus sort) and there are results. Disabled tooltip `Apply a filter to enable bulk followup update`.
    - It sets the date on every filtered row, across all pages.

- Paging: 50 rows a page (C:72). Every filter change resets to page 1.
- **URL**: `?search=<text>` is the only URL param, read once at load (I:38-50).
  - It sets search and resets city, status, POC, source, date, followup and affordable.
  - When the value equals a row's `uid`, it expands that row.
  - Filter state is never written to the URL.
- There are **no starred-only or direct-demand-only filters** apart from `★ Marked Priority` in Status. Direct-demand requests are only a row colour and the bell. There is no "pending follow-up" filter (it is only a row colour).

## 4. Table

- Headers render in **uppercase** through CSS (`th { text-transform:uppercase }`, CSS:26). The source strings are below.
- Default order (R:211): `Date Added`, `ID / Lead ID`, `Society`, `City`, `Location`, `Tower`, `Unit No.`, `Config`, `Ask (in Lakhs)`, `OH Price`, `Pricing Comments`, `Area (in Sqft)`, `Floor`, `Source`, `CP Name`, `Seller Name`, `Phone`, `Status`, `Visit Schedule History`, `Exit Facing`, `Balcony View`, `POC`, `Followup Date`, `Offer Price`, `Brokerage`, `Key Handover`, `Internal Remarks`.
- Admins get an extra first column `★` (a checkbox, green accent) that toggles `is_high_priority` (R:216, 246; HD:56-86). It stays pinned first.
- Columns can be **dragged** to reorder. The order is saved per user in localStorage `colOrder:<email>` (HD:113-203).
- **Sorting** (R:218-225, HD:102-111): clicking a header sorts asc, clicking again sorts desc. Only these columns sort:
  - Date Added (scheduleSubmittedAt), ID (uid), Society, City, Location (locality), Tower, Unit No., Config, Ask (demandPrice), Area, Floor, Source, CP Name, Seller Name, Phone, POC (assignedBy), Brokerage, Key Handover (keysHandoverDate), ★.
  - The sort compares lowercased strings, numerically when both values parse as numbers. Blanks come first ascending and last descending (H:420-435).
  - **Default = no sort** = server order `ORDER BY created_at DESC` (API:187), with legacy rows appended after.
- Cells (R:252-403):
  - Date Added: `formatDateOnly` = `en-IN` `dd Mon yyyy` (e.g. `04 Dec 2026`), `—` when empty (H:165-170).
  - ID / Lead ID: `uid`, then ` (leadId)` in grey. Admin and manager also see `replicated from: {uid}` and/or `was replicated` (R:254-258).
  - Society (bold), City (`—`), Location, Tower (`—`), Unit No. (`—`), Config (`—`), Ask (in Lakhs) (`demandPrice` as stored, amber bold, `—`).
  - OH Price (H:186-210):
    - No data: grey `—`.
    - Match: lakhs = round(price/100000) in green, en-IN grouping. Tooltip `Matched {area}sqft` or `Matched on area`.
    - Otherwise: brown `Check Price` + a grey mono chip:
      - `no area`, tooltip `Listing has no area, so it can't be area-matched`
      - `area off`, tooltip `Nearest priced area is {offBy} sqft off — open card to verify`
      - `no match`, tooltip `No OH price for this society`
  - Pricing Comments: a textarea (placeholder `—`, auto-save) for roles that can edit, else plain text. Under it, the time ago of `pricingCommentsAt` (R:280-295).
  - Time-ago texts (H:212-227): `just now`, `{n} min(s) ago`, `{n} hr(s) ago`, `{n} day(s) ago`, `{n} week(s) ago`.
  - Area (in Sqft) (`—`).
  - Floor: Top/Ground/13 show in a red bordered chip, else the value or `—`.
  - Source (raw value), CP Name (`—`), Seller Name, Phone (`—`).
  - Status (R:314-343): a coloured pill (colours in C:11-32).
    - Roles that can edit get a `<select>`. The current auto status appears as an extra selected option, followed by the MANUAL statuses: `Dead - Legal`, `Dead - Not Interested`, `Dead - Sold`, `Duplicacy`, `Followup`, `Future Prospect`, `Negotiation`, `OH Rejected`, `Seller Rejected` (C:6-9).
    - Cancelled Post Token is locked: `🔒 Cancelled Post Token`, tooltip `Stage locked — Cancelled Post Token cannot be changed`. Viewers see a static pill.
    - Under the pill:
      - the status date (`formatDateOnly` of `getStatusTimestamp`, H:92-109);
      - the token line (T:99-108): `Token approved by {Name} on {dd Mon yyyy}`, `Token rejected by …`, and for Token Requested `Token approval pending` or `Token request mail not sent`;
      - the price-check line (P:41-50): `₹{low}–{high} / sq ft, {confidence} confidence`, `Price check: needs a POC` or `Price check {brokers}/{needed}` (red when late).
    - Moving a row out of Visit Cancelled asks to confirm: `This lead's visit was cancelled on {date}.\n\nChanging the status to "{new}" moves it out of Visit Cancelled and back into the pipeline.\n\nContinue?` (HD:301-318).
  - Visit Schedule History (H:240-304):
    - Header `Visit date` + the current date, or the date struck through + `✕ CANCELLED`.
    - Then a timeline: `Scheduled` (time `YYYY-MM-DDTHH:MM`), `Rescheduled` (old → **new**), `Reconfirmed` (date + `(no change)`), `Cancelled`.
    - `—` when there is nothing.
  - Exit Facing (`—`), Balcony View (the distinct views from `balconyDetails`, else `balconyView`, else `—`), POC (`assignedBy`, `—`).
  - Followup Date (R:357-377): a date input for editors (saves after 8 s). Under it, `{n} changes` when there is more than one entry. The history tooltip reads `History:\n1. {date} (set {dd/mm/yyyy})…`. Viewers see `formatDateOnly` or `—`.
  - Offer Price: a text input for admins only, else bold green text or `—`.
  - Brokerage: an input for editors, else purple text or `—`.
  - Key Handover (`formatDateOnly` of `keysHandoverDate`). Internal Remarks (`tokenRemarks`, `—`).
- **Row colours** (CSS:31-43, R:245). When several apply, the later rule wins: green > yellow > blue.
  - **Blue** `#e0f2fe` = follow-up pending (H:311-326). The latest follow-up date (in IST) is today or earlier, and there is no POC comment (`pocCommentsAt`, IST date) on or after it. ⚠️ It is **blue, not yellow**.
  - **Yellow** `#fef9c3` = `directDemandPriority`.
  - **Green** `#dcfce7` = `isHighPriority` (starred).
- **Roles**:
  - `canEdit` = admin, commenter or manager (C:78-80); viewer = read-only.
  - Rows per role (API:304-359): admin sees everything. Viewer, commenter and manager see rows where `assigned_by` fuzzy-matches their own name (contains, also with spaces removed), or where `assigned_by` or `field_exec` matches a name in their `users.managed_team`. Nobody matched = no rows.
  - Admin only: ★ column, Offer Price edit, CSV, bulk follow-up, Logs, Manage Users.
  - Property and Price Score can be edited only by `rahool@openhouse.in` (R:436).

## 5. Expanded row (click a row; R:408-514)

The left cell (columns before Config) holds these, in order:

1. **Detail tags** (R:419-447), each shown only when it has a value:
   - `Rate/sqft: ₹{x}` (ask×1e5/area)
   - `Field Exec: {name}`
   - `Visit: Yes|No` (always shown)
   - `Photos: {n}`
   - `Toilets:`, `Balconies:`, `Parking:`, `Furnishing:`, `Registry:`, `Occupancy:`
   - `GSP: ₹{x}L`
   - `Contract: {x}d`, `Grace: {x}d`
   - `▶ Video/Photos` link
   - a blue box with `Property Score:`, `Price Score:` and `Deal Multiplier:` (= property × price score, H:155-161), always shown.
2. **Admin + manager only** (R:450-470):
   - `Change POC:` select. The first option is the current POC or `— Select —`; the others are `/api/poc-options` + every POC on a lead, A–Z.
   - Admin only: `✎ Edit Property` (opens `ohsupplyforms.onrender.com/admin?uid=…`).
   - `Affordable: Yes|No`.
   - Micromarket is **not** shown in the expanded row.
3. `Docs: a · b · c` (R:472-474).
4. `Photos` heading + images. Captions `Exit Compass`, `Parking`, `Lift Panel`, and per balcony `{attached_to} · {facing} · {view}`. With no images: `Visit not completed — no images available` (R:476-499).

Next cell (4 columns from Config):

5. **`Notes {n}`** thread (N:230+).
   - Texts: `Loading…`, `No notes yet`, `(edited)`, `imported`, `Edit`.
   - Compose box for editors only: placeholder `Write a note… (Enter to send, Shift+Enter for new line)`, 📎 attach (`Attach a file (max 10 MB)`).

The rest of the row:

6. **`Mails {n}`**. Only shown when the row has a mail thread (T:307-333). Texts: `Loading…`, `No mails found`, `To:`, `Cc:`, `Attachments:`.
7. **`Seller App`**, with the badge `Deal ended` / `On the app since {date}` / `Not on the app yet` (S:196-212). Its sections: `Steps`, `Papers` (`No papers yet` / `Papers show once the home is on the Seller App`), `Not copied from the website`, `Co-owner KYC`.
8. **`Deal Terms & Bank`**: rows from TMD, plus a `Seller & Bank` section (D:36-54). Under it, `Token approval` (T:113-136):
   - `No token requested yet`
   - `The token request mail has not been sent yet`
   - badge `Approved` / `Rejected` / `Pending` / `Mail not sent`
   - approvers get `Approve` / `Reject` / `Change` / `Cancel`
   - the reject popup `Reject token — {uid}`, with `Remark *` and the error `A remark is required`.

Sections 6–8 are skipped for legacy rows.

## 6. Empty states, counts, CSV, bulk

- Count: `{n} results · Page {p}/{N}` (R:195).
- Pager (only when there is more than one page): `«`, `‹ Prev`, page numbers ±3 with `...`, ` Next ›`, `»`, and `{a}–{b} of {n}` (R:527-543).
- Empty (R:518-524):
  - A non-admin with no data at all: 🔒, `No records visible to you`, `You are not assigned to any properties yet. Contact your manager or admin for access.`
  - Otherwise: `No properties match the current filters`.
- CSV (admin): button `⤓ CSV`. File name `supply-closure-tracker-YYYY-MM-DD.csv`. It holds the filtered rows on every page (A:40-79).
  - Columns: `UID, Lead ID, Date Added, Society, City, Location, Tower, Unit No., Config, Ask (Lakhs), Area (Sqft), Floor, Source, CP Name, Seller Name, Phone, Status, Exit Facing, Balcony View, POC, Offer Price, Property Score, Price Score, Deal Multiplier, Brokerage, Key Handover Date, Internal Remarks, Token Approval, Latest Note`.
  - ⚠️ The CSV "Status" = `statusOverride || "New"` (the manual status), **not** `getStatus`.
- Bulk follow-up (O:197-232):
  - Button `Set Followup`; popup title `Set Followup Date`.
  - Confirm text: `Are you sure you want to set the Followup Date of **{n} lead(s)** to **{dd Mon yyyy}**?` When some rows already have a date, it adds `⚠️ This overwrites the current followup date on **{k}** of these leads.` Buttons `Cancel` / `Confirm`.
  - While running: `Updated {d} / {n} leads`, `Please don't close this tab while updating…`.
  - Done: `✅ Followup date set to {date} for {n} lead(s)`, then `Done`.
  - Error: `Update failed:` {msg} + `{d} of {n} leads were updated before the error; the rest are unchanged. Re-apply the filter and try again for the remaining leads.`, then `Close`.

## 7. Tracker wording vs Supply CRM stages

The Tracker shows its `getStatus` names exactly as listed. On a Tracker-style page, show these names, not the CRM stage names. Supply CRM's current mapping is `backend/services/units.py:47-54` (`FORMS_STAGE`) plus `_TERMINAL` (:172):

| Tracker status (shown) | Supply CRM stage (detail) |
|---|---|
| `—` (no stage) | none (the Tracker has no tab for it) |
| `Visit Scheduled` | Visit scheduled |
| `Visit Completed` | Visit done |
| `Followup` | Negotiation ("Follow-up") ⚠️ the Tracker ranks Followup **below** Negotiation (3 vs 4) and gives it its own tab |
| `Negotiation` | Negotiation |
| `Token Requested` | Token ("Token requested") |
| `Token Transferred` | Token ("Token paid") |
| `AMA Req` | AMA ("AMA requested") |
| `AMA Signed` | AMA ("AMA signed") |
| `Key Handover` | Handover |
| `Listed` | Listed |
| `Future Prospect` | Future prospect (not a Tracker tab; only in the Status multi-select) |
| `Visit Cancelled`, `Cancelled Post Token`, `Dead - Legal`, `Dead - Not Interested`, `Dead - Sold`, `Duplicacy`, `OH Rejected`, `Seller Rejected` | Lost (none of them has a Tracker tab) |

- The CRM's New / Contacted / Qualified come from the Direct/CP portals and have **no Tracker equivalent**. Every Tracker row starts at Visit Scheduled (or `—`).
- The CRM's `Price High` (units.py:53) is not a Tracker status (it is not in `ALL_STATUSES`).
- Other wording to copy exactly:
  - `POC` (column + filter); the CRM already says POC.
  - `Seller Name` (not "Owner").
  - `Ask (in Lakhs)`, `OH Price` / `Check Price`, `Followup` (one word, no hyphen), `Date Added` (= schedule_submitted_at).
  - `Source` options `CP` / `Direct`.
  - `Affordable: Yes` / `Affordable: No`, `-ve value floors`, `★ Marked Priority`, `(Blank)`, `Clear all`, `× Clear`.
  - Token sub-tabs `Approved` / `Rejected` / `Pending` (the CRM's Approvals page says approved / not_approved; the Tracker says **Rejected**).
