"""Read by gunicorn from its working directory (Render runs it in backend/)."""


def post_worker_init(worker):
    """Keep the slow caches loaded in each worker. Not in create_app: Render passes --preload (GUNICORN_CMD_ARGS),
    so create_app runs in the master; its keep-warm threads held the caches' load locks when the workers forked,
    and every worker then waited on those locks forever (Dec 21 outage: even /api/health hung)."""
    from backend.api import partners, payouts, units
    for c in (units._flats, partners._raw, payouts._raw):
        c.keep_warm()
