"""
Evaluation & submission filter.
Applies sequential gates: IS metrics → OOS degradation → correlation check → submit.
"""

import json
from pathlib import Path
import requests

from brain_client import BASE_URL, make_session

# ── Thresholds (update in workflows/04_evaluation_submission.md too) ──────────
IS_SHARPE_MIN = 1.25
IS_FITNESS_MIN = 1.0
IS_TURNOVER_MIN = 0.20
IS_TURNOVER_MAX = 0.80
OOS_DEGRADATION_MAX = 0.30  # OOS sharpe must be >= IS sharpe * (1 - this)
MAX_ORTHO_ATTEMPTS = 3

SESSION: requests.Session | None = None


def passes_is(alpha: dict) -> tuple[bool, str]:
    if (alpha.get("sharpe") or 0) < IS_SHARPE_MIN:
        return False, f"IS Sharpe {alpha.get('sharpe')} < {IS_SHARPE_MIN}"
    if (alpha.get("fitness") or 0) < IS_FITNESS_MIN:
        return False, f"IS Fitness {alpha.get('fitness')} < {IS_FITNESS_MIN}"
    t = alpha.get("turnover") or 0
    if not (IS_TURNOVER_MIN <= t <= IS_TURNOVER_MAX):
        return False, f"Turnover {t} outside [{IS_TURNOVER_MIN}, {IS_TURNOVER_MAX}]"
    return True, ""


def passes_oos(alpha: dict) -> tuple[bool, str]:
    is_sharpe = alpha.get("sharpe") or 0
    oos_sharpe = alpha.get("oos_sharpe") or 0
    if is_sharpe == 0:
        return False, "No IS Sharpe"
    if oos_sharpe < is_sharpe * (1 - OOS_DEGRADATION_MAX):
        return False, f"OOS Sharpe {oos_sharpe:.2f} degraded > {OOS_DEGRADATION_MAX:.0%} vs IS {is_sharpe:.2f}"
    return True, ""


def check_correlation(alpha_id: str) -> tuple[bool | None, str]:
    """Returns (passes, reason). None means API error — caller should retry."""
    resp = SESSION.get(f"{BASE_URL}/alphas/{alpha_id}/correlations")
    if resp.status_code != 200:
        return None, f"Correlation API error {resp.status_code}"
    max_corr = resp.json().get("maxCorrelation", 0)
    if max_corr > 0.7:
        return False, f"Max correlation {max_corr:.2f} > 0.70"
    return True, ""


def submit_alpha(alpha_id: str) -> bool:
    resp = SESSION.post(f"{BASE_URL}/alphas/{alpha_id}/submit")
    return resp.status_code in (200, 201)


def run(eval_file: str = ".tmp/evaluation_queue.json"):
    global SESSION
    SESSION = make_session()

    with open(eval_file) as f:
        alphas = json.load(f)

    successful, rejected, requeue = [], [], []

    for alpha in alphas:
        alpha_id = alpha.get("alpha_id", "unknown")

        ok, reason = passes_is(alpha)
        if not ok:
            rejected.append({**alpha, "reason": reason})
            print(f"REJECT IS  | {alpha_id}: {reason}")
            continue

        ok, reason = passes_oos(alpha)
        if not ok:
            rejected.append({**alpha, "reason": reason})
            print(f"REJECT OOS | {alpha_id}: {reason}")
            continue

        corr_ok, reason = check_correlation(alpha_id)
        if corr_ok is None:
            print(f"CORR ERROR | {alpha_id}: {reason} — will retry later")
            requeue.append(alpha)
            continue
        if not corr_ok:
            attempts = alpha.get("ortho_attempts", 0)
            if attempts >= MAX_ORTHO_ATTEMPTS:
                rejected.append({**alpha, "reason": f"Max ortho attempts: {reason}"})
                print(f"REJECT CORR MAX | {alpha_id}: {reason}")
            else:
                requeue.append({**alpha, "ortho_attempts": attempts + 1, "orthogonalize": True})
                print(f"REQUEUE ORTHO  | {alpha_id}: {reason}")
            continue

        if submit_alpha(alpha_id):
            successful.append(alpha)
            print(f"SUBMITTED  | {alpha_id}")
        else:
            rejected.append({**alpha, "reason": "Submit API failed"})

    Path(".tmp").mkdir(exist_ok=True)
    with open(".tmp/successful_alphas.json", "w") as f:
        json.dump(successful, f, indent=2)
    with open(".tmp/rejected_alphas.json", "w") as f:
        json.dump(rejected, f, indent=2)
    if requeue:
        with open(".tmp/requeue_alphas.json", "w") as f:
            json.dump(requeue, f, indent=2)

    print(f"\nResults: {len(successful)} submitted | {len(rejected)} rejected | {len(requeue)} requeued")


if __name__ == "__main__":
    run()
