"use client";

import { Bot, Lightbulb, Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useConsole } from "@/features/console/ConsoleProvider";
import { label, terminal } from "@/features/meetings/types";
import { type Agent, type AgentTurn, api, type Session } from "@/lib/api";
import { cn } from "@/lib/utils";

const ASKS: Record<AgentTurn["kind"], string> = {
  say: "wants to say",
  note: "found something",
  offer: "wants to say",
  work: "wants to show on the shared screen",
};
const who = (turn: AgentTurn) => (turn.owner ? `${turn.agent}, for ${turn.owner}` : turn.agent);

/** Who shares the bot in this meeting, what they want to say, and what became of it. */
export function MeetingAgents({ session, onChange }: { session: Session; onChange: (session: Session) => void }) {
  const { settings, busy, perform } = useConsole();
  const [known, setKnown] = useState<Agent[]>([]);
  const active = !terminal(session.status);

  useEffect(() => {
    if (!active || !settings.database_configured) return;
    // Without this list an agent can still join by itself, so a failure here is not worth an error.
    api<Agent[]>("agents").then(setKnown, () => {});
  }, [active, settings.database_configured]);

  const act = (path: string, method: string, done: string) =>
    void perform(path, async () => {
      onChange(await api<Session>(`sessions/${session.id}/${path}`, method));
      toast.success(done);
    });

  const others = known.filter((agent) => !session.agents.some((item) => item.id === agent.id));
  const open = (turn: AgentTurn) => turn.status === "awaiting_approval" || (turn.status === "noted" && active);
  const waiting = session.turns.filter(open);
  const rest = session.turns.filter((turn) => !open(turn)).reverse();
  if (!session.turns.length && !session.agents.length && !(active && others.length)) return null;

  return (
    <section aria-label="Agents" className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center gap-2.5">
        <h3 className="mr-auto flex items-center gap-2 font-display text-base font-semibold text-foreground">
          <Bot className="size-4 text-primary" aria-hidden="true" /> Agents in this call
        </h3>
        {session.agents.map((agent) => (
          <span
            key={agent.id}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line-strong bg-surface-sunken pr-1 pl-3 text-xs text-foreground"
          >
            {agent.name}
            {active && (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                disabled={!!busy}
                aria-label={`Remove ${agent.name} from this call`}
                onClick={() => act(`agents/${agent.id}`, "DELETE", `${agent.name} left the call`)}
                className="size-6"
              >
                <X className="size-3" />
              </Button>
            )}
          </span>
        ))}
        {active && others.length > 0 && (
          <Select
            value=""
            disabled={!!busy}
            onValueChange={(id) => act(`agents/${id}`, "PUT", "The agent can now take part")}
          >
            <SelectTrigger aria-label="Bring in an agent" className="h-8 border-line-strong bg-surface-sunken text-xs">
              <SelectValue placeholder="Bring in an agent" />
            </SelectTrigger>
            <SelectContent className="border-line-strong bg-popover text-foreground">
              <SelectGroup>
                {others.map((agent) => (
                  <SelectItem key={agent.id} value={agent.id}>
                    {agent.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        )}
      </div>

      <div aria-live="polite" className="flex flex-col gap-3 empty:hidden">
        {waiting.map((turn) => (
          <article
            key={turn.id}
            className={cn(
              "rounded-xl border p-4",
              turn.kind === "note" ? "border-primary/30 bg-primary/[0.06]" : "border-warning/40 bg-warning/10",
            )}
          >
            <p className={cn("flex items-center gap-1.5 text-xs font-medium", turn.kind === "note" ? "text-primary" : "text-warning-ink")}>
              {turn.kind === "note" && <Lightbulb className="size-3.5" aria-hidden="true" />}
              {who(turn)} {ASKS[turn.kind]}
              {turn.kind === "note" && ". Only you can see this"}
            </p>
            <TurnText turn={turn} />
            <div className="mt-3 flex gap-2">
              <Button
                type="button"
                size="sm"
                disabled={!!busy || session.status !== "listening"}
                onClick={() =>
                  act(
                    `turns/${turn.id}/approve`, "POST",
                    turn.kind === "work" ? "It is on the shared screen" : "It will be said at the next pause",
                  )
                }
              >
                {busy === `turns/${turn.id}/approve` && <Loader2 className="animate-spin" />}
                {turn.kind === "work" ? "Show it in the call" : "Say it in the call"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!!busy}
                onClick={() => act(`turns/${turn.id}/reject`, "POST", "Dismissed")}
                className="border-line-strong bg-surface-sunken hover:bg-surface-raised"
              >
                Dismiss
              </Button>
            </div>
          </article>
        ))}
      </div>

      {rest.length > 0 && (
        <ul className="obsidian-scroll flex max-h-64 flex-col divide-y divide-line overflow-y-auto">
          {rest.map((turn) => (
            <li key={turn.id} className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <p className="text-xs text-ink-4">{who(turn)}</p>
                <TurnText turn={turn} short={turn.kind === "work"} />
              </div>
              <div className="flex shrink-0 flex-col items-end gap-2">
                <StatusPill status={turn.status} label={label(turn.status)} />
                {turn.status === "on_screen" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={!!busy}
                    onClick={() => act("work", "DELETE", "Taken down")}
                    className="border-line-strong bg-surface-sunken hover:bg-surface-raised"
                  >
                    Take it down
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TurnText({ turn, short = false }: { turn: AgentTurn; short?: boolean }) {
  return (
    <>
      {turn.title && turn.kind !== "offer" && <p className="mt-1 text-sm font-semibold text-foreground">{turn.title}</p>}
      <p className={cn("mt-1 text-sm leading-relaxed whitespace-pre-wrap text-foreground [overflow-wrap:anywhere]", short && "line-clamp-3")}>
        {turn.text}
      </p>
      {turn.question && <p className="mt-1 text-xs text-ink-3">In answer to “{turn.question}”</p>}
      {turn.sources.length > 0 && (
        <p className="mt-1 text-xs text-ink-3">From {turn.sources.map((source) => source.filename).join(", ")}</p>
      )}
    </>
  );
}
