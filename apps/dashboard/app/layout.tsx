import type { Metadata } from "next";
import "reactflow/dist/style.css";
import "./globals.css";
import { Sidebar } from "@/components/sidebar";

export const metadata: Metadata = {
  title: "QUADTON NOVA",
  description: "Remote dashboard for the NOVA personal AI operating environment",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-bg text-ink antialiased">
        <div className="flex min-h-screen">
          <Sidebar />
          <main className="flex-1 min-w-0 px-8 py-7">{children}</main>
        </div>
      </body>
    </html>
  );
}
