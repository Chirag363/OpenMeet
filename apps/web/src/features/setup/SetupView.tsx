"use client";

import { Check, Loader2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";
import { toast } from "sonner";
import { SecretField } from "@/components/SecretField";
import { Button } from "@/components/ui/button";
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
import { usePoll } from "@/features/console/usePoll";
import { ConnectionCheck } from "@/features/settings/ConnectionCheck";
import { type Agent, api, type KeyTestResult, type Settings } from "@/lib/api";
import { cn } from "@/lib/utils";

const MODES = [
  { id: "own", title: "OpenMeet’s assistant", text: "It answers questions in the call and writes the summary." },
  { id: "agent", title: "My own agent", text: "OpenDual, Claude Code, or any MCP client does the thinking." },
  { id: "both", title: "Both", text: "Call either one by its name." },
] as const;

/** From an empty install to a first spoken answer. Each step checks itself with a real request. */
export function SetupView() {
  const { settings, live, report } = useConsole();
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("own");
  const [agents, setAgents] = useState<Agent[]>([]);
  const [failed, setFailed] = useState<Record<string, boolean>>({});
  const withAgent = mode !== "own";
  const connected = agents.filter((agent) => agent.last_used_at);

  usePoll<Agent[]>({
    path: withAgent && settings.database_configured ? "agents" : null,
    onData: (data) => {
      setAgents(data);
      return 5000; // Notices when the agent first connects.
    },
    onError: report,
  });

  const recallReady = settings.recall_configured && !failed.recall;
  const aiReady = !failed.ai && settings.speech_configured && (mode === "agent" || settings.ai_configured);
  const ready = recallReady && aiReady && (!withAgent || connected.length > 0);

  return (
    <ol className="mx-auto flex max-w-2xl flex-col gap-5">
      <Step title="Who should answer?" done>
        <div role="radiogroup" aria-label="Who should answer?" className="grid gap-3 sm:grid-cols-3">
          {MODES.map((item) => (
            <button
              key={item.id}
              type="button"
              role="radio"
              aria-checked={mode === item.id}
              onClick={() => setMode(item.id)}
              className={cn(
                "flex flex-col rounded-xl border p-4 text-left transition-colors",
                mode === item.id ? "border-primary/50 bg-primary/10" : "border-line bg-surface-sunken hover:bg-surface-hover",
              )}
            >
              <p className="text-sm font-medium text-foreground">{item.title}</p>
              <p className="mt-1 text-xs leading-relaxed text-ink-3">{item.text}</p>
            </button>
          ))}
        </div>
      </Step>

      <PublicAddress />

      <Step
        title="Connect Recall.ai"
        done={recallReady}
        text="Recall runs the bot that joins Google Meet and Zoom."
      >
        <KeyForm name="recall" active={live !== null} onTested={(ok) => setFailed((now) => ({ ...now, recall: !ok }))}>
          {(reveal) => <RecallFields settings={settings} {...reveal} />}
        </KeyForm>
      </Step>

      <Step
        title={mode === "agent" ? "Give it a voice" : "Add an AI key"}
        done={aiReady}
        text={
          mode === "agent"
            ? "Your agent writes the answer. This key turns it into speech."
            : "One OpenAI or Gemini key covers answers, voice, and document search. Other providers are in Settings."
        }
      >
        <KeyForm name="ai" active={live !== null} onTested={(ok) => setFailed((now) => ({ ...now, ai: !ok }))}>
          {(reveal) => <AiFields settings={settings} {...reveal} />}
        </KeyForm>
      </Step>

      {withAgent && (
        <Step
          title="Connect your agent"
          done={connected.length > 0}
          text={
            connected.length > 0
              ? `${connected.map((agent) => agent.name).join(", ")} connected.`
              : agents.length > 0
                ? `Waiting for ${agents.map((agent) => agent.name).join(", ")} to connect for the first time.`
                : settings.database_configured
                  ? "Add it, then paste the connection details it gives you into your agent. This step notices when it connects."
                  : "Agents need PostgreSQL. Set OPENMEET_DATABASE_URL on the server first."
          }
        >
          <Button asChild variant="outline" size="sm" className="self-start border-line-strong bg-surface-sunken">
            <Link href="/console/agents">{agents.length > 0 ? "Open Agents" : "Add an agent"}</Link>
          </Button>
        </Step>
      )}

      <Step title="Try it" done={false} text="Check everything once, then send the bot to a call you host.">
        <ConnectionCheck />
        <p className="text-sm leading-relaxed text-ink-3">
          Join the call yourself, let the bot in, wait for <b className="font-medium text-foreground">Listening</b>, and
          say:{" "}
          <q className="text-foreground">
            {mode === "agent" ? (connected[0]?.name ?? "OpenDual") : "OpenMeet"}, can you hear me?
          </q>
        </p>
        {ready ? (
          <Button asChild className="self-start">
            <Link href="/console">Join a call</Link>
          </Button>
        ) : (
          <Button disabled className="self-start">
            Finish the steps above first
          </Button>
        )}
      </Step>
    </ol>
  );
}

function Step({ title, text, done, children }: { title: string; text?: string; done: boolean; children: ReactNode }) {
  return (
    <li className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-6">
      <div>
        <h2 className="flex items-center gap-2 font-display text-base font-semibold text-foreground">
          {title}
          {done && <Check className="size-4 text-primary" aria-label="Done" />}
        </h2>
        {text && <p className="mt-1 text-sm leading-relaxed text-ink-3">{text}</p>}
      </div>
      {children}
    </li>
  );
}

function PublicAddress() {
  const { settings, busy, perform } = useConsole();
  const [result, setResult] = useState<KeyTestResult | null>(null);
  return (
    <Step
      title="Let Recall reach this server"
      done={!!result?.ok}
      text="Recall sends captions to this address and loads the bot’s picture and voice from it."
    >
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 truncate rounded-lg border border-line bg-surface-sunken px-3 py-2.5 font-mono text-xs text-ink-1">
          {settings.public_url}
        </code>
        <Button
          type="button"
          variant="outline"
          disabled={!!busy}
          onClick={() =>
            void perform("address", async () =>
              setResult(await api<KeyTestResult>("settings/test", "POST", { provider: "public_url" })),
            )
          }
          className="h-10 w-20 border-line-strong bg-surface-sunken text-xs"
        >
          {busy === "address" ? <Loader2 className="animate-spin" /> : "Test"}
        </Button>
      </div>
      {result && <Result result={result} />}
    </Step>
  );
}

function Result({ result }: { result: KeyTestResult }) {
  return (
    <p role="status" className={cn("text-xs", result.ok ? "text-primary" : "text-danger-ink")}>
      {result.detail}
    </p>
  );
}

type Reveal = { shown: string; toggle: (name: string) => void };

/** Saves only the fields inside it, then tries the saved key. Everything else on the server stays as it is. */
function KeyForm({
  name,
  active,
  onTested,
  children,
}: {
  name: string;
  active: boolean;
  onTested: (ok: boolean) => void;
  children: (reveal: Reveal) => ReactNode;
}) {
  const { settings, setSettings, busy, perform } = useConsole();
  const [shown, setShown] = useState("");
  const [result, setResult] = useState<KeyTestResult | null>(null);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const provider = "recall_api_key" in values ? "recall" : Object.keys(values)[0].replace("_key", "");
    void perform(name, async () => {
      setResult(null);
      onTested(false); // No tick until the new key has answered.
      setSettings(await api<Settings>("settings", "PUT", values));
      for (const field of form.querySelectorAll<HTMLInputElement>("input[data-secret]")) field.value = "";
      const tested = await api<KeyTestResult>("settings/test", "POST", { provider });
      setResult(tested);
      onTested(tested.ok);
      if (tested.ok) toast.success("Saved and working");
      else toast.warning("Saved, but the key did not work");
    });
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-3">
      {children({ shown, toggle: (field) => setShown((now) => (now === field ? "" : field)) })}
      <Button type="submit" size="sm" disabled={!!busy || active || !settings.can_save} className="self-start">
        {busy === name && <Loader2 className="animate-spin" />}
        Save and test
      </Button>
      {result && <Result result={result} />}
      {!settings.can_save && (
        <p className="text-xs text-warning-ink">Set OPENMEET_ENCRYPTION_KEY on the server to save keys here.</p>
      )}
      {active && <p className="text-xs text-ink-3">End the current call before changing keys.</p>}
    </form>
  );
}

function RecallFields({ settings, shown, toggle }: { settings: Settings } & Reveal) {
  const [region, setRegion] = useState(settings.recall_region);
  return (
    <>
      <Choice
        name="recall_region"
        label="Region"
        value={region}
        onChange={setRegion}
        options={[
          ["us-west-2", "US West (us-west-2)"],
          ["us-east-1", "US East (us-east-1)"],
          ["eu-central-1", "EU Central (eu-central-1)"],
          ["ap-northeast-1", "Japan (ap-northeast-1)"],
        ]}
      />
      <p className="text-xs text-ink-4">
        Get both values from your{" "}
        <a
          href={`https://${region}.recall.ai/dashboard`}
          target="_blank"
          rel="noreferrer"
          className="text-primary underline underline-offset-2"
        >
          Recall dashboard
        </a>
        . The region must match your account.
      </p>
      <SecretField
        name="recall_api_key"
        label="API key"
        placeholder="Paste key"
        configured={settings.recall_configured}
        test={{ provider: "recall", region }}
        revealed={shown === "recall_api_key"}
        onToggle={() => toggle("recall_api_key")}
      />
      <SecretField
        name="recall_webhook_secret"
        label="Webhook signing secret"
        placeholder="whsec_…"
        configured={settings.recall_configured}
        revealed={shown === "recall_webhook_secret"}
        onToggle={() => toggle("recall_webhook_secret")}
      />
    </>
  );
}

function AiFields({ settings, shown, toggle }: { settings: Settings } & Reveal) {
  const options = settings.providers.filter((item) => item.speech);
  const [id, setId] = useState(options.find((item) => item.configured)?.id ?? options[0].id);
  const provider = options.find((item) => item.id === id)!;
  return (
    <>
      <Choice label="Provider" value={id} onChange={setId} options={options.map((item) => [item.id, item.label])} />
      <SecretField
        key={id}
        name={`${id}_key`}
        label={`${provider.label} API key`}
        placeholder="Paste key"
        configured={provider.configured}
        test={{ provider: id }}
        revealed={shown === id}
        onToggle={() => toggle(id)}
      />
    </>
  );
}

function Choice({
  name,
  label,
  value,
  onChange,
  options,
}: {
  name?: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs font-medium text-ink-2">{label}</Label>
      {name && <input type="hidden" name={name} value={value} />}
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger aria-label={label} className="h-10 w-full border-line-strong bg-surface-sunken text-sm">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="border-line-strong bg-popover text-foreground">
          <SelectGroup>
            {options.map(([id, text]) => (
              <SelectItem key={id} value={id}>
                {text}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </div>
  );
}
