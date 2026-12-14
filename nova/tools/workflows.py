"""Tools that expose the workflow engine to agents."""

from __future__ import annotations

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult


class WorkflowListTool(Tool):
    name = "workflow_list"
    description = "List saved workflows with id, name and enabled state."
    risk = RiskLevel.READ
    parameters = {"type": "object", "properties": {}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        rows = await ctx.services.workflows.list()
        if not rows:
            return ToolResult.success("(no workflows)")
        return ToolResult.success(
            "\n".join(f"{r['id']}  {r['name']}  enabled={r['enabled']}" for r in rows), workflows=rows
        )


class WorkflowRunTool(Tool):
    name = "workflow_run"
    description = "Run a saved workflow by id and return its per-node log."
    risk = RiskLevel.EXECUTE
    parameters = {
        "type": "object",
        "properties": {"workflow_id": {"type": "string"}},
        "required": ["workflow_id"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        run = await ctx.services.workflows.run(args["workflow_id"], trigger="agent")
        ok = run["status"] == "succeeded"
        return ToolResult(
            ok=ok,
            output=f"Workflow run {run['id']}: {run['status']} ({len(run['logs'])} step(s))",
            error=run.get("error") if not ok else None,
            data=run,
        )


WORKFLOW_TOOLS = [WorkflowListTool, WorkflowRunTool]
