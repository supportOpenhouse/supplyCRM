"""Tests for `?all=true` (Select all) and the set-based bulk-status rewrite.

CP's own test (backend/tests/test_select_all.py, 1a384fe), ported: the graph is cp_conftest's (throwaway DB, our sign-in),
paths gain /cp, SQL goes through throwaway's local connection, and the fixture's teardown is gone (graph() resets the
throwaway DB instead). Run: python -m backend.tests.test_cp_select_all
Rows are isolated by a unique society_name and found via the `search` param
(which does `s.society_name ILIKE %s`).
"""
import time

from backend.tests import throwaway
from backend.tests.cp_conftest import client as make_client
from backend.tests.cp_conftest import graph as make_graph


def many(graph):
    """Insert 20 'Submitted' submissions under the fixture CP, uniquely tagged."""
    conn = throwaway._connect("cp")
    tag = f"pytest-all-{int(time.time() * 1000)}"
    ids = []
    with conn:
        with conn.cursor() as cur:
            for _ in range(20):
                cur.execute(
                    "INSERT INTO submissions (cp_id, society_name, status) "
                    "VALUES (%s, %s, 'Submitted') RETURNING id",
                    (graph["cp"], tag),
                )
                ids.append(cur.fetchone()["id"])
    conn.close()
    return {"tag": tag, "ids": ids, "graph": graph}


def test_all_true_returns_every_matching_row(client, many):
    h = many["graph"]["headers"]["admin"]
    tag = many["tag"]

    paged = client.get(f"/api/cp/admin/submissions?search={tag}&limit=5", headers=h)
    assert paged.status_code == 200
    assert len(paged.get_json()["submissions"]) == 5

    everything = client.get(f"/api/cp/admin/submissions?all=true&search={tag}", headers=h)
    assert everything.status_code == 200
    assert len(everything.get_json()["submissions"]) == 20


def test_all_true_ignores_limit(client, many):
    h = many["graph"]["headers"]["admin"]
    r = client.get(f"/api/cp/admin/submissions?all=true&limit=5&search={many['tag']}", headers=h)
    assert r.status_code == 200
    assert len(r.get_json()["submissions"]) == 20


def test_bulk_status_counts_and_from_status(client, many):
    """Set-based rewrite must reproduce the old loop's counts exactly."""
    h = many["graph"]["headers"]["admin"]
    ids = many["ids"]
    conn = throwaway._connect("cp")
    try:
        with conn:
            with conn.cursor() as cur:
                # ids[0]: already at target -> skipped
                cur.execute("UPDATE submissions SET status='Closure' WHERE id=%s", (ids[0],))
                # ids[1]: AUTO_ONLY stage -> skipped
                # PORT: CP's test is older than CP's own rule. Since CP 5f2a7e4 bulk-status skips rows LINKED to a property
                # (forms_uid set), not AUTO_ONLY stages: an unlinked 'Offer' row is moved (CP's code at 1a384fe gives
                # updated 18, skipped 1 here). So this row is also linked, which keeps the test's counts on CP's current rule.
                cur.execute("UPDATE submissions SET status='Offer', forms_uid='U-linked' WHERE id=%s", (ids[1],))
                # ids[2]: soft-deleted -> out of scope
                cur.execute("UPDATE submissions SET deleted_at=NOW() WHERE id=%s", (ids[2],))

        r = client.post("/api/cp/admin/submissions/bulk-status",
                        json={"ids": ids + [99999999], "status": "Closure"}, headers=h)
        assert r.status_code == 200
        body = r.get_json()
        # 20 rows: 1 already-at-target + 1 auto-only = skipped 2; 1 deleted + 1
        # bogus id = out of scope 2; remaining 17 updated.
        assert body["updated"] == 17
        assert body["skipped_same_status"] == 2
        assert body["out_of_scope_or_deleted"] == 2

        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM submissions WHERE id=%s", (ids[1],))
                assert cur.fetchone()["status"] == "Offer"   # auto-only untouched
                # from_status must be the PRE-update value, not the new one.
                cur.execute(
                    "SELECT from_status, to_status FROM submission_events "
                    "WHERE submission_id=%s AND kind='status_change'", (ids[3],))
                ev = cur.fetchone()
                assert ev["from_status"] == "Submitted"
                assert ev["to_status"] == "Closure"
    finally:
        conn.close()


def test_bulk_status_null_status_row_is_updated_not_skipped(client, many):
    """A NULL-status row must be UPDATEd, not miscounted as skipped_same_status.

    Guards the `s.status IS NULL OR` half of the `target` CTE's WHERE clause
    (admin.py). Python's `None in AUTO_ONLY_STAGES` is False, so the old
    per-row loop treated a NULL-status row as eligible and updated it. A bare
    `NULL <> ALL(...)` evaluates to NULL, which would drop the row from
    `target` and silently reclassify it as skipped -- this test fails if that
    guard is removed.
    """
    h = many["graph"]["headers"]["admin"]
    ids = many["ids"]
    conn = throwaway._connect("cp")
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE submissions SET status=NULL WHERE id=%s", (ids[0],))

        r = client.post("/api/cp/admin/submissions/bulk-status",
                        json={"ids": ids, "status": "Closure"}, headers=h)
        assert r.status_code == 200
        body = r.get_json()
        # All 20 rows are eligible for the 'Submitted'/'Closure' transition
        # (ids[0] is NULL instead of 'Submitted', but that's still eligible):
        # none already at target, none auto-only, none deleted -> all 20
        # updated, nothing skipped or out of scope.
        assert body["updated"] == 20
        assert body["skipped_same_status"] == 0
        assert body["out_of_scope_or_deleted"] == 0

        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM submissions WHERE id=%s", (ids[0],))
                assert cur.fetchone()["status"] == "Closure"
                cur.execute(
                    "SELECT from_status, to_status FROM submission_events "
                    "WHERE submission_id=%s AND kind='status_change'", (ids[0],))
                ev = cur.fetchone()
                assert ev["from_status"] is None
                assert ev["to_status"] == "Closure"
    finally:
        conn.close()


def test_bulk_status_rejects_over_5000(client, graph):
    r = client.post("/api/cp/admin/submissions/bulk-status",
                    json={"ids": list(range(1, 5002)), "status": "Closure"},
                    headers=graph["headers"]["admin"])
    assert r.status_code == 400
    assert "5000" in r.get_json()["error"]


def test_bulk_status_accepts_over_200(client, many):
    """The old 200 cap must be gone."""
    r = client.post("/api/cp/admin/submissions/bulk-status",
                    json={"ids": many["ids"] + list(range(900000, 900300)), "status": "Closure"},
                    headers=many["graph"]["headers"]["admin"])
    assert r.status_code == 200


if __name__ == "__main__":
    test_all_true_returns_every_matching_row(make_client(), many(make_graph()))
    test_all_true_ignores_limit(make_client(), many(make_graph()))
    test_bulk_status_counts_and_from_status(make_client(), many(make_graph()))
    test_bulk_status_null_status_row_is_updated_not_skipped(make_client(), many(make_graph()))
    test_bulk_status_rejects_over_5000(make_client(), make_graph())
    test_bulk_status_accepts_over_200(make_client(), many(make_graph()))
    print("ok")
