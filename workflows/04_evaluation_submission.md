# Workflow: Evaluation & Submission

## Objective
Apply sequential filters to the Evaluation Queue, submit passing alphas, and re-route correlated alphas for orthogonalization.

## Inputs
- `.tmp/evaluation_queue.json` (output from Workflow 03)
- Submission thresholds (defined below)

## Thresholds (update as you calibrate)
- IS Sharpe > 1.25
- IS Fitness > 1.0
- IS Turnover: 0.20 – 0.80
- OOS / IS Sharpe degradation < 30%

## Steps
1. Load evaluation queue
2. Run `tools/filter_alphas.py` — sequential gate:
   a. IS metrics check (Sharpe, Fitness, Turnover)
   b. OOS degradation check
   c. Correlation check via BRAIN correlation API
3. On PASS all gates:
   - Submit alpha via BRAIN submission API
   - Log to `.tmp/successful_alphas.json`
4. On FAIL correlation:
   - Re-route alpha logic back to Workflow 02 with `orthogonalize=True` flag
   - If mutation limit already reached, discard and log reason
5. On FAIL IS/OOS: discard and log reason to `.tmp/rejected_alphas.json`

## Output
- `.tmp/successful_alphas.json` — submitted alphas with IDs
- `.tmp/rejected_alphas.json` — discarded alphas with failure reason

## Edge Cases
- If correlation API is unavailable, queue alpha and retry after 5 min
- Max orthogonalization attempts per alpha: 3

## Iterative Improvement Loop

When all batch alphas fail the IS gate, run the improvement loop before giving up:

### Trigger condition
All alphas in evaluation queue fail IS gate (typically Fitness < 1.0).

### Loop steps
1. **Select best candidate** — alpha with highest Sharpe from `.tmp/evaluation_queue.json` (even if Fitness fails)
2. **Diagnose** — identify which metric is closest to threshold and what's pulling it down
3. **Propose variants** — generate 2–3 targeted mutations:
   - If Fitness fails: try adding `ts_mean(N, ...)` wrapper with N ∈ {2, 3, 5}
   - If Turnover too low after smoothing: reduce N (lighter smoothing = higher turnover)
   - If Turnover too high: increase N or add `group_neutralize(..., sector)`
4. **Simulate** via `tools/simulate_single.py '<expression>'`
5. **Evaluate** — compare Sharpe, Fitness, Turnover against thresholds
6. **Keep or discard** — keep if better on Fitness while Turnover stays ≥ 0.20
7. **Repeat** until: all IS checks PASS, or 5 consecutive no-improvement iterations

### Submission after loop
When all IS checks pass, submit directly:
```python
from tools.brain_client import make_session, BASE_URL
s = make_session()
s.post(f"{BASE_URL}/alphas/{alpha_id}/submit")  # 201 = success
```
Note: SELF_CORRELATION check may be PENDING at submission time — this is normal.
OOS data (`os` field) is null until after submission — skip OOS gate for manually improved alphas.

### Calibration notes (from 2026-03-12 run)
- `rank(ts_rank(est_eps/close, 60))` → Sharpe=1.88, Fitness=0.97 (base, fails Fitness)
- `rank(ts_mean(ts_rank(est_eps/close, 60), 5))` → Sharpe=1.57, Fitness=1.10, Turnover=0.14 ❌ (Turnover floor violated)
- `rank(ts_mean(ts_rank(est_eps/close, 60), 3))` → Sharpe=1.59, Fitness=0.99 ❌ (Fitness just misses)
- `rank(ts_mean(ts_rank(est_eps/close, 60), 2))` → Sharpe=1.72, Fitness=1.01, Turnover=0.22 ✅ **SUBMITTED** (alpha_id: ZYxkNWp8)
- Key insight: the 2-day smoother is the sweet spot — enough smoothing to pass Fitness, not so much it kills Turnover

## Notes
- Update thresholds in this file as platform calibration improves
- Correlation API (`/alphas/{id}/correlations`) returns 404 until alpha is submitted — skip pre-submission correlation check for manually improved alphas
