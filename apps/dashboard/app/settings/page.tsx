"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { PageHeader, Panel, Pill } from "@/components/ui";

type Provider = {
  id: string;
  kind: string;
  enabled: boolean;
  has_key: boolean;
  key_env: string | null;
  models: string[];
  requests: number;
  failures: number;
};
type Settings = {
  permission_mode: string;
  default_model: string;
  data_dir: string;
  allowed_roots: string[];
  remote_enabled: boolean;
  voice: { enabled: boolean; stt: string; tts: string };
};

export default function SettingsPage() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [health, setHealth] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");

  async function load() {
    const [settingsPayload, providerPayload] = await Promise.all([
      api<Settings>("settings"),
      api<{ providers: Provider[]; resolve_error: string | null }>("providers"),
    ]);
    setSettings(settingsPayload);
    setProviders(providerPayload.providers);
    setResolveError(providerPayload.resolve_error);
  }

  useEffect(() => {
    load().catch((err) => setMessage(String(err)));
  }, []);

  async function setMode(mode: string) {
    const updated = await api<Settings>("settings", {
      method: "PUT",
      body: JSON.stringify({ permission_mode: mode }),
    });
    setSettings(updated);
    setMessage(`Permission mode set to ${mode}.`);
  }

  async function checkHealth() {
    try {
      const payload = await api<{ providers: { provider: string; ok: boolean; message: string }[] }>(
        "providers/health",
        { method: "POST" },
      );
      setHealth(Object.fromEntries(payload.providers.map((row) => [row.provider, `${row.ok ? "ok" : "fail"} · ${row.message}`])));
    } catch (err) {
      setMessage(String(err));
    }
  }

  return (
    <div>
      <PageHeader
        title="Settings"
        subtitle="API keys live in the environment on the NOVA host. They are never displayed here."
      />
      {message ? <div className="mb-4 text-sm text-accent">{message}</div> : null}
      {resolveError ? (
        <div className="mb-4 rounded-lg border border-[#6e5a2f] bg-[#1c1812] p-3 text-sm text-[#e5b567]">
          {resolveError}
        </div>
      ) : null}

      <Panel title="AI providers" className="mb-5">
        <table className="w-full text-left text-xs">
          <thead className="text-muted">
            <tr>
              <th className="pb-2">Provider</th>
              <th className="pb-2">Enabled</th>
              <th className="pb-2">Key</th>
              <th className="pb-2">Models</th>
              <th className="pb-2 text-right">Requests</th>
              <th className="pb-2 text-right">Health</th>
            </tr>
          </thead>
          <tbody>
            {providers.map((provider) => (
              <tr key={provider.id} className="border-t border-line">
                <td className="py-2 font-mono">{provider.id}</td>
                <td className="py-2">{provider.enabled ? "yes" : "no"}</td>
                <td className="py-2">
                  {provider.has_key ? (
                    <Pill tone="ok">set</Pill>
                  ) : (
                    <Pill tone="warn">{provider.key_env ?? "no key"}</Pill>
                  )}
                </td>
                <td className="py-2 text-muted">{provider.models.length}</td>
                <td className="py-2 text-right">{provider.requests}</td>
                <td className="py-2 text-right text-muted">{health[provider.id] ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <button
          onClick={checkHealth}
          className="mt-3 rounded-lg border border-line px-3 py-1.5 text-xs hover:border-accent"
        >
          Run health checks
        </button>
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Permissions">
          <div className="text-xs text-muted">
            Mutating tools ask for approval. Destructive and system tools always ask.
          </div>
          <div className="mt-3 flex gap-2">
            {["strict", "balanced", "trusted"].map((mode) => (
              <button
                key={mode}
                onClick={() => setMode(mode)}
                className={`rounded-lg border px-3 py-1.5 text-xs ${
                  settings?.permission_mode === mode
                    ? "border-accent bg-[#1b2540] text-ink"
                    : "border-line text-muted hover:border-accent"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </Panel>

        <Panel title="Environment">
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Default model</dt>
              <dd className="font-mono">{settings?.default_model ?? "…"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Data directory</dt>
              <dd className="truncate font-mono">{settings?.data_dir ?? "…"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Allowed roots</dt>
              <dd className="truncate font-mono">{settings?.allowed_roots.join(", ") ?? "…"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Remote access</dt>
              <dd>{settings?.remote_enabled ? "enabled (token required)" : "local only"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Voice</dt>
              <dd>
                {settings?.voice.enabled ? `${settings.voice.stt} / ${settings.voice.tts}` : "disabled"}
              </dd>
            </div>
          </dl>
        </Panel>
      </div>
    </div>
  );
}
