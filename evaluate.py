from __future__ import annotations

import json
import time
from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.models import FaultType
from nettwin.simulator import TelecomSimulator


SCENARIOS = [
    (101, FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", 0.85),
    (102, FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-02", 0.75),
    (103, FaultType.FIBER_DEGRADATION, "LNK-CORE-02-AGG-03", 0.90),
    (104, FaultType.FIBER_DEGRADATION, "LNK-CORE-02-AGG-04", 0.80),
    (105, FaultType.BACKHAUL_CONGESTION, "AGG-01", 0.85),
    (106, FaultType.BACKHAUL_CONGESTION, "AGG-03", 0.90),
    (107, FaultType.BACKHAUL_CONGESTION, "AGG-05", 0.80),
    (108, FaultType.EQUIPMENT_FAULT, "TOWER-03", 0.90),
    (109, FaultType.EQUIPMENT_FAULT, "TOWER-14", 0.85),
    (110, FaultType.EQUIPMENT_FAULT, "TOWER-25", 0.95),
    (111, FaultType.EQUIPMENT_FAULT, "TOWER-33", 0.80),
    (112, FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-05", 0.85),
]


def run_evaluation() -> dict:
    top1_hits = 0
    verified_fixes = 0
    anomaly_counts: list[float] = []
    recoveries: list[float] = []
    durations_ms: list[float] = []

    for seed, ftype, target, sev in SCENARIOS:
        sim = TelecomSimulator(seed=seed, days=3)
        analytics = ContextualAnalytics(sim)
        agent = NetTwinAgent(sim, analytics)

        sim.inject_fault(ftype, target, severity=sev)
        t0 = time.perf_counter()
        report = agent.investigate(commit_fix=True, force_deterministic=True)
        durations_ms.append((time.perf_counter() - t0) * 1000.0)

        if report.hypothesis and report.hypothesis.root_cause_id == target:
            top1_hits += 1
        if report.verification and report.verification.verified:
            verified_fixes += 1
            recoveries.append(report.verification.recovery_pct)
        anomaly_counts.append(float(report.active_anomaly_count))

    n = len(SCENARIOS)
    return {
        "scenarios_evaluated": n,
        "top1_rca_accuracy_pct": round((top1_hits / n) * 100.0, 1),
        "intervention_success_rate_pct": round((verified_fixes / n) * 100.0, 1),
        "mean_active_anomalies": round(sum(anomaly_counts) / n, 2),
        "avg_latency_recovery_pct": round(sum(recoveries) / max(1, len(recoveries)), 1),
        "avg_investigation_time_ms": round(sum(durations_ms) / n, 2),
    }


if __name__ == "__main__":
    results = run_evaluation()
    print(json.dumps(results, indent=2))
