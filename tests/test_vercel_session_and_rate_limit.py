from fastapi.testclient import TestClient

from nettwin import main
from nettwin.agent import NetTwinAgent
from nettwin.analytics import ContextualAnalytics
from nettwin.simulator import TelecomSimulator


def _reset_app_state(monkeypatch) -> None:
    sim = TelecomSimulator(seed=42, days=3)
    analytics = ContextualAnalytics(sim)
    monkeypatch.setattr(main, "sim", sim)
    monkeypatch.setattr(main, "analytics", analytics)
    monkeypatch.setattr(main, "agent", NetTwinAgent(sim, analytics))
    main.pending_approvals.clear()
    with main._RATE_LOCK:
        main._IP_MUTATE_BUCKETS.clear()
        main._IP_INVESTIGATE_BUCKETS.clear()
        main._GLOBAL_INVESTIGATE_BUCKET.clear()


def test_vercel_session_replay_is_deterministic_and_idempotent(monkeypatch):
    _reset_app_state(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("VERCEL", "1")
    client = TestClient(main.app)

    inj = client.post("/api/faults/inject", json={"fault_type": "fiber_degradation", "target_id": "LNK-CORE-01-AGG-01", "severity": 0.85})
    assert inj.status_code == 200
    assert inj.json()["anomaly_count"] == 8

    original_investigate = main.agent.investigate

    def investigate_with_large_provider_history(*args, **kwargs):
        report = original_investigate(*args, **kwargs)
        report.preserved_messages = [{"role": "assistant", "content": "x" * 6000}]
        return report

    monkeypatch.setattr(main.agent, "investigate", investigate_with_large_provider_history)
    inv = client.post("/api/agent/investigate", json={"commit_fix": False})
    assert inv.status_code == 200
    assert "nettwin_session=" in inv.headers.get("set-cookie", "")
    report = inv.json()
    assert report["selected_action"] is not None

    app_res = client.post("/api/agent/approve", json={
        "investigation_id": report["investigation_id"],
        "action_id": report["selected_action"]["action_id"],
    })
    assert app_res.status_code == 200
    assert app_res.json()["disposition"] == "RESOLVED"

    # Repeated GET /api/topology calls must not advance ticks further or re-introduce anomalies
    topo1 = client.get("/api/topology").json()
    topo2 = client.get("/api/topology").json()
    assert topo1["current_tick"] == topo2["current_tick"]
    assert sum(1 for n in topo1["nodes"] if n["status"] != "normal") == 0
    assert sum(1 for n in topo2["nodes"] if n["status"] != "normal") == 0

    # Duplicate approval must remain rejected
    dup = client.post("/api/agent/approve", json={
        "investigation_id": report["investigation_id"],
        "action_id": report["selected_action"]["action_id"],
    })
    assert dup.status_code == 404


def test_topology_link_metadata_is_backend_derived(monkeypatch):
    _reset_app_state(monkeypatch)
    client = TestClient(main.app)

    link_id = "LNK-CORE-01-AGG-01"
    normal_response = client.get("/api/topology")
    assert "no-store" in normal_response.headers.get("cache-control", "")
    normal = normal_response.json()
    link = next(item for item in normal["links"] if item["id"] == link_id)
    assert link["link_type"] == "primary"
    assert link["capacity_mbps"] == 5000.0
    assert link["status"] == "active"
    assert link["active_fault"] is None
    assert isinstance(link["utilization_pct"], float)

    injected = client.post("/api/faults/inject", json={
        "fault_type": "fiber_degradation",
        "target_id": link_id,
        "severity": 0.85,
    })
    assert injected.status_code == 200
    assert injected.json()["anomaly_count"] > 0

    faulted_response = client.get("/api/topology")
    assert "no-store" in faulted_response.headers.get("cache-control", "")
    faulted = faulted_response.json()
    link = next(item for item in faulted["links"] if item["id"] == link_id)
    assert link["status"] == "faulted"
    assert link["active_fault"]["target_id"] == link_id


def test_rate_limits_and_payload_guard(monkeypatch):
    _reset_app_state(monkeypatch)
    monkeypatch.delenv("VERCEL", raising=False)
    client = TestClient(main.app)

    # 16 KB POST body limit
    oversized = "x" * 17_000
    res_413 = client.post("/api/faults/inject", content=oversized, headers={"Content-Type": "application/json"})
    assert res_413.status_code == 413

    # 6/min investigation limit
    for _ in range(6):
        r = client.post("/api/agent/investigate", json={"commit_fix": False})
        assert r.status_code == 200
    r_429_inv = client.post("/api/agent/investigate", json={"commit_fix": False})
    assert r_429_inv.status_code == 429
    assert r_429_inv.headers.get("retry-after") == "60"

    # 30/min mutating limit (already used 7 above, 23 more allowed)
    for _ in range(23):
        r = client.post("/api/faults/reset")
        assert r.status_code == 200
    r_429_mut = client.post("/api/faults/inject", json={"fault_type": "fiber_degradation", "target_id": "LNK-CORE-01-AGG-01", "severity": 0.85})
    assert r_429_mut.status_code == 429
    assert len(main.sim.active_faults) == 0  # Rejected request did not mutate simulator

    # 120/hr global quota
    with main._RATE_LOCK:
        main._IP_MUTATE_BUCKETS.clear()
        main._IP_INVESTIGATE_BUCKETS.clear()
        main._GLOBAL_INVESTIGATE_BUCKET.clear()
        main._GLOBAL_INVESTIGATE_BUCKET.extend([0.0] * main._GLOBAL_INVESTIGATE_PER_HOUR)
    # Use a fresh monotonic timestamp by extending with current monotonic time
    import time
    now = time.monotonic()
    with main._RATE_LOCK:
        main._GLOBAL_INVESTIGATE_BUCKET.clear()
        main._GLOBAL_INVESTIGATE_BUCKET.extend([now] * main._GLOBAL_INVESTIGATE_PER_HOUR)
    r_global = client.post("/api/agent/investigate", json={"commit_fix": False})
    assert r_global.status_code == 429
    assert r_global.headers.get("retry-after") == "300"
