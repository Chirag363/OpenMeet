"use client";

import { ArrowUpRight, Loader2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";
import { toast } from "sonner";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { nameForTime } from "@/features/meetings/types";
import { meetingPage } from "@/features/meetings/useSelectedMeeting";
import { api, type Outcome, type Outcomes } from "@/lib/api";
import { cn } from "@/lib/utils";

const DONE: Record<Outcome["kind"], string> = {
  commitment: "Finished",
  decision: "Settled",
  question: "Settled",
  risk: "Settled",
};
const day = (value: string) => new Date(value).toLocaleDateString([], { dateStyle: "medium" });

/** Who said it, and when, such as "Sam at 3:20 on 24 Dec 2026". */
function Said({ item, here }: { item: Outcome | NonNullable<Outcome["later"]>; here?: boolean }) {
  return (
    <>
      {item.said_by || "Someone"}
      {item.at_seconds !== null && ` at ${nameForTime(item.at_seconds)}`}
      {!here && (
        <>
          {" on "}
          <Link href={meetingPage(item.meeting_id)} className="text-primary underline-offset-4 hover:underline">
            {day(item.met_at)}
          </Link>
        </>
      )}
    </>
  );
}

/** One decision, commitment, question, or risk, with where it came from and what became of it. */
export function OutcomeCard({
  item,
  tools,
  here,
  onDone,
}: {
  item: Outcome;
  tools: Pick<Outcomes, "can_draft" | "can_look">;
  /** Shown on the page of the meeting it was said in. */
  here?: boolean;
  onDone: () => void;
}) {
  const { busy, perform } = useConsole();
  const [correcting, setCorrecting] = useState(false);
  const promise = item.kind === "commitment";
  const done = item.status === "done";
  const open = promise && !done && !item.later;
  const drafted = !!item.action_status && !["done", "rejected"].includes(item.action_status);
  const linked = !!(item.link || item.ticket || item.task);

  const act = (name: string, path: string, said: (result: Outcome) => string, data?: unknown, method = "POST") =>
    void perform(`${name} ${item.id}`, async () => {
      try {
        toast.success(said(await api<Outcome>(`outcomes/${item.id}${path}`, method, data)));
      } finally {
        onDone();
      }
    });

  const button = (name: string, label: string, onClick: () => void) => (
    <Button
      type="button"
      size="sm"
      variant="outline"
      disabled={!!busy}
      onClick={onClick}
      className="border-line-strong bg-card hover:bg-surface-raised"
    >
      {busy === `${name} ${item.id}` && <Loader2 className="animate-spin" />}
      {label}
    </Button>
  );

  function link(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    act("link", "", (result) => result.note || "Linked", { link: String(new FormData(form).get("link")).trim() });
    form.reset();
  }

  function correct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const words = Object.fromEntries([...data].map(([name, value]) => [name, String(value).trim()]));
    act("correct", "", () => {
      setCorrecting(false);
      return "Corrected";
    }, words);
  }

  return (
    <article aria-label={item.text} className="flex flex-col gap-2.5 rounded-xl border border-line bg-surface-sunken p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className={cn("text-sm leading-relaxed [overflow-wrap:anywhere]", item.later ? "text-ink-3" : "font-medium text-foreground")}>
            {item.text}
          </p>
          {(item.owner || item.due) && (
            <p className="mt-0.5 text-xs text-ink-2">
              {[item.owner, item.due && `Due: ${item.due}`].filter(Boolean).join(" · ")}
            </p>
          )}
          <p className="mt-0.5 text-xs text-ink-4">
            {item.topic && `${item.topic} · `}
            <Said item={item} here={here} />
          </p>
        </div>
        {(promise || done) && !item.later && (
          <StatusPill
            status={done ? "ended" : item.status}
            tone="neutral"
            label={done ? DONE[item.kind] : "Open"}
            className="shrink-0"
          />
        )}
      </div>

      {(item.note || linked || drafted) && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-2">
          {item.note}
          {item.closed_in && <Out href={meetingPage(item.closed_in)} inside>Open that meeting</Out>}
          {item.link ? <Out href={item.link}>{item.ticket || "Open the work"}</Out> : item.ticket}
          {!item.link && item.task && <Out href="/console/tasks" inside>{item.task}</Out>}
          {drafted && (
            <Out href="/console/approvals" inside>
              {item.action_status === "awaiting_approval" ? "Approve the ticket" : "See what happened to the ticket"}
            </Out>
          )}
        </p>
      )}

      {item.later && (
        <p className="text-xs leading-relaxed text-ink-2">
          Changed since: {item.later.text} (<Said item={item.later} />)
        </p>
      )}
      {item.earlier.length > 0 && (
        <div className="border-l border-line-strong pl-3 text-xs leading-relaxed text-ink-3">
          <p className="text-ink-4">Before</p>
          <ul className="flex flex-col gap-1">
            {item.earlier.map((before) => (
              <li key={before.id}>
                {before.text} (<Said item={before} />)
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {open && linked && button("check", "Check now", () => act("check", "/check", (result) => result.note || "Checked"))}
        {open && !linked && !drafted && tools.can_look &&
          button("look", busy === `look ${item.id}` ? "Looking in your apps…" : "Find the work", () =>
            act("look", "/look", (result) => result.note || "Found and linked"))}
        {open && !linked && !drafted && tools.can_draft &&
          button("ticket", "Make a ticket", () => act("ticket", "/ticket", () => "Drafted. Approve it under Approvals"))}
        {item.kind !== "decision" && !item.later &&
          button("status", done ? "Open it again" : promise ? "Mark as finished" : "Mark as settled", () =>
            act("status", "", () => (done ? "Open again" : "Marked"), { status: done ? "open" : "done" }))}
      </div>

      <details className="text-xs text-ink-3">
        <summary className="cursor-pointer text-ink-4 hover:text-foreground">Details</summary>
        <div className="mt-2 flex flex-col items-start gap-3">
          {item.quote && <blockquote className="leading-relaxed text-ink-2">“{item.quote}”</blockquote>}
          {open && (
            <form onSubmit={link} className="flex w-full gap-2">
              <Input
                name="link"
                type="url"
                required
                maxLength={500}
                autoComplete="off"
                aria-label="Link to the ticket or pull request"
                placeholder={linked ? "Link something else instead" : "Paste a ticket or pull request link"}
                className="h-9 min-w-0 flex-1 border-line-strong bg-card text-sm"
              />
              <Button type="submit" size="sm" variant="outline" disabled={!!busy} className="h-9 border-line-strong bg-card">
                Link
              </Button>
            </form>
          )}
          {correcting ? (
            <form onSubmit={correct} className="flex w-full flex-col gap-2.5">
              <label className="flex flex-col gap-1.5 font-medium text-ink-2">
                What was meant
                <textarea
                  name="text"
                  defaultValue={item.text}
                  required
                  autoFocus
                  maxLength={500}
                  className="field-sizing-content min-h-16 w-full rounded-md border border-line-strong bg-card px-3 py-2 text-sm leading-relaxed font-normal text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
                />
              </label>
              {promise && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <label className="flex flex-col gap-1.5 font-medium text-ink-2">
                    Who does it
                    <Input name="owner" defaultValue={item.owner} maxLength={100} autoComplete="off" className="h-9 border-line-strong bg-card text-sm font-normal" />
                  </label>
                  <label className="flex flex-col gap-1.5 font-medium text-ink-2">
                    Due
                    <Input name="due" defaultValue={item.due} maxLength={100} autoComplete="off" placeholder="Friday" className="h-9 border-line-strong bg-card text-sm font-normal" />
                  </label>
                </div>
              )}
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={!!busy}>
                  {busy === `correct ${item.id}` && <Loader2 className="animate-spin" />}
                  Save
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setCorrecting(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <button
              type="button"
              disabled={!!busy}
              onClick={() => setCorrecting(true)}
              className="text-ink-4 underline underline-offset-4 hover:text-foreground disabled:opacity-50"
            >
              Correct it
            </button>
          )}
          <button
            type="button"
            disabled={!!busy}
            onClick={() => act("remove", "", () => "Removed", undefined, "DELETE")}
            className="text-ink-4 underline underline-offset-4 hover:text-danger-ink disabled:opacity-50"
          >
            This is wrong, remove it
          </button>
        </div>
      </details>
    </article>
  );
}

function Out({ href, inside, children }: { href: string; inside?: boolean; children: ReactNode }) {
  const style = "inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline";
  if (inside) return <Link href={href} className={style}>{children}</Link>;
  return (
    <a href={href} target="_blank" rel="noreferrer" className={style}>
      {children}
      <ArrowUpRight className="size-3" aria-hidden="true" />
    </a>
  );
}
