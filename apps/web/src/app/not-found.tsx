import Link from "next/link";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import SpotlightCard from "@/components/SpotlightCard";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="relative flex min-h-dvh flex-col overflow-hidden bg-background text-foreground">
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
        </div>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center px-5 py-12">
        <SpotlightCard
          spotlightColor="var(--signal-cyan)"
          intensity={0.14}
          borderGlow={0.55}
          className="flex w-full max-w-md flex-col items-center rounded-3xl p-8 text-center"
        >
          <span className="rounded-full border border-signal-cyan/30 bg-signal-cyan/10 px-3 py-1 font-mono text-[11px] font-medium tracking-[0.08em] text-info-ink">
            404 · SIGNAL NOT FOUND
          </span>
          <h1 className="mt-5 font-display text-3xl font-semibold tracking-[-0.03em] text-foreground">
            Route offline
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-ink-3">
            The page you requested does not exist on this OpenMeet deployment. Return to the
            overview or jump back into the operator console.
          </p>
          <div className="mt-7 flex w-full flex-col gap-2.5 sm:flex-row sm:justify-center">
            <Button
              asChild
              className="rounded-full bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
            >
              <Link href="/">
                <ArrowLeft data-icon="inline-start" />
                Return Home
              </Link>
            </Button>
            <Button
              asChild
              variant="outline"
              className="rounded-full border-line-strong bg-surface-sunken hover:bg-surface-raised"
            >
              <Link href="/console">
                Open Console
                <ArrowRight data-icon="inline-end" />
              </Link>
            </Button>
          </div>
        </SpotlightCard>
      </main>
    </div>
  );
}
