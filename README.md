# NetTwin AI — Autonomous Telecom Network Digital Twin

**Zyrelyx Global AI Hackathon**  
*Contextual KPI Intelligence + Topology-Aware Root Cause Analysis + Counterfactual Remediation + Verified Recovery*

## Overview

Traditional telecom monitoring systems flag individual KPI deviations independently, generating alarm storms when an upstream link or aggregation router degrades. **NetTwin AI** models a 48-node hierarchical telecom network (2 Core Routers, 6 Aggregation Routers, 40 Cell Towers) with causal KPI relationships, learns per-node contextual baselines (hour-of-day + weekday/weekend), isolates upstream root causes using NetworkX topology traversal, and **tests corrective interventions in the digital twin before committing them**.

## Quick Start

### 1. Backend (FastAPI + Python)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (Next.js + MapLibre GL)
```powershell
cd frontend
npm run dev
```
Open `http://localhost:3000`.

### 3. Tests & Objective Evaluation
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe evaluate.py
```

## Synthetic Data Fidelity & Limitations

- **Schema Fidelity:** Standard RAN/backhaul KPIs (`traffic_mbps`, `throughput_mbps`, `prb_utilization`, `latency_ms`, `packet_loss_pct`, `sinr_db`, `cqi`).
- **Statistical Fidelity:** Seeded diurnal + weekday/weekend + regional profile curves (`urban_commercial`, `tech_campus`, `residential`, `industrial`) with Gaussian noise.
- **Physical Approximation:** Simplified queuing delay, tail-drop packet loss, and 1-tick upstream-to-downstream fault propagation. Does **not** model full 3GPP RF ray-tracing or packet-level `ns-3`/`Simu5G` dynamics.
