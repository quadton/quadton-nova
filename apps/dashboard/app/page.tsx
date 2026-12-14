"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Empty, Panel, PageHeader, Pill, Stat } from "@/components/ui";

type Health = { status: string; tools: number; agents: number; providers: number; automation: string };
type Task = { id: string; title: string; status: string; intent: string; created_at: string };
type System = {
  health: string;
  cpu: { percent: number; cores: number };
  memory: { percent: number; used_mb: number; total_mb: number };
  disk: { percent: number } | null;
  summary: string;
};
type Approval = { id: string; tool: string; reason: string; arguments: Record<string, unknown> };
type Event = { type: string; ts: string; data: Record<string, unknown> };

export default function OverviewPage() {
  const [health, setHealth] = useState<Health | null>(null);
  const [system, setSystem] = useState<System | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [events, setEvents] = useState<Event[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [h, s, t, a, activity] = await Promise.all([
        api<Health>("health"),
        api<System>("system"),
        api<Task[]>("tasks?limit=8"),
        api<Approval[]>("approvals"),
        api<{ events: Event[] }>("activity?limit=20"),
      ]);
      setHealth(h);
      setSystem(s);
      setTasks(t);
      setApprovals(a);
      setEvents(activity.events ?? []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, [load]);

  async function resolve(id: string, approved: boolean) {
    await api(`approvals/${id}`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    });
    load();
  }

  return (
    <div>
      <PageHeader
        title="Overview"
        subtitle="Remote view of the NOVA instance on your computer. The desktop app remains the execution host."
      />
      {error ? (
        <div className="mb-5 rounded-lg border border-[#6e2f2f] bg-[#1c1214] p-3 text-sm text-[#ef6b6b]">
          {error}
        </div>
      ) : null}

      <div className="mb-6 flex flex-wrap gap-3">
        <Stat
          label="Connection"
          value={health ? "online" : "unknown"}
          hint={health ? `${health.tools} tools · ${health.agents} agents` : "checking"}
        />
        <Stat
          label="System"
          value={system ? system.health.toUpperCase() : "…"}
          hint={system ? system.summary.slice(0, 70) : ""}
        />
        <Stat
          label="CPU"
          value={system ? `${system.cpu.percent.toFixed(0)}%` : "…"}
          hint={system ? `${system.cpu.cores} cores` : ""}
        />
        <Stat
          label="Memory"
          value={system ? `${system.memory.percent.toFixed(0)}%` : "…"}
          hint={system ? `${system.memory.used_mb.toFixed(0)} MB used` : ""}
        />
      </div>

      {approvals.length > 0 ? (
        <Panel title="Approval requests" className="mb-6">
          <div className="space-y-3">
            {approvals.map((approval) => (
              <div key={approval.id} className="rounded-lg border border-line bg-surfaceAlt p-3">
                <div className="flex items-center justify-between gap-4">
                  <div>
                    <div className="font-mono text-xs text-accent">{approval.tool}</div>
                    <div className="mt-1 text-sm">{approval.reason}</div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => resolve(approval.id, true)}
                      className="rounded-lg bg-accent px-3 py-1.5 text-sm font-semibold text-white"
                    >
                      Approve
                    </button>
                    <button
                      onClick={() => resolve(approval.id, false)}
                      className="rounded-lg border border-[#6e2f2f] px-3 py-1.5 text-sm text-[#ef6b6b]"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Recent tasks">
          {tasks.length === 0 ? (
            <Empty>No tasks yet. Open the assistant and give NOVA a job.</Empty>
          ) : (
            <div className="space-y-2">
              {tasks.map((task) => (
                <Link
                  key={task.id}
                  href="/tasks"
                  className="flex items-center justify-between rounded-lg border border-line px-3 py-2 hover:border-accent"
                >
                  <span className="truncate text-sm">{task.title}</span>
                  <Pill
                    tone={
                      task.status === "completed" ? "ok" : task.status === "failed" ? "danger" : "warn"
                    }
                  >
                    {task.status}
                  </Pill>
                </Link>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="Live events">
          {events.length === 0 ? (
            <Empty>No events yet.</Empty>
          ) : (
            <ul className="space-y-1.5 font-mono text-[11px] text-muted">
              {events.slice(-14).map((event, index) => (
                <li key={`${event.ts}-${index}`} className="truncate">
                  <span className="text-ink">{event.type}</span> · {event.ts.slice(11, 19)}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
