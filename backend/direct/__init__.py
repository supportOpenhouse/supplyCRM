"""Direct Inventory's backend, copied as it is (Phase 2). Shares our app, databases and sign-in; everything of its own lives here."""
from flask import Flask


def register(app: Flask) -> None:
    from .api import activity, ai_calls, auth, bonvoice, geo, home, inventory, post_token, presets, sync, users, visits
    for bp in (auth.bp, activity.bp, geo.bp, home.bp, inventory.bp, post_token.bp, presets.bp, users.bp, visits.bp,
               ai_calls.bp, bonvoice.bp, sync.bp):
        app.register_blueprint(bp)
