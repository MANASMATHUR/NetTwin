# NetTwin AI — Objective Evaluation

Evaluation is executed via `backend/evaluate.py` against **12 held-out fault scenarios** spanning `fiber_degradation`, `backhaul_congestion`, and `equipment_fault` across different seeds (`101`–`112`) and targets. Ground-truth fault labels are kept strictly separate from the agent's reasoning path.

## Measured Results (Actual Run)
- **Scenarios Evaluated:** 12
- **Top-1 Root Cause Accuracy:** `100.0%`
- **Intervention Success Rate:** `100.0%`
- **Average Alarm Compression Ratio:** `5.58x`
- **Average Latency Recovery:** `60.0%`
- **Average Investigation Time:** `346.13 ms`

Reproduce anytime with:
```powershell
cd backend
.\.venv\Scripts\python.exe evaluate.py
```
