# Voice Recording & Evaluation Guide (`docs/VOICE_RECORDING_GUIDE.md`)

- **Phase / Item:** Phase 16 `H1` (`P1`)
- **Status:** `BLOCKED-ON-HUMAN` until real WAV + ground-truth transcript pairs are placed in `backend/tests/voice_clips/` and `scripts/eval_voice.py` is run.

## Required Clip Matrix (30 Real Clips)
Record **30 real human voice clips** at the shop counter (`16 kHz` or `44.1 kHz` PCM `.wav`, 2–8 seconds each) and save them under `backend/tests/voice_clips/`:

| Split | Count | Acoustic Environment | Examples |
|---|---:|---|---|
| **Hinglish Quiet** | 10 | Closed counter / minimal fan | `"Sharma ji ko 2 kilo chini udhaar likho"`, `"naya customer Ramesh Gupta mobile 9876543210"`, `"pichle mahine ki sales batao"` |
| **Hinglish Noisy** | 10 | Real kirana ambient noise (street traffic, ceiling fan, TV/customer chatter) | `"500 rupaye chai ke kharche mein gaye"`, `"Raju, Maggi ka 5 packet bill banao"`, `"kiska udhaar 15 din se baaki hai"` |
| **English Quiet + Noisy** | 10 | 5 quiet + 5 noisy | `"Top 5 selling products"`, `"Show items with lowest stock"`, `"GST summary by category"` |

## Required Manifest (`backend/tests/voice_clips/clips_manifest.jsonl`)
Each line is one JSON object:
```json
{"clip_id": "v01", "wav_file": "v01_quiet_hinglish.wav", "transcript": "Sharma ji ko 2 kilo chini udhaar likho", "expected_intent": "WRITE", "language": "hinglish", "environment": "quiet"}
```

## Running the Evaluation Script
```powershell
.\backend\.venv\Scripts\python.exe .\scripts\eval_voice.py --clips-dir .\backend\tests\voice_clips
```
What `scripts/eval_voice.py` measures:
1. **Clean & Noisy SNR Sweep (20 dB, 10 dB, 5 dB SNR)** using calibrated shop-noise addition (`numpy` seeded RMS mixing).
2. **WER (Word Error Rate)** + **Command Intent Accuracy** (`intent_router.route_utterance`) across `tiny`, `base` (when cached offline), and `small` Faster-Whisper models (`local_files_only=True`).
3. **Phone-Mic Path** (`PhoneMicGateway` WAV container validation + 16 kHz resample + transcription).
4. **H2 Hallucination Rate** (silence / pure harmonic tone -> must return empty transcript / `UNKNOWN`, 0 WRITE triggers).
5. **H3 Dictation Field Accuracy** (spoken amounts, quantities, units, entity names, 10-digit Indian mobile numbers).
