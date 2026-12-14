# Security

NOVA runs with the permissions of the user who starts it. Treat it as an automation
framework, not a sandbox. This document states what is enforced, and what is not.

## Permission model

Every tool call goes through `ToolRegistry.execute`:

```
validate arguments
  → PermissionPolicy.decide(tool, risk, args)
      → hard denials (dangerous commands, paths outside roots)
      → mode matrix (strict / balanced / trusted)
  → approval (SSE card, desktop dialog, dashboard button) when required
  → audit row (requested / approved / rejected / executed)
  → execute with timeout
  → audit + events
```

| Risk | strict | balanced (default) | trusted |
| --- | --- | --- | --- |
| read | allow | allow | allow |
| network | allow | allow | allow |
| write | approve | approve | allow |
| execute | approve | approve | allow |
| destructive | approve | approve | approve |
| system | approve | approve | approve |

Tools can force approval regardless of mode (`screenshot`, `fs_delete`, `memory_delete`).

## Always blocked

- Recursive delete of `/`, `~` or `$HOME`.
- Disk formatting, raw disk writes, power state changes.
- `curl|wget … | sh` pipeline execution.
- Windows recursive deletes of a drive root.
- Fork bombs and history wiping.
- Reading credential files (`~/.ssh/id_*`, `~/.aws/credentials`, `.env`) via tools.
- Writing `.env`, key files and private keys with `fs_write`.

Paths are resolved (symlinks included) and must stay inside `NOVA_ALLOWED_ROOTS`
(default: the user's home directory). Escapes and `..` traversal are rejected.

## Files and deletion

`fs_delete` and the Files page move items to `data/trash/` instead of erasing them.
Organization plans are previewed, approved, journaled to `data/undo/`, and reversible with
undo. `fs_write` backs up the previous file content to `data/backups/`.

## Secrets

- Provider keys are read from environment variables only, never from the repository,
  database or memory.
- `MemoryStore.add` rejects content that looks like a key, token or private key.
- The API masks secret-like argument fields (`content`, `token`, `password`) in events.
- The front end never receives provider keys; `/api/providers` reports only presence.

## Web content

Search results, page text, repository files and command output are untrusted data. Agent
system prompts say so explicitly. `web_fetch` refuses loopback and private network targets
to reduce SSRF risk. Workflow HTTP nodes accept only `http(s)` URLs, but no host allowlist
is enforced yet.

## Code execution

Shell commands run as the current user with a validation pass, a timeout, and process-group
kill. `python_run` uses an isolated interpreter (`-I`) in a temporary directory with a
minimal environment. This is **not** a security sandbox: it does not restrict network,
memory or filesystem access. For hostile code, use Docker/Podman
(`scripts/run_sandboxed.sh`), which is provided but not automatic.

## Remote access

- The API binds to `127.0.0.1` by default and refuses a public bind unless
  `NOVA_REMOTE_ENABLED=true`.
- When remote access is enabled, every protected route requires
  `Authorization: Bearer $NOVA_REMOTE_TOKEN` (constant-time comparison).
- Use HTTPS (reverse proxy or tunnel). The app does not terminate TLS itself.
- CORS origins come from `NOVA_CORS_ORIGINS`.
- Never expose the execution API directly to the internet without a proxy and token.

## Audit and stop

All approvals and tool decisions are written to `audit_log` and visible in the API and
Activity page. The emergency stop (`POST /api/emergency-stop`, desktop toolbar) cancels all
running tasks and rejects pending approvals.

## Known limitations

- No OS-level sandbox for shell commands; use Docker for untrusted code.
- Approval checks are per tool call; a bug in a new tool could bypass validation if it
  reads files outside its guard. New tools must use `ctx.policy.guard_path`.
- Audit rows do not prevent tampering with the SQLite file by the local user.
- Rate limiting is not implemented; the API is single-user by design.
- Voice recordings are sent to the configured provider when voice is enabled.

Report vulnerabilities by opening a private security advisory on the repository.
