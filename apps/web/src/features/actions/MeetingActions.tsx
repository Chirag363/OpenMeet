"use client";

import { ListChecks } from "lucide-react";
import { useState } from "react";
import { useConsole } from "@/features/console/ConsoleProvider";
import { usePoll } from "@/features/console/usePoll";
import type { Action } from "@/lib/api";
import { ActionCard, ActionRow, isOpen } from "./ActionCard";

/** What this meeting asked OpenMeet to do in other apps. */
export function MeetingActions({ meetingId }: { meetingId: string }) {
  const { settings, feed, report, reloadActions } = useConsole();
  const [actions, setActions] = useState<Action[]>([]);
  const [changed, setChanged] = useState(0);

  usePoll<Action[]>({
    path: settings.database_configured ? `actions?meeting_id=${meetingId}` : null,
    restart: `${feed.version} ${changed}`,
    onData: (data) => {
      setActions(data);
      return feed.connected ? null : 5000;
    },
    onError: report,
  });

  const open = actions.filter(isOpen);
  const decided = actions.filter((action) => !isOpen(action));
  if (!actions.length) return null;
  return (
    <section aria-label="Work from this call" className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 sm:p-6">
      <h3 className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
        <ListChecks className="size-4 text-primary" aria-hidden="true" /> Work from this call
      </h3>
      <div aria-live="polite" className="flex flex-col gap-3 empty:hidden">
        {open.map((action) => (
          <ActionCard
            key={action.id}
            action={action}
            onDone={() => {
              setChanged((count) => count + 1);
              reloadActions();
            }}
          />
        ))}
      </div>
      {decided.length > 0 && (
        <ul className="flex flex-col divide-y divide-line">
          {decided.map((action) => (
            <ActionRow key={action.id} action={action} />
          ))}
        </ul>
      )}
    </section>
  );
}
