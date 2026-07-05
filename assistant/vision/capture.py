"""Screen capture via mss, plus a PNG downscaler for the vision-LLM path.

Screenshots are captured as PNG bytes at native resolution. Before sending to
the vision LLM they are downscaled to a bounded longest side to cap token cost
and latency; the OCR path keeps full resolution for legibility.
"""

from __future__ import annotations

from assistant.automation.common import run_blocking


def _capture_sync(region: tuple[int, int, int, int] | None) -> bytes:
    import mss
    import mss.tools

    with mss.mss() as sct:
        if region is None:
            monitor = sct.monitors[1]  # primary display (index 0 is the union)
        else:
            left, top, width, height = region
            monitor = {"left": left, "top": top, "width": width, "height": height}
        shot = sct.grab(monitor)
        return mss.tools.to_png(shot.rgb, shot.size)


async def capture_screen() -> bytes:
    return await run_blocking(_capture_sync, None)


async def capture_region(left: int, top: int, width: int, height: int) -> bytes:
    return await run_blocking(_capture_sync, (left, top, width, height))


def _downscale_sync(png: bytes, max_side: int) -> bytes:
    import io

    from PIL import Image

    with Image.open(io.BytesIO(png)) as img:
        longest = max(img.size)
        if longest <= max_side:
            return png
        scale = max_side / longest
        resized = img.resize(
            (int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS
        )
        buffer = io.BytesIO()
        resized.convert("RGB").save(buffer, format="PNG")
        return buffer.getvalue()


async def downscale_png(png: bytes, max_side: int) -> bytes:
    """Best-effort downscale; returns the original bytes if Pillow is unavailable."""
    try:
        return await run_blocking(_downscale_sync, png, max_side)
    except Exception:  # pragma: no cover - Pillow missing or decode failure
        return png
