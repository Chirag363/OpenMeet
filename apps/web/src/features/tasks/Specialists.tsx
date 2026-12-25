"use client";

import { Copy, Loader2, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Confirm } from "@/features/agents/AgentsView";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type Crew, type Specialist } from "@/lib/api";

const TOOLS: { id: string; label: string }[] = [
  { id: "web", label: "Search the web" },
  { id: "documents", label: "Search the meeting’s documents" },
  { id: "apps", label: "Read your connected apps" },
  { id: "issues", label: "Draft tickets" },
  { id: "messages", label: "Draft Slack messages" },
  { id: "servers", label: "Your own MCP tools, as you rated them" },
];
const field = "border-line-strong bg-surface-sunken text-sm font-normal text-foreground";
const NEW: Omit<Specialist, "id"> = {
  kind: "tools", name: "", purpose: "", instructions: "", tools: [], repository: "", minutes: 10, max_tokens: 300_000, enabled: true,
};

/** Whom OpenMeet can give longer work to. They start as templates, and all of it can be changed. */
export function Specialists() {
  const { busy, perform, report } = useConsole();
  const [crew, setCrew] = useState<Crew | null>(null);
  const [draft, setDraft] = useState<Omit<Specialist, "id"> | null>(null);

  const load = useCallback(async () => setCrew(await api<Crew>("specialists")), []);
  useEffect(() => {
    load().catch(report);
  }, [load, report]);

  const act = (done: string, operation: () => Promise<unknown>) =>
    void perform("specialist", async () => {
      await operation();
      await load();
      toast.success(done);
    });
  const save = (old: Specialist, values: Partial<Specialist>, done: string) => {
    const { id, kind: _, ...fields } = { ...old, ...values };
    act(done, () => api(`specialists/${id}`, "PUT", fields));
  };

  if (!crew) return null;
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-md">
          <h2 className="font-display text-lg font-semibold text-foreground">Your background agents</h2>
          <p className="mt-1 text-sm leading-relaxed text-ink-3">
            OpenMeet picks one by its purpose. Each can only use the tools you tick, and only what you allowed during
            calls in{" "}
            <Link href="/console/connectors" className="text-primary underline-offset-4 hover:underline">
              Connectors
            </Link>
            .
          </p>
        </div>
        <Button type="button" size="sm" variant="outline" onClick={() => setDraft(NEW)} className="border-line-strong bg-surface-sunken">
          <Plus className="size-3.5" /> New agent
        </Button>
      </div>

      {draft && (
        <div className="rounded-xl border border-primary/35 bg-primary/[0.06] p-4">
          <Editor
            key={draft.name}
            specialist={draft}
            busy={!!busy}
            action="Add it"
            onCancel={() => setDraft(null)}
            onSave={(values) =>
              act(`Added ${values.name}`, async () => {
                await api("specialists", "POST", { ...draft, ...values });
                setDraft(null);
              })
            }
          />
        </div>
      )}

      <ul className="flex flex-col divide-y divide-line">
        {crew.specialists.map((item) => (
          <li key={item.id} className="flex items-start gap-3 py-4 first:pt-0 last:pb-0">
            <input
              type="checkbox"
              aria-label={`Use ${item.name}`}
              className="mt-1 size-4 shrink-0 accent-primary"
              checked={item.enabled}
              disabled={!!busy}
              onChange={(event) => save(item, { enabled: event.target.checked }, event.target.checked ? `${item.name} is on` : `${item.name} is off`)}
            />
            <details className="min-w-0 flex-1">
              <summary className="cursor-pointer">
                <span className="text-sm font-medium text-foreground">{item.name}</span>
                <span className="mt-0.5 block text-xs leading-relaxed text-ink-3">{item.purpose}</span>
                {item.kind === "code" && item.enabled && !(crew.coder_ready && item.repository) && (
                  <span className="mt-1 block text-xs text-warning-ink">
                    {crew.coder_ready ? "Choose a repository to use it." : "Needs the coding service. See “Coding service” in docs/operations.md."}
                  </span>
                )}
              </summary>
              <div className="mt-4">
                <Editor
                  key={JSON.stringify(item)}
                  specialist={item}
                  busy={!!busy}
                  action="Save"
                  onSave={(values) => save(item, values, `Saved ${values.name}`)}
                />
              </div>
            </details>
            {item.kind !== "temporary" && (
              <div className="flex shrink-0">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Copy ${item.name}`}
                  onClick={() => {
                    const { id: _, ...fields } = item;
                    setDraft({ ...fields, name: `${item.name} 2`.slice(0, 40) });
                  }}
                >
                  <Copy className="size-3.5" />
                </Button>
                <Confirm
                  title={`Remove ${item.name}?`}
                  text="Work it has already started goes on."
                  action="Remove agent"
                  onConfirm={() => act(`Removed ${item.name}`, () => api(`specialists/${item.id}`, "DELETE"))}
                >
                  <Button type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Remove ${item.name}`}>
                    <Trash2 className="size-3.5" />
                  </Button>
                </Confirm>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

type Values = Pick<Specialist, "name" | "purpose" | "instructions" | "tools" | "repository" | "minutes" | "max_tokens">;

function Editor({ specialist, busy, action, onSave, onCancel }: {
  specialist: Omit<Specialist, "id">;
  busy: boolean;
  action: string;
  onSave: (values: Values) => void;
  onCancel?: () => void;
}) {
  const label = "flex flex-col gap-1.5 text-xs font-medium text-ink-2";
  const area = `field-sizing-content max-h-72 min-h-20 w-full rounded-md border px-3 py-2 leading-relaxed outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 ${field}`;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "").trim();
    onSave({
      name: text("name"), purpose: text("purpose"), instructions: text("instructions"), repository: text("repository"),
      tools: data.getAll("tools").map(String), minutes: Number(text("minutes")),
      max_tokens: data.has("max_tokens") ? Number(text("max_tokens")) : specialist.max_tokens,
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3.5">
      <label className={label}>
        Name
        <Input name="name" defaultValue={specialist.name} required maxLength={40} placeholder="Sales" className={`h-9 ${field}`} />
      </label>
      <label className={label}>
        What it is for
        <Input name="purpose" defaultValue={specialist.purpose} required maxLength={200} placeholder="Looks up customers and deals" className={`h-9 ${field}`} />
      </label>
      <label className={label}>
        Instructions
        <textarea name="instructions" defaultValue={specialist.instructions} required maxLength={4000} className={area} />
      </label>
      {specialist.kind === "code" ? (
        <label className={label}>
          GitHub repository
          <Input name="repository" defaultValue={specialist.repository} maxLength={200} pattern="[\w.\-]+/[\w.\-]+" title="owner/name" placeholder="owner/name" className={`h-9 ${field}`} />
        </label>
      ) : (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-xs font-medium text-ink-2">Tools</legend>
          {TOOLS.map((tool) => (
            <label key={tool.id} className="flex items-center gap-2.5 text-sm text-ink-1">
              <input type="checkbox" name="tools" value={tool.id} defaultChecked={specialist.tools.includes(tool.id)} className="size-3.5 accent-primary" />
              {tool.label}
            </label>
          ))}
        </fieldset>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={label}>
          Stop after (minutes)
          <Input name="minutes" type="number" min={1} max={120} required defaultValue={specialist.minutes} className={`h-9 ${field}`} />
        </label>
        {specialist.kind !== "code" && (
          <label className={label}>
            Stop after (tokens)
            <Input name="max_tokens" type="number" min={10_000} max={5_000_000} step={10_000} required defaultValue={specialist.max_tokens} className={`h-9 ${field}`} />
          </label>
        )}
      </div>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />}
          {action}
        </Button>
        {onCancel && (
          <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}
