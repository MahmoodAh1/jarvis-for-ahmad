"""Secret storage: Windows Credential Manager via keyring, environment fallback.

Secrets stored in the vault are DPAPI-encrypted at rest by Windows. ``.env``
remains supported as the dev-convenience fallback; ``jarvis --set-secret NAME``
migrates a key into the vault. Keys never come from YAML config.
"""

from __future__ import annotations

import os
from typing import Any, Literal

from loguru import logger

from assistant.core.errors import JarvisError

SERVICE_NAME = "jarvis-assistant"

SecretSource = Literal["vault", "env"]


class SecretVault:
    def __init__(self) -> None:
        self._keyring: Any = None
        self._keyring_unavailable = False

    def get(self, name: str) -> str | None:
        keyring = self._backend()
        if keyring is not None:
            try:
                value = keyring.get_password(SERVICE_NAME, name)
                if value:
                    return value
            except Exception as exc:
                logger.debug("keyring lookup failed for {}: {}", name, exc)
        return os.environ.get(name) or None

    def set(self, name: str, value: str) -> None:
        keyring = self._backend()
        if keyring is None:
            raise JarvisError(
                "no keyring backend available; keep the secret in .env instead"
            )
        keyring.set_password(SERVICE_NAME, name, value)
        logger.info("Secret {!r} stored in the system credential vault", name)

    def delete(self, name: str) -> None:
        keyring = self._backend()
        if keyring is None:
            return
        try:
            keyring.delete_password(SERVICE_NAME, name)
        except Exception as exc:
            logger.debug("keyring delete failed for {}: {}", name, exc)

    def source(self, name: str) -> SecretSource | None:
        """Where a secret would resolve from — for diagnostics."""
        keyring = self._backend()
        if keyring is not None:
            try:
                if keyring.get_password(SERVICE_NAME, name):
                    return "vault"
            except Exception:
                pass
        if os.environ.get(name):
            return "env"
        return None

    def _backend(self) -> Any:
        if self._keyring_unavailable:
            return None
        if self._keyring is None:
            try:
                import keyring  # deferred: touches OS credential APIs

                self._keyring = keyring
            except Exception as exc:
                logger.warning(
                    "keyring unavailable ({}); secrets fall back to environment", exc
                )
                self._keyring_unavailable = True
                return None
        return self._keyring
