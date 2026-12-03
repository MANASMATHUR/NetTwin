from app.agent import NetTwinAgent
from app.analytics import ContextualAnalytics
from app.models import AgentState, FaultType
from app.simulator import TelecomSimulator


def test_simulator_topology_and_baselines():
    sim = TelecomSimulator(seed=42, days=3)
    assert len(sim.nodes) == 48
    assert len(sim.links) >= 46
    analytics = ContextualAnalytics(sim)
    anoms = analytics.detect_anomalies()
    # Clean baseline should have very few or zero false positives
    assert len(anoms) <= 2


def test_fiber_degradation_rca_and_counterfactual_fix():
    sim = TelecomSimulator(seed=42, days=3)
    analytics = ContextualAnalytics(sim)
    agent = NetTwinAgent(sim, analytics)

    fault = sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    assert len(fault.affected_node_ids) >= 6

    report = agent.investigate(commit_fix=False)
    assert report.hypothesis is not None
    assert report.hypothesis.root_cause_id == "LNK-CORE-01-AGG-01"
    assert report.selected_action is not None
    assert report.selected_action.action_type == "reroute_backup_link"
    assert report.verification is not None
    assert report.verification.verified is True
    assert report.state == AgentState.RESOLVED

    # Commit the fix and verify anomalies clear
    committed = agent.investigate(commit_fix=True)
    assert committed.verification is not None
    assert committed.verification.after_anomaly_count < committed.verification.before_anomaly_count


def test_equipment_fault_isolated_tower():
    sim = TelecomSimulator(seed=99, days=3)
    analytics = ContextualAnalytics(sim)
    agent = NetTwinAgent(sim, analytics)

    sim.inject_fault(FaultType.EQUIPMENT_FAULT, "TOWER-05", severity=0.9)
    report = agent.investigate(commit_fix=True)
    assert report.hypothesis is not None
    assert report.hypothesis.root_cause_id == "TOWER-05"
    assert report.selected_action is not None
    assert report.selected_action.action_type == "reset_radio_unit"
    assert report.state == AgentState.RESOLVED
