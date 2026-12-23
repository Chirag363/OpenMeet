"use client";

import Link from "next/link";
import { AlertTriangle, ArrowLeft, RefreshCw } from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import SpotlightCard from "@/components/SpotlightCard";
import { Button } from "@/components/ui/button";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="relative flex min-h-dvh flex-col overflow-hidden bg-background text-foreground">
      <div className="pointer-events-none absolute inset-0 acoustic-mesh opacity-80" aria-hidden="true" />
      <div
        className="pointer-events-none absolute inset-0 acoustic-grid [mask-image:radial-gradient(ellipse_70%_60%_at_50%_40%,#000_20%,transparent_100%)]"
        aria-hidden="true"
      />

      <header className="relative z-10 border-b border-line bg-background/60 backdrop-blur-lg">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5 sm:px-8">
          <Link href="/" className="rounded-lg">
            <BrandLogo size="md" />
          </Link>
        </div>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center px-5 py-12">
        <SpotlightCard
          spotlightColor="var(--destructive)"
          intensity={0.14}
          borderGlow={0.55}
          className="flex w-full max-w-md flex-col items-center rounded-3xl p-8 text-center"
        >
          <span className="inline-flex size-12 items-center justify-center rounded-2xl border border-destructive/35 bg-destructive/10 text-danger-ink">
            <AlertTriangle className="size-5" aria-hidden="true" />
          </span>
          <h1 className="mt-5 font-display text-2xl font-semibold tracking-[-0.03em] text-foreground">
            Something interrupted this view
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-ink-3">
            {error.message || "An unexpected client error occurred while rendering this page."}
          </p>
          {error.digest && (
            <p className="mt-3 rounded-lg border border-line bg-surface-sunken px-3 py-1 font-mono text-[11px] text-ink-4">
              ref: {error.digest}
            </p>
          )}
          <div className="mt-7 flex w-full flex-col gap-2.5 sm:flex-row sm:justify-center">
            <Button
              type="button"
              onClick={reset}
              className="rounded-full bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
            >
              <RefreshCw data-icon="inline-start" />
              Try again
            </Button>
            <Button
              asChild
              variant="outline"
              className="rounded-full border-line-strong bg-surface-sunken hover:bg-surface-raised"
            >
              <Link href="/">
                <ArrowLeft data-icon="inline-start" />
                Back to Home
              </Link>
            </Button>
          </div>
        </SpotlightCard>
      </main>
    </div>
  );
}
