"use client";

import { TasksView } from "@/features/tasks/TasksView";
import { useConsole } from "@/features/console/ConsoleProvider";

export default function TasksPage() {
  const { settings } = useConsole();
  if (!settings.database_configured) {
    return (
      <section className="rounded-2xl border border-line bg-card p-8">
        <h2 className="font-display text-xl font-semibold text-foreground">Background work needs a database</h2>
        <p className="mt-2 max-w-lg text-sm text-ink-3">
          Set <code className="font-mono text-xs">OPENMEET_DATABASE_URL</code> in your server configuration to let
          OpenMeet work in the background.
        </p>
      </section>
    );
  }
  return <TasksView />;
}
