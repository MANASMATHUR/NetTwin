from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.models import ExecutionStatus, FaultType, IncidentDisposition
from nettwin.simulator import TelecomSimulator


def _mock_resp(status_code=200, tool_calls=None, content="Done", headers=None, body=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = content
    if body is not None:
        resp.json.return_value = body
    else:
        msg = {"role": "assistant", "content": content}
        if tool_calls is not None:
            msg["tool_calls"] = tool_calls
        resp.json.return_value = {"choices": [{"message": msg}], "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160}}
    return resp


def test_batched_telemetry_and_429_retry_with_retry_after(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    seq = [
        _mock_resp(tool_calls=[{"id": "1", "type": "function", "function": {"name": "get_active_anomalies", "arguments": "{}"}}]),
        _mock_resp(status_code=429, headers={"retry-after": "0.01", "x-ratelimit-remaining-tokens": "0"}, body={"error": {"type": "tokens", "code": "rate_limit_exceeded", "message": "TPM limit"}}),
        _mock_resp(tool_calls=[{"id": "2", "type": "function", "function": {"name": "get_node_telemetry", "arguments": json.dumps({"node_ids": ["TOWER-01", "TOWER-02", "TOWER-03"]})}}]),
        _mock_resp(tool_calls=[{"id": "3", "type": "function", "function": {"name": "test_root_cause_hypothesis", "arguments": "{}"}}]),
        _mock_resp(tool_calls=[{"id": "4", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "reroute_backup_link", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_resp(tool_calls=[{"id": "5", "type": "function", "function": {"name": "verify_recovery", "arguments": "{}"}}]),
        _mock_resp(tool_calls=None, content="Completed."),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq), patch("nettwin.agent.time.sleep"):
        rep = agent.investigate(commit_fix=True)

    assert rep.execution_status == ExecutionStatus.COMPLETED
    assert rep.disposition == IncidentDisposition.RESOLVED
    assert len(rep.tool_calls) == 6
    assert rep.token_usage["total_tokens"] > 0


def test_daily_quota_exhaustion_does_not_retry(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sim = TelecomSimulator(seed=42, days=3)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    daily_429 = _mock_resp(
        status_code=429,
        headers={"x-ratelimit-remaining-requests": "0"},
        body={"error": {"type": "requests", "code": "rate_limit_exceeded", "message": "Rate limit reached for requests per day (RPD)"}},
    )
    with patch("nettwin.agent.httpx.post", return_value=daily_429) as mock_post:
        rep = agent.investigate()

    assert mock_post.call_count == 1
    assert rep.execution_status == ExecutionStatus.PROVIDER_ERROR
    assert rep.disposition == IncidentDisposition.UNRESOLVED
    assert rep.rate_limit_info["is_daily_quota_exhausted"] is True


def test_pause_and_resume_without_duplicate_remediation(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    # First run: simulates remediation, then hits persistent 429 (missing headers) -> PAUSED_RATE_LIMITED
    seq1 = [
        _mock_resp(tool_calls=[{"id": "1", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "reroute_backup_link", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_resp(status_code=429, headers={}, body={"error": {"message": "Too many requests"}}),
        _mock_resp(status_code=429, headers={}, body={"error": {"message": "Too many requests"}}),
        _mock_resp(status_code=429, headers={}, body={"error": {"message": "Too many requests"}}),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq1), patch("nettwin.agent.time.sleep"):
        paused = agent.investigate(commit_fix=False)

    assert paused.execution_status == ExecutionStatus.PAUSED_RATE_LIMITED
    assert paused.disposition == IncidentDisposition.UNRESOLVED
    assert len(paused.preserved_messages) > 2

    # Resume: model tries simulate_remediation again -> skipped, then verifies
    seq2 = [
        _mock_resp(tool_calls=[{"id": "2", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "reroute_backup_link", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_resp(tool_calls=[{"id": "3", "type": "function", "function": {"name": "verify_recovery", "arguments": "{}"}}]),
        _mock_resp(tool_calls=None, content="Resumed and verified."),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq2):
        resumed = agent.investigate(commit_fix=False, resume_report=paused)

    assert resumed.execution_status == ExecutionStatus.COMPLETED
    sim_calls = [tc for tc in resumed.tool_calls if tc.tool_name == "simulate_remediation"]
    assert len(sim_calls) == 1


def test_verify_recovery_exits_cleanly_without_extra_groq_call(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim), max_iterations=3)

    seq = [
        _mock_resp(tool_calls=[{"id": "1", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "reroute_backup_link", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_resp(tool_calls=[{"id": "2", "type": "function", "function": {"name": "verify_recovery", "arguments": "{}"}}]),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq) as mock_post:
        rep = agent.investigate(commit_fix=True)

    assert mock_post.call_count == 2
    assert rep.disposition == IncidentDisposition.RESOLVED
    assert rep.errors == []


def test_failed_verification_cannot_produce_resolved(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    seq = [
        _mock_resp(tool_calls=[{"id": "1", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "throttle_non_critical", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_resp(tool_calls=[{"id": "2", "type": "function", "function": {"name": "verify_recovery", "arguments": "{}"}}]),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq):
        rep = agent.investigate(commit_fix=False)

    assert rep.verification is not None
    assert rep.verification.verified is False
    assert rep.disposition != IncidentDisposition.RESOLVED
