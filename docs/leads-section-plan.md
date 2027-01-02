# Leads section: build plan

Status: draft for review, 2 Jan 2027. Based on the "Openhouse Supply OS" prototype (Leads view) and the code at commit 780609c.

## What we are building

A new **Leads** page in the main sidebar of Supply CRM. It shows Direct, scraper and CP leads in one list, in the prototype's format:

1. **Stage funnel** along the top: All, Lead, Active lead, Qualified, Call not received, Follow up, Visit scheduled, Post visit, Rejected, Visit cancelled. Clicking a stage filters the table.
2. **Table**, one row per lead: OH ID, Source, City, Society, Tier, BHK, Floor, Area, Asking, OH price, Variation, Stage, Next, Seller, RM, Created.
3. Clicking a row opens it in place, with six tabs:
   - **Timeline**: calls, comments, stage changes and edits, newest first and grouped by day, with filters (Everything, Calls, Comments, Stages & updates), an "Add a comment" box and a "Log call" button.
   - **Lead details**: seller, phone, source or CP, assigned RM, society, tower and unit, configuration, floor, asking, OH price, variation, follow-up, locality, created. Has a stage dropdown.
   - **Qualification**: the same six questions as the prototype (asking price, where the seller lives, urgency to sell, occupancy, loan on property, reason for selling), an "n of 6 answered" bar, and **Save** and **Save & mark qualified**.
   - **Call trail**: every call to the seller from the Meetings app (and Bonvoice), each with its connected or not connected result, duration, RM and recording player. A **See call transcript** button opens the transcript and AI summary. The lead's journey events appear in the same list.
   - **Society & pricing**: everything the prototype shows (tier and target, society facts, Pricing, Sizes in society, Our inventory, Competitor inventory, Registry, and "Full dossier in pricing app").
   - **Notes**.

The Direct section's own Leads, Qualified Leads and Follow Ups pages stay as they are until the team is happy with the new page.

## Where the data already is

| Need | Source today | Notes |
|---|---|---|
| Direct and scraper leads | Direct DB `inventory` | Already read into the merged-flats cache (`services/units.py`, `from_direct`). |
| CP leads | CP DB `submissions` | Already read (`from_cp`). |
| Society, tier, micro market | Properties DB society table | Already read (`SOCIETY_SQL`). |
| OH price | Direct DB `oh_pricing` (weekly sheet) | Already matched by society, BHK and area. |
| Calls, recordings, transcripts, AI summary | Direct DB `meeting_app_calls`, synced from the Meetings app every 10 min | Already shown in Direct's call popup (`MeetingCallModal.jsx`, `/api/direct/bonvoice/meeting-calls/<id>`). Matched to a lead by seller phone. |
| Stage history and edits | Direct DB `activity_log`, CP DB `submission_events` | Already merged into a timeline (`services/unit_detail.py`). |
| Comments | Supply CRM notes (`api/notes.py`) | Already exists. |
| **Qualification answers** | **Nowhere** | New table, see below. |
| **Pricing app data** (sizes, competitor stock, registry, rent and yield, tier evidence) | **Not connected** | Waiting on DB or API access from the pricing app's owner. |

## New pieces

1. **Qualification storage.** New table `supplycrm_lead_qualification` (lead ref, the six answers, who saved it, when). It goes in the Properties DB next to the other `supplycrm_*` tables, as migration `006`. We don't add columns to the Direct or CP databases, because both portals are still live.
2. **Logs.** Every save (qualification, stage change, edit, comment) writes a row with who, when, the field, and the old and new values. It shows in the lead's Timeline and on the Logs page.
3. **Stage changes** go through the paths that already write to each portal: Direct's stage update, which keeps Direct's own rules, and the CP portal's status update on the write DB. No new direct writes to either database.
4. **Pricing connector.** A small backend module that reads the pricing app for a society and caches the result. Until access arrives, the Society & pricing tab shows what we already have (tier, society facts, OH price, asking vs OH, our own inventory in the society) and marks the other sub-tabs "connect the pricing app".
5. **API**: `GET /api/leads` (list, stage counts, filters, scoped to the viewer) and `GET /api/leads/<ref>` (all six tabs' data), `PUT /api/leads/<ref>/qualification`, and `POST /api/leads/<ref>/stage`.

## Who can see and change what

This uses the access model from 28 Dec (`services/access.py`), with a new `leads` page under the existing settings:
- **RMs** see and edit the leads assigned to them (Direct: assigned RM; CP: listing RM or the partner's RM).
- **Managers** see and edit their team's leads.
- **Admins** see and edit everything.
- Read-only people (and anyone using View as) can open everything but can't save.

## Decisions needed

**D1. How CP statuses map to the lead stages.** CP submissions don't have Active, Call not received or Follow up. The proposal:

| CP status | Lead stage |
|---|---|
| Submitted | Lead |
| Visit Requested | Qualified |
| Visit Scheduled | Visit scheduled |
| Visit Completed, Offer, Closure | Post visit |
| Rejected, Price Rejected | Rejected |
| Visit Cancelled | Visit cancelled |

For a CP lead, "Save & mark qualified" would set the CP status to Visit Requested. Is that right, or should CP leads keep their own statuses?

**D2. Pricing app access.** Who owns openhouse-property-intelligence, and is it a database (connection string) or an API (URL and key)? The Society & pricing tab's sub-tabs fill in as soon as we have it.

**D3. Duplicates.** When the same flat comes in from Direct and a CP, do we show two lead rows (one per source, the prototype's way) or one? Proposal: one row per lead, with a "Also from CP / Direct" tag linking the other.

## Build order

1. Backend list and detail endpoints, reading from the existing merged cache. The page works read-only: funnel, table, Timeline, Lead details, Call trail with recordings and transcripts, Notes, and the pricing tab with the data we have.
2. Qualification table, Save and Save & mark qualified, logs.
3. Stage changes and inline edits, Log call.
4. Pricing app connector, once D2 is answered.
5. Add CP leads' stage writes once D1 is answered.

Each step goes to a branch and a preview first, then to main when checked.
