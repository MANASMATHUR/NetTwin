from __future__ import annotations

import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Literal
import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .analytics import ContextualAnalytics
from .models import (
    AgentState,
    AgentToolCall,
    ExecutionStatus,
    IncidentDisposition,
    InvestigationReport,
    RemediationAction,
    RemediationAssessment,
    RootCauseHypothesis,
    VerificationResult,
)
from .simulator import TelecomSimulator


# --- Pydantic Tool Argument Schemas ---

class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyArgs(ToolArgs):
    pass


class NodeArgs(ToolArgs):
    node_id: str = Field(min_length=1, max_length=80)


class TelemetryArgs(ToolArgs):
    node_ids: list[str] | None = Field(default=None, max_length=6)
    node_id: str | None = Field(default=None, min_length=1, max_length=80)


class SimulateArgs(ToolArgs):
    action_type: Literal["reroute_backup_link", "rebalance_capacity", "reset_radio_unit", "throttle_non_critical"]
    target_id: str = Field(min_length=1, max_length=80)
    action_id: str = Field(default="ACT-LLM", min_length=1, max_length=80)


class NetTwinAgent:
    """
    Autonomous Telecom Investigation & Counterfactual Remediation Agent.
    Supports:
      - GROQ_LLM: Genuine iterative function-calling loop via Groq OpenAI-compatible API.
      - DEMO / DETERMINISTIC: Fallback when GROQ_API_KEY is unavailable.
    """

    GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        sim: TelecomSimulator,
        analytics: ContextualAnalytics,
        max_iterations: int = 6,
        max_tool_calls: int = 12,
        max_completion_tokens: int = 450,
        max_total_tokens_per_investigation: int = 7200,
        max_investigation_seconds: float = 45.0,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.sim = sim
        self.analytics = analytics
        self.max_iterations = max_iterations
        self.max_tool_calls = max_tool_calls
        self.max_completion_tokens = max_completion_tokens
        self.max_total_tokens_per_investigation = max_total_tokens_per_investigation
        self.max_investigation_seconds = max_investigation_seconds
        self.timeout_seconds = timeout_seconds

        self._tool_schemas: dict[str, tuple[type[BaseModel], Callable[..., Any]]] = {
            "get_active_anomalies": (EmptyArgs, self._tool_get_active_anomalies),
            "inspect_network_topology": (NodeArgs, self._tool_inspect_topology),
            "get_node_telemetry": (TelemetryArgs, self._tool_get_node_telemetry),
            "compare_temporal_evidence": (NodeArgs, self._tool_compare_temporal),
            "test_root_cause_hypothesis": (EmptyArgs, self._tool_test_hypothesis),
            "simulate_remediation": (SimulateArgs, self._tool_simulate_remediation),
            "verify_recovery": (EmptyArgs, self._tool_verify_recovery),
        }

    # --- Registered Backend Tools (Compact, Token-Efficient) ---

    def _tool_get_active_anomalies(self) -> list[dict[str, Any]]:
        anoms = self.analytics.detect_anomalies(tick=self.sim.current_tick)
        return [
            {
                "node_id": a.node_id,
                "region": a.region.value,
                "metric": a.metric,
                "val": a.observed_value,
                "base": a.baseline_mean,
                "z": a.z_score,
                "sev": a.severity,
            }
            for a in anoms[:8]
        ]

    def _tool_inspect_topology(self, node_id: str) -> dict[str, Any]:
        if node_id not in self.sim.nodes:
            return {"error": f"Node {node_id} not found"}
        deps = self.analytics.get_upstream_dependencies(node_id)
        downstream = self.sim.get_downstream_nodes(node_id, "node")
        return {"node_id": node_id, "upstream": deps, "downstream_count": len(downstream)}

    def _tool_get_node_telemetry(
        self, node_ids: list[str] | None = None, node_id: str | None = None
    ) -> dict[str, Any]:
        targets = node_ids or ([node_id] if node_id else [])
        if not targets:
            return {"error": "Provide node_ids or node_id"}
        t = self.sim.current_tick
        summaries: list[dict[str, Any]] = []
        for nid in targets[:6]:
            if nid not in self.sim.kpis:
                summaries.append({"node_id": nid, "error": "not_found"})
                continue
            rec = self.sim.kpis[nid][t]
            base_lat = self.analytics.get_contextual_baseline(nid, t, "latency_ms")
            summaries.append(
                {
                    "node_id": nid,
                    "ts": rec.timestamp,
                    "lat_ms": rec.latency_ms,
                    "base_lat_ms": base_lat["mean"],
                    "loss_pct": rec.packet_loss_pct,
                    "util_pct": rec.prb_utilization,
                    "sinr_db": rec.sinr_db,
                }
            )
        return {"tick": t, "nodes": summaries}

    def _tool_compare_temporal(self, node_id: str) -> dict[str, Any]:
        if node_id not in self.sim.kpis:
            return {"error": f"Node {node_id} not found"}
        t = self.sim.current_tick
        prev = self.sim.kpis[node_id][max(0, t - 2)]
        curr = self.sim.kpis[node_id][t]
        return {
            "node_id": node_id,
            "t_minus_2_lat": prev.latency_ms,
            "curr_lat": curr.latency_ms,
            "t_minus_2_loss": prev.packet_loss_pct,
            "curr_loss": curr.packet_loss_pct,
        }

    def _tool_test_hypothesis(self) -> dict[str, Any]:
        h = self.analytics.correlate_and_hypothesize(tick=self.sim.current_tick)
        return h.model_dump() if h else {"hypothesis": None}

    def _tool_simulate_remediation(self, action_type: str, target_id: str, action_id: str = "ACT-LLM") -> dict[str, Any]:
        return self.sim.apply_remediation(action_type=action_type, target_id=target_id, commit=False, action_id=action_id)

    def _tool_verify_recovery(self) -> dict[str, Any]:
        anoms = self.analytics.detect_anomalies(tick=self.sim.current_tick)
        return {
            "tick": self.sim.current_tick,
            "remaining_anomalies": len(anoms),
            "note": "This is a current-state observation. Sustained recovery is checked by the server only after approved remediation.",
        }

    def _commit_and_verify(self, action: RemediationAction, anomaly_count_before: int) -> tuple[dict[str, Any], VerificationResult]:
        """Commit an operator-approved action, then verify five new simulator ticks."""
        result = self.sim.apply_remediation(action.action_type, action.target_id, commit=True, action_id=action.action_id)
        affected = result["affected_nodes"]
        baseline_latency = result["before_avg_latency_ms"]
        baseline_loss = result["before_avg_loss_pct"]
        allowed_anomalies = max(0, anomaly_count_before // 5)
        secondary_links = [link.id for link in self.sim.links.values() if link.is_backup]
        samples: list[dict[str, float]] = []
        step_passes: list[bool] = []

        for _ in range(5):
            observations = self.sim.advance()
            observed = [observations[nid] for nid in affected]
            avg_latency = float(sum(record.latency_ms for record in observed) / len(observed))
            avg_loss = float(sum(record.packet_loss_pct for record in observed) / len(observed))
            avg_throughput = float(sum(record.throughput_mbps for record in observed) / len(observed))
            clean_throughput = float(sum(self.sim.baseline_kpis[nid][self.sim.current_tick].throughput_mbps for nid in affected) / len(affected))
            throughput_recovery_pct = 100.0 * avg_throughput / max(1.0, clean_throughput)
            anomaly_count = len(self.analytics.detect_anomalies(tick=self.sim.current_tick))
            secondary_util = max((self.sim.link_utilization.get(link_id, 0.0) for link_id in secondary_links), default=0.0)
            samples.append({
                "tick": float(self.sim.current_tick),
                "latency_ms": round(avg_latency, 2),
                "packet_loss_pct": round(avg_loss, 3),
                "throughput_mbps": round(avg_throughput, 2),
                "clean_throughput_mbps": round(clean_throughput, 2),
                "throughput_recovery_pct": round(throughput_recovery_pct, 1),
                "anomaly_count": float(anomaly_count),
                "secondary_path_utilization_pct": round(secondary_util, 2),
            })
            latency_or_loss_recovered = (
                avg_latency <= baseline_latency * 0.85
                or avg_loss <= baseline_loss * 0.60
            )
            no_major_kpi_regression = (
                avg_latency <= baseline_latency * 1.25
                and avg_loss <= baseline_loss * 1.10
            )
            step_passes.append(
                latency_or_loss_recovered
                and no_major_kpi_regression
                and throughput_recovery_pct >= 90.0
                and anomaly_count <= allowed_anomalies
                and secondary_util <= 95.0
            )

        avg_after_latency = round(sum(sample["latency_ms"] for sample in samples) / len(samples), 2)
        avg_after_loss = round(sum(sample["packet_loss_pct"] for sample in samples) / len(samples), 3)
        avg_after_throughput = round(sum(sample["throughput_mbps"] for sample in samples) / len(samples), 2)
        max_secondary_util = max(sample["secondary_path_utilization_pct"] for sample in samples)
        after_anomalies = int(samples[-1]["anomaly_count"])
        recovery = round(max(0.0, min(100.0, (baseline_latency - avg_after_latency) / max(1.0, baseline_latency) * 100.0)), 1)
        verified = all(step_passes)
        result.update({
            "after_avg_latency_ms": avg_after_latency,
            "after_avg_loss_pct": avg_after_loss,
            "after_avg_throughput_mbps": avg_after_throughput,
        })
        criteria = [
            "All 5 new observations meet the latency-or-loss recovery threshold, with no more than 25% latency or 10% loss regression against the pre-remediation snapshot.",
            "Throughput remains at least 90% of the same-tick clean baseline.",
            f"Anomalies remain at or below {allowed_anomalies}.",
            "Active backup-path utilization remains at or below 95%.",
        ]
        return result, VerificationResult(
            action_id=action.action_id,
            verified=verified,
            before_avg_latency_ms=baseline_latency,
            after_avg_latency_ms=avg_after_latency,
            before_avg_loss_pct=baseline_loss,
            after_avg_loss_pct=avg_after_loss,
            before_anomaly_count=anomaly_count_before,
            after_anomaly_count=after_anomalies,
            recovery_pct=recovery,
            verification_steps=len(samples),
            sampled_metrics=samples,
            secondary_path_max_utilization_pct=max_secondary_util,
            acceptance_criteria=criteria,
            summary=(f"Sustained verification: {sum(step_passes)}/5 new observations passed; "
                     f"{recovery}% average latency recovery. "
                     f"{'Recovery verified.' if verified else 'Recovery not verified; incident escalated.'}"),
        )

    def approve_investigation(self, report: InvestigationReport) -> InvestigationReport:
        """Commit exactly the action shown in an unresolved investigation report."""
        action = report.selected_action
        if action is None:
            raise ValueError("Investigation has no proposed remediation")
        if report.verification is None or report.verification.verification_steps != 0:
            raise ValueError("Investigation is not awaiting approval")
        if action.action_type == "reroute_backup_link":
            fresh = self.sim.assess_reroute_capacity(action.action_id, action.target_id)
            if not fresh.feasible:
                raise ValueError(f"Remediation rejected: {fresh.overall_status}: {fresh.reason or 'capacity check failed'}")
            if report.counterfactual_assessment is None or report.counterfactual_assessment.model_dump() != fresh.model_dump():
                raise ValueError("Capacity assessment changed; investigate again before approval")
        _, verification = self._commit_and_verify(action, report.active_anomaly_count)
        report.verification = verification
        report.disposition = IncidentDisposition.RESOLVED if verification.verified else IncidentDisposition.ESCALATED
        report.state = AgentState.RESOLVED if verification.verified else AgentState.ESCALATED
        report.tool_calls.append(AgentToolCall(
            step=len(report.tool_calls) + 1,
            state=AgentState.VERIFYING,
            tool_name="verify_recovery",
            arguments={"verification_steps": 5, "source": "new_simulator_observations"},
            result_summary=verification.summary,
            duration_ms=0.0,
        ))
        report.completed_at = datetime.now(timezone.utc).isoformat()
        return report

    def _openai_tools_spec(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "get_active_anomalies",
                    "description": "List top active contextual KPI anomalies.",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "inspect_network_topology",
                    "description": "Get upstream dependencies and downstream count for a node.",
                    "parameters": {
                        "type": "object",
                        "properties": {"node_id": {"type": "string"}},
                        "required": ["node_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_node_telemetry",
                    "description": "Batch-fetch compact KPI & baseline summaries for multiple node_ids.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "node_ids": {"type": "array", "items": {"type": "string"}},
                            "node_id": {"type": "string"},
                        },
                        "required": [],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "compare_temporal_evidence",
                    "description": "Compare t-2 vs current KPIs for temporal ordering.",
                    "parameters": {
                        "type": "object",
                        "properties": {"node_id": {"type": "string"}},
                        "required": ["node_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "test_root_cause_hypothesis",
                    "description": "Run topology-aware correlation to form a root-cause hypothesis.",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "simulate_remediation",
                    "description": "Counterfactually simulate a fix without mutating live state.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action_type": {
                                "type": "string",
                                "enum": [
                                    "reroute_backup_link",
                                    "rebalance_capacity",
                                    "reset_radio_unit",
                                    "throttle_non_critical",
                                ],
                            },
                            "target_id": {"type": "string"},
                        },
                        "required": ["action_type", "target_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "verify_recovery",
                    "description": "Independently check remaining anomalies.",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
        ]

    @staticmethod
    def _extract_rate_limit_info(resp: httpx.Response) -> dict[str, Any]:
        h = resp.headers
        info: dict[str, Any] = {
            "http_status": resp.status_code,
            "retry_after": h.get("retry-after"),
            "x_ratelimit_limit_requests": h.get("x-ratelimit-limit-requests"),
            "x_ratelimit_remaining_requests": h.get("x-ratelimit-remaining-requests"),
            "x_ratelimit_reset_requests": h.get("x-ratelimit-reset-requests"),
            "x_ratelimit_limit_tokens": h.get("x-ratelimit-limit-tokens"),
            "x_ratelimit_remaining_tokens": h.get("x-ratelimit-remaining-tokens"),
            "x_ratelimit_reset_tokens": h.get("x-ratelimit-reset-tokens"),
            "request_id": h.get("x-request-id"),
        }
        try:
            body = resp.json()
            err = body.get("error", {})
            info["error_type"] = err.get("type")
            info["error_code"] = err.get("code")
            info["error_message"] = str(err.get("message", ""))[:200]
        except Exception:
            info["error_message"] = resp.text[:200]

        msg_lower = str(info.get("error_message", "")).lower()
        is_daily = any(k in msg_lower for k in ("per day", "daily", "rpd", "tpd"))
        info["is_daily_quota_exhausted"] = is_daily
        return info

    def _execute_registered_tool(
        self,
        tool_calls: list[AgentToolCall],
        state: AgentState,
        name: str,
        raw_args: str | dict[str, Any],
    ) -> tuple[bool, Any]:
        t0 = time.perf_counter()
        if name not in self._tool_schemas:
            err = {"error": f"Unknown tool: {name}"}
            tool_calls.append(
                AgentToolCall(
                    step=len(tool_calls) + 1,
                    state=state,
                    tool_name=name,
                    arguments={},
                    result_summary=err["error"],
                    duration_ms=0.0,
                )
            )
            return False, err

        schema_cls, fn = self._tool_schemas[name]
        try:
            parsed_dict = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            validated = schema_cls(**(parsed_dict or {}))
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            err = {"error": f"Invalid arguments for {name}: {exc}"}
            tool_calls.append(
                AgentToolCall(
                    step=len(tool_calls) + 1,
                    state=state,
                    tool_name=name,
                    arguments={"raw": str(raw_args)[:80]},
                    result_summary=err["error"],
                    duration_ms=0.0,
                )
            )
            return False, err

        try:
            result = fn(**validated.model_dump())
        except (ValueError, KeyError, IndexError) as exc:
            err = {"error": str(exc)}
            tool_calls.append(AgentToolCall(
                step=len(tool_calls) + 1,
                state=state,
                tool_name=name,
                arguments=validated.model_dump(),
                result_summary=err["error"],
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            ))
            return False, err
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        summary = f"Returned {len(result)} items." if isinstance(result, list) else str(result)[:140]
        tool_calls.append(
            AgentToolCall(
                step=len(tool_calls) + 1,
                state=state,
                tool_name=name,
                arguments=validated.model_dump(),
                result_summary=summary,
                duration_ms=dt_ms,
            )
        )
        return True, result

    def investigate(
        self, commit_fix: bool = False, resume_report: InvestigationReport | None = None,
        force_deterministic: bool = False,
    ) -> InvestigationReport:
        inv_id = resume_report.investigation_id if resume_report else f"INV-{uuid.uuid4().hex.upper()}"
        started_at = resume_report.started_at if resume_report else datetime.now(timezone.utc).isoformat()
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"

        if api_key and not force_deterministic:
            return self._investigate_groq(inv_id, started_at, api_key, model_name, commit_fix, resume_report)
        return self._investigate_deterministic(inv_id, started_at, commit_fix)

    def _investigate_groq(
        self,
        inv_id: str,
        started_at: str,
        api_key: str,
        model_name: str,
        commit_fix: bool,
        resume_report: InvestigationReport | None = None,
    ) -> InvestigationReport:
        t_start = time.monotonic()
        tool_calls: list[AgentToolCall] = list(resume_report.tool_calls) if resume_report else []
        errors: list[str] = list(resume_report.errors) if resume_report else []
        token_usage: dict[str, int] = dict(resume_report.token_usage) if resume_report else {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        state = AgentState.TRIAGING
        rate_limit_info: dict[str, Any] | None = None

        messages: list[dict[str, Any]] = (
            list(resume_report.preserved_messages)
            if (resume_report and resume_report.preserved_messages)
            else [
                {
                    "role": "system",
                    "content": (
                        "NetTwin AI NOC agent. Batch node_ids in get_node_telemetry. "
                        "Steps: get_active_anomalies -> inspect_network_topology -> test_root_cause_hypothesis "
                        "-> simulate_remediation -> verify_recovery. Never invent IDs/metrics."
                    ),
                },
                {"role": "user", "content": "Investigate active network anomalies, isolate root cause, and simulate a fix."},
            ]
        )

        hypothesis: RootCauseHypothesis | None = resume_report.hypothesis if resume_report else None
        selected_action: RemediationAction | None = resume_report.selected_action if resume_report else None
        last_sim_result: dict[str, Any] | None = None
        counterfactual_assessment: RemediationAssessment | None = resume_report.counterfactual_assessment if resume_report else None
        already_simulated = any(tc.tool_name == "simulate_remediation" for tc in tool_calls)
        seen_calls: set[tuple[str, str]] = {(tc.tool_name, json.dumps(tc.arguments, sort_keys=True)) for tc in tool_calls}
        verified_called = False

        for _ in range(self.max_iterations):
            if len(tool_calls) >= self.max_tool_calls:
                errors.append(f"Reached max_tool_calls ({self.max_tool_calls}).")
                break
            if token_usage["total_tokens"] >= self.max_total_tokens_per_investigation:
                errors.append(f"Reached max_total_tokens_per_investigation ({self.max_total_tokens_per_investigation}).")
                return self._paused_report(
                    inv_id, started_at, "GROQ_LLM", model_name,
                    ExecutionStatus.PAUSED_RATE_LIMITED, IncidentDisposition.UNRESOLVED,
                    tool_calls, errors, rate_limit_info, token_usage, messages, hypothesis, selected_action,
                )
            if (time.monotonic() - t_start) >= self.max_investigation_seconds:
                errors.append("Investigation time budget exceeded.")
                break

            # Compact older tool outputs (>2 messages ago) to keep prompt tokens low
            for idx in range(2, max(2, len(messages) - 3)):
                if messages[idx].get("role") == "tool" and len(str(messages[idx].get("content", ""))) > 220:
                    messages[idx]["content"] = str(messages[idx]["content"])[:220] + "...[compacted]"

            resp_data = None
            for attempt in range(3):
                try:
                    resp = httpx.post(
                        self.GROQ_URL,
                        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                        json={
                            "model": model_name,
                            "messages": messages,
                            "tools": self._openai_tools_spec(),
                            "tool_choice": "auto",
                            "temperature": 0.1,
                            "max_tokens": self.max_completion_tokens,
                        },
                        timeout=self.timeout_seconds,
                    )
                except httpx.TimeoutException:
                    errors.append("Groq API request timed out.")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, None, token_usage, messages, hypothesis, selected_action,
                    )
                except Exception as exc:
                    errors.append(f"Groq API error: {exc}")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, None, token_usage, messages, hypothesis, selected_action,
                    )

                if resp.status_code == 429:
                    rate_limit_info = self._extract_rate_limit_info(resp)
                    if rate_limit_info.get("is_daily_quota_exhausted"):
                        errors.append("Groq daily quota exhausted (not retrying).")
                        return self._paused_report(
                            inv_id, started_at, "GROQ_LLM", model_name,
                            ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                            tool_calls, errors, rate_limit_info, token_usage, messages, hypothesis, selected_action,
                        )
                    remaining_budget = self.max_investigation_seconds - (time.monotonic() - t_start)
                    retry_after = float(rate_limit_info["retry_after"]) if rate_limit_info.get("retry_after") else (1.0 * (2 ** attempt) + random.uniform(0.1, 0.4))
                    if attempt < 2 and retry_after <= min(10.0, remaining_budget):
                        time.sleep(retry_after)
                        continue
                    errors.append("Groq API rate limit (429) reached; investigation paused.")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PAUSED_RATE_LIMITED, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, rate_limit_info, token_usage, messages, hypothesis, selected_action,
                    )

                if resp.status_code >= 400:
                    rate_limit_info = self._extract_rate_limit_info(resp)
                    errors.append(f"Groq API HTTP {resp.status_code}: {rate_limit_info.get('error_message', '')}")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, rate_limit_info, token_usage, messages, hypothesis, selected_action,
                    )

                try:
                    resp_data = resp.json()
                except (ValueError, json.JSONDecodeError):
                    errors.append("Groq API returned invalid JSON.")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, None, token_usage, messages, hypothesis, selected_action,
                    )
                choices = resp_data.get("choices") if isinstance(resp_data, dict) else None
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict) or not isinstance(choices[0].get("message"), dict):
                    errors.append("Groq API returned an invalid response envelope.")
                    return self._paused_report(
                        inv_id, started_at, "GROQ_LLM", model_name,
                        ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                        tool_calls, errors, None, token_usage, messages, hypothesis, selected_action,
                    )
                usage = resp_data.get("usage") or {}
                if not isinstance(usage, dict):
                    usage = {}
                for token_key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    try:
                        token_usage[token_key] += max(0, int(usage.get(token_key, 0)))
                    except (TypeError, ValueError):
                        errors.append(f"Groq response contained invalid {token_key}; ignored.")
                break

            if resp_data is None:
                break

            msg = resp_data["choices"][0]["message"]
            messages.append(msg)
            tcs = msg.get("tool_calls") or []
            if not tcs:
                break
            if not isinstance(tcs, list) or any(
                not isinstance(tc, dict)
                or not isinstance(tc.get("id"), str)
                or not isinstance(tc.get("function"), dict)
                or not isinstance(tc["function"].get("name"), str)
                for tc in tcs
            ):
                errors.append("Groq API returned a malformed tool call.")
                return self._paused_report(
                    inv_id, started_at, "GROQ_LLM", model_name,
                    ExecutionStatus.PROVIDER_ERROR, IncidentDisposition.UNRESOLVED,
                    tool_calls, errors, None, token_usage, messages, hypothesis, selected_action,
                )

            for tc in tcs:
                fn_name = tc["function"]["name"]
                fn_args = tc["function"].get("arguments", "{}")
                if fn_name in ("inspect_network_topology", "get_node_telemetry", "compare_temporal_evidence"):
                    state = AgentState.INVESTIGATING
                elif fn_name == "test_root_cause_hypothesis":
                    state = AgentState.HYPOTHESIZING
                elif fn_name == "simulate_remediation":
                    if already_simulated:
                        messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"skipped": "remediation already simulated"})})
                        continue
                    state = AgentState.SIMULATING_FIX
                    already_simulated = True
                elif fn_name == "verify_recovery":
                    state = AgentState.VERIFYING
                    verified_called = True

                call_key = (fn_name, str(fn_args))
                if call_key in seen_calls and fn_name in ("get_active_anomalies", "inspect_network_topology", "get_node_telemetry"):
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"cached": "already_retrieved"})})
                    continue
                seen_calls.add(call_key)

                ok, result = self._execute_registered_tool(tool_calls, state, fn_name, fn_args)
                if ok and fn_name == "test_root_cause_hypothesis" and result.get("root_cause_id"):
                    hypothesis = RootCauseHypothesis(**result)
                if ok and fn_name == "simulate_remediation" and "after_avg_latency_ms" in result:
                    parsed = json.loads(fn_args) if isinstance(fn_args, str) else fn_args
                    assessment_data = result.get("counterfactual_assessment")
                    counterfactual_assessment = RemediationAssessment(**assessment_data) if assessment_data else None
                    candidate_action = RemediationAction(
                        action_id="ACT-LLM",
                        action_type=parsed.get("action_type", "reroute_backup_link"),
                        target_id=parsed.get("target_id", ""),
                        description=f"LLM-selected {parsed.get('action_type')} on {parsed.get('target_id')}",
                        predicted_impact_score=round(max(0.0, result["before_avg_latency_ms"] - result["after_avg_latency_ms"]), 2),
                    )
                    last_sim_result = result
                    selected_action = candidate_action if counterfactual_assessment is None or counterfactual_assessment.feasible else None

                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result)[:2000]})
            if verified_called and selected_action and last_sim_result:
                break
        else:
            errors.append(f"Reached max_iterations ({self.max_iterations}) without final decision.")

        active_anoms = self.analytics.detect_anomalies(tick=self.sim.current_tick)
        verification = None
        disposition = IncidentDisposition.ESCALATED
        final_state = AgentState.ESCALATED

        if selected_action and last_sim_result:
            if commit_fix:
                last_sim_result, verification = self._commit_and_verify(selected_action, len(active_anoms))
                tool_calls.append(AgentToolCall(
                    step=len(tool_calls) + 1,
                    state=AgentState.VERIFYING,
                    tool_name="verify_recovery",
                    arguments={"verification_steps": 5, "source": "new_simulator_observations"},
                    result_summary=verification.summary,
                    duration_ms=0.0,
                ))
            else:
                before_lat = last_sim_result["before_avg_latency_ms"]
                after_lat = last_sim_result["after_avg_latency_ms"]
                rec_pct = round(max(0.0, min(100.0, ((before_lat - after_lat) / max(1.0, before_lat)) * 100.0)), 1)
                verification = VerificationResult(
                    action_id=selected_action.action_id,
                    verified=False,
                    before_avg_latency_ms=before_lat,
                    after_avg_latency_ms=after_lat,
                    before_avg_loss_pct=last_sim_result["before_avg_loss_pct"],
                    after_avg_loss_pct=last_sim_result["after_avg_loss_pct"],
                    before_anomaly_count=len(active_anoms),
                    after_anomaly_count=len(active_anoms),
                    recovery_pct=rec_pct,
                    summary="Counterfactual estimate only; operator approval is required before recovery can be verified.",
                )
            if verification.verified:
                disposition = IncidentDisposition.RESOLVED
                final_state = AgentState.RESOLVED
            else:
                disposition = IncidentDisposition.ESCALATED if commit_fix else IncidentDisposition.UNRESOLVED
                final_state = AgentState.ESCALATED if commit_fix else AgentState.SIMULATING_FIX

        return InvestigationReport(
            investigation_id=inv_id,
            state=final_state,
            execution_status=ExecutionStatus.COMPLETED,
            disposition=disposition,
            mode="GROQ_LLM",
            model_name=model_name,
            started_at=started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            active_anomaly_count=len(active_anoms),
            alarm_compression_ratio=round(max(1.0, float(len(active_anoms))), 2),
            hypothesis=hypothesis,
            selected_action=selected_action,
            counterfactual_assessment=counterfactual_assessment,
            verification=verification,
            tool_calls=tool_calls,
            errors=errors,
            rate_limit_info=rate_limit_info,
            token_usage=token_usage,
            preserved_messages=messages,
        )

    def _paused_report(
        self,
        inv_id: str,
        started_at: str,
        mode: str,
        model_name: str,
        exec_status: ExecutionStatus,
        disposition: IncidentDisposition,
        tool_calls: list[AgentToolCall],
        errors: list[str],
        rate_limit_info: dict[str, Any] | None,
        token_usage: dict[str, int],
        messages: list[dict[str, Any]],
        hypothesis: RootCauseHypothesis | None = None,
        selected_action: RemediationAction | None = None,
    ) -> InvestigationReport:
        anoms = self.analytics.detect_anomalies(tick=self.sim.current_tick)
        return InvestigationReport(
            investigation_id=inv_id,
            state=AgentState.INVESTIGATING if exec_status == ExecutionStatus.PAUSED_RATE_LIMITED else AgentState.ESCALATED,
            execution_status=exec_status,
            disposition=disposition,
            mode=mode,
            model_name=model_name,
            started_at=started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            active_anomaly_count=len(anoms),
            alarm_compression_ratio=1.0,
            hypothesis=hypothesis,
            selected_action=selected_action,
            tool_calls=tool_calls,
            errors=errors,
            rate_limit_info=rate_limit_info,
            token_usage=token_usage,
            preserved_messages=messages,
        )

    def _investigate_deterministic(
        self, inv_id: str, started_at: str, commit_fix: bool
    ) -> InvestigationReport:
        tool_calls: list[AgentToolCall] = []
        mode = "DEMO / DETERMINISTIC"
        model_name = "deterministic-planner-v1"

        _, anomalies = self._execute_registered_tool(tool_calls, AgentState.TRIAGING, "get_active_anomalies", {})
        if not anomalies:
            return InvestigationReport(
                investigation_id=inv_id,
                state=AgentState.RESOLVED,
                execution_status=ExecutionStatus.COMPLETED,
                disposition=IncidentDisposition.RESOLVED,
                mode=mode,
                model_name=model_name,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                active_anomaly_count=0,
                alarm_compression_ratio=1.0,
                tool_calls=tool_calls,
            )

        top_node = anomalies[0]["node_id"]
        self._execute_registered_tool(tool_calls, AgentState.INVESTIGATING, "inspect_network_topology", {"node_id": top_node})
        self._execute_registered_tool(tool_calls, AgentState.INVESTIGATING, "compare_temporal_evidence", {"node_id": top_node})
        _, hyp_dict = self._execute_registered_tool(tool_calls, AgentState.HYPOTHESIZING, "test_root_cause_hypothesis", {})
        if not hyp_dict.get("root_cause_id"):
            return self._paused_report(
                inv_id, started_at, mode, model_name,
                ExecutionStatus.COMPLETED, IncidentDisposition.ESCALATED,
                tool_calls, ["No hypothesis formed."], None, {}, [],
            )

        hypothesis = RootCauseHypothesis(**hyp_dict)
        candidates = self._build_candidates(hypothesis)
        best_action: RemediationAction | None = None
        best_sim: dict[str, Any] | None = None
        rejected_assessment: RemediationAssessment | None = None
        rejected_sim: dict[str, Any] | None = None
        best_score = -1.0

        for cand in candidates:
            _, sim_res = self._execute_registered_tool(
                tool_calls, AgentState.SIMULATING_FIX, "simulate_remediation",
                {"action_type": cand.action_type, "target_id": cand.target_id, "action_id": cand.action_id},
            )
            assessment_data = sim_res.get("counterfactual_assessment")
            assessment = RemediationAssessment(**assessment_data) if assessment_data else None
            if assessment is not None and not assessment.feasible:
                rejected_assessment = assessment
                rejected_sim = sim_res
                continue
            # For a fiber fault, do not silently substitute a throttle that leaves
            # the failed physical route in place after its redundant path is rejected.
            if rejected_assessment is not None:
                continue
            score = round(
                max(0.0, sim_res["before_avg_latency_ms"] - sim_res["after_avg_latency_ms"])
                + 10.0 * max(0.0, sim_res["before_avg_loss_pct"] - sim_res["after_avg_loss_pct"]),
                2,
            )
            cand.predicted_impact_score = score
            if score > best_score:
                best_score = score
                best_action = cand
                best_sim = sim_res

        verification = None
        final_state = AgentState.ESCALATED
        disposition = IncidentDisposition.ESCALATED
        if best_action and best_sim:
            before_lat = best_sim["before_avg_latency_ms"]
            after_lat = best_sim["after_avg_latency_ms"]
            rec_pct = round(max(0.0, min(100.0, ((before_lat - after_lat) / max(1.0, before_lat)) * 100.0)), 1)
            if commit_fix:
                best_sim, verification = self._commit_and_verify(best_action, len(anomalies))
                tool_calls.append(AgentToolCall(
                    step=len(tool_calls) + 1,
                    state=AgentState.VERIFYING,
                    tool_name="verify_recovery",
                    arguments={"verification_steps": 5, "source": "new_simulator_observations"},
                    result_summary=verification.summary,
                    duration_ms=0.0,
                ))
            else:
                verification = VerificationResult(
                    action_id=best_action.action_id,
                    verified=False,
                    before_avg_latency_ms=before_lat,
                    after_avg_latency_ms=after_lat,
                    before_avg_loss_pct=best_sim["before_avg_loss_pct"],
                    after_avg_loss_pct=best_sim["after_avg_loss_pct"],
                    before_anomaly_count=len(anomalies),
                    after_anomaly_count=len(anomalies),
                    recovery_pct=rec_pct,
                    summary="Counterfactual estimate only; operator approval is required before recovery can be verified.",
                )
            if verification.verified:
                final_state = AgentState.RESOLVED
                disposition = IncidentDisposition.RESOLVED
            else:
                final_state = AgentState.ESCALATED if commit_fix else AgentState.SIMULATING_FIX
                disposition = IncidentDisposition.ESCALATED if commit_fix else IncidentDisposition.UNRESOLVED
        elif rejected_assessment is not None and rejected_sim is not None:
            verification = VerificationResult(
                action_id=rejected_assessment.action_id,
                verified=False,
                before_avg_latency_ms=rejected_sim["before_avg_latency_ms"],
                after_avg_latency_ms=rejected_sim["before_avg_latency_ms"],
                before_avg_loss_pct=rejected_sim["before_avg_loss_pct"],
                after_avg_loss_pct=rejected_sim["before_avg_loss_pct"],
                before_anomaly_count=len(anomalies),
                after_anomaly_count=len(anomalies),
                recovery_pct=0.0,
                summary="No remediation was approved because the backup path failed its capacity assessment.",
                verification_steps=0,
                secondary_path_max_utilization_pct=rejected_assessment.projected_utilization_pct or 0.0,
                acceptance_criteria=["Rejected remediations cannot be committed or marked resolved."],
            )

        return InvestigationReport(
            investigation_id=inv_id,
            state=final_state,
            execution_status=ExecutionStatus.COMPLETED,
            disposition=disposition,
            mode=mode,
            model_name=model_name,
            started_at=started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            active_anomaly_count=len(anomalies),
            alarm_compression_ratio=round(float(len(anomalies)), 2),
            hypothesis=hypothesis,
            candidate_actions=candidates,
            selected_action=best_action,
            counterfactual_assessment=(RemediationAssessment(**best_sim["counterfactual_assessment"])
                                       if best_sim and best_sim.get("counterfactual_assessment") else rejected_assessment),
            verification=verification,
            tool_calls=tool_calls,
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
                    description=f"Throttle non-critical traffic on {h.root_cause_id}.",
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
                    description=f"Apply QoS throttling on {h.root_cause_id}.",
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
