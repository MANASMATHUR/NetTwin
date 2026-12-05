from __future__ import annotations

import math
import copy
from datetime import datetime, timedelta, timezone
from typing import Any
import networkx as nx
import numpy as np

from .models import (
    FaultEvent,
    FaultType,
    KPIRecord,
    NetworkLink,
    NetworkNode,
    NodeType,
    Region,
    RemediationAssessment,
)

TICKS_PER_HOUR = 12
TICKS_PER_DAY = 288
DEFAULT_DAYS = 7
TOTAL_TICKS = TICKS_PER_DAY * DEFAULT_DAYS  # 2016 ticks (7 days @ 5-min)


class TelecomSimulator:
    """
    Deterministic, seeded causal telecom network simulator.
    Fidelity:
      - Schema fidelity: Standard RAN/backhaul KPIs (PRB utilization, latency, packet loss, SINR, CQI, throughput).
      - Statistical fidelity: Diurnal + weekday/weekend + profile-specific traffic curves with seeded Gaussian noise.
      - Causal/Physical approximation: Simplified queuing delay, tail-drop packet loss, and 1-tick upstream-to-downstream
        fault propagation. Does NOT model full 3GPP RF ray-tracing or packet-level ns-3/Simu5G dynamics.
    """

    def __init__(self, seed: int = 42, days: int = DEFAULT_DAYS) -> None:
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.days = days
        self.total_ticks = TICKS_PER_DAY * days
        self.start_time = datetime(2026, 11, 26, 0, 0, 0, tzinfo=timezone.utc)

        self.nodes: dict[str, NetworkNode] = {}
        self.links: dict[str, NetworkLink] = {}
        self.graph = nx.DiGraph()
        self.kpis: dict[str, list[KPIRecord]] = {}  # node_id -> list of KPIRecord by tick
        self.active_faults: list[FaultEvent] = []
        self.mitigated_fault_ids: set[str] = set()
        self.committed_actions: dict[str, str] = {}
        self.link_utilization: dict[str, float] = {}
        self.current_tick: int = self.total_ticks - 1

        self._build_topology()
        self._baseline_rng_state = copy.deepcopy(self.rng.bit_generator.state)
        self._generate_baseline_telemetry()

    def _tick_to_iso(self, tick: int) -> str:
        dt = self.start_time + timedelta(minutes=5 * tick)
        return dt.isoformat()

    def _build_topology(self) -> None:
        # 2 Core Routers
        cores = [
            NetworkNode(
                id="CORE-01",
                name="Core Router West",
                node_type=NodeType.CORE,
                region=Region.DOWNTOWN,
                lat=12.9716,
                lon=77.5946,
                capacity_mbps=20000.0,
                profile="urban_commercial",
            ),
            NetworkNode(
                id="CORE-02",
                name="Core Router East",
                node_type=NodeType.CORE,
                region=Region.TECH_PARK,
                lat=12.9780,
                lon=77.6400,
                capacity_mbps=20000.0,
                profile="tech_campus",
            ),
        ]
        for c in cores:
            self.nodes[c.id] = c
            self.graph.add_node(c.id, **c.model_dump())

        # 6 Aggregation Routers across 4 regions
        agg_specs = [
            ("AGG-01", "Agg Downtown North", Region.DOWNTOWN, 12.9850, 77.5900, "CORE-01", "CORE-02", "urban_commercial"),
            ("AGG-02", "Agg Downtown South", Region.DOWNTOWN, 12.9580, 77.5980, "CORE-01", "CORE-02", "urban_commercial"),
            ("AGG-03", "Agg TechPark Central", Region.TECH_PARK, 12.9820, 77.6650, "CORE-02", "CORE-01", "tech_campus"),
            ("AGG-04", "Agg TechPark South", Region.TECH_PARK, 12.9450, 77.6750, "CORE-02", "CORE-01", "tech_campus"),
            ("AGG-05", "Agg Residential North", Region.RESIDENTIAL_NORTH, 13.0250, 77.5850, "CORE-01", "CORE-02", "residential"),
            ("AGG-06", "Agg Harbor East", Region.HARBOR_EAST, 12.9600, 77.7100, "CORE-02", "CORE-01", "industrial"),
        ]
        for aid, name, reg, lat, lon, p_id, b_id, prof in agg_specs:
            node = NetworkNode(
                id=aid,
                name=name,
                node_type=NodeType.AGGREGATION,
                region=reg,
                lat=lat,
                lon=lon,
                capacity_mbps=5000.0,
                parent_id=p_id,
                backup_parent_id=b_id,
                profile=prof,
            )
            self.nodes[aid] = node
            self.graph.add_node(aid, **node.model_dump())

            # Primary uplink
            prim_link = NetworkLink(
                id=f"LNK-{p_id}-{aid}",
                source_id=p_id,
                target_id=aid,
                capacity_mbps=5000.0,
                base_latency_ms=4.0,
                is_backup=False,
                active=True,
            )
            self.links[prim_link.id] = prim_link
            self.graph.add_edge(p_id, aid, **prim_link.model_dump())

            # Backup uplink
            bkp_link = NetworkLink(
                id=f"LNK-{b_id}-{aid}-BKP",
                source_id=b_id,
                target_id=aid,
                capacity_mbps=5000.0,
                base_latency_ms=6.5,
                is_backup=True,
                active=False,
            )
            self.links[bkp_link.id] = bkp_link
            self.graph.add_edge(b_id, aid, **bkp_link.model_dump())

        # 40 Cell Towers (~6-7 per Aggregation Router)
        tower_counts = [7, 7, 7, 6, 7, 6]
        t_idx = 1
        for agg_idx, count in enumerate(tower_counts):
            agg_id = f"AGG-0{agg_idx + 1}"
            agg = self.nodes[agg_id]
            for j in range(count):
                angle = (2 * math.pi * j) / count
                radius = 0.012 + 0.008 * float(self.rng.random())
                lat = round(agg.lat + radius * math.sin(angle), 5)
                lon = round(agg.lon + radius * math.cos(angle), 5)
                tid = f"TOWER-{t_idx:02d}"
                node = NetworkNode(
                    id=tid,
                    name=f"gNodeB {agg.region.value} #{j+1}",
                    node_type=NodeType.TOWER,
                    region=agg.region,
                    lat=lat,
                    lon=lon,
                    capacity_mbps=600.0,
                    parent_id=agg_id,
                    profile=agg.profile,
                )
                self.nodes[tid] = node
                self.graph.add_node(tid, **node.model_dump())

                t_link = NetworkLink(
                    id=f"LNK-{agg_id}-{tid}",
                    source_id=agg_id,
                    target_id=tid,
                    capacity_mbps=600.0,
                    base_latency_ms=8.0 + float(self.rng.uniform(0.5, 3.0)),
                    is_backup=False,
                    active=True,
                )
                self.links[t_link.id] = t_link
                self.graph.add_edge(agg_id, tid, **t_link.model_dump())
                t_idx += 1

    def _diurnal_factor(self, tick: int, profile: str) -> float:
        hour = (tick % TICKS_PER_DAY) / TICKS_PER_HOUR
        day_of_week = (tick // TICKS_PER_DAY) % 7
        is_weekend = day_of_week >= 5

        if profile == "urban_commercial":
            base = 0.35 + 0.50 * math.exp(-((hour - 14.0) ** 2) / 22.0)
            return base * (0.75 if is_weekend else 1.0)
        if profile == "tech_campus":
            base = 0.25 + 0.60 * math.exp(-((hour - 13.5) ** 2) / 18.0)
            return base * (0.55 if is_weekend else 1.0)
        if profile == "residential":
            base = 0.30 + 0.55 * math.exp(-((hour - 20.5) ** 2) / 16.0)
            return base * (1.12 if is_weekend else 1.0)
        # industrial
        return 0.45 + 0.25 * math.sin((hour - 6.0) * math.pi / 12.0)

    def _compute_kpis(
        self,
        node: NetworkNode,
        tick: int,
        traffic_mbps: float,
        extra_latency_ms: float = 0.0,
        extra_loss_pct: float = 0.0,
        sinr_penalty_db: float = 0.0,
    ) -> KPIRecord:
        traffic = max(5.0, min(node.capacity_mbps * 1.15, traffic_mbps))
        util = min(100.0, (traffic / node.capacity_mbps) * 100.0)
        u_frac = util / 100.0

        base_lat = 10.0 if node.node_type == NodeType.TOWER else 4.0
        congestion_delay = 55.0 * (max(0.0, u_frac - 0.70) / 0.30) ** 2
        latency = base_lat + congestion_delay + extra_latency_ms + float(self.rng.normal(0, 0.8))
        latency = max(1.5, round(latency, 2))

        tail_drop = 5.0 * (max(0.0, u_frac - 0.85) / 0.15) ** 2
        loss = 0.04 + tail_drop + extra_loss_pct + abs(float(self.rng.normal(0, 0.03)))
        loss = min(95.0, max(0.0, round(loss, 3)))

        sinr = 18.5 - 3.5 * u_frac - sinr_penalty_db + float(self.rng.normal(0, 0.6))
        sinr = round(max(-8.0, min(30.0, sinr)), 2)
        cqi = float(max(1, min(15, round(1.0 + (sinr + 5.0) * 0.45))))

        radio_eff = 0.40 + 0.60 * (cqi / 15.0)
        throughput = min(node.capacity_mbps, traffic) * (1.0 - loss / 100.0) * radio_eff
        throughput = max(0.0, round(throughput, 2))

        return KPIRecord(
            tick=tick,
            timestamp=self._tick_to_iso(tick),
            node_id=node.id,
            traffic_mbps=round(traffic, 2),
            throughput_mbps=throughput,
            prb_utilization=round(util, 2),
            latency_ms=latency,
            packet_loss_pct=loss,
            sinr_db=sinr,
            cqi=cqi,
        )

    def _generate_baseline_telemetry(self) -> None:
        self.kpis = {nid: [] for nid in self.nodes}
        # Generate towers first, then aggregate up to AGG and CORE
        tower_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.TOWER]
        agg_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.AGGREGATION]
        core_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.CORE]

        tower_scale = {tid: float(self.rng.uniform(0.75, 1.05)) for tid in tower_ids}
        self.tower_scale = tower_scale
        self.baseline_kpis: dict[str, list[KPIRecord]] = {nid: [] for nid in self.nodes}

        for tick in range(self.total_ticks):
            tick_traffic: dict[str, float] = {}
            for tid in tower_ids:
                node = self.nodes[tid]
                df = self._diurnal_factor(tick, node.profile)
                noise = float(self.rng.normal(1.0, 0.04))
                traffic = node.capacity_mbps * df * tower_scale[tid] * noise
                tick_traffic[tid] = traffic
                record = self._compute_kpis(node, tick, traffic)
                self.kpis[tid].append(record)
                self.baseline_kpis[tid].append(record)

            for aid in agg_ids:
                children = [tid for tid in tower_ids if self.nodes[tid].parent_id == aid]
                agg_traffic = sum(tick_traffic[c] for c in children)
                tick_traffic[aid] = agg_traffic
                record = self._compute_kpis(self.nodes[aid], tick, agg_traffic)
                self.kpis[aid].append(record)
                self.baseline_kpis[aid].append(record)

            for cid in core_ids:
                children = [aid for aid in agg_ids if self.get_active_parent(aid) == cid]
                core_traffic = sum(tick_traffic[c] for c in children)
                tick_traffic[cid] = core_traffic
                record = self._compute_kpis(self.nodes[cid], tick, core_traffic)
                self.kpis[cid].append(record)
                self.baseline_kpis[cid].append(record)

    def get_active_parent(self, node_id: str) -> str | None:
        node = self.nodes.get(node_id)
        if not node:
            return None
        if node.node_type == NodeType.TOWER:
            return node.parent_id
        if node.node_type == NodeType.AGGREGATION:
            for link in self.links.values():
                if link.target_id == node_id and link.active:
                    return link.source_id
            return node.parent_id
        return None

    def get_downstream_nodes(self, target_id: str, target_kind: str = "node") -> list[str]:
        if target_kind == "link":
            link = self.links.get(target_id)
            if not link:
                return []
            start_node = link.target_id
        else:
            start_node = target_id

        if start_node not in self.nodes:
            return []

        result = [start_node]
        queue = [start_node]
        while queue:
            curr = queue.pop(0)
            for nid, n in self.nodes.items():
                if self.get_active_parent(nid) == curr and nid not in result:
                    result.append(nid)
                    queue.append(nid)
        return result

    def inject_fault(
        self,
        fault_type: FaultType,
        target_id: str,
        severity: float = 0.8,
        start_tick: int | None = None,
        duration_ticks: int = 12,
    ) -> FaultEvent:
        if start_tick is None:
            start_tick = max(0, self.current_tick - 6)
        end_tick = start_tick + duration_ticks

        target_kind = "link" if target_id in self.links else "node"
        affected = self.get_downstream_nodes(target_id, target_kind)
        if fault_type == FaultType.EQUIPMENT_FAULT and target_kind == "node":
            affected = [target_id]

        fault = FaultEvent(
            fault_id=f"FLT-{len(self.active_faults) + 1:03d}",
            fault_type=fault_type,
            target_id=target_id,
            target_kind=target_kind,
            severity=severity,
            start_tick=start_tick,
            end_tick=end_tick,
            description=f"{fault_type.value} on {target_id} (severity={severity:.2f})",
            affected_node_ids=affected,
        )
        self.active_faults.append(fault)
        self._apply_fault_to_kpis(fault)
        return fault

    def _apply_fault_to_kpis(self, fault: FaultEvent) -> None:
        sev = fault.severity
        for t in range(fault.start_tick, min((fault.end_tick or self.current_tick) + 1, len(next(iter(self.kpis.values()))))):
            for nid in fault.affected_node_ids:
                node = self.nodes[nid]
                # 1-tick causal lag for downstream towers
                is_root = (fault.target_kind == "node" and nid == fault.target_id) or (
                    fault.target_kind == "link" and nid == self.links[fault.target_id].target_id
                )
                if not is_root and t == fault.start_tick:
                    continue

                rec = self.kpis[nid][t]
                if fault.fault_type == FaultType.FIBER_DEGRADATION:
                    extra_lat = 45.0 + 75.0 * sev
                    extra_loss = 3.0 + 9.0 * sev
                    updated = self._compute_kpis(node, t, rec.traffic_mbps, extra_latency_ms=extra_lat, extra_loss_pct=extra_loss)
                elif fault.fault_type == FaultType.BACKHAUL_CONGESTION:
                    boosted_traffic = node.capacity_mbps * (0.90 + 0.15 * sev)
                    updated = self._compute_kpis(node, t, boosted_traffic, extra_latency_ms=20.0 * sev)
                elif fault.fault_type == FaultType.EQUIPMENT_FAULT:
                    updated = self._compute_kpis(node, t, rec.traffic_mbps, extra_loss_pct=6.0 * sev, sinr_penalty_db=14.0 * sev)
                elif fault.fault_type == FaultType.TRAFFIC_SURGE:
                    boosted_traffic = rec.traffic_mbps * (1.6 + 0.6 * sev)
                    updated = self._compute_kpis(node, t, boosted_traffic)
                else:
                    updated = rec
                self.kpis[nid][t] = updated

    def reset_faults(self) -> None:
        self.active_faults.clear()
        self.mitigated_fault_ids.clear()
        self.committed_actions.clear()
        for link in self.links.values():
            link.active = not link.is_backup
        self.rng.bit_generator.state = copy.deepcopy(self._baseline_rng_state)
        self._generate_baseline_telemetry()

    def assess_reroute_capacity(self, action_id: str, target_id: str) -> RemediationAssessment:
        """Assess a core-to-aggregation reroute from live simulator capacity and traffic."""
        def unavailable(reason: str) -> RemediationAssessment:
            return RemediationAssessment(
                action_id=action_id, action_type="reroute_backup_link", target_id=target_id,
                capacity_status="INSUFFICIENT_DATA", capacity_data_status="CAPACITY_DATA_UNAVAILABLE",
                secondary_impact_status="INSUFFICIENT_DATA", overall_status="INSUFFICIENT_DATA",
                feasible=False, reason=reason,
            )

        primary = self.links.get(target_id)
        if primary is None or primary.is_backup or not primary.active or primary.target_id not in self.nodes:
            return unavailable("A valid active primary core-to-aggregation link is required.")
        agg = self.nodes[primary.target_id]
        if agg.node_type != NodeType.AGGREGATION:
            return unavailable("The reroute target is not an aggregation node.")
        backup = next((link for link in self.links.values()
                       if link.target_id == agg.id and link.is_backup), None)
        if backup is None or backup.source_id not in self.nodes:
            return unavailable("No connected backup core path is available.")
        tick = self.current_tick
        required_ids = [agg.id, backup.source_id]
        if any(nid not in self.kpis or tick >= len(self.kpis[nid]) for nid in required_ids):
            return unavailable("Current traffic observations are unavailable for the affected path.")
        capacities = [backup.capacity_mbps, self.nodes[backup.source_id].capacity_mbps, agg.capacity_mbps]
        if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0 for value in capacities):
            return unavailable("Capacity data is missing, invalid, or zero for the affected path.")

        demand = self.kpis[agg.id][tick].traffic_mbps
        current_core_load = self.kpis[backup.source_id][tick].traffic_mbps
        if not math.isfinite(demand) or demand < 0 or not math.isfinite(current_core_load) or current_core_load < 0:
            return unavailable("Current aggregation traffic is unavailable or invalid.")
        backup_load = self.kpis[agg.id][tick].traffic_mbps if backup.active else 0.0
        backup_available = max(0.0, backup.capacity_mbps - backup_load)
        projected_backup_load = backup_load + demand
        projected_backup_util = projected_backup_load / backup.capacity_mbps * 100.0

        core = self.nodes[backup.source_id]
        core_record = self.kpis[core.id][tick]
        current_core_load = core_record.traffic_mbps
        projected_core_load = current_core_load + demand
        projected_core_util = projected_core_load / core.capacity_mbps * 100.0
        core_links: list[dict[str, Any]] = []
        missing_core_data = False
        for link in self.links.values():
            if not link.active or link.is_backup or link.source_id != core.id:
                continue
            target_record = self.kpis.get(link.target_id, [])
            if tick >= len(target_record) or not math.isfinite(link.capacity_mbps) or link.capacity_mbps <= 0:
                missing_core_data = True
                continue
            load = target_record[tick].traffic_mbps
            if link.target_id == agg.id:
                load = 0.0  # this primary route is moved to the backup path
            core_links.append({"link_id": link.id, "target_id": link.target_id,
                               "capacity_mbps": link.capacity_mbps, "current_load_mbps": load,
                               "projected_utilization_pct": round(load / link.capacity_mbps * 100.0, 2)})
        if missing_core_data:
            return unavailable("One or more shared core path observations are unavailable.")
        core_links.append({"link_id": backup.id, "target_id": agg.id,
                           "capacity_mbps": backup.capacity_mbps, "current_load_mbps": backup_load,
                           "projected_load_mbps": projected_backup_load,
                           "projected_utilization_pct": round(projected_backup_util, 2)})

        path_links = [backup.id]
        downstream_impacts = [{
            "node_id": agg.id, "link_id": backup.id, "capacity_mbps": agg.capacity_mbps,
            "traffic_mbps": demand, "utilization_pct": round(demand / agg.capacity_mbps * 100.0, 2),
            "impact": "UNCHANGED_AGGREGATION_TRAFFIC",
        }]
        downstream = self.get_downstream_nodes(agg.id)
        for node_id in downstream:
            if node_id == agg.id:
                continue
            node = self.nodes[node_id]
            if (not math.isfinite(node.capacity_mbps) or node.capacity_mbps <= 0
                    or tick >= len(self.kpis.get(node_id, []))):
                return unavailable(f"Capacity or traffic data is unavailable for downstream node {node_id}.")
            parent_link = next((link for link in self.links.values()
                                if link.active and link.source_id == agg.id and link.target_id == node_id), None)
            if parent_link is None or not math.isfinite(parent_link.capacity_mbps) or parent_link.capacity_mbps <= 0:
                return unavailable(f"An active downstream path is unavailable for {node_id}.")
            path_links.append(parent_link.id)
            record = self.kpis[node_id][tick]
            if not math.isfinite(record.traffic_mbps) or record.traffic_mbps < 0:
                return unavailable(f"Traffic data is unavailable or invalid for downstream node {node_id}.")
            downstream_impacts.append({"node_id": node_id, "link_id": parent_link.id,
                                       "capacity_mbps": node.capacity_mbps,
                                       "traffic_mbps": record.traffic_mbps,
                                       "utilization_pct": round(record.traffic_mbps / node.capacity_mbps * 100.0, 2),
                                       "impact": "UNCHANGED_DOWNSTREAM_TRAFFIC"})

        impacts = []
        if projected_core_util > 95.0:
            impacts.append({"node_id": core.id, "capacity_mbps": core.capacity_mbps,
                            "current_load_mbps": current_core_load, "projected_load_mbps": projected_core_load,
                            "projected_utilization_pct": round(projected_core_util, 2),
                            "status": "SECONDARY_IMPACT_DETECTED"})
        if projected_backup_util > 95.0:
            impacts.append({"link_id": backup.id, "capacity_mbps": backup.capacity_mbps,
                            "current_load_mbps": backup_load, "projected_load_mbps": projected_backup_load,
                            "projected_utilization_pct": round(projected_backup_util, 2),
                            "status": "SECONDARY_IMPACT_DETECTED"})

        capacity_limited = projected_backup_util > 95.0
        secondary = projected_core_util > 95.0
        status = "CAPACITY_LIMITED" if capacity_limited else "SECONDARY_IMPACT_DETECTED" if secondary else "FEASIBLE"
        return RemediationAssessment(
            action_id=action_id, action_type="reroute_backup_link", target_id=target_id,
            selected_backup_path=path_links, backup_link_id=backup.id,
            current_capacity_mbps=backup.capacity_mbps, current_traffic_load_mbps=backup_load,
            available_capacity_mbps=round(backup_available, 2), additional_rerouted_load_mbps=round(demand, 2),
            projected_traffic_load_mbps=round(projected_backup_load, 2),
            remaining_capacity_mbps=round(backup.capacity_mbps - projected_backup_load, 2),
            current_utilization_pct=round(backup_load / backup.capacity_mbps * 100.0, 2),
            projected_utilization_pct=round(projected_backup_util, 2),
            capacity_status="CAPACITY_LIMITED" if capacity_limited else "FEASIBLE",
            capacity_data_status="AVAILABLE",
            secondary_impact_status="SECONDARY_IMPACT_DETECTED" if secondary else "CLEAR",
            overall_status=status, feasible=status == "FEASIBLE",
            reason=("Projected backup utilization exceeds the 95% safety threshold." if capacity_limited
                    else "The destination core would exceed the 95% safety threshold." if secondary else None),
            core_link_utilization=core_links, secondary_impacts=impacts, downstream_impacts=downstream_impacts,
        )

    def apply_remediation(self, action_type: str, target_id: str, commit: bool = False, action_id: str = "ACT-UNKNOWN") -> dict[str, Any]:
        """
        Counterfactual remediation: evaluates before/after KPIs on affected nodes.
        If commit=True, mutates simulator state; if commit=False, simulates without mutating.
        """
        if action_type not in {"reroute_backup_link", "rebalance_capacity", "reset_radio_unit", "throttle_non_critical"}:
            raise ValueError(f"Unsupported remediation: {action_type}")
        if target_id not in self.nodes and target_id not in self.links:
            raise ValueError(f"Unknown remediation target: {target_id}")
        if action_type == "reroute_backup_link" and target_id not in self.links:
            raise ValueError("reroute_backup_link requires a link target")

        assessment = self.assess_reroute_capacity(action_id, target_id) if action_type == "reroute_backup_link" else None
        if commit and assessment is not None and not assessment.feasible:
            raise ValueError(f"Remediation rejected: {assessment.overall_status}: {assessment.reason or 'capacity check failed'}")

        tick = self.current_tick
        affected = self.get_downstream_nodes(target_id, "link" if target_id in self.links else "node")
        if not affected:
            affected = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.TOWER][:5]

        before_lats = [self.kpis[nid][tick].latency_ms for nid in affected]
        before_losses = [self.kpis[nid][tick].packet_loss_pct for nid in affected]
        active_fiber_lat = 0.0
        active_fiber_loss = 0.0
        for fault in self.active_faults:
            if fault.target_id == target_id and fault.fault_type == FaultType.FIBER_DEGRADATION and fault.fault_id not in self.mitigated_fault_ids:
                active_fiber_lat = 45.0 + 75.0 * fault.severity
                active_fiber_loss = 3.0 + 9.0 * fault.severity

        # Predict from the untouched baseline series. Restore the RNG after each
        # counterfactual so candidate evaluation cannot change future telemetry.
        rng_state = copy.deepcopy(self.rng.bit_generator.state)
        after_lats: list[float] = []
        after_losses: list[float] = []
        after_throughputs: list[float] = []
        for nid in affected:
            node = self.nodes[nid]
            rec = self.baseline_kpis[nid][tick]
            if action_type == "reroute_backup_link":
                clean = rec.model_copy(update={"latency_ms": round(rec.latency_ms + 2.5, 2)})
            elif action_type == "rebalance_capacity":
                source = self.kpis[nid][tick] if active_fiber_lat else rec
                clean = self._compute_kpis(
                    node, tick, min(source.traffic_mbps, node.capacity_mbps * 0.72),
                    extra_latency_ms=active_fiber_lat, extra_loss_pct=active_fiber_loss,
                )
            elif action_type == "reset_radio_unit":
                clean = rec
            elif action_type == "throttle_non_critical":
                source = self.kpis[nid][tick] if active_fiber_lat else rec
                clean = self._compute_kpis(
                    node, tick, min(source.traffic_mbps, node.capacity_mbps * 0.78),
                    extra_latency_ms=active_fiber_lat, extra_loss_pct=active_fiber_loss,
                )
            else:
                clean = rec

            after_lats.append(clean.latency_ms)
            after_losses.append(clean.packet_loss_pct)
            after_throughputs.append(clean.throughput_mbps)

        self.rng.bit_generator.state = rng_state

        if commit:
            if action_type == "reroute_backup_link":
                broken = self.links[target_id]
                backups = [link for link in self.links.values() if link.target_id == broken.target_id and link.is_backup]
                if not backups:
                    raise ValueError(f"No backup link exists for {target_id}")
                broken.active = False
                backups[0].active = True
            self.committed_actions[target_id] = action_type
            for fault in self.active_faults:
                if fault.target_id == target_id:
                    self.mitigated_fault_ids.add(fault.fault_id)

        result = {
            "affected_nodes": affected,
            "before_avg_latency_ms": round(float(np.mean(before_lats)), 2),
            "after_avg_latency_ms": round(float(np.mean(after_lats)), 2),
            "before_avg_loss_pct": round(float(np.mean(before_losses)), 3),
            "after_avg_loss_pct": round(float(np.mean(after_losses)), 3),
            "before_avg_throughput_mbps": round(float(np.mean([self.kpis[nid][tick].throughput_mbps for nid in affected])), 2),
            "after_avg_throughput_mbps": round(float(np.mean(after_throughputs)), 2),
        }
        if assessment is not None:
            result["counterfactual_assessment"] = assessment.model_dump()
        return result

    def advance(self) -> dict[str, KPIRecord]:
        """Generate one new five-minute observation from current traffic and network state."""
        tick = self.current_tick + 1
        self.current_tick = tick
        self.total_ticks = max(self.total_ticks, tick + 1)
        tower_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.TOWER]
        agg_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.AGGREGATION]
        core_ids = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.CORE]
        traffic_by_node: dict[str, float] = {}
        records: dict[str, KPIRecord] = {}
        clean_records: dict[str, KPIRecord] = {}

        def faults_for(nid: str, rec: KPIRecord) -> KPIRecord:
            updated = rec
            for fault in self.active_faults:
                if fault.fault_id in self.mitigated_fault_ids or nid not in fault.affected_node_ids:
                    continue
                if fault.target_kind == "link" and not self.links[fault.target_id].active:
                    continue
                if tick < fault.start_tick or (fault.end_tick is not None and tick > fault.end_tick):
                    continue
                is_root = (fault.target_kind == "node" and nid == fault.target_id) or (
                    fault.target_kind == "link" and nid == self.links[fault.target_id].target_id
                )
                if not is_root and tick == fault.start_tick:
                    continue
                if fault.fault_type == FaultType.FIBER_DEGRADATION:
                    updated = self._compute_kpis(self.nodes[nid], tick, updated.traffic_mbps,
                                                 extra_latency_ms=45.0 + 75.0 * fault.severity,
                                                 extra_loss_pct=3.0 + 9.0 * fault.severity)
                elif fault.fault_type == FaultType.BACKHAUL_CONGESTION:
                    updated = self._compute_kpis(self.nodes[nid], tick,
                                                 self.nodes[nid].capacity_mbps * (0.90 + 0.15 * fault.severity),
                                                 extra_latency_ms=20.0 * fault.severity)
                elif fault.fault_type == FaultType.EQUIPMENT_FAULT:
                    updated = self._compute_kpis(self.nodes[nid], tick, updated.traffic_mbps,
                                                 extra_loss_pct=6.0 * fault.severity,
                                                 sinr_penalty_db=14.0 * fault.severity)
                elif fault.fault_type == FaultType.TRAFFIC_SURGE:
                    updated = self._compute_kpis(self.nodes[nid], tick,
                                                 updated.traffic_mbps * (1.6 + 0.6 * fault.severity))
            return updated

        for tid in tower_ids:
            node = self.nodes[tid]
            scale = self.tower_scale[tid]
            action = self.committed_actions.get(node.parent_id or "")
            factor = 0.72 if action == "rebalance_capacity" else 0.78 if action == "throttle_non_critical" else 1.0
            demand = node.capacity_mbps * self._diurnal_factor(tick, node.profile) * scale * float(self.rng.normal(1.0, 0.04)) * factor
            traffic_by_node[tid] = demand
            clean_records[tid] = self._compute_kpis(node, tick, demand)
            records[tid] = faults_for(tid, clean_records[tid])

        for aid in agg_ids:
            demand = sum(traffic_by_node[tid] for tid in tower_ids if self.nodes[tid].parent_id == aid)
            action = self.committed_actions.get(aid)
            if action == "rebalance_capacity":
                demand = min(demand, self.nodes[aid].capacity_mbps * 0.72)
            elif action == "throttle_non_critical":
                demand = min(demand, self.nodes[aid].capacity_mbps * 0.78)
            traffic_by_node[aid] = demand
            clean_records[aid] = self._compute_kpis(self.nodes[aid], tick, demand)
            records[aid] = faults_for(aid, clean_records[aid])

        self.link_utilization = {}
        for aid in agg_ids:
            parent = self.get_active_parent(aid)
            active_link = next((link for link in self.links.values() if link.target_id == aid and link.source_id == parent and link.active), None)
            if active_link:
                self.link_utilization[active_link.id] = round(traffic_by_node[aid] / max(1.0, active_link.capacity_mbps) * 100.0, 2)
                if self.link_utilization[active_link.id] > 100.0:
                    for nid in [aid] + [n for n in tower_ids if self.nodes[n].parent_id == aid]:
                        rec = records[nid]
                        records[nid] = self._compute_kpis(self.nodes[nid], tick, rec.traffic_mbps,
                                                          extra_latency_ms=30.0, extra_loss_pct=5.0)

        for cid in core_ids:
            demand = sum(traffic_by_node[aid] for aid in agg_ids if self.get_active_parent(aid) == cid)
            traffic_by_node[cid] = demand
            clean_records[cid] = self._compute_kpis(self.nodes[cid], tick, demand)
            records[cid] = faults_for(cid, clean_records[cid])

        for nid, record in records.items():
            self.kpis[nid].append(record)
            self.baseline_kpis[nid].append(clean_records[nid])
        return records
