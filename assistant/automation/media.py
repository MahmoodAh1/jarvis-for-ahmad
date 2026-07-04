"""Volume (pycaw) and brightness (screen-brightness-control)."""

from __future__ import annotations

from assistant.automation.common import LOW, SAFE, run_blocking
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def _with_volume(action):
    """Run ``action(volume_interface)`` with COM initialized on this thread.

    Modern pycaw exposes the endpoint-volume interface directly as
    ``AudioDevice.EndpointVolume`` (no manual Activate/cast dance).
    """
    import comtypes
    from pycaw.utils import AudioUtilities

    comtypes.CoInitialize()
    try:
        return action(AudioUtilities.GetSpeakers().EndpointVolume)
    finally:
        comtypes.CoUninitialize()


def register_media_tools(registry: ToolRegistry) -> None:
    def _get_volume() -> str:
        def _read(volume) -> str:
            level = round(volume.GetMasterVolumeLevelScalar() * 100)
            muted = "muted" if volume.GetMute() else "unmuted"
            return f"Volume is {level}% ({muted})."

        return _with_volume(_read)

    async def get_volume() -> str:
        return await run_blocking(_get_volume)

    registry.register(
        ToolSpec(
            name="media.get_volume",
            description="Get the master volume level.",
            tier=SAFE,
        ),
        get_volume,
    )

    def _set_volume(level: int) -> str:
        clamped = max(0, min(100, level))

        def _write(volume) -> str:
            volume.SetMute(0, None)
            volume.SetMasterVolumeLevelScalar(clamped / 100, None)
            return f"Volume set to {clamped}%."

        return _with_volume(_write)

    async def set_volume(level: int) -> str:
        return await run_blocking(_set_volume, level)

    registry.register(
        ToolSpec(
            name="media.set_volume",
            description="Set the master volume to a level from 0 to 100.",
            parameters_schema={
                "type": "object",
                "properties": {"level": {"type": "integer"}},
                "required": ["level"],
            },
            tier=LOW,
        ),
        set_volume,
    )

    def _set_mute(muted: bool) -> str:
        return _with_volume(
            lambda v: (
                v.SetMute(1 if muted else 0, None),
                "Muted." if muted else "Unmuted.",
            )[1]
        )

    async def set_mute(muted: bool = True) -> str:
        return await run_blocking(_set_mute, muted)

    registry.register(
        ToolSpec(
            name="media.set_mute",
            description="Mute or unmute the master volume.",
            parameters_schema={
                "type": "object",
                "properties": {"muted": {"type": "boolean"}},
            },
            tier=LOW,
        ),
        set_mute,
    )

    def _get_brightness() -> str:
        import screen_brightness_control as sbc

        values = sbc.get_brightness()
        if not values:
            return "No brightness-controllable display found."
        return f"Brightness is {values[0]}%."

    async def get_brightness() -> str:
        return await run_blocking(_get_brightness)

    registry.register(
        ToolSpec(
            name="media.get_brightness",
            description="Get the primary display brightness.",
            tier=SAFE,
        ),
        get_brightness,
    )

    def _set_brightness(level: int) -> str:
        import screen_brightness_control as sbc

        clamped = max(0, min(100, level))
        sbc.set_brightness(clamped)
        return f"Brightness set to {clamped}%."

    async def set_brightness(level: int) -> str:
        return await run_blocking(_set_brightness, level)

    registry.register(
        ToolSpec(
            name="media.set_brightness",
            description="Set the display brightness to a level from 0 to 100.",
            parameters_schema={
                "type": "object",
                "properties": {"level": {"type": "integer"}},
                "required": ["level"],
            },
            tier=LOW,
        ),
        set_brightness,
    )
