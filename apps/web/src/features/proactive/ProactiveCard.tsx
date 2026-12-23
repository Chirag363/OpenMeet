"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type Proactive } from "@/lib/api";
import { cn } from "@/lib/utils";

const LEVELS: { value: Proactive["level"]; title: string; body: string }[] = [
  { value: "off", title: "Off", body: "It only looks things up when someone asks." },
  { value: "private", title: "Notes for me", body: "What it finds appears here in the console. The call hears nothing." },
  {
    value: "ask",
    title: "Also offer it aloud",
    body: "In a pause it says that it found something, never what. It shares nothing until you approve it here.",
  },
];

/** Whether OpenMeet looks things up without being asked. */
export function ProactiveCard() {
  const { busy, perform, report } = useConsole();
  const [status, setStatus] = useState<Proactive | null>(null);

  useEffect(() => {
    api<Proactive>("proactive").then(setStatus, report);
  }, [report]);

  if (!status) return null;
  return (
    <>
      <p className="text-sm leading-relaxed text-ink-3">
        When the topic of a call changes, OpenMeet can look in your connected apps, your read-only tools, and the
        attached knowledge base for something that helps. This uses your AI provider during the call.
      </p>
      <fieldset disabled={!!busy} className="flex flex-col gap-2">
        <legend className="sr-only">Notice things by itself</legend>
        {LEVELS.map((level) => (
          <label
            key={level.value}
            className={cn(
              "flex cursor-pointer items-start gap-3 rounded-xl border p-3.5 transition-colors",
              status.level === level.value ? "border-primary/40 bg-primary/[0.06]" : "border-line bg-surface-sunken hover:border-line-strong",
            )}
          >
            <input
              type="radio"
              name="proactive"
              className="mt-0.5 size-4 accent-primary"
              checked={status.level === level.value}
              onChange={() =>
                void perform("proactive", async () => {
                  setStatus(await api<Proactive>("proactive", "PUT", { level: level.value }));
                  toast.success("Saved");
                })
              }
            />
            <span>
              <span className="block text-sm font-medium text-foreground">{level.title}</span>
              <span className="mt-0.5 block text-xs leading-relaxed text-ink-3">{level.body}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <p className="text-xs leading-relaxed text-ink-4">
        {status.notes
          ? `So far: ${status.notes} ${status.notes === 1 ? "note" : "notes"}, ${status.shared} shared in a call, ${status.dismissed} dismissed. `
          : ""}
        To see what it would have found in a past call, open that meeting.
      </p>
    </>
  );
}
