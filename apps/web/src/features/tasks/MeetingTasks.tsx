"use client";

import { Workflow } from "lucide-react";
import { useState } from "react";
import { useConsole } from "@/features/console/ConsoleProvider";
import { usePoll } from "@/features/console/usePoll";
import type { Task } from "@/lib/api";
import { TaskCard } from "./TaskCard";

/** Background work that this meeting asked for. */
export function MeetingTasks({ meetingId }: { meetingId: string }) {
  const { settings, feed, report, reloadTasks } = useConsole();
  const [tasks, setTasks] = useState<Task[]>([]);
  const [changed, setChanged] = useState(0);

  usePoll<Task[]>({
    path: settings.database_configured ? `tasks?meeting_id=${meetingId}` : null,
    restart: `${feed.version} ${changed}`,
    onData: (data) => {
      setTasks(data);
      return feed.connected ? null : 5000;
    },
    onError: report,
  });

  if (!tasks.length) return null;
  return (
    <section aria-label="In the background" className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 sm:p-6">
      <h3 className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
        <Workflow className="size-4 text-primary" aria-hidden="true" /> In the background
      </h3>
      <div aria-live="polite" className="flex flex-col gap-3">
        {tasks.map((task) => (
          <TaskCard
            key={task.id}
            task={task}
            onDone={() => {
              setChanged((count) => count + 1);
              reloadTasks();
            }}
          />
        ))}
      </div>
    </section>
  );
}
