from __future__ import annotations

import os
from threading import RLock
from functools import wraps
from typing import Any, Callable
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from .agent import NetTwinAgent
from .analytics import ContextualAnalytics
from .models import FaultType, InvestigationReport
from .simulator import TelecomSimulator

load_dotenv()

app = FastAPI(title="NetTwin AI API", version="1.0.0")

allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

sim = TelecomSimulator(seed=42, days=7)
analytics = ContextualAnalytics(sim)
agent = NetTwinAgent(sim, analytics)


class InjectFaultRequest(BaseModel):
    fault_type: FaultType = FaultType.FIBER_DEGRADATION
    target_id: str = "LNK-CORE-01-AGG-01"
    severity: float = Field(default=0.85, ge=0.1, le=1.0)


class InvestigateRequest(BaseModel):
    commit_fix: bool = False


class ApproveRequest(BaseModel):
    investigation_id: str
    action_id: str


pending_approvals: dict[str, InvestigationReport] = {}
state_lock = RLock()


def synchronized(handler: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(handler)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with state_lock:
            return handler(*args, **kwargs)
    return wrapper


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "nettwin-ai"}


@app.get("/api/topology")
@synchronized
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
@synchronized
def get_node_kpis(node_id: str, window: int = Query(default=48, ge=1, le=2016)) -> dict:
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
@synchronized
def get_anomalies() -> dict:
    anoms = analytics.detect_anomalies()
    return {"tick": sim.current_tick, "count": len(anoms), "anomalies": [a.model_dump() for a in anoms]}


@app.post("/api/faults/inject")
def inject_fault(req: InjectFaultRequest) -> dict:
    if req.target_id not in sim.nodes and req.target_id not in sim.links:
        raise HTTPException(status_code=404, detail=f"Target {req.target_id} not found")
    with state_lock:
        pending_approvals.clear()
        fault = sim.inject_fault(
            fault_type=req.fault_type,
            target_id=req.target_id,
            severity=req.severity,
        )
        return {"fault": fault.model_dump(), "anomaly_count": len(analytics.detect_anomalies())}


@app.post("/api/faults/reset")
def reset_faults() -> dict:
    with state_lock:
        sim.reset_faults()
        pending_approvals.clear()
        return {"status": "reset", "anomaly_count": len(analytics.detect_anomalies())}


@app.post("/api/agent/investigate")
def run_investigation(req: InvestigateRequest) -> dict:
    if req.commit_fix:
        raise HTTPException(status_code=400, detail="Approve the exact proposed action through /api/agent/approve")
    with state_lock:
        pending_approvals.clear()
        report = agent.investigate(commit_fix=False)
        if report.selected_action and report.verification and report.verification.verification_steps == 0:
            pending_approvals[report.investigation_id] = report
        return report.model_dump()


@app.post("/api/agent/approve")
def approve_investigation(req: ApproveRequest) -> dict:
    with state_lock:
        report = pending_approvals.get(req.investigation_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Investigation is not awaiting approval")
        if report.selected_action is None or report.selected_action.action_id != req.action_id:
            raise HTTPException(status_code=409, detail="Approval must match the proposed remediation action")
        try:
            completed = agent.approve_investigation(report)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        pending_approvals.pop(req.investigation_id, None)
        return completed.model_dump()


@app.get("/api/evaluation")
def get_evaluation() -> dict:
    from evaluate import run_evaluation
    return run_evaluation()
