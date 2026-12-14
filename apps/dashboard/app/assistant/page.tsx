"use client";

import { useRef, useState } from "react";
import { api, streamUrl } from "@/lib/api";
import { PageHeader, Panel, Pill } from "@/components/ui";

type Approval = { id: string; tool: string; reason: string };
type ToolLog = { text: string; tone: string };

export default function AssistantPage() {
  const [message, setMessage] = useState("");
  const [answer, setAnswer] = useState("");
  const [status, setStatus] = useState<"idle" | "running" | "done" | "error">("idle");
  const [error, setError] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [logs, setLogs] = useState<ToolLog[]>([]);
  const [approval, setApproval] = useState<Approval | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  async function send() {
    if (!message.trim() || status === "running") return;
    setStatus("running");
    setAnswer("");
    setError("");
    setLogs([]);
    setApproval(null);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await fetch(streamUrl("chat/stream"), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          message,
          conversation_id: conversationId,
        }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error(`HTTP ${response.status}`);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let text = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");
          let eventType = "";
          let data = "";
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) eventType = line.slice(6).trim();
            else if (line.startsWith("data:")) data += line.slice(5).trim();
          }
          if (!eventType || !data) continue;
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(data);
          } catch {
            continue;
          }
          if (eventType === "stream.ready") {
            setTaskId(String(payload.task_id ?? ""));
            if (payload.conversation_id) setConversationId(String(payload.conversation_id));
          } else if (eventType === "assistant.delta") {
            text += String(payload.text ?? "");
            setAnswer(text);
          } else if (eventType === "step.started") {
            setLogs((current) => [
              ...current,
              { text: `▶ ${payload.agent}: ${payload.title}`, tone: "muted" },
            ]);
          } else if (eventType === "tool.requested") {
            setLogs((current) => [
              ...current,
              { text: `⚙ ${payload.tool} (${payload.risk})`, tone: "warn" },
            ]);
          } else if (eventType === "tool.finished") {
            setLogs((current) => [
              ...current,
              {
                text: `${payload.ok ? "✓" : "✗"} ${payload.tool}`,
                tone: payload.ok ? "ok" : "danger",
              },
            ]);
          } else if (eventType === "approval.requested") {
            const request = payload.approval as Approval | undefined;
            if (request) setApproval(request);
          } else if (eventType === "approval.resolved") {
            setApproval(null);
          } else if (eventType === "task.finished") {
            if (payload.status !== "completed") {
              setError(String(payload.error ?? payload.status));
            }
            break;
          }
        }
      }
      setStatus("done");
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setStatus("idle");
      } else {
        setError(err instanceof Error ? err.message : String(err));
        setStatus("error");
      }
    }
  }

  async function stop() {
    if (taskId) {
      await api(`tasks/${taskId}/cancel`, { method: "POST" }).catch(() => undefined);
    }
    abortRef.current?.abort();
  }

  async function resolveApproval(approved: boolean) {
    if (!approval) return;
    await api(`approvals/${approval.id}`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    }).catch((err) => setError(String(err)));
    setApproval(null);
  }

  return (
    <div>
      <PageHeader
        title="Assistant"
        subtitle="Stream a task to NOVA. Mutating tools pause for approval, and the approval appears here."
      />

      {approval ? (
        <Panel title="Approval needed" className="mb-4 border-[#6e5a2f]">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="font-mono text-xs text-accent">{approval.tool}</div>
              <div className="text-sm">{approval.reason}</div>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => resolveApproval(true)}
                className="rounded-lg bg-accent px-3 py-1.5 text-sm font-semibold text-white"
              >
                Approve
              </button>
              <button
                onClick={() => resolveApproval(false)}
                className="rounded-lg border border-[#6e2f2f] px-3 py-1.5 text-sm text-[#ef6b6b]"
              >
                Reject
              </button>
            </div>
          </div>
        </Panel>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[1fr_280px]">
        <Panel className="min-h-[420px]">
          <div className="whitespace-pre-wrap text-sm leading-relaxed">
            {answer || (
              <span className="text-muted">
                Ask NOVA to inspect a repository, organize files, research a topic or run a workflow.
              </span>
            )}
          </div>
          {error ? <div className="mt-4 text-sm text-[#ef6b6b]">{error}</div> : null}
          <div className="mt-4 flex items-center gap-2">
            <Pill tone={status === "running" ? "warn" : status === "error" ? "danger" : "neutral"}>
              {status}
            </Pill>
            {status === "running" ? (
              <button onClick={stop} className="text-xs text-[#ef6b6b]">
                stop
              </button>
            ) : null}
            {conversationId ? (
              <span className="text-[11px] text-muted">conversation {conversationId.slice(0, 8)}</span>
            ) : null}
          </div>
        </Panel>

        <Panel title="Activity">
          {logs.length === 0 ? (
            <div className="text-xs text-muted">No tool activity yet.</div>
          ) : (
            <ul className="space-y-1.5 font-mono text-[11px]">
              {logs.map((log, index) => (
                <li
                  key={index}
                  className={
                    log.tone === "danger"
                      ? "text-[#ef6b6b]"
                      : log.tone === "warn"
                        ? "text-[#e5b567]"
                        : log.tone === "ok"
                          ? "text-[#3ecf8e]"
                          : "text-muted"
                  }
                >
                  {log.text}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel className="mt-5">
        <textarea
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter") send();
          }}
          rows={3}
          placeholder="Ask NOVA to do something… (Ctrl+Enter to send)"
          className="w-full resize-none rounded-lg border border-line bg-surfaceAlt p-3 text-sm outline-none focus:border-accent"
        />
        <div className="mt-3 flex justify-end">
          <button
            onClick={send}
            disabled={status === "running" || !message.trim()}
            className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </Panel>
    </div>
  );
}
