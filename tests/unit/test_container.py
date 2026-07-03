"""DI container: registration, resolution, lazy factories, failure modes."""

from __future__ import annotations

import pytest

from assistant.core.container import Container
from assistant.core.errors import ContainerError


class ServiceA:
    pass


class ServiceB:
    def __init__(self, a: ServiceA) -> None:
        self.a = a


def test_register_and_resolve_instance() -> None:
    container = Container()
    instance = ServiceA()
    container.register(ServiceA, instance)
    assert container.resolve(ServiceA) is instance


def test_missing_registration_names_what_exists() -> None:
    container = Container()
    container.register(ServiceA, ServiceA())
    with pytest.raises(ContainerError, match=r"ServiceB.*ServiceA"):
        container.resolve(ServiceB)


def test_duplicate_registration_rejected() -> None:
    container = Container()
    container.register(ServiceA, ServiceA())
    with pytest.raises(ContainerError, match="already registered"):
        container.register(ServiceA, ServiceA())
    with pytest.raises(ContainerError, match="already registered"):
        container.register_factory(ServiceA, lambda c: ServiceA())


def test_factory_is_lazy_singleton() -> None:
    container = Container()
    calls: list[int] = []

    def factory(c: Container) -> ServiceA:
        calls.append(1)
        return ServiceA()

    container.register_factory(ServiceA, factory)
    assert calls == []  # not built until first resolve
    first = container.resolve(ServiceA)
    second = container.resolve(ServiceA)
    assert first is second
    assert calls == [1]


def test_factory_resolves_dependencies() -> None:
    container = Container()
    container.register(ServiceA, ServiceA())
    container.register_factory(ServiceB, lambda c: ServiceB(c.resolve(ServiceA)))
    b = container.resolve(ServiceB)
    assert b.a is container.resolve(ServiceA)


def test_circular_dependency_detected() -> None:
    container = Container()
    container.register_factory(ServiceA, lambda c: c.resolve(ServiceB) and ServiceA())
    container.register_factory(ServiceB, lambda c: ServiceB(c.resolve(ServiceA)))
    with pytest.raises(ContainerError, match="circular"):
        container.resolve(ServiceA)


def test_contains() -> None:
    container = Container()
    container.register(ServiceA, ServiceA())
    container.register_factory(ServiceB, lambda c: ServiceB(c.resolve(ServiceA)))
    assert ServiceA in container
    assert ServiceB in container
    assert Container not in container
