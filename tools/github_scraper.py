"""
GitHub scraper: fetches specific known files from public quant repos
and extracts BRAIN-compatible alpha expression strings via regex.

Token-efficient design: targeted file fetches only, no directory traversal.
"""

import base64
import json
import re
import time
from pathlib import Path

import requests

# ── Target files (owner/repo, path, file_type) ───────────────────────────────
TARGETS = [
    # Kakushadze 101 — Python implementations
    ("yli188/WorldQuant_alpha101_code", "101Alpha_code_1.py", "python"),
    ("yli188/WorldQuant_alpha101_code", "101Alpha_code_2.py", "python"),
    # jglazar notes — submitted alphas + ideas
    ("jglazar/notes", "quant_interview/submitted_alphas.md", "markdown"),
    ("jglazar/notes", "quant_interview/alpha_ideas.md", "markdown"),
    # CrisperX 50 alphas — CSV with expressions
    ("CrisperX/50_WorldQuant_Alpha_Examples_for_Alphathon", "alpha50.csv", "csv"),
]

GITHUB_API = "https://api.github.com/repos/{owner_repo}/contents/{path}"

# Regex patterns to extract BRAIN-style expressions
# Matches strings that contain known BRAIN operators
BRAIN_EXPR_PATTERNS = [
    # Python string assignments: alpha001 = "..."  or  return "..."
    re.compile(r'(?:return|=)\s*["\']([^"\']{10,}(?:ts_|rank\(|group_rank\(|close|volume|returns)[^"\']*)["\']'),
    # Markdown code blocks or backtick expressions
    re.compile(r'`([^`]{10,}(?:ts_|rank\(|group_rank\(|close|volume|returns)[^`]*)`'),
    # CSV fields (comma-separated, expression in a column)
    re.compile(r'(?:^|,)([^,\n]{10,}(?:ts_|rank\(|group_rank\()[^,\n]*)(?:,|$)', re.MULTILINE),
    # Plain assignment lines in Python  alpha_XXX = (...)
    re.compile(r'alpha\w*\s*=\s*\(([^)]{10,}(?:ts_|rank\(|close|volume)[^)]*)\)'),
]

SESSION = requests.Session()
SESSION.headers.update({"Accept": "application/vnd.github.v3+json"})


def fetch_file(owner_repo: str, path: str) -> str | None:
    url = GITHUB_API.format(owner_repo=owner_repo, path=path)
    resp = SESSION.get(url, timeout=15)
    if resp.status_code == 403:
        reset = int(resp.headers.get("X-RateLimit-Reset", time.time() + 60))
        wait = max(1, reset - int(time.time()))
        print(f"Rate limited. Waiting {wait}s...")
        time.sleep(wait)
        resp = SESSION.get(url, timeout=15)
    if resp.status_code != 200:
        print(f"  SKIP {owner_repo}/{path} — HTTP {resp.status_code}")
        return None
    data = resp.json()
    if data.get("encoding") == "base64":
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    return data.get("content", "")


def extract_expressions(content: str, file_type: str) -> list[str]:
    found = []
    for pattern in BRAIN_EXPR_PATTERNS:
        for m in pattern.finditer(content):
            expr = m.group(1).strip()
            # Basic sanity: must contain at least one BRAIN operator token
            if any(tok in expr for tok in ["ts_", "rank(", "group_rank(", "returns", "close", "volume"]):
                found.append(expr)
    return found


def scrape_all(output_file: str = ".tmp/raw_expressions.json") -> list[str]:
    Path(".tmp").mkdir(exist_ok=True)
    seen: set[str] = set()
    all_expressions: list[dict] = []

    for owner_repo, path, file_type in TARGETS:
        print(f"Fetching {owner_repo}/{path}...")
        content = fetch_file(owner_repo, path)
        if not content:
            continue

        exprs = extract_expressions(content, file_type)
        new_count = 0
        for expr in exprs:
            if expr not in seen:
                seen.add(expr)
                all_expressions.append({"expression": expr, "source": f"{owner_repo}/{path}"})
                new_count += 1

        print(f"  → {new_count} new expressions (total: {len(all_expressions)})")
        time.sleep(0.5)  # be polite to GitHub

    with open(output_file, "w") as f:
        json.dump(all_expressions, f, indent=2)

    print(f"\nTotal unique expressions: {len(all_expressions)} → {output_file}")
    return [e["expression"] for e in all_expressions]


if __name__ == "__main__":
    scrape_all()
