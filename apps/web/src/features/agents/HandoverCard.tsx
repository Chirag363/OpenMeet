"use client";

import { Loader2, UserRoundCheck } from "lucide-react";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type Session } from "@/lib/api";
import { AgentPicker } from "./AgentPicker";

/** Step out of a live call and let an agent answer questions put to you. */
export function HandoverCard({ session, onChange }: { session: Session; onChange: (session: Session) => void }) {
  const { busy, perform } = useConsole();
  const [agent, setAgent] = useState("openmeet");
  const { handover } = session;
  const path = `sessions/${session.id}/handover`;
  const names = Object.fromEntries(session.agents.map((item) => [item.id, item.name]));

  if (handover) {
    return (
      <section aria-label="Standing in for you" className="flex flex-wrap items-center gap-3 rounded-2xl border border-primary/30 bg-primary/[0.06] p-5">
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
            <UserRoundCheck className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {names[handover.agent_id] ?? "OpenMeet"} is answering for {handover.person}
          </h3>
          <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap text-ink-3">{handover.brief}</p>
          <p className="mt-1 text-xs text-ink-4">
            {handover.approve ? "You approve each answer first." : "It answers without asking you first."}
          </p>
        </div>
        <Button
          type="button"
          disabled={!!busy}
          onClick={() =>
            void perform("handover", async () => {
              onChange(await api<Session>(path, "DELETE"));
              toast.success("You have the floor again");
            })
          }
        >
          {busy === "handover" && <Loader2 className="animate-spin" />}
          I’m back
        </Button>
      </section>
    );
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void perform("handover", async () => {
      onChange(
        await api<Session>(path, "PUT", {
          agent_id: names[agent] ? agent : "openmeet",
          person: String(form.get("person")).trim(),
          brief: String(form.get("brief")).trim(),
          approve: form.has("approve"),
        }),
      );
      toast.success("Handed over. The call is told at the next pause");
    });
  }

  return (
    <details className="group rounded-2xl border border-line bg-card">
      <summary className="flex cursor-pointer items-center gap-2 p-5 font-display text-base font-semibold text-foreground sm:px-6">
        <UserRoundCheck className="size-4 text-primary" aria-hidden="true" /> Step out of this call
      </summary>
      <form onSubmit={submit} className="flex flex-col gap-4 px-5 pb-5 sm:px-6 sm:pb-6">
        <p className="text-sm leading-relaxed text-ink-3">
          When someone asks you something by name, an agent answers for you. The call is told when it starts and stops.
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
            The name people call you
            <Input name="person" required maxLength={40} autoComplete="given-name" className="h-9 border-line-strong bg-surface-sunken text-sm font-normal text-foreground" />
          </label>
          <AgentPicker label="Who answers" agents={session.agents} value={agent} onChange={setAgent} />
        </div>
        <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
          What it may say for you
          <textarea
            name="brief"
            required
            maxLength={2000}
            rows={3}
            placeholder="The release is on Tuesday. The login bug is fixed. I am fine with either name for the feature."
            className="rounded-md border border-line-strong bg-surface-sunken px-3 py-2 text-sm font-normal text-foreground placeholder:text-ink-5 focus-visible:outline-2 focus-visible:outline-primary"
          />
        </label>
        <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-ink-3">
          <input type="checkbox" name="approve" defaultChecked className="mt-0.5 size-3.5 accent-primary" />
          Ask me before each answer. When off, it answers by itself. It is told to stay within what you wrote and to
          agree to nothing for you.
        </label>
        <Button type="submit" disabled={!!busy || session.status !== "listening"} className="self-start">
          {busy === "handover" && <Loader2 className="animate-spin" />}
          Hand over
        </Button>
      </form>
    </details>
  );
}
