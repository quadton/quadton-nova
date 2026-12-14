# QUADTON NOVA

**An autonomous AI desktop assistant, coding agent and personal AI operating environment.**

NOVA is not a chat window with a sidebar. It is a local-first system that understands a
request, plans it, chooses a specialist agent, calls tools through a central permission
system, verifies the result and reports what actually happened.

```
┌─────────────────────────────  Desktop (PySide6)  ─────────────────────────────┐
│  Home · Assistant · Coding · Agents · Automations · Files · Memory · System   │
└───────────────────────────────────┬───────────────────────────────────────────┘
                                    │ local HTTP + SSE
┌───────────────────────────────────▼───────────────────────────────────────────┐
│                              NOVA Core (FastAPI)                              │
│  intent → planner → manager → 10 agents → tools → verify → report             │
├──────────────┬───────────────┬──────────────┬───────────────┬─────────────────┤
│  Providers   │    Memory     │   Workflows  │   Security    │   Monitoring    │
│ OpenAI       │ SQLite + FTS  │ graph engine │ policy        │ psutil          │
│ OpenRouter   │ hybrid recall │ scheduler    │ approvals     │ processes       │
│ Anthropic    │ local vectors │ file watcher │ audit log     │ explanations    │
│ Gemini       │ privacy rules │ webhooks     │ path guards   │ health          │
│ Ollama       │               │              │ sandbox limits│                 │
├──────────────┴───────────────┴──────────────┴───────────────┴─────────────────┤
│  Tools: files · shell · git · web · system · memory · workflows · automation  │
├───────────────────────────────────────────────────────────────────────────────┤
│  Automation adapters: Windows (Win32/SendKeys) · Linux (X11/Wayland-aware)    │
└───────────────────────────────────────────────────────────────────────────────┘
```

## What NOVA can do

| Area | Capability | State |
| --- | --- | --- |
| Assistant | Streaming chat, sessions, history, attachments, cancellation | Implemented |
| Orchestration | Intent detection, planning, step tracking, delegation, verification | Implemented |
| Agents | Assistant, Manager, Planner, Coding, Research, File, Automation, Workflow, Reviewer, Optimizer | Implemented |
| Providers | OpenAI, OpenRouter, Anthropic, Gemini, Ollama, any OpenAI-compatible endpoint; streaming, tool calling, fallbacks, health checks | Implemented (adapters tested against mock HTTP) |
| Coding agent | Repo inspection, read/write/patch, shell, git status/diff/commit, tests, review pass | Implemented |
| Research | DuckDuckGo HTML and Tavily search, page extraction, cited reports | Implemented |
| Files | Browse, search, metadata, hashes, duplicate finder, organization plans, undo | Implemented |
| Workflows | Visual editor (React Flow), validation, execution, schedule and file-watch triggers, webhooks, run logs, import/export | Implemented |
| Memory | Persistent memories, hybrid retrieval, categories, deletion, secret blocking | Implemented |
| Desktop automation | App launch, window list/focus, typing, keys, clicks, screenshots | Implemented per platform; see [limitations](docs/LIMITATIONS.md) |
| System monitor | CPU, RAM, disk, network, battery, processes, plain-language explanation | Implemented |
| Voice | Provider seam, OpenAI STT/TTS adapters, disabled by default | Implemented (needs an OpenAI key) |
| Security | Central policy, approvals, path guards, command blocking, audit, emergency stop | Implemented |
| Remote dashboard | Next.js dashboard over an authenticated API | Implemented; deploy to Vercel when you want it |
| Packaging | PyInstaller scripts for Windows/Linux, AppImage recipe | Scripts provided, untested on real devices |

Honest limits are listed in [docs/LIMITATIONS.md](docs/LIMITATIONS.md). NOVA never claims a
check it did not run.

## Requirements

- Python 3.12+
- Node.js 20+ (dashboard only)
- Windows 10/11 or a modern Linux distribution (X11 recommended for automation)
- An AI provider key: OpenAI, OpenRouter, Anthropic, Gemini, or a local Ollama

## Install

```bash
git clone https://github.com/genesis26s/quadton-nova.git
cd quadton-nova
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev,desktop]"
cp .env.example .env             # then add your provider key
```

## Configure a provider

NOVA reads keys from the environment only. Never commit `.env`.

```bash
# .env
OPENAI_API_KEY=sk-...
# or
OPENROUTER_API_KEY=sk-or-...
ANTHROPIC_API_KEY=sk-ant-...
GEMINI_API_KEY=...
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

Check the setup:

```bash
nova doctor
```

Choose the default model in `config/nova.example.json` (`default_model`) as
`provider/model`, for example `anthropic/claude-3-5-sonnet-latest`. Per-agent models are
configured in the `agents` block.

## Run

```bash
nova serve          # API on http://127.0.0.1:8765  (docs at /api/docs)
nova desktop        # PySide6 desktop app (talks to the local API)
```

Terminal mode:

```bash
nova chat "Inspect this repository and run the tests"
```

## Dashboard

```bash
cd apps/dashboard
npm install
NOVA_API_URL=http://127.0.0.1:8765 npm run dev
```

The dashboard starts read-only until you point it at a running NOVA instance. For remote
use, set `NOVA_REMOTE_ENABLED=true` and a long random `NOVA_REMOTE_TOKEN`, expose the API
through an HTTPS tunnel or reverse proxy, and set `NOVA_API_TOKEN` in the dashboard.

## Tests

```bash
pytest                     # unit + integration + security
ruff check nova tests
cd apps/dashboard && npm run build
```

## Project layout

```
apps/desktop       PySide6 desktop interface
apps/dashboard     Next.js remote dashboard
nova/core          orchestration, planning, events, tasks, conversations
nova/agents        agent interface, runtime, catalogue
nova/providers     provider seam and adapters
nova/tools         tool seam and built-in tools
nova/security      permission policy, approvals, audit
nova/memory        persistent memory and retrieval
nova/workflows     definition, engine, store, service, scheduler
nova/automation    desktop automation seam + Windows/Linux adapters
nova/files         file management
nova/research      search providers and extraction
nova/monitoring    system monitoring
nova/api           FastAPI application
tests              unit, integration, security, platform
```

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the design and [SECURITY.md](SECURITY.md) for the
threat model.

## License

MIT. See [LICENSE](LICENSE).
