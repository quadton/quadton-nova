# Contributing

## Workflow

1. Create a branch: `git checkout -b feature/short-name`.
2. Make a focused change with tests.
3. Run `pytest` and `ruff check nova tests`.
4. Update docs when behaviour changes.
5. Open a pull request with a short description of the problem and the fix.

## Standards

- Python 3.12, type hints on public functions, `ruff` clean.
- Every new tool must declare a `RiskLevel` and guard paths with `ctx.policy.guard_path`.
- Every new agent capability must be a real tool call or a model call; no simulated work.
- Events are part of the API contract: add new event types to `ARCHITECTURE.md`.
- Never commit credentials, tokens, database files or generated build output.

## Security changes

Changes to `nova/security/` need a test that proves the deny path. Do not weaken the
default permission mode or command blocklist to make a feature easier.

## Commit messages

Imperative mood, one sentence: `Add Tavily search provider with fallback to DuckDuckGo`.
