"use client";

import { Loader2 } from "lucide-react";
import type { FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Connectors } from "@/lib/api";

const FIELDS = [
  { app: "linear", name: "linear_team", label: "Linear team", placeholder: "Engineering" },
  { app: "jira", name: "jira_project", label: "Jira project key", placeholder: "ENG", pattern: "\\w*" },
  { app: "jira", name: "jira_issue_type", label: "Jira issue type", placeholder: "Task" },
  { app: "github", name: "github_repo", label: "GitHub repository", placeholder: "acme/web", pattern: "[\\w.\\-]+/[\\w.\\-]+" },
  { app: "slack", name: "slack_channel", label: "Usual Slack channel", placeholder: "#general", pattern: "#?[\\w\\-]+" },
];

/** Where approved work goes. An app without a place is only read from. */
export function Places({
  composio,
  busy,
  onSave,
}: {
  composio: Connectors["composio"];
  busy: string;
  onSave: (values: Record<string, string>) => void;
}) {
  const fields = FIELDS.filter(({ app }) => composio.apps.some((item) => item.id === app && item.enabled));
  if (!fields.length) return null;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSave(Object.fromEntries([...new FormData(event.currentTarget)].map(([name, value]) => [name, String(value).trim()])));
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-xl border border-line bg-surface-sunken p-3.5">
      <div>
        <h3 className="text-sm font-medium text-foreground">Get work done</h3>
        <p className="mt-0.5 text-xs leading-relaxed text-ink-3">
          Say where new tickets and messages go, and people in a call can ask for them. OpenMeet only drafts. You approve
          each one before anything is created. Leave a field empty to turn it off.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map(({ app, name, label, placeholder, pattern }) => (
          <label key={name} className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
            {label}
            <Input
              name={name}
              defaultValue={name === "jira_issue_type" ? composio.jira_issue_type : composio.places[app]}
              placeholder={placeholder}
              pattern={pattern}
              maxLength={100}
              className="h-9 border-line-strong bg-card text-sm font-normal text-foreground"
            />
          </label>
        ))}
      </div>
      <Button type="submit" size="sm" disabled={!!busy} className="self-start">
        {busy === "places" && <Loader2 className="animate-spin" />}
        Save
      </Button>
    </form>
  );
}
