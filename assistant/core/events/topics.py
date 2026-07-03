"""Topic constants and pattern matching for the event bus.

Topic namespaces (ARCHITECTURE.md §7): ``system.*``, ``voice.*``, ``brain.*``,
``tool.*``, ``agent.task.*``, ``memory.*``, ``plugin.*``, ``ui.*``,
``security.*``. Constants for each namespace land with its module; only the
kernel-owned system topics are defined here.
"""

from __future__ import annotations

import re

SYSTEM_READY = "system.ready"
SYSTEM_SHUTDOWN = "system.shutdown"
SYSTEM_ERROR = "system.error"

# Subscriptions may use '*' as a segment; published topics may not.
SUBSCRIPTION_PATTERN = re.compile(r"^(\*|[a-z0-9_]+)(\.(\*|[a-z0-9_]+))*$")


def topic_matches(pattern: str, topic: str) -> bool:
    """Segment-wise match: mid-pattern ``*`` = exactly one segment; trailing
    ``*`` = one or more remaining segments; bare ``*`` = everything."""
    if pattern == "*":
        return True
    pattern_parts = pattern.split(".")
    topic_parts = topic.split(".")
    for i, part in enumerate(pattern_parts):
        if part == "*":
            if i == len(pattern_parts) - 1:
                return len(topic_parts) > i
            if i >= len(topic_parts):
                return False
            continue
        if i >= len(topic_parts) or topic_parts[i] != part:
            return False
    return len(topic_parts) == len(pattern_parts)
