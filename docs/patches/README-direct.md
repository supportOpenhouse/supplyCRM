# Direct Inventory cutover patch

For the owner of Direct_Inventory. Made against `5ac2347` (checked with `git apply --check`). With no new env var set it changes nothing.

## What it does
**1. One switch per cron job** (`backend/scripts/run_all_crons.py`), set on the Render cron `direct-inventory-crons`. `0` = that job is skipped (the log says `skipped`); unset or anything else = runs as today.

| Env var | Job |
|---|---|
| `JOB_SUPPLY_SYNC` | supply-sync, including the Bonvoice call-log pull that rides on it |
| `JOB_ASSIGN_MISSING` | assign-missing |
| `JOB_BACKFILL_LOCALITY` | backfill-locality |
| `JOB_AI_CALL_PUSH` | ai-call-push |
| `JOB_MEETING_CALLS` | meeting-calls |

These cover the cron only. The screens' own job calls (Pipeline's supply-sync, Track Tasks, Assign new leads, Reassign Leads, Sync from Bonvoice) stop with `EDITS_MOVED`.

**2. `EDITS_MOVED=1`** (`backend/app.py`, one `before_request` hook), set on the web service `direct-inventory-portal`. Every `POST`, `PUT`, `PATCH`, `DELETE` answers **410 `{"error":"This moved to Supply CRM"}`** before login or any DB read, except this list:

| Still open | Why |
|---|---|
| `POST /api/auth/google` | sign-in |
| `POST /api/bonvoice/webhook` | Bonvoice calls it |
| `POST /api/ai-calls/ingest` | calling-console calls it |
| `POST /api/sync/sheet`, `POST /api/sync/oh-pricing` | the Apps Scripts call them |
| `POST /api/visits/forms-webhook` | inbound from Forms (no caller found) |
| `POST /api/tickets`, `.../reply`, `.../close`, `.../reopen` | tickets did **not** move to Supply CRM |
| `POST /api/dialer/...` | the dialer did **not** move (it has its own switch, below) |
| `POST /api/live-calls/...` | Live Calls did **not** move |
| `POST /api/users`, `PATCH /api/users/<id>`, `POST /api/users/recompute-societies` | user accounts did **not** move: Supply CRM's Lead areas page edits only areas and managers |

`GET`, `HEAD`, `OPTIONS` are never blocked. So it blocks: add / edit / assign / bulk / notes / unarchive / society fix, CP match scan, supply-sync, assign-missing, visits schedule / reschedule / cancel, presets, AI-call convert, click-to-call, call sync, incoming-call acknowledge. A new write route added later is blocked too unless it is put on the list.

**3. Dialer: no code change.** `EDITS_MOVED` does not touch the dialer or Live Calls. Direct already has `DIALER_ENABLED` (web service, default `1`, read at startup by `services/dialer.py`): set `DIALER_ENABLED=0` whenever you want dialling off. It is not part of the swap.

One effect to know: on Live Calls, **Connected? Yes / No** still saves, but **Change status** (and anything else that edits the lead, such as booking a visit) answers 410. Change that lead in Supply CRM.

## Apply (days before the swap)
1. From the repo root: `git apply <path to>/direct-cutover.patch`, commit, push. Deploy the web service and the cron.
2. Set nothing. Every new env var is unset by default, and unset = everything runs and stays open as today.
3. Check: the next run of `direct-inventory-crons` logs `── <name>: start` and `── <name>: done` for all five jobs, as before.

## When to set each env var
Supply CRM tells you the day. Set only what that day names, and only after Supply CRM says its side is on.

| When | Service | Set | Check (next cron run, ~10 min) |
|---|---|---|---|
| Swap day 1 | cron `direct-inventory-crons` | `JOB_ASSIGN_MISSING=0` | log: `── assign-missing: skipped (JOB_ASSIGN_MISSING=0)` |
| Swap day 2 | cron | `JOB_SUPPLY_SYNC=0` | log: `── supply-sync: skipped (JOB_SUPPLY_SYNC=0)` |
| Swap day 3 | cron | `JOB_BACKFILL_LOCALITY=0` | log: `── backfill-locality: skipped (JOB_BACKFILL_LOCALITY=0)` |
| Swap day 4 | cron | `JOB_AI_CALL_PUSH=0` | log: `── ai-call-push: skipped (JOB_AI_CALL_PUSH=0)` |
| Swap day 5 | cron | `JOB_MEETING_CALLS=0` | log: `── meeting-calls: skipped (JOB_MEETING_CALLS=0)` |
| Last, a weekday morning, after days 1–5 and after the outside callers (Bonvoice webhook, calling-console, Apps Scripts) point at Supply CRM | web `direct-inventory-portal` | `EDITS_MOVED=1`, redeploy | sign-in and lists work; saving a note answers "This moved to Supply CRM"; a ticket reply still works |

- One per day, in this order. The check column is how you know it took effect.
- After all five say `skipped`, the cron may be suspended. **Keep the web service running** (tickets, the dialer, Live Calls, Users).
- `DIALER_ENABLED` is not part of the swap: leave it as it is.

## Roll back
1. Remove the env var (`EDITS_MOVED`, `JOB_<NAME>`) and redeploy: behaviour is as before. Before removing a `JOB_<NAME>=0`, have the matching `JOB_DIRECT_<NAME>` removed on Supply CRM (else both apps run the job).
2. To remove the code as well: `git revert` the patch commit.
