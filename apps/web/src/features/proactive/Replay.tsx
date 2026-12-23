"use client";

import { Lightbulb, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { useConsole } from "@/features/console/ConsoleProvider";
import { nameForTime } from "@/features/meetings/types";
import { api, type ProactiveReplay } from "@/lib/api";

/** What OpenMeet would have offered in a finished meeting. */
export function Replay({ meetingId }: { meetingId: string }) {
  const { settings, report } = useConsole();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ProactiveReplay | null>(null);
  async function run() {
    setRunning(true);
    try {
      setResult(await api<ProactiveReplay>(`sessions/${meetingId}/proactive/replay`, "POST"));
      report(null);
    } catch (failure) {
      report(failure);
    } finally {
      setRunning(false);
    }
  }

  const spoken = result?.notes.filter((note) => note.said_at != null) ?? [];
  const interrupting = spoken.filter((note) => note.interrupts).length;

  return (
    <section aria-label="What it would have offered" className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
            <Lightbulb className="size-4 text-primary" aria-hidden="true" /> What would it have offered?
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-ink-3">
            Runs this transcript as if OpenMeet had been looking things up by itself. It searches your apps as they are
            today, saves nothing, and can take a minute or two.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={running || !settings.ai_configured}
          onClick={() => void run()}
          className="border-line-strong bg-surface-sunken hover:bg-surface-raised"
        >
          {running && <Loader2 className="animate-spin" />}
          Try it
        </Button>
      </div>
      <div aria-live="polite" className="flex flex-col gap-3 empty:hidden">
        {result && (
          <p className="text-sm text-foreground">
            {result.notes.length
              ? `${result.notes.length} ${result.notes.length === 1 ? "note" : "notes"}. ${spoken.length} would have been offered aloud, and ${interrupting} of those would have been talked over.`
              : "It would have found nothing to share."}
            {!result.complete && " It stopped at its limit before the end of the meeting."}
          </p>
        )}
        {!!result?.notes.length && (
          <ul className="flex flex-col divide-y divide-line">
            {result.notes.map((note) => (
              <li key={note.at} className="py-3 first:pt-0 last:pb-0">
                <p className="text-xs text-ink-4">
                  <span className="font-mono tabular-nums">{nameForTime(note.at)}</span> · {note.topic} ·{" "}
                  {note.said_at == null ? "kept as a note" : note.interrupts ? "talked over" : "in a pause"}
                </p>
                <p className="mt-1 text-sm leading-relaxed text-foreground">{note.text}</p>
                <p className="mt-1 text-xs text-ink-3">From {note.sources.map((source) => source.filename).join(", ")}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
