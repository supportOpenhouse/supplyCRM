# Openhouse Supply CRM

Planned successor to the **CP Inventory Portal** and **Direct Inventory Portal**, built on Direct's stack and conventions
(Flask + raw SQL + psycopg2 `RealDictCursor`, React 18 + Vite + react-router v6, one `styles.css`, Google OAuth @openhouse.in → JWT).

First module: **Analytics** (leadership: admin + manager) with a toggle between
- **CP Behaviour**: live port of `CP Behaviour Analysis.html` (CP portal DB)
- **Direct Leads**: live port of `Direct Inventory - Lead Funnel and TAT Analysis.html` (Direct app DB)

## Data
| Env | DB | Access |
|---|---|---|
| `DATABASE_URL` | Direct Inventory app DB: `users` (login), `inventory`, `activity_log` | read; login writes one `activity_log` row (`metadata.app = 'supplycrm'`) |
| `CP_DB_URL` | CP Inventory Portal app DB: `submissions`, `submission_events`, `channel_partners` | read-only |
| `PROPERTIES_DB_URL` | Forms / properties DB | read-only, unused so far |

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
.venv/bin/python -m backend.tests.test_cp_behaviour   # CP counting rules
node frontend/scripts/parity-direct.mjs               # Direct maths == original report's maths
cd frontend && npm run build
```

## Deploy
Same as Direct: backend on Render (`backend/render.yaml`, root dir `backend`, `gunicorn wsgi:app`), frontend on Vercel
(`frontend/vercel.json`; point the `/api` rewrite at the new Render hostname). Add the deployed origin to the Google OAuth client's authorised JavaScript origins.
