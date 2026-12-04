from __future__ import annotations

import json
from unittest.mock import MagicMock, patch
import httpx

from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.models import AgentState, ExecutionStatus, FaultType, IncidentDisposition
from nettwin.simulator import TelecomSimulator


def _mock_groq_response(tool_calls=None, content="Done", status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = content
    msg = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    resp.json.return_value = {"choices": [{"message": msg}]}
    return resp


def test_missing_api_key_uses_demo_deterministic(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    report = agent.investigate(commit_fix=False)
    assert report.mode == "DEMO / DETERMINISTIC"
    assert report.state == AgentState.SIMULATING_FIX
    assert report.verification is not None and report.verification.verified is False


def test_groq_successful_sequential_tool_calling_and_verification(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    seq = [
        _mock_groq_response(tool_calls=[{"id": "tc1", "type": "function", "function": {"name": "get_active_anomalies", "arguments": "{}"}}]),
        _mock_groq_response(tool_calls=[{"id": "tc2", "type": "function", "function": {"name": "test_root_cause_hypothesis", "arguments": "{}"}}]),
        _mock_groq_response(tool_calls=[{"id": "tc3", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "reroute_backup_link", "target_id": "LNK-CORE-01-AGG-01"})}}]),
        _mock_groq_response(tool_calls=[{"id": "tc4", "type": "function", "function": {"name": "verify_recovery", "arguments": "{}"}}]),
        _mock_groq_response(tool_calls=None, content="Root cause isolated and verified."),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq):
        report = agent.investigate(commit_fix=True)

    assert report.mode == "GROQ_LLM"
    assert report.model_name == "openai/gpt-oss-20b"
    assert len(report.tool_calls) == 5
    assert report.hypothesis is not None
    assert report.verification is not None
    assert report.verification.verified is True
    assert report.state == AgentState.RESOLVED


def test_groq_invalid_tool_name_and_malformed_json(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    sim = TelecomSimulator(seed=42, days=3)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    seq = [
        _mock_groq_response(tool_calls=[{"id": "tc1", "type": "function", "function": {"name": "nonexistent_tool", "arguments": "{}"}}]),
        _mock_groq_response(tool_calls=[{"id": "tc2", "type": "function", "function": {"name": "inspect_network_topology", "arguments": "{bad_json"}}]),
        _mock_groq_response(tool_calls=None, content="Escalating."),
    ]
    with patch("nettwin.agent.httpx.post", side_effect=seq):
        report = agent.investigate(commit_fix=False)

    assert report.tool_calls[0].result_summary.startswith("Unknown tool")
    assert "Invalid arguments" in report.tool_calls[1].result_summary
    assert report.state == AgentState.ESCALATED


def test_groq_timeout(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    sim = TelecomSimulator(seed=42, days=3)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    with patch("nettwin.agent.httpx.post", side_effect=httpx.TimeoutException("timeout")):
        report = agent.investigate()

    assert report.state == AgentState.ESCALATED
    assert any("timed out" in e for e in report.errors)


def test_groq_malformed_response_envelopes_fail_closed(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    sim = TelecomSimulator(seed=42, days=3)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    invalid_json = MagicMock(status_code=200)
    invalid_json.json.side_effect = ValueError("bad json")
    with patch("nettwin.agent.httpx.post", return_value=invalid_json):
        bad_json_report = agent.investigate()
    assert bad_json_report.execution_status == ExecutionStatus.PROVIDER_ERROR
    assert any("invalid JSON" in error for error in bad_json_report.errors)

    malformed_tool_call = _mock_groq_response(tool_calls=[{"id": "tc1", "type": "function"}])
    with patch("nettwin.agent.httpx.post", return_value=malformed_tool_call):
        bad_tool_report = agent.investigate()
    assert bad_tool_report.execution_status == ExecutionStatus.PROVIDER_ERROR
    assert any("malformed tool call" in error for error in bad_tool_report.errors)


def test_groq_rate_limit_429(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    sim = TelecomSimulator(seed=42, days=3)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim))

    with patch("nettwin.agent.httpx.post", return_value=_mock_groq_response(status_code=429, content="rate limit")), patch("nettwin.agent.time.sleep"):
        report = agent.investigate()

    assert report.execution_status == ExecutionStatus.PAUSED_RATE_LIMITED
    assert report.disposition == IncidentDisposition.UNRESOLVED
    assert any("429" in e for e in report.errors)


def test_groq_max_iterations_and_failed_remediation(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    agent = NetTwinAgent(sim, ContextualAnalytics(sim), max_iterations=2)

    # Choosing throttle_non_critical on fiber_degradation fails to fix the fiber link
    loop_resp = _mock_groq_response(
        tool_calls=[{"id": "tc1", "type": "function", "function": {"name": "simulate_remediation", "arguments": json.dumps({"action_type": "throttle_non_critical", "target_id": "LNK-CORE-01-AGG-01"})}}]
    )
    with patch("nettwin.agent.httpx.post", return_value=loop_resp):
        report = agent.investigate(commit_fix=False)

    assert any("max_iterations" in e for e in report.errors)
    assert report.verification is not None
    assert report.verification.verified is False
    assert report.state == AgentState.SIMULATING_FIX
