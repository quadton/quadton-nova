# Development

## Status

Phase: **foundation complete, integration verified on Linux CI**.

Completed:

- Project foundation, configuration, event bus, SQLite schema.
- Provider seam with OpenAI, OpenRouter, Ollama, Anthropic, Gemini adapters, fallback chain,
  health checks and usage accounting.
- Permission policy, approvals, audit log, path guards, command blocking, emergency stop.
- Tool registry with 31 built-in tools (files, shell, git, web, system, memory, workflows,
  automation).
- Ten agents with model/tool/budget configuration and a shared tool loop.
- Orchestrator: intent detection, planning (LLM + deterministic fallback), step execution,
  cancellation, persistence, reporting.
- Conversations and task history.
- Memory store with hybrid retrieval and secret rejection.
- File manager: plan/apply/undo organization, duplicates, recent files.
- Research service: DuckDuckGo/Tavily search, HTML extraction, cited reports.
- Workflow engine: validation, 17 node types, scheduler, file watch, webhooks, run logs.
- Desktop automation seam with Windows and Linux adapters and capability reporting.
- System monitoring with explanations.
- Voice subsystem with OpenAI adapters and a disabled-by-default policy.
- FastAPI API with SSE streaming, approvals, files, workflows, settings, audit, voice.
- PySide6 desktop application.
- Next.js dashboard with React Flow workflow editor.
- Tests, CI (Linux + Windows), devcontainer, packaging scripts, docs.

Open tasks:

- Run the installer builds on real Windows and Linux machines (scripts exist).
- Add PDF extraction and a neural embedding provider (optional).
- Add Alembic migrations before changing the schema.
- Deploy the dashboard to Vercel with a real API URL and token.
- Record live-provider smoke tests once keys are available.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,desktop]"
cp .env.example .env
pytest
ruff check nova tests
```

## Running the stack

```bash
nova serve            # API, background scheduler enabled
nova desktop          # desktop UI (or: python -m apps.desktop.main)
cd apps/dashboard && npm install && npm run dev
```

## Tests

```bash
pytest -q                          # all
pytest tests/security -q           # policy and approvals
pytest tests/integration -q        # API, orchestrator with fake provider
pytest tests/platform -q           # platform adapter contracts
```

The test suite never calls a live provider. `tests/conftest.py` supplies a scripted fake
provider and a temporary database.

## Adding a provider

1. Subclass `Provider` in `nova/providers/`.
2. Implement `stream_chat` with complete tool calls only on the final delta.
3. Register the adapter in `nova/providers/registry.py:ADAPTERS`.
4. Add a config entry in `config/nova.example.json`.
5. Add a mock-transport test in `tests/unit/test_providers.py`.

## Adding a tool

1. Subclass `Tool` with `name`, `description`, `parameters`, `risk`.
2. Guard every path with `ctx.policy.guard_path`.
3. Register it in the relevant module list and in `nova/tools/catalog.py`.
4. Add it to the agent specs that should see it (or leave `None` for all tools).
5. Write a policy test: allowed path, escaped path, approval requirement.

## Adding a workflow node

1. Add the type to `NODE_TYPES` in `nova/workflows/definition.py`.
2. Add a handler in `WorkflowService._build_handlers`.
3. Add the node to the dashboard palette (`apps/dashboard/lib/nodes.ts`).
4. Add an engine test with a minimal graph.

## Conventions

- Python 3.12, type hints, `ruff` line length 100.
- Async everywhere in the backend; no blocking I/O in request paths.
- Events for anything the UI needs to see.
- Never commit secrets; keys come from the environment.
- Update this file and `CHANGELOG.md` with meaningful changes.
