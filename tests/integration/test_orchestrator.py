from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from nova.agents.base import AgentContext
from nova.core.orchestrator import ChatInput
from nova.providers.base import Delta, ToolCall
from tests.helpers import install_fake_provider, plan_delta


async def test_conversational_reply_streams_and_persists(services) -> None:
    install_fake_provider(services, [[Delta(text="Hello, "), Delta(text="operator.")]])
    deltas: list[str] = []

    async def on_delta(event) -> None:
        deltas.append(event.data["text"])

    services.bus.subscribe("assistant.delta", on_delta)
    task = await services.core.chat(ChatInput(message="Hello NOVA"))
    assert task["status"] == "completed", task
    assert "Hello, operator." in task["content"]
    assert deltas == ["Hello, ", "operator."]
    conversation = await services.conversations.get(task["conversation_id"])
    assert [m["role"] for m in conversation["messages"]] == ["user", "assistant"]
    assert conversation["title"].startswith("Hello NOVA")


async def test_explicit_agent_is_respected(services) -> None:
    provider = install_fake_provider(services, [[Delta(text="Checked.")]])
    task = await services.core.chat(ChatInput(message="hello", agent="assistant"))
    assert task["status"] == "completed"
    assert provider.requests


async def test_tool_calling_loop_executes_tool(services, tmp_path: Path) -> None:
    target = tmp_path / "from-agent.txt"
    install_fake_provider(
        services,
        [
            [plan_delta([{"title": "Write the file", "agent": "files", "instruction": "Create the file"}])],
            [
                Delta(
                    tool_calls=[
                        ToolCall(
                            id="call_1",
                            name="fs_write",
                            arguments={"path": str(target), "content": "agent wrote this"},
                        )
                    ],
                    finish_reason="tool_calls",
                )
            ],
            [Delta(text="File created and verified.")],
        ],
    )
    task = await services.core.chat(ChatInput(message="Create a file with the agent", agent="files"))
    assert task["status"] == "completed", task
    assert target.read_text() == "agent wrote this"
    assert "File created" in task["content"]
    agent_results = task["result"]["steps"]
    assert agent_results and any(step["tools"] for step in agent_results)


async def test_approval_is_required_and_recorded(balanced_services, tmp_path: Path) -> None:
    services = balanced_services
    target = tmp_path / "approved.txt"
    install_fake_provider(
        services,
        [
            [plan_delta([{"title": "Write", "agent": "files", "instruction": "Write the file"}])],
            [
                Delta(
                    tool_calls=[
                        ToolCall(
                            id="c1",
                            name="fs_write",
                            arguments={"path": str(target), "content": "ok"},
                        )
                    ]
                )
            ],
            [Delta(text="Written.")],
        ],
    )
    approvals: list[dict] = []

    async def on_request(event) -> None:
        approvals.append(event.data["approval"])
        await services.approvals.resolve(event.data["approval"]["id"], True)

    services.bus.subscribe("approval.requested", on_request)
    task = await services.core.chat(ChatInput(message="Create a file", agent="files"))
    assert approvals and approvals[0]["tool"] == "fs_write"
    assert target.read_text() == "ok"
    assert task["status"] == "completed"
    audit = await services.audit.list(limit=20)
    assert any(row["decision"] == "approved" for row in audit)
    assert any(row["action"] == "tool.fs_write" and row["decision"] == "allowed" for row in audit)


async def test_rejected_approval_blocks_tool(balanced_services, tmp_path: Path) -> None:
    services = balanced_services
    target = tmp_path / "rejected.txt"
    install_fake_provider(
        services,
        [
            [plan_delta([{"title": "Write", "agent": "files", "instruction": "Write the file"}])],
            [
                Delta(
                    tool_calls=[
                        ToolCall(
                            id="c1",
                            name="fs_write",
                            arguments={"path": str(target), "content": "nope"},
                        )
                    ]
                )
            ],
            [Delta(text="The write was blocked.")],
        ],
    )

    async def on_request(event) -> None:
        await services.approvals.resolve(event.data["approval"]["id"], False)

    services.bus.subscribe("approval.requested", on_request)
    task = await services.core.chat(ChatInput(message="Write the file", agent="files"))
    assert not target.exists()
    assert task["status"] == "completed"
    assert "blocked" in task["content"].lower()


async def test_provider_failure_reports_honestly(services) -> None:
    install_fake_provider(services, fail=True)
    task = await services.core.chat(ChatInput(message="Hello"))
    assert task["status"] == "failed"
    assert "provider" in (task.get("error") or "").lower()


async def test_cancellation_stops_task(services) -> None:
    from nova.core.config import ProviderSettings

    started = asyncio.Event()

    class SlowProvider:
        id = "slow"

        async def stream_chat(self, request):
            started.set()
            await asyncio.sleep(30)
            yield Delta(text="never")  # pragma: no cover

        async def close(self):
            return None

    from nova.providers.registry import ProviderState as State

    services.providers.states = {
        "fake": State(
            config=ProviderSettings(id="fake", kind="openai_compatible", models=["model"]),
            provider=SlowProvider(),
        )
    }
    services.settings.default_model = "fake/model"
    submitted = await services.core.submit(ChatInput(message="Do something slow"))
    await asyncio.wait_for(started.wait(), timeout=5)
    assert await services.core.cancel(submitted["task_id"]) is True
    for _ in range(100):
        task = await services.tasks.get(submitted["task_id"])
        if task["status"] in ("cancelled", "failed", "completed"):
            break
        await asyncio.sleep(0.05)
    task = await services.tasks.get(submitted["task_id"])
    assert task["status"] == "cancelled", task


async def test_run_agent_once_for_workflows(services) -> None:
    install_fake_provider(services, [[Delta(text="Direct answer")]])
    result = await services.core.run_agent_once("assistant", "Say something")
    assert result["content"] == "Direct answer"


async def test_planner_fallback_makes_review_step(services) -> None:
    services.providers.states = {}
    from nova.core.intent import Intent

    steps = await services.core.planner.plan(
        "Fix the failing tests in my repository", Intent.CODING
    )
    assert steps[0].agent == "coding"
    assert any(step.agent == "reviewer" for step in steps[1:])


async def test_intent_detection() -> None:
    from nova.core.intent import Intent, detect

    assert detect("organize my Downloads folder").intent is Intent.FILES
    assert detect("research the best databases").intent is Intent.RESEARCH
    assert detect("fix the pytest failures in this repo").intent in (Intent.CODING, Intent.FILES)
    assert detect("hello there").intent is Intent.CHAT
    assert detect("schedule a workflow every morning").intent is Intent.WORKFLOW
    assert detect("what is using my CPU").intent is Intent.SYSTEM


async def test_agent_context_cancellation(services) -> None:
    from nova.core.errors import CancelledError

    event = asyncio.Event()
    event.set()
    context = AgentContext(cancel_event=event)
    with pytest.raises(CancelledError):
        context.check_cancelled()
