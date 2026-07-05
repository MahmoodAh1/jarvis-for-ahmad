"""File and folder operations.

Read operations are SAFE; mutations are MEDIUM; deletion is HIGH and goes to
the Recycle Bin (never a hard unlink), so an over-eager model can be undone.
Every mutation refuses to touch a protected path (``C:\\Windows`` etc.) via
the injected SecurityPolicy — enforced here, not merely by tier.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from assistant.automation.common import MEDIUM, SAFE, require, run_blocking
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.security.policy import SecurityPolicy
from assistant.tools.registry import ToolRegistry

_MAX_RESULTS = 50


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser()


def _guard_mutation(policy: SecurityPolicy, path: Path) -> str | None:
    root = policy.path_protected(path)
    if root is not None:
        return f"Refused: {path} is inside the protected location {root}."
    return None


def register_file_tools(registry: ToolRegistry, policy: SecurityPolicy) -> None:
    async def search_files(
        query: str, directory: str = "~", max_results: int = _MAX_RESULTS
    ) -> str:
        base = _resolve(directory)
        if not base.is_dir():
            return f"Not a directory: {base}"

        def _search() -> list[str]:
            matches: list[str] = []
            for path in base.rglob("*"):
                if query.lower() in path.name.lower():
                    matches.append(str(path))
                    if len(matches) >= min(max_results, _MAX_RESULTS):
                        break
            return matches

        results = await run_blocking(_search)
        if not results:
            return f"No files matching {query!r} under {base}."
        return f"Found {len(results)} match(es):\n" + "\n".join(results)

    registry.register(
        ToolSpec(
            name="files.search",
            description="Search for files/folders by name substring under a directory.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "directory": {"type": "string", "description": "defaults to home"},
                    "max_results": {"type": "integer"},
                },
                "required": ["query"],
            },
            tier=SAFE,
        ),
        search_files,
    )

    async def file_info(path: str) -> str:
        target = _resolve(path)
        if not target.exists():
            return f"Does not exist: {target}"
        stat = await run_blocking(target.stat)
        kind = "directory" if target.is_dir() else "file"
        return f"{target} — {kind}, {stat.st_size} bytes"

    registry.register(
        ToolSpec(
            name="files.info",
            description="Get type and size of a file or folder.",
            parameters_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            tier=SAFE,
        ),
        file_info,
    )

    async def read_text(path: str, max_chars: int = 8000) -> str:
        target = _resolve(path)
        if not target.is_file():
            return f"Not a file: {target}"

        def _read() -> str:
            try:
                return target.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                return f"Could not read {target}: {exc}"

        text = await run_blocking(_read)
        from assistant.automation.common import truncate

        return truncate(text, max_chars)

    registry.register(
        ToolSpec(
            name="files.read_text",
            description="Read the text contents of a file.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_chars": {"type": "integer"},
                },
                "required": ["path"],
            },
            tier=SAFE,
        ),
        read_text,
    )

    async def create_folder(path: str) -> str:
        target = _resolve(path)
        if (refusal := _guard_mutation(policy, target)) is not None:
            return refusal
        await run_blocking(lambda: target.mkdir(parents=True, exist_ok=True))
        return f"Created folder: {target}"

    registry.register(
        ToolSpec(
            name="files.create_folder",
            description="Create a folder (including parent folders).",
            parameters_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            tier=MEDIUM,
        ),
        create_folder,
    )

    def _register_binary(name: str, verb: str, op) -> None:
        async def handler(source: str, destination: str) -> str:
            src, dst = _resolve(source), _resolve(destination)
            if not src.exists():
                return f"Source does not exist: {src}"
            for candidate in (src, dst):
                if (refusal := _guard_mutation(policy, candidate)) is not None:
                    return refusal
            if dst.exists():
                return f"Refused: {dst} already exists."
            await run_blocking(op, src, dst)
            return f"{verb} {src} -> {dst}"

        registry.register(
            ToolSpec(
                name=name,
                description=f"{verb} a file or folder.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "source": {"type": "string"},
                        "destination": {"type": "string"},
                    },
                    "required": ["source", "destination"],
                },
                tier=MEDIUM,
            ),
            handler,
        )

    _register_binary("files.move", "Moved", lambda s, d: shutil.move(str(s), str(d)))
    _register_binary(
        "files.copy",
        "Copied",
        lambda s, d: shutil.copytree(s, d) if s.is_dir() else shutil.copy2(s, d),
    )
    _register_binary("files.rename", "Renamed", lambda s, d: s.rename(d))

    async def delete_file(path: str) -> str:
        target = _resolve(path)
        if not target.exists():
            return f"Does not exist: {target}"
        if (refusal := _guard_mutation(policy, target)) is not None:
            return refusal
        send2trash = require("send2trash")
        await run_blocking(send2trash.send2trash, str(target))
        return f"Sent to Recycle Bin: {target}"

    registry.register(
        ToolSpec(
            name="files.delete",
            description="Delete a file or folder by moving it to the Recycle Bin (recoverable).",
            parameters_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        delete_file,
    )
