# CP Inventory Portal cutover patch

For the owner of CP-Inventory-Portal. Made against `1a384fe` (checked with `git apply --check`). It applies with or without `cp-book-visit-block.patch`, in either order: the two touch different files, and both orders give the same tree. With no new env var set it changes nothing.

## What it does
**1. One switch per status sync** (`backend/routes/admin.py`, helper `_job_on`). CP runs these syncs in two places: on every board load (`GET /api/admin/submissions`, all three) and in `cron_sync_cp_status.py` (status sync only). The switch stops a sync in both places. `0` = skipped, and the log says `── <name>: skipped (JOB_<NAME>=0)`. Unset or anything else = runs as today.

| Env var | Sync | Runs in CP today | Set it on |
|---|---|---|---|
| `JOB_VISIT_COMPLETED_SYNC` | Visit Scheduled → Visit Completed, from `properties.visit_submitted_at` | board load | the web service |
| `JOB_UNIT_DETAILS_SYNC` | tower / unit / floor, from `properties` | board load | the web service |
| `JOB_STATUS_SYNC` | status and status reason, from `cp_inventory_status` | board load and `cron_sync_cp_status.py` | the web service **and** the cron that runs `cron_sync_cp_status.py` (if one is scheduled) |

On the web service the `skipped` line shows up only when someone opens the board, once per load.

**2. `EDITS_MOVED=1`** (`backend/app.py`, one `before_request` hook), set on the web service `cp-inventory-portal`. Every `POST`, `PUT`, `PATCH`, `DELETE` answers **410 `{"error":"This moved to Supply CRM"}`** before login or any DB read, except this list:

| Still open | Why |
|---|---|
| `POST /api/auth/send-otp`, `/api/auth/verify-otp`, `/api/auth/phone-login`, `/api/auth/logout` | sign-in (partners and staff) |
| `POST /api/submissions`; `POST /api/submissions/<id>/withdraw`, `/counter-offer-response`, `/media`, `/book-visit`; `PATCH /api/submissions/<id>/asking-price`; `DELETE /api/submissions/<id>/media/video`; `POST /api/check-duplicate`; `POST /api/media/upload` | the partners' app (and the relay acting as a partner). Staff uploads also go through `/api/media/upload` |
| `POST /api/relay/submissions/on-behalf` | the mobile sales relay calls it |
| `POST /api/sync/collated-data`, `/channel-partners`, `/channel-partners/update`, `/acquisition-prices` | the Apps Scripts call them |
| `POST /api/tickets`, `.../reply`, `.../close`, `.../reopen` | tickets did **not** move |
| `POST /api/admin/staff-users`, `PATCH /api/admin/staff-users/<source>/<id>`, `POST .../force-logout`, `POST /api/admin/staff-users/force-logout-all` | the Users page did **not** move |
| `POST /api/admin/impersonate-cp/<id>` | "View as CP" did **not** move |

`GET`, `HEAD`, `OPTIONS` are never blocked. A board load is a `GET`, so it still runs the syncs whose switch is not `0`.

So it blocks the Submissions board's actions, which are now in Supply CRM:

| Blocked (410) | Board action |
|---|---|
| `POST /api/admin/submissions/<id>/status` | change status |
| `POST /api/admin/submissions/bulk-status` | bulk status |
| `POST /api/admin/submissions/<id>/counter-offer` | counter offer |
| `POST /api/admin/submissions/<id>/comment` | note |
| `PATCH /api/admin/submissions/<id>` | unit details, photos |
| `PATCH /api/admin/submissions/<id>/cp` | change CP |
| `POST /api/admin/submissions/<id>/schedule-visit`, `/reschedule-visit`, `/cancel-visit` | visit through Forms |
| `POST /api/admin/submissions/bulk-schedule-visit` | bulk schedule |
| `PATCH /api/admin/submissions/<id>/listing-rm` | reassign RM |
| `POST /api/admin/submissions/bulk-reassign-listing-rm` | bulk reassign RM |
| `POST /api/admin/submissions/on-behalf` | add inventory on behalf |
| `PUT /api/presets` | save a filter preset |
| `DELETE /api/admin/submissions/<id>`, `PATCH /api/admin/channel-partners/<id>/rm`, `POST /api/admin/cps/bulk-reassign-rm`, `POST /api/admin/cp/<id>/notes`, `DELETE /api/admin/cp/notes/<id>` | no screen calls these. Supply CRM has the same addresses under `/api/cp/admin/...` |

A new write route added later is blocked too, unless it is put on the list.

## Apply (days before the swap)
1. From the repo root: `git apply <path to>/cp-cutover.patch`, commit, push. Deploy the web service, and the cron if there is one.
2. Set nothing. Every new env var is unset by default, and unset means everything runs and stays open as today.
3. Check: the board loads and its cards update as before. If there is a cron, its next run logs `[cron_sync_cp_status] done — updated N submission(s)` as before.

## When to set each env var
Supply CRM tells you the day. Set only what that day names. Set it when Supply CRM asks; Supply CRM switches its side on right after you confirm.

| When | Service | Set | Check |
|---|---|---|---|
| Swap day 1 | web `cp-inventory-portal` | `JOB_VISIT_COMPLETED_SYNC=0` | open the board once; web log: `── visit-completed-sync: skipped (JOB_VISIT_COMPLETED_SYNC=0)` |
| Swap day 2 | web | `JOB_UNIT_DETAILS_SYNC=0` | open the board once; web log: `── unit-details-sync: skipped (JOB_UNIT_DETAILS_SYNC=0)` |
| Swap day 3 | web **and** the cron running `cron_sync_cp_status.py` | `JOB_STATUS_SYNC=0` on both | web log after a board load, and the cron's next run (~5 min): `── status-sync: skipped (JOB_STATUS_SYNC=0)` |
| Last, a weekday morning, after days 1–3 | web | `EDITS_MOVED=1`, redeploy | sign-in and the board load; changing a status answers "This moved to Supply CRM"; a ticket reply and the Users page still work |

- One per day, in this order. The check column is how you know it took effect.
- After day 3 the cron may be suspended. **Keep the web service running**: the partners' app, OTP sign-in, the relay, the Apps Scripts, tickets, the Users page and "View as CP" still use it.

## Roll back
1. Remove the env var (`EDITS_MOVED`, `JOB_<NAME>`) and redeploy: behaviour is as before. Before removing a `JOB_<NAME>=0`, have the matching `JOB_CP_<NAME>` removed on Supply CRM, or both apps run the sync.
2. To remove the code as well: `git revert` the patch commit.
