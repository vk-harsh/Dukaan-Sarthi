# Dukaan Sarthi · Night 5A Command Evaluation Results

Fixture: `backend/tests/fixtures/assistant_commands_night5a.json` (**220 varied utterances** across English, Hindi Devanagari, and Hinglish).
Executed by `test_eval_fixture_200_plus_commands` in `backend/tests/test_assistant_foundation.py` and benchmarked locally via `AssistantCommandService.process()`.

## Measured Results

- **Total commands evaluated:** `220`
- **Passed:** `220 / 220` (`100.0%` on curated fixture — _synthetic curated set, not real-world ASR accuracy_)
- **Mean deterministic routing latency:** `0.385 ms`
- **P95 deterministic routing latency:** `0.753 ms`
- **Max deterministic routing latency:** `12.569 ms` (first-call cold regex compilation)

## Category Breakdown

| Category | Count |
| --- | :---: |
| `navigation` | 20 |
| `preferences` | 18 |
| `negation` (incl. compound, contrastive, quoted, how-to) | 27 |
| `cancellation` | 12 |
| `business_queries` (incl. tense-aware `kal`) | 30 |
| `predictions` | 22 |
| `financial_writes` | 15 |
| `draft_edits` | 8 |
| `exports` | 6 |
| `permissions` (staff RBAC denials) | 6 |
| `confirmation` | 6 |
| `safety_edge` (SQL injection, empty, chatter) | 10 |
| `mixed_variants` (fillers, phonetic typos, vocative prefixes) | 40 |

## Scope Note

These results measure deterministic text routing accuracy on a curated synthetic fixture. Real-world noisy shop-counter microphone accuracy (Faster-Whisper STT word error rate) requires physical microphone testing outside this automated environment.
