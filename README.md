# QUADTON NOVA

QUADTON NOVA is a local-first AI operating environment: a PySide6 desktop assistant, a FastAPI execution core, a multi-agent orchestrator, 35 permissioned tools, a workflow engine, persistent memory, system monitoring and an optional Next.js dashboard.

**Status: the implementation lives in the development workspace and is not yet in this repository.** Every attempt to publish the source tree through the available GitHub integration failed, so this repository currently holds only this placeholder, the MIT license and a one-time import workflow.

## Current repository state

- `.github/workflows/unpack4.yml` is a one-time import job. Open the **Actions** tab, select **Unpack**, choose **Run workflow** on `main`. It downloads an encrypted source archive, verifies its SHA-256, unpacks the project and commits it.
- The archive link expires; if the job fails, the import must be redone.

## What the project contains (in the workspace)

| Area | Implementation |
| --- | --- |
| Core | intent routing, planner, orchestrator, task state, cancellation, emergency stop |
| Agents | 10 specialized agents with budgets, timeouts and structured hand-off |
| Providers | OpenAI-compatible, Anthropic and Gemini adapters with fallback, streaming, health checks and usage tracking |
| Tools | 35 tools behind one permission policy, approval broker and audit log |
| Security | strict/balanced/trusted modes, path guards, blocked commands, approvals, audit trail |
| Desktop | PySide6 app with 12 sections, streaming chat and approvals |
| Dashboard | Next.js 14 + React Flow workflow editor with a server-side API proxy |
| Automation | Windows and Linux adapters with X11 and PowerShell/window control |
| Workflows | 17 node types, triggers, loops, conditions, scheduling, execution logs |
| Memory | SQLite store with categories, relevance scoring and retention controls |
| Verification | 93 passing tests, clean ruff, successful dashboard production build |

## License

MIT. See [LICENSE](LICENSE).
