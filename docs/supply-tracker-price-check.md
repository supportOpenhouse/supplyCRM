# Price check: what the Supply Closure Tracker needs to build

Status: 16 December 2026. Supply CRM's side is built and tested, but not deployed yet. The Tracker's side is not built.

## What it is

When a visit is completed, a POC from another micro market finds 5 brokers' listings for that society on the online portals (99acres, MagicBricks and so on). They call the brokers on their own phone and write down the answers in Supply CRM. The POC then submits a price band, which shows on the OH ID.

Supply CRM owns the whole feature: tables, assignment, rules and the screen. The Tracker shows a status on each lead and opens Supply CRM's screen in a popup. Supply CRM will replace the Tracker, so the Tracker's part is kept small and easy to delete.

## Where things stand

| Part | Owner | Status |
|---|---|---|
| Table `supplycrm_price_checks` in the Properties DB | Supply CRM | Live, empty |
| Table `supplycrm_price_check_listings` in the Properties DB | Supply CRM | Live, empty |
| Finding completed visits, sharing checks, picking the POC, saving every 10 minutes | Supply CRM | Built, not switched on yet |
| Price check screen, listing form, price band | Supply CRM | Built, not deployed yet |
| Status endpoint, popup login and popup page (contract below) | Supply CRM | Built, not deployed yet |
| Lead status, "My price checks" button, popup | **Tracker** | Not built |

The Tracker can build its part now against sample data, and test it end to end once Supply CRM is deployed with the shared key.

## Rules already decided

- One check covers every flat of the same society and BHK for 15 days. A lead can therefore show a check that was done for a different OH ID.
- The assigned POC had no visit in that micro market in the last 60 days. They can be from any city. The person with the fewest open checks gets it, and the same city only breaks a tie.
- A check is due 48 hours after it is created, which is within 10 minutes of the visit being completed. Visits completed in the 2 days before go-live also get a check.

## What the Tracker builds

### 1. Settings

| Variable | Value |
|---|---|
| `SUPPLY_CRM_URL` | `https://ohsupplycrm.vercel.app`, no trailing slash. Status and popup both use it |
| `SUPPLY_CRM_KEY` | Shared secret, the same on both sides. Server only, never sent to the browser |

### 2. One server file: `api/price-check.js`

Both requests start with `requireAuth`.

**`GET /api/price-check`** returns the status of the leads this user can see.
- Call `GET {SUPPLY_CRM_URL}/api/price-checks/status` with the header `X-Supply-Key`.
- Keep only the OH IDs that pass `canSeeProperty`, the same rule as `/api/properties`.

**`GET /api/price-check?open=1&uid=OHNC1022`** returns `{ "url": "..." }` for the popup.
- With a `uid`: check `canSeeProperty` first, and answer 403 if it fails.
- Without a `uid`: open the user's own list of checks. Any logged-in user may ask for this.
- The address is `{SUPPLY_CRM_URL}/embed/price-check#ticket=<ticket>`. Keep the ticket after the `#`, so it stays out of server logs.

### 3. The ticket

Use the same format as `uploadTicket` in `api/_tmd.js`, with a different prefix:

```
base64url(JSON) + "." + hex HMAC-SHA256(SUPPLY_CRM_KEY, "supplycrm-price-check." + base64url(JSON))

JSON: { "email": "...", "name": "...", "uid": "OHNC1022" or null, "exp": <unix seconds, 2 minutes from now> }
```

Make a new ticket each time the popup opens. `name` goes into the history as the person who made each change. Supply CRM checks the ticket and starts its own session, which can only open price checks and lasts 12 hours. Supply CRM also decides who may add listings, submit or reassign, so the Tracker doesn't need those rules.

### 4. One screen file: `public/pricecheck.js`

Load it in `index.html` before `render.js`.

**Status line on each lead.** Add it next to `tokenStatusLine(p, status)` in `render.js`.

| `state` | Show |
|---|---|
| `unassigned` | Price check: needs a POC |
| `open` | Price check 3/5 (in red when `overdue` is true) |
| `done` | ₹8,000–8,500 / sq ft, with the confidence |
| OH ID not in the answer | Nothing |

Clicking the line opens the popup for that OH ID.

**"My price checks" button** in the top bar, next to `tokenAttentionButton()`. This one is essential. An assigned POC works in another micro market, so they usually **can't see the lead in their Tracker list**. The button is how they reach their work.

**Popup** with an iframe pointing at `url`. The page inside has its own title and close button, so the popup is just a large box (about 1,100 px wide and 90% of the height; full screen on phones) with no header of its own.

> Add the popup directly to `document.body`, not inside `#app` or `#overlays`. `render()` and `renderOverlays()` rebuild those, which would reload the iframe and wipe a half-filled form.

Listen for two messages from the iframe (`event.data` is the plain text below), and ignore any whose `event.origin` is not Supply CRM's:

| Message | Do |
|---|---|
| `price-check:changed` | Fetch the statuses again |
| `price-check:close` | Close the popup |

## Status answer from Supply CRM

```json
{
  "OHNC1022": { "state": "open", "brokers": 3, "needed": 5, "overdue": false, "due_at": "2026-12-18T09:30:00Z", "poc": "Name", "shared_from": null },
  "OHNC1040": { "state": "done", "psf_low": 8000, "psf_high": 8500, "confidence": "high", "shared_from": "OHNC1022" }
}
```

`shared_from` is the OH ID the check was done for, when it was a different flat.

Not every field is always there: `done` has the price band, `open` and `unassigned` have the progress. `poc` is null when `unassigned`.

| Answer | Meaning |
|---|---|
| 401 from `/status` | The key is missing or different on one side |
| `{}` | No price checks yet |

## Who can do what in the popup

Supply CRM matches the ticket's `email` to an active person in the Forms `users` table, on every request.

| Person | Can |
|---|---|
| The POC on the check | Add and correct listings, submit the price band |
| Manager (`is_manager`) | The same for their `managed_team`'s checks and for checks without a POC. Also change the POC, or close with fewer than 5 |
| Top managers and admins | The same for every check |
| Anyone else with a ticket for a flat | Look only |

The Tracker's own admin role is not used. A Tracker admin who isn't an admin or manager in Forms can only look.

## What the Tracker should not build

- **No reads or writes on the `supplycrm_` tables.** They are in the same database, but shared checks and progress are worked out in Supply CRM.
- No calling, listing form, price band form or reassignment screen.
- No assignment rules or scheduled job.
- No copy of the result in `properties`, including `price_score` and `pricing_comments`.

## Done when

- [ ] A POC with an assigned check can open it from "My price checks", even if the lead isn't in their list.
- [ ] Asking for another team's OH ID returns 403.
- [ ] The key never appears in the browser.
- [ ] A half-filled form survives the Tracker refreshing behind it.
- [ ] If Supply CRM is down, the Tracker still loads and simply shows no price check status.

## When the Tracker is retired

Delete `api/price-check.js`, `public/pricecheck.js`, its script tag, the two lines in `render.js` and the two settings. No data has to move.

## Also decided

- Brokers come from the online portals only, not from our channel partner list.
- Calls are not recorded or timed. Only the written answers are kept.
- A manager can close a check with fewer than 5 brokers by giving a reason. `brokers` can therefore be below `needed` when `state` is `done`.

None of these change the Tracker's work.
