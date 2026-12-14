"use client";

import { useCallback, useEffect, useState } from "react";
import ReactFlow, {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "reactflow";
import { api } from "@/lib/api";
import { Empty, PageHeader, Panel, Pill } from "@/components/ui";

type NodeData = { label: string; type: string; config: Record<string, unknown> };
type FlowNode = Node<NodeData>;

type Workflow = {
  id: string;
  name: string;
  version: number;
  enabled: boolean;
  definition: { nodes: Record<string, unknown>[]; edges: Record<string, unknown>[] };
};

type Catalogue = { nodes: { type: string; label: string; kind: string }[]; tools: string[] };
type RunLog = {
  node_id: string;
  label: string;
  status: string;
  error?: string;
  output?: unknown;
  duration_ms?: number;
};
type Run = { id: string; status: string; logs: RunLog[]; error?: string | null };

const NODE_TYPES = { nova: NovaNode };

function NovaNode({ data, selected }: NodeProps<NodeData>) {
  const tone =
    data.type.startsWith("trigger")
      ? "border-[#2f6e54]"
      : data.type.startsWith("logic")
        ? "border-[#6e5a2f]"
        : "border-[#33457a]";
  return (
    <div
      className={`min-w-[180px] rounded-lg border bg-surface px-3 py-2 shadow-lg ${tone} ${
        selected ? "ring-1 ring-accent" : ""
      }`}
    >
      <Handle type="target" position={Position.Left} className="!bg-accent" />
      <div className="text-[10px] uppercase tracking-[0.14em] text-muted">{data.type}</div>
      <div className="mt-0.5 text-sm font-semibold">{data.label}</div>
      <Handle type="source" position={Position.Right} className="!bg-accent" />
    </div>
  );
}

const INITIAL_NODES: FlowNode[] = [
  {
    id: "start",
    type: "nova",
    position: { x: 60, y: 140 },
    data: { label: "Manual trigger", type: "trigger.manual", config: {} },
  },
];

export default function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState("New workflow");
  const [nodes, setNodes, onNodesChange] = useNodesState<NodeData>(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [configText, setConfigText] = useState("{}");
  const [run, setRun] = useState<Run | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [list, cataloguePayload] = await Promise.all([
        api<Workflow[]>("workflows"),
        api<Catalogue>("workflows/catalogue"),
      ]);
      setWorkflows(list);
      setCatalogue(cataloguePayload);
    } catch (err) {
      setMessage(String(err));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const onConnect = useCallback(
    (connection: Connection) =>
      setEdges((current) =>
        addEdge({ ...connection, id: `e-${Date.now()}`, type: "smoothstep" }, current),
      ),
    [setEdges],
  );

  async function openWorkflow(id: string) {
    try {
      const workflow = await api<Workflow>(`workflows/${id}`);
      setSelectedId(workflow.id);
      setName(workflow.name);
      setNodes(
        (workflow.definition.nodes ?? []).map((raw) => {
          const node = raw as { id: string; type: string; label?: string; config?: Record<string, unknown>; position?: { x: number; y: number } };
          return {
            id: node.id,
            type: "nova",
            position: node.position ?? { x: 80, y: 100 },
            data: { label: node.label || node.type, type: node.type, config: node.config ?? {} },
          };
        }),
      );
      setEdges(
        (workflow.definition.edges ?? []).map((raw, index) => {
          const edge = raw as { id?: string; source: string; target: string; when?: string | null };
          return {
            id: edge.id ?? `e-${index}`,
            source: edge.source,
            target: edge.target,
            type: "smoothstep",
            data: { when: edge.when ?? null },
          };
        }),
      );
      setSelectedNode(null);
      setRun(null);
      setMessage("");
    } catch (err) {
      setMessage(String(err));
    }
  }

  function buildDefinition() {
    return {
      nodes: nodes.map((node) => ({
        id: node.id,
        type: node.data.type,
        label: node.data.label,
        config: node.data.config,
        position: node.position,
      })),
      edges: edges.map((edge) => ({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        when: (edge.data as { when?: string | null } | undefined)?.when ?? null,
      })),
    };
  }

  async function save(): Promise<string | null> {
    setBusy(true);
    setMessage("");
    try {
      const payload = { name: name || "Untitled workflow", definition: buildDefinition(), enabled: true };
      const saved = selectedId
        ? await api<Workflow>(`workflows/${selectedId}`, {
            method: "PUT",
            body: JSON.stringify(payload),
          })
        : await api<Workflow>("workflows", { method: "POST", body: JSON.stringify(payload) });
      setSelectedId(saved.id);
      setName(saved.name);
      await load();
      setMessage(`Saved ${saved.name} (v${saved.version}).`);
      return saved.id;
    } catch (err) {
      setMessage(String(err));
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function saveAndRun() {
    const id = await save();
    if (!id) return;
    setBusy(true);
    try {
      setRun(await api<Run>(`workflows/${id}/run`, { method: "POST" }));
    } catch (err) {
      setMessage(String(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeWorkflow() {
    if (!selectedId) return;
    await api(`workflows/${selectedId}`, { method: "DELETE" }).catch((err) => setMessage(String(err)));
    setSelectedId(null);
    setName("New workflow");
    setNodes(INITIAL_NODES);
    setEdges([]);
    setRun(null);
    await load();
  }

  function addNode(type: string, label: string) {
    const id = `n${Date.now().toString(36)}`;
    const defaults: Record<string, Record<string, unknown>> = {
      "action.ai_prompt": { prompt: "" },
      "action.notify": { message: "" },
      "action.file_write": { path: "", content: "" },
      "action.file_read": { path: "" },
      "action.file_search": { directory: "", pattern: "*" },
      "action.web_search": { query: "" },
      "action.http_request": { url: "", method: "GET" },
      "action.agent": { agent: "assistant", task: "" },
      "action.tool": { tool: "fs_list", arguments: { path: "." } },
      "logic.condition": { expression: "" },
      "logic.delay": { seconds: 1 },
      "logic.loop": { items: [], max_iterations: 25 },
      "trigger.schedule": { interval_seconds: 3600 },
    };
    setNodes((current) => [
      ...current,
      {
        id,
        type: "nova",
        position: { x: 140 + (current.length % 4) * 230, y: 320 + Math.floor(current.length / 4) * 120 },
        data: { label, type, config: defaults[type] ?? {} },
      },
    ]);
  }

  function selectNode(node: FlowNode) {
    setSelectedNode(node.id);
    setConfigText(JSON.stringify(node.data.config ?? {}, null, 2));
  }

  function applyConfig() {
    if (!selectedNode) return;
    try {
      const config = JSON.parse(configText);
      setNodes((current) =>
        current.map((node) =>
          node.id === selectedNode ? { ...node, data: { ...node.data, config } } : node,
        ),
      );
      setMessage("Node configuration updated.");
    } catch (err) {
      setMessage(`Invalid JSON: ${String(err)}`);
    }
  }

  function deleteNode() {
    if (!selectedNode) return;
    setNodes((current) => current.filter((node) => node.id !== selectedNode));
    setEdges((current) => current.filter((edge) => edge.source !== selectedNode && edge.target !== selectedNode));
    setSelectedNode(null);
  }

  return (
    <div>
      <PageHeader
        title="Workflows"
        subtitle="The visual editor is independent of the engine: it saves a validated graph that the backend executes."
      />
      {message ? <div className="mb-3 text-xs text-accent">{message}</div> : null}

      <div className="grid gap-4 xl:grid-cols-[260px_1fr_320px]">
        <div className="space-y-4">
          <Panel title="Saved workflows">
            {workflows.length === 0 ? (
              <Empty>No workflows yet.</Empty>
            ) : (
              <div className="space-y-1.5">
                {workflows.map((workflow) => (
                  <button
                    key={workflow.id}
                    onClick={() => openWorkflow(workflow.id)}
                    className={`block w-full rounded-lg border px-2.5 py-2 text-left text-xs ${
                      selectedId === workflow.id
                        ? "border-accent bg-[#1b2540]"
                        : "border-line hover:border-accent"
                    }`}
                  >
                    <span className="block truncate">{workflow.name}</span>
                    <span className="text-[10px] text-muted">v{workflow.version}</span>
                  </button>
                ))}
              </div>
            )}
          </Panel>
          <Panel title="Node palette">
            <div className="max-h-72 space-y-1 overflow-auto">
              {(catalogue?.nodes ?? []).map((node) => (
                <button
                  key={node.type}
                  onClick={() => addNode(node.type, node.label)}
                  className="block w-full rounded-lg border border-line px-2.5 py-1.5 text-left text-[11px] hover:border-accent"
                >
                  <span className="block">{node.label}</span>
                  <span className="font-mono text-[10px] text-muted">{node.type}</span>
                </button>
              ))}
            </div>
          </Panel>
        </div>

        <Panel title="Canvas" className="min-h-[520px]">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="min-w-[200px] flex-1 rounded-lg border border-line bg-surfaceAlt px-2.5 py-1.5 text-xs outline-none focus:border-accent"
            />
            <button
              onClick={save}
              disabled={busy}
              className="rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
            >
              Save
            </button>
            <button
              onClick={saveAndRun}
              disabled={busy}
              className="rounded-lg border border-line px-3 py-1.5 text-xs hover:border-accent disabled:opacity-40"
            >
              Save & run
            </button>
            <button
              onClick={removeWorkflow}
              disabled={!selectedId}
              className="rounded-lg border border-[#6e2f2f] px-3 py-1.5 text-xs text-[#ef6b6b] disabled:opacity-40"
            >
              Delete
            </button>
          </div>
          <div className="h-[440px] overflow-hidden rounded-lg border border-line">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={NODE_TYPES}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_event, node) => selectNode(node as FlowNode)}
              fitView
            >
              <Background color="#242a33" gap={20} />
              <MiniMap pannable zoomable className="!bg-surface" />
              <Controls />
            </ReactFlow>
          </div>
        </Panel>

        <div className="space-y-4">
          <Panel title="Node configuration">
            {!selectedNode ? (
              <div className="text-xs text-muted">Select a node to edit its JSON config.</div>
            ) : (
              <div className="space-y-2">
                <textarea
                  value={configText}
                  onChange={(event) => setConfigText(event.target.value)}
                  rows={10}
                  className="w-full rounded-lg border border-line bg-surfaceAlt p-2 font-mono text-[11px] outline-none focus:border-accent"
                />
                <div className="flex gap-2">
                  <button
                    onClick={applyConfig}
                    className="flex-1 rounded-lg bg-accent px-2 py-1.5 text-xs font-semibold text-white"
                  >
                    Apply
                  </button>
                  <button
                    onClick={deleteNode}
                    className="rounded-lg border border-[#6e2f2f] px-2 py-1.5 text-xs text-[#ef6b6b]"
                  >
                    Delete node
                  </button>
                </div>
                <div className="text-[10px] text-muted">
                  Condition edges can use a <code>when</code> label of true/false.
                </div>
              </div>
            )}
          </Panel>

          <Panel title="Last run">
            {!run ? (
              <div className="text-xs text-muted">No run in this session.</div>
            ) : (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <Pill tone={run.status === "succeeded" ? "ok" : "danger"}>{run.status}</Pill>
                  <span className="font-mono text-[10px] text-muted">{run.id.slice(0, 8)}</span>
                </div>
                <div className="max-h-64 space-y-1.5 overflow-auto">
                  {run.logs.map((entry, index) => (
                    <div key={index} className="rounded border border-line p-2 text-[10px]">
                      <div className="flex items-center justify-between">
                        <span className="font-mono">{entry.label}</span>
                        <span className={entry.status === "succeeded" ? "text-[#3ecf8e]" : "text-[#ef6b6b]"}>
                          {entry.status}
                        </span>
                      </div>
                      {entry.error ? <div className="mt-1 text-[#ef6b6b]">{entry.error}</div> : null}
                      {entry.output ? (
                        <pre className="mt-1 max-h-20 overflow-auto whitespace-pre-wrap text-muted">
                          {String(entry.output).slice(0, 300)}
                        </pre>
                      ) : null}
                    </div>
                  ))}
                </div>
                {run.error ? <div className="text-[11px] text-[#ef6b6b]">{run.error}</div> : null}
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
