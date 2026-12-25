"use client";

import { Loader2, Search } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { MeetingToggle } from "@/features/connectors/ConnectorsView";
import { useConsole } from "@/features/console/ConsoleProvider";
import { usePoll } from "@/features/console/usePoll";
import { api, type Outcome, type Outcomes } from "@/lib/api";
import { cn } from "@/lib/utils";
import { OutcomeCard } from "./OutcomeCard";

const KINDS: Record<Outcome["kind"], { label: string; empty: string }> = {
  commitment: { label: "Commitments", empty: "Nobody has promised anything yet." },
  decision: { label: "Decisions", empty: "No decisions yet." },
  question: { label: "Open questions", empty: "No open questions." },
  risk: { label: "Risks", empty: "Nobody has pointed out a risk." },
};

/** What still stands across all meetings. */
export function OutcomesView() {
  const { busy, perform, report } = useConsole();
  const [data, setData] = useState<Outcomes | null>(null);
  const [kind, setKind] = useState<Outcome["kind"]>("commitment");
  const [search, setSearch] = useState("");
  const [changed, setChanged] = useState(0);
  const query = search.trim();
  const reload = () => setChanged((count) => count + 1);

  usePoll<Outcomes>({
    path: `outcomes?q=${encodeURIComponent(query)}`,
    restart: String(changed),
    onData: (latest) => {
      setData(latest);
      return 30_000;
    },
    onError: report,
  });

  if (!data) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-ink-3">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" /> Loading…
      </p>
    );
  }
  const waits = (item: Outcome) => item.status === "open";
  const shown = data.items.filter((item) => item.kind === kind).sort((a, b) => Number(waits(b)) - Number(waits(a)));

  return (
    <div className="flex max-w-4xl flex-col gap-5">
      <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 sm:p-6">
        <p className="text-sm leading-relaxed text-ink-3">
          OpenMeet writes these down after each meeting and compares them with the ones before. Link a commitment to its
          ticket or pull request, and it shows as finished once that is done.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {(Object.keys(KINDS) as Outcome["kind"][]).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={kind === name}
              onClick={() => setKind(name)}
              className={cn(
                "rounded-lg border px-3 py-1.5 text-sm transition-colors",
                kind === name
                  ? "border-primary/35 bg-primary/10 text-primary"
                  : "border-line-strong bg-surface-sunken text-ink-3 hover:text-foreground",
              )}
            >
              {KINDS[name].label}{" "}
              <span className="tabular-nums">{data.items.filter((item) => item.kind === name && waits(item)).length}</span>
            </button>
          ))}
          <div className="relative min-w-48 flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-ink-5" aria-hidden="true" />
            <Input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search, such as pricing"
              aria-label="Search all meetings"
              className="h-9 border-line-strong bg-surface-sunken pl-9 text-sm"
            />
          </div>
        </div>
        <div aria-live="polite" className="flex flex-col gap-3">
          {shown.map((item) => (
            <OutcomeCard key={item.id} item={item} tools={data} onDone={reload} />
          ))}
          {shown.length === 0 && (
            <p className="text-sm text-ink-3">{query ? `Nothing here matches “${query}”.` : KINDS[kind].empty}</p>
          )}
        </div>
      </section>
      <MeetingToggle
        title="Talk about past meetings without asking me"
        checked={data.everyone}
        disabled={!!busy}
        onChange={(on) =>
          void perform("past", async () => {
            await api("settings", "PUT", { past_everyone: on });
            reload();
            toast.success("Saved");
          })
        }
        warning="Anyone in a call can ask what was decided before. Unless this is on, you see the answer first and choose whether it is said, because people in this call may not have been in that one."
      />
    </div>
  );
}
