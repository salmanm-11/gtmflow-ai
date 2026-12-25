from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass
class Tool:
    """A read-only function the model may call. Handlers only see data of one workspace."""

    name: str
    description: str
    handler: Callable[[], Any]


@dataclass
class LLMResult(Generic[T]):
    data: T
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    sources: list[dict[str, str]] = field(default_factory=list)


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, operation: str, context: dict[str, Any], schema: type[T], *,
                 grounded: bool = False, tools: list[Tool] | None = None) -> LLMResult[T]: ...
