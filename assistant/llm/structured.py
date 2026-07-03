"""Schema-validated structured output.

Universal strategy that works on every provider (including ones with no
native JSON mode): embed the JSON Schema in a system instruction, request
provider-native JSON mode where available, then validate against the pydantic
model. On validation failure the error is fed back to the model for one
corrective retry — no regex parsing of free text anywhere.
"""

from __future__ import annotations

import json

from loguru import logger
from pydantic import BaseModel, ValidationError

from assistant.core.errors import StructuredOutputError
from assistant.llm.base import LLMRequest, RoleName
from assistant.llm.router import ModelRouter
from assistant.models.messages import ChatMessage, Role


def extract_json(text: str) -> str:
    """Strip prose/code fences: the first '{' through the last '}'."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError(f"no JSON object found in: {text[:200]!r}")
    return text[start : end + 1]


async def generate_structured[T: BaseModel](
    router: ModelRouter,
    role: RoleName,
    messages: list[ChatMessage],
    schema: type[T],
    *,
    max_retries: int = 1,
) -> T:
    """Run the role's model and return a validated ``schema`` instance."""
    instruction = (
        "Respond with a single JSON object that validates against this JSON Schema. "
        "No prose, no code fences, no explanations.\n"
        + json.dumps(schema.model_json_schema())
    )
    conversation = [*messages, ChatMessage(role=Role.SYSTEM, content=instruction)]

    last_error = "unknown"
    for attempt in range(max_retries + 1):
        request = LLMRequest(messages=conversation, temperature=0.0, json_mode=True)
        response = await router.complete(role, request)
        raw = response.message.content or ""
        try:
            return schema.model_validate(json.loads(extract_json(raw)))
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)
            logger.warning(
                "Structured output failed validation (attempt {}/{}): {}",
                attempt + 1,
                max_retries + 1,
                last_error,
            )
            conversation = [
                *conversation,
                ChatMessage(role=Role.ASSISTANT, content=raw or "(empty)"),
                ChatMessage(
                    role=Role.USER,
                    content=(
                        "That response failed schema validation with this error:\n"
                        f"{last_error}\n"
                        "Reply again with ONLY a corrected JSON object."
                    ),
                ),
            ]
    raise StructuredOutputError(
        f"{schema.__name__}: output failed validation after "
        f"{max_retries + 1} attempts — {last_error}"
    )
