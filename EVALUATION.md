# NetTwin AI — Objective Evaluation

`backend/evaluate.py` runs 12 deterministic synthetic, single-fault scenarios across three fault types with seeds 101–112. The scenarios vary target, seed, and severity, but do not cover simultaneous faults, missing/noisy telemetry, ambiguous causes, or a broad range of fault durations. Ground truth is held separately from the RCA result.

## Latest recorded run

- **Scenarios:** 12
- **Top-1 RCA accuracy:** 100.0% (12/12)
- **Sustained intervention success:** 100.0% (12/12; each success requires all five new observations to pass)
- **Mean active anomalies at investigation:** 5.58 per scenario
- **Mean latency recovery among verified interventions:** 61.0% (12 verified cases)
- **Mean investigation runtime:** 694.82 ms (wall-clock timing varies by run)

These figures are synthetic pipeline measurements, not production reliability estimates. The legacy `alarm_compression_ratio` report field is populated with the active anomaly count; it is **not** a measured raw-alert compression ratio and is no longer described as one.

This fixed scenario set was run while debugging the recovery criteria, so the latest 100% result is a regression check, not an untouched held-out estimate. The RCA rules and scenario design use the same simulator, and the set has no ambiguous or multi-fault cases. Keep these limitations visible and use a fresh independently designed set before making general performance claims.

Reproduce without making live Groq calls:

```powershell
cd backend
$env:GROQ_API_KEY = ""
.\.venv\Scripts\python.exe evaluate.py
```
