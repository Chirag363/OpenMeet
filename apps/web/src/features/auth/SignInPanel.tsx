"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Copy,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { toast } from "sonner";
import { BrandLogo } from "@/components/BrandLogo";
import SpotlightCard from "@/components/SpotlightCard";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ThemeToggle } from "@/components/ThemeToggle";

const START_HINT = "docker compose up -d";

export function SignInPanel({
  busy,
  error,
  backendOffline,
  onLogin,
  onRetry,
}: {
  busy: string;
  error: string;
  backendOffline: boolean;
  onLogin: (event: FormEvent<HTMLFormElement>) => void;
  onRetry: () => void;
}) {
  const [reveal, setReveal] = useState(false);
  const [copied, setCopied] = useState(false);

  async function copyStartHint() {
    try {
      await navigator.clipboard.writeText(START_HINT);
      setCopied(true);
      toast.success("Copied startup command");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Could not access clipboard");
    }
  }

  return (
    <div className="relative flex min-h-dvh flex-col overflow-hidden bg-background">
      <div className="pointer-events-none absolute inset-0 acoustic-mesh opacity-90" aria-hidden="true" />
      <div
        className="pointer-events-none absolute inset-0 acoustic-grid [mask-image:radial-gradient(ellipse_70%_60%_at_50%_40%,#000_20%,transparent_100%)]"
        aria-hidden="true"
      />

      <header className="relative z-10 border-b border-line bg-background/60 backdrop-blur-lg">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5 sm:px-8">
          <Link href="/" className="rounded-lg">
            <BrandLogo size="md" />
          </Link>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Button variant="ghost" size="sm" asChild className="text-ink-3 hover:text-foreground">
              <Link href="/">
                <ArrowLeft data-icon="inline-start" />
                Product overview
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center px-5 py-12">
        <div className="flex w-full max-w-md flex-col gap-5">
          {backendOffline && (
            <Alert className="border-warning/35 bg-warning/10 text-warning-ink">
              <AlertTriangle className="size-4 text-warning" />
              <AlertTitle className="text-sm font-semibold text-warning-ink-soft">
                OpenMeet API is unreachable
              </AlertTitle>
              <AlertDescription className="mt-1.5 flex flex-col gap-3 text-xs leading-relaxed text-warning-ink/90">
                <p>
                  Start OpenMeet on the server, then retry.
                </p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 rounded-lg border border-warning/25 bg-surface-deep/80 px-3 py-1.5 font-mono text-[11px] text-warning-ink-soft">
                    {START_HINT}
                  </code>
                  <Button
                    type="button"
                    size="icon-sm"
                    variant="outline"
                    className="border-warning/30 bg-surface-deep/70 text-warning-ink-soft hover:bg-warning/20"
                    aria-label="Copy docker compose command"
                    onClick={() => void copyStartHint()}
                  >
                    {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="h-8 border-warning/30 bg-surface-deep/70 text-warning-ink-soft hover:bg-warning/20"
                    onClick={onRetry}
                  >
                    <RefreshCw data-icon="inline-start" />
                    Retry
                  </Button>
                </div>
              </AlertDescription>
            </Alert>
          )}

          <SpotlightCard
            spotlightColor="var(--primary)"
            intensity={0.14}
            borderGlow={0.6}
            className="w-full rounded-3xl p-7 sm:p-8"
          >
            <div className="flex flex-col gap-2">
              <div className="inline-flex size-11 items-center justify-center rounded-xl border border-primary/30 bg-primary/10 text-primary">
                <Lock className="size-5" aria-hidden="true" />
              </div>
              <h1 className="mt-2 font-display text-2xl font-semibold tracking-[-0.03em] text-foreground">
                Operator Console
              </h1>
              <p className="text-sm leading-relaxed text-ink-3">
                Authenticate with your server&apos;s <span className="font-mono text-xs text-ink-1">OPENMEET_ADMIN_TOKEN</span>{" "}
                to manage live calls, knowledge vaults, and encrypted provider keys. It is in <span className="font-mono text-xs text-ink-1">.env</span>{" "}
                on the server.
              </p>
            </div>

            {error && !backendOffline && (
              <Alert variant="destructive" className="mt-5 border-destructive/40 bg-destructive/10">
                <AlertTriangle className="size-4" />
                <AlertDescription className="text-xs leading-relaxed text-danger-ink-soft">
                  {error}
                </AlertDescription>
              </Alert>
            )}

            <form onSubmit={onLogin} className="mt-6 flex flex-col gap-5">
              <div className="flex flex-col gap-2">
                <Label htmlFor="operator-token" className="text-xs font-medium text-ink-1">
                  Operator token
                </Label>
                <div className="relative">
                  <Input
                    id="operator-token"
                    name="token"
                    type={reveal ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter operator token"
                    required
                    className="h-11 border-line-strong bg-surface-sunken pr-11 font-mono text-sm placeholder:font-sans placeholder:text-ink-5"
                  />
                  <button
                    type="button"
                    onClick={() => setReveal((prev) => !prev)}
                    aria-label={reveal ? "Hide operator token" : "Show operator token"}
                    className="absolute top-1/2 right-2 -translate-y-1/2 inline-flex size-8 items-center justify-center rounded-md text-ink-4 transition-colors hover:bg-fill-strong hover:text-foreground"
                  >
                    {reveal ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                  </button>
                </div>
              </div>

              <Button
                type="submit"
                disabled={!!busy}
                className="h-11 w-full rounded-xl bg-primary text-sm font-semibold text-primary-foreground shadow-[0_0_28px_-8px_color-mix(in_srgb,var(--glow)_70%,transparent)] hover:bg-primary/90"
              >
                {busy === "login" ? (
                  <>
                    <Loader2 data-icon="inline-start" className="animate-spin" />
                    Verifying token…
                  </>
                ) : (
                  "Unlock Console"
                )}
              </Button>
            </form>

            <div className="mt-6 flex items-center gap-2 border-t border-line pt-5 font-mono text-[11px] text-ink-4">
              <ShieldCheck className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
              <span>HttpOnly · SameSite=Strict · Never exposed to client JS</span>
            </div>
          </SpotlightCard>
        </div>
      </main>
    </div>
  );
}
