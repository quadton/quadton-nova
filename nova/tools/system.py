"""System monitoring, screenshots and desktop automation tools."""

from __future__ import annotations

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult


def _services(ctx: ToolContext):
    if ctx.services is None:
        raise ToolError("Tool context has no services")
    return ctx.services


class SystemInfoTool(Tool):
    name = "system_info"
    description = "Report CPU, memory, disk, network and platform information."
    risk = RiskLevel.READ
    parameters = {"type": "object", "properties": {}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        snapshot = _services(ctx).monitor.snapshot()
        return ToolResult.success(snapshot["summary"], data=snapshot)


class ProcessListTool(Tool):
    name = "process_list"
    description = "List the processes using the most CPU or memory."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "limit": {"type": "integer"},
            "sort": {"type": "string", "description": "cpu or memory"},
        },
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        limit = min(int(args.get("limit", 15)), 100)
        sort = args.get("sort", "cpu")
        rows = _services(ctx).monitor.processes(limit=limit, sort=sort)
        lines = [
            f"{r['pid']:>7}  {r['cpu']:>5.1f}%  {r['memory_mb']:>8.1f}MB  {r['name']}"
            for r in rows
        ]
        return ToolResult.success("\n".join(lines) or "(no processes)", processes=rows)


class ScreenshotTool(Tool):
    name = "screenshot"
    description = "Capture the screen to a PNG in the NOVA data directory."
    risk = RiskLevel.WRITE
    force_approval = True
    timeout = 30.0
    parameters = {"type": "object", "properties": {}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        services = _services(ctx)
        path = await services.automation.screenshot()
        return ToolResult.success(f"Screenshot saved to {path}", path=str(path))


class AutomationCapabilitiesTool(Tool):
    name = "automation_capabilities"
    description = "List which desktop automation features the current platform supports."
    risk = RiskLevel.READ
    parameters = {"type": "object", "properties": {}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        caps = _services(ctx).automation.capabilities()
        lines = [f"{k}: {'yes' if v else 'no'}" for k, v in caps.items()]
        return ToolResult.success("\n".join(lines), capabilities=caps)


class LaunchAppTool(Tool):
    name = "launch_app"
    description = "Launch an application or open a file with its default program."
    risk = RiskLevel.EXECUTE
    parameters = {
        "type": "object",
        "properties": {"target": {"type": "string"}, "args": {"type": "array"}},
        "required": ["target"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        pid = await _services(ctx).automation.launch_app(args["target"], args.get("args") or [])
        return ToolResult.success(f"Launched {args['target']} (pid={pid})", pid=pid)


class ListWindowsTool(Tool):
    name = "list_windows"
    description = "List visible desktop windows with their titles."
    risk = RiskLevel.READ
    parameters = {"type": "object", "properties": {}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        windows = await _services(ctx).automation.list_windows()
        lines = [f"{w.id}: {w.title} [{w.app}]" for w in windows]
        return ToolResult.success("\n".join(lines) or "(no visible windows)", windows=[w.to_dict() for w in windows])


class FocusWindowTool(Tool):
    name = "focus_window"
    description = "Bring a window to the front by title substring or id."
    risk = RiskLevel.SYSTEM
    parameters = {
        "type": "object",
        "properties": {"target": {"type": "string"}},
        "required": ["target"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        ok = await _services(ctx).automation.focus_window(args["target"])
        if not ok:
            return ToolResult.failure(f"No window matched '{args['target']}'")
        return ToolResult.success(f"Focused window '{args['target']}'")


class TypeTextTool(Tool):
    name = "type_text"
    description = "Type text into the focused window."
    risk = RiskLevel.SYSTEM
    parameters = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        await _services(ctx).automation.type_text(args["text"])
        return ToolResult.success(f"Typed {len(args['text'])} characters")


class PressKeysTool(Tool):
    name = "press_keys"
    description = "Send a key combination such as 'ctrl+s' or 'alt+tab'."
    risk = RiskLevel.SYSTEM
    parameters = {
        "type": "object",
        "properties": {"keys": {"type": "string"}},
        "required": ["keys"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        await _services(ctx).automation.press_keys(args["keys"])
        return ToolResult.success(f"Sent keys {args['keys']}")


SYSTEM_TOOLS = [
    SystemInfoTool,
    ProcessListTool,
    ScreenshotTool,
    AutomationCapabilitiesTool,
    LaunchAppTool,
    ListWindowsTool,
    FocusWindowTool,
    TypeTextTool,
    PressKeysTool,
]
