"use client";

import { Loader2, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type Person } from "@/lib/api";

const FIELDS = [
  { name: "name", label: "Name", placeholder: "Priya Shah", max: 80 },
  { name: "aliases", label: "Also called", placeholder: "Pri, PS", max: 200 },
  { name: "email", label: "Email (for Jira and Linear)", placeholder: "priya@example.com", max: 200, type: "email" },
  { name: "github", label: "GitHub username", placeholder: "priyashah", max: 40, pattern: "[\\w\\-]*" },
  { name: "slack", label: "Slack member ID", placeholder: "U0123456789", max: 20, pattern: "[UW][A-Z0-9]{6,}" },
] as const;

/** Who a spoken name means in each app. */
export function TeamList() {
  const { busy, perform, report } = useConsole();
  const [people, setPeople] = useState<Person[] | null>(null);
  const [editing, setEditing] = useState<Person | null>(null);

  const load = useCallback(async () => setPeople(await api<Person[]>("people")), []);
  useEffect(() => {
    load().catch(report);
  }, [load, report]);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    void perform("person", async () => {
      await api(editing ? `people/${editing.id}` : "people", editing ? "PUT" : "POST", values);
      form.reset();
      setEditing(null);
      await load();
    });
  }

  const remove = (person: Person) =>
    void perform("person", async () => {
      await api(`people/${person.id}`, "DELETE");
      if (editing?.id === person.id) setEditing(null);
      await load();
      toast.success(`Removed ${person.name}`);
    });

  return (
    <>
      <p className="text-sm leading-relaxed text-ink-3">
        When someone says “assign it to Priya”, this is how OpenMeet knows which account that is. Only names are sent to
        your AI provider.
      </p>
      {!!people?.length && (
        <ul className="divide-y divide-line rounded-xl border border-line">
          {people.map((person) => (
            <li key={person.id} className="flex items-center gap-2 px-3.5 py-2">
              <div className="mr-auto min-w-0">
                <p className="truncate text-sm text-foreground">{person.name}</p>
                <p className="truncate text-xs text-ink-4">
                  {[person.email, person.github && `GitHub ${person.github}`, person.slack && `Slack ${person.slack}`]
                    .filter(Boolean)
                    .join(" · ") || "No accounts yet"}
                </p>
              </div>
              <Button type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Edit ${person.name}`} onClick={() => setEditing(person)}>
                <Pencil className="size-3.5" />
              </Button>
              <Button type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Remove ${person.name}`} onClick={() => remove(person)}>
                <Trash2 className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form key={editing?.id ?? "new"} onSubmit={save} className="flex flex-col gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.map((field) => (
            <label key={field.name} className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
              {field.label}
              <Input
                name={field.name}
                type={"type" in field ? field.type : "text"}
                pattern={"pattern" in field ? field.pattern : undefined}
                required={field.name === "name"}
                maxLength={field.max}
                defaultValue={editing?.[field.name]}
                placeholder={field.placeholder}
                className="h-9 border-line-strong bg-surface-sunken text-sm font-normal text-foreground"
              />
            </label>
          ))}
        </div>
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={!!busy}>
            {busy === "person" && <Loader2 className="animate-spin" />}
            {editing ? "Save changes" : "Add person"}
          </Button>
          {editing && (
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(null)}>
              Cancel
            </Button>
          )}
        </div>
      </form>
    </>
  );
}
