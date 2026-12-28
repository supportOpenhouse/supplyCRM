"""Supply Forms (Phase 4): Forms 2, 3, 5, 9, the Supply Tracker's Edit (admin.py, visit.py) and the external visit API, at /api/forms/*.
Ported from ohsupplyforms main `4d4f226` (openhouse-forms/): same paths under /api/forms, same request bodies, same SQL, same logs (dashboard
'Forms': Transaction Management and our own counts read those rows). Everything of its own lives in this package.

config.FORMS_OPEN is the one switch: always on on our Render web service, off elsewhere. Off: our admins may look at the screens, nobody else sees them, every save
is refused and the external API answers 503, so a visit or a token mail can't go out from both apps."""
from flask import Flask


def register(app: Flask) -> None:
    from . import admin, co_owner, external, final, options, token_request, visit
    for module in (options, visit, token_request, co_owner, final, admin, external):
        app.register_blueprint(module.bp)
