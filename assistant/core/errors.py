"""Application-wide exception hierarchy.

Every error Jarvis raises deliberately derives from ``JarvisError`` so callers
can distinguish "our" failures from library bugs with one except clause.
"""


class JarvisError(Exception):
    """Base class for all assistant-raised errors."""


class ConfigError(JarvisError):
    """Configuration is missing, unreadable, or fails validation."""
