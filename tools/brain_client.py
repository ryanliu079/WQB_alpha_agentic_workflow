"""
Shared BRAIN API client — single source of truth for auth, settings, and common requests.
Import from this module rather than redefining in each tool.
"""

import os
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.worldquantbrain.com"

SIM_SETTINGS = {
    "instrumentType": "EQUITY",
    "region": "USA",
    "universe": "TOP3000",
    "delay": 1,
    "decay": 0,
    "neutralization": "SUBINDUSTRY",
    "truncation": 0.08,
    "pasteurization": "ON",
    "unitHandling": "VERIFY",
    "nanHandling": "OFF",
    "language": "FASTEXPR",
    "visualization": False,
}


def make_session() -> requests.Session:
    """Create and authenticate a new BRAIN session. Returns authenticated Session."""
    session = requests.Session()
    username = os.getenv("BRAIN_USERNAME")
    password = os.getenv("BRAIN_PASSWORD")
    resp = session.post(f"{BASE_URL}/authentication", auth=(username, password))
    resp.raise_for_status()
    print(f"Authenticated as {resp.json().get('user', {}).get('id', '?')}")
    return session


def fetch_alpha_metrics(session: requests.Session, alpha_id: str) -> dict:
    """Fetch IS metrics for a completed alpha."""
    resp = session.get(f"{BASE_URL}/alphas/{alpha_id}")
    if resp.status_code != 200:
        return {}
    data = resp.json()
    is_data = data.get("is", {})
    return {
        "alpha_id": alpha_id,
        "sharpe": is_data.get("sharpe"),
        "fitness": is_data.get("fitness"),
        "turnover": is_data.get("turnover"),
        "returns": is_data.get("returns"),
        "drawdown": is_data.get("drawdown"),
        "grade": data.get("grade"),
        "checks": is_data.get("checks", []),
    }
