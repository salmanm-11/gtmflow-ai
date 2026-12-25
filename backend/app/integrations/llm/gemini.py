"""Google Gemini through the official google-genai SDK (Interactions API)."""

import json
import logging
from typing import Any, TypeVar

from google import genai
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.errors import IntegrationError, IntegrationNotConfigured
from app.integrations.llm.base import LLMResult, Tool
from app.integrations.llm.prompts import SYSTEM, build_prompt
from app.utils.retry import with_retry

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
MAX_TOOL_ROUNDS = 4


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: Any | None = None):
        self.settings = get_settings()
        self.model = self.settings.gemini_model
        if client is None:
            if not self.settings.gemini_api_key:
                raise IntegrationNotConfigured("GEMINI_API_KEY is not set", provider="gemini")
            client = genai.Client(api_key=self.settings.gemini_api_key)
        self.client = client

    def generate(self, operation: str, context: dict[str, Any], schema: type[T], *,
                 grounded: bool = False, tools: list[Tool] | None = None) -> LLMResult[T]:
        usage = [0, 0]
        sources: list[dict[str, str]] = []
        if grounded and self.settings.gemini_grounding:
            notes, sources = self._search(context, usage)
            context = context | {"search_notes": notes, "search_sources": sources}
        data = self._structured(build_prompt(operation, context), schema, tools or [], usage)
        return LLMResult(data, self.name, self.model, usage[0], usage[1], sources)

    def _search(self, context: dict[str, Any], usage: list[int]) -> tuple[str, list[dict[str, str]]]:
        """Grounding step: Google Search, plus URL context for user-approved sources."""
        tools = [{"type": "google_search"}]
        if context.get("approved_sources"):
            tools.append({"type": "url_context"})
        reply = self._call(usage, input=build_prompt("search", context), tools=tools)
        found: dict[str, str] = {}
        for step in reply.steps:
            if step.type != "model_output":
                continue
            for block in step.content or []:
                for note in getattr(block, "annotations", None) or []:
                    if note.type == "url_citation" and str(note.url).startswith(("https://", "http://")):
                        found.setdefault(note.url, note.title or note.url)
        return reply.output_text or "", [{"url": u, "title": t} for u, t in found.items()]

    def _structured(self, prompt: str, schema: type[T], tools: list[Tool], usage: list[int]) -> T:
        history: list[Any] = [{"type": "user_input", "content": [{"type": "text", "text": prompt}]}]
        handlers = {t.name: t.handler for t in tools}
        options: dict[str, Any] = {"response_format": {
            "type": "text", "mime_type": "application/json", "schema": schema.model_json_schema()}}
        if tools:
            options["tools"] = [{"type": "function", "name": t.name, "description": t.description,
                                 "parameters": {"type": "object", "properties": {}}} for t in tools]
        repaired = False
        for _ in range(MAX_TOOL_ROUNDS + 2):
            reply = self._call(usage, input=history, **options)
            calls = [s for s in reply.steps if s.type == "function_call"]
            history += [s.model_dump(exclude_none=True) for s in reply.steps]
            if calls:
                for call in calls:
                    handler = handlers.get(call.name)
                    result = handler() if handler else {"error": "unknown function"}
                    history.append({"type": "function_result", "name": call.name, "call_id": call.id,
                                    "result": [{"type": "text", "text": json.dumps(result, default=str)}]})
                continue
            try:
                return schema.model_validate_json(reply.output_text or "")
            except ValidationError as exc:
                if repaired:
                    break
                repaired = True
                problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])
                history.append({"type": "user_input", "content": [{
                    "type": "text", "text": f"The JSON did not match the schema ({problems}). Return corrected JSON."}]})
        raise IntegrationError("Gemini returned output that failed validation", provider="gemini",
                               code="ai_invalid_output")

    def _call(self, usage: list[int], **kwargs: Any) -> Any:
        def once() -> Any:
            try:
                return self.client.interactions.create(
                    model=self.model, system_instruction=SYSTEM, store=False,
                    timeout=self.settings.gemini_timeout_seconds, **kwargs)
            except Exception as exc:
                raise translate_error(exc) from exc

        reply = with_retry(once, attempts=self.settings.gemini_max_retries, base=1.0)
        if reply.usage:
            usage[0] += (reply.usage.total_input_tokens or 0) + (reply.usage.total_tool_use_tokens or 0)
            usage[1] += (reply.usage.total_output_tokens or 0) + (reply.usage.total_thought_tokens or 0)
        return reply


def translate_error(exc: Exception) -> IntegrationError:
    """Map SDK errors to one error type without echoing request details."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        headers = getattr(getattr(exc, "response", None), "headers", None) or {}
        after = str(headers.get("retry-after", ""))
        return IntegrationError("Gemini rate limit reached", retryable=True, provider="gemini",
                                retry_after=float(after) if after.isdigit() else None, code="ai_rate_limited")
    if status in (401, 403) or (status == 400 and "api key not valid" in str(exc).lower()):
        return IntegrationError("Gemini rejected the API key", provider="gemini", code="ai_auth_failed")
    if isinstance(status, int) and 400 <= status < 500:
        return IntegrationError(f"Gemini rejected the request (HTTP {status})", provider="gemini")
    return IntegrationError(f"Gemini is unavailable ({type(exc).__name__})", retryable=True,
                            provider="gemini", code="ai_unavailable")
