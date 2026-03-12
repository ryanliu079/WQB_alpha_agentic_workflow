"""
Mutation engine: takes base alpha templates and generates up to 30 variants
per template using temporal, cross-sectional, and data-substitution mutations.
"""

import json
import re
import sys
from pathlib import Path
from syntax_checker import validate

MAX_VARIANTS = 30

TEMPORAL_WINDOWS = [5, 10, 20, 60]
NEUTRALIZATION_GROUPS = ["sector", "industry", "subindustry", "market"]

FIELD_SUBSTITUTIONS: dict[str, list[str]] = {
    # Example substitution map — populate from field_substitutions.json
    # "close": ["adjclose", "vwap"],
}

FIELD_SUB_FILE = Path(__file__).parent / "field_substitutions.json"
if FIELD_SUB_FILE.exists():
    with open(FIELD_SUB_FILE) as f:
        FIELD_SUBSTITUTIONS = json.load(f)


def _replace_window(expr: str, new_window: int) -> str:
    """Replace first numeric time-series window argument."""
    return re.sub(r'(\bts_\w+\s*\([^,]+,\s*)\d+', lambda m: m.group(1) + str(new_window), expr)


def _replace_neutralization(expr: str, group: str) -> str:
    """Swap neutralization group string literal."""
    return re.sub(r"group_neutralize\([^,]+,\s*'[^']*'",
                  lambda m: re.sub(r"'[^']*'$", f"'{group}'", m.group()), expr)


def generate_variants(template: dict) -> list[dict]:
    logic = template["logic"]
    variants = []
    seen = {logic}

    def add(expr, meta=None):
        if expr not in seen and len(variants) < MAX_VARIANTS:
            result = validate(expr)
            if result["valid"]:
                entry = {**template, "logic": expr}
                if meta:
                    entry["mutation"] = meta
                variants.append(entry)
                seen.add(expr)

    # Temporal mutations
    for w in TEMPORAL_WINDOWS:
        add(_replace_window(logic, w), f"window={w}")

    # Cross-sectional neutralization mutations
    for group in NEUTRALIZATION_GROUPS:
        add(_replace_neutralization(logic, group), f"neutralization={group}")

    # Data substitution mutations
    for field, subs in FIELD_SUBSTITUTIONS.items():
        if field in logic:
            for sub in subs:
                add(logic.replace(field, sub), f"field_sub={field}->{sub}")

    return variants


ARCHIVE_FILE = Path(".archive/simulated.txt")


def load_archive() -> set[str]:
    """Load all previously simulated expressions."""
    if not ARCHIVE_FILE.exists():
        return set()
    return set(ARCHIVE_FILE.read_text().splitlines())


def append_archive(expressions: list[str]) -> None:
    """Append new expressions to the persistent archive."""
    ARCHIVE_FILE.parent.mkdir(exist_ok=True)
    with open(ARCHIVE_FILE, "a") as f:
        for expr in expressions:
            f.write(expr + "\n")


if __name__ == "__main__":
    input_file = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".tmp/base_templates.json")
    output_file = Path(".tmp/simulation_queue.json")

    with open(input_file) as f:
        templates = json.load(f)

    archive = load_archive()
    print(f"Archive: {len(archive)} previously simulated expressions")

    all_variants = []
    skipped = 0
    for t in templates:
        variants = generate_variants(t)
        new_variants = [v for v in variants if v["logic"] not in archive]
        skipped += len(variants) - len(new_variants)
        print(f"Template '{t['logic'][:50]}' → {len(new_variants)} new (skipped {len(variants)-len(new_variants)} archived)")
        all_variants.extend(new_variants)

    output_file.parent.mkdir(exist_ok=True)
    with open(output_file, "w") as f:
        json.dump([v["logic"] for v in all_variants], f, indent=2)

    print(f"\nTotal: {len(all_variants)} new variants → {output_file} ({skipped} skipped, already simulated)")
