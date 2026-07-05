"""Unit conversion plugin: correctness and dimension safety."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PLUGIN = Path(__file__).resolve().parents[1] / "plugin.py"
_spec = importlib.util.spec_from_file_location("unit_plugin_under_test", _PLUGIN)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
convert = _mod.convert
ConversionError = _mod.ConversionError


@pytest.mark.parametrize(
    ("value", "src", "dst", "expected"),
    [
        (1, "km", "m", 1000),
        (100, "cm", "m", 1),
        (1, "mi", "km", 1.609344),
        (1, "kg", "g", 1000),
        (1, "lb", "kg", 0.45359237),
        (0, "c", "f", 32),
        (100, "c", "f", 212),
        (32, "f", "c", 0),
        (0, "c", "k", 273.15),
        (300, "k", "c", 26.85),
    ],
)
def test_conversions(value: float, src: str, dst: str, expected: float) -> None:
    assert convert(value, src, dst) == pytest.approx(expected, abs=1e-4)


def test_case_insensitive() -> None:
    assert convert(1, "KM", "M") == pytest.approx(1000)


def test_mixed_dimensions_rejected() -> None:
    with pytest.raises(ConversionError):
        convert(1, "kg", "m")


def test_unknown_unit_rejected() -> None:
    with pytest.raises(ConversionError):
        convert(1, "furlong", "m")
