"use client";

import { Globe, Lightbulb, Loader2, Plug, RefreshCw, Users, Wrench } from "lucide-react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { SecretField } from "@/components/SecretField";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ProactiveCard } from "@/features/proactive/ProactiveCard";
import { api, type Connectors, type PrivateAnswer } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Places } from "./Places";
import { TeamList } from "./TeamList";
import { ToolServers } from "./ToolServers";

const message = (failure: unknown) => (failure instanceof Error ? failure.message : "The request did not finish.");

export function ConnectorsView({ aiConfigured, hasDatabase }: { aiConfigured: boolean; hasDatabase: boolean }) {
  const [data, setData] = useState<Connectors | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [revealed, setRevealed] = useState("");
  const [answer, setAnswer] = useState<PrivateAnswer | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<Connectors>("connectors"));
      setError("");
    } catch (failure) {
      setError(message(failure));
    }
  }, []);

  useEffect(() => {
    void load();
    // Connecting an account happens in another tab, so refresh when the operator comes back.
    const onFocus = () => void load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  async function run(name: string, work: () => Promise<void>) {
    setBusy(name);
    try {
      await work();
    } catch (failure) {
      toast.error(message(failure));
    } finally {
      setBusy("");
    }
  }

  const save = (name: string, values: Record<string, unknown>) =>
    run(name, async () => {
      await api("settings", "PUT", values);
      await load();
    });

  function saveKey(event: FormEvent<HTMLFormElement>, name: string) {
    event.preventDefault();
    const form = event.currentTarget;
    const key = String(new FormData(form).get(name) || "").trim();
    if (!key) return;
    void save(name, { [name]: key }).then(() => form.reset());
  }

  if (!data) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-ink-3">
        {error || (
          <>
            <Loader2 className="size-4 animate-spin" aria-hidden="true" /> Loading connectors…
          </>
        )}
      </p>
    );
  }

  const { treg, composio } = data;
  const enabled = composio.apps.filter((app) => app.enabled).map((app) => app.id);
  const ready = treg.configured || composio.apps.some((app) => app.enabled && app.connected);

  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[1.2fr_1fr]">
      <div className="flex flex-col gap-6">
        <Card icon={<Plug className="size-4" />} title="Your apps" by="Composio" ok={composio.configured}>
          <p className="text-sm leading-relaxed text-ink-3">
            Let OpenMeet look things up in your email, calendar, and work tools. It changes nothing without your approval.
            Get a key from{" "}
            <ExternalLink href="https://dashboard.composio.dev">dashboard.composio.dev</ExternalLink>.
          </p>
          {keyForm("composio_key", "composio", "Composio API key", composio.configured)}
          {composio.error && <p className="text-xs text-danger-ink">{composio.error}</p>}
          {composio.configured && (
            <>
              <ul className="divide-y divide-line rounded-xl border border-line">
                {composio.apps.map((app) => (
                  <li key={app.id} className="flex min-h-13 items-center justify-between gap-3 px-3.5 py-2">
                    <label className="flex cursor-pointer items-center gap-3 text-sm text-foreground">
                      <input
                        type="checkbox"
                        className="size-4 accent-primary"
                        checked={app.enabled}
                        disabled={!!busy}
                        onChange={() =>
                          void save("apps", {
                            composio_apps: (app.enabled
                              ? enabled.filter((id) => id !== app.id)
                              : [...enabled, app.id]
                            ).join(","),
                          })
                        }
                      />
                      {app.label}
                    </label>
                    {app.enabled &&
                      (app.connected ? (
                        <StatusPill status="operational" label="Connected" />
                      ) : (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={!!busy}
                          onClick={() => {
                            // Open the tab during the click, or the browser blocks it as a popup.
                            const tab = window.open("", "_blank");
                            void run(app.id, async () => {
                              try {
                                const { url } = await api<{ url: string }>(`connectors/link/${app.id}`, "POST", {
                                  callback_url: `${window.location.origin}/console/connectors`,
                                });
                                if (tab) {
                                  tab.opener = null;
                                  tab.location.href = url;
                                } else window.location.href = url;
                              } catch (failure) {
                                tab?.close();
                                throw failure;
                              }
                            });
                          }}
                          className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
                        >
                          {busy === app.id && <Loader2 className="animate-spin" />}
                          Connect account
                        </Button>
                      ))}
                  </li>
                ))}
              </ul>
              {hasDatabase && (
                <Places
                  key={JSON.stringify([composio.places, enabled])}
                  composio={composio}
                  busy={busy}
                  onSave={(values) => void save("places", values)}
                />
              )}
              <MeetingToggle
                checked={composio.in_meetings}
                disabled={!!busy}
                onChange={(on) => void save("composio_in_meetings", { composio_in_meetings: on })}
                warning="Anyone in the call can then ask about your email, calendar, and files. You see each answer first and choose whether it is said aloud."
              />
              {composio.in_meetings && (
                <MeetingToggle
                  title="Say answers without asking me"
                  checked={composio.everyone}
                  disabled={!!busy}
                  onChange={(on) => void save("composio_everyone", { composio_everyone: on })}
                  warning="Everyone in the call hears what is found in your accounts, whoever asked. A name in the call does not prove who is speaking."
                />
              )}
            </>
          )}
        </Card>

        <Card icon={<Globe className="size-4" />} title="Web search" by="Treg" ok={treg.configured}>
          <p className="text-sm leading-relaxed text-ink-3">
            Answer questions about news and current facts. Each search is billed to your Treg balance, capped at $0.01.
            Get a token from <ExternalLink href="https://treg.to">treg.to</ExternalLink>.
          </p>
          {keyForm("treg_key", "treg", "Treg token", treg.configured)}
          {treg.configured && (
            <MeetingToggle
              checked={treg.in_meetings}
              disabled={!!busy}
              onChange={(on) => void save("treg_in_meetings", { treg_in_meetings: on })}
              warning="Anyone in the call can then trigger a search on your balance."
            />
          )}
        </Card>
      </div>

      <div className="flex flex-col gap-6">
      <Card title="Try it here first" ok={ready}>
        <p className="text-sm leading-relaxed text-ink-3">
          Ask a question, or ask for a ticket. This is private and does not need a meeting. Drafts appear in Approvals.
        </p>
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            const question = String(new FormData(event.currentTarget).get("question") || "").trim();
            if (!question) return;
            setAnswer(null);
            void run("ask", async () => setAnswer(await api("connectors/ask", "POST", { question })));
          }}
        >
          <Input
            name="question"
            aria-label="Question"
            placeholder="What is the latest news about Nvidia?"
            maxLength={500}
            className="h-10 flex-1 border-line-strong bg-surface-sunken"
          />
          <Button type="submit" disabled={!!busy || !aiConfigured} className="h-10 w-20">
            {busy === "ask" ? <Loader2 className="animate-spin" /> : "Ask"}
          </Button>
        </form>
        {(!ready || !aiConfigured) && (
          <p className="text-xs text-ink-4">
            {aiConfigured ? "No apps or web search yet, so it answers from your own tools and what it already knows." : "Add an AI provider key in Settings first."}
          </p>
        )}
        <div aria-live="polite">
          {answer && (
            <div className="rounded-xl border border-line bg-surface-sunken p-4">
              <p className="text-sm leading-relaxed text-foreground">{answer.answer}</p>
              <p className="mt-2 text-xs text-ink-4">
                {answer.used.length ? `Looked up in ${answer.used.join(", ")}` : "Answered without looking anything up"}
              </p>
            </div>
          )}
        </div>
        <Button type="button" variant="ghost" size="sm" onClick={() => void load()} className="self-start text-ink-3">
          <RefreshCw data-icon="inline-start" /> Refresh connections
        </Button>
        {error && <p className="text-xs text-danger-ink">{error}</p>}
      </Card>
      <Card icon={<Lightbulb className="size-4" />} title="Notice things by itself" ok>
        <ProactiveCard />
      </Card>
      {hasDatabase && (
        <>
          <Card icon={<Users className="size-4" />} title="Your team" ok>
            <TeamList />
          </Card>
          <Card icon={<Wrench className="size-4" />} title="Your own tools" by="MCP" ok>
            <ToolServers />
          </Card>
        </>
      )}
      </div>
    </div>
  );

  // A plain function, not a component: a component defined here would remount and lose a half-typed key.
  function keyForm(name: string, provider: string, label: string, configured: boolean) {
    return (
      <form onSubmit={(event) => saveKey(event, name)} className="flex flex-col gap-2">
        <SecretField
          name={name}
          label={label}
          placeholder="Paste key"
          configured={configured}
          test={{ provider }}
          revealed={revealed === name}
          onToggle={() => setRevealed(revealed === name ? "" : name)}
        />
        <Button type="submit" disabled={!!busy} className="self-start">
          {busy === name && <Loader2 className="animate-spin" />}
          Save key
        </Button>
      </form>
    );
  }
}

function Card({
  icon,
  title,
  by,
  ok,
  children,
}: {
  icon?: ReactNode;
  title: string;
  by?: string;
  ok: boolean;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
      <div className="flex items-center gap-3">
        {icon && (
          <span
            className={cn(
              "inline-flex size-9 items-center justify-center rounded-xl border",
              ok ? "border-primary/25 bg-primary/10 text-primary" : "border-line-strong bg-fill text-ink-3",
            )}
          >
            {icon}
          </span>
        )}
        <div>
          <h2 className="font-display text-lg font-semibold text-foreground">{title}</h2>
          {by && <p className="text-xs text-ink-4">Through {by}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

export function MeetingToggle({
  title = "Use in meetings",
  checked,
  disabled,
  onChange,
  warning,
}: {
  title?: string;
  checked: boolean;
  disabled: boolean;
  onChange: (on: boolean) => void;
  warning: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-surface-sunken p-3.5">
      <input
        type="checkbox"
        className="mt-0.5 size-4 accent-primary"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>
        <span className="block text-sm font-medium text-foreground">{title}</span>
        <span className="mt-0.5 block text-xs leading-relaxed text-ink-3">{warning}</span>
      </span>
    </label>
  );
}

function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="text-primary underline-offset-4 hover:underline">
      {children}
    </a>
  );
}
