# Third-Party Notices & Attribution

This project (**NetTwin AI**) was developed for the Zyrelyx Global AI Hackathon. Below is a complete disclosure of third-party frameworks, libraries, and services used, clearly separated from original implementation.

## Project Implementation
- `backend/app/simulator.py`: Deterministic, seeded causal telecom network simulator (48-node hierarchy, diurnal/regional traffic, fault propagation, counterfactual remediation).
- `backend/app/analytics.py`: Contextual KPI profiling (hour-of-day + weekday/weekend baselines), Z-score anomaly detection, and rule-based correlation over active parent/link relationships. NetworkX is used for simulator graph representation; RCA currently uses the simulator's parent/link accessors.
- `backend/app/agent.py`: Autonomous investigation agent state machine (`TRIAGING → INVESTIGATING → HYPOTHESIZING → SIMULATING_FIX → VERIFYING → RESOLVED/ESCALATED`) and tool-calling harness.
- `backend/evaluate.py`: Deterministic regression harness over 12 synthetic single-fault scenarios. The set was inspected during recovery-rule debugging and is not an untouched holdout.
- `frontend/src/app/page.tsx` & `frontend/src/components/NetworkMap.tsx`: Telecom NOC interface, fault injection controls, contextual baseline chart, and agent tool-call trace viewer.

## Third-Party Libraries & Services
- **FastAPI** (MIT License) — Python REST API framework.
- **Pydantic** (MIT License) — Data validation and structured schemas.
- **NetworkX** (BSD-3-Clause License) — Simulator graph representation.
- **NumPy** (BSD License) — Numerical and statistical computation.
- **Next.js / React** (MIT License) — Frontend framework (scaffolded via `create-next-app`).
- **MapLibre GL JS** (BSD-3-Clause License) — Interactive GIS map rendering.
- **OpenFreeMap** (OpenStreetMap ODbL / OpenFreeMap) — Public vector tile basemap (`positron` style).
- **Lucide React** (ISC License) — UI icons.
- **Groq API** — Hosted OpenAI-compatible inference service used by the optional live agent path; deterministic evaluation does not call the provider.
