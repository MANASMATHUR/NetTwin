# Agent Investigation Workflow

1. **TRIAGING:** Calls `get_active_anomalies` to gather contextual Z-score deviations.
2. **INVESTIGATING:** Calls `get_upstream_dependencies` and `get_contextual_baseline` on the highest-severity node.
3. **HYPOTHESIZING:** Calls `generate_root_cause_hypothesis` to correlate downstream anomalies to a shared upstream node/link.
4. **SIMULATING_FIX:** Evaluates candidate remediations (`reroute_backup_link`, `rebalance_capacity`, `reset_radio_unit`, `throttle_non_critical`) via `simulate_remediation(commit=False)`.
5. **VERIFYING:** Commits the best action (if approved) and calls `verify_recovery` to confirm measurable KPI improvement.
6. **RESOLVED / ESCALATED:** Transitions to `RESOLVED` only if recovery is verified; otherwise `ESCALATED`.
