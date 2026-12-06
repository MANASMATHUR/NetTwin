# NetTwin AI

**An AI agent that investigates network incidents, tests remediation in a digital twin, and independently verifies recovery.**

Built for the **Zyrelyx Global AI Hackathon** (*Architect, deploy, and scale next-generation AI agents and autonomous SaaS*).

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![MapLibre GL](https://img.shields.io/badge/MapLibre_GL-GIS-396CB2)
![Groq](https://img.shields.io/badge/Groq-openai%2Fgpt--oss--20b-F55036)

Traditional telecom monitoring systems flag individual KPI deviations independently. When an upstream fiber link or aggregation router degrades, dozens of downstream cell towers emit correlated alarms—creating an alarm storm that obscures the root cause and risks unverified remediation. **NetTwin AI** models a 48-node hierarchical telecom network in a deterministic causal simulator, detects contextual KPI anomalies, isolates upstream root causes via topology traversal, and uses a **Groq-powered function-calling agent** to test candidate fixes counterfactually in the digital twin before human approval and independent recovery verification.

---

## Table of Contents

1. [Problem & Motivation](#problem--motivation)
2. [Solution Overview](#solution-overview)
3. [System Architecture (Diagram 1)](#1-system-architecture)
4. [48-Node Telecom Topology (Diagram 2)](#2-48-node-hierarchical-telecom-topology)
5. [Causal KPI & Fault Propagation Model (Diagram 3)](#3-causal-kpi--fault-propagation-model)
6. [Contextual Baseline & Anomaly Detection (Diagram 4)](#4-contextual-baseline--anomaly-detection)
7. [Topology-Aware Root-Cause Analysis (Diagram 5)](#5-topology-aware-root-cause-analysis)
8. [End-to-End Investigation Sequence (Diagram 6)](#6-end-to-end-investigation-sequence)
9. [Agent State Machine & Disposition Separation (Diagram 7)](#7-agent-state-machine--disposition-separation)
10. [Counterfactual Remediation & Human Approval (Diagram 8)](#8-counterfactual-remediation--human-approval-boundary)
11. [Groq 429 Rate-Limit & Token-Budget Recovery (Diagram 9)](#9-groq-429-rate-limit--token-budget-recovery)
12. [Regression Evaluation Pipeline (Diagram 10)](#10-regression-evaluation-pipeline)
13. [Live Demonstration (Single Synthetic Scenario)](#live-demonstration-single-synthetic-scenario)
14. [Evaluation Results](#evaluation-results)
15. [Technology Stack & Repository Structure](#technology-stack--repository-structure)
16. [Installation & Local Setup](#installation--local-setup)
17. [Limitations & Third-Party Attribution](#limitations--third-party-attribution)

---

## Problem & Motivation

- **Alert Volume & Alarm Storms:** A single upstream backhaul fault triggers simultaneous latency and packet-loss alerts across all dependent cell towers.
- **Lack of Behavioural Context:** Static global thresholds confuse normal diurnal traffic peaks (e.g., 2:00 PM commercial districts vs. 8:00 PM residential areas) with incidents.
- **Root-Cause Ambiguity:** Monitoring dashboards display symptoms rather than tracing shared upstream dependencies.
- **Unverified Remediation:** Applying routing or capacity changes without testing their impact risks secondary congestion or service degradation.

---

## Solution Overview

NetTwin AI separates **LLM reasoning** from **deterministic execution and verification**:

1. **Deterministic Causal Simulation:** Generates a 48-node hierarchical telecom network with coupled KPIs and 1-tick upstream-to-downstream fault propagation.
2. **Contextual KPI Profiling:** Computes per-node, per-hour-of-day, weekday/weekend rolling baselines and Z-scores.
3. **Topology-Aware RCA:** Walks active parent/link relationships and correlates downstream anomaly counts to propose an upstream cause.
4. **Groq Function-Calling Agent:** Dynamically selects from 7 Pydantic-validated backend tools to gather evidence, form a hypothesis, and test fixes.
5. **Counterfactual Simulation:** Evaluates candidate remediations (`commit=False`) without mutating live simulator state.
6. **Human Approval Gate:** Requires explicit operator approval (`commit_fix=True`) before applying the intervention.
7. **Independent Verification:** Deterministically verifies post-remediation KPIs and refuses to mark an incident `RESOLVED` unless recovery criteria are met.

---

## 1. System Architecture

```mermaid
flowchart LR
    UI["Next.js + MapLibre GL\n(NOC Interface)"] -->|REST API| API["FastAPI Backend\n(app/main.py)"]

    subgraph LLM["LLM Decision Layer"]
        Agent["NetTwinAgent\n(app/agent.py)"] <-->|OpenAI-Compatible\nChat Completions| Groq["Groq API\n(openai/gpt-oss-20b)"]
    end

    subgraph DET["Deterministic Execution & Verification Layer"]
        Tools["7 Registered Tools\n(Pydantic Validated)"]
        Analytics["Contextual Analytics & RCA\n(app/analytics.py / NetworkX)"]
        Sim["Causal Network Simulator\n(app/simulator.py)"]
        Verify["Independent Recovery\nVerification"]
        Eval["Evaluation Engine\n(evaluate.py)"]
    end

    API --> Agent
    Agent --> Tools
    Tools --> Analytics
    Tools --> Sim
    Analytics --> Sim
    Agent --> Verify
    Verify --> Sim
    API --> Eval
    Eval --> Agent
```

| Component | Responsibility |
| :--- | :--- |
| **Frontend (`frontend/`)** | Renders the GIS map, contextual baseline vs. observed latency chart, fault injection controls, and live agent tool-call trace. |
| **FastAPI (`backend/app/main.py`)** | Exposes `/api/topology`, `/api/kpis/{node_id}`, `/api/anomalies`, `/api/faults/inject`, `/api/faults/reset`, `/api/agent/investigate`, and `/api/evaluation`. |
| **Agent (`backend/app/agent.py`)** | Manages the Groq function-calling loop, tool schema validation, token budget (`max_total_tokens_per_investigation=7200`), 429 rate-limit pause/resume, and deterministic fallback. |
| **Analytics (`backend/app/analytics.py`)** | Computes contextual baselines, Z-score anomalies, and rule-based upstream correlation. |
| **Simulator (`backend/app/simulator.py`)** | Models the 48-node topology, coupled KPIs, fault propagation, and counterfactual remediation. |

---

## 2. 48-Node Hierarchical Telecom Topology

The simulator constructs a 3-tier hierarchy across 4 geographic regions (`Downtown`, `TechPark`, `ResidentialNorth`, `HarborEast`) with primary and redundant backup Core uplinks.

```mermaid
flowchart TD
    C1["CORE-01\nCore Router West\n(20 Gbps)"]
    C2["CORE-02\nCore Router East\n(20 Gbps)"]

    A1["AGG-01\nDowntown North"]
    A2["AGG-02\nDowntown South"]
    A3["AGG-03\nTechPark Central"]
    A4["AGG-04\nTechPark South"]
    A5["AGG-05\nResidential North"]
    A6["AGG-06\nHarbor East"]

    C1 -->|Primary| A1
    C1 -->|Primary| A2
    C1 -->|Primary| A5
    C2 -.->|Backup| A1
    C2 -.->|Backup| A2
    C2 -.->|Backup| A5

    C2 -->|Primary| A3
    C2 -->|Primary| A4
    C2 -->|Primary| A6
    C1 -.->|Backup| A3
    C1 -.->|Backup| A4
    C1 -.->|Backup| A6

    A1 --> T1["TOWER-01..07\n(7 gNodeBs)"]
    A2 --> T2["TOWER-08..14\n(7 gNodeBs)"]
    A3 --> T3["TOWER-15..21\n(7 gNodeBs)"]
    A4 --> T4["TOWER-22..27\n(6 gNodeBs)"]
    A5 --> T5["TOWER-28..34\n(7 gNodeBs)"]
    A6 --> T6["TOWER-35..40\n(6 gNodeBs)"]
```

---

## 3. Causal KPI & Fault Propagation Model

KPIs are **not** independent random numbers. Traffic drives PRB utilization, which drives non-linear queuing delay and tail-drop packet loss, while SINR/CQI and packet loss jointly determine effective throughput.

```mermaid
flowchart LR
    D["Diurnal + Weekday/Weekend\n+ Regional Profile"] --> TR["traffic_mbps"]
    TR --> UT["prb_utilization\n(traffic / capacity)"]
    UT -->|"> 70% Queuing"| LAT["latency_ms"]
    UT -->|"> 85% Tail-Drop"| LOSS["packet_loss_pct"]
    UT --> SINR["sinr_db"]
    SINR --> CQI["cqi (1..15)"]
    TR --> TP["throughput_mbps"]
    LOSS --> TP
    CQI --> TP

    F1["fiber_degradation\n(on Link)"] -->|"+Latency & +Loss\n(1-tick downstream lag)"| LAT
    F1 --> LOSS
    F2["equipment_fault\n(on Tower)"] -->|"-SINR (isolated)"| SINR
```

---

## 4. Contextual Baseline & Anomaly Detection

Each node's KPI is evaluated against its own `(node_id, hour_of_day, is_weekend)` historical distribution rather than a static global threshold.

```mermaid
flowchart TD
    R["Current KPI Record\n(node_id, tick, metric)"] --> B["Lookup Historical Window\n(same hour_of_day & is_weekend)"]
    B --> M["Compute Contextual\nmean & floored std"]
    M --> Z["Compute Z-Score\n(inverted for SINR)"]
    Z -->|"|z| < 2.8"| N["Normal"]
    Z -->|"|z| >= 2.8"| A["AnomalyRecord\n(severity + pattern)"]
    A --> P1["prb_utilization -> congestion"]
    A --> P2["packet_loss_pct (z >= 6) -> outage_risk"]
    A --> P3["latency_ms -> gradual_degradation"]
    A --> P4["other -> spike"]
```

---

## 5. Topology-Aware Root-Cause Analysis

```mermaid
flowchart TD
    A["Active Anomalies\n(sorted by Z-score)"] --> C{"Single Tower\nAnomaly?"}
    C -->|Yes| S1["equipment_fault\n(isolated node, no sibling anomalies)"]
    C -->|No| U["Walk active parent/link relationships\nCount shared AGG parents"]
    U --> K{"AGG PRB Util\n>= 88%?"}
    K -->|Yes| S2["Root Cause: AGG Node\n(backhaul_congestion)"]
    K -->|No| S3["Root Cause: Active Uplink\n(fiber_degradation)"]
```

---

## 6. End-to-End Investigation Sequence

```mermaid
sequenceDiagram
    participant Op as Operator (UI)
    participant API as FastAPI Backend
    participant Agent as NetTwinAgent
    participant Groq as Groq API
    participant Tools as Registered Tools
    participant Sim as Causal Simulator

    Op->>API: POST /api/agent/investigate (commit_fix=false)
    API->>Agent: investigate(commit_fix=false)
    loop Up to max_iterations (6)
        Agent->>Groq: Chat Completions + 7 Tool Schemas
        Groq-->>Agent: tool_calls (e.g. get_active_anomalies)
        Agent->>Tools: Validate Schema & Execute
        Tools->>Sim: Read Telemetry / Topology / Simulate Fix
        Sim-->>Tools: Deterministic Output
        Tools-->>Agent: Compact Tool Result
    end
    Agent-->>API: InvestigationReport (Counterfactual)
    API-->>Op: Show Root Cause + Before/After KPIs
    Op->>API: POST /api/agent/approve (investigation_id, action_id)
    API->>Sim: Commit Exact Approved Action & Advance 5 Ticks
    Sim-->>Op: Sustained Verification Result
```

---

## 7. Agent State Machine & Disposition Separation

Provider execution status (`ExecutionStatus`) is strictly separated from telecom incident disposition (`IncidentDisposition`) so a Groq rate limit never masquerades as a telecom escalation.

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> PAUSED_RATE_LIMITED : HTTP 429 (RPM/TPM) or Token Budget
    RUNNING --> PROVIDER_ERROR : Daily Quota (RPD/TPD) or Timeout
    PAUSED_RATE_LIMITED --> RUNNING : Resume with preserved_messages
    RUNNING --> COMPLETED : Model finished or verify_recovery called

    state COMPLETED {
        [*] --> UNRESOLVED
        UNRESOLVED --> RESOLVED : Independent verification passed
        UNRESOLVED --> ESCALATED : Verification failed or no hypothesis
    }
```

---

## 8. Counterfactual Remediation & Human Approval Boundary

```mermaid
flowchart TD
    H["Root-Cause Hypothesis"] --> S["simulate_remediation(commit=False)\n(Non-mutating Counterfactual)"]
    S --> C["Compare Predicted\nLatency & Loss Reduction"]
    C --> G{"Operator approves exact action ID?"}
    G -->|No| P["Return Prediction Only\n(Live State Unchanged)"]
    G -->|Yes| A["apply_remediation(commit=True)\n(e.g. Switch to Backup Core Link)"]
    A --> V["Advance 5 ticks; sample fresh KPIs"]
    V -->|"All five pass recovery, throughput, anomaly, and path criteria"| R["RESOLVED"]
    V -->|Insufficient Improvement| E["ESCALATED"]
```

---

## 9. Groq 429 Rate-Limit & Token-Budget Recovery

```mermaid
flowchart TD
    R["Before Groq Request"] --> B{"total_tokens >=\n7,200?"}
    B -->|Yes| P1["Pause: PAUSED_RATE_LIMITED\n(Preserve Messages & Tool Calls)"]
    B -->|No| C["Compact Older Tool Outputs\n& Send Request"]
    C --> H{"HTTP 429?"}
    H -->|No| OK["Parse Tool Calls & Usage"]
    H -->|Yes| D{"Daily Quota\n(RPD / TPD)?"}
    D -->|Yes| ERR["PROVIDER_ERROR\n(Do Not Retry)"]
    D -->|No| W["Read retry-after Header\nBounded Backoff + Jitter"]
    W -->|"Within Budget & <=2 Retries"| C
    W -->|Budget Exceeded| P1
```

---

## 10. Regression Evaluation Pipeline

```mermaid
flowchart LR
    S["12 Fixed Regression Scenarios\n(Seeds 101..112)"] --> I["Inject Fault\n(Ground Truth Hidden)"]
    I --> A["Run NetTwinAgent\n(commit_fix=True)"]
    A --> M["Compare Prediction vs.\nGround-Truth FaultEvent"]
    M --> O["Metrics Output\n(evaluate.py & GET /api/evaluation)"]
    O --> M1["Top-1 RCA Accuracy: 100.0%"]
    O --> M2["Mean active anomalies per scenario: 5.58"]
    O --> M3["Sustained intervention success: 100.0% (regression check)"]
    O --> M4["Latency recovery among verified cases: 61.0%"]
```

---

## Live Demonstration

The UI supports a synthetic fault injection, investigation evidence and tool trace, counterfactual estimate, explicit action approval, and a five-observation recovery result. Do not present a run as resolved unless the API returns `RESOLVED` after all verification criteria pass. The following is one production demonstration, separate from the regression benchmark:

- **Deployment commit:** `63e57d3200dbb59dc725fc7b3bb677f9ff08a8fb`
- **Agent mode/model:** `GROQ_LLM` / `openai/gpt-oss-20b`
- **Scenario and RCA:** Fiber degradation on `LNK-CORE-01-AGG-01`; 8 anomalous nodes; root cause matched the injected link using correlated downstream evidence.
- **Capacity assessment:** The 5,000 Mbps backup link received 965.54 Mbps projected load (19.31% utilization), leaving 4,034.46 Mbps. The assessment was `FEASIBLE` with no secondary impacts.
- **Approval and recovery:** The exact proposed action `ACT-LLM` was approved. Five fresh observations passed, resulting in `RESOLVED`; average latency recovery was 91.9% and maximum observed backup utilization was 26.1%.

| Tick | Latency | Packet loss | Anomalies | Throughput recovery | Backup utilization |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 2016 | 9.50 ms | 0.064% | 0 | 100% | 25.58% |
| 2017 | 9.84 ms | 0.057% | 0 | 100% | 25.07% |
| 2018 | 9.34 ms | 0.072% | 0 | 100% | 26.10% |
| 2019 | 9.68 ms | 0.064% | 0 | 100% | 26.07% |
| 2020 | 9.12 ms | 0.076% | 0 | 100% | 25.45% |

---

## Evaluation Results

NetTwin was evaluated on a regression benchmark of synthetic telecom fault scenarios. The benchmark achieved 100% Top-1 root-cause accuracy and 100% sustained intervention success across the evaluated scenarios. These results are specific to the tested scenarios and are not an independent holdout evaluation or evidence of real-world telecom accuracy.

`backend/evaluate.py` evaluates 12 fixed synthetic single-fault scenarios (seeds `101–112`) spanning `fiber_degradation`, `backhaul_congestion`, and `equipment_fault`. Ground-truth fault labels are kept separate from the agent's inputs.

| Metric | Measured Result |
| :--- | :--- |
| **Scenarios Evaluated** | `12` |
| **Top-1 RCA Accuracy** | `100.0%` |
| **Sustained Intervention Success Rate** | `100.0%` (12/12; regression check only) |
| **Mean Active Anomalies per Scenario** | `5.58` |
| **Latency Recovery Among Verified Cases** | `61.0%` (12 cases) |

This fixed scenario set was inspected during recovery-rule debugging. The suite does not measure raw-alert compression or establish real-world reliability; simultaneous faults, ambiguous cases, missing telemetry, and broad noise variation remain untested.

Reproduce locally (outputs JSON to stdout; also served at `GET /api/evaluation`):

```powershell
cd backend
.\.venv\Scripts\python.exe evaluate.py
```

---

## Technology Stack & Repository Structure

- **Frontend:** Next.js 16, React, TypeScript, Tailwind CSS, MapLibre GL JS, OpenFreeMap (`positron` vector tiles), Lucide React
- **Backend:** Python 3.14, FastAPI, Uvicorn, Pydantic, NetworkX, NumPy, Pandas, SciPy, HTTPX, python-dotenv
- **LLM Provider:** Groq OpenAI-compatible Chat Completions API (`https://api.groq.com/openai/v1/chat/completions`, default `openai/gpt-oss-20b`)
- **State:** In-memory `TelecomSimulator` + `ContextualAnalytics` (no external database required)

```text
AI Agent Hackathon/
├── .env.example                 # Environment variable template (GROQ_API_KEY, GROQ_MODEL)
├── ARCHITECTURE.md              # System pipeline overview
├── EVALUATION.md                # Synthetic regression benchmark and separate live run
├── THIRD_PARTY_NOTICES.md       # Attribution for third-party libraries and APIs
├── render.yaml                  # Render deployment spec for FastAPI backend
├── backend/
│   ├── requirements.txt         # Python dependencies
│   ├── evaluate.py              # 12-scenario objective evaluation script
│   ├── app/
│   │   ├── main.py              # FastAPI endpoints
│   │   ├── models.py            # Pydantic schemas (ExecutionStatus, IncidentDisposition, etc.)
│   │   ├── simulator.py         # 48-node causal telecom simulator
│   │   ├── analytics.py         # Contextual baselines, Z-score anomaly detection, rule-based RCA
│   │   └── agent.py             # Groq function-calling agent + deterministic fallback
│   └── tests/
│       ├── test_core.py         # Simulator, baseline, and RCA unit tests
│       ├── test_groq_agent.py   # Mocked Groq tool-calling, timeout, 429, and fallback tests
│       └── test_groq_rate_limit.py # Batching, 429 retry, daily quota, pause/resume, verification tests
├── docs/
│   ├── agent-workflow.md        # Agent state machine reference
│   ├── data-fidelity.md         # Synthetic data fidelity & limitations
│   └── demo-script.md           # 3–5 minute walkthrough script
└── frontend/
    ├── package.json             # Next.js & MapLibre GL dependencies
    ├── vercel.json              # Vercel deployment config
    └── src/
        ├── app/page.tsx         # NOC dashboard & agent trace UI
        └── components/NetworkMap.tsx # MapLibre GL topology map
```

---

## Installation & Local Setup

### Prerequisites
- Python 3.11+ (tested on `3.14.7`)
- Node.js 20+ and npm (tested on `v24.19.0` / `npm 11.17.0`)

### 1. Backend Setup
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Environment Variables
Copy `.env.example` to `.env` and add your Groq API key (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
```ini
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
```
> **Deterministic Fallback:** If `GROQ_API_KEY` is unset, the agent runs in `DEMO / DETERMINISTIC` mode and explicitly labels the output as `DEMO / DETERMINISTIC` (never `GROQ_LLM`).

### 3. Frontend Setup
```powershell
cd frontend
npm install
```

### 4. Run Locally
- **Backend (`http://localhost:8000`):**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
  ```
- **Frontend (`http://localhost:3000`):**
  ```powershell
  cd frontend
  npm run dev
  ```

### 5. Tests, Evaluation & Production Build
```powershell
# Backend unit & mocked Groq tests (23 tests)
cd backend
$env:GROQ_API_KEY = ""
.\.venv\Scripts\python.exe -m pytest -v

# Objective 12-scenario evaluation
.\.venv\Scripts\python.exe evaluate.py

# Frontend production build (`npm run build` → `next build --webpack`)
cd ..\frontend
npm run build
```

### 6. Deployment setup

- **Render backend:** Deploy the repository using the root `render.yaml` Blueprint. The service root is `backend`; set `GROQ_API_KEY` only if the live provider path is intended, and set `CORS_ORIGINS` to the exact HTTPS Vercel origin (no trailing slash). The service uses process-local simulator and approval state; keep one instance and expect state to reset on restart. `/api/health` is the health check.
- **Vercel frontend:** Import the repository and set the project Root Directory to `frontend`. Use the detected Next.js framework and set `NEXT_PUBLIC_API_URL` to the Render service base URL (for example, `https://<service>.onrender.com`, without a trailing slash). Redeploy after changing this build-time variable.
- **Public demo limitation:** The API has no user authentication, rate limiting, or persistent state. Anyone who can reach it can inject/reset the synthetic network and consume provider quota if a Groq key is enabled. Keep the demo restricted or add access controls and quotas before using it as a public or production service. Do not connect it to a real network.

---

## Limitations & Third-Party Attribution

- **Synthetic Data Only:** Telemetry is generated by a deterministic causal simulator; it does not model 3GPP RF ray-tracing, weather attenuation, or packet-level `ns-3`/`Simu5G` dynamics.
- **No Real Network Integration:** Does not connect to live telecom OSS/BSS, SNMP, or RAN controllers.
- **Small Evaluation Set:** The 12-scenario benchmark validates deterministic RCA and remediation logic on single-fault synthetic cases, not simultaneous multi-fault production environments.
- **Free-Tier Rate Limits:** Groq's on-demand 8,000 TPM limit can throttle back-to-back investigations if run in rapid succession.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full attribution of FastAPI, Pydantic, NetworkX, NumPy, Pandas, SciPy, Next.js, MapLibre GL JS, OpenFreeMap, Lucide React, and the Groq API.
