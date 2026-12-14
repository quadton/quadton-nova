"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Empty, PageHeader, Panel, Pill } from "@/components/ui";

type Step = { id: string; agent: string; title: string; status: string; output: string };
type Task = {
  id: string;
  title: string;
  status: string;
  intent: string;
  request: string;
  error: string | null;
  created_at: string;
  plan: { title: string; agent: string }[];
};

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selected, setSelected] = useState<Task | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setTasks(await api<Task[]>("tasks?limit=50"));
      setError("");
    } catch (err) {
      setError(String(err));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 8000);
    return () => clearInterval(timer);
  }, [load]);

  async function select(task: Task) {
    setSelected(task);
    try {
      const detail = await api<Task & { steps: Step[] }>(`tasks/${task.id}`);
      setSteps(detail.steps ?? []);
    } catch (err) {
      setError(String(err));
    }
  }

  async function cancel(task: Task) {
    await api(`tasks/${task.id}/cancel`, { method: "POST" }).catch((err) => setError(String(err)));
    load();
  }

  return (
    <div>
      <PageHeader title="Tasks" subtitle="Every task, its plan, steps and result." />
      {error ? <div className="mb-4 text-sm text-[#ef6b6b]">{error}</div> : null}
      <div className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
        <Panel title="Recent">
          {tasks.length === 0 ? (
            <Empty>No tasks recorded yet.</Empty>
          ) : (
            <div className="space-y-2">
              {tasks.map((task) => (
                <button
                  key={task.id}
                  onClick={() => select(task)}
                  className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left ${
                    selected?.id === task.id ? "border-accent" : "border-line hover:border-accent"
                  }`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm">{task.title}</span>
                    <span className="text-[11px] text-muted">
                      {task.intent} · {task.created_at.slice(0, 19).replace("T", " ")}
                    </span>
                  </span>
                  <Pill
                    tone={
                      task.status === "completed" ? "ok" : task.status === "failed" ? "danger" : "warn"
                    }
                  >
                    {task.status}
                  </Pill>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <Panel title={selected ? "Task detail" : "Select a task"}>
          {!selected ? (
            <Empty>Pick a task to inspect its plan and step output.</Empty>
          ) : (
            <div className="space-y-4">
              <div>
                <div className="text-sm font-semibold">{selected.title}</div>
                <div className="mt-1 whitespace-pre-wrap text-xs text-muted">{selected.request}</div>
              </div>
              {selected.plan?.length ? (
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-muted">Plan</div>
                  <ol className="mt-1 list-decimal space-y-1 pl-5 text-xs">
                    {selected.plan.map((step, index) => (
                      <li key={index}>
                        {step.title} <span className="text-muted">({step.agent})</span>
                      </li>
                    ))}
                  </ol>
                </div>
              ) : null}
              <div>
                <div className="text-[11px] uppercase tracking-wider text-muted">Steps</div>
                <div className="mt-2 space-y-2">
                  {steps.length === 0 ? (
                    <div className="text-xs text-muted">No step records.</div>
                  ) : (
                    steps.map((step) => (
                      <div key={step.id} className="rounded-lg border border-line bg-surfaceAlt p-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold">
                            {step.agent}: {step.title}
                          </span>
                          <Pill tone={step.status === "completed" ? "ok" : "danger"}>
                            {step.status}
                          </Pill>
                        </div>
                        {step.output ? (
                          <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-muted">
                            {step.output}
                          </pre>
                        ) : null}
                      </div>
                    ))
                  )}
                </div>
              </div>
              {selected.error ? <div className="text-xs text-[#ef6b6b]">{selected.error}</div> : null}
              {["running", "pending"].includes(selected.status) ? (
                <button
                  onClick={() => cancel(selected)}
                  className="rounded-lg border border-[#6e2f2f] px-3 py-1.5 text-xs text-[#ef6b6b]"
                >
                  Cancel task
                </button>
              ) : null}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
