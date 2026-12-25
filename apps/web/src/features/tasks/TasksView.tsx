"use client";

import { useConsole } from "@/features/console/ConsoleProvider";
import { Specialists } from "./Specialists";
import { TaskCard } from "./TaskCard";

export function TasksView() {
  const { tasks, reloadTasks } = useConsole();
  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[1.2fr_1fr]">
      <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
        <div>
          <h2 className="font-display text-lg font-semibold text-foreground">Work in the background</h2>
          <p className="mt-1 text-sm leading-relaxed text-ink-3">
            OpenMeet stays in the call and gives longer work to these agents. Up to three tasks run at once, and they go
            on after the call. Nothing is sent or published until you approve it.
          </p>
        </div>
        <div aria-live="polite" className="flex flex-col gap-3">
          {tasks.map((task) => (
            <TaskCard key={task.id} task={task} onDone={reloadTasks} showMeeting />
          ))}
          {tasks.length === 0 && (
            <p className="text-sm text-ink-3">
              Nothing yet. In a call, say “OpenMeet, compare these three hosts and tell us which is cheapest”.
            </p>
          )}
        </div>
      </section>
      <Specialists />
    </div>
  );
}
