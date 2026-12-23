"use client";

import Link from "next/link";
import { useConsole } from "@/features/console/ConsoleProvider";
import { ActionCard, ActionRow, isOpen } from "./ActionCard";

export function ApprovalsView() {
  const { actions, reloadActions } = useConsole();
  const open = actions.filter(isOpen);
  const decided = actions.filter((action) => !isOpen(action));
  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[1.4fr_1fr]">
      <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
        <div>
          <h2 className="font-display text-lg font-semibold text-foreground">Waiting for you</h2>
          <p className="mt-1 text-sm leading-relaxed text-ink-3">
            Nothing is sent until you approve it. Change anything you like first: what you see is what is sent.
          </p>
        </div>
        <div aria-live="polite" className="flex flex-col gap-4">
          {open.map((action) => (
            <ActionCard key={action.id} action={action} onDone={reloadActions} showMeeting />
          ))}
          {open.length === 0 && (
            <p className="text-sm text-ink-3">
              Nothing to approve. In a call, say “OpenMeet, file a ticket for that”. Choose where tickets and messages go
              in{" "}
              <Link href="/console/connectors" className="text-primary underline-offset-4 hover:underline">
                Connectors
              </Link>
              .
            </p>
          )}
        </div>
      </section>
      <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
        <h2 className="font-display text-lg font-semibold text-foreground">Decided</h2>
        {decided.length === 0 ? (
          <p className="text-sm text-ink-3">What you approve or dismiss appears here.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {decided.map((action) => (
              <ActionRow key={action.id} action={action} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
