"""Register every built-in tool."""

from __future__ import annotations

from typing import Any

from nova.tools.base import ToolRegistry
from nova.tools.filesystem import FILESYSTEM_TOOLS
from nova.tools.git import GIT_TOOLS
from nova.tools.memory import MEMORY_TOOLS
from nova.tools.shell import SHELL_TOOLS
from nova.tools.system import SYSTEM_TOOLS
from nova.tools.web import WebFetchTool, WebSearchTool
from nova.tools.workflows import WORKFLOW_TOOLS

ALL_TOOL_CLASSES = [
    *FILESYSTEM_TOOLS,
    *SHELL_TOOLS,
    *GIT_TOOLS,
    WebSearchTool,
    WebFetchTool,
    *SYSTEM_TOOLS,
    *MEMORY_TOOLS,
    *WORKFLOW_TOOLS,
]


def build_registry(registry: ToolRegistry, *, disabled: set[str] | None = None) -> ToolRegistry:
    disabled = disabled or set()
    for tool_class in ALL_TOOL_CLASSES:
        tool = tool_class()
        if tool.name in disabled:
            continue
        registry.register(tool)
    return registry


__all__ = ["ALL_TOOL_CLASSES", "build_registry"]


def tool_summary(registry: ToolRegistry) -> list[dict[str, Any]]:
    return registry.describe()
