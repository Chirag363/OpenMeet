"use client";

import { Bot, Check, Copy, KeyRound, Loader2, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useConsole } from "@/features/console/ConsoleProvider";
import { type Agent, type AgentWithToken, api } from "@/lib/api";
import { RISKS, VISIBILITIES } from "./policy";

const field = "h-10 border-line-strong bg-surface-sunken";

export function AgentsView() {
  const { busy, perform, report } = useConsole();
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [created, setCreated] = useState<AgentWithToken | null>(null);
  const [risk, setRisk] = useState<Agent["risk"]>("draft_write");
  const [visibility, setVisibility] = useState<Agent["visibility"]>("call_shareable");

  const load = useCallback(async () => setAgents(await api<Agent[]>("agents")), []);
  useEffect(() => {
    load().catch(report);
  }, [load, report]);

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    void perform("add", async () => {
      setCreated(await api<AgentWithToken>("agents", "POST", { ...values, risk, visibility }));
      form.reset();
      await load();
    });
  }

  const change = (agent: Agent, values: Partial<Pick<Agent, "risk" | "visibility" | "takes_tasks">>) =>
    void perform("change", async () => {
      const { name, owner, risk, visibility, takes_tasks } = { ...agent, ...values };
      await api(`agents/${agent.id}`, "PUT", { name, owner, risk, visibility, takes_tasks });
      await load();
      toast.success(`Updated ${name}`);
    });

  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[1fr_1.4fr]">
      <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
        <div>
          <h2 className="font-display text-lg font-semibold text-foreground">Add an agent</h2>
          <p className="mt-1 text-sm leading-relaxed text-ink-3">
            It gets its own token, uses the same bot as everyone else, and can only do what you allow here.
          </p>
        </div>
        <form onSubmit={add} className="flex flex-col gap-4">
          <Field id="agent-name" label="Name" hint="People in the call say this name to ask it something.">
            <Input id="agent-name" name="name" required maxLength={40} placeholder="OpenDual" className={field} />
          </Field>
          <Field id="agent-owner" label="Speaks for (optional)" hint="Said aloud before each thing it says.">
            <Input id="agent-owner" name="owner" maxLength={40} placeholder="Your name" className={field} />
          </Field>
          <Choice label="What may it do?" options={RISKS} value={risk} onChange={setRisk} />
          <Choice label="Who may see what it says?" options={VISIBILITIES} value={visibility} onChange={setVisibility} />
          <Button type="submit" disabled={!!busy} className="h-10 self-start">
            {busy === "add" && <Loader2 className="animate-spin" />}
            Add agent
          </Button>
        </form>
      </section>

      <div className="flex flex-col gap-6">
        {created && <Connect created={created} onDone={() => setCreated(null)} />}
        <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
          <h2 className="font-display text-lg font-semibold text-foreground">Your agents</h2>
          {agents === null ? (
            <p role="status" className="text-sm text-ink-3">
              Loading agents…
            </p>
          ) : agents.length === 0 ? (
            <p className="text-sm text-ink-3">None yet. OpenMeet’s own assistant answers until you add one.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line">
              {agents.map((agent) => (
                <li key={agent.id} className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Bot className="size-4 text-primary" aria-hidden="true" />
                    <p className="text-sm font-medium text-foreground">{agent.name}</p>
                    {agent.owner && <p className="text-xs text-ink-3">for {agent.owner}</p>}
                    <p className="mr-auto text-xs text-ink-4">
                      {agent.last_used_at
                        ? `Last connected ${new Date(agent.last_used_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`
                        : "Never connected"}
                    </p>
                    <Confirm
                      title={`Replace the token for ${agent.name}?`}
                      text="The current token stops working at once, and the agent needs the new one."
                      action="Replace token"
                      onConfirm={() =>
                        void perform("token", async () =>
                          setCreated(await api<AgentWithToken>(`agents/${agent.id}/token`, "POST")),
                        )
                      }
                    >
                      <Button type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Replace the token for ${agent.name}`}>
                        <KeyRound className="size-3.5" />
                      </Button>
                    </Confirm>
                    <Confirm
                      title={`Remove ${agent.name}?`}
                      text="Its token stops working at once, and it leaves any call it is in."
                      action="Remove agent"
                      onConfirm={() =>
                        void perform("remove", async () => {
                          await api(`agents/${agent.id}`, "DELETE");
                          setCreated((now) => (now?.agent.id === agent.id ? null : now));
                          await load();
                          toast.success(`Removed ${agent.name}`);
                        })
                      }
                    >
                      <Button type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Remove ${agent.name}`}>
                        <Trash2 className="size-3.5" />
                      </Button>
                    </Confirm>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Choice label="What may it do?" options={RISKS} value={agent.risk} disabled={!!busy} onChange={(risk) => change(agent, { risk })} />
                    <Choice label="Who may see what it says?" options={VISIBILITIES} value={agent.visibility} disabled={!!busy} onChange={(visibility) => change(agent, { visibility })} />
                  </div>
                  {agent.risk !== "read_only" && (
                    <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-ink-3">
                      <input
                        type="checkbox"
                        className="mt-0.5 size-3.5 accent-primary"
                        checked={agent.takes_tasks}
                        disabled={!!busy}
                        onChange={(event) => change(agent, { takes_tasks: event.target.checked })}
                      />
                      Give it work people ask OpenMeet for, such as “file a ticket”. It uses its own tools for that, so
                      its own approval rules apply. When off, OpenMeet drafts the work for you to approve.
                    </label>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

/** Shown once, because only a digest of the token is stored. */
function Connect({ created, onDone }: { created: AgentWithToken; onDone: () => void }) {
  // The API serves this page, except in development.
  const mcp = `${process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : location.origin}/mcp`;
  const claude = `claude mcp add --transport http openmeet ${mcp} --header "Authorization: Bearer ${created.token}"`;
  const json = JSON.stringify(
    { mcpServers: { openmeet: { type: "http", url: mcp, headers: { Authorization: `Bearer ${created.token}` } } } },
    null,
    2,
  );
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-primary/35 bg-primary/[0.07] p-6">
      <div>
        <h2 className="font-display text-lg font-semibold text-foreground">Connect {created.agent.name}</h2>
        <p className="mt-1 text-sm leading-relaxed text-ink-2">
          Copy this now. The token is not shown again. If the agent runs on another machine, replace the address with
          the one it can reach OpenMeet’s API at.
        </p>
      </div>
      <Snippet label="Address" text={mcp} />
      <Snippet label="Token" text={created.token} />
      <p className="text-sm leading-relaxed text-ink-2">
        In OpenDual, open Settings → MCP servers, click OpenMeet, and paste both. Other agents take one of these.
      </p>
      <Snippet label="Claude Code" text={claude} />
      <Snippet label="Other MCP clients" text={json} />
      <Button type="button" variant="outline" size="sm" onClick={onDone} className="self-start border-line-strong bg-card">
        I have copied it
      </Button>
    </section>
  );
}

function Snippet({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-ink-2">{label}</p>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() =>
            navigator.clipboard.writeText(text).then(
              () => {
                setCopied(true);
                setTimeout(() => setCopied(false), 1800);
              },
              () => toast.error("Could not access clipboard"),
            )
          }
        >
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre className="mt-1 max-h-48 overflow-auto rounded-xl border border-line bg-surface-sunken p-3 font-mono text-[11px] leading-relaxed break-all whitespace-pre-wrap text-ink-1">
        {text}
      </pre>
    </div>
  );
}

function Field({ id, label, hint, children }: { id: string; label: string; hint: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-xs font-medium text-ink-2">
        {label}
      </Label>
      {children}
      <p className="text-xs text-ink-4">{hint}</p>
    </div>
  );
}

function Choice<T extends string>({
  label,
  options,
  value,
  disabled,
  onChange,
}: {
  label: string;
  options: { value: T; label: string; hint: string }[];
  value: T;
  disabled?: boolean;
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs font-medium text-ink-2">{label}</p>
      <Select value={value} disabled={disabled} onValueChange={(next) => onChange(next as T)}>
        <SelectTrigger aria-label={label} className={`w-full text-sm ${field}`}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="border-line-strong bg-popover text-foreground">
          <SelectGroup>
            {options.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
      <p className="text-xs text-ink-4">{options.find((option) => option.value === value)?.hint}</p>
    </div>
  );
}

export function Confirm({
  title,
  text,
  action,
  onConfirm,
  children,
}: {
  title: string;
  text: string;
  action: string;
  onConfirm: () => void;
  children: ReactNode;
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>{children}</AlertDialogTrigger>
      <AlertDialogContent className="border-line-strong bg-card text-foreground">
        <AlertDialogHeader>
          <AlertDialogTitle className="font-display">{title}</AlertDialogTitle>
          <AlertDialogDescription className="text-sm text-ink-3">{text}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
            Cancel
          </AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={onConfirm}>
            {action}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
