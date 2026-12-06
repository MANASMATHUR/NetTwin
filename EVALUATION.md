# NetTwin AI — Regression Evaluation

NetTwin was evaluated on a regression benchmark of synthetic telecom fault scenarios. The benchmark achieved 100% Top-1 root-cause accuracy and 100% sustained intervention success across the evaluated scenarios. These results are specific to the tested scenarios and are not an independent holdout evaluation or evidence of real-world telecom accuracy.

`backend/evaluate.py` runs 12 deterministic synthetic, single-fault scenarios across three fault types with seeds 101–112. The scenarios vary target, seed, and severity, but do not cover simultaneous faults, missing/noisy telemetry, ambiguous causes, or a broad range of fault durations. Ground truth is kept separate from the RCA result.

## Latest recorded run

- **Scenarios:** 12
- **Top-1 RCA accuracy:** 100.0% (12/12)
- **Sustained intervention success:** 100.0% (12/12; each success requires all five new observations to pass)
- **Mean active anomalies per scenario:** 5.58
- **Mean latency recovery among verified interventions:** 61.0% (12 verified cases)

These figures are synthetic pipeline measurements, not production reliability estimates. Mean active anomalies is not a raw-alert compression measurement.

This fixed scenario set was inspected during recovery-rule debugging. The RCA rules and scenario design use the same simulator, and the set has no ambiguous or multi-fault cases. Keep these limitations visible and use a fresh independently designed set before making general performance claims.

## Single Live Production Demonstration (Separate from the Benchmark)

- **Deployment commit:** `63e57d3200dbb59dc725fc7b3bb677f9ff08a8fb`
- **Agent mode/model:** `GROQ_LLM` / `openai/gpt-oss-20b`; one investigation produced five visible backend tool calls.
- **Scenario and root cause:** Fiber degradation on `LNK-CORE-01-AGG-01` produced 8 anomalous nodes. The agent identified the injected link from correlated downstream evidence.
- **Counterfactual capacity:** The 5,000 Mbps backup link had 0 Mbps current load and 965.54 Mbps additional rerouted demand. Projected utilization was 19.31%, with 4,034.46 Mbps remaining; the assessment was `FEASIBLE` with no secondary impacts.
- **Approval:** The operator approved the exact proposed action `ACT-LLM`.
- **Recovery:** All 5 fresh observations passed; the API returned `RESOLVED`. Average latency recovery was 91.9%; maximum observed backup utilization was 26.1%.

| Tick | Latency | Packet loss | Anomalies | Throughput recovery | Backup utilization |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 2016 | 9.50 ms | 0.064% | 0 | 100% | 25.58% |
| 2017 | 9.84 ms | 0.057% | 0 | 100% | 25.07% |
| 2018 | 9.34 ms | 0.072% | 0 | 100% | 26.10% |
| 2019 | 9.68 ms | 0.064% | 0 | 100% | 26.07% |
| 2020 | 9.12 ms | 0.076% | 0 | 100% | 25.45% |

Reproduce without making live Groq calls:

```powershell
cd backend
$env:GROQ_API_KEY = ""
.\.venv\Scripts\python.exe evaluate.py
```
