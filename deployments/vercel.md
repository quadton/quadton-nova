# Deploying the NOVA dashboard to Vercel

The dashboard is optional. The desktop app and the local API work without it.

## 1. Make NOVA reachable

The dashboard runs on Vercel; the execution engine stays on your computer. Expose the
API through HTTPS only:

```bash
# On the NOVA machine
export NOVA_REMOTE_ENABLED=true
export NOVA_REMOTE_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
nova serve --host 127.0.0.1 --port 8765

# In a second terminal, a tunnel or reverse proxy (example: cloudflared)
cloudflared tunnel --url http://127.0.0.1:8765
```

Use a tunnel or reverse proxy with TLS and access control. Do not port-forward the API
directly to the internet.

## 2. Import the project in Vercel

- Root directory: `apps/dashboard`
- Framework preset: Next.js
- Build command: `npm run build`
- Install command: `npm install`

Environment variables (Production and Preview):

| Name | Value |
| --- | --- |
| `NOVA_API_URL` | Your HTTPS tunnel URL, e.g. `https://nova.example.com` |
| `NOVA_API_TOKEN` | The same value as `NOVA_REMOTE_TOKEN` |

Both are server-only. The browser calls `/api/nova/*`, which proxies to NOVA and adds
the bearer token server-side. Never use `NEXT_PUBLIC_*` for the token.

## 3. Verify

1. Open the dashboard. The Overview page shows connection, system health and tasks.
2. Click **Run health checks** in Settings.
3. Ask the assistant a question and approve a write action to prove the round trip.

## Limitations

- Vercel serverless functions must not host the execution engine. They only relay HTTP.
- Long streaming responses depend on your Vercel plan and function duration limits.
  For long tasks, use the desktop app.
- The proxy has no user login of its own. Protect the dashboard with Vercel Deployment
  Protection or an auth proxy before sharing it.
