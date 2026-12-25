import type { Outcome, Outcomes } from "@/lib/api";
import { OutcomeCard } from "./OutcomeCard";

const GROUPS: [Outcome["kind"], string][] = [
  ["decision", "Decisions"],
  ["commitment", "Commitments"],
  ["question", "Open questions"],
  ["risk", "Risks"],
];

/** What one meeting led to, under its summary. */
export function MeetingOutcomes({ data, onDone }: { data: Outcomes; onDone: () => void }) {
  return (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
      {GROUPS.map(([kind, title]) => {
        const items = data.items.filter((item) => item.kind === kind);
        return (
          items.length > 0 && (
            <section key={kind} aria-label={title} className="flex flex-col gap-3">
              <h4 className="text-sm font-medium text-foreground">{title}</h4>
              {items.map((item) => (
                <OutcomeCard key={item.id} item={item} tools={data} here onDone={onDone} />
              ))}
            </section>
          )
        );
      })}
    </div>
  );
}
