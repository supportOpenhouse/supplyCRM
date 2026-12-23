# Tracker cutover patch

For the owner of Supply-Closure-Tracker. Made against `main` at `bf01092` (checked with `git apply --check`).

## What it does
- Adds `supply-dashboard/api/_moved.js`: one helper, `editsMoved(res)`.
- With the env flag `EDITS_MOVED=1`, these return **403 `{"error":"This moved to Supply CRM"}`** before anything else runs (before login, before any DB read):
  `PATCH /api/update`, `POST /api/bulk-followup`, `POST` and `PATCH /api/notes`, `PATCH /api/admin/team`, `POST /api/seller-app`, `POST /api/admin/sync-submissions` (it would overwrite the CP status Supply CRM mirrors) and `PATCH /api/admin/edit-property` (a second write path for about 30 fields).
- Without the flag (unset or any other value) nothing changes.
- Removes both `crons` (the two `whatsapp-followups` calls) from `supply-dashboard/vercel.json`. Supply CRM sends the reminders from now on.
- Untouched: login, users, access requests, `GET /api/properties`, `GET /api/notes`, token approval, `GET /api/token-thread`, `GET /api/deal-terms`, `GET /api/seller-app`, `GET /api/admin/team`, price-check, `note-upload`.

## Deploy
1. `git apply docs/patches/tracker-cutover.patch` (from the repo root), commit, push.
2. In Vercel, set `EDITS_MOVED=1` for Production. Do this in the same deploy window as the push (env changes need a redeploy).
3. After the deploy, check: Vercel > Settings > Cron Jobs shows no cron; a note save from the old page answers 403 with the message.
4. **Unset `CRON_SECRET`** in Vercel after the deploy. With the crons gone nothing needs it, and it stops the old reminder URL being called by hand.

## Roll back
1. Unset `EDITS_MOVED` (or set it to anything but `1`) and redeploy: all edits work again.
2. Put the `crons` block back in `vercel.json` (`git revert` the patch commit) and set `CRON_SECRET` again.
3. Tell the Supply CRM side to set `JOB_REMINDERS=0` on its reminders cron first, so POCs do not get two reminders. (Each POC is only sent once per type per day anyway, whoever runs first wins.)

## Notes
- The screens of the old page still show their edit buttons; they now show the 403 message. Say so in the team chat on swap day.
- `api/note-upload.js` (Cloudinary upload) is left alone: an upload with no note saved does no harm.
