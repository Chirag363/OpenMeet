"use client";

import { FormEvent, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  Copy,
  Database,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  ShieldCheck,
  Webhook,
} from "lucide-react";
import { toast } from "sonner";
import SpotlightCard from "@/components/SpotlightCard";
import { StatusPill } from "@/components/StatusPill";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { Separator } from "@/components/ui/separator";
import type { ConnectionCheckResult, Settings } from "@/lib/api";

const WEBHOOK_PATHS = [
  { label: "Lifecycle events", path: "/transport/recall/lifecycle" },
  { label: "Transcript events", path: "/transport/recall/transcript" },
];

export function SettingsView({
  settings,
  busy,
  active,
  checkResult,
  checkedAt,
  onSave,
  onCheck,
}: {
  settings: Settings;
  busy: string;
  active: boolean;
  checkResult: ConnectionCheckResult | null;
  checkedAt: string | null;
  onSave: (event: FormEvent<HTMLFormElement>) => void;
  onCheck: () => void;
}) {
  const [region, setRegion] = useState(settings.recall_region);
  const [showFields, setShowFields] = useState<Record<string, boolean>>({});
  const [copiedPath, setCopiedPath] = useState("");

  function toggleReveal(key: string) {
    setShowFields((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  async function copyWebhook(path: string) {
    try {
      await navigator.clipboard.writeText(path);
      setCopiedPath(path);
      toast.success(`Copied ${path}`);
      setTimeout(() => setCopiedPath(""), 1800);
    } catch {
      toast.error("Could not access clipboard");
    }
  }

  const diagnosticRows = checkResult
    ? [
        { name: "Recall.ai Bot API", ok: checkResult.recall, hint: `Region: ${settings.recall_region}` },
        { name: "OpenAI Chat / Reasoning Model", ok: checkResult.text_model, hint: "Text answers & summaries" },
        { name: "OpenAI Realtime Voice Model", ok: checkResult.speech_model, hint: "Spoken TTS synthesis" },
        ...(checkResult.embedding_model !== undefined
          ? [
              {
                name: "OpenAI Embeddings Model",
                ok: checkResult.embedding_model,
                hint: "pgvector document search",
              },
            ]
          : []),
      ]
    : [];

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1.2fr_1fr]">
      {/* Encrypted Provider Vault */}
      <SpotlightCard
        spotlightColor="var(--primary)"
        intensity={0.11}
        borderGlow={0.45}
        className="rounded-2xl p-6"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex size-9 items-center justify-center rounded-xl border border-primary/25 bg-primary/10 text-primary">
              <KeyRound className="size-4" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-display text-lg font-semibold text-foreground">
                Encrypted Provider Vault
              </h2>
              <p className="text-xs text-ink-4">
                Keys are encrypted with Fernet on disk and never returned to the browser.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <StatusPill
              status={settings.recall_configured ? "operational" : "pending"}
              label={settings.recall_configured ? "Recall Ready" : "Recall Missing"}
            />
            <StatusPill
              status={settings.openai_configured ? "operational" : "pending"}
              label={settings.openai_configured ? "OpenAI Ready" : "OpenAI Missing"}
            />
          </div>
        </div>

        {!settings.can_save && (
          <Alert className="mt-5 border-warning/35 bg-warning/10 text-warning-ink">
            <AlertTriangle className="size-4 text-warning" />
            <AlertTitle className="text-xs font-semibold text-warning-ink-soft">
              Server encryption key missing
            </AlertTitle>
            <AlertDescription className="text-xs text-warning-ink/90">
              Set <code className="font-mono text-[11px]">OPENMEET_ENCRYPTION_KEY</code> in your
              server environment before saving credentials from the console.
            </AlertDescription>
          </Alert>
        )}

        <form onSubmit={onSave} className="mt-6 flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="recall-region" className="text-xs font-medium text-ink-2">
              Recall region
            </Label>
            <input type="hidden" name="recall_region" value={region} />
            <Select value={region} onValueChange={setRegion}>
              <SelectTrigger
                id="recall-region"
                className="h-10 w-full border-line-strong bg-surface-sunken text-sm"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent className="border-line-strong bg-popover text-foreground">
                <SelectGroup>
                  <SelectItem value="us-west-2">US West (us-west-2)</SelectItem>
                  <SelectItem value="us-east-1">US East (us-east-1)</SelectItem>
                  <SelectItem value="eu-central-1">EU Central (eu-central-1)</SelectItem>
                  <SelectItem value="ap-northeast-1">Japan (ap-northeast-1)</SelectItem>
                </SelectGroup>
              </SelectContent>
            </Select>
          </div>

          <SecretField
            id="recall-api-key"
            name="recall_api_key"
            label="Recall API key"
            placeholder="Paste Recall API token"
            revealed={!!showFields.recall_api_key}
            onToggle={() => toggleReveal("recall_api_key")}
          />

          <SecretField
            id="recall-webhook-secret"
            name="recall_webhook_secret"
            label="Recall webhook signing secret"
            placeholder="whsec_…"
            revealed={!!showFields.recall_webhook_secret}
            onToggle={() => toggleReveal("recall_webhook_secret")}
          />

          <SecretField
            id="openai-api-key"
            name="openai_key"
            label="OpenAI API key"
            placeholder="sk-…"
            revealed={!!showFields.openai_key}
            onToggle={() => toggleReveal("openai_key")}
          />

          <div className="mt-2 flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              disabled={!!busy || active || !settings.can_save}
              className="h-10 rounded-xl bg-primary px-5 text-sm font-semibold text-primary-foreground shadow-[0_0_24px_-10px_color-mix(in_srgb,var(--glow)_70%,transparent)] hover:bg-primary/90"
            >
              {busy === "settings" ? (
                <>
                  <Loader2 data-icon="inline-start" className="animate-spin" />
                  Saving vault…
                </>
              ) : (
                <>
                  <Lock data-icon="inline-start" />
                  Save provider keys
                </>
              )}
            </Button>
            {active && (
              <p className="text-xs text-ink-3">
                End the active call before rotating keys.
              </p>
            )}
          </div>
        </form>
      </SpotlightCard>

      {/* Right Column: Live Connection Diagnostics & Infrastructure */}
      <div className="flex flex-col gap-5">
        <section className="rounded-2xl border border-line bg-card p-6">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex size-9 items-center justify-center rounded-xl border border-signal-cyan/25 bg-signal-cyan/10 text-signal-cyan">
                <Activity className="size-4" aria-hidden="true" />
              </span>
              <div>
                <h2 className="font-display text-base font-semibold text-foreground">
                  Connection Diagnostics
                </h2>
                <p className="text-xs text-ink-4">
                  Live credential and model availability check
                </p>
              </div>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!!busy || !settings.recall_configured || !settings.openai_configured}
              onClick={onCheck}
              className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
            >
              {busy === "check" ? (
                <>
                  <Loader2 data-icon="inline-start" className="animate-spin" />
                  Checking…
                </>
              ) : (
                "Check connections"
              )}
            </Button>
          </div>

          {diagnosticRows.length > 0 ? (
            <div className="mt-5 flex flex-col gap-2">
              {diagnosticRows.map((row) => (
                <div
                  key={row.name}
                  className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface-sunken px-3.5 py-2.5"
                >
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-foreground">{row.name}</p>
                    <p className="text-[11px] text-ink-4">{row.hint}</p>
                  </div>
                  <StatusPill
                    status={row.ok ? "operational" : "unavailable"}
                    label={row.ok ? "Operational" : "Failed"}
                  />
                </div>
              ))}
              {checkedAt && (
                <p className="mt-1 font-mono text-[10px] text-ink-5">
                  Last checked at {checkedAt}
                </p>
              )}
            </div>
          ) : (
            <div className="mt-5 rounded-xl border border-dashed border-line bg-surface-sunken/60 p-4 text-xs leading-relaxed text-ink-4">
              Run <span className="text-foreground">Check connections</span> after configuring Recall
              and OpenAI to verify each API and model endpoint independently.
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-line bg-card p-6">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex size-9 items-center justify-center rounded-xl border border-line-strong bg-fill text-ink-2">
              <Database className="size-4" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-display text-base font-semibold text-foreground">
                Storage &amp; Security
              </h2>
              <p className="text-xs text-ink-4">Runtime capabilities reported by FastAPI</p>
            </div>
          </div>

          <div className="mt-4 flex flex-col gap-2.5">
            <InfraRow
              label="PostgreSQL Persistence"
              ok={settings.database_configured}
              okText="Configured"
              offText="In-memory"
            />
            <InfraRow
              label="pgvector Knowledge Engine"
              ok={settings.knowledge_available}
              okText="Enabled"
              offText="Disabled"
            />
            <InfraRow
              label="Fernet Credential Encryption"
              ok={settings.can_save}
              okText="Enabled"
              offText="Key needed"
            />
            <InfraRow
              label="SameSite=Strict BFF Proxy"
              ok
              okText="Active"
              offText=""
            />
          </div>

          <Separator className="my-5 bg-fill-strong" />

          <div className="flex flex-col gap-2">
            <p className="flex items-center gap-1.5 font-mono text-[11px] font-medium text-ink-2">
              <Webhook className="size-3.5 text-primary" aria-hidden="true" />
              Public Callback Paths
            </p>
            {WEBHOOK_PATHS.map((item) => (
              <div
                key={item.path}
                className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface-sunken px-3 py-2"
              >
                <div className="min-w-0">
                  <p className="text-[10px] text-ink-4">{item.label}</p>
                  <p className="truncate font-mono text-[11px] text-ink-1">{item.path}</p>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  aria-label={`Copy ${item.path}`}
                  onClick={() => void copyWebhook(item.path)}
                  className="text-ink-4 hover:text-foreground"
                >
                  {copiedPath === item.path ? (
                    <Check className="size-3 text-primary" />
                  ) : (
                    <Copy className="size-3" />
                  )}
                </Button>
              </div>
            ))}
          </div>

          <p className="mt-4 flex items-start gap-2 text-[11px] leading-relaxed text-ink-4">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
            <span>
              Provider keys remain strictly server-side. Recall processes meeting audio, and OpenAI
              processes only the text needed for replies, summaries, and indexing.
            </span>
          </p>
        </section>
      </div>
    </div>
  );
}

function SecretField({
  id,
  name,
  label,
  placeholder,
  revealed,
  onToggle,
}: {
  id: string;
  name: string;
  label: string;
  placeholder: string;
  revealed: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-xs font-medium text-ink-2">
        {label}
      </Label>
      <div className="relative">
        <Input
          id={id}
          name={name}
          type={revealed ? "text" : "password"}
          autoComplete="new-password"
          placeholder={placeholder}
          required
          className="h-10 border-line-strong bg-surface-sunken pr-10 font-mono text-xs placeholder:font-sans placeholder:text-ink-5"
        />
        <button
          type="button"
          onClick={onToggle}
          aria-label={revealed ? `Hide ${label}` : `Show ${label}`}
          className="absolute top-1/2 right-1.5 -translate-y-1/2 inline-flex size-7 items-center justify-center rounded-md text-ink-4 transition-colors hover:bg-fill-strong hover:text-foreground"
        >
          {revealed ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
        </button>
      </div>
    </div>
  );
}

function InfraRow({
  label,
  ok,
  okText,
  offText,
}: {
  label: string;
  ok: boolean;
  okText: string;
  offText: string;
}) {
  return (
    <div className="flex items-center justify-between gap-2 text-xs">
      <span className="text-ink-3">{label}</span>
      <StatusPill status={ok ? "operational" : "pending"} label={ok ? okText : offText} />
    </div>
  );
}
