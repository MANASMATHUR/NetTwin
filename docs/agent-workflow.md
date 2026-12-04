# Agent Investigation Workflow

1. **TRIAGING:** Calls `get_active_anomalies` to gather contextual Z-score deviations.
2. **INVESTIGATING:** Calls `inspect_network_topology`, `get_node_telemetry`, and `compare_temporal_evidence` as needed.
3. **HYPOTHESIZING:** Calls `test_root_cause_hypothesis` to correlate anomalies with shared upstream nodes and links.
4. **SIMULATING_FIX:** Evaluates candidate remediations through `simulate_remediation`; counterfactuals must not mutate live state.
5. **AWAITING APPROVAL:** Returns the proposed action and an action ID. The operator approves that exact action through `/api/agent/approve`.
6. **VERIFYING:** After approval, commits the action, advances five new five-minute simulator ticks, samples affected-node KPIs, anomaly counts, and backup-path utilization.
7. **RESOLVED / ESCALATED:** Transitions to `RESOLVED` only when all five observations meet the explicit acceptance criteria; otherwise it remains `ESCALATED`.
