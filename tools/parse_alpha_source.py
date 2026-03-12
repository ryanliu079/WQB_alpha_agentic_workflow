"""
Orchestrates ingestion pipeline:
  1. Scrape GitHub sources → .tmp/raw_expressions.json
  2. Syntax check each expression
  3. Field validate + substitute restricted fields
  4. Deduplicate and output → .tmp/base_templates.json

Fail-fast ordering: syntax → field → queue (cheapest checks first)
"""

import json
import re
import sys
from pathlib import Path

from github_scraper import scrape_all
from syntax_checker import validate, VALID_OPERATORS, check_parentheses

DATA_DICT_FILE = Path(__file__).parent / "data_dictionary.json"
FIELD_SUBS_FILE = Path(__file__).parent / "field_substitutions.json"

with open(DATA_DICT_FILE) as f:
    _dd = json.load(f)

VALID_FIELDS: set[str] = set()
for cat, fields in _dd.items():
    if not cat.startswith("_") and isinstance(fields, list):
        VALID_FIELDS.update(fields)

RESTRICTED_PATTERNS: list[str] = _dd.get("restricted_patterns", [])

with open(FIELD_SUBS_FILE) as f:
    FIELD_SUBS: dict[str, list[str] | None] = {
        k: v for k, v in json.load(f).items() if not k.startswith("_")
    }

# Regex to extract field-like tokens (lowercase identifiers that aren't operators)

FIELD_TOKEN_RE = re.compile(r'\b([a-z][a-z0-9_]{1,30})\b')


def clean_expression(expr: str) -> str:
    """Strip Python-specific artifacts to get pure BRAIN expression."""
    # Strip leading 'return '
    expr = re.sub(r'^\s*return\s+', '', expr)
    # Strip self. prefixes (Python class attribute access)
    expr = re.sub(r'\bself\.', '', expr)
    # Strip df. prefixes
    expr = re.sub(r'\bdf\.', '', expr)
    # Strip trailing comments
    expr = re.sub(r'\s*#.*$', '', expr).strip()
    # Strip wrapping parentheses if they wrap the whole expression
    while expr.startswith('(') and expr.endswith(')') and check_parentheses(expr[1:-1]):
        expr = expr[1:-1]
    return expr.strip()


def extract_field_tokens(expr: str) -> list[str]:
    tokens = FIELD_TOKEN_RE.findall(expr)
    return [t for t in tokens if t not in VALID_OPERATORS and not t.isdigit()]


def is_restricted(field: str) -> bool:
    return any(field.startswith(p) for p in RESTRICTED_PATTERNS)


def validate_and_sub_fields(expr: str) -> tuple[str | None, str]:
    """
    Returns (cleaned_expr, reason) where cleaned_expr is None if should discard.
    Substitutes known restricted/external fields with valid alternatives.
    """
    fields = extract_field_tokens(expr)
    for field in fields:
        if field in VALID_FIELDS:
            continue
        if is_restricted(field):
            return None, f"restricted field: {field}"
        if field in FIELD_SUBS:
            subs = FIELD_SUBS[field]
            if subs is None:
                return None, f"no substitute for: {field}"
            # Use first substitute
            expr = re.sub(r'\b' + re.escape(field) + r'\b', subs[0], expr)
        # Unknown fields we leave — they may be valid BRAIN dataset fields
        # not in our local dictionary. The simulation will catch them.
    return expr, ""


def infer_meta(expr: str) -> dict:
    """Best-effort inference of dataset and universe from expression content."""
    dataset = "price_volume"
    universe = "TOP3000"
    if any(f in expr for f in ["sales", "assets", "equity", "debt", "earnings", "pe", "pb"]):
        dataset = "fundamental"
    if "adv20" in expr or "adv60" in expr or "volume" in expr:
        dataset = "price_volume"
    return {"dataset": dataset, "universe": universe}


def run(skip_scrape: bool = False) -> list[dict]:
    Path(".tmp").mkdir(exist_ok=True)
    raw_file = Path(".tmp/raw_expressions.json")

    if not skip_scrape or not raw_file.exists():
        scrape_all()

    with open(raw_file) as f:
        raw = json.load(f)

    templates: list[dict] = []
    seen: set[str] = set()
    stats = {"total": len(raw), "syntax_fail": 0, "field_discard": 0, "duplicate": 0, "accepted": 0}

    for item in raw:
        expr = clean_expression(item["expression"].strip())

        # 0. Quick pre-filter: reject obvious Python-only artifacts and markdown noise
        if not expr or not re.match(r'^[\w\(\-\+]', expr):
            stats["syntax_fail"] += 1
            continue
        # Must contain a function call or arithmetic — not just prose
        if '(' not in expr and not re.search(r'[+\-*/]', expr):
            stats["syntax_fail"] += 1
            continue
        # Reject multi-line fragments, long prose, or markdown artifacts
        if '\n' in expr or len(expr) > 200 or expr.endswith('.') or '`' in expr:
            stats["syntax_fail"] += 1
            continue
        if any(kw in expr for kw in ["True", "False", "None", "import ", "def ", "pct=", "pandas", "numpy", " = "]):
            stats["syntax_fail"] += 1
            continue

        # 1. Syntax check (cheapest)
        result = validate(expr)
        if not result["valid"]:
            stats["syntax_fail"] += 1
            continue

        # 2. Field validation + substitution
        cleaned, reason = validate_and_sub_fields(expr)
        if cleaned is None:
            stats["field_discard"] += 1
            continue

        # 3. Deduplicate
        if cleaned in seen:
            stats["duplicate"] += 1
            continue
        seen.add(cleaned)

        meta = infer_meta(cleaned)
        templates.append({"logic": cleaned, **meta})
        stats["accepted"] += 1

    out_file = Path(".tmp/base_templates.json")
    with open(out_file, "w") as f:
        json.dump(templates, f, indent=2)

    print(f"\nIngestion complete:")
    print(f"  Total raw:       {stats['total']}")
    print(f"  Syntax failures: {stats['syntax_fail']}")
    print(f"  Field discards:  {stats['field_discard']}")
    print(f"  Duplicates:      {stats['duplicate']}")
    print(f"  Accepted:        {stats['accepted']} → {out_file}")
    return templates


if __name__ == "__main__":
    skip = "--skip-scrape" in sys.argv
    run(skip_scrape=skip)
