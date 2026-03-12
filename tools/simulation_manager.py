"""
Asynchronous simulation manager for BRAIN platform.
Maintains a sliding window of max 3 concurrent simulations.

API flow:
  POST /simulations → 201 + Location header (simulation URL)
  GET  {location}   → {progress: 0..1, status, alpha} when done
  GET  /alphas/{id} → full metrics
"""

import json
import time
from pathlib import Path
import requests

from brain_client import BASE_URL, SIM_SETTINGS, make_session, fetch_alpha_metrics
from mutate_alphas import append_archive

MAX_CONCURRENT = 3
DEFAULT_POLL_INTERVAL = 10  # seconds, overridden by Retry-After header
MAX_PENDING_WAIT = 600       # seconds before abandoning a stuck simulation

SESSION: requests.Session | None = None


def submit_simulation(logic: str) -> tuple[str | None, float]:
    """Returns (sim_url, retry_after_seconds)."""
    payload = {"type": "REGULAR", "settings": SIM_SETTINGS, "regular": logic}
    resp = SESSION.post(f"{BASE_URL}/simulations", json=payload)
    if resp.status_code == 429:
        wait = float(resp.headers.get("Retry-After", 60))
        print(f"Rate limited, waiting {wait}s...")
        time.sleep(wait)
        resp = SESSION.post(f"{BASE_URL}/simulations", json=payload)
    if resp.status_code == 201:
        sim_url = resp.headers["Location"]
        retry_after = float(resp.headers.get("Retry-After", DEFAULT_POLL_INTERVAL))
        return sim_url, retry_after
    print(f"Submit error {resp.status_code}: {resp.text[:200]}")
    return None, DEFAULT_POLL_INTERVAL


def poll_simulation(sim_url: str) -> dict | None:
    for attempt in range(3):
        try:
            resp = SESSION.get(sim_url, timeout=30)
            return resp.json() if resp.status_code == 200 else None
        except requests.exceptions.ConnectionError:
            if attempt < 2:
                print(f"  Connection error polling {sim_url[-10:]}, retry {attempt+1}...")
                time.sleep(5 * (attempt + 1))
            else:
                print(f"  Connection failed after 3 retries: {sim_url[-10:]}")
                return None


def run(queue_file: str = ".tmp/simulation_queue.json",
        output_file: str = ".tmp/evaluation_queue.json"):
    global SESSION
    SESSION = make_session()

    with open(queue_file) as f:
        queue = json.load(f)

    # Load existing results to support resume after crash
    Path(output_file).parent.mkdir(exist_ok=True)
    if Path(output_file).exists():
        with open(output_file) as f:
            results = json.load(f)
        already_done = {r["logic"] for r in results}
        queue = [q for q in queue if q not in already_done]
        print(f"Resuming: {len(results)} already done, {len(queue)} remaining")
    else:
        results = []
        print(f"Queue: {len(queue)} expressions to simulate")

    active: dict[str, dict] = {}  # sim_url -> {logic, submitted_at, retry_after}
    queue_iter = iter(queue)
    exhausted = False

    while not exhausted or active:
        # Fill available slots
        while len(active) < MAX_CONCURRENT and not exhausted:
            try:
                logic = next(queue_iter)
            except StopIteration:
                exhausted = True
                break
            sim_url, retry_after = submit_simulation(logic)
            if sim_url:
                active[sim_url] = {
                    "logic": logic,
                    "submitted_at": time.time(),
                    "retry_after": retry_after,
                }
                print(f"  Submitted | active={len(active)} | {logic[:60]}")

        if not active:
            break

        time.sleep(min(s["retry_after"] for s in active.values()))

        for sim_url in list(active.keys()):
            data = poll_simulation(sim_url)
            if not data:
                continue

            elapsed = time.time() - active[sim_url]["submitted_at"]
            status = data.get("status", "")

            if status == "COMPLETE" and data.get("alpha"):
                alpha_id = data["alpha"]
                metrics = fetch_alpha_metrics(SESSION, alpha_id)
                entry = {"logic": active[sim_url]["logic"], **metrics}
                results.append(entry)
                print(f"  Complete  | {alpha_id} | Sharpe={metrics.get('sharpe')} Fitness={metrics.get('fitness')} Grade={metrics.get('grade')}")
                completed_logic = active[sim_url]["logic"]
                del active[sim_url]
                # Incremental save — protects against crash mid-run
                with open(output_file, "w") as f:
                    json.dump(results, f, indent=2)
                # Persist to archive so future runs skip this expression
                append_archive([completed_logic])

            elif status and status not in ("", "COMPLETE"):
                print(f"  Error     | {sim_url} status={status}")
                del active[sim_url]

            elif elapsed > MAX_PENDING_WAIT:
                print(f"  Timeout   | {sim_url} (>{MAX_PENDING_WAIT}s), skipping")
                del active[sim_url]

    print(f"\nSimulation complete: {len(results)} results → {output_file}")
    return results


if __name__ == "__main__":
    run()
