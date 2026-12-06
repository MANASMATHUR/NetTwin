from __future__ import annotations

import base64
import json
import os
import time
import zlib
from collections import defaultdict, deque
from threading import RLock
from functools import wraps
from typing import Any, Callable
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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
    force_deterministic: bool = False


class ApproveRequest(BaseModel):
    investigation_id: str
    action_id: str


pending_approvals: dict[str, InvestigationReport] = {}
state_lock = RLock()

_RATE_LOCK = RLock()
_IP_MUTATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_IP_INVESTIGATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_GLOBAL_INVESTIGATE_BUCKET: deque[float] = deque()

_MAX_POST_BYTES = 16_384
_MUTATE_PER_MIN = int(os.getenv("RATE_LIMIT_MUTATE_PER_MIN", "30"))
_INVESTIGATE_PER_MIN = int(os.getenv("RATE_LIMIT_INVESTIGATE_PER_MIN", "6"))
_GLOBAL_INVESTIGATE_PER_HOUR = int(os.getenv("MAX_INVESTIGATIONS_PER_HOUR", "120"))


def _prune_and_check(bucket: deque[float], now: float, window_s: float, limit: int) -> bool:
    while bucket and now - bucket[0] > window_s:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


@app.middleware("http")
async def demo_rate_limit_and_size_guard(request: Request, call_next: Callable[..., Any]) -> Any:
    if request.method == "POST":
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > _MAX_POST_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Payload too large"})

        client_ip = (
            request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else "unknown")
        )
        now = time.monotonic()
        path = request.url.path
        with _RATE_LOCK:
            if not _prune_and_check(_IP_MUTATE_BUCKETS[client_ip], now, 60.0, _MUTATE_PER_MIN):
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": "60"},
                    content={"detail": "Rate limit exceeded for mutating requests. Retry in 60s."},
                )
            if path == "/api/agent/investigate":
                if not _prune_and_check(_IP_INVESTIGATE_BUCKETS[client_ip], now, 60.0, _INVESTIGATE_PER_MIN):
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": "60"},
                        content={"detail": "Investigation rate limit exceeded. Retry in 60s."},
                    )
                if not _prune_and_check(_GLOBAL_INVESTIGATE_BUCKET, now, 3600.0, _GLOBAL_INVESTIGATE_PER_HOUR):
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": "300"},
                        content={"detail": "Hourly demo investigation quota reached."},
                    )
    return await call_next(request)

_SESSION_COOKIE = "nettwin_session"


def _encode_session_state() -> str | None:
    payload: dict[str, Any] = {
        "faults": [
            {
                "fault_type": f.fault_type.value,
                "target_id": f.target_id,
                "severity": f.severity,
                "start_tick": f.start_tick,
                "duration_ticks": (f.end_tick - f.start_tick) if f.end_tick is not None else 12,
            }
            for f in sim.active_faults
        ],
        "actions": [
            {"target_id": tid, "action_type": atype}
            for tid, atype in sim.committed_actions.items()
        ],
    }
    if pending_approvals:
        rep = next(iter(pending_approvals.values())).model_copy(deep=True)
        # Approval only needs the proposal, capacity assessment, and incident
        # threshold. The browser already retains the full report for display;
        # provider history and traces can otherwise push the cookie over limits.
        rep.tool_calls = []
        rep.preserved_messages = []
        rep.errors = []
        rep.rate_limit_info = None
        rep.token_usage = {}
        rep.candidate_actions = []
        payload["pending"] = rep.model_dump()
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    encoded = base64.urlsafe_b64encode(zlib.compress(raw, level=9)).decode("ascii")
    return encoded if len(encoded) <= 3800 else None


def _restore_session_state(cookie_val: str) -> None:
    try:
        raw = zlib.decompress(base64.urlsafe_b64decode(cookie_val.encode("ascii")))
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return
    sim.current_tick = (sim.days * 288) - 1
    sim.total_ticks = sim.days * 288
    sim.reset_faults()
    pending_approvals.clear()
    for f in data.get("faults", []):
        sim.inject_fault(
            fault_type=FaultType(f["fault_type"]),
            target_id=f["target_id"],
            severity=float(f["severity"]),
            start_tick=f.get("start_tick"),
            duration_ticks=int(f.get("duration_ticks", 12)),
        )
    for act in data.get("actions", []):
        sim.apply_remediation(act["action_type"], act["target_id"], commit=True)
        for _ in range(5):
            sim.advance()
    if data.get("pending"):
        rep = InvestigationReport.model_validate(data["pending"])
        pending_approvals[rep.investigation_id] = rep


@app.middleware("http")
async def vercel_session_sync(request: Request, call_next: Callable[..., Any]) -> Any:
    if not os.getenv("VERCEL"):
        return await call_next(request)
    cookie_val = request.cookies.get(_SESSION_COOKIE)
    with state_lock:
        if cookie_val:
            _restore_session_state(cookie_val)
        else:
            sim.current_tick = (sim.days * 288) - 1
            sim.total_ticks = sim.days * 288
            sim.reset_faults()
            pending_approvals.clear()
    response = await call_next(request)
    if request.method == "POST":
        with state_lock:
            encoded = _encode_session_state()
        if encoded:
            response.set_cookie(
                key=_SESSION_COOKIE,
                value=encoded,
                httponly=True,
                samesite="lax",
                path="/api",
            )
    return response


@app.middleware("http")
async def disable_api_response_caching(request: Request, call_next: Callable[..., Any]) -> Any:
    """Simulator API responses are session state, never reusable cache entries."""
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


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
    faults_by_target = {fault.target_id: fault.model_dump() for fault in sim.active_faults}
    links_out = []
    for link in sim.links.values():
        utilization = sim.link_utilization.get(link.id)
        if utilization is None and link.active:
            target_kpi = sim.kpis[link.target_id][sim.current_tick]
            utilization = round(
                (target_kpi.traffic_mbps / max(1.0, link.capacity_mbps)) * 100.0,
                2,
            )
        active_fault = faults_by_target.get(link.id)
        links_out.append({
            **link.model_dump(),
            "link_type": "backup" if link.is_backup else "primary",
            "utilization_pct": utilization,
            "status": "faulted" if active_fault else "active" if link.active else "inactive",
            "active_fault": active_fault,
        })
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
        sim.current_tick = (sim.days * 288) - 1
        sim.total_ticks = sim.days * 288
        sim.reset_faults()
        pending_approvals.clear()
        return {"status": "reset", "anomaly_count": len(analytics.detect_anomalies())}


@app.post("/api/agent/investigate")
def run_investigation(req: InvestigateRequest) -> dict:
    if req.commit_fix:
        raise HTTPException(status_code=400, detail="Approve the exact proposed action through /api/agent/approve")
    with state_lock:
        pending_approvals.clear()
        report = agent.investigate(commit_fix=False, force_deterministic=req.force_deterministic)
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
