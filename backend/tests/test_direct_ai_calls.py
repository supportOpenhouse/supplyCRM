"""AI-call payload normalisation — pure, no DB.

Direct's own test, copied. Run: python -m backend.tests.test_direct_ai_calls.
 The two fixtures are the
exact sample payloads the provider sent (Nov 2026), transcript trimmed.
"""
from __future__ import annotations

from backend.direct.services.ai_calls import (
    COLS, canon_city, is_raw_bolna, normalize, parse_bhk, parse_price_inr, phone10,
)

NORMALISED = {
    "source": "bolna", "campaign": "jmd_seller",
    "call_id": "0b42eea2-78a8-4795-9d90-c902c0c0af19", "batch_id": "28f1f480ce17487085ea44a1a33a67ea",
    "called_at": "2026-11-11T13:33:24+05:30", "phone": "+919810043058", "caller_id": "+918065950549",
    "contact": {"name": "Rajendra", "society": "1st Avenue", "city": "Greater Noida West"},
    "outcome": "connected", "outcome_detail": "llm_prompted_hangup",
    "talk_seconds": 110, "ring_seconds": 6, "carrier_blocked": False,
    "lead_stage": "hot", "call_tag": "want_to_sell", "tag_confidence": 0.95,
    "property": {"configuration": "3+1 BHK", "size_sqft": 1400, "asking_price_inr": 15000000,
                 "asking_price_raw": "1.5 Cr", "facing": "East-West", "on_whatsapp": True},
    "timeline": "now", "callback_at": None,
    "summary": "Rajendra agreed to sell his 3+1 BHK ...", "transcript": "assistant: नमस्ते ... user: हां जी ...",
    "recording_url": "https://api.bolna.ai/recordings/call/0b42eea2-...", "cost_usd": 0.42,
}

RAW_BOLNA = {
    "id": "0b42eea2-78a8-4795-9d90-c902c0c0af19", "agent_id": "8a0211b0-1979-4d80-824e-6e0ced2b8067",
    "batch_id": "28f1f480ce17487085ea44a1a33a67ea", "campaign_id": None, "status": "completed",
    "created_at": "2026-11-11T08:03:21.088677+00:00", "initiated_at": "2026-11-11T08:03:24+00:00",
    "updated_at": "2026-11-11T08:05:40+00:00", "conversation_duration": 110,
    "answered_by_voice_mail": False, "user_number": "+919810043058", "agent_number": "+918065950549",
    "provider": "plivo", "retry_count": 0,
    "telephony_data": {"call_type": "outbound", "to_number": "+919810043058", "from_number": "+918065950549",
                       "duration": 118, "ring_duration": 6, "hangup_by": "Plivo",
                       "hangup_reason": "llm_prompted_hangup", "hangup_provider_code": None,
                       "recording_url": "https://api.bolna.ai/recordings/call/0b42eea2-78a8-4795-9d90-c902c0c0af19",
                       "provider_call_id": "1b209db1-bc6f-49c0-9081-6f4501f798d6", "provider": "plivo"},
    "context_details": {"recipient_phone_number": "+919810043058",
                        "recipient_data": {"owner_name": "Rajendra", "society_name": "1st Avenue"}},
    "transcript": "assistant: नमस्ते, क्या मेरी बात Rajendra जी से हो रही है?\nuser: हां जी hello",
    "summary": "Rajendra agreed to sell his 3+1 BHK flat in 1st Avenue, ~1400 sq ft, asking Rs 1.5 Cr ...",
    "extracted_data": {"Seller Details": {
        "call_tag": {"status": "completed", "objective": "want_to_sell", "subjective": None, "confidence": 0.95,
                     "confidence_label": "High", "reasoning_objective": "Owner agreed to sell now."},
        "is_selling": {"status": "completed", "objective": "yes", "confidence": 0.9},
        "configuration": {"status": "completed", "objective": "3+1 BHK", "confidence": 0.9},
        "size_sqft": {"status": "completed", "objective": "1400", "confidence": 0.85},
        "asking_price": {"status": "completed", "objective": "1.5 Cr", "confidence": 0.85},
        "exit_facing": {"status": "completed", "objective": "East-West", "confidence": 0.8},
        "whatsapp_and_callback": {"status": "completed", "objective": "yes"},
        "timeline_and_callback_consent": {"status": "completed", "objective": "now"},
        "society_and_location": {"status": "completed", "objective": "1st Avenue"}}},
    "total_cost": 0.42,
    "cost_breakdown": {"llm": 0.05, "network": 0.30, "platform": 0.04, "synthesizer": 0.02, "transcriber": 0.01},
    "error_message": None,
}

# What BOTH shapes must agree on — the columns the page shows.
SHARED = {
    "call_id": "0b42eea2-78a8-4795-9d90-c902c0c0af19", "phone": "+919810043058", "caller_id": "+918065950549",
    "owner_name": "Rajendra", "society": "1st Avenue", "outcome": "connected",
    "outcome_detail": "llm_prompted_hangup", "talk_seconds": 110, "ring_seconds": 6,
    "call_tag": "want_to_sell", "tag_confidence": 0.95, "configuration": "3+1 BHK", "size_sqft": 1400.0,
    "asking_price_inr": 15000000, "asking_price_raw": "1.5 Cr", "facing": "East-West",
    "on_whatsapp": True, "timeline": "now", "cost_usd": 0.42,
}


def test_both_shapes_map_to_the_same_page_columns():
    n, r = normalize(NORMALISED), normalize(RAW_BOLNA)
    assert tuple(n) == COLS and tuple(r) == COLS
    assert not is_raw_bolna(NORMALISED) and is_raw_bolna(RAW_BOLNA)
    for k, want in SHARED.items():
        assert n[k] == want, ("normalised", k, n[k])
        assert r[k] == want, ("raw", k, r[k])
    # Only the normalised feed knows hot/warm/cold and the city; raw leaves them NULL.
    assert (n["lead_stage"], n["city"], n["campaign"]) == ("hot", "Greater Noida West", "jmd_seller")
    assert (r["lead_stage"], r["city"]) == (None, None)
    assert r["called_at"] == "2026-11-11T08:03:24+00:00"   # same instant as 13:33:24+05:30


def test_raw_outcomes():
    assert normalize({**RAW_BOLNA, "answered_by_voice_mail": True})["outcome"] == "voicemail"
    assert normalize({**RAW_BOLNA, "status": "no-answer", "conversation_duration": 0})["outcome"] == "no_answer"
    assert normalize({**RAW_BOLNA, "conversation_duration": 0})["outcome"] == "not_connected"


def test_price_bhk_city_phone():
    assert parse_price_inr("1.5 Cr") == 15_000_000
    assert parse_price_inr("85 L") == parse_price_inr("85 lakh") == parse_price_inr("Rs 85 lacs") == 8_500_000
    assert parse_price_inr("1,50,00,000") == parse_price_inr(15000000) == 15_000_000
    assert parse_price_inr("85") is None and parse_price_inr(None) is None          # ambiguous → no guess
    assert parse_bhk("3+1 BHK") == 3 and parse_bhk("2.5 BHK") == 2.5 and parse_bhk(None) is None
    assert canon_city("Greater Noida West") == "Greater Noida" and canon_city("Noida Extension") == "Greater Noida"
    assert canon_city("Gurugram") == "Gurgaon" and canon_city("noida sec 62") == "Noida"
    assert canon_city("Ghaziabad") == "Ghaziabad" and canon_city("Faridabad") is None
    assert phone10("+919810043058") == phone10("98100 43058") == "9810043058" and phone10("123") is None


if __name__ == "__main__":
    test_both_shapes_map_to_the_same_page_columns()
    test_raw_outcomes()
    test_price_bhk_city_phone()
    print("ok")
