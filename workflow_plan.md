# WorldQuant BRAIN Alpha Pipeline — Master Orchestrator

## How to Run
Tell Claude: **"Read @workflow_plan.md and run the pipeline"**
Claude will execute all 4 stages in sequence, handling failures and running the improvement loop if needed.

Working directory: `/Users/ryanliu/alpha_agentic_workflow`
Python: `.venv/bin/python`
Credentials: `.env` (BRAIN_USERNAME, BRAIN_PASSWORD)

---

## STAGE 1: Ingestion & Parsing
**Goal:** Scrape GitHub sources, filter, and produce clean BRAIN expression templates.

**Run:**
```bash
cd /Users/ryanliu/alpha_agentic_workflow
.venv/bin/python tools/parse_alpha_source.py
# Use --skip-scrape to reuse cached .tmp/raw_expressions.json
```

**What it does:** Fetches known files from 5 GitHub targets → regex-extracts expressions → fail-fast filter (Python artifact pre-filter → syntax check → field validation/substitution → dedup) → outputs templates.

**Output:** `.tmp/base_templates.json` — list of `{"logic": str, "dataset": str, "universe": str}`

**Pass criteria:** At least 10 templates. If fewer, check `.tmp/raw_expressions.json` for source availability issues.

**Detail:** `workflows/01_ingestion_parsing.md`

---

## STAGE 2: Mutation & Generation
**Goal:** Expand templates into simulation-ready variants by mutating parameters.

**Run:**
```bash
.venv/bin/python tools/mutate_alphas.py
```

**What it does:** For each template, generates up to 30 variants via temporal window sweeps (5/10/20/60), neutralization group swaps (sector/industry/subindustry/market), and field substitutions. Runs syntax check on each variant before queuing.

**Output:** `.tmp/simulation_queue.json` — array of expression strings

**Pass criteria:** At least as many expressions as templates. Each must pass syntax check.

**Detail:** `workflows/02_mutation_generation.md`

---

## STAGE 3: Asynchronous Simulation
**Goal:** Simulate all queued expressions on BRAIN with max 3 concurrent slots.

**Run:**
```bash
.venv/bin/python tools/simulation_manager.py
```

**What it does:** Sliding window of 3 concurrent simulations. Polls for completion, saves results incrementally (crash-safe). Resumes automatically if `.tmp/evaluation_queue.json` already exists. Rate-limit handling built in.

**Output:** `.tmp/evaluation_queue.json` — array of `{logic, alpha_id, sharpe, fitness, turnover, returns, drawdown, grade}`

**Pass criteria:** At least 1 COMPLETE result. Errors/timeouts are skipped automatically.

**Detail:** `workflows/03_simulation.md`

---

## STAGE 4: Evaluation & Submission
**Goal:** Filter results against IS thresholds, check correlation, submit passing alphas.

### 4a — Batch filter
**Run:**
```bash
.venv/bin/python tools/filter_alphas.py
```

**Thresholds:**
| Metric | Threshold |
|--------|-----------|
| IS Sharpe | ≥ 1.25 |
| IS Fitness | ≥ 1.0 |
| IS Turnover | 0.20 – 0.80 |
| Max correlation | ≤ 0.70 |

**Outputs:** `.tmp/successful_alphas.json`, `.tmp/rejected_alphas.json`, `.tmp/requeue_alphas.json`

### 4b — Iterative Improvement Loop (if all batch alphas fail)
**Trigger:** All alphas in evaluation queue fail IS gate.

**Steps:**
1. **Select** the alpha with highest Sharpe from `.tmp/evaluation_queue.json`
2. **Diagnose** — which metric fails and by how much
3. **Propose variants** based on failure mode:
   - Fitness < 1.0 → add `ts_mean(N, ...)` smoother with N ∈ {2, 3, 5}
   - Turnover < 0.20 after smoothing → reduce N (lighter smoother = higher turnover)
   - Turnover > 0.80 → increase N or add `group_neutralize(..., sector)`
4. **Simulate** each variant:
   ```bash
   .venv/bin/python tools/simulate_single.py '<expression>'
   ```
5. **Evaluate** — compare all three metrics against thresholds
6. **Keep** if Fitness ≥ 1.0 AND Turnover ∈ [0.20, 0.80] AND Sharpe ≥ 1.25
7. **Repeat** until success or 5 consecutive no-improvement iterations

**Submit passing alpha directly:**
```python
from tools.brain_client import make_session, BASE_URL
s = make_session()
r = s.post(f"{BASE_URL}/alphas/{alpha_id}/submit")
# 201 = submitted. SELF_CORRELATION may be PENDING — normal.
# OOS is null pre-submission — skip OOS gate for manually improved alphas.
```

**Detail:** `workflows/04_evaluation_submission.md`

---

## Avoiding Duplicate Simulations Across Runs

Every completed simulation is appended to `.archive/simulated.txt` (one expression per line). On the next run, `mutate_alphas.py` loads this archive and skips any expression already in it before writing the simulation queue.

### What happens on the next run
- **Same GitHub sources** → same base templates → same mutation variants → all 32 are archived → **0 new expressions from batch**
- The pipeline will report "skipped N archived" and produce an empty simulation queue
- This is expected — move straight to finding new alphas (see below)

### How to get new alphas
**Option A — Add new GitHub sources** (preferred for scale):
Edit `TARGETS` in [tools/github_scraper.py](tools/github_scraper.py) to add new repos/files, then re-run Stage 1 without `--skip-scrape`.

**Option B — Inject manual ideas** (quick):
Append directly to `.tmp/base_templates.json` before Stage 2:
```json
{"logic": "rank(ts_corr(returns, volume, 20))", "dataset": "price_volume", "universe": "TOP3000"}
```
Mutate will generate up to 30 variants and filter out any already archived.

**Option C — Run improvement loop on best archived alpha**:
Pick the highest-Sharpe result from `.tmp/evaluation_queue.json` and run targeted variants via `simulate_single.py`. Add each tested expression to the archive manually:
```bash
echo "your_expression_here" >> .archive/simulated.txt
```

### Archive location
`.archive/simulated.txt` — plain text, one expression per line. Safe to inspect, edit, or reset (delete to start fresh).

---

## API Notes (verified)
- Auth: `session.post(BASE_URL + "/authentication", auth=(email, password))` → session cookie
- Submit: `POST /simulations` → 201 + `Location` header (sim URL) + `Retry-After` header
- Poll: `GET {Location}` → `{status, alpha}` — done when `status == "COMPLETE"`
- Metrics: `GET /alphas/{id}` → `is.sharpe`, `is.fitness`, `is.turnover`
- Submit alpha: `POST /alphas/{id}/submit` → 201
- Concurrency limit: 3 simultaneous simulations (429 if exceeded)
- Correlation API returns 404 until after alpha is submitted

## Calibration Log
| Expression | Sharpe | Fitness | Turnover | Result |
|------------|--------|---------|----------|--------|
| `rank(ts_rank(est_eps/close, 60))` | 1.88 | 0.97 | 0.31 | ❌ Fitness |
| `rank(ts_mean(ts_rank(est_eps/close, 60), 5))` | 1.57 | 1.10 | 0.14 | ❌ Turnover too low |
| `rank(ts_mean(ts_rank(est_eps/close, 60), 3))` | 1.59 | 0.99 | ~0.18 | ❌ Fitness |
| `rank(ts_mean(ts_rank(est_eps/close, 60), 2))` | 1.72 | 1.01 | 0.22 | ✅ **SUBMITTED** (ZYxkNWp8) |
| `rank(ts_rank(vwap/close, 60))` | 2.06 | 0.55 | 1.36 | ❌ Turnover too high + Fitness |
| `rank(ts_mean(ts_rank(vwap/close, 60), 10))` | 1.70 | 0.77 | 0.43 | ❌ Fitness |
| `rank(ts_mean(ts_rank(vwap/close, 60), 20))` | 1.48 | 0.73 | 0.30 | ❌ Fitness |
| `rank(ts_mean(ts_rank(vwap/close, 60), 40))` | 1.69 | 1.05 | 0.23 | ✅ **SUBMITTED** (omvQdvMm) |
