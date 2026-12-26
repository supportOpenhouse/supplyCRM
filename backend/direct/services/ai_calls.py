"""AI-call (Bolna) leads — payload normalisation. Pure functions, no DB.

Two payload shapes reach POST /api/ai-calls/ingest, and normalize() maps either onto
the flat ai_calls columns (migration 048):

  * NORMALISED — what an upstream transformer sends:
      {source, campaign, call_id, batch_id, called_at, phone, caller_id,
       contact{name, society, city}, outcome, outcome_detail, talk_seconds,
       ring_seconds, carrier_blocked, lead_stage, call_tag, tag_confidence,
       property{configuration, size_sqft, asking_price_inr, asking_price_raw,
                facing, on_whatsapp},
       timeline, callback_at, summary, transcript, recording_url, cost_usd}

  * RAW BOLNA — Bolna's own webhook, if Bolna is pointed at us directly:
      {id, batch_id, status, initiated_at, conversation_duration, user_number,
       agent_number, answered_by_voice_mail, telephony_data{...},
       context_details{recipient_data{owner_name, society_name}},
       extracted_data{<group>{<field>{objective, confidence}}}, summary,
       transcript, total_cost}
    It carries no lead_stage (hot/warm/cold) — that stays NULL rather than being
    invented here.

Also the helpers "Add as lead" needs to turn a call into an inventory row.
"""
from __future__ import annotations

import re

# Every column normalize() fills, in INSERT order. `raw` is added by the caller.
COLS = (
    "call_id", "source", "campaign", "batch_id", "called_at", "phone", "caller_id",
    "owner_name", "society", "city",
    "outcome", "outcome_detail", "talk_seconds", "ring_seconds", "carrier_blocked",
    "lead_stage", "call_tag", "tag_confidence",
    "configuration", "size_sqft", "asking_price_inr", "asking_price_raw", "facing",
    "on_whatsapp", "timeline", "callback_at",
    "summary", "transcript", "recording_url", "cost_usd",
)


def _s(v) -> str | None:
    """Trimmed string, or None for null/blank."""
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _num(v) -> float | None:
    """First number in v: 1400, '1400', '1,400 sq ft' → 1400.0. None if there isn't one."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group()) if m else None


def _int(v) -> int | None:
    n = _num(v)
    return int(round(n)) if n is not None else None


def _yes(v) -> bool | None:
    """true/'yes'/'y'/'1' → True, false/'no'/'n'/'0' → False, anything else → None."""
    if isinstance(v, bool):
        return v
    s = (_s(v) or "").lower()
    if s in ("yes", "y", "true", "1", "haan", "ha"):
        return True
    if s in ("no", "n", "false", "0", "nahi"):
        return False
    return None


_UNITS = (("crore", 1e7), ("cr", 1e7), ("lakhs", 1e5), ("lakh", 1e5), ("lacs", 1e5),
          ("lac", 1e5), ("l", 1e5), ("thousand", 1e3), ("k", 1e3))


def parse_price_inr(v) -> int | None:
    """Spoken/typed asking price → rupees. '1.5 Cr' → 15000000, '85 L' / '85 lakh'
    → 8500000, '1,50,00,000' / 15000000 → 15000000. A bare small number with no
    unit ('85') is ambiguous (lakhs? crores?) → None rather than a wrong guess."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if v >= 1e5 else None
    s = str(v).lower().replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").replace("inr", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]*)", s)
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2)
    for word, mult in _UNITS:
        if unit == word:
            return int(round(n * mult))
    return int(n) if n >= 1e5 else None


def parse_bhk(v) -> float | None:
    """'3+1 BHK' → 3 (the +1 is a servant/study room, not a bedroom), '2.5 BHK' → 2.5."""
    return _num((_s(v) or "").split("+")[0])


def canon_city(v) -> str | None:
    """Free-text city/locality → one of inventory's four cities (the only ones the
    OH-ID generator accepts). 'Greater Noida West' / 'Noida Extension' → 'Greater
    Noida'. Unrecognised → None (the caller falls back to master_societies)."""
    s = (_s(v) or "").lower()
    if "ghaziabad" in s:
        return "Ghaziabad"
    if "gurgaon" in s or "gurugram" in s:
        return "Gurgaon"
    if "greater noida" in s or "gr noida" in s or "noida extension" in s:
        return "Greater Noida"
    if "noida" in s:
        return "Noida"
    return None


def phone10(v) -> str | None:
    """Last 10 digits — how inventory.seller_phone is stored ('+919810043058' → '9810043058')."""
    d = re.sub(r"\D", "", str(v or ""))
    return d[-10:] if len(d) >= 10 else None


def is_raw_bolna(body: dict) -> bool:
    return "call_id" not in body and ("extracted_data" in body or "telephony_data" in body or "user_number" in body)


def _extracted(body: dict) -> dict:
    """Bolna's extracted_data is {group: {field: {objective, confidence, ...}}}; the
    group name is per-agent config ('Seller Details'), so merge every group."""
    out = {}
    for group in (body.get("extracted_data") or {}).values():
        if isinstance(group, dict):
            out.update({k: v for k, v in group.items() if isinstance(v, dict)})
    return out


def _from_raw_bolna(b: dict) -> dict:
    tel = b.get("telephony_data") or {}
    rec = (b.get("context_details") or {}).get("recipient_data") or {}
    ex = _extracted(b)
    obj = lambda k: _s((ex.get(k) or {}).get("objective"))   # noqa: E731

    status = (_s(b.get("status")) or "").lower()
    if b.get("answered_by_voice_mail"):
        outcome = "voicemail"
    elif status == "completed":
        outcome = "connected" if (_num(b.get("conversation_duration")) or 0) > 0 else "not_connected"
    else:
        outcome = status.replace("-", "_") or None          # no-answer → no_answer, busy, failed …

    price_raw = obj("asking_price")
    return {
        "call_id": _s(b.get("id")),
        "source": "bolna",
        "campaign": _s(b.get("campaign_id")),
        "batch_id": _s(b.get("batch_id")),
        "called_at": _s(b.get("initiated_at") or b.get("created_at")),
        "phone": _s(b.get("user_number") or tel.get("to_number")
                    or (b.get("context_details") or {}).get("recipient_phone_number")),
        "caller_id": _s(b.get("agent_number") or tel.get("from_number")),
        "owner_name": _s(rec.get("owner_name") or rec.get("name")),
        "society": _s(rec.get("society_name")) or obj("society_and_location"),
        "city": _s(rec.get("city")),
        "outcome": outcome,
        "outcome_detail": _s(tel.get("hangup_reason")),
        "talk_seconds": _int(b.get("conversation_duration")),
        "ring_seconds": _int(tel.get("ring_duration")),
        "carrier_blocked": None,
        "lead_stage": None,
        "call_tag": obj("call_tag"),
        "tag_confidence": _num((ex.get("call_tag") or {}).get("confidence")),
        "configuration": obj("configuration"),
        "size_sqft": _num(obj("size_sqft")),
        "asking_price_inr": parse_price_inr(price_raw),
        "asking_price_raw": price_raw,
        "facing": obj("exit_facing") or obj("facing"),
        "on_whatsapp": _yes(obj("whatsapp_and_callback")),
        "timeline": obj("timeline_and_callback_consent") or obj("timeline"),
        "callback_at": None,
        "summary": _s(b.get("summary")),
        "transcript": _s(b.get("transcript")),
        "recording_url": _s(tel.get("recording_url")),
        "cost_usd": _num(b.get("total_cost")),
    }


def _from_normalised(b: dict) -> dict:
    c = b.get("contact") or {}
    p = b.get("property") or {}
    price_raw = _s(p.get("asking_price_raw"))
    return {
        "call_id": _s(b.get("call_id")),
        "source": _s(b.get("source")) or "bolna",
        "campaign": _s(b.get("campaign")),
        "batch_id": _s(b.get("batch_id")),
        "called_at": _s(b.get("called_at")),
        "phone": _s(b.get("phone")),
        "caller_id": _s(b.get("caller_id")),
        "owner_name": _s(c.get("name")),
        "society": _s(c.get("society")),
        "city": _s(c.get("city")),
        "outcome": _s(b.get("outcome")),
        "outcome_detail": _s(b.get("outcome_detail")),
        "talk_seconds": _int(b.get("talk_seconds")),
        "ring_seconds": _int(b.get("ring_seconds")),
        "carrier_blocked": b.get("carrier_blocked") if isinstance(b.get("carrier_blocked"), bool) else None,
        "lead_stage": (_s(b.get("lead_stage")) or "").lower() or None,
        "call_tag": _s(b.get("call_tag")),
        "tag_confidence": _num(b.get("tag_confidence")),
        "configuration": _s(p.get("configuration")),
        "size_sqft": _num(p.get("size_sqft")),
        # Trust the sender's rupee figure; derive it from the raw words only if absent.
        "asking_price_inr": _int(p.get("asking_price_inr")) or parse_price_inr(price_raw),
        "asking_price_raw": price_raw,
        "facing": _s(p.get("facing")),
        "on_whatsapp": _yes(p.get("on_whatsapp")),
        "timeline": _s(b.get("timeline")),
        "callback_at": _s(b.get("callback_at")),
        "summary": _s(b.get("summary")),
        "transcript": _s(b.get("transcript")),
        "recording_url": _s(b.get("recording_url")),
        "cost_usd": _num(b.get("cost_usd")),
    }


def normalize(body: dict) -> dict:
    """Either payload shape → {col: value} for every name in COLS."""
    row = _from_raw_bolna(body) if is_raw_bolna(body) else _from_normalised(body)
    assert tuple(row) == COLS, "normalize() keys drifted from COLS"
    return row
