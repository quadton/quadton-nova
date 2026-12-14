"""Memory tools available to agents."""

from __future__ import annotations

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult


class MemorySaveTool(Tool):
    name = "memory_save"
    description = (
        "Save a durable fact, preference or project note to long-term memory. "
        "Never save secrets, passwords, tokens or API keys."
    )
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {
            "content": {"type": "string"},
            "kind": {
                "type": "string",
                "description": "fact | preference | project | conversation",
            },
            "tags": {"type": "array"},
        },
        "required": ["content"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        record = await ctx.services.memory.add(
            args["content"],
            kind=args.get("kind", "fact"),
            tags=args.get("tags") or [],
            source=f"agent:{ctx.agent}",
        )
        return ToolResult.success(f"Saved memory {record['id']}", memory=record)


class MemorySearchTool(Tool):
    name = "memory_search"
    description = "Search long-term memory for facts relevant to a query."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        },
        "required": ["query"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        hits = await ctx.services.memory.search(args["query"], limit=int(args.get("limit", 8)))
        if not hits:
            return ToolResult.success("(no relevant memories)", memories=[])
        lines = [f"- [{h['kind']}] {h['content']} (score {h['score']:.2f})" for h in hits]
        return ToolResult.success("\n".join(lines), memories=hits)


class MemoryDeleteTool(Tool):
    name = "memory_delete"
    description = "Delete one memory record by id."
    risk = RiskLevel.DESTRUCTIVE
    force_approval = True
    parameters = {
        "type": "object",
        "properties": {"memory_id": {"type": "string"}},
        "required": ["memory_id"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        deleted = await ctx.services.memory.delete(args["memory_id"])
        if not deleted:
            return ToolResult.failure(f"No memory with id {args['memory_id']}")
        return ToolResult.success("Memory deleted")


MEMORY_TOOLS = [MemorySaveTool, MemorySearchTool, MemoryDeleteTool]
