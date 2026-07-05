"""Calculator plugin: safe arithmetic expression evaluation.

Expressions are parsed to an AST and walked with an allowlist of node types
and operators — no ``eval``, no attribute access, no function calls beyond a
small math whitelist. This is the reference example for the plugin SDK.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

from assistant.plugins.sdk import BasePlugin, PermissionTier, PluginContext, ToolSpec

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "log": math.log,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "min": min,
    "max": max,
}
_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}


class CalculatorError(ValueError):
    """The expression is not a supported, safe arithmetic expression."""


def safe_eval(expression: str) -> float:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalculatorError(f"could not parse {expression!r}") from exc
    return _eval(tree.body)


def _eval(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        # Preserve int vs float: some functions (round's ndigits) need an int.
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculatorError(f"unsupported constant {node.value!r}")
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func = _FUNCS.get(node.func.id)
        if func is None or node.keywords:
            raise CalculatorError(
                f"unsupported function {getattr(node.func, 'id', '?')!r}"
            )
        return func(*[_eval(arg) for arg in node.args])
    raise CalculatorError("expression contains an unsupported operation")


class Plugin(BasePlugin):
    async def setup(self, ctx: PluginContext) -> None:
        async def evaluate(expression: str) -> str:
            try:
                result = safe_eval(expression)
            except CalculatorError as exc:
                return f"Cannot evaluate: {exc}"
            except (ValueError, ZeroDivisionError, OverflowError) as exc:
                return f"Math error: {exc}"
            if result == int(result):
                return str(int(result))
            return f"{result:.10g}"

        ctx.register_tool(
            ToolSpec(
                name="calculator.evaluate",
                description=(
                    "Evaluate an arithmetic expression. Supports + - * / // % **, "
                    "parentheses, and sqrt/abs/round/floor/ceil/log/sin/cos/tan/min/max, "
                    "plus pi/e/tau."
                ),
                parameters_schema={
                    "type": "object",
                    "properties": {"expression": {"type": "string"}},
                    "required": ["expression"],
                },
                tier=PermissionTier.SAFE,
            ),
            evaluate,
        )
        ctx.logger.debug("calculator ready")
