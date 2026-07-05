"""Calculator plugin: correctness and safety."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PLUGIN = Path(__file__).resolve().parents[1] / "plugin.py"
_spec = importlib.util.spec_from_file_location("calc_plugin_under_test", _PLUGIN)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
safe_eval = _mod.safe_eval
CalculatorError = _mod.CalculatorError


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("2 + 3 * 4", 14),
        ("(2 + 3) * 4", 20),
        ("2 ** 10", 1024),
        ("17 % 5", 2),
        ("17 // 5", 3),
        ("sqrt(144)", 12),
        ("max(3, 7, 2)", 7),
        ("round(3.14159, 2)", 3.14),
        ("-5 + 3", -2),
    ],
)
def test_evaluates_correctly(expr: str, expected: float) -> None:
    assert safe_eval(expr) == pytest.approx(expected)


def test_constants() -> None:
    assert safe_eval("pi") == pytest.approx(3.14159, abs=1e-4)


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('echo hi')",
        "open('/etc/passwd')",
        "().__class__",
        "eval('1')",
        "x + 1",  # undefined name
        "2 +",  # syntax error
    ],
)
def test_rejects_unsafe_or_invalid(expr: str) -> None:
    with pytest.raises(CalculatorError):
        safe_eval(expr)


def test_division_by_zero_propagates() -> None:
    with pytest.raises(ZeroDivisionError):
        safe_eval("1 / 0")
