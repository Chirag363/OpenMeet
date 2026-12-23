"use client";

import { ArrowUpRight, Loader2 } from "lucide-react";
import Link from "next/link";
import type { FormEvent } from "react";
import { toast } from "sonner";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { meetingPage } from "@/features/meetings/useSelectedMeeting";
import { type Action, api } from "@/lib/api";

const APPS: Record<string, string> = { linear: "Linear", jira: "Jira", github: "GitHub", slack: "Slack" };
const PLACES: Record<string, string> = { linear: "Team", jira: "Project", github: "Repository" };
const ACCOUNTS: Record<string, string> = { linear: "Assignee email", jira: "Assignee email", github: "Assignee username" };
const STATUSES: Record<Action["status"], string> = {
  awaiting_approval: "Waiting for you",
  running: "Working on it",
  done: "Done",
  failed: "Did not work",
  unconfirmed: "Check if it went through",
  rejected: "Dismissed",
};

const field = "border-line-strong bg-surface-sunken";
export const isOpen = (action: Action) => ["awaiting_approval", "failed", "unconfirmed"].includes(action.status);

function heading(action: Action) {
  if (action.kind === "tool") return `${action.agent} wants to run ${action.fields.tool} on ${action.app}`;
  const app = APPS[action.app];
  return action.kind === "issue" ? `${action.agent} wants to create a ${app} issue` : `${action.agent} wants to send a ${app} message`;
}

const summary = (action: Action) => action.fields.title || action.fields.text || `${action.app}: ${action.fields.tool}`;

/** A draft the operator can edit and run. What is sent is what these fields show. */
export function ActionCard({ action, onDone, showMeeting }: { action: Action; onDone: () => void; showMeeting?: boolean }) {
  const { busy, perform } = useConsole();
  const { fields } = action;
  const name = `action ${action.id}`;
  const again = action.status !== "awaiting_approval";

  function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const edited = Object.fromEntries(new FormData(event.currentTarget));
    void perform(name, async () => {
      try {
        const ended = await api<Action>(`actions/${action.id}/approve`, "POST", { fields: { ...fields, ...edited } });
        if (ended.status === "done") toast.success(ended.kind === "tool" ? "Done" : `Done ${ended.result}`.trim());
        else toast.error(ended.result || STATUSES[ended.status]);
      } finally {
        onDone();
      }
    });
  }

  const reject = () =>
    void perform("reject", async () => {
      await api(`actions/${action.id}/reject`, "POST");
      onDone();
      toast.success("Dismissed");
    });

  const input = (key: string, label: string, options: { required?: boolean; max: number }) => (
    <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
      {label}
      <Input
        name={key}
        defaultValue={fields[key]}
        required={options.required}
        maxLength={options.max}
        className={`h-9 text-sm font-normal text-foreground ${field}`}
      />
    </label>
  );
  const area = (key: string, label: string, options: { required?: boolean; max: number }) => (
    <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
      {label}
      <textarea
        name={key}
        defaultValue={fields[key]}
        required={options.required}
        maxLength={options.max}
        className={`field-sizing-content max-h-72 min-h-16 w-full rounded-md border px-3 py-2 text-sm leading-relaxed font-normal text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 ${field}`}
      />
    </label>
  );

  return (
    <form
      onSubmit={approve}
      aria-label={heading(action)}
      className="flex flex-col gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium text-foreground">{heading(action)}</p>
        {again && <StatusPill status={action.status} label={STATUSES[action.status]} />}
      </div>
      {action.question && <p className="text-xs text-ink-3">Someone asked: “{action.question}”</p>}

      {action.kind === "issue" && (
        <>
          {input("title", "Title", { required: true, max: 250 })}
          {area("description", "Description", { max: 10_000 })}
          <div className="grid gap-3 sm:grid-cols-2">
            {input("place", PLACES[action.app], { required: true, max: 200 })}
            {input("assignee", ACCOUNTS[action.app], { max: 200 })}
            {action.app === "jira" && input("type", "Issue type", { required: true, max: 60 })}
          </div>
        </>
      )}
      {action.kind === "message" && (
        <>
          {input("to", "To (a #channel or a member ID)", { required: true, max: 200 })}
          {area("text", "Message", { required: true, max: 4000 })}
        </>
      )}
      {action.kind === "tool" && (
        <pre className="max-h-72 overflow-auto rounded-lg border border-line bg-surface-sunken p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-ink-1">
          {fields.arguments}
        </pre>
      )}

      {action.note && <p className="text-xs text-warning-ink">{action.note}</p>}
      {again && action.result && <p className="text-xs text-danger-ink">{action.result}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={!!busy}>
          {busy === name && <Loader2 className="animate-spin" />}
          {again ? "Try again" : action.kind === "issue" ? "Create it" : action.kind === "message" ? "Send it" : "Run it"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={!!busy}
          onClick={reject}
          className="border-line-strong bg-surface-sunken hover:bg-surface-raised"
        >
          Dismiss
        </Button>
        {showMeeting && action.meeting_id && (
          <Link href={meetingPage(action.meeting_id)} className="ml-auto text-xs text-primary underline-offset-4 hover:underline">
            Open the meeting
          </Link>
        )}
      </div>
    </form>
  );
}

/** One line for something already decided. */
export function ActionRow({ action }: { action: Action }) {
  return (
    <li className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="truncate text-sm text-foreground">{summary(action)}</p>
        <p className="mt-0.5 text-xs text-ink-4">
          {APPS[action.app] ?? action.app} ·{" "}
          {new Date(action.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
        </p>
        {action.kind === "tool" && action.status === "done" && action.result && (
          <p className="mt-1 line-clamp-3 text-xs break-words text-ink-3">{action.result}</p>
        )}
      </div>
      {action.status === "done" && action.link ? (
        <a
          href={action.link}
          target="_blank"
          rel="noreferrer"
          className="inline-flex shrink-0 items-center gap-1 text-sm text-primary underline-offset-4 hover:underline"
        >
          {action.kind === "issue" && action.result ? action.result : "Open"}
          <ArrowUpRight className="size-3.5" aria-hidden="true" />
        </a>
      ) : (
        <StatusPill
          status={action.status}
          tone={action.status === "done" ? "neutral" : undefined}
          label={action.kind === "issue" && action.status === "done" && action.result ? action.result : STATUSES[action.status]}
          className="shrink-0"
        />
      )}
    </li>
  );
}
