"""Meetings-app call sync: RMs' phone call history → meeting_app_calls (migration 051).

Source (read-only): MEETINGS_DATABASE_URL → call_history (each RM's phone call log)
LEFT JOIN meetings (recording / transcript / AI summary) on meeting_id.

Which RMs: Direct users with role 'rm', matched to Meetings-app users by email.
Active RMs always; a deactivated RM too, unless an active RM has the same phone number
(same person / handset → their calls would arrive twice).

What: ALL their calls (not just calls to leads) — EXCEPT calls whose linked recording
isn't meeting_type 'call' (engagement / visit / … recordings are other workflows' — the
user wants only the Direct call recordings); a call already stored that later gets such
a recording linked is deleted by the re-scan. Per RM, rows the Meetings app received
after our newest one for that RM, plus a re-scan of the last 3 days — the Meetings app
links a recording to its call up to 3 days late (its 15-min linker) and a transcript
moves processing → ready later still. Upsert on call_history.id: a known call only gets
its recording/transcript/summary refreshed. Then unmatched calls are tried against
inventory.seller_phone again (a lead may be created after the call).

Runs inside run_all_crons.py (every 10 min). Never writes to the Meetings DB.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from psycopg2.extras import Json, execute_values

from ..db import get_conn, get_meetings_conn

log = logging.getLogger(__name__)

RESCAN = timedelta(days=3)   # matches the Meetings app's recording-linker window
BATCH = 2000


def _p10(v) -> str | None:
    d = re.sub(r"\D", "", v or "")
    return d[-10:] if len(d) >= 10 else None


# Who is the RM in a 2-voice transcript? The diarizer only says speaker_0 / speaker_1.
# Signals, scored per speaker:
#   +  the company name ("Open House से")                    — the RM says it
#   +  a self-introduction ("मैं पंकज", "Pankaj बात कर रहा")  — the RM says it
#   −  the RM's name + an honorific ("पंकज जी", "Pankaj sir") — the OTHER side says it
# Names are matched in Latin and Devanagari (transcripts mix both).
_COMPANY = re.compile(r"open\s*house|ओपन\s*हा[उॉ]स", re.I)
_HONORIFIC = r"(?:\s*(?:जी|ji|sir|सर|भाई|bhai|भैया|bhaiya|ma'?am|mam|मैम|madam|मैडम))"
_INTRO_BEFORE = r"(?:मैं|मै|main|mai|i\s*am|i'm|this\s*is|myself)\s+(?:\S+\s+)?"
_INTRO_AFTER = r"\s+(?:बात|बोल|bol|baat|here|speaking)"
# Devanagari spellings of RM first names (transcripts write Hindi names in Devanagari).
_DEVANAGARI = {
    "pankaj": "पंकज", "arti": "आरती", "jyoti": "ज्योति", "avinash": "अविनाश", "disha": "दिशा",
    "deepak": "दीपक", "naman": "नमन", "vansh": "वंश", "sony": "सोनी", "sakshi": "साक्षी",
    "saumya": "सौम्या", "priyesh": "प्रियेश", "suresh": "सुरेश", "navjeevan": "नवजीवन",
    "aanchal": "आँचल", "moni": "मोनी", "nisha": "निशा", "rupali": "रूपाली", "danish": "दानिश",
    "aatish": "आतिश", "kartik": "कार्तिक",
}


def _rm_score(text: str, names: list[str]) -> int:
    t = text.lower()
    score = 3 * len(_COMPANY.findall(t))
    for n in names:
        n = re.escape(n.lower())
        score += 3 * len(re.findall(_INTRO_BEFORE + n, t)) + 3 * len(re.findall(n + _INTRO_AFTER, t))
        score -= 3 * len(re.findall(n + _HONORIFIC, t))
    return score


def _speaker_turns(words, rm_first: str | None, outgoing: bool) -> list[dict] | None:
    """meetings.transcript_words (per-word speaker_id) → [{role, speaker, start, text}].
    RM = the speaker with the best _rm_score; no clear winner → by who spoke first (an
    outgoing call is answered by the other side, so the RM is the SECOND voice; an
    incoming one by the RM). Two voices → the other is the seller; extra voices → 'other'."""
    if not words:
        return None
    turns, cur = [], None
    for w in words:
        spk = w.get("speaker_id") or "speaker_0"
        if cur is None or cur["speaker"] != spk:
            cur = {"speaker": spk, "start": w.get("start"), "text": ""}
            turns.append(cur)
        cur["text"] += w.get("text") or ""
    turns = [t for t in turns if t["text"].strip()]
    for t in turns:
        t["text"] = t["text"].strip()
    if not turns:
        return None
    order = list(dict.fromkeys(t["speaker"] for t in turns))          # by first appearance
    first = (rm_first or "").lower()
    names = [x for x in (first, _DEVANAGARI.get(first)) if x and len(x) > 2]
    score = {s: _rm_score(" ".join(t["text"] for t in turns if t["speaker"] == s), names) for s in order}
    best = max(score.values())
    if best > 0 and list(score.values()).count(best) == 1:
        rm_spk = max(score, key=score.get)
    elif len(order) == 2 and min(score.values()) < 0 and list(score.values()).count(min(score.values())) == 1:
        rm_spk = max(score, key=score.get)                              # the one NOT addressing the RM by name
    elif outgoing and len(order) > 1:
        rm_spk = order[1]
    else:
        rm_spk = order[0]
    for t in turns:
        t["role"] = "rm" if t["speaker"] == rm_spk else ("seller" if len(order) == 2 else "other")
    return turns


def _direct_rms(cur) -> dict[str, dict]:
    """email → Direct RM row, per the active-first / shared-phone rule above."""
    cur.execute("SELECT id, lower(email) AS email, name, phone, is_active FROM users WHERE role = 'rm' AND email IS NOT NULL")
    rows = cur.fetchall()
    active_phones = {_p10(r["phone"]) for r in rows if r["is_active"] and _p10(r["phone"])}
    out = {}
    for r in sorted(rows, key=lambda r: not r["is_active"]):        # active first
        if not r["is_active"] and _p10(r["phone"]) in active_phones:
            continue                                                 # same number as an active RM
        out.setdefault(r["email"], r)
    return out


def sync() -> dict:
    """One pass. Returns counts. Raises on DB failure (the cron reports it)."""
    mconn = get_meetings_conn()
    if mconn is None:
        log.info("meeting-calls: MEETINGS_DATABASE_URL not set — skipped")
        return {"skipped": True}

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            rms = _direct_rms(cur)
            cur.execute("SELECT rm_user_id, MAX(received_at) AS wm FROM meeting_app_calls GROUP BY 1")
            watermark = {r["rm_user_id"]: r["wm"] for r in cur.fetchall()}

        with mconn, mconn.cursor() as mcur:
            mcur.execute("SELECT id, lower(email) AS email FROM users WHERE lower(email) = ANY(%s)", (list(rms),))
            by_uuid = {str(u["id"]): rms[u["email"]] for u in mcur.fetchall()}

        upserted = dropped = 0
        for muid, rm in by_uuid.items():
            wm = watermark.get(rm["id"])
            rm_phone = _p10(rm["phone"])
            rm_first = (rm["name"] or "").split()[0] if rm["name"] else None
            # New since our watermark, plus a 3-day re-scan of calls that HAVE a recording
            # linked (a late link or a transcript that finished since) — a call with no
            # recording has nothing to refresh. No watermark yet (first run / newly
            # included RM) → everything.
            with mconn, mconn.cursor(name=f"mac_{muid[:8]}") as mcur:   # server-side: streams the backfill
                mcur.itersize = BATCH
                mcur.execute(
                    """SELECT h.id, h.number, h.number10, h.contact_name, h.call_type, h.started_at,
                              h.duration_seconds, h.received_at, h.meeting_id,
                              m.status AS meeting_status, m.audio_url, m.transcript_text, m.summary,
                              m.transcript_words, m.meeting_type
                         FROM call_history h LEFT JOIN meetings m ON m.id = h.meeting_id
                        WHERE h.rm_id = %(rm)s::uuid
                          AND (%(wm)s::timestamptz IS NULL OR h.received_at > %(wm)s
                               OR (h.meeting_id IS NOT NULL
                                   AND (h.received_at > now() - %(rescan)s OR h.started_at > now() - %(rescan)s)))""",
                    {"rm": muid, "wm": wm, "rescan": RESCAN})
                while True:
                    chunk = mcur.fetchmany(BATCH)
                    if not chunk:
                        break
                    rows, drop = [], []
                    for h in chunk:
                        if h["meeting_id"] and h["meeting_type"] != "call":
                            drop.append(str(h["id"]))        # non-call recording → not ours
                            continue
                        other = h["number10"] or _p10(h["number"])
                        out = h["call_type"] == "out"
                        rows.append((
                            str(h["id"]), rm["id"], rm["email"], rm_phone, h["number"], other, h["contact_name"],
                            h["call_type"], h["started_at"], h["duration_seconds"] or 0,
                            rm_phone if out else other, other if out else rm_phone,
                            h["received_at"], str(h["meeting_id"]) if h["meeting_id"] else None,
                            h["meeting_status"], h["audio_url"], h["transcript_text"],
                            Json(h["summary"]) if h["summary"] is not None else None,
                            Json(t) if (t := _speaker_turns(h["transcript_words"], rm_first, out)) else None,
                        ))
                    upserted += _upsert(rows) if rows else 0
                    dropped += _delete(drop) if drop else 0

        turned = _fill_missing_turns(conn, mconn)
        with conn, conn.cursor() as cur:
            matched = _match_leads(cur)
        log.info("meeting-calls: %s matched Meetings accounts, %s rows upserted, %s non-call dropped, "
                 "%s speaker-labelled, %s newly matched to leads", len(by_uuid), upserted, dropped, turned, matched)
        return {"rms": len(by_uuid), "upserted": upserted, "dropped": dropped, "turns": turned, "matched": matched}
    finally:
        conn.close()
        mconn.close()


def _upsert(rows) -> int:
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            execute_values(cur, """
                INSERT INTO meeting_app_calls (id, rm_user_id, rm_email, rm_phone, other_number, other_number10,
                    contact_name, call_type, started_at, duration_seconds, from_number, to_number, received_at,
                    meeting_id, meeting_status, recording_url, transcript, summary, transcript_turns)
                VALUES %s
                ON CONFLICT (id) DO UPDATE SET
                    rm_phone = EXCLUDED.rm_phone, from_number = EXCLUDED.from_number, to_number = EXCLUDED.to_number,
                    contact_name = EXCLUDED.contact_name, meeting_id = EXCLUDED.meeting_id,
                    meeting_status = EXCLUDED.meeting_status, recording_url = EXCLUDED.recording_url,
                    transcript = EXCLUDED.transcript, summary = EXCLUDED.summary,
                    transcript_turns = EXCLUDED.transcript_turns, synced_at = NOW()""",
                rows,
                template="(%s::uuid, %s::int, %s, %s, %s, %s, %s, %s, %s::timestamptz, %s::int, %s, %s,"
                         " %s::timestamptz, %s::uuid, %s, %s, %s, %s::jsonb, %s::jsonb)")
            return len(rows)
    finally:
        conn.close()


def _delete(ids) -> int:
    """Remove calls whose recording turned out not to be a 'call' recording."""
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM meeting_app_calls WHERE id = ANY(%s::uuid[])", (ids,))
            return cur.rowcount
    finally:
        conn.close()


def _fill_missing_turns(conn, mconn, limit=500) -> int:
    """Calls that have a transcript but no speaker turns yet (synced before 052, or
    words that arrived late) — fetch their words and label them. Self-healing, capped
    per run; a recording with no word-level transcript just stays NULL."""
    with conn, conn.cursor() as cur:
        cur.execute("""SELECT m.id::text AS id, m.meeting_id::text AS meeting_id, m.call_type, u.name
                         FROM meeting_app_calls m JOIN users u ON u.id = m.rm_user_id
                        WHERE m.meeting_id IS NOT NULL AND m.transcript IS NOT NULL AND m.transcript_turns IS NULL
                        LIMIT %s""", (limit,))
        todo = cur.fetchall()
    if not todo:
        return 0
    with mconn, mconn.cursor() as mcur:
        mcur.execute("SELECT id::text AS id, transcript_words FROM meetings WHERE id = ANY(%s::uuid[])",
                     ([r["meeting_id"] for r in todo],))
        words = {r["id"]: r["transcript_words"] for r in mcur.fetchall()}
    rows = []
    for r in todo:
        t = _speaker_turns(words.get(r["meeting_id"]), (r["name"] or "").split()[0] if r["name"] else None,
                           r["call_type"] == "out")
        if t:
            rows.append((r["id"], Json(t)))
    if rows:
        with conn, conn.cursor() as cur:
            execute_values(cur, "UPDATE meeting_app_calls m SET transcript_turns = v.t FROM (VALUES %s) v(id, t) "
                                "WHERE m.id = v.id::uuid", rows, template="(%s, %s::jsonb)")
    return len(rows)


def _match_leads(cur) -> int:
    """Unmatched calls → the newest live lead with the same 10-digit phone."""
    cur.execute(r"""
        UPDATE meeting_app_calls m SET oh_id = i.oh_id
          FROM (SELECT DISTINCT ON (p10) p10, oh_id FROM (
                  SELECT right(regexp_replace(seller_phone, '\D', '', 'g'), 10) AS p10, oh_id, created_at
                    FROM inventory WHERE NOT consider_deleted AND seller_phone IS NOT NULL AND oh_id IS NOT NULL) x
                 WHERE length(p10) = 10 ORDER BY p10, created_at DESC) i
         WHERE m.oh_id IS NULL AND m.other_number10 = i.p10""")
    return cur.rowcount
