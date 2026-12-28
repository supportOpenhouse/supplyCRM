# Supply Forms closing patch

For the owner of `ohsupplyforms`. Made against `4d4f226` (`git apply --check` passes, from the repo root). With no new env var set it changes nothing.

One setting on the Forms web service: `FORMS_MOVED_TO=https://ohsupplycrm.vercel.app`
- Every page opens the same page in Supply CRM, with its flat (`/visit?uid=X` → `/forms/visit/X`), so links in old calendar events keep working. Forms 1, 4, 6, 7 and 8 and the login page go to Supply CRM's Home.
- Every `/api/...` address answers 410 "This moved to Supply CRM", except `/api/external/*`. That one stays open: it writes the same database, so a visit booked by an app that still calls Forms is not lost.

Undo: remove the setting and redeploy.
