"""
Syntax checker for BRAIN alpha expressions.
Validates parentheses balance and operator names before simulation.
"""

import re
import sys
import json

VALID_OPERATORS = {
    "rank", "group_rank", "ts_mean", "ts_std", "ts_sum", "ts_min", "ts_max",
    "ts_rank", "ts_zscore", "ts_delta", "ts_delay", "ts_corr", "ts_regression_slope",
    "log", "abs", "sign", "power", "sqrt", "min", "max", "divide", "subtract",
    "add", "multiply", "if_else", "is_nan", "nan_out", "pasteurize", "winsorize",
    "zscore", "normalize", "sigmoid", "tanh", "vec_avg", "vec_sum",
    "group_zscore", "group_neutralize",
}


def check_parentheses(expr: str) -> bool:
    depth = 0
    for ch in expr:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth < 0:
            return False
    return depth == 0


def check_operators(expr: str) -> tuple[bool, list[str]]:
    # Extract all function-call names (word followed by open paren)
    found = re.findall(r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(', expr)
    invalid = [op for op in found if op not in VALID_OPERATORS]
    return len(invalid) == 0, invalid


def validate(expr: str) -> dict:
    parens_ok = check_parentheses(expr)
    ops_ok, invalid_ops = check_operators(expr)
    return {
        "valid": parens_ok and ops_ok,
        "parens_balanced": parens_ok,
        "invalid_operators": invalid_ops,
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python syntax_checker.py '<expression>'")
        sys.exit(1)
    result = validate(sys.argv[1])
    print(json.dumps(result, indent=2))
