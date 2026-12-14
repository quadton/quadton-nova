# Known limitations

This file is updated as features are verified. NOVA does not claim a capability that has
not been exercised in the named environment.

## Verified in this repository (Linux, headless CI)

- Python test suite (unit, integration, security, API, workflow engine, agent loop with a
  fake provider).
- Linting (`ruff check`).
- Dashboard type check and production build.
- Provider adapters against mocked HTTP responses, not live accounts.
- Tool policy: path escapes, blocked commands, approval flows, audit rows.
- File manager: organization plan/apply/undo, duplicate detection.
- SQLite schema creation from an empty directory.

## Not verified here (needs a real machine or account)

| Area | Why | How to verify |
| --- | --- | --- |
| Live AI providers | No keys in CI | Set a key, run `nova doctor`, then `nova chat "hello"` |
| PySide6 desktop window | No display in the CI container | Run `nova desktop` on Windows/Linux desktop |
| Windows automation | No Windows session | `nova doctor` on Windows, then ask NOVA to list windows |
| Linux X11 automation | Headless container | Install `wmctrl xdotool scrot`, run on a desktop session |
| Wayland automation | Compositor policy | Expect limited support; `automation_capabilities` reports it |
| Screenshots | No display server | Run on a desktop; check `data/screenshots/` |
| Voice STT/TTS | Needs OpenAI key and audio device | Enable voice in Settings, upload audio to `/api/voice/transcribe` |
| Installers | Not built here | Run `scripts/build_windows.ps1` / `scripts/build_linux.sh` on target OS |
| Vercel deployment | Needs your Vercel account | Import `apps/dashboard`, set `NOVA_API_URL` and `NOVA_API_TOKEN` |
| Live web search | Network policy varies | Search works through DuckDuckGo HTML; Tavily needs a key |
| Ollama | No daemon in CI | Start Ollama, enable the provider, run a chat |

## Behavioural limitations

- **No OS sandbox for shell tools.** `run_command` and `python_run` run as your user.
  Docker/Podman helpers are separate and manual.
- **PDF text extraction is not implemented** (the fetch tool reports it instead of
  pretending). Add a PDF parser if you need it.
- **Embeddings are lexical hashing vectors**, not a neural model. Retrieval is good for
  keyword-adjacent memory, weaker for synonyms.
- **Workflow scheduler is in-process.** Run a single NOVA instance per database.
- **Loop nodes** execute a linear branch per item; nested loops are not supported.
- **Graph editing** is available in the dashboard (React Flow). The desktop app edits the
  JSON definition and runs workflows; it does not embed a node canvas.
- **Agent review step** runs for coding tasks. It reviews artifacts, but it cannot prove
  correctness beyond the checks it actually runs.
- **No database migrations.** Schema changes require a fresh database until Alembic is
  added.
- **macOS** is not a supported automation target; NOVA reports it explicitly.

## Security posture

See [../SECURITY.md](../SECURITY.md). The short version: approvals, path guards, command
blocking and audit are enforced in the backend; isolation from malicious local processes is
not provided.
