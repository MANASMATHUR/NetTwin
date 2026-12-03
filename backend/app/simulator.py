from __future__ import annotations

import math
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
        self.current_tick: int = self.total_ticks - 1

        self._build_topology()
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

        for tick in range(self.total_ticks):
            tick_traffic: dict[str, float] = {}
            for tid in tower_ids:
                node = self.nodes[tid]
                df = self._diurnal_factor(tick, node.profile)
                noise = float(self.rng.normal(1.0, 0.04))
                traffic = node.capacity_mbps * df * tower_scale[tid] * noise
                tick_traffic[tid] = traffic
                self.kpis[tid].append(self._compute_kpis(node, tick, traffic))

            for aid in agg_ids:
                children = [tid for tid in tower_ids if self.nodes[tid].parent_id == aid]
                agg_traffic = sum(tick_traffic[c] for c in children)
                tick_traffic[aid] = agg_traffic
                self.kpis[aid].append(self._compute_kpis(self.nodes[aid], tick, agg_traffic))

            for cid in core_ids:
                children = [aid for aid in agg_ids if self.nodes[aid].parent_id == cid]
                core_traffic = sum(tick_traffic[c] for c in children)
                tick_traffic[cid] = core_traffic
                self.kpis[cid].append(self._compute_kpis(self.nodes[cid], tick, core_traffic))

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
        end_tick = min(self.total_ticks - 1, start_tick + duration_ticks)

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
        for t in range(fault.start_tick, (fault.end_tick or self.current_tick) + 1):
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
        for link in self.links.values():
            link.active = not link.is_backup
        self._generate_baseline_telemetry()

    def apply_remediation(self, action_type: str, target_id: str, commit: bool = False) -> dict[str, Any]:
        """
        Counterfactual remediation: evaluates before/after KPIs on affected nodes.
        If commit=True, mutates simulator state; if commit=False, simulates without mutating.
        """
        tick = self.current_tick
        affected = self.get_downstream_nodes(target_id, "link" if target_id in self.links else "node")
        if not affected:
            affected = [nid for nid, n in self.nodes.items() if n.node_type == NodeType.TOWER][:5]

        before_lats = [self.kpis[nid][tick].latency_ms for nid in affected]
        before_losses = [self.kpis[nid][tick].packet_loss_pct for nid in affected]

        # Check if there is an active fiber_degradation fault on target_id
        active_fiber_lat = 0.0
        active_fiber_loss = 0.0
        for f in self.active_faults:
            if f.fault_type == FaultType.FIBER_DEGRADATION and f.target_id == target_id:
                active_fiber_lat = 45.0 + 75.0 * f.severity
                active_fiber_loss = 3.0 + 9.0 * f.severity

        # Simulate effect of remediation
        after_lats: list[float] = []
        after_losses: list[float] = []
        for nid in affected:
            node = self.nodes[nid]
            rec = self.kpis[nid][tick]
            if action_type == "reroute_backup_link":
                # Switching to backup link removes fiber degradation, adds ~2.5ms backup hop
                clean = self._compute_kpis(node, tick, rec.traffic_mbps * 0.95, extra_latency_ms=2.5)
            elif action_type == "rebalance_capacity":
                clean = self._compute_kpis(
                    node, tick, min(rec.traffic_mbps, node.capacity_mbps * 0.72),
                    extra_latency_ms=active_fiber_lat, extra_loss_pct=active_fiber_loss,
                )
            elif action_type == "reset_radio_unit":
                clean = self._compute_kpis(node, tick, rec.traffic_mbps, sinr_penalty_db=0.0)
            elif action_type == "throttle_non_critical":
                clean = self._compute_kpis(
                    node, tick, min(rec.traffic_mbps, node.capacity_mbps * 0.78),
                    extra_latency_ms=active_fiber_lat, extra_loss_pct=active_fiber_loss,
                )
            else:
                clean = rec

            after_lats.append(clean.latency_ms)
            after_losses.append(clean.packet_loss_pct)
            if commit:
                self.kpis[nid][tick] = clean

        if commit and action_type == "reroute_backup_link" and target_id in self.links:
            broken = self.links[target_id]
            broken.active = False
            for link in self.links.values():
                if link.target_id == broken.target_id and link.is_backup:
                    link.active = True

        return {
            "affected_nodes": affected,
            "before_avg_latency_ms": round(float(np.mean(before_lats)), 2),
            "after_avg_latency_ms": round(float(np.mean(after_lats)), 2),
            "before_avg_loss_pct": round(float(np.mean(before_losses)), 3),
            "after_avg_loss_pct": round(float(np.mean(after_losses)), 3),
        }
