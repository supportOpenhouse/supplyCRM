# Phase 1 swap day: Tracker edits move to Supply CRM

Plain steps, in order. The Tracker stays up for token approval only (since 28 Dec super admins and Rahool can approve in Supply CRM too, on the same record; Prashant and Saransh still use the Tracker, and so does the POCs' "needs attention" list). Patches and their READMEs: `docs/patches/`.

## What the Tracker patch blocks (with `EDITS_MOVED=1`)
`PATCH /api/update`, `POST /api/bulk-followup`, `POST` and `PATCH /api/notes`, `PATCH /api/admin/team`, `POST /api/seller-app`, `POST /api/admin/sync-submissions` (bulk CP status write), `PATCH /api/admin/edit-property` (second write path for about 30 fields). Everything else stays, including token approval. Both crons are removed.

## 1. Before (days ahead)
- [ ] Phase 0 and Phase 1 are deployed on Render and working.
- [ ] Migration 004 (`backend/migrations/004_supplycrm_changes.sql`, Direct app DB) is run. Check: table `supplycrm_changes` exists, and a status change made on one screen shows on another worker without a reload.
- [ ] Render env set on the web service (copy from the Tracker's Vercel settings): `GOOGLE_SERVICE_ACCOUNT_JSON`, `TMD_API_URL`, `TMD_SUPPLY_KEY` (the same key the Tracker uses, so uploads stay labelled "(Supply tracker)"), `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_UPLOAD_PRESET`, `LEGACY_SHEET_URL`, `CP_WRITE_DB_URL` (the CP database, read/write).
- [ ] Render env on the reminders cron `supply-crm-reminders`: `INTERAKT_API_KEY`, `PROPERTIES_DB_URL`, `TEST_WHATSAPP_TO` (where the test flats' reminders go). `JOB_REMINDERS` and `SEND_WHATSAPP` stay unset until step 2.
- [ ] Suspend the supply-crm-reminders cron in Render until swap day (while JOB_REMINDERS is unset it exits non-zero on purpose); resume it at step 2.4.
- [ ] Check which blueprint Render applies (ours is `backend/render.yaml`; Render may read another path or none). The cron service and every env var above must really exist in the dashboard.
- [ ] Check with the Tracker on one of the 17 uids below (see "Expected differences"): which status does the live Tracker show.
- [ ] **Reassign or reactivate before the swap** (read-only dry preview, 23 Dec). These 6 POCs hold 96 pending follow-ups and their only Forms user is inactive, so they get no reminder from us (the Tracker did send to them): Anil Kumar 64, Prateek Deo 11, Naman Srivastava 13, Tushar Chaudhary 3, Sakshi Gaud 3, Satish Kumar 2. Give the flats a new POC or reactivate the user in Forms. Also Disha Singh (109 pending): an active user with no phone saved, so add the phone in Forms. Re-run the dry preview after (`JOB_REMINDERS=1 python -m backend.jobs reminders` with `SEND_WHATSAPP` unset; without `JOB_REMINDERS=1` it only prints "not enabled"): expect `skipped_no_phone` to drop to 0.
- [ ] Run `python -m backend.parity_tracker` against prod (read-only). Expect: status 17 differences, pending follow-ups 0, POC 0.
- [ ] The Tracker owner has the patch (`tracker-cutover.patch`) ready on a branch; the CP owner has `cp-book-visit-block.patch`.

### Expected differences (the 17)
The Tracker reads `status_override_at` (stored as naive UTC) as local IST, so for an override made within 5h30m after a cancellation it shows "Visit Cancelled". Supply CRM reads it as UTC (how it is stored) and shows the override. These 17 flats will show a different status on swap day, and ours is the intended one:
OHGD1755, OHGC2319, OHND1367, OHGC1853, OHGHD1095, OHND1310, OHND1489, OHND1465, OHGHD1276, OHNC1967, OHNC1966, OHGD1716, OHGC2199, OHGC2007, OHNC2500, OHGHD1316, OHGC2341.
(Ours: Seller Rejected / Dead - Sold / Future Prospect / Duplicacy. Tracker: Visit Cancelled.) Tell the supply team. Price High also ranks 0 in the Tracker and 3 here; no live flat differs today.

## 2. Swap (a weekday, between 10:00 and 18:00 IST, after the 10:00 run, before the 18:00 run)
**If it cannot all finish before 18:00 IST:** leave the Tracker's crons and our switches exactly as they are until after the 18:00 run, and do the cron and switch steps (2.2 crons, 2.3, 2.4) the next morning before 10:00 IST. (Doing only half leaves POCs with none or two reminders; the once-a-day guard limits the second case.)
1. [ ] Tell the team: the old page's edits stop for a few minutes.
2. [ ] Tracker: deploy `tracker-cutover.patch` with `EDITS_MOVED=1`. Confirm in Vercel that **no cron remains** and an edit from the old page answers "This moved to Supply CRM".
3. [ ] Tracker: **unset `CRON_SECRET`** in Vercel.
4. [ ] Supply CRM reminders cron: set `JOB_REMINDERS=1` and `SEND_WHATSAPP=1`, in that order, only after steps 2 and 3, and resume the suspended cron. Both values live in the Render dashboard, not in `render.yaml` (there they are `sync: false`). (A POC is sent once per type per day, counting the Tracker's rows too, so an overlap cannot double-send.)
5. [ ] CP: deploy `cp-book-visit-block.patch` (partners can no longer book visits on Forms-linked flats past Visit Requested).

## 3. Checks
- [ ] The 18:00 IST run: Render cron logs show counts per status and no `failed` or `error`. Per-POC counts match the preview (about 38 POCs sent, 7 without a phone, plus the 6 inactive ones until reassigned).
- [ ] `whatsapp_followup_reminder` log rows for today carry `dashboard='Supply CRM'`.
- [ ] A Seller App upload from Supply CRM shows on the deal's log in Transaction Management (labelled "(Supply tracker)").
- [ ] Change one real flat's status in Supply CRM: the CP card gets the same status with exactly one `submission_events` row; change it back if it was a test.
- [ ] Add a note and a follow-up on a flat in Supply CRM; the old page shows them (read-only).
- [ ] `python -m backend.parity_tracker` clean apart from the 17.
- [ ] Token approval still works in the Tracker, and the rejection remark still appears in the thread.

## 4. Next day
- [ ] The 10:00 run sent once per POC (no doubles). Logs page has no errors from the swap.
- [ ] Ask the supply team for anything missing. Keep the 6 reassigned POCs in view.

## 5. Rollback (per step, newest first)
- CP patch: revert the CP commit, deploy.
- Reminders: unset `JOB_REMINDERS` (and `SEND_WHATSAPP`) on our cron in the Render dashboard, and suspend it.
- Tracker: unset `EDITS_MOVED` and redeploy; revert the patch commit to bring both crons back; set `CRON_SECRET` again. Do the reminders step first, so POCs get one reminder per run.
- Supply CRM's own edits can stay on; both apps writing the same columns is safe for a short time, not for long.

## Later (not part of this swap)
Roles and portal access per user (a tracker admin is not an inventory admin) are Phase 5.
