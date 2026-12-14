"""Planning: structured steps with a deterministic fallback when no model is configured."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from nova.core.errors import NovaError
from nova.core.intent import Intent
from nova.providers.base import ChatMessage

VALID_AGENTS = {
    "assistant", "coding", "research", "files", "automation", "workflow", "reviewer", "optimizer",
    "manager", "planner",
}

HEURISTIC_LABELS = {
    Intent.CODING: ("Implement and verify the requested code change", "coding"),
    Intent.RESEARCH: ("Research the question with live sources", "research"),
    Intent.FILES: ("Inspect and organize the requested files", "files"),
    Intent.AUTOMATION: ("Perform the requested desktop action", "automation"),
    Intent.WORKFLOW: ("Build or run the requested automation", "workflow"),
    Intent.SYSTEM: ("Inspect system health and explain it", "assistant"),
    Intent.MEMORY: ("Handle the memory request", "assistant"),
    Intent.CHAT: ("Answer the request", "assistant"),
}


@dataclass(slots=True)
class PlanStep:
    index: int
    title: str
    agent: str
    instruction: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "agent": self.agent,
            "instruction": self.instruction,
        }


class Planner:
    def __init__(self, services: Any) -> None:
        self.services = services

    async def plan(
        self, request: str, intent: Intent, *, agent: str | None = None, history: list[dict[str, str]] | None = None
    ) -> list[PlanStep]:
        if intent is Intent.CHAT and agent in (None, "assistant"):
            return [PlanStep(0, "Answer the request", "assistant", request)]
        try:
            steps = await self._llm_plan(request, intent, history or [])
        except (NovaError, ValueError, TypeError):
            steps = []
        if not steps:
            steps = self._heuristic(request, intent, agent)
        return steps

    async def _llm_plan(
        self, request: str, intent: Intent, history: list[dict[str, str]]
    ) -> list[PlanStep]:
        services = self.services
        planner = services.agents.get("planner")
        prompt = (
            f"Intent: {intent.value}\n"
            f"Available agents: assistant, coding, research, files, automation, workflow, reviewer, optimizer\n"
            f"Request:\n{request}\n\n"
            "Return only the JSON array of steps."
        )
        messages = [ChatMessage(role="user", content=item.get("content", "")) for item in history[-4:]]
        messages.append(ChatMessage(role="user", content=prompt))
        text_parts: list[str] = []
        async for delta in services.providers.stream(
            planner.spec.model,
            {"messages": messages, "system": planner.spec.system_prompt, "temperature": 0.1},
        ):
            if delta.text:
                text_parts.append(delta.text)
        raw = "".join(text_parts).strip()
        return self._parse_plan(raw, request, intent)

    def _parse_plan(self, raw: str, request: str, intent: Intent) -> list[PlanStep]:
        cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start == -1 or end == -1:
            return []
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            return []
        if not isinstance(data, list):
            return []
        steps: list[PlanStep] = []
        for item in data[:6]:
            if not isinstance(item, dict):
                continue
            agent = str(item.get("agent", "")).lower()
            if agent not in VALID_AGENTS:
                agent = HEURISTIC_LABELS[intent][1]
            title = str(item.get("title") or "").strip()[:200] or f"Step {len(steps) + 1}"
            instruction = str(item.get("instruction") or "").strip() or request
            steps.append(PlanStep(len(steps), title, agent, instruction[:4000]))
        return steps

    def _heuristic(self, request: str, intent: Intent, agent: str | None) -> list[PlanStep]:
        label, default_agent = HEURISTIC_LABELS[intent]
        chosen = agent if agent in VALID_AGENTS else default_agent
        steps = [PlanStep(0, label, chosen, request)]
        if intent is Intent.CODING:
            steps.append(
                PlanStep(
                    1,
                    "Review the change and its verification",
                    "reviewer",
                    "Review the work just completed for correctness, security and completeness. "
                    "Inspect the actual diff and test output. Report concrete problems only.",
                )
            )
        return steps
