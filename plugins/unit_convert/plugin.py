"""Unit conversion plugin: length, mass, and temperature.

Length and mass convert through a base unit (metre, gram). Temperature is
handled separately because it is affine, not a simple ratio.
"""

from __future__ import annotations

from assistant.plugins.sdk import BasePlugin, PermissionTier, PluginContext, ToolSpec

# unit alias -> factor to the base unit
_LENGTH = {
    "mm": 0.001,
    "cm": 0.01,
    "m": 1.0,
    "km": 1000.0,
    "in": 0.0254,
    "inch": 0.0254,
    "ft": 0.3048,
    "foot": 0.3048,
    "yd": 0.9144,
    "mi": 1609.344,
    "mile": 1609.344,
}
_MASS = {
    "mg": 0.001,
    "g": 1.0,
    "kg": 1000.0,
    "t": 1_000_000.0,
    "oz": 28.349523125,
    "lb": 453.59237,
    "lbs": 453.59237,
}
_TEMP = {"c", "celsius", "f", "fahrenheit", "k", "kelvin"}


class ConversionError(ValueError):
    """Units are unknown or not in the same dimension."""


def _to_celsius(value: float, unit: str) -> float:
    if unit in ("c", "celsius"):
        return value
    if unit in ("f", "fahrenheit"):
        return (value - 32) * 5 / 9
    return value - 273.15  # kelvin


def _from_celsius(value: float, unit: str) -> float:
    if unit in ("c", "celsius"):
        return value
    if unit in ("f", "fahrenheit"):
        return value * 9 / 5 + 32
    return value + 273.15


def convert(value: float, from_unit: str, to_unit: str) -> float:
    src, dst = from_unit.lower().strip(), to_unit.lower().strip()
    for table in (_LENGTH, _MASS):
        if src in table and dst in table:
            return value * table[src] / table[dst]
    if src in _TEMP and dst in _TEMP:
        return _from_celsius(_to_celsius(value, src), dst)
    raise ConversionError(
        f"cannot convert {from_unit!r} to {to_unit!r} — unknown units or mixed dimensions"
    )


class Plugin(BasePlugin):
    async def setup(self, ctx: PluginContext) -> None:
        async def convert_units(value: float, from_unit: str, to_unit: str) -> str:
            try:
                result = convert(value, from_unit, to_unit)
            except ConversionError as exc:
                return f"Cannot convert: {exc}"
            return f"{value:g} {from_unit} = {result:.6g} {to_unit}"

        ctx.register_tool(
            ToolSpec(
                name="unit_convert.convert",
                description=(
                    "Convert a value between units of length (mm/cm/m/km/in/ft/yd/mi), "
                    "mass (mg/g/kg/t/oz/lb), or temperature (c/f/k)."
                ),
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "value": {"type": "number"},
                        "from_unit": {"type": "string"},
                        "to_unit": {"type": "string"},
                    },
                    "required": ["value", "from_unit", "to_unit"],
                },
                tier=PermissionTier.SAFE,
            ),
            convert_units,
        )
