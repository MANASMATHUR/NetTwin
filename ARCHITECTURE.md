# NetTwin AI — System Architecture

## High-Level Pipeline
1. **Causal Simulator (`backend/app/simulator.py`)**: Generates a 48-node hierarchical network (`2 CORE → 6 AGGREGATION → 40 TOWER`) with redundant backup links and 7 days of 5-minute KPIs.
2. **Contextual Analytics (`backend/app/analytics.py`)**: Computes per-node, per-hour, per-day-type baselines and detects Z-score anomalies, then traverses the NetworkX graph to separate upstream root causes from downstream symptoms.
3. **Investigation Agent (`backend/app/agent.py`)**: Runs a structured state machine (`TRIAGING → INVESTIGATING → HYPOTHESIZING → SIMULATING_FIX → VERIFYING → RESOLVED/ESCALATED`) calling deterministic tools and testing counterfactual fixes in the simulator before committing.
4. **NOC Interface (`frontend/`)**: Next.js + TypeScript + MapLibre GL (`OpenFreeMap`) displaying live node status, contextual baseline charts, and the agent's tool-call trace.
