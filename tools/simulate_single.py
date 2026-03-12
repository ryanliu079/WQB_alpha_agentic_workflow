"""
Quick single-expression simulator for iterative improvement loop.
Submits one expression, waits for completion, prints metrics.
"""

import json
import sys
import time
import requests

from brain_client import BASE_URL, SIM_SETTINGS, make_session, fetch_alpha_metrics

MAX_POLL_SECONDS = 1800  # 30-minute hard timeout


def run(expr: str) -> dict:
    session = make_session()

    resp = session.post(
        f"{BASE_URL}/simulations",
        json={"type": "REGULAR", "settings": SIM_SETTINGS, "regular": expr},
    )
    if resp.status_code != 201:
        print(f"Submit failed: {resp.status_code} {resp.text}")
        return {}

    sim_url = resp.headers["Location"]
    retry = max(float(resp.headers.get("Retry-After", 10)), 5)
    print(f"Submitted: {expr}")

    deadline = time.time() + MAX_POLL_SECONDS
    while time.time() < deadline:
        time.sleep(retry)
        data = session.get(sim_url).json()
        if data.get("status") == "COMPLETE" and data.get("alpha"):
            return fetch_alpha_metrics(session, data["alpha"])
        if data.get("status") == "ERROR":
            print("Simulation error")
            return {}

    print(f"Timed out after {MAX_POLL_SECONDS}s")
    return {}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python simulate_single.py '<expression>'")
        sys.exit(1)
    result = run(sys.argv[1])
    print(json.dumps(result, indent=2))
