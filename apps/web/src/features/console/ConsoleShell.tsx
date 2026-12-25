"use client";

import Link from "next/link";
import { motion } from "motion/react";
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  ClipboardCheck,
  Database,
  ListChecks,
  LogOut,
  Menu,
  Milestone,
  Plug,
  Radio,
  Settings2,
  Video,
  Workflow,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import { AcousticWaveform } from "@/components/AcousticWaveform";
import { BrandLogo } from "@/components/BrandLogo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { label, platform } from "@/features/meetings/types";
import { meetingPage } from "@/features/meetings/useSelectedMeeting";
import { cn } from "@/lib/utils";
import { type Section, useConsole } from "./ConsoleProvider";

const PAGES: Record<Section, { href: string; label: string; title: string; subtitle: string; icon: typeof Video }> = {
  setup: {
    href: "/console/setup",
    label: "Set up",
    title: "Set up OpenMeet",
    subtitle: "A few steps to your first spoken answer",
    icon: ListChecks,
  },
  meetings: {
    href: "/console",
    label: "Meetings",
    title: "Meetings",
    subtitle: "Launch calls, monitor live transcription, and review cited replies",
    icon: Video,
  },
  decisions: {
    href: "/console/decisions",
    label: "Decisions",
    title: "Decisions and commitments",
    subtitle: "What was decided and promised across your meetings, and what is finished",
    icon: Milestone,
  },
  tasks: {
    href: "/console/tasks",
    label: "Tasks",
    title: "Tasks",
    subtitle: "Longer work that goes on in the background, and the agents that do it",
    icon: Workflow,
  },
  approvals: {
    href: "/console/approvals",
    label: "Approvals",
    title: "Approvals",
    subtitle: "Tickets, messages, and other work OpenMeet has drafted for you",
    icon: ClipboardCheck,
  },
  agents: {
    href: "/console/agents",
    label: "Agents",
    title: "Agents",
    subtitle: "Let Claude Code, OpenDual, or any MCP client take part in your meetings",
    icon: Bot,
  },
  knowledge: {
    href: "/console/knowledge",
    label: "Knowledge bases",
    title: "Knowledge Vaults",
    subtitle: "Manage pgvector documents and call-shareable spoken answer policies",
    icon: Database,
  },
  connectors: {
    href: "/console/connectors",
    label: "Connectors",
    title: "Connectors",
    subtitle: "Let OpenMeet look things up and get work done in your apps",
    icon: Plug,
  },
  settings: {
    href: "/console/settings",
    label: "Settings",
    title: "Settings & Diagnostics",
    subtitle: "Configure encrypted provider keys and verify live API endpoints",
    icon: Settings2,
  },
};

/** The sidebar and header around every console page. */
export function ConsoleShell({ children }: { children: ReactNode }) {
  const { section, settings, needsSetup, sessions, actions, tasks, indexing, live, busy, error, logout } = useConsole();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const closeNav = () => setMobileNavOpen(false);
  const page = PAGES[section];
  const waiting: Partial<Record<Section, number>> = {
    approvals: actions.filter((action) => action.status === "awaiting_approval").length,
    tasks: tasks.filter((task) => task.status === "waiting" || task.status === "review").length,
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between gap-6">
      <div className="flex flex-col gap-6">
        <div className="flex items-center justify-between">
          <Link href="/" className="rounded-lg">
            <BrandLogo size="md" />
          </Link>
          <Link
            href="/"
            className="inline-flex size-7 items-center justify-center rounded-lg border border-line text-ink-4 transition-colors hover:bg-fill hover:text-foreground"
            title="Product overview"
            aria-label="Product overview"
          >
            <ArrowUpRight className="size-3.5" />
          </Link>
        </div>

        {/* Live Slot Monitor Card */}
        <div
          className={cn(
            "rounded-2xl border p-3.5 transition-colors",
            live
              ? "border-primary/35 bg-primary/[0.07]"
              : "border-line bg-surface-deep",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[10px] font-medium tracking-wider text-ink-3 uppercase">
              Meeting Slot
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1.5 font-mono text-[10px]",
                live ? "text-primary" : "text-ink-4",
              )}
            >
              {live ? (
                <>
                  <span className="relative flex size-1.5" aria-hidden="true">
                    <span className="absolute inline-flex size-full animate-ping rounded-full bg-primary opacity-70 motion-reduce:hidden" />
                    <span className="relative inline-flex size-1.5 rounded-full bg-primary" />
                  </span>
                  Live
                </>
              ) : (
                "Idle"
              )}
            </span>
          </div>

          {live ? (
            <Link
              href={meetingPage(live.id)}
              onClick={closeNav}
              className="mt-2.5 flex w-full items-center justify-between gap-2 rounded-xl border border-primary/20 bg-surface-sunken/80 px-2.5 py-2 text-left transition-colors hover:border-primary/40"
            >
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-foreground">{live.name}</p>
                <p className="truncate font-mono text-[10px] text-primary">
                  {label(live.status)}
                </p>
              </div>
              <AcousticWaveform bars={6} active heightClass="h-4" className="shrink-0" />
            </Link>
          ) : (
            <p className="mt-2 text-xs text-ink-2">Slot available for next call</p>
          )}
        </div>

        {/* Navigation */}
        <nav aria-label="Workspace" className="flex flex-col gap-1">
          {(Object.keys(PAGES) as Section[]).filter((item) => item !== "setup" || needsSetup || section === item).map((item) => {
            const meta = PAGES[item];
            const Icon = meta.icon;
            const currentNav = section === item;
            return (
              <Link
                key={item}
                href={meta.href}
                aria-current={currentNav ? "page" : undefined}
                onClick={closeNav}
                className={cn(
                  "relative flex items-center justify-between gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                  currentNav ? "text-foreground" : "text-ink-3 hover:text-foreground",
                )}
              >
                {currentNav && (
                  <motion.span
                    layoutId="console-sidebar-active"
                    transition={{ type: "spring", stiffness: 420, damping: 34 }}
                    className="absolute inset-0 rounded-xl border border-line-strong bg-surface-hover"
                    aria-hidden="true"
                  />
                )}
                <span className="relative z-10 flex items-center gap-2.5">
                  <Icon
                    className={cn("size-4", currentNav ? "text-primary" : "text-ink-4")}
                    aria-hidden="true"
                  />
                  <span>{meta.label}</span>
                </span>

                {item === "meetings" && sessions.length > 0 && (
                  <span className="relative z-10 rounded-full bg-fill-strong px-2 py-0.5 font-mono text-[10px] tabular-nums text-ink-3">
                    {sessions.length}
                  </span>
                )}
                {!!waiting[item] && (
                  <span
                    aria-label={`${waiting[item]} waiting`}
                    className="relative z-10 rounded-full bg-warning/15 px-2 py-0.5 font-mono text-[10px] tabular-nums text-warning-ink"
                  >
                    {waiting[item]}
                  </span>
                )}
                {item === "knowledge" && indexing && (
                  <span className="relative z-10 size-2 rounded-full bg-signal-cyan" aria-label="Indexing" />
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Sidebar Footer */}
      <div className="flex flex-col gap-3 border-t border-line pt-4">
        <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
          <InfraBadge label="DB" ok={settings.database_configured} />
          <InfraBadge label="Vector" ok={settings.knowledge_available} />
          <InfraBadge label="Vault" ok={settings.can_save} />
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={!!busy}
          onClick={logout}
          className="justify-start rounded-xl text-ink-3 hover:bg-fill hover:text-foreground"
        >
          <LogOut data-icon="inline-start" />
          Sign out
        </Button>
      </div>
    </div>
  );

  return (
    <div className="min-h-dvh bg-background text-foreground lg:grid lg:grid-cols-[260px_minmax(0,1fr)]">
      {/* Desktop Sidebar */}
      <aside className="sticky top-0 hidden h-dvh border-r border-line bg-sidebar p-5 lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Navigation Drawer */}
      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent
          side="left"
          className="w-[280px] border-r border-line bg-sidebar p-5"
        >
          <SheetHeader className="sr-only">
            <SheetTitle>Console navigation</SheetTitle>
            <SheetDescription>Switch between meetings, decisions, tasks, approvals, agents, knowledge vaults, and settings.</SheetDescription>
          </SheetHeader>
          {sidebarContent}
        </SheetContent>
      </Sheet>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-line bg-background/85 px-5 backdrop-blur-xl sm:px-8">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg border border-line-strong bg-card text-foreground lg:hidden"
            >
              <Menu className="size-4" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate font-display text-lg font-semibold leading-tight text-foreground">
                {page.title}
              </h1>
              <p className="hidden truncate text-xs text-ink-4 sm:block">{page.subtitle}</p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <ThemeToggle />
            {live && (
              <Link
                href={meetingPage(live.id)}
                className="hidden items-center gap-2 rounded-full border border-primary/35 bg-primary/10 px-3 py-1 font-mono text-[11px] text-primary sm:inline-flex"
              >
                <Radio className="size-3" aria-hidden="true" />
                {platform(live.platform)} Live
              </Link>
            )}
            <span className="hidden items-center rounded-full border border-line bg-card px-3 py-1 font-mono text-[11px] text-ink-3 md:inline-flex">
              {settings.recall_region}
            </span>
          </div>
        </header>

        <main className="mx-auto flex w-full max-w-[1380px] flex-1 flex-col gap-5 px-5 py-6 sm:px-8">
          {error && (
            <Alert variant="destructive" className="border-destructive/40 bg-destructive/10">
              <AlertTriangle className="size-4" />
              <AlertDescription className="text-xs text-danger-ink-soft">{error}</AlertDescription>
            </Alert>
          )}

          <motion.div
            key={section}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2 }}
          >
            {children}
          </motion.div>
        </main>
      </div>
    </div>
  );
}

function InfraBadge({ label: badgeLabel, ok }: { label: string; ok: boolean }) {
  return (
    <span
      className={cn(
        "rounded-md border px-2 py-0.5",
        ok
          ? "border-primary/25 bg-primary/10 text-primary"
          : "border-line bg-fill text-ink-4",
      )}
    >
      {badgeLabel}
    </span>
  );
}
