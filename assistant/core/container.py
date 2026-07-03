"""Minimal typed dependency-injection container.

Deliberately not a framework: explicit registration at the composition root,
lazy singleton factories, loud errors. No decorators, no auto-wiring, no
import-time magic — resolution failures name what *is* registered so
misconfiguration is diagnosable at a glance.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar, cast

from assistant.core.errors import ContainerError

T = TypeVar("T")


class Container:
    def __init__(self) -> None:
        self._instances: dict[type[Any], Any] = {}
        self._factories: dict[type[Any], Callable[[Container], Any]] = {}
        self._resolving: list[type[Any]] = []

    def register(self, interface: type[T], instance: T) -> None:
        """Register an existing instance as the singleton for ``interface``."""
        self._ensure_unregistered(interface)
        self._instances[interface] = instance

    def register_factory(
        self, interface: type[T], factory: Callable[[Container], T]
    ) -> None:
        """Register a factory; called once on first resolve (lazy singleton)."""
        self._ensure_unregistered(interface)
        self._factories[interface] = factory

    def resolve(self, interface: type[T]) -> T:
        if interface in self._instances:
            return cast(T, self._instances[interface])

        factory = self._factories.get(interface)
        if factory is None:
            known = ", ".join(sorted(t.__name__ for t in self.registered)) or "nothing"
            raise ContainerError(
                f"{interface.__name__} is not registered (registered: {known})"
            )
        if interface in self._resolving:
            chain = " -> ".join(t.__name__ for t in [*self._resolving, interface])
            raise ContainerError(f"circular dependency: {chain}")

        self._resolving.append(interface)
        try:
            instance = factory(self)
        finally:
            self._resolving.pop()

        self._instances[interface] = instance
        del self._factories[interface]
        return cast(T, instance)

    @property
    def registered(self) -> set[type[Any]]:
        return set(self._instances) | set(self._factories)

    def __contains__(self, interface: type[Any]) -> bool:
        return interface in self.registered

    def _ensure_unregistered(self, interface: type[Any]) -> None:
        if interface in self.registered:
            raise ContainerError(f"{interface.__name__} is already registered")
