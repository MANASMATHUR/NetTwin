from __future__ import annotations

from collections import defaultdict
from typing import Any
import numpy as np

from .models import AnomalyRecord, NodeType, RootCauseHypothesis
from .simulator import TICKS_PER_DAY, TICKS_PER_HOUR, TelecomSimulator


class ContextualAnalytics:
    """
    Contextual KPI Profiling, Anomaly Detection, and Topology-Aware RCA.
    """

    METRICS = ("latency_ms", "packet_loss_pct", "prb_utilization", "sinr_db")

    def __init__(self, sim: TelecomSimulator) -> None:
        self.sim = sim

    def get_contextual_baseline(
        self, node_id: str, tick: int, metric: str = "latency_ms"
    ) -> dict[str, float]:
        """
        Compute contextual baseline for (node_id, hour_of_day, is_weekend)
        using historical ticks prior to the recent 12-tick window.
        """
        records = self.sim.kpis.get(node_id, [])
        if not records:
            return {"mean": 0.0, "std": 1.0, "samples": 0}

        hour = (tick % TICKS_PER_DAY) // TICKS_PER_HOUR
        is_weekend = ((tick // TICKS_PER_DAY) % 7) >= 5
        cutoff = max(0, tick - 12)

        vals = [
            getattr(r, metric)
            for r in records[:cutoff]
            if ((r.tick % TICKS_PER_DAY) // TICKS_PER_HOUR) == hour
            and (((r.tick // TICKS_PER_DAY) % 7) >= 5) == is_weekend
        ]
        if len(vals) < 3:
            vals = [getattr(r, metric) for r in records[: max(1, cutoff)]]

        mean = float(np.mean(vals))
        std = float(np.std(vals))
        # Floor std to avoid division by zero on very stable metrics
        min_std = {"latency_ms": 1.2, "packet_loss_pct": 0.08, "prb_utilization": 3.0, "sinr_db": 0.8}.get(
            metric, 1.0
        )
        return {"mean": round(mean, 3), "std": round(max(std, min_std), 3), "samples": len(vals)}

    def detect_anomalies(self, tick: int | None = None, z_threshold: float = 2.8) -> list[AnomalyRecord]:
        if tick is None:
            tick = self.sim.current_tick

        anomalies: list[AnomalyRecord] = []
        for nid, node in self.sim.nodes.items():
            rec = self.sim.kpis[nid][tick]
            best_z = 0.0
            best_metric = ""
            best_base = {"mean": 0.0, "std": 1.0}

            for metric in self.METRICS:
                val = float(getattr(rec, metric))
                base = self.get_contextual_baseline(nid, tick, metric)
                z = (val - base["mean"]) / base["std"]
                # For SINR, negative z-score is bad
                effective_z = -z if metric == "sinr_db" else z
                if effective_z > best_z:
                    best_z = effective_z
                    best_metric = metric
                    best_base = base

            if best_z >= z_threshold:
                if best_z >= 8.0:
                    sev = "critical"
                elif best_z >= 5.0:
                    sev = "high"
                elif best_z >= 3.5:
                    sev = "medium"
                else:
                    sev = "low"

                if best_metric == "prb_utilization":
                    pattern = "congestion"
                elif best_metric == "packet_loss_pct" and best_z >= 6.0:
                    pattern = "outage_risk"
                elif best_metric == "latency_ms":
                    pattern = "gradual_degradation"
                else:
                    pattern = "spike"

                anomalies.append(
                    AnomalyRecord(
                        node_id=nid,
                        node_type=node.node_type,
                        region=node.region,
                        tick=tick,
                        timestamp=rec.timestamp,
                        metric=best_metric,
                        observed_value=round(float(getattr(rec, best_metric)), 3),
                        baseline_mean=best_base["mean"],
                        baseline_std=best_base["std"],
                        z_score=round(best_z, 2),
                        severity=sev,
                        confidence=round(min(0.99, 0.55 + 0.05 * best_z), 2),
                        pattern=pattern,
                    )
                )
        return sorted(anomalies, key=lambda a: a.z_score, reverse=True)

    def get_upstream_dependencies(self, node_id: str) -> list[dict[str, Any]]:
        chain: list[dict[str, Any]] = []
        curr = node_id
        visited = set()
        while curr and curr not in visited:
            visited.add(curr)
            parent = self.sim.get_active_parent(curr)
            if not parent:
                break
            link_id = None
            for lid, l in self.sim.links.items():
                if l.source_id == parent and l.target_id == curr and l.active:
                    link_id = lid
                    break
            chain.append({"node_id": parent, "via_link": link_id})
            curr = parent
        return chain

    def correlate_and_hypothesize(self, tick: int | None = None) -> RootCauseHypothesis | None:
        if tick is None:
            tick = self.sim.current_tick
        anomalies = self.detect_anomalies(tick=tick)
        if not anomalies:
            return None

        anomalous_ids = [a.node_id for a in anomalies]
        # Count how many anomalous towers/nodes share each upstream parent or link
        upstream_counts: dict[str, int] = defaultdict(int)
        link_counts: dict[str, int] = defaultdict(int)

        for nid in anomalous_ids:
            deps = self.get_upstream_dependencies(nid)
            for d in deps:
                upstream_counts[d["node_id"]] += 1
                if d["via_link"]:
                    link_counts[d["via_link"]] += 1

        # Case 1: Single tower isolated anomaly (e.g. SINR/equipment fault)
        if len(anomalous_ids) == 1 and self.sim.nodes[anomalous_ids[0]].node_type == NodeType.TOWER:
            a = anomalies[0]
            return RootCauseHypothesis(
                root_cause_id=a.node_id,
                root_cause_kind="node",
                fault_type_guess="equipment_fault" if a.metric == "sinr_db" else a.pattern,
                confidence=round(min(0.95, 0.70 + 0.03 * a.z_score), 2),
                suppressed_symptom_count=0,
                affected_nodes=[a.node_id],
                evidence=[
                    f"Isolated anomaly on {a.node_id} ({a.metric}={a.observed_value}, z={a.z_score}).",
                    "No sibling towers under the same aggregation router are anomalous.",
                ],
                uncertainty_notes=["Single-node fault; physical site inspection may be needed if reset fails."],
            )

        # Case 2: Multiple anomalous nodes sharing an upstream aggregation router / link
        best_agg = None
        best_count = 0
        for uid, cnt in upstream_counts.items():
            if self.sim.nodes[uid].node_type == NodeType.AGGREGATION and cnt > best_count:
                best_agg = uid
                best_count = cnt

        if best_agg and best_count >= 2:
            # Find the active uplink of best_agg
            uplink_id = None
            for lid, l in self.sim.links.items():
                if l.target_id == best_agg and l.active:
                    uplink_id = lid
                    break

            # Distinguish fiber_degradation (high latency/loss on children, normal/moderate utilization)
            # vs backhaul_congestion / traffic_surge (high prb_utilization)
            agg_anoms = [a for a in anomalies if a.node_id == best_agg]
            child_anoms = [a for a in anomalies if a.node_id != best_agg]
            avg_loss_z = float(np.mean([a.z_score for a in child_anoms])) if child_anoms else 0.0

            agg_kpi = self.sim.kpis[best_agg][tick]
            if agg_kpi.prb_utilization >= 88.0:
                rc_id = best_agg
                rc_kind = "node"
                guess = "backhaul_congestion"
                ev = [
                    f"{best_count} downstream nodes under {best_agg} are anomalous.",
                    f"{best_agg} PRB utilization is {agg_kpi.prb_utilization}% (near saturation).",
                ]
            elif uplink_id:
                rc_id = uplink_id
                rc_kind = "link"
                guess = "fiber_degradation"
                ev = [
                    f"{best_count} downstream towers under {best_agg} show correlated latency/loss anomalies (avg z={avg_loss_z:.1f}).",
                    f"{best_agg} utilization is {agg_kpi.prb_utilization}% (not saturated), pointing to uplink {uplink_id}.",
                ]
            else:
                rc_id = best_agg
                rc_kind = "node"
                guess = "backhaul_congestion"
                ev = [f"{best_count} downstream nodes under {best_agg} are anomalous."]

            return RootCauseHypothesis(
                root_cause_id=rc_id,
                root_cause_kind=rc_kind,
                fault_type_guess=guess,
                confidence=round(min(0.96, 0.65 + 0.04 * best_count), 2),
                suppressed_symptom_count=max(0, len(anomalous_ids) - 1),
                affected_nodes=anomalous_ids,
                evidence=ev,
                uncertainty_notes=["Causal attribution inferred from topology + KPI correlation."],
            )

        # Fallback: highest z-score node
        top = anomalies[0]
        return RootCauseHypothesis(
            root_cause_id=top.node_id,
            root_cause_kind="node",
            fault_type_guess=top.pattern,
            confidence=0.60,
            suppressed_symptom_count=max(0, len(anomalous_ids) - 1),
            affected_nodes=anomalous_ids,
            evidence=[f"Highest severity anomaly on {top.node_id} (z={top.z_score})."],
            uncertainty_notes=["No single shared aggregation parent dominated; manual review recommended."],
        )
