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


class LLMError(JarvisError):
    """LLM layer failure."""


class ProviderError(LLMError):
    """A provider call failed (network, API error, malformed reply); retryable via fallbacks."""


class ProviderNotConfiguredError(LLMError):
    """Provider needs an API key that is not present in the environment."""


class AllProvidersFailedError(LLMError):
    """Every candidate in a role's fallback chain failed."""


class StructuredOutputError(LLMError):
    """Model output failed schema validation after retries."""


class ToolError(JarvisError):
    """Tool registration or definition problem (execution failures are ToolResults)."""


class DatabaseError(JarvisError):
    """Database initialization or migration failure."""


class PluginError(JarvisError):
    """Plugin discovery, validation, or lifecycle failure."""


class PermissionDeniedError(JarvisError):
    """A plugin attempted to use a capability scope it was not granted."""
