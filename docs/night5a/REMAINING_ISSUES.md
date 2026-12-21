# Dukaan Sarthi · Night 5A Remaining Issues & Known Limitations

1. **Physical microphone & noisy-shop STT**: Faster-Whisper word error rate and wake-word false-positive rates on real shop hardware were not tested in this headless automated environment.
2. **Legacy `backend/asistent/router.py` (`SpeedRouter`)**: `/api/asistent/chat` still routes `UNKNOWN` typed messages through `SpeedRouter` (guarded on the frontend by `allow_ai_fallback !== false`). Full retirement/unification of `SpeedRouter` is a natural cleanup item for Night 5B.
3. **Cross-endpoint `/api/forecast/sales` vs `/api/forecast/evaluate`**: `/api/forecast/sales` remains preserved for legacy callers; all new assistant tools and Night 4/5A UI screens use the shared `ForecastCache` / `forecast_with_selection()` service.
4. **In-memory session context**: `AssistantContextStore` is intentionally ephemeral (no disk persistence of transient confirmations or clarifications). Active drafts survive frontend language switches, and restarting the backend clears pending confirmations cleanly (fail-safe).
5. **Synthetically evaluated command dataset**: The 220/220 score is on our curated fixture (`assistant_commands_night5a.json`), not an independent user-collected speech corpus.
6. **Hardware bounds**: Latency benchmarks ran on the current Windows development machine; testing on a 4 GB RAM target PC remains pending.
