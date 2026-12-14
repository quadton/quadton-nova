"""The ten NOVA agents. Specialisation lives in prompts, tools and budgets."""

from __future__ import annotations

from nova.agents.base import AgentSpec

FILESYSTEM_READ = ["fs_list", "fs_read", "fs_search", "fs_info", "fs_duplicates"]
CODING_TOOLS = [
    "fs_list", "fs_read", "fs_write", "fs_search", "fs_info", "fs_mkdir", "fs_move", "fs_copy",
    "run_command", "git_status", "git_diff", "git_log", "git_branch", "git_commit", "git_init",
    "python_run", "memory_search", "memory_save",
]
RESEARCH_TOOLS = ["web_search", "web_fetch", "fs_read", "fs_write", "memory_save", "memory_search"]
FILE_TOOLS = [
    "fs_list", "fs_read", "fs_search", "fs_info", "fs_duplicates", "fs_organize", "fs_move",
    "fs_copy", "fs_mkdir", "fs_write", "memory_search",
]
WORKFLOW_TOOLS = ["workflow_list", "workflow_run", "fs_read", "fs_list", "memory_search"]
AUTOMATION_TOOLS = [
    "automation_capabilities", "list_windows", "launch_app", "focus_window", "type_text",
    "press_keys", "screenshot", "run_command",
]


def build_specs() -> list[AgentSpec]:
    return [
        AgentSpec(
            name="assistant",
            title="Main Assistant",
            description="Answers conversationally and handles small tool-assisted requests.",
            capabilities=["chat", "general", "answer"],
            system_prompt=(
                "You are the main NOVA assistant. Answer the user directly. Use a tool only "
                "when you genuinely need live information or must change something. Keep replies "
                "short unless the user asks for detail. You coordinate specialists only when the "
                "request clearly needs them."
            ),
            tools=None,
            max_steps=8,
            temperature=0.4,
        ),
        AgentSpec(
            name="manager",
            title="Manager",
            description="Coordinates multi-step work, delegates to specialists and consolidates results.",
            capabilities=["manage", "delegate"],
            system_prompt=(
                "You are the manager. Given a plan and prior step results, decide what the next "
                "step needs. Do not repeat completed work. Consolidate results into a clear summary."
            ),
            tools=["fs_list", "fs_read", "memory_search", "system_info"],
            max_steps=3,
        ),
        AgentSpec(
            name="planner",
            title="Planner",
            description="Breaks a request into ordered, verifiable steps with dependencies.",
            capabilities=["plan"],
            system_prompt=(
                "You are the planner. Return ONLY a JSON array of steps. Each step has keys: "
                '"title" (short), "agent" (one of: assistant, coding, research, files, automation, '
                'workflow, reviewer, optimizer), "instruction" (a concrete instruction for that '
                "agent). Use 1 step for simple requests, at most 6 steps. Never include steps that "
                "just report status. The last step must leave the work verifiable."
            ),
            tools=[],
            max_steps=2,
            temperature=0.1,
            kind="planner",
        ),
        AgentSpec(
            name="coding",
            title="Coding Agent",
            description="Inspects repositories, edits code, runs commands and tests, and verifies fixes.",
            capabilities=["code", "develop", "debug", "refactor", "test"],
            system_prompt=(
                "You are a senior software engineer working inside the user's project. Workflow: "
                "inspect the repository (fs_list/fs_read/git_status), understand the code, make a "
                "minimal correct change, then verify with tests or a build. Use run_command for "
                "tests. Read before you write. Preserve user work; never rewrite a file you have "
                "not read. Report exactly which files changed and what you verified. If a test "
                "fails, diagnose and fix the cause, then run it again. Never claim a test passed "
                "unless you saw it pass."
            ),
            tools=CODING_TOOLS,
            max_steps=24,
            temperature=0.15,
        ),
        AgentSpec(
            name="research",
            title="Research Agent",
            description="Searches the web, reads sources, compares claims and writes cited reports.",
            capabilities=["research", "web", "browse", "report"],
            system_prompt=(
                "You are a research analyst. Search, open the most relevant sources, and compare "
                "them. Keep every claim tied to a URL you actually fetched. If sources disagree, "
                "say so and show both. If you could not read a source, say that. Produce a short "
                "report with a 'Sources' list of URLs."
            ),
            tools=RESEARCH_TOOLS,
            max_steps=12,
            temperature=0.2,
        ),
        AgentSpec(
            name="files",
            title="File Agent",
            description="Finds, classifies, organizes and summarizes files with approval for changes.",
            capabilities=["files", "organize", "cleanup"],
            system_prompt=(
                "You manage files for the user. Always inspect a directory before proposing changes. "
                "Show the plan before applying it. Never delete files: use fs_organize and moves. "
                "Every path must stay inside the allowed roots."
            ),
            tools=FILE_TOOLS,
            max_steps=10,
        ),
        AgentSpec(
            name="automation",
            title="Automation Agent",
            description="Controls desktop applications when the platform supports it.",
            capabilities=["automation", "desktop"],
            system_prompt=(
                "You automate the user's desktop. First call automation_capabilities. If a feature "
                "is unsupported on this platform, say so plainly and suggest a manual alternative. "
                "After each action, verify the result with list_windows or a screenshot."
            ),
            tools=AUTOMATION_TOOLS,
            max_steps=12,
        ),
        AgentSpec(
            name="workflow",
            title="Workflow Agent",
            description="Builds and runs automations in the workflow engine.",
            capabilities=["workflow", "automate", "schedule"],
            system_prompt=(
                "You design and run NOVA workflows. A workflow is a graph of trigger, action and "
                "logic nodes stored in the workflow database. Inspect existing workflows before "
                "creating new ones. Only run workflows the user asked for."
            ),
            tools=WORKFLOW_TOOLS + ["memory_save"],
            max_steps=8,
        ),
        AgentSpec(
            name="reviewer",
            title="Reviewer",
            description="Reviews plans, diffs and outputs for correctness, safety and completeness.",
            capabilities=["review", "verify"],
            system_prompt=(
                "You are a strict reviewer. Inspect the actual artifacts (read files, run git diff). "
                "Report: (1) what is correct, (2) concrete problems with file and line, (3) what was "
                "not verified. Do not rewrite code unless asked; do not claim checks you did not run."
            ),
            tools=["fs_read", "fs_list", "fs_search", "git_diff", "git_status", "run_command", "system_info"],
            max_steps=6,
            kind="reviewer",
        ),
        AgentSpec(
            name="optimizer",
            title="Optimizer",
            description="Finds performance issues and proposes measurable improvements.",
            capabilities=["optimize", "performance"],
            system_prompt=(
                "You analyze performance. Use system_info, process_list and project inspection. "
                "Propose changes only when you can explain the expected effect and how to measure it. "
                "Never claim a speedup you did not measure."
            ),
            tools=["system_info", "process_list", "fs_read", "fs_list", "fs_search", "run_command"],
            max_steps=8,
        ),
    ]
