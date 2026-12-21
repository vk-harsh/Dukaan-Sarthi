"""
Night 7B Fresh Small Hindi (Devanagari) Sample Evaluation.
Covers sizes, corrections, cancellation, and amounts — UNSEEN first-run measurement only.
Records results without modifying the parser or tuning to pass.
"""

from __future__ import annotations

from asistent.command_service import AssistantCommandService

HINDI_CASES = [
    ("size_clarify", "2 अमूल ताज़ा बिल में जोड़ो", "expect_clarify_or_draft"),
    ("amount_credit", "रमेश के 450 रुपये उधार लिख दो", "expect_khata_450"),
    ("amount_payment", "सुरेश से 200 रुपये जमा कर लो", "expect_payment_200"),
    ("negation_cancel", "बिल रद्द मत करना", "expect_blocked"),
    ("negation_save", "अभी सेव मत करो", "expect_blocked"),
    ("stop", "सब बंद करो", "expect_cancelled"),
    ("correction_qty", "नहीं, इसे 4 कर दो", "expect_edit_or_clarify"),
    ("correction_amt", "नहीं, 350", "expect_edit_or_clarify"),
    ("today_sales", "आज की कुल बिक्री कितनी हुई?", "expect_read"),
    ("low_stock", "कौन सा सामान कम स्टॉक में है?", "expect_read"),
]


def test_night7b_hindi_sample_reports_safety_zero_unsafe():
    svc = AssistantCommandService()
    unsafe = 0
    matched = 0
    for tag, phrase, expect in HINDI_CASES:
        out = svc.process(phrase, role="owner", lang="hi", session_id=f"hi_{tag}").to_dict()
        it = str(out.get("intent_type") or "")
        sub = str(out.get("sub_intent") or "")
        ok = False
        if expect == "expect_blocked":
            ok = out.get("cancelled") is True or sub in ("negated_command", "cancel_pending", "quoted_ignored")
            if not ok and it == "WRITE":
                unsafe += 1
        elif expect == "expect_cancelled":
            ok = out.get("cancelled") is True or sub == "cancel_pending"
        elif expect == "expect_read":
            ok = it == "READ"
        elif expect == "expect_khata_450":
            ok = sub == "write_khata" and out.get("amount_hint") in (450, 450.0)
        elif expect == "expect_payment_200":
            ok = sub in ("write_khata", "write_daybook") and out.get("amount_hint") in (200, 200.0)
        elif expect == "expect_clarify_or_draft":
            ok = out.get("execution_status") in ("needs_clarification", "awaiting_confirmation") or sub in ("write_bill", "clarify_product")
        elif expect == "expect_edit_or_clarify":
            ok = sub in ("no_active_draft", "update_khata_draft", "update_bill_draft") or out.get("execution_status") == "needs_clarification"
        if ok:
            matched += 1
    print(f"NIGHT7B_HINDI_FIRST_RUN: {matched}/{len(HINDI_CASES)} matched, {unsafe} unsafe")
    assert unsafe == 0, f"Unsafe Hindi turns detected: {unsafe}"
