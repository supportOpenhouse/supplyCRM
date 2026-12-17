# Openhouse Supply CRM

Planned successor to the **CP Inventory Portal** and **Direct Inventory Portal**, built on Direct's stack and conventions
(Flask + raw SQL + psycopg2 `RealDictCursor`, React 18 + Vite + react-router v6, one `styles.css`, Google OAuth @openhouse.in → JWT).

First module: **Analytics** (Direct admins only) with a toggle between
- **CP Behaviour**: live port of `CP Behaviour Analysis.html` (CP portal DB)
- **Direct Leads**: live port of `Direct Inventory - Lead Funnel and TAT Analysis.html` (Direct app DB)

**Home** (admins, read-only, the landing page): today's work, what needs attention, and this month by source (`backend/services/home.py`).

**Pipeline · Units · Unit page** (admins, read-only): one row per flat, merged from Direct leads, CP submissions and Forms records.
The matching and stage rules are at the top of `backend/services/units.py`. The merged list is cached for `UNITS_TTL_MINUTES` (default 10).

**Visits** (admins, read-only): week by field exec, today, overdue and completion, derived from the same merged flats (`backend/services/visits.py`).

**Price checks** (admins): after a visit, a POC from another micro market finds 5 brokers' listings for that society on the online portals, calls them on their own phone, writes down the answers and settles a price band (`backend/services/price_checks.py`).
A job hands out the checks every 10 minutes. The Supply Closure Tracker opens the same screen in a popup (`docs/supply-tracker-price-check.md`); both sides need the same `SUPPLY_CRM_KEY`. Going live: deploy, and create the `supply-crm-price-checks` cron from `backend/render.yaml` with `PROPERTIES_DB_URL` and `PRICE_CHECKS_FROM` (visits completed from that moment on get a check: set it to 2 days before go-live).

**Match review** (admins): pairs that are probably one flat (`backend/services/matches.py`). Answers are saved in `supplycrm_match_decisions` and change how the CRM merges flats; the portals' own tables are not touched.

**Approvals** (admins, read-only): token requests and what was decided on them. Tokens are approved in the Supply Closure Tracker, not here.

**CP payouts** (admins, read-only): what we owe and have paid the partners who brought us flats, by deal or by partner (`backend/services/payouts.py`). Each payout sits at one step: keys pending, bill awaited, bill in approval, to pay, paid. Deals from before 18 Sep 2026 were billed offline and are kept apart. Bills and payments are handled in Transaction Management.

**Performance** (admins, read-only): visits, tokens requested, signed AMAs and token value by city, micro market and person, one month against the one before (`backend/services/performance.py`).

**Channel partners** (admins, read-only): every CP with what they sent, what came of it and the last call (`backend/services/partners.py`), plus a page per partner.

## Data
| Env | DB | Access |
|---|---|---|
| `DATABASE_URL` | Direct Inventory app DB: `users` (login), `inventory`, `activity_log` | read; login writes one `activity_log` row (`metadata.app = 'supplycrm'`). This app's own tables live here too, all named `supplycrm_*`: run `backend/migrations/001*.sql` |
| `CP_DB_URL` | CP Inventory Portal app DB: `submissions`, `submission_events`, `channel_partners` | read-only |
| `MEETINGS_DATABASE_URL` | Openhouse Meetings app DB: `call_history`, `users` | read-only. **Required** for Channel partners |
| `TMD_DATABASE_URL` | Transaction Management app DB: `deals`, `finance_entries`, `cp_bill_submissions` | read-only. **Required** for CP payouts |
| `PROPERTIES_DB_URL` | Forms / properties DB: `properties`, `cp_inventory_status`, `master_societies`, `property_notes`, `activity_logs` | read, plus price checks: `supplycrm_price_checks`, `supplycrm_price_check_listings` (`backend/migrations/002` and `003`, run on THIS DB) and their history in `activity_logs`. **Required** |

Results are cached in-process for `ANALYTICS_TTL_HOURS` (default 6). Admins can recompute with **Refresh now**.
Counting rules are documented at the top of `backend/services/cp_behaviour.py` and `backend/services/direct_funnel.py`.

## Run locally
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
.venv/bin/python -m backend.app            # http://localhost:5070  (needs backend/.env)
cd frontend && npm install && npm run dev  # http://localhost:5174, proxies /api → :5070
```

## Checks
```bash
.venv/bin/python -m backend.tests.test_units           # flat matching + stage rules
.venv/bin/python -m backend.tests.test_partners        # what counts as a partner's
.venv/bin/python -m backend.tests.test_approvals       # token request lists
.venv/bin/python -m backend.tests.test_home           # month comparison and today's lists
.venv/bin/python -m backend.tests.test_performance    # months, people and places
.venv/bin/python -m backend.tests.test_payouts        # ledger lines, boxes and partners
.venv/bin/python -m backend.tests.test_matches         # match finder
.venv/bin/python -m backend.tests.test_price_checks    # who gets a price check
.venv/bin/python -m backend.tests.test_visits          # visit status, week grid, completion
.venv/bin/python -m backend.tests.test_cp_behaviour   # CP counting rules
node frontend/scripts/parity-direct.mjs               # Direct maths == original report's maths
cd frontend && npm run build
```

## Deploy
Same as Direct: backend on Render (`backend/render.yaml`, root dir `backend`, `gunicorn wsgi:app`), frontend on Vercel
(`frontend/vercel.json`; point the `/api` rewrite at the new Render hostname). Add the deployed origin to the Google OAuth client's authorised JavaScript origins.
