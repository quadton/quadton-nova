import type { ReactNode } from "react";

export function Panel({
  title,
  children,
  className = "",
}: {
  title?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-4 ${className}`}>
      {title ? (
        <div className="mb-3 text-[11px] uppercase tracking-[0.14em] text-muted">{title}</div>
      ) : null}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <header className="mb-6">
      <h1 className="text-2xl font-bold">{title}</h1>
      {subtitle ? <p className="mt-1 max-w-3xl text-sm text-muted">{subtitle}</p> : null}
    </header>
  );
}

export function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Panel className="flex-1">
      <div className="text-[11px] uppercase tracking-[0.14em] text-muted">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint ? <div className="mt-1 text-xs text-muted">{hint}</div> : null}
    </Panel>
  );
}

export function Pill({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) {
  const tones: Record<string, string> = {
    ok: "border-[#2f6e54] text-[#3ecf8e]",
    warn: "border-[#6e5a2f] text-[#e5b567]",
    danger: "border-[#6e2f2f] text-[#ef6b6b]",
    neutral: "border-line text-muted",
    accent: "border-[#33457a] text-accent",
  };
  return (
    <span
      className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] ${tones[tone] ?? tones.neutral}`}
    >
      {children}
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-10 text-center text-sm text-muted">{children}</div>;
}
