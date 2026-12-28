"""Guard the frozen contract: only WhatsApp removed (and, here, no Tickets: they stay in CP).

CP's own test (backend/tests/test_contract.py, 1a384fe), ported: paths gain /cp; MUST_KEEP is CP's whole list (the staff
modules' routes came with Task 2, the partner / OTP / sync ones with Task 3). CP's MUST_ADD (the Tickets routes) is turned
around: tickets were left in CP (user, 28 Dec), so they must be absent. Run: python -m backend.tests.test_cp_contract
"""
from backend.app import create_app

# The 61 frontend-facing + external endpoints that MUST remain, sampled at the
# blueprint level (full list in the design spec §11). We assert presence of a
# representative, high-risk subset plus the external-integration routes.
MUST_KEEP = {
    "/api/cp/health", "/api/cp/auth/send-otp", "/api/cp/auth/verify-otp", "/api/cp/auth/logout", "/api/cp/me",
    "/api/cp/my-rm", "/api/cp/rm-contacts", "/api/cp/societies", "/api/cp/media/upload",
    "/api/cp/submissions", "/api/cp/check-duplicate", "/api/cp/admin/submissions",
    "/api/cp/admin/activity-log", "/api/cp/admin/staff-users",
    "/api/cp/sync/collated-data", "/api/cp/sync/channel-partners", "/api/cp/sync/submissions",
}
TICKETS = {
    "/api/cp/tickets", "/api/cp/tickets/pending-count", "/api/cp/tickets/<int:ticket_id>",
    "/api/cp/tickets/<int:ticket_id>/reply", "/api/cp/tickets/<int:ticket_id>/close",
    "/api/cp/tickets/<int:ticket_id>/reopen",
}
MUST_REMOVE = {
    "/api/cp/webhooks/interakt", "/api/cp/cron/send-cp-reminders",
    "/api/cp/admin/whatsapp/threads", "/api/cp/admin/submissions/<int:sid>/whatsapp",
}


def test_contract():
    rules = {str(r) for r in create_app().url_map.iter_rules()}
    assert MUST_KEEP <= rules, f"missing frozen endpoints: {MUST_KEEP - rules}"
    assert not (TICKETS & rules), f"tickets endpoints present (they stay in CP): {TICKETS & rules}"
    assert not (MUST_REMOVE & rules), f"whatsapp endpoints still present: {MUST_REMOVE & rules}"


if __name__ == "__main__":
    test_contract()
    print("ok")
