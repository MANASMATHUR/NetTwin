import copy

import pytest

from nettwin.simulator import TelecomSimulator


PRIMARY_LINK = "LNK-CORE-01-AGG-01"


def test_reroute_reports_available_capacity_and_projected_utilization():
    sim = TelecomSimulator(seed=42, days=3)
    assessment = sim.assess_reroute_capacity("ACT-01", PRIMARY_LINK)

    assert assessment.overall_status == "FEASIBLE"
    assert assessment.feasible is True
    assert assessment.capacity_data_status == "AVAILABLE"
    assert assessment.backup_link_id == "LNK-CORE-02-AGG-01-BKP"
    assert assessment.current_traffic_load_mbps == 0
    assert assessment.additional_rerouted_load_mbps == sim.kpis["AGG-01"][sim.current_tick].traffic_mbps
    assert assessment.available_capacity_mbps == assessment.current_capacity_mbps
    expected = assessment.projected_traffic_load_mbps / assessment.current_capacity_mbps * 100
    assert assessment.projected_utilization_pct == round(expected, 2)
    assert assessment.remaining_capacity_mbps == round(
        assessment.current_capacity_mbps - assessment.projected_traffic_load_mbps, 2
    )
    assert assessment.selected_backup_path[0] == assessment.backup_link_id
    assert len(assessment.downstream_impacts) == 8
    assert assessment.downstream_impacts[0]["node_id"] == "AGG-01"


def test_reroute_is_rejected_when_backup_link_capacity_is_insufficient():
    sim = TelecomSimulator(seed=42, days=3)
    backup = sim.links["LNK-CORE-02-AGG-01-BKP"]
    backup.capacity_mbps = 1
    tick = sim.current_tick
    rng_state = copy.deepcopy(sim.rng.bit_generator.state)
    actions = dict(sim.committed_actions)
    mitigated = set(sim.mitigated_fault_ids)

    assessment = sim.assess_reroute_capacity("ACT-01", PRIMARY_LINK)
    assert assessment.overall_status == "CAPACITY_LIMITED"
    assert assessment.capacity_status == "CAPACITY_LIMITED"
    assert assessment.feasible is False
    with pytest.raises(ValueError, match="CAPACITY_LIMITED"):
        sim.apply_remediation("reroute_backup_link", PRIMARY_LINK, commit=True, action_id="ACT-01")
    assert sim.links[PRIMARY_LINK].active is True
    assert backup.active is False
    assert sim.current_tick == tick
    assert sim.rng.bit_generator.state == rng_state
    assert sim.committed_actions == actions
    assert sim.mitigated_fault_ids == mitigated


def test_reroute_detects_projected_destination_core_overload():
    sim = TelecomSimulator(seed=42, days=3)
    sim.nodes["CORE-02"].capacity_mbps = 1

    assessment = sim.assess_reroute_capacity("ACT-01", PRIMARY_LINK)
    assert assessment.overall_status == "SECONDARY_IMPACT_DETECTED"
    assert assessment.secondary_impact_status == "SECONDARY_IMPACT_DETECTED"
    assert assessment.feasible is False
    assert any(impact.get("node_id") == "CORE-02" for impact in assessment.secondary_impacts)


def test_missing_backup_capacity_returns_explicit_unavailable_status():
    sim = TelecomSimulator(seed=42, days=3)
    sim.links["LNK-CORE-02-AGG-01-BKP"].capacity_mbps = 0

    assessment = sim.assess_reroute_capacity("ACT-01", PRIMARY_LINK)
    assert assessment.capacity_data_status == "CAPACITY_DATA_UNAVAILABLE"
    assert assessment.overall_status == "INSUFFICIENT_DATA"
    assert assessment.feasible is False


def test_counterfactual_capacity_assessment_does_not_mutate_simulator_state():
    sim = TelecomSimulator(seed=42, days=3)
    tick = sim.current_tick
    rng_state = copy.deepcopy(sim.rng.bit_generator.state)
    links = {link_id: link.active for link_id, link in sim.links.items()}
    kpi_lengths = {node_id: len(records) for node_id, records in sim.kpis.items()}
    faults = copy.deepcopy(sim.active_faults)
    actions = dict(sim.committed_actions)
    utilization = dict(sim.link_utilization)

    sim.assess_reroute_capacity("ACT-01", PRIMARY_LINK)

    assert sim.current_tick == tick
    assert sim.rng.bit_generator.state == rng_state
    assert {link_id: link.active for link_id, link in sim.links.items()} == links
    assert {node_id: len(records) for node_id, records in sim.kpis.items()} == kpi_lengths
    assert sim.active_faults == faults
    assert sim.committed_actions == actions
    assert sim.link_utilization == utilization
