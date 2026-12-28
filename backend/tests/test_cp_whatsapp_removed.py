"""WhatsApp must be gone: no module, no routes; unrelated routes still registered.

CP's own test (backend/tests/test_whatsapp_removed.py, 1a384fe), ported: paths gain /cp, CP's backend is our backend/cp/.
Run: python -m backend.tests.test_cp_whatsapp_removed
"""
from backend.app import create_app


def _rules():
    app = create_app()
    return {str(r) for r in app.url_map.iter_rules()}


def test_no_whatsapp_routes():
    rules = _rules()
    banned = [
        "/api/cp/webhooks/interakt",
        "/api/cp/cron/send-cp-reminders",
        "/api/cp/admin/whatsapp/threads",
        "/api/cp/admin/whatsapp/threads/<phone>",
        "/api/cp/admin/whatsapp/threads/<phone>/send",
        "/api/cp/admin/submissions/<int:sid>/whatsapp",
    ]
    assert not any(b in rules for b in banned), f"whatsapp route still present: {rules & set(banned)}"


def test_core_routes_survive():
    rules = _rules()
    for keep in ["/api/cp/health", "/api/cp/me", "/api/cp/admin/submissions", "/api/cp/societies"]:
        assert keep in rules, f"missing expected route {keep}"


def test_no_services_whatsapp_import():
    import pathlib
    backend = pathlib.Path(__file__).resolve().parent.parent / "cp"
    hits = [p.name for p in backend.rglob("*.py")
            if "services_whatsapp" in p.read_text() and p.name != "test_whatsapp_removed.py"]
    assert hits == [], f"stray services_whatsapp import in {hits}"


if __name__ == "__main__":
    test_no_whatsapp_routes()
    test_core_routes_survive()
    test_no_services_whatsapp_import()
    print("ok")
