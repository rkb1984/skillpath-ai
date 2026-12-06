"""Immutable application-configured registry for supported read tools."""
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import TypeAlias

from src.governance.principal import PrincipalContext, TOOLS
from .contracts import ReadToolOutcome, ToolRequest

ReadHandler: TypeAlias = Callable[[ToolRequest, PrincipalContext], ReadToolOutcome]


class ToolRegistry:
    """Only trusted application code configures handlers; no dynamic imports."""

    __slots__ = ("_handlers",)

    def __init__(self, handlers: Mapping[str, ReadHandler]):
        copied = dict(handlers)
        if any(type(name) is not str or name not in TOOLS
               or not callable(handler) for name, handler in copied.items()):
            raise ValueError("Invalid tool registration")
        self._handlers = MappingProxyType(copied)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers))

    def resolve(self, name: str) -> ReadHandler | None:
        if type(name) is not str or name not in TOOLS:
            return None
        return self._handlers.get(name)
