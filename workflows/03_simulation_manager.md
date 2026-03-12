# Workflow: Asynchronous Simulation Manager

## Objective
Submit alphas from the Simulation Queue to the BRAIN API with max throughput while respecting concurrency limits.

## Inputs
- `.tmp/simulation_queue.json` (output from Workflow 02)
- BRAIN credentials from `.env`

## Steps
1. Load queue from `.tmp/simulation_queue.json`
2. Run `tools/simulation_manager.py`:
   - `max_concurrent = 3` (BRAIN platform limit)
   - Poll interval: 10 seconds
   - On slot available: dequeue next alpha, POST to simulation API
   - On simulation FINISHED: retrieve alpha_id + metrics, append to evaluation queue
   - On simulation ERROR: log reason, continue
3. Write completed results to `.tmp/evaluation_queue.json`

## Output Format
```json
[
  {
    "alpha_id": "<id>",
    "logic": "<expression>",
    "sharpe": 1.45,
    "fitness": 1.2,
    "turnover": 0.65,
    "returns": 0.08,
    "drawdown": -0.12
  }
]
```

## Edge Cases
- HTTP 429 (rate limit): back off 60 seconds, then retry
- HTTP 401 (auth): re-authenticate, retry once, then halt and alert
- Simulation stuck in PENDING > 10 min: cancel and requeue
- Network timeout: retry up to 3 times with exponential backoff

## Notes
- Update poll interval here if BRAIN changes rate limit guidance
- Credentials: BRAIN_USERNAME + BRAIN_PASSWORD or BRAIN_API_TOKEN in .env
