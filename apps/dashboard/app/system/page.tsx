"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { PageHeader, Panel, Stat } from "@/components/ui";

type Snapshot = {
  health: string;
  summary: string;
  cpu: { percent: number; cores: number };
  memory: { percent: number; used_mb: number; total_mb: number };
  disk: { percent: number; used_gb: number; total_gb: number } | null;
  network: { sent_mb: number; received_mb: number };
  uptime_seconds: number;
  platform: { system: string; release: string; machine: string; python: string };
};
type Process = { pid: number; name: string; cpu: number; memory_mb: number };
type Capabilities = {
  automation: Record<string, unknown>;
  voice: Record<string, unknown>;
  permission_mode: string;
  platform: Record<string, string>;
};

export default function SystemPage() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [processes, setProcesses] = useState<Process[]>([]);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [s, p, c] = await Promise.all([
        api<Snapshot>("system"),
        api<Process[]>("system/processes?limit=12"),
        api<Capabilities>("system/capabilities"),
      ]);
      setSnapshot(s);
      setProcesses(p);
      setCapabilities(c);
      setError("");
    } catch (err) {
      setError(String(err));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 12000);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <div>
      <PageHeader title="System" subtitle="Live resource usage and platform capabilities." />
      {error ? <div className="mb-4 text-sm text-[#ef6b6b]">{error}</div> : null}
      <div className="mb-5 flex flex-wrap gap-3">
        <Stat label="Health" value={snapshot?.health.toUpperCase() ?? "…"} hint={snapshot?.summary.slice(0, 80)} />
        <Stat
          label="CPU"
          value={snapshot ? `${snapshot.cpu.percent.toFixed(0)}%` : "…"}
          hint={snapshot ? `${snapshot.cpu.cores} cores` : ""}
        />
        <Stat
          label="Memory"
          value={snapshot ? `${snapshot.memory.percent.toFixed(0)}%` : "…"}
          hint={snapshot ? `${snapshot.memory.used_mb.toFixed(0)} / ${snapshot.memory.total_mb.toFixed(0)} MB` : ""}
        />
        <Stat
          label="Disk"
          value={snapshot?.disk ? `${snapshot.disk.percent.toFixed(0)}%` : "n/a"}
          hint={snapshot?.disk ? `${snapshot.disk.used_gb.toFixed(1)} / ${snapshot.disk.total_gb.toFixed(1)} GB` : ""}
        />
        <Stat
          label="Uptime"
          value={snapshot ? `${(snapshot.uptime_seconds / 3600).toFixed(1)} h` : "…"}
          hint={snapshot?.platform.system}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Panel title="Top processes">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="pb-2">PID</th>
                <th className="pb-2">Name</th>
                <th className="pb-2 text-right">CPU</th>
                <th className="pb-2 text-right">Memory</th>
              </tr>
            </thead>
            <tbody>
              {processes.map((process) => (
                <tr key={process.pid} className="border-t border-line">
                  <td className="py-1.5 font-mono text-muted">{process.pid}</td>
                  <td className="py-1.5">{process.name}</td>
                  <td className="py-1.5 text-right">{process.cpu.toFixed(1)}%</td>
                  <td className="py-1.5 text-right">{process.memory_mb.toFixed(0)} MB</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Platform capabilities">
          <pre className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-muted">
            {JSON.stringify(capabilities, null, 2)}
          </pre>
        </Panel>
      </div>
    </div>
  );
}
