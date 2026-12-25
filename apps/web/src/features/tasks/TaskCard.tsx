"use client";

import { ArrowUpRight, Bot, Loader2, Lock } from "lucide-react";
import Link from "next/link";
import type { FormEvent, ReactNode } from "react";
import { toast } from "sonner";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { meetingPage } from "@/features/meetings/useSelectedMeeting";
import { api, type Task } from "@/lib/api";
import { cn } from "@/lib/utils";

const STATUSES: Record<Task["status"], string> = {
  queued: "Waiting its turn",
  running: "Working",
  waiting: "Has a question",
  review: "Ready for you to check",
  done: "Done",
  failed: "Did not work",
  stopped: "Stopped",
};
const NOTES: Record<Task["log"][number]["kind"], string> = {
  progress: "",
  question: "Asked: ",
  answer: "Answer: ",
  change: "Change: ",
  approved: "",
};

const time = (value: string) => new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
/** The first paragraph is what is said in the call. The rest is detail. */
const split = (result: string) => {
  const [first, ...rest] = result.split(/\n\s*\n/);
  return { first, rest: rest.join("\n\n") };
};

/** One piece of background work, whoever does it, with everything the operator can do about it. */
export function TaskCard({ task, onDone, showMeeting }: { task: Task; onDone: () => void; showMeeting?: boolean }) {
  const { busy, perform } = useConsole();
  const active = ["queued", "running", "waiting"].includes(task.status);
  const needsYou = task.status === "waiting" || task.status === "review";
  const ended = !active && !needsYou;
  const latest = task.log.at(-1);
  const question = task.status === "waiting" ? task.log.findLast((item) => item.kind === "question")?.text : undefined;
  const { first, rest } = split(task.result);
  // An outside agent has forgotten about work it has finished.
  const canChange = active || task.runner !== "agent";

  const act = (action: string, done: string, data?: unknown) =>
    void perform(`task ${action} ${task.id}`, async () => {
      try {
        await api(`tasks/${task.id}/${action}`, "POST", data);
        toast.success(done);
      } finally {
        onDone();
      }
    });

  function change(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = String(new FormData(form).get("text")).trim();
    if (!text) return;
    act("change", "Passed on", { text });
    form.reset();
  }

  const button = (action: string, label: string, done: string, variant: "default" | "outline" = "outline") => (
    <Button
      type="button"
      size="sm"
      variant={variant}
      disabled={!!busy}
      onClick={() => act(action, done)}
      className={variant === "outline" ? "border-line-strong bg-surface-sunken hover:bg-surface-raised" : undefined}
    >
      {busy === `task ${action} ${task.id}` && <Loader2 className="animate-spin" />}
      {label}
    </Button>
  );

  const more = canChange && (
    <form onSubmit={change} className="flex gap-2">
      <Input
        name="text"
        required
        maxLength={4000}
        autoComplete="off"
        aria-label={question ? "Your answer" : "What should change"}
        placeholder={question ? "Your answer" : active ? "Add or change something" : "Ask for something more"}
        className="h-9 min-w-0 flex-1 border-line-strong bg-card text-sm"
      />
      <Button type="submit" size="sm" variant={question ? "default" : "outline"} disabled={!!busy} className={cn("h-9", !question && "border-line-strong bg-card")}>
        Send
      </Button>
    </form>
  );

  return (
    <article
      aria-label={task.title}
      className={cn("flex flex-col gap-3 rounded-xl border p-4", needsYou ? "border-warning/40 bg-warning/10" : "border-line bg-surface-sunken")}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-medium break-words text-foreground">{task.title}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-ink-4">
            <Bot className="size-3.5" aria-hidden="true" />
            {task.agent}
            {task.asked_by && ` · asked by ${task.asked_by}`} · {time(task.created_at)}
            {task.private && (
              <span className="inline-flex items-center gap-1">
                · <Lock className="size-3" aria-hidden="true" /> Only you can see this
              </span>
            )}
          </p>
        </div>
        <StatusPill
          status={task.status}
          tone={needsYou ? "warning" : task.status === "done" ? "neutral" : undefined}
          label={STATUSES[task.status]}
          className="shrink-0"
        />
      </div>

      {question ? (
        <p className="text-sm text-foreground">{question}</p>
      ) : (
        active && latest && <p className="truncate text-xs text-ink-3">{NOTES[latest.kind] + latest.text}</p>
      )}
      {!active && first && (
        <p className={cn("text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]", task.status === "failed" ? "text-danger-ink" : "text-ink-1")}>
          {first}
        </p>
      )}

      {(task.preview || task.link) && (
        <div className="flex flex-wrap gap-4">
          {task.preview && <Out href={task.preview}>Open the preview</Out>}
          {task.link && <Out href={task.link}>{task.runner === "code" ? "Open the pull request" : "Open it"}</Out>}
        </div>
      )}
      {task.drafts > 0 && (
        <p className="text-xs text-warning-ink">
          {task.drafts === 1 ? "One draft waits" : `${task.drafts} drafts wait`} for your approval in{" "}
          <Link href="/console/approvals" className="underline underline-offset-4">
            Approvals
          </Link>
          .
        </p>
      )}

      <details className="text-xs text-ink-3">
        <summary className="cursor-pointer text-ink-4 hover:text-foreground">Details</summary>
        <div className="mt-2 flex flex-col gap-2 leading-relaxed [overflow-wrap:anywhere]">
          {task.request && <p className="whitespace-pre-wrap">{task.request}</p>}
          {task.log.length > 0 && (
            <ol className="obsidian-scroll flex max-h-48 flex-col gap-1 overflow-y-auto border-l border-line-strong pl-3">
              {task.log.map((item, index) => (
                <li key={index}>{NOTES[item.kind] + item.text}</li>
              ))}
            </ol>
          )}
          {rest && <p className="whitespace-pre-wrap text-ink-1">{rest}</p>}
          {ended && more}
          {task.tokens > 0 && <p className="text-ink-4">{task.tokens.toLocaleString()} tokens used</p>}
        </div>
      </details>

      {!ended && more}
      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {task.status === "review" && button("approve", "Publish it", "Approved. It is being published", "default")}
        {(active || task.status === "review") && button("stop", task.status === "review" ? "Dismiss" : "Stop", "Stopped")}
        {(task.status === "failed" || task.status === "stopped") && task.runner !== "agent" && button("retry", "Try again", "Started again")}
        {task.temporary && task.status === "done" && button("keep", "Keep this agent", "Saved. Find it under Your background agents")}
        {showMeeting && task.meeting_id && (
          <Link href={meetingPage(task.meeting_id)} className="ml-auto text-xs text-primary underline-offset-4 hover:underline">
            Open the meeting
          </Link>
        )}
      </div>
    </article>
  );
}

function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 text-sm text-primary underline-offset-4 hover:underline"
    >
      {children}
      <ArrowUpRight className="size-3.5" aria-hidden="true" />
    </a>
  );
}
