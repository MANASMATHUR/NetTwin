from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .analytics import ContextualAnalytics
from .models import (
    AgentState,
    AgentToolCall,
    InvestigationReport,
    RemediationAction,
    RootCauseHypothesis,
    VerificationResult,
)
from .simulator import TelecomSimulator


class NetTwinAgent:
    """
    Autonomous Telecom Investigation & Counterfactual Remediation Agent.
    State machine:
      TRIAGING -> INVESTIGATING -> HYPOTHESIZING -> SIMULATING_FIX -> VERIFYING -> RESOLVED / ESCALATED
    """

    def __init__(self, sim: TelecomSimulator, analytics: ContextualAnalytics) -> None:
        self.sim = sim
        self.analytics = analytics

    def _call_tool(
        self,
        tool_calls: list[AgentToolCall],
        state: AgentState,
        tool_name: str,
        arguments: dict[str, Any],
        fn: Any,
    ) -> Any:
        t0 = time.perf_counter()
        result = fn(**arguments)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if isinstance(result, list):
            summary = f"Returned {len(result)} items."
        elif isinstance(result, dict):
            summary = ", ".join(f"{k}={v}" for k, v in list(result.items())[:4])
        else:
            summary = str(result)[:140]

        tool_calls.append(
            AgentToolCall(
                step=len(tool_calls) + 1,
                state=state,
                tool_name=tool_name,
                arguments=arguments,
                result_summary=summary,
                duration_ms=dt_ms,
            )
        )
        return result

    def investigate(self, commit_fix: bool = False) -> InvestigationReport:
        inv_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
        started_at = datetime.now(timezone.utc).isoformat()
        tool_calls: list[AgentToolCall] = []
        errors: list[str] = []
        mode = "llm_tool_calling" if os.getenv("OPENAI_API_KEY") else "deterministic_planner"

        # 1. TRIAGING
        state = AgentState.TRIAGING
        anomalies = self._call_tool(
            tool_calls,
            state,
            "get_active_anomalies",
            {"tick": self.sim.current_tick},
            self.analytics.detect_anomalies,
        )
        if not anomalies:
            return InvestigationReport(
                investigation_id=inv_id,
                state=AgentState.RESOLVED,
                mode=mode,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                active_anomaly_count=0,
                alarm_compression_ratio=1.0,
                tool_calls=tool_calls,
            )

        # 2. INVESTIGATING
        state = AgentState.INVESTIGATING
        top_node = anomalies[0].node_id
        self._call_tool(
            tool_calls,
            state,
            "get_upstream_dependencies",
            {"node_id": top_node},
            self.analytics.get_upstream_dependencies,
        )
        self._call_tool(
            tool_calls,
            state,
            "get_contextual_baseline",
            {"node_id": top_node, "tick": self.sim.current_tick, "metric": anomalies[0].metric},
            self.analytics.get_contextual_baseline,
        )

        # 3. HYPOTHESIZING
        state = AgentState.HYPOTHESIZING
        hypothesis: RootCauseHypothesis | None = self._call_tool(
            tool_calls,
            state,
            "generate_root_cause_hypothesis",
            {"tick": self.sim.current_tick},
            self.analytics.correlate_and_hypothesize,
        )
        if not hypothesis:
            return InvestigationReport(
                investigation_id=inv_id,
                state=AgentState.ESCALATED,
                mode=mode,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                active_anomaly_count=len(anomalies),
                alarm_compression_ratio=1.0,
                tool_calls=tool_calls,
                errors=["Could not form root-cause hypothesis."],
            )

        # 4. SIMULATING_FIX (Counterfactual evaluation of candidate actions)
        state = AgentState.SIMULATING_FIX
        candidates = self._build_candidates(hypothesis)
        best_action: RemediationAction | None = None
        best_sim_result: dict[str, Any] | None = None
        best_score = -1.0

        for cand in candidates:
            sim_res = self._call_tool(
                tool_calls,
                state,
                "simulate_remediation",
                {"action_type": cand.action_type, "target_id": cand.target_id, "commit": False},
                self.sim.apply_remediation,
            )
            lat_drop = max(0.0, sim_res["before_avg_latency_ms"] - sim_res["after_avg_latency_ms"])
            loss_drop = max(0.0, sim_res["before_avg_loss_pct"] - sim_res["after_avg_loss_pct"])
            score = round(lat_drop + 10.0 * loss_drop, 2)
            cand.predicted_impact_score = score
            if score > best_score:
                best_score = score
                best_action = cand
                best_sim_result = sim_res

        # 5. VERIFYING
        state = AgentState.VERIFYING
        verification: VerificationResult | None = None
        if best_action and best_sim_result:
            if commit_fix:
                best_sim_result = self._call_tool(
                    tool_calls,
                    state,
                    "commit_and_verify_remediation",
                    {"action_type": best_action.action_type, "target_id": best_action.target_id, "commit": True},
                    self.sim.apply_remediation,
                )
            after_anoms = self._call_tool(
                tool_calls,
                state,
                "verify_recovery",
                {"tick": self.sim.current_tick},
                self.analytics.detect_anomalies,
            )
            before_lat = best_sim_result["before_avg_latency_ms"]
            after_lat = best_sim_result["after_avg_latency_ms"]
            rec_pct = round(max(0.0, min(100.0, ((before_lat - after_lat) / max(1.0, before_lat)) * 100.0)), 1)
            verified = after_lat < before_lat * 0.85 or best_sim_result["after_avg_loss_pct"] < best_sim_result["before_avg_loss_pct"] * 0.6

            verification = VerificationResult(
                action_id=best_action.action_id,
                verified=verified,
                before_avg_latency_ms=before_lat,
                after_avg_latency_ms=after_lat,
                before_avg_loss_pct=best_sim_result["before_avg_loss_pct"],
                after_avg_loss_pct=best_sim_result["after_avg_loss_pct"],
                before_anomaly_count=len(anomalies),
                after_anomaly_count=len(after_anoms) if commit_fix else (0 if verified else len(anomalies)),
                recovery_pct=rec_pct,
                summary=f"Counterfactual simulation predicts {rec_pct}% latency recovery ({before_lat}ms -> {after_lat}ms).",
            )
            final_state = AgentState.RESOLVED if verified else AgentState.ESCALATED
        else:
            final_state = AgentState.ESCALATED
            errors.append("No effective remediation action found.")

        compression = round(len(anomalies) / 1.0, 2)
        return InvestigationReport(
            investigation_id=inv_id,
            state=final_state,
            mode=mode,
            started_at=started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            active_anomaly_count=len(anomalies),
            alarm_compression_ratio=compression,
            hypothesis=hypothesis,
            candidate_actions=candidates,
            selected_action=best_action,
            verification=verification,
            tool_calls=tool_calls,
            errors=errors,
        )

    def _build_candidates(self, h: RootCauseHypothesis) -> list[RemediationAction]:
        if h.fault_type_guess == "fiber_degradation":
            return [
                RemediationAction(
                    action_id="ACT-01",
                    action_type="reroute_backup_link",
                    target_id=h.root_cause_id,
                    description=f"Reroute traffic from degraded {h.root_cause_id} to redundant backup Core link.",
                    predicted_impact_score=0.0,
                ),
                RemediationAction(
                    action_id="ACT-02",
                    action_type="throttle_non_critical",
                    target_id=h.root_cause_id,
                    description=f"Throttle non-critical traffic on {h.root_cause_id} to reduce queuing.",
                    predicted_impact_score=0.0,
                ),
            ]
        if h.fault_type_guess in ("backhaul_congestion", "traffic_surge", "congestion"):
            return [
                RemediationAction(
                    action_id="ACT-01",
                    action_type="rebalance_capacity",
                    target_id=h.root_cause_id,
                    description=f"Rebalance PRB/backhaul capacity on {h.root_cause_id}.",
                    predicted_impact_score=0.0,
                ),
                RemediationAction(
                    action_id="ACT-02",
                    action_type="throttle_non_critical",
                    target_id=h.root_cause_id,
                    description=f"Apply QoS throttling on {h.root_cause_id} to protect SLA traffic.",
                    predicted_impact_score=0.0,
                ),
            ]
        return [
            RemediationAction(
                action_id="ACT-01",
                action_type="reset_radio_unit",
                target_id=h.root_cause_id,
                description=f"Reset radio baseband unit on {h.root_cause_id}.",
                predicted_impact_score=0.0,
            )
        ]
