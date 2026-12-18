"""
Phase 16 (H1-H3) Voice Hallucination Suppression, Phonetic Table & Dictation Tests.
Real 30-clip human WER benchmark (H1) is BLOCKED-ON-HUMAN (docs/VOICE_RECORDING_GUIDE.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from asistent.voice import VoiceCommandSkill
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.intent_router import (
    extract_dictated_fields,
    normalize_hinglish_spoken_numbers,
    route_utterance,
)
from bi_engine.khata import KhataSkill
from bi_engine.nl_to_sql import create_nl_to_sql_skill


def test_h2_silence_music_and_random_chatter_do_not_hallucinate_or_write():
    skill = VoiceCommandSkill(model_size="tiny", device="cpu")
    skill._model = None  # test RMS silence gate + fallback safely without network

    # 1. Zero silence (3 seconds) -> empty transcript
    sil = np.zeros(16000 * 3, dtype=np.float32)
    assert skill.transcribe_audio(sil).transcript == ""

    # 2. Sub-threshold ambient hum -> empty transcript
    hum = np.full(16000 * 2, 0.002, dtype=np.float32)
    assert skill.transcribe_audio(hum).transcript == ""

    # 3. Whisper high-no-speech / YouTube hallucination segments dropped even if model mocked
    class _FakeSeg:
        def __init__(self, text, nsp=0.1):
            self.text = text
            self.no_speech_prob = nsp

    class _FakeInfo:
        language = "en"
        language_probability = 0.85

    class _FakeModel:
        def transcribe(self, *a, **kw):
            return [_FakeSeg("Thank you for watching.", 0.2), _FakeSeg("sabse zyada sale", 0.90)], _FakeInfo()

    skill._model = _FakeModel()
    audible = (np.sin(np.linspace(0, 100, 16000)) * 0.2).astype(np.float32)
    assert skill.transcribe_audio(audible).transcript == ""

    # 3b. Urdu Arabic-script output under auto language triggers automatic re-transcribe with language='hi'
    class _UrduThenHindiModel:
        def __init__(self):
            self.calls = []

        def transcribe(self, *a, **kw):
            self.calls.append(kw.get("language"))
            if kw.get("language") is None:
                info = _FakeInfo()
                info.language = "ur"
                return [_FakeSeg("پچھلے سال کے sales", 0.1)], info
            info = _FakeInfo()
            info.language = "hi"
            return [_FakeSeg("बिलिंग खोलो", 0.1)], info

    um = _UrduThenHindiModel()
    skill._model = um
    res_hi = skill.transcribe_audio(audible, language="auto")
    assert um.calls == [None, "hi"]
    assert res_hi.transcript == "बिलिंग खोलो"
    assert res_hi.language == "hi"

    assert VoiceCommandSkill._clean_whisper_hinglish("to of 5 products, batau.") == "top 5 products, batao."
    assert VoiceCommandSkill._clean_whisper_hinglish("5 products batao.") == "top 5 products batao."
    assert VoiceCommandSkill._clean_whisper_hinglish("Dashboard, Kolo.") == "Dashboard, kholo."
    assert VoiceCommandSkill._clean_whisper_hinglish("pichle saal ki sales, dhikharo.") == "pichle saal ki sales, dikhao."

    # 4. Random non-command shop chatter never triggers WRITE/READ
    chatter = [
        "haan bhai aaj baarish bahut tez hai",
        "chhotu ek cup chai leke aa",
        "thank you",
        "subtitles by amara.org",
        "namaste bhaiya sab badhiya",
        "arre yaar garmi bahut hai aaj",
    ]
    for phrase in chatter:
        r = route_utterance(phrase)
        assert r["intent_type"] == "UNKNOWN", f"Chatter falsely routed: {phrase} -> {r}"
        assert r["requires_confirmation"] is False


def test_h2_phonetic_normalization_table_known_whisper_errors():
    ing = create_ingestion_skill(":memory:")
    nl = create_nl_to_sql_skill(ing)
    pairs = [
        ("subssay kama itam ki bikta hai", ["sabse", "kam", "item"]),
        ("pichhle maheene ki sels", ["pichle", "mahine", "sales"]),
        ("sabsey zyaada prodct", ["sabse", "zyada", "product"]),
        ("udhar baaki list", ["udhaar", "baki"]),
        ("sabse mehanga saaman", ["sabse", "mehenga", "product"]),
        ("janvary ki total bikri", ["january", "bikri"]),
    ]
    for corrupted, expected_tokens in pairs:
        norm = nl._normalize_hinglish_typos(corrupted.lower())
        for tok in expected_tokens:
            assert tok in norm, f"Missing '{tok}' in normalized '{norm}' from '{corrupted}'"


def test_h3_spoken_hinglish_number_and_dictation_accuracy(tmp_path: Path):
    cases = [
        ("Sharma ji ko do kilo chini 100 rupaye udhaar likho", {"entity": "Sharma", "quantity": 2.0, "unit": "kg", "amount": 100.0}),
        ("Verma ji ko teen packet Maggi 45 rupaye udhaar likho", {"entity": "Verma", "quantity": 3.0, "unit": "packet", "amount": 45.0}),
        ("Ramesh se do hazaar rupaye mile", {"entity": "Ramesh", "amount": 2000.0}),
        ("panch sau rupaye chai ke kharche mein gaye", {"amount": 500.0}),
        ("Patel ji ko 1.5 litre oil 210 rs jama kar do", {"entity": "Patel", "quantity": 1.5, "unit": "litre", "amount": 210.0}),
        ("naya customer Ramesh Gupta mobile nau aath saat chhe panch char teen do ek shunya", {"entity": "Ramesh Gupta", "mobile": "9876543210"}),
        ("naya customer Anita Verma phone double nine zero zero one one two two three three", {"entity": "Anita Verma", "mobile": "9900112233"}),
    ]
    for text, exp in cases:
        got = extract_dictated_fields(text)
        for k, v in exp.items():
            assert got[k] == v, f"Field {k} mismatch for '{text}': expected {v}, got {got}"

    # Verify KhataSkill accepts spoken quantity after normalization & requires confirmation
    ing = create_ingestion_skill(str(tmp_path / "k16.duckdb"))
    khata = KhataSkill(ing)
    parsed = khata.parse_command("Sharma ji ko do kilo chini udhaar likh do")
    assert parsed["requires_confirmation"] is True
    assert parsed["preview"]["quantity"] == 2.0
    assert parsed["preview"]["unit"] == "kg"
    assert route_utterance("panch sau rupaye chai ke kharche mein gaye")["intent_type"] == "WRITE"
    assert route_utterance("Ramesh se do hazaar mile")["intent_type"] == "WRITE"
