"""Backend copy check: every file under backend/cp/ that has an original in CP Inventory Portal (../CP-Inventory-Portal at
1a384fe, read with git) differs from it only by the allowed kinds of edit:
  - a bare import of one of CP's own modules made relative (`from db import` -> `from .db import` / `from ..db import`);
  - the Blueprint line (`cp_<name>`, CP's "/api" prefix -> "/api/cp");
  - the explicit per-file edits in EDITS below (ticket cuts, switch gates, the ruled behaviour edits), line for line.
Shims written for our app (no line-for-line original) are in SHIMS. Skips with a note when the CP repo is absent.
On a failure the message shows the file's actual edits in EDITS' form: review them, then fix the copy or update EDITS.
Run: python -m backend.tests.test_cp_copy"""
import difflib
import re
import subprocess
from pathlib import Path

CP_REPO = Path(__file__).resolve().parents[3] / "CP-Inventory-Portal"
CP_COMMIT = "1a384fe"
OURS = Path(__file__).resolve().parents[1] / "cp"

# Ours, not line-for-line copies: CP's db names on our pools, CP's app.py bits on our app (Task 1; tested in test_cp_auth,
# test_cp_routes). config.py and auth.py are copies with ruled edits: listed in EDITS. jobs.py runs CP's syncs for our runner
# (CP's cron_sync_cp_status.py shape; tested in test_jobs).
SHIMS = {"__init__.py", "db.py", "jobs.py"}

# Per file: the lines removed from CP's file ("-") and added in ours ("+"), in order, after the import / Blueprint
# edits are undone. A file not listed here may differ by those two kinds only.
EDITS = {
    # Task 1: five names read from our env names; the CP_PARTNER_API switch.
    # Task 3 (ruled): validate() — run by cp.register at start-up when the switch is on, as CP's create_app runs it —
    # also refuses the partner switch without OTP_ENABLED=true (else phone-only login signs in any registered phone).
    "config.py": r'''
+# Supply CRM copy of CP Inventory Portal's backend/config.py (1a384fe). Only edits: five names are read from OUR env names
+# (CP DATABASE_URL = our CP_DB_URL, INVENTORY_DATABASE_URL = DATABASE_URL, PROPERTIES_DATABASE_URL = PROPERTIES_DB_URL,
+# JWT_SECRET = CPP_JWT_SECRET, FRONTEND_ORIGIN = CPP_FRONTEND_ORIGIN), and the CP_PARTNER_API switch. Every other name is CP's.
+# validate() also requires OTP_ENABLED=true when the switch is on (cp.register runs validate() then, as CP's create_app does).
+# The DB URLs here are informational: cp/db.py hands out our pools (backend/db.py).
-    DATABASE_URL = os.getenv("DATABASE_URL")
-    PROPERTIES_DATABASE_URL = os.getenv("PROPERTIES_DATABASE_URL") or None
+    DATABASE_URL = os.getenv("CP_DB_URL")
+    PROPERTIES_DATABASE_URL = os.getenv("PROPERTIES_DB_URL") or None
-    INVENTORY_DATABASE_URL = os.getenv("INVENTORY_DATABASE_URL") or None
-    JWT_SECRET = os.getenv("JWT_SECRET")
-    FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
+    INVENTORY_DATABASE_URL = os.getenv("DATABASE_URL") or None
+    JWT_SECRET = os.getenv("CPP_JWT_SECRET")
+    FRONTEND_ORIGIN = os.getenv("CPP_FRONTEND_ORIGIN", "http://localhost:5173")
+
+    # -------- Supply CRM: the partner switch --------
+    # Partner sessions (CP-signed tokens: OTP / phone login, "view as CP") are refused unless this is "1",
+    # until the partners' app moves here. Our own sign-in's token is CP staff either way (auth.py).
+    CP_PARTNER_API = os.getenv("CP_PARTNER_API") == "1"
+        # Supply CRM: with OTP off, /auth/phone-login signs in any registered phone, so the partner switch needs OTP on
+        if cls.CP_PARTNER_API and not cls.OTP_ENABLED:
+            missing.append("OTP_ENABLED=true (required when CP_PARTNER_API=1)")
''',
    # Task 1: OUR sign-in = CP staff from the live CP row; CP-signed tokens only with CP_PARTNER_API=1.
    # Task 2: the relay-as-partner path in require_auth only with CP_PARTNER_API=1.
    # Users page (28 Dec): our sign-in has the person's level on CP Inventory (none / read / full), and a Supply CRM admin is an
    # admin there whatever their CP row (without one: look only, and /me and the presets are answered here).
    "auth.py": r'''
+# Supply CRM copy of CP Inventory Portal's backend/auth.py (1a384fe). Edits: relative imports, and _decode_or_reject:
+# OUR sign-in's token is a CP staff session built from the live CP row (_staff_user); a CP-signed token (a partner or
+# "view as CP" session) is accepted only when CP_PARTNER_API=1. In require_auth, the relay-as-partner path
+# (_relay_user_or_none) is taken only when CP_PARTNER_API=1, too. The relay checks themselves are CP's own.
+# OUR sign-in also needs the person's level on CP Inventory (services/access.granted): none = 403, "read" = GET only, "full" =
+# writes too, then CP's own role rules. A Supply CRM admin is an admin here whatever their CP row, and may only look without
+# one. CP-signed tokens and relay are CP's.
+from .. import config as scrm_config
+from ..api.auth import READS, bearer_email
+from ..services.access import granted
+from ..services.people import cp_user, is_admin, who
+NO_ROW = "To make changes here, your email needs a row in CP Inventory"
+
+
+def _staff_user(person: dict) -> dict | None:
+    """Supply CRM: g.user for OUR sign-in's person (people.who), the payload CP's own staff login signs (routes/auth_routes.py:
+    _generate_rm_token for an rms row, generate_token for an admin channel_partner), from the live row (people.cp_user).
+    iat / exp as that login would set them now. None = no active CP staff row.
+    A Supply CRM admin without an admin row there is an admin all the same, in every city: under their rm_id, or with no id."""
+    row, admin = cp_user(person["email"]), is_admin(person)
+    if not row and not admin:
+        return None
+    if not row:
+        payload = {"cp_code": None, "phone": None}
+    elif row["kind"] == "rm":
+        payload = {
+            "rm_id": row["id"],
+            "cp_code": f"RM{row['id']:04d}",
+            "phone": row["phone"],
+            "is_admin": False,
+            "role": row["role"],
+            "is_manager": bool(row.get("is_manager")),
+            "is_viewer": bool(row.get("is_viewer")),
+            "manager_ids": row.get("manager_ids") or [],
+            "city": row.get("city"),
+        }
+    else:
+        payload = {
+            "cp_id": row["id"],
+            "cp_code": row["cp_code"],
+            "phone": row["phone"],
+            "is_admin": bool(row.get("is_admin", False)),
+            "role": row.get("role") or "cp",
+            "city": row.get("city"),
+        }
+    if admin and "cp_id" not in payload:
+        payload.update(cp_id=None, is_admin=True, role="admin", city=None, name=person["name"])
+    now = datetime.now(timezone.utc)
+    payload["iat"] = int(now.timestamp())
+    payload["exp"] = int((now + timedelta(hours=expiry_hours_for_role(payload["role"]))).timestamp())
+    return payload
+
+
+def _own_row_answer(person: dict, user: dict) -> dict | None:
+    """Supply CRM: CP's answer to the two reads that look the caller up by their own row, for an admin who has no admin row
+    there: /me (by an rm_id it would say "RM"; with no id, 404) and the filter presets (with no id, 400)."""
+    if user["role"] != "admin" or user["cp_id"]:
+        return None
+    if request.endpoint == "cp_auth_routes.me":
+        return {"user": {"id": person["email"], "cp_code": user["cp_code"], "name": user["name"], "phone": user["phone"],
+                         "company": "Openhouse", "city": None, "isAdmin": True, "role": "admin", "microMarkets": []}}
+    if request.endpoint == "cp_filter_presets.get_presets" and not user.get("rm_id"):
+        return {"presets": [None, None, None], "sequence": [1, 2, 3], "priority": None}
+    return None
+
+
+
+    Supply CRM: a Bearer token of OUR sign-in (bearer_email) is CP staff, read from the live CP row, on the person's level
+    (access.granted): no level or no active CP staff row = 403; a write (not GET / HEAD / OPTIONS) on "read", or by an admin
+    without a row = 403. Any other token is CP's own (a partner / "view as CP" session): refused as an invalid token unless
+    CP_PARTNER_API=1, then decoded as CP does.
+    if request.headers.get("Authorization", "").startswith("Bearer "):
+        email, refused = bearer_email()
+        if refused and refused[1] == 403:   # a "view as" refusal: answer it (falling through would be CP's own 401)
+            return None, (refused[0].get_json(), 403)
+        if email:
+            person = who(email)
+            level = person and granted(person, "cp")
+            user = _staff_user(person) if level else None
+            if not user:
+                return None, ({"error": "No CP Inventory access"}, 403)
+            if request.method not in READS:
+                if level != "full":
+                    return None, ({"error": scrm_config.READ_ONLY_TEXT}, 403)
+                if not (user.get("cp_id") or user.get("rm_id")):
+                    return None, ({"error": NO_ROW}, 403)
+            answer = _own_row_answer(person, user)
+            return (None, (answer, 200)) if answer else (user, None)
+    if not Config.CP_PARTNER_API:
+        return None, ({"error": "Invalid token"}, 401)
-        relay_user, relay_err = _relay_user_or_none()
+        relay_user, relay_err = _relay_user_or_none() if Config.CP_PARTNER_API else (None, None)
''',
    # The three board-load syncs obey their jobs' switches; "View as CP" mints no partner token unless CP_PARTNER_API=1.
    "routes/admin.py": r'''
+from ... import switches  # Supply CRM: the board-load syncs below run only when their job's switch is on (JOB_CP_*_SYNC=1)
-        _sync_visit_completed_from_properties()
+        if switches.enabled("cp_visit_completed_sync"):
+            _sync_visit_completed_from_properties()
-        _sync_unit_details_from_properties()
+        if switches.enabled("cp_unit_details_sync"):
+            _sync_unit_details_from_properties()
-        _sync_status_from_cp_inventory()
+        if switches.enabled("cp_status_sync"):
+            _sync_status_from_cp_inventory()
+    if not Config.CP_PARTNER_API:  # Supply CRM: no partner token is minted until the partners' app moves
+        return jsonify({"error": "switched off until the partners' app moves"}), 503
''',
    # Task 3: CP's optional local-dev OTP bypass (local_bypass.py, gitignored in CP, so not one of CP's modules at 1a384fe)
    # imported relatively like the rest; it is never copied, so the import fails softly and OTP stays verified, as on CP's
    # servers. The partner gate is not an edit here: it is cp/__init__.py's (a shim), so the partner routes stay verbatim.
    "services_otp.py": r'''
-    from local_bypass import local_dev_request as _local_dev_request
+    from .local_bypass import local_dev_request as _local_dev_request  # Supply CRM: relative, and never copied (absent = off)
''',
}

_CP_MODULES = None


def cp_file(rel: str) -> str | None:
    """CP's backend/<rel> at CP_COMMIT, or None when CP has no such file."""
    r = subprocess.run(["git", "-C", str(CP_REPO), "show", f"{CP_COMMIT}:backend/{rel}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def cp_modules() -> set:
    """CP's own top-level module names (what a bare import of CP's means)."""
    global _CP_MODULES
    if _CP_MODULES is None:
        out = subprocess.run(["git", "-C", str(CP_REPO), "ls-tree", "--name-only", f"{CP_COMMIT}:backend/"],
                             capture_output=True, text=True, check=True).stdout.split()
        _CP_MODULES = {n[:-3] for n in out if n.endswith(".py")} | {"routes"}
    return _CP_MODULES


def undo_allowed(rel: str, line: str) -> str:
    """Our line with the two mechanical edits undone: CP's relative import back to bare, the Blueprint line back to CP's."""
    dots = "." * (rel.count("/") + 1)  # backend/cp/x.py imports CP's x as ".x"; backend/cp/routes/x.py as "..x"
    m = re.match(r"^(\s*)from " + re.escape(dots) + r"(\w+)((?:\.\w+)* import .*)$", line)
    if m and m.group(2) in cp_modules():
        return f"{m.group(1)}from {m.group(2)}{m.group(3)}"
    m = re.match(r'^bp = Blueprint\("cp_(\w+)", __name__, url_prefix="/api/cp(/[^"]*)?"\)$', line)
    if m and rel.startswith("routes/"):
        return f'bp = Blueprint("{m.group(1)}", __name__, url_prefix="/api{m.group(2) or ""}")'
    return line


def edits(rel: str, original: str, ours: str) -> str:
    """The removed (-) and added (+) lines, in order, once the allowed import / Blueprint edits are undone."""
    a = original.splitlines()
    b = [undo_allowed(rel, line) for line in ours.splitlines()]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            out += ["-" + x for x in a[i1:i2]] + ["+" + x for x in b[j1:j2]]
    return "\n".join(out)


def test_copies_differ_only_by_allowed_edits():
    if not (CP_REPO / ".git").exists() or cp_file("app.py") is None:
        print(f"SKIP test_cp_copy: {CP_REPO} (at {CP_COMMIT}) is not here, so the copies were not compared")
        return
    files = sorted(str(p.relative_to(OURS)) for p in OURS.rglob("*.py") if "__pycache__" not in p.parts)
    unknown = [f for f in files if f not in SHIMS and cp_file(f) is None]
    assert not unknown, f"files in backend/cp/ with no CP original and not listed as SHIMS: {unknown}"
    assert set(EDITS) <= set(files), f"EDITS lists files that are gone: {set(EDITS) - set(files)}"
    bad = {}
    for rel in files:
        if rel in SHIMS:
            continue
        got = edits(rel, cp_file(rel), (OURS / rel).read_text())
        if got != EDITS.get(rel, "").strip("\n"):
            bad[rel] = got
    assert not bad, "copies differ from CP beyond the allowed edits:\n" + "\n".join(
        f"--- {rel}: actual edits ---\n{got or '(none)'}" for rel, got in bad.items())


def test_undo_allowed():
    """The two mechanical edits, and only them, are undone (so a renamed import or prefix still shows up as an edit)."""
    if not (CP_REPO / ".git").exists() or cp_file("app.py") is None:
        print("SKIP test_undo_allowed: no CP repo")
        return
    assert undo_allowed("routes/admin.py", "    from ..duplicate_check import check_duplicate") == "    from duplicate_check import check_duplicate"
    assert undo_allowed("auth.py", "from .config import Config") == "from config import Config"
    assert undo_allowed("auth.py", "from ..api.auth import bearer_email") == "from ..api.auth import bearer_email"  # ours: stays an edit
    assert undo_allowed("routes/admin.py", "from .db import x") == "from .db import x"  # wrong depth: stays an edit
    assert undo_allowed("routes/admin.py", "from ... import switches") == "from ... import switches"
    assert undo_allowed("routes/meta.py", 'bp = Blueprint("cp_meta", __name__, url_prefix="/api/cp")') == \
        'bp = Blueprint("meta", __name__, url_prefix="/api")'
    assert undo_allowed("routes/media.py", 'bp = Blueprint("cp_media", __name__, url_prefix="/api/cp/media")') == \
        'bp = Blueprint("media", __name__, url_prefix="/api/media")'
    assert edits("x.py", "a\nb\nc\n", "a\nB\nc\nd\n") == "-b\n+B\n+d"
    health = cp_file("routes/health.py")
    assert edits("routes/health.py", health, health.replace("from db import", "from ..db import")) == ""
    assert edits("routes/health.py", health, health.replace("from db import health_check", "from ..db import health_check, x")) == \
        "-from db import health_check\n+from db import health_check, x"
    assert edits("routes/health.py", health, health.replace('"/health"', '"/healthz"')) == '-@bp.get("/health")\n+@bp.get("/healthz")'
    # Task 3: a module CP doesn't track (its gitignored local_bypass.py) is no CP module, so its relative import stays an edit
    assert undo_allowed("services_otp.py", "    from .local_bypass import x") == "    from .local_bypass import x"
    assert undo_allowed("routes/sync.py", "from ..db import (") == "from db import ("
    assert undo_allowed("routes/auth_routes.py", 'bp = Blueprint("cp_auth_routes", __name__, url_prefix="/api/cp")') == \
        'bp = Blueprint("auth_routes", __name__, url_prefix="/api")'


if __name__ == "__main__":
    test_undo_allowed()
    test_copies_differ_only_by_allowed_edits()
    print("ok")
