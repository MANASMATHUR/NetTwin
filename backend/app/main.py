from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .agent import NetTwinAgent
from .analytics import ContextualAnalytics
from .models import FaultType
from .simulator import TelecomSimulator

app = FastAPI(title="NetTwin AI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

sim = TelecomSimulator(seed=42, days=7)
analytics = ContextualAnalytics(sim)
agent = NetTwinAgent(sim, analytics)


class InjectFaultRequest(BaseModel):
    fault_type: FaultType = FaultType.FIBER_DEGRADATION
    target_id: str = "LNK-CORE-01-AGG-01"
    severity: float = 0.85


class InvestigateRequest(BaseModel):
    commit_fix: bool = False


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "nettwin-ai"}


@app.get("/api/topology")
def get_topology() -> dict:
    anomalies = {a.node_id: a for a in analytics.detect_anomalies()}
    nodes_out = []
    for nid, n in sim.nodes.items():
        kpi = sim.kpis[nid][sim.current_tick]
        anom = anomalies.get(nid)
        nodes_out.append(
            {
                **n.model_dump(),
                "status": anom.severity if anom else "normal",
                "current_kpi": kpi.model_dump(),
            }
        )
    links_out = [l.model_dump() for l in sim.links.values()]
    return {
        "current_tick": sim.current_tick,
        "nodes": nodes_out,
        "links": links_out,
        "active_faults": [f.model_dump() for f in sim.active_faults],
    }


@app.get("/api/kpis/{node_id}")
def get_node_kpis(node_id: str, window: int = 48) -> dict:
    if node_id not in sim.kpis:
        raise HTTPException(status_code=404, detail=f"Node {node_id} not found")
    start = max(0, sim.current_tick - window + 1)
    records = sim.kpis[node_id][start : sim.current_tick + 1]
    baseline_lat = analytics.get_contextual_baseline(node_id, sim.current_tick, "latency_ms")
    baseline_loss = analytics.get_contextual_baseline(node_id, sim.current_tick, "packet_loss_pct")
    return {
        "node_id": node_id,
        "records": [r.model_dump() for r in records],
        "baselines": {"latency_ms": baseline_lat, "packet_loss_pct": baseline_loss},
    }


@app.get("/api/anomalies")
def get_anomalies() -> dict:
    anoms = analytics.detect_anomalies()
    return {"tick": sim.current_tick, "count": len(anoms), "anomalies": [a.model_dump() for a in anoms]}


@app.post("/api/faults/inject")
def inject_fault(req: InjectFaultRequest) -> dict:
    if req.target_id not in sim.nodes and req.target_id not in sim.links:
        raise HTTPException(status_code=404, detail=f"Target {req.target_id} not found")
    fault = sim.inject_fault(
        fault_type=req.fault_type,
        target_id=req.target_id,
        severity=req.severity,
    )
    return {"fault": fault.model_dump(), "anomaly_count": len(analytics.detect_anomalies())}


@app.post("/api/faults/reset")
def reset_faults() -> dict:
    sim.reset_faults()
    return {"status": "reset", "anomaly_count": len(analytics.detect_anomalies())}


@app.post("/api/agent/investigate")
def run_investigation(req: InvestigateRequest) -> dict:
    report = agent.investigate(commit_fix=req.commit_fix)
    return report.model_dump()
