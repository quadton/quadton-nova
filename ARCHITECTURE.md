# Architecture

## Principles

1. **Seams, not layers of glue.** Every variable concern has one small interface with two
   or more real adapters: providers, search providers, desktop backends, tools, memory
   retrieval, workflow node handlers.
2. **Permissions are not optional.** Tools execute only through `ToolRegistry.execute`,
   which asks `PermissionPolicy.decide` and, when required, waits for an approval.
3. **Events are the contract.** Core, tools, workflows and agents publish `Event`s. The
   API streams them, the desktop renders them, tests assert on them.
4. **No fake work.** An agent cannot claim a result it did not get from a tool or a model.
   Unsupported platform features raise `UnsupportedCapability` with a reason.
5. **Storage is replaceable.** All database access goes through repositories; the SQLite
   URL is one setting.

## Request lifecycle

```
user message
   │
   ▼
ConversationRepo ── history
   │
   ▼
NovaCore.submit ── intent.detect ── task.created
   │
   ▼
Planner.plan  (LLM planner, deterministic fallback)  ── plan.created
   │
   ▼
for each step: AgentRegistry.get(agent).run(instruction)
   │                 │
   │                 ├── providers.stream(...)  → assistant.delta events
   │                 └── ToolRegistry.execute(...) → approval → audit → tool events
   ▼
TaskManager (steps, status) → assistant message → task.finished
   │
   └── MemoryStore.record_event (episodic summary)
```

Cancellation is cooperative: `NovaCore.cancel` sets an `asyncio.Event`; agents check it
before each model call and each tool; tools check it before and after long operations.
Approval timeouts are bounded by `NOVA_APPROVAL_TIMEOUT`.

## Module boundaries

| Module | Interface | Implementation | Adapters |
| --- | --- | --- | --- |
| Provider | `stream(chat request) → deltas`, `health` | streaming HTTP, SSE parsing, tool-call assembly | OpenAI-compatible, Anthropic, Gemini |
| Tool | `run(args, ctx) → ToolResult` | filesystem, shell, git, web, system, memory, workflows | one class per tool |
| Agent | `run(task, ctx, emit) → AgentResult` | LLM tool loop with budgets and cancellation | ten configured specialists |
| Desktop automation | `capabilities`, launch/window/input/screenshot | Win32 + PowerShell, wmctrl + xdotool + grim | Windows, Linux, null |
| Search | `search(query, limit) → results` | HTTP + HTML parsing | DuckDuckGo, Tavily |
| Memory | `add`, `search`, `list`, `delete` | SQLAlchemy + hashing embeddings | SQLite now, Postgres later |
| Workflow node | handler `(NodeContext) → NodeResult` | graph engine with budgets and branches | 17 node types |

### Depth in practice

- `ToolRegistry.execute` is one call that hides: argument validation, risk classification,
  path guards, command blocking, approval request and wait, audit entries, timeouts,
  cancellation and event publication. Callers (agents, workflows) learn one function.
- `ProviderRegistry.stream` hides model resolution, key lookup, adapter construction,
  streaming assembly, fallback ordering, usage accounting and error normalization.
- `AutomationService` hides platform detection, capability negotiation and verification.
  Agents ask "type this text", not "call xdotool on X11".

## Database

SQLite via SQLAlchemy 2.0 async. Tables: `conversations`, `messages`, `tasks`,
`task_steps`, `memories`, `workflows`, `workflow_runs`, `audit_log`, `approvals`,
`settings`. `Database.init()` creates the schema idempotently. A Postgres URL works if
the driver is installed; JSON columns are portable.

## Events

`task.created`, `task.started`, `intent.detected`, `plan.created`, `step.started`,
`step.finished`, `assistant.delta`, `agent.tool_call`, `agent.finished`,
`tool.requested`, `tool.finished`, `tool.failed`, `approval.requested`,
`approval.resolved`, `approval.timeout`, `workflow.*`, `notification`, `voice.*`,
`task.finished`, `system.emergency_stop`.

SSE endpoints: `POST /api/chat/stream` (one task) and `GET /api/events` (all events).

## Workflow engine

Definitions are validated graphs (`WorkflowDefinition`): unique ids, known node types,
edges that reference real nodes, at least one trigger. The engine is independent of the
database and the editor. Triggers: manual, schedule, file watch, webhook. Actions:
AI prompt, tool, agent, file read/write/search, web search, HTTP request, notification.
Logic: condition (true/false edges), delay, loop (executes a branch per item with a step
budget), merge. Runs are persisted with per-node logs and durations.

## Front ends

Both the desktop app and the dashboard talk to the same HTTP API; neither contains
business logic. The desktop app streams `/api/chat/stream` and renders approvals inline.
The dashboard uses React Flow for the workflow editor and the same SSE stream for live
task updates.

## Known architectural debt

- Task/step writes and event publication are separate transactions; a crash between them
  can leave a completed step marked running.
- The workflow scheduler is in-process. A second instance would run schedules twice.
- Embeddings are lexical hashing vectors, not a neural model. The seam is ready for one.
- No migration framework yet; schema creation is `create_all`. Add Alembic before the
  first breaking schema change.
