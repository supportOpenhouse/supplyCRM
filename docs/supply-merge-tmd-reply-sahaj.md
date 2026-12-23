# Supply CRM merge: what TMD needs from Supply CRM

22 Dec 2026, from Saransh (TMD). This is a reply to `supply-merge-our-plan.md` and `supply-merge-inventory.md`.

Section 10 of the inventory ("Transaction Management: what can go wrong there") is accurate; I checked it against TMD's code. Follow all of it:
- the exact city and source text a flat needs to become a deal;
- never writing `is_dead` or `is_token_refunded` by mistake;
- one `email_token_request` row per send, in IST;
- the mail thread ids and subjects;
- never overwriting TMD's stamps;
- keeping `managed_team` up to date.

This note adds what the plan doesn't cover yet, and says what TMD will change on its side.

**In short:**
1. Moving to Render doesn't break TMD: nothing on TMD's side points at the supply apps.
2. The new login must keep TMD's staff mails working (section 2).
3. TMD trusts the supply key completely, so Supply CRM must check who may see a flat before calling TMD (section 3).
4. A few rules for writes to `properties` that TMD reacts to (section 4).
5. Read TMD's database with a read-only login only, and never write to it (sections 5 and 6).

---

## 1. Addresses: nothing changes for TMD

- TMD has no supply address in its code or settings. The supply apps call TMD; TMD never calls them. TMD stays at its current Render address.
- Supply CRM needs the same two settings the Tracker has: `TMD_API_URL` (TMD's address) and `TMD_SUPPLY_KEY` (the key; TMD calls it `SUPPLY_TRACKER_KEY`). Copy the values from the Tracker's Vercel settings, or ask me.
- Your new domain needs no change on TMD:
  - The four GETs in section 3 are server to server, so they don't involve CORS.
  - The upload endpoint already accepts any origin, because the ticket is the check.

## 2. Google login: keep TMD's staff mails working

This is decision D4. Your suggestion (keep Forms' Google client for any login that stores refresh tokens) is right. Here is what else the new login must keep.

### Why TMD depends on Forms' login

TMD sends these mails from the Gmail account of the staff member who clicks Send:
- Token Payment confirmation
- Booking Confirmation
- the replies in the Deal Terms thread: registry intimation, key handover acknowledgement, post-token cancellation, timeline pause, and the SD / AMF mails
- the acquisition price acknowledgement

TMD has no Google login of its own for this:
- It reads the refresh token Forms stores in the Properties DB, `users.google_refresh_token`. It looks the user up by email (case ignored) and only uses the token if `is_active` is true.
- It swaps that token for an access token using Forms' Google client id and secret (`backend/app/gmail.py`, `properties.user_refresh_token`).
- With the access token it makes two calls:
  - `gmail.send`: sends the mail.
  - `gmail.readonly`: searches the sender's own mailbox for the `{uid} - Token Request` or `{uid} - Openhouse Offer` thread, so the reply lands in that thread.
- TMD's own sign-in also checks Google ID tokens against the same client id.

**So whichever login replaces Forms' login also becomes TMD's mail login.**

### What to keep

1. **Use the same Google client.** Use Forms' OAuth client (same client id and secret) for any login that writes `users.google_refresh_token`.
   - A refresh token works only with the client that issued it. A token from Supply CRM's current client fails in TMD with `unauthorized_client`.
   - Add Supply CRM's redirect URI to that client. Don't remove any existing redirect URI or JavaScript origin: Forms needs its callback until its login is off, and TMD's site signs in through this client.

2. **Keep the same scopes, offline access and consent.** Forms asks for `profile email gmail.send gmail.readonly calendar.events` with `access_type=offline` and `prompt=consent` (`openhouse-forms/routes/auth.js:40`). Keep all of them:
   - TMD needs `gmail.send` and `gmail.readonly`.
   - Forms 1 and 2 need `calendar.events` for the visit invites.
   - Google only returns a refresh token when the consent screen is shown, so keep `prompt=consent`.

3. **Check what was granted before saving the token.** Google lets people untick single scopes on the consent screen.
   - If the token response's `scope` doesn't include both `gmail.send` and `gmail.readonly`, don't save the token. Ask the person to sign in again and allow mail.
   - If a narrower token overwrites a good one, TMD's mails break for that person, and nobody notices until they click Send.

4. **Never save an empty token.** If Google returns no refresh token, leave the stored one alone. Forms already does this (`openhouse-forms/server.js:81`): it only updates the column when a token came back.

5. **Save it in the same column, and let the latest one win.** Store it in Properties `users.google_refresh_token`, plus `google_access_token` as Forms does, on the row that matches the person's email. Don't move it to a new table: TMD reads only this column.

6. **Logging out must not revoke Google access.** Don't call Google's revoke endpoint on logout or on "force logout". Revoking removes the whole grant for this client, which kills the token TMD (and Calendar) uses for that person. Just end your own session.

7. **Leave the client's shared settings alone.**
   - Don't delete or rotate the client secret without telling us first. TMD holds it in its environment, and its mails stop the moment the old secret is disabled. If it has to change: you add the new secret, we update TMD, and only then is the old one removed.
   - Don't change the consent screen's user type or publishing status. An External app switched to "Testing" makes every refresh token expire after 7 days.

8. **Keep the user rows correct.** TMD uses a token only when `users.is_active` is true and `users.email` is the same address the person uses to sign in to TMD. Keep both right when you build user management (D1).

### How to check, before Forms' login goes off

Use one user who has signed in through Supply CRM:
1. **Check the scopes without sending anything.** Exchange their stored refresh token with Forms' client at `https://oauth2.googleapis.com/token`, then call `GET https://oauth2.googleapis.com/tokeninfo?access_token=…`. The `scope` it returns must include `gmail.send` and `gmail.readonly`.
2. **Do one real send.** Tell me and I'll send one mail from TMD as that user, on a test deal.

Both logins can run at the same time. Each sign-in saves a fresh token, and every one stays valid. Turn Forms' login off only after both checks pass.

## 3. TMD's supply API (the Tracker's Seller App box)

The Tracker uses these today. Supply CRM takes them over in Phase 1.

| Call | What it does |
|---|---|
| `GET /api/supply/seller-app?ohid=` | The seller's steps in the app, their papers, and the co-owner's KYC status |
| `GET /api/supply/seller-app/kyc-file?ohid=&id=&viewer=<email>` | A 5-minute link to one co-owner KYC file. TMD logs every opening on the deal, under `viewer` |
| `GET /api/supply/deal-terms?ohid=` | The deal page's Deal Terms & Bank card, as rows of text |
| `POST /api/supply/seller-app/papers/<slot>/files?ohid=` | The browser uploads a paper into the seller's app slot: multipart `file` + `ticket`, up to 30 MB |

**Rules:**

1. **The access check is yours.** TMD trusts anyone holding the key: no person and no role reaches it.
   - Before every call (and before signing an upload ticket), check that the person may see that flat, as the Tracker's `canSeeProperty` does. Use an exact name match, not the Tracker's substring match.
   - When Direct and CP RMs can sign in (Phase 0), they must not reach a flat's seller KYC or upload papers unless that flat is theirs to see.
2. **The key stays on your server.** The GETs are server to server, with the key in the `X-Supply-Key` header. Never send it to the browser.
3. **`viewer` must be the real person's email.** TMD's KYC opening log depends on it.
4. **Sign the upload ticket exactly like this:**
   - the ticket is base64url (no padding) of the JSON `{ohid, slot, by, name, exp}`, then `.`, then the hex HMAC-SHA256 of `"tmd-supply-upload." + that first part`, signed with the key;
   - `by` is the person's email; `exp` is in Unix seconds, at most 15 minutes ahead (the Tracker uses 10);
   - see `Supply-Closure-Tracker/supply-dashboard/api/_tmd.js`, `uploadTicket`.
5. **Check the receipt before logging the upload.** TMD's answer carries a `receipt`, signed the same way over `"tmd-supply-receipt." + first part`.
   - Write `seller_app_paper_uploaded` to your log only if the signature checks out and its `at` is within 15 minutes (`verifyReceipt` in the same file).
6. **You get your own key (a TMD change).** We'll give Supply CRM its own key, sent privately. Don't put it in docs or repos.
   - TMD will accept both keys while the Tracker and Supply CRM overlap.
   - Uploads from Supply CRM will be logged on the deal as "(Supply CRM)". Today the label "(Supply tracker)" is fixed in TMD's code.
   - The Tracker's key is switched off when the Tracker shuts.

## 4. Writing the Properties DB: what TMD reacts to

### 4.1 Checks must read the database, not your cache

Supply CRM's flats can be up to 10 minutes old on screen, and TMD writes many of the same columns. These checks must read the row inside the same write, not from the cache:
- the Cancelled Post Token lock, and anything that sets `is_token_refunded` or `is_dead`;
- "token request mail sent" (`token_request_email_sent`) before a token approval;
- "token paid" before a Form 3 resend moves a not-approved token back to pending;
- the Form 3 "already submitted" check.

A check on stale data can approve too early (a ₹0 deal then mails the seller its Deal Terms) or cancel a deal for good.

### 4.2 Cancellation log rows TMD reads (missing from the plan)

- **Log actions `cancelled_pre_token` and `cancelled_post_token`** (in `activity_logs`, any dashboard, with `actor_name`). TMD uses them to show who cancelled a deal that was cancelled on the supply side.
- **The `cancel_reason` text, written exactly as Forms writes it**: "Cancelled Post Token : reason" and "Cancelled Pre Token : reason". TMD removes that prefix to show the reason.

If either changes, cancelled deals in TMD show no reason and no name.

### 4.3 Form 3 as it is today (changed 18 to 22 Dec, after the inventory was written)

Port it from ohsupplyforms `main` at `abb9a32` or later.

**Submitting:**
- Submit works once. A second plain submit is refused (409), except for admins.
- Send for approval (Resend after the first time) saves any changed details first, then sends the mail.
- After "not approved", a resend moves the approval back to pending (`token_approval` and the `_by` / `_at` columns cleared) **only while the token isn't paid**, and logs `token_approval_reopened`.
- The page has no Draft and no PDF button. The PDF is still attached to the mail.
- The cancelled cheque is required unless the token is ₹0 or the model is Brokerage. A second send needs `force`.

**Models (`deal_model` is `Brokerage` or `Existing`; a page that doesn't send one keeps the stored value):**
- **Brokerage:**
  - write `seller_brokerage_pct` (above 0, at most 100) and `seller_brokerage_gst_inclusive`;
  - store the token, deposits and PG as ₹0 / empty, and rent as `N/A`;
  - Maintenance and Electricity can be Seller or OH;
  - the cheque is taken on Form 5, so Form 3 never writes it.
- **Existing:** the token defaults to ₹10,000. Co-owner KYC is taken on Form 5 only.
- TMD reads all of these, for Deal Terms and for the Brokerage-model logic.

**The PDF the seller sees:**
- The fee card says **"Service Fee"**, never "Brokerage".
- The model name isn't shown.
- TMD's Deal Terms PDF is drawn to match this template, so keep the look, or tell us if it changes.

### 4.4 Log names: you can log as "Supply CRM" (a TMD change)

The plan has you write Form 3 and admin-edit rows as `dashboard='Forms'`, because TMD's Remarks history reads only those. We'll change TMD to accept `dashboard='Supply CRM'` as well, so your rows can say where they came from.

What must stay the same:
- the action names (`token_request_submitted` with `is_draft`, `token_request_resubmitted`, `admin_edit`, `email_token_request`, `email_pending_amount`);
- the details shape (`details.changes.<field> = {old, new}`, including `token_remarks`).

Keep writing `Forms` until I confirm the TMD change is live. It will be live before your Form 3 is.

## 5. Reading TMD's database

- **We'll create a read-only database login for Supply CRM.** Don't use the `TMD_DATABASE_URL` Forms has, or any login that can write.
- **Send us the list of TMD tables and columns you read.** We'll keep them stable and warn you before changing one.
  - One we know of is Forms' "token paid" check: `finance_entries` with `kind='token_amount'`, `booking_id IS NULL` and a non-empty `reference`.
- **Keep your pool on TMD's database small.** It's TMD's production database.
- **After Forms is switched off,** we'll change the password Forms holds.

## 6. Cancelled Pre Token: don't port the direct write

Forms' admin panel cancels the deal by writing TMD's `deals`, `cancel_requests` and `activity_log` directly. That skips what TMD's own cancel does, including telling Core `deal.cancelled`, so the Seller App never hears about it.

Instead, TMD will add a supply endpoint for it, called with your key:
- It applies the same refusals as today: no deal, already cancelled, token paid, AMA signed.
- It cancels the deal the way TMD's own approval does, Core included.

I'll send the exact request shape when it's built. Keep the button admin-only, and leave it in Forms until the endpoint is live (decision D10).

## 7. What TMD will change, and when

| Change | Needed before |
|---|---|
| Supply CRM's own key; uploads labelled "(Supply CRM)" | Phase 1 swap (Seller App box) |
| Read-only database login | Supply CRM reads TMD's database (now, if it already does) |
| Remarks history and file stamps accept `dashboard='Supply CRM'` | Your Form 3 goes live (Phase 4) |
| Pre-token cancel endpoint | The admin panel moves (Phase 4) |
| TMD's "Sign in to the supply forms app once" error points to Supply CRM | The day Forms' login goes off |
| Change the TMD database password Forms holds | Forms is switched off |

Tell me the dates for Phase 1 and Phase 4 and I'll have each change ready a few days before.

## 8. Checks with TMD at each swap

Use the test homes OHGC1001 and OHGD1818 (Forms sends their mail to testers).

**Phase 1:**
- Open the Seller App box, Deal Terms and one KYC file from Supply CRM.
- Upload one paper. The TMD deal log should show it labelled "(Supply CRM)", and the KYC opening under the right person.

**Phase 4:**
- A test token request on your throwaway DB must create a TMD deal (as your plan says).
- Run the Google check in section 2.
- The row must appear in the deal's Remarks history.
- Mail replies must thread into the original token request mail.
