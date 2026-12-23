"use client";

import { Eye, EyeOff, Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

export function SecretField({
  name,
  label,
  placeholder,
  configured,
  test,
  revealed,
  onToggle,
}: {
  name: string;
  label: string;
  placeholder: string;
  configured: boolean;
  /** What to send with the key when testing it. Omit for secrets that cannot be tested alone. */
  test?: { provider: string } & Record<string, string>;
  revealed: boolean;
  onToggle: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; detail: string } | null>(null);

  async function runTest() {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api("settings/test", "POST", { ...test, key: input.current?.value ?? "" }));
    } catch (failure) {
      setResult({ ok: false, detail: failure instanceof Error ? failure.message : "The test did not finish." });
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={name} className="text-xs font-medium text-ink-2">
        {label}
      </Label>
      <div className="flex gap-2">
      <div className="relative flex-1">
        <Input
          ref={input}
          onChange={() => setResult(null)}
          id={name}
          name={name}
          data-secret
          type={revealed ? "text" : "password"}
          autoComplete="new-password"
          placeholder={configured ? "Saved. Leave blank to keep it." : placeholder}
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
        {test && (
          <Button
            type="button"
            variant="outline"
            disabled={testing}
            onClick={() => void runTest()}
            aria-label={`Test ${label}`}
            className="h-10 w-20 rounded-md border-line-strong bg-surface-sunken text-xs hover:bg-surface-raised"
          >
            {testing ? <Loader2 className="animate-spin" /> : "Test"}
          </Button>
        )}
      </div>
      <p role="status" className={result?.ok ? "text-xs text-primary" : "text-xs text-danger-ink"}>
        {result?.detail}
      </p>
    </div>
  );
}
