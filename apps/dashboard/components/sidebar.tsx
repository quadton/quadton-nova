"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/assistant", label: "Assistant" },
  { href: "/tasks", label: "Tasks" },
  { href: "/agents", label: "Agents" },
  { href: "/workflows", label: "Workflows" },
  { href: "/system", label: "System" },
  { href: "/settings", label: "Settings" },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="w-56 shrink-0 border-r border-line bg-surface px-4 py-6">
      <div className="mb-8">
        <div className="text-lg font-bold tracking-[0.18em]">QUADTON</div>
        <div className="text-[11px] tracking-[0.3em] text-muted">NOVA</div>
      </div>
      <nav className="flex flex-col gap-1">
        {NAV.map((item) => {
          const active = pathname === item.href;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`rounded-lg px-3 py-2 text-sm transition ${
                active
                  ? "bg-[#1b2540] font-semibold text-ink"
                  : "text-muted hover:bg-surfaceAlt hover:text-ink"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-10 rounded-lg border border-line p-3 text-[11px] leading-relaxed text-muted">
        This dashboard talks to NOVA on your own computer through the server-side proxy.
        The token never reaches the browser.
      </div>
    </aside>
  );
}
