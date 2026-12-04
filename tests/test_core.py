from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.models import AgentState, FaultType
from nettwin.simulator import TelecomSimulator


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
    assert report.verification.verified is False
    assert report.verification.verification_steps == 0
    assert report.state == AgentState.SIMULATING_FIX

    # Commit the fix and verify anomalies clear
    committed = agent.investigate(commit_fix=True)
    assert committed.verification is not None
    assert committed.verification.verified is True
    assert committed.verification.verification_steps == 5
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


def test_counterfactual_is_isolated_and_does_not_advance_or_mutate():
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    before_tick = sim.current_tick
    before_kpis = {node_id: records[-1].model_dump() for node_id, records in sim.kpis.items()}
    before_links = {link_id: link.active for link_id, link in sim.links.items()}
    before_rng = sim.rng.bit_generator.state.copy()

    prediction = sim.apply_remediation("reroute_backup_link", "LNK-CORE-01-AGG-01", commit=False)

    assert prediction["after_avg_latency_ms"] < prediction["before_avg_latency_ms"]
    assert sim.current_tick == before_tick
    assert {node_id: records[-1].model_dump() for node_id, records in sim.kpis.items()} == before_kpis
    assert {link_id: link.active for link_id, link in sim.links.items()} == before_links
    assert sim.rng.bit_generator.state == before_rng
    assert not sim.mitigated_fault_ids


def test_approved_remediation_collects_five_new_observations():
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    report = NetTwinAgent(sim, ContextualAnalytics(sim)).investigate(commit_fix=True)

    assert report.verification is not None
    assert report.verification.verification_steps == 5
    assert len(report.verification.sampled_metrics) == 5
    ticks = [sample["tick"] for sample in report.verification.sampled_metrics]
    assert ticks == sorted(set(ticks))
    assert ticks[0] > sim.total_ticks - 6
    assert report.state == AgentState.RESOLVED


def test_reroute_secondary_overload_prevents_resolution():
    sim = TelecomSimulator(seed=42, days=3)
    backup = sim.links["LNK-CORE-02-AGG-01-BKP"]
    backup.capacity_mbps = 10.0
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    report = NetTwinAgent(sim, ContextualAnalytics(sim)).investigate(commit_fix=True)

    assert report.verification is not None
    assert report.verification.secondary_path_max_utilization_pct > 95.0
    assert report.verification.verified is False
    assert report.state == AgentState.ESCALATED
    assert report.disposition.value != "RESOLVED"


def test_temporary_improvement_then_deterioration_fails_sustained_verification():
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    original_advance = sim.advance
    calls = 0

    def advance_then_introduce_new_fault():
        nonlocal calls
        records = original_advance()
        calls += 1
        if calls == 1:
            sim.inject_fault(
                FaultType.BACKHAUL_CONGESTION,
                "AGG-01",
                severity=1.0,
                start_tick=sim.current_tick + 1,
                duration_ticks=4,
            )
        return records

    sim.advance = advance_then_introduce_new_fault  # type: ignore[method-assign]
    report = NetTwinAgent(sim, ContextualAnalytics(sim)).investigate(commit_fix=True)

    assert report.verification is not None
    assert report.verification.verification_steps == 5
    assert report.verification.sampled_metrics[0]["latency_ms"] < report.verification.before_avg_latency_ms
    assert report.verification.sampled_metrics[-1]["latency_ms"] > report.verification.sampled_metrics[0]["latency_ms"]
    assert report.verification.verified is False
    assert report.state == AgentState.ESCALATED


def test_approval_is_required_before_any_committed_change():
    sim = TelecomSimulator(seed=42, days=3)
    sim.inject_fault(FaultType.FIBER_DEGRADATION, "LNK-CORE-01-AGG-01", severity=0.85)
    tick_before = sim.current_tick
    link_states_before = {link_id: link.active for link_id, link in sim.links.items()}

    report = NetTwinAgent(sim, ContextualAnalytics(sim)).investigate(commit_fix=False)

    assert report.verification is not None and not report.verification.verified
    assert report.disposition.value == "UNRESOLVED"
    assert sim.current_tick == tick_before
    assert {link_id: link.active for link_id, link in sim.links.items()} == link_states_before
    assert not sim.mitigated_fault_ids


def test_unsupported_or_wrong_target_remediation_is_rejected():
    sim = TelecomSimulator(seed=42, days=3)
    try:
        sim.apply_remediation("reroute_backup_link", "TOWER-01", commit=True)
    except ValueError:
        pass
    else:
        raise AssertionError("reroute remediation must require a link target")
