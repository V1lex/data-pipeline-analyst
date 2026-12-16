"""Translate unambiguous simple filter comparisons into the specification format."""

import ast

_OPERATORS = {ast.Eq: "eq", ast.NotEq: "ne", ast.Lt: "lt", ast.LtE: "le", ast.Gt: "gt", ast.GtE: "ge"}


def normalize_filter_conditions(draft):
    for step in draft.get("steps", []):
        if not isinstance(step, dict):
            continue
        operation = step.get("operation")
        if not isinstance(operation, dict) or operation.get("type") != "filter":
            continue
        value = operation.get("condition")
        if not isinstance(value, str) or len(value) > 1024:
            continue
        try:
            expression = ast.parse(value.strip(), mode="eval").body
        except (SyntaxError, ValueError, RecursionError):
            continue
        if not isinstance(expression, ast.Compare) or len(expression.ops) != 1 or len(expression.comparators) != 1:
            continue
        operator = _OPERATORS.get(type(expression.ops[0]))
        left, right = expression.left, expression.comparators[0]
        if operator and isinstance(left, ast.Name) and isinstance(right, ast.Constant) and type(right.value) in (str, int, float, bool):
            operation["condition"] = {operator: [{"col": left.id}, {"lit": right.value}]}
