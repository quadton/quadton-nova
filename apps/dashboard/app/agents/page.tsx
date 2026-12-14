"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Empty, PageHeader, Panel, Pill } from "@/components/ui";

type Agent = {
  name: string;
  title: string;
  description: string;
  capabilities: string[];
  tools: string[];
  configured_model: string | null;
};

type Tool = { name: string; description: string; risk: string };

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [tools, setTools] = useState<Tool[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api<Agent[]>("agents"), api<Tool[]>("tools")])
      .then(([agentRows, toolRows]) => {
        setAgents(agentRows);
        setTools(toolRows);
      })
      .catch((err) => setError(String(err)));
  }, []);

  return (
    <div>
      <PageHeader
        title="Agents"
        subtitle="Specialists share one tool registry, one permission policy and one event stream."
      />
      {error ? <div className="mb-4 text-sm text-[#ef6b6b]">{error}</div> : null}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {agents.map((agent) => (
          <Panel key={agent.name} title={agent.name}>
            <div className="text-sm font-semibold">{agent.title}</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">{agent.description}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {agent.capabilities.map((capability) => (
                <Pill key={capability}>{capability}</Pill>
              ))}
            </div>
            <div className="mt-3 text-[11px] text-muted">
              {agent.tools.length} tools · {agent.configured_model ?? "default model"}
            </div>
          </Panel>
        ))}
      </div>

      <Panel title="Tool registry" className="mt-6">
        {tools.length === 0 ? (
          <Empty>No tools reported.</Empty>
        ) : (
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {tools.map((tool) => (
              <div key={tool.name} className="rounded-lg border border-line p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[11px] text-ink">{tool.name}</span>
                  <Pill tone={tool.risk === "read" ? "neutral" : tool.risk === "destructive" ? "danger" : "warn"}>
                    {tool.risk}
                  </Pill>
                </div>
                <div className="mt-1 line-clamp-2 text-[11px] text-muted">{tool.description}</div>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
