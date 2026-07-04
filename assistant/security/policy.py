"""Allow/block policy checks.

The generic tier gate lives in ``service.py``; these content-level checks are
called by the tools that understand their own argument semantics (the shell
tool checks commands, file tools check paths). Windows paths compare
case-insensitively.
"""

from __future__ import annotations

import os
from pathlib import Path

from assistant.config.settings import SecuritySettings


class SecurityPolicy:
    def __init__(self, settings: SecuritySettings) -> None:
        self._settings = settings
        self._protected = [
            os.path.normcase(str(path.resolve())) for path in settings.protected_paths
        ]
        self._blocked_commands = [c.lower() for c in settings.blocked_commands]

    def command_blocked(self, command: str) -> str | None:
        """The matched block pattern, or None if the command is acceptable."""
        lowered = command.lower()
        for pattern in self._blocked_commands:
            if pattern in lowered:
                return pattern
        return None

    def path_protected(self, path: Path) -> str | None:
        """The protected root this path falls under, or None."""
        target = os.path.normcase(str(path.resolve()))
        for root in self._protected:
            if target == root or target.startswith(root + os.sep):
                return root
        return None

    def app_allowed(self, app: str) -> bool:
        """Allowlisted apps skip MEDIUM-tier confirmation."""
        return app.lower() in (a.lower() for a in self._settings.allowed_apps)
