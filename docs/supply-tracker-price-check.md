# Price check: what the Supply Closure Tracker needs to build

Status: 17 December 2026. Both sides are built and tested together on a local copy. Supply CRM is creating checks. The API version described here replaces the earlier iframe popup and is not deployed yet on either side.

## What it is

When a visit is completed, a POC from another micro market finds 5 brokers' listings for that society on the online portals (99acres, MagicBricks and so on). They call the brokers on their own phone and write down the answers in Supply CRM. The POC then submits a price band, which shows on the OH ID.

Supply CRM owns the data, assignment and rules, and offers them through an API. The Tracker draws its own screens on top of it. Supply CRM will replace the Tracker, so the Tracker's part is kept small and easy to delete.

## Where things stand

| Part | Owner | Status |
|---|---|---|
| Table `supplycrm_price_checks` in the Properties DB | Supply CRM | Live |
| Table `supplycrm_price_check_listings` in the Properties DB | Supply CRM | Live |
| Finding completed visits, sharing checks, picking the POC, saving every 10 minutes | Supply CRM | Live since 17 December |
| Price check screen, listing form, price band | Supply CRM | Deployed |
| API for the Tracker (below) | Supply CRM | Built, not deployed yet. Needs `SUPPLY_CRM_KEY` on Render |
| Lead status, "Price checks" button, window | **Tracker** | Built, not deployed yet |

To switch it on, set the settings below, deploy Supply CRM, then deploy the Tracker.

## Rules already decided

- One check covers every flat of the same society and BHK for 15 days. A lead can therefore show a check that was done for a different OH ID.
- The assigned POC had no visit in that micro market in the last 60 days. They can be from any city. The person with the fewest open checks gets it, and the same city only breaks a tie.
- A check is due 48 hours after it is created, which is within 10 minutes of the visit being completed. Visits completed in the 2 days before go-live also get a check.

## How it connects

The Tracker draws its own screens, in its own style. Its server calls Supply CRM's API. The browser never talks to Supply CRM and never sees the key.

| Tracker setting (Vercel) | Value |
|---|---|
| `SUPPLY_CRM_URL` | `https://ohsupplycrm.vercel.app`, no trailing slash |
| `SUPPLY_CRM_KEY` | Shared secret, the same as `SUPPLY_CRM_KEY` on Supply CRM's backend. Server only |

### Signing in

`GET /api/price-checks/status` takes the header `X-Supply-Key: <key>`. Every other request is made for one person, with a fresh ticket in the header `X-Supply-Ticket`:

```
base64url(JSON) + "." + hex HMAC-SHA256(SUPPLY_CRM_KEY, "supplycrm-price-check." + base64url(JSON))

JSON: { "email": "...", "name": "...", "uid": "OHNC1022" or null, "exp": <unix seconds, 2 minutes from now> }
```

- `name` goes into the history as the person who made the change.
- `uid` is the lead the check was opened from. Set it only after `canSeeProperty` passes: it lets the person look at that lead's check even if it isn't theirs.

### Supply CRM's API (`/api/price-checks`)

| Request | Does |
|---|---|
| `GET /status` | Short status of every flat (below) |
| `GET ?queue=todo\|unassigned\|done&page=1` | The checks this person may work on, with a count per queue |
| `GET /<id>` | One check: listings, prices, POCs to pick from, and `can` = `{ view, work, manage }` |
| `GET /<id>/seen?phone=&url=` | Another check that used this broker or listing in the last 15 days, or null |
| `POST /<id>/listings`, `PUT /<id>/listings/<listing id>` | Add or correct a listing. Prices in rupees |
| `POST /<id>/assign` | `{ user_id }` |
| `POST /<id>/submit` | `{ psf_low, psf_high, confidence, reason }`. `reason` only with fewer than 5 brokers |

Errors come as `{ "error": "..." }`, written for the person reading them: 400 wrong input, 401 wrong key or expired ticket, 403 not allowed, 404 no such check, 409 refused by a rule.

### The Tracker's files

- `api/price-check.js`: the only file that calls Supply CRM.
- `public/pricecheck.js`: the line under each lead's status, the "Price checks" button, and the window. The window sits on `document.body`, because `render()` and `renderOverlays()` rebuild `#app` and `#overlays`.

The button is essential. An assigned POC works in another micro market, so they usually can't see the lead in their own list.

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

## Who can do what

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
- No rules of its own: what to show or allow comes from `can` and from the API's answers.
- No assignment rules or scheduled job.
- No copy of the result in `properties`, including `price_score` and `pricing_comments`.

## Done when

- [x] A POC with an assigned check can open it from "Price checks", even if the lead isn't in their list.
- [x] Asking for another team's OH ID returns 403.
- [x] The key never appears in the browser.
- [x] A half-filled form survives the Tracker refreshing behind it.
- [x] If Supply CRM is down, the Tracker still loads and simply shows no price check status.

## When the Tracker is retired

Delete `api/price-check.js`, `public/pricecheck.js`, its script tag, the lines in `render.js` and `api.js`, the `.pc-*` styles and the two settings. No data has to move.

## Also decided

- Brokers come from the online portals only, not from our channel partner list.
- Calls are not recorded or timed. Only the written answers are kept.
- A manager can close a check with fewer than 5 brokers by giving a reason. `brokers` can therefore be below `needed` when `state` is `done`.

None of these change the Tracker's work.
