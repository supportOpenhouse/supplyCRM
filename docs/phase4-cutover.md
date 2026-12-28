# Phase 4 swap: Supply Forms moves to Supply CRM

Both apps use the same database, so nothing is copied and there is no migration. Everything moves on one day.

**The deploy IS the swap (user, 28 Dec):** the forms, their mails, WhatsApp and calendar are switched on in the code for our Render web service (`config.LIVE_WEB`). The moment this code is deployed there, people with a form can save and send. So do sections 1 and 2 first, and deploy on swap day. Crons and laptops stay off. Patch for Forms: `docs/patches/forms-cutover.patch` and `README-forms.md`.

**Our web** = Render `supply-crm`. **Forms web** = Render `ohsupplyforms`. **TMD** = Transaction Management (nothing changes there; we only read it).

## 1. Before the deploy
- [ ] Render build command for our web is the one in `backend/render.yaml` (it also installs the browser that draws the PDFs), and `PLAYWRIGHT_BROWSERS_PATH=0` is set. **Not proven on Render yet.** Right after the deploy, before anyone sends a token request, check in our web's Shell: `cd .. && python -c "from backend.forms import pdf; print(pdf.render('<p>x</p>')[:5])"` prints `b'%PDF-'`. If a system library is missing, stop: no token request can be mailed without it.
- [ ] Copy from Forms web to our web, dashboard to dashboard: `GOOGLE_VISION_API_KEY`, `OPENHOUSE_TMD_SELLER_KYC_JSON`, `SELLER_KYC_BUCKET` (only if Forms sets it), `INTERAKT_API_KEY`. `INTERNAL_API_KEY`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_UPLOAD_PRESET` are already there: check they equal Forms'.
- [ ] `PROPERTIES_DB_URL` on our web is a read/write login.
- [ ] `TEST_GMAIL_TO`, `TEST_WHATSAPP_TO`, `TEST_CALENDAR_TO` = your own address / number. The test flats OHGC1001 and OHGD1818 send only there.
- [ ] Users page: "Forms they can fill" is right for each person. It decides who sees which form. "Supply Forms" under "Supply CRM access" must not be Hidden for them (nobody is, unless someone set it).
- [ ] The Forms owner applies the patch and deploys, setting nothing.

## 2. Sign-in (before the deploy)
- [ ] Google Cloud, Forms' OAuth client: **add** the redirect address `https://ohsupplycrm.vercel.app/login` (and `http://localhost:5174/login` for local work). Do not remove any other address and do not make a new secret: TMD signs in and sends mail with this same client.
- [ ] Our web: `FRONTEND_ORIGIN` is exactly `https://ohsupplycrm.vercel.app`. `GOOGLE_OAUTH_CLIENT_ID` = Forms' `GOOGLE_CLIENT_ID`, `FORMS_GOOGLE_CLIENT_SECRET` = Forms' `GOOGLE_CLIENT_SECRET`. ⚠ Set both together with the deploy: with only the id changed, the old Google button (Vercel's `VITE_GOOGLE_OAUTH_CLIENT_ID`) no longer matches and nobody can sign in.
- [ ] Sign out and in once. Google asks for Gmail and Calendar. Check that you can still send a mail from TMD afterwards.
- Undo: put the old `GOOGLE_OAUTH_CLIENT_ID` back and remove the secret; the old Google button is back.

## 3. Swap day, a quiet hour
1. [ ] Deploy. The forms now save and send here. Run the PDF check of section 1.
2. [ ] Try the whole path on **OHGC1001 only**: reschedule (Supply Tracker → the flat → Edit), audit, token request, "Send for approval". The mail with its PDF reaches `TEST_GMAIL_TO` only. ⚠ Before pressing send, make sure this flat may appear in TMD: TMD makes a deal from any flat whose request was mailed. Never approve it.
3. [ ] Point visit booking here: `FORMS_APP_URL=https://ohsupplycrm.onrender.com` on **Direct**, **CP Inventory Portal**, and **our web**. Check: the next real visit booked from each appears in our Logs.
4. [ ] Forms web: `FORMS_MOVED_TO=https://ohsupplycrm.vercel.app`. From now on the old address opens Supply CRM.
5. [ ] Tell the team the new address, and that Google will ask for permission once.

## 4. The same day and the next
- [ ] The first real token request: one mail at support@openhouse.in, one row for it in our Logs (action `email_token_request`), the flat in Approvals as waiting, and a deal in TMD within about 15 minutes. After TMD replies, its mail is in the same thread.
- [ ] The first real key handover: the mail is in that same thread.
- [ ] A visit booked, moved and cancelled: the calendar event follows, and the WhatsApp messages arrive.
- [ ] Logs: no "WAS SENT but the flat was not marked" in our web's log. If there is one, mark the flat by hand; do not send again.

## Undo
Remove `FORMS_MOVED_TO` on Forms web, put `FORMS_APP_URL` back to `https://ohsupplyforms.onrender.com` in the three apps, then roll our deploy back in Render. Whatever was saved here is in the same database, so Forms shows it.

## Keep running
Leave Forms web up: its address is in old calendar events, and any app not yet pointed here still books through it.

## What works differently from Forms, on purpose
- Form 1 (Visit Schedule) is not here: visits are booked in Direct and CP. In the 30 days to 28 Dec all 844 bookings came from there, none from the form.
- A flat you can't see answers "UID not found". Bank, KYC and loan values show only inside Form 3 and Form 5: the admin editor leaves those 32 fields out, and the key handover receipt prints "—" for the seller's account number and the NEFT reference.
- Fixed: an audit no longer wipes the seller's last name; a re-assign with a new time tells the new person the new time; a replicated flat no longer inherits the token approval; a Form 3 re-submit no longer overwrites the key handover date after Form 9; the mail preview shows who really gets the mail; the bank picked from an IFSC or a cheque is the right one; an ask of "1,250" is no longer saved as 1.
- The Admin panel and My Properties are gone (user, 28 Dec). In the Supply Tracker, open a flat and press **Edit**: admins get every field, cancel and replicate; the POC, the field exec and their manager move the coming visit. That needs Supply Tracker = Full. "+ Society" is at the top of the Supply Tracker (admins), the visit calendar is the third view of Visits. Old links to the two pages open the flat.
- "Cancelled Pre Token" in that Edit popup opens the deal in Transaction Management, where "Cancel Pre-Token" is asked for with a reason and an admin approves it. Forms wrote that database directly; we only read it.
- Two people can't get the same OH ID, and a double click can't send a mail twice.

## Forms bugs copied as they are
- An ask with decimals (95.5) or an empty count on Form 2 fails to save.
- A cancelled visit can still be re-assigned or moved through the API, but the Edit button is only on a coming visit.
- A date, person or cancel change in the admin editor sends no WhatsApp and doesn't touch the calendar event.
- An overdue visit can't be re-assigned without also giving a new date.
- "Specify Other Documents" on Form 3 is never stored. Form 9 empties `remaining_amount` on every submit.
- "Performance Guarantee Forfeitable" and "Payment Structure" have a star but aren't enforced.
- An unfinished audit is lost if the phone closes the page.
