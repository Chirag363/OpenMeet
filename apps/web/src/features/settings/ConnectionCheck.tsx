"use client";

import { Activity, Loader2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { StatusPill } from "@/components/StatusPill";
import { Button } from "@/components/ui/button";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type ConnectionCheckResult } from "@/lib/api";

/** Tries every saved key and the public address with real requests. */
export function ConnectionCheck() {
  const { settings, busy, perform } = useConsole();
  const [check, setCheck] = useState<{ result: ConnectionCheckResult; at: string } | null>(null);
  const provider = (id?: string) => settings.providers.find((item) => item.id === id)?.label ?? "Provider";
  const { chat, speech, embedding } = settings.ai;

  const rows = (
    [
      { key: "public_url", name: "Public address", hint: settings.public_url },
      { key: "recall", name: "Recall.ai", hint: `Region: ${settings.recall_region}` },
      { key: "text_model", name: `${provider(chat?.provider)} answers`, hint: chat?.model },
      { key: "speech_model", name: `${provider(speech?.provider)} voice`, hint: speech?.model },
      { key: "embedding_model", name: `${provider(embedding?.provider)} knowledge search`, hint: embedding?.model },
    ] as const
  ).filter((row) => check?.result[row.key] !== undefined);

  const run = () =>
    void perform("check", async () => {
      const result = await api<ConnectionCheckResult>("settings/check", "POST");
      setCheck({ result, at: new Date().toLocaleTimeString() });
      if (Object.keys(result.errors).length) toast.warning("Some checks failed");
      else toast.success("Everything works");
    });

  return (
    <section className="rounded-2xl border border-line bg-card p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex size-9 items-center justify-center rounded-xl border border-signal-cyan/25 bg-signal-cyan/10 text-signal-cyan">
            <Activity className="size-4" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-base font-semibold text-foreground">Check connections</h2>
            <p className="text-xs text-ink-4">Tries your saved keys and public address</p>
          </div>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!!busy}
          onClick={run}
          className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
        >
          {busy === "check" && <Loader2 data-icon="inline-start" className="animate-spin" />}
          {busy === "check" ? "Checking…" : "Check"}
        </Button>
      </div>

      {check && (
        <div className="mt-5 flex flex-col gap-2">
          {rows.map((row) => (
            <div
              key={row.key}
              className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface-sunken px-3.5 py-2.5"
            >
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-foreground">{row.name}</p>
                <p className="text-[11px] break-words text-ink-4">{check.result.errors[row.key] ?? row.hint}</p>
              </div>
              <StatusPill
                status={check.result[row.key] ? "operational" : "unavailable"}
                label={check.result[row.key] ? "Works" : "Failed"}
              />
            </div>
          ))}
          <p className="mt-1 font-mono text-[10px] text-ink-5">Last checked at {check.at}</p>
        </div>
      )}
    </section>
  );
}
