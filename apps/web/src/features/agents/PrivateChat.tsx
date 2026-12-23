"use client";

import { Loader2, Lock } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { usePoll } from "@/features/console/usePoll";
import { terminal } from "@/features/meetings/types";
import { api, type Message, type Session } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AgentPicker } from "./AgentPicker";

/** Write to OpenMeet or an agent in the call without anyone there seeing it. */
export function PrivateChat({ session }: { session: Session }) {
  const { settings, feed, report } = useConsole();
  // Its own flag, because a reply can take a while and approvals must keep working.
  const [sending, setSending] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [agent, setAgent] = useState("openmeet");
  const path = `sessions/${session.id}/messages`;
  // After the call only OpenMeet can answer, from the transcript.
  const agents = terminal(session.status) ? [] : session.agents;

  usePoll<Message[]>({
    path,
    restart: String(feed.version),
    onData: (data) => {
      setMessages(data);
      return feed.connected ? null : 5000;
    },
    onError: report,
  });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = String(new FormData(form).get("text")).trim();
    if (!text) return;
    setSending(true);
    try {
      const to = agents.some((item) => item.id === agent) ? agent : "openmeet";
      setMessages(await api<Message[]>(path, "POST", { agent_id: to, text }));
      form.reset();
      report(null);
    } catch (failure) {
      report(failure);
    } finally {
      setSending(false);
    }
  }

  return (
    <details open={messages.length > 0 || undefined} className="rounded-2xl border border-line bg-card">
      <summary className="flex cursor-pointer items-center gap-2 p-5 font-display text-base font-semibold text-foreground sm:px-6">
        <Lock className="size-4 text-primary" aria-hidden="true" /> Private chat
      </summary>
      <div className="flex flex-col gap-4 px-5 pb-5 sm:px-6 sm:pb-6">
        {messages.length > 0 ? (
          <ol aria-live="polite" className="obsidian-scroll flex max-h-72 flex-col-reverse gap-3 overflow-y-auto">
            {messages.toReversed().map((message) => (
              <li
                key={message.id}
                className={cn(
                  "max-w-[85%] rounded-xl px-3.5 py-2.5",
                  message.from_operator ? "self-end bg-primary/10" : "self-start border border-line bg-surface-sunken",
                )}
              >
                <p className="text-xs text-ink-4">{message.from_operator ? `You to ${message.agent}` : message.agent}</p>
                <p className="mt-0.5 text-sm leading-relaxed whitespace-pre-wrap text-foreground [overflow-wrap:anywhere]">
                  {message.text}
                </p>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm leading-relaxed text-ink-3">
            Nobody in the call sees this. Ask OpenMeet “What did I miss?”, or tell an agent what to do.
          </p>
        )}
        <form onSubmit={(event) => void submit(event)} className="flex flex-wrap items-end gap-2">
          {agents.length > 0 && (
            <div className="w-full sm:w-44">
              <AgentPicker label="To" agents={agents} value={agent} onChange={setAgent} />
            </div>
          )}
          <Input
            name="text"
            aria-label="Private message"
            placeholder="What did I miss?"
            maxLength={2000}
            autoComplete="off"
            className="h-9 min-w-0 flex-1 border-line-strong bg-surface-sunken"
          />
          <Button type="submit" disabled={sending || (!settings.ai_configured && !agents.length)} className="h-9 w-20">
            {sending ? <Loader2 className="animate-spin" /> : "Send"}
          </Button>
        </form>
      </div>
    </details>
  );
}
