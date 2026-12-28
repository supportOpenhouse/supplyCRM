"""The ported app must import, build, and answer /api/cp/health against the real DB.

CP's own test (backend/tests/test_boot.py, 1a384fe), ported: CP's app is part of ours (create_app), the DB is the throwaway
one (cp_conftest), the path gains /cp. Run: python -m backend.tests.test_cp_boot
"""
from backend.app import create_app
from backend.tests.cp_conftest import client as make_client


def test_app_factory_builds():
    app = create_app()
    assert app is not None


def test_health_ok(client):
    resp = client.get("/api/cp/health")
    assert resp.status_code in (200, 503)          # 503 only if a pool is down
    body = resp.get_json()
    assert body["databases"]["app"] == "ok"        # app DB must be reachable


if __name__ == "__main__":
    test_app_factory_builds()
    test_health_ok(make_client())
    print("ok")
