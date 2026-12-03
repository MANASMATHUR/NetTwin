# 3–5 Minute Demo Script

1. **0:00–0:45 | Normal State:** Show the 48-node MapLibre GIS map (all green) and click `TOWER-01` to show its contextual baseline.
2. **0:45–1:30 | Fault Injection:** Click **Inject Fiber Degradation**. Observe downstream towers turning amber/red.
3. **1:30–3:00 | Live Agent Investigation:** Click **Run AI Investigation**. Walk through the live tool-call trace (`get_active_anomalies` → `get_upstream_dependencies` → `generate_root_cause_hypothesis`).
4. **3:00–4:15 | Counterfactual Verification:** Show the before/after latency & packet loss prediction, then click **Approve & Commit Verified Fix** to watch the network recover to green.
5. **4:15–5:00 | Objective Evaluation:** Highlight the 12-scenario benchmark results (`100%` Top-1 RCA, `5.58x` alarm compression).
