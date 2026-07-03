"""Application-wide exception hierarchy.

Every error Jarvis raises deliberately derives from ``JarvisError`` so callers
can distinguish "our" failures from library bugs with one except clause.
"""


class JarvisError(Exception):
    """Base class for all assistant-raised errors."""


class ConfigError(JarvisError):
    """Configuration is missing, unreadable, or fails validation."""


class BusError(JarvisError):
    """Event-bus misuse or lifecycle violation."""


class RequestTimeoutError(BusError):
    """``bus.request()`` received no correlated reply within the timeout."""


class ContainerError(JarvisError):
    """DI container misconfiguration: missing, duplicate, or circular registration."""


class KernelError(JarvisError):
    """Component lifecycle failure during startup or shutdown."""
