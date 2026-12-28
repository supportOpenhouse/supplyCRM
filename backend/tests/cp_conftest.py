"""CP's backend/tests/conftest.py (1a384fe), ported for its tests copied here (test_cp_home_trend, test_cp_select_all).

graph() builds CP's staff graph on the throwaway DB (reset first, so no teardown): two managers + two RMs (rm reports to
BOTH managers, rm2 to nobody), an admin, a CP owned by rm, and one submission. The port's only changes: each person has
an email and signs in with OUR token (throwaway.bearer), as CP staff do here, so the admin row has role 'admin'; CP signed
its own JWTs instead (those are partner sessions here, off until CP_PARTNER_API=1).
full(*emails) lets CP staff save, for every CP test: a CP row alone may only look.
"""
import time

from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_forms_user
from backend.tests.throwaway import bearer, seed

throwaway.use()
throwaway.no_http()


def full(*emails):
    """CP Inventory = Full on the Users page (a Forms row each): CP's own rules then decide what they may save."""
    for e in emails:
        seed_forms_user(e, name=e, supplycrm_access={"cp": "full"})


def client():
    app = create_app()
    app.testing = True
    return app.test_client()


def graph() -> dict:
    throwaway.reset()
    tag = f"pytest-{int(time.time())}"
    ids = {}
    ids["manager"] = seed("cp", "rms", name=f"{tag}-mgr", phone="+91 9000000001", is_manager=True, is_viewer=False,
                          email="mgr@openhouse.in")["id"]
    ids["manager2"] = seed("cp", "rms", name=f"{tag}-mgr2", phone="+91 9000000006", is_manager=True, is_viewer=False,
                           email="mgr2@openhouse.in")["id"]
    ids["rm"] = seed("cp", "rms", name=f"{tag}-rm", phone="+91 9000000002", is_manager=False, is_viewer=False,
                     manager_ids=[ids["manager"], ids["manager2"]], email="rm@openhouse.in")["id"]
    ids["rm2"] = seed("cp", "rms", name=f"{tag}-rm2", phone="+91 9000000003", is_manager=False, is_viewer=False,
                      email="rm2@openhouse.in")["id"]
    ids["admin"] = seed("cp", "channel_partners", cp_code=f"{tag}-A", name=f"{tag}-admin", phone="9000000004", is_admin=True,
                        is_active=True, role="admin", email="admin@openhouse.in")["id"]
    ids["cp"] = seed("cp", "channel_partners", cp_code=f"{tag}-C", name=f"{tag}-cp", phone="9000000005", is_admin=False,
                     is_active=True, rm_id=ids["rm"])["id"]
    row = seed("cp", "submissions", cp_id=ids["cp"], society_name=f"{tag}-society", status="Submitted")
    ids["submission"] = row["id"]
    ids["public_id"] = row.get("public_id")
    full("admin@openhouse.in", "mgr@openhouse.in", "mgr2@openhouse.in", "rm@openhouse.in", "rm2@openhouse.in")
    ids["headers"] = {"admin": bearer("admin@openhouse.in"), "manager": bearer("mgr@openhouse.in"), "manager2": bearer("mgr2@openhouse.in"),
                      "rm": bearer("rm@openhouse.in"), "rm2": bearer("rm2@openhouse.in")}
    return ids
