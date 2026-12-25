"use client";

import { useConsole } from "@/features/console/ConsoleProvider";
import { OutcomesView } from "@/features/outcomes/OutcomesView";

export default function DecisionsPage() {
  const { settings } = useConsole();
  if (!settings.database_configured) {
    return (
      <section className="rounded-2xl border border-line bg-card p-8">
        <h2 className="font-display text-xl font-semibold text-foreground">Decisions need a database</h2>
        <p className="mt-2 max-w-lg text-sm text-ink-3">
          Set <code className="font-mono text-xs">OPENMEET_DATABASE_URL</code> in your server configuration to keep
          decisions and commitments from your meetings.
        </p>
      </section>
    );
  }
  return <OutcomesView />;
}
