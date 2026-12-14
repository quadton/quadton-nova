# Changelog

All notable changes to QUADTON NOVA.

## [0.1.0] — 2026-12-14

### Added

- Core: event bus, configuration, SQLite schema, task and conversation persistence.
- Orchestrator: intent detection, planning with LLM and deterministic fallback, step
  execution, cancellation, result reporting and episodic memory.
- Agents: Assistant, Manager, Planner, Coding, Research, File, Automation, Workflow,
  Reviewer, Optimizer with per-agent model and step budgets.
- Providers: OpenAI-compatible (OpenAI, OpenRouter, Ollama), Anthropic and Gemini adapters
  with streaming, tool calls, fallback chain, health checks and usage tracking.
- Tools: filesystem (list/read/write/move/copy/delete/search/info/organize/duplicates),
  shell, isolated Python runner, git, web search/fetch, system info, processes, screenshot,
  desktop automation, memory, workflows.
- Security: permission matrix, approval broker, audit log, path guards, command blocklist,
  secret rejection in memory, emergency stop.
- Workflows: validated graph definitions, 17 node types, execution engine with budgets,
  scheduler, file-watch trigger, webhooks, run logs, import/export.
- File manager: organization preview/apply/undo, duplicate detection, recent files.
- Research: DuckDuckGo and Tavily search providers, HTML extraction, cited reports.
- Automation: shared interface with Windows (Win32/SendKeys) and Linux (X11/Wayland-aware)
  adapters and honest capability reporting.
- Monitoring: CPU, memory, disk, network, battery, processes, plain-language health summary.
- Voice: provider seam with OpenAI STT/TTS adapters, disabled by default.
- API: FastAPI app with SSE streaming, approvals, files, workflows, settings, audit, voice.
- Desktop: PySide6 application with twelve sections, streaming chat, approval cards.
- Dashboard: Next.js + React Flow workflow editor and remote control surface.
- Tooling: devcontainer, GitHub Actions (Linux and Windows), packaging scripts, docs.
