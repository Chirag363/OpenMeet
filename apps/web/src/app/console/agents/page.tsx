"use client";

import { AgentsView } from "@/features/agents/AgentsView";
import { useConsole } from "@/features/console/ConsoleProvider";

export default function AgentsPage() {
  const { settings } = useConsole();
  if (!settings.database_configured) {
    return (
      <section className="rounded-2xl border border-line bg-card p-8">
        <h2 className="font-display text-xl font-semibold text-foreground">Agents need a database</h2>
        <p className="mt-2 max-w-lg text-sm text-ink-3">
          Set <code className="font-mono text-xs">OPENMEET_DATABASE_URL</code> in your server configuration to connect
          agents.
        </p>
      </section>
    );
  }
  return <AgentsView />;
}
