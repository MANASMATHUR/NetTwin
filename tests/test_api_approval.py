import pytest
from fastapi import HTTPException

from nettwin import main
from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.models import FaultType
from nettwin.simulator import TelecomSimulator


def _setup(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    sim = TelecomSimulator(seed=42, days=3)
    analytics = ContextualAnalytics(sim)
    monkeypatch.setattr(main, "sim", sim)
    monkeypatch.setattr(main, "analytics", analytics)
    monkeypatch.setattr(main, "agent", NetTwinAgent(sim, analytics))
    main.pending_approvals.clear()
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    return sim


def test_api_approval_is_bound_to_the_exact_proposed_action(monkeypatch):
    sim = _setup(monkeypatch)
    payload = main.run_investigation(main.InvestigateRequest(commit_fix=False, force_deterministic=True))
    assert payload["mode"] == "DEMO / DETERMINISTIC"
    assert payload["counterfactual_assessment"]["overall_status"] == "FEASIBLE"
    assert payload["verification"]["verified"] is False
    assert payload["verification"]["verification_steps"] == 0
    original_tick = sim.current_tick
    original_route = sim.links["LNK-CORE-01-AGG-01"].active

    with pytest.raises(HTTPException) as invalid:
        main.approve_investigation(main.ApproveRequest(
            investigation_id=payload["investigation_id"], action_id="wrong-action"
        ))
    assert invalid.value.status_code == 409
    assert sim.current_tick == original_tick
    assert sim.links["LNK-CORE-01-AGG-01"].active == original_route

    result = main.approve_investigation(main.ApproveRequest(
        investigation_id=payload["investigation_id"],
        action_id=payload["selected_action"]["action_id"],
    ))
    assert result["verification"]["verification_steps"] == 5
    assert result["selected_action"] == payload["selected_action"]
    assert result["state"] == "RESOLVED"
    with pytest.raises(HTTPException) as duplicate:
        main.approve_investigation(main.ApproveRequest(
            investigation_id=payload["investigation_id"],
            action_id=payload["selected_action"]["action_id"],
        ))
    assert duplicate.value.status_code == 404


def test_api_rejects_unbound_commit_request(monkeypatch):
    sim = _setup(monkeypatch)
    original_tick = sim.current_tick
    with pytest.raises(HTTPException) as rejected:
        main.run_investigation(main.InvestigateRequest(commit_fix=True))
    assert rejected.value.status_code == 400
    assert sim.current_tick == original_tick
    assert not sim.mitigated_fault_ids


def test_api_does_not_offer_approval_for_capacity_limited_reroute(monkeypatch):
    sim = _setup(monkeypatch)
    sim.links["LNK-CORE-02-AGG-01-BKP"].capacity_mbps = 1
    tick = sim.current_tick

    payload = main.run_investigation(main.InvestigateRequest(force_deterministic=True))

    assert payload["selected_action"] is None
    assert payload["counterfactual_assessment"]["overall_status"] == "CAPACITY_LIMITED"
    assert payload["counterfactual_assessment"]["feasible"] is False
    assert not main.pending_approvals
    with pytest.raises(HTTPException) as rejected:
        main.approve_investigation(main.ApproveRequest(
            investigation_id=payload["investigation_id"], action_id="ACT-01"
        ))
    assert rejected.value.status_code == 404
    assert sim.current_tick == tick
    assert sim.links["LNK-CORE-01-AGG-01"].active is True
