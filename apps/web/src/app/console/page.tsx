"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Database,
  Loader2,
  LogOut,
  Menu,
  Plug,
  Radio,
  Settings2,
  Video,
} from "lucide-react";
import { FormEvent, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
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
import { SignInPanel } from "@/features/auth/SignInPanel";
import { ConnectorsView } from "@/features/connectors/ConnectorsView";
import { Knowledge } from "@/features/knowledge/KnowledgeView";
import { JoinMeetingForm } from "@/features/meetings/JoinMeetingForm";
import { MeetingDetail } from "@/features/meetings/MeetingDetail";
import { MeetingHistory } from "@/features/meetings/MeetingHistory";
import {
  label,
  platform,
  terminal,
  type Session,
  type SessionItem,
} from "@/features/meetings/types";
import { SettingsView } from "@/features/settings/SettingsView";
import {
  api,
  ApiError,
  type ConnectionCheckResult,
  type KnowledgeBase,
  type Settings,
} from "@/lib/api";
import { cn } from "@/lib/utils";

type ConsoleView = "meetings" | "knowledge" | "connectors" | "settings";

const VIEW_META: Record<
  ConsoleView,
  { label: string; title: string; subtitle: string; icon: typeof Video }
> = {
  meetings: {
    label: "Meetings",
    title: "Meetings",
    subtitle: "Launch calls, monitor live transcription, and review cited replies",
    icon: Video,
  },
  knowledge: {
    label: "Knowledge bases",
    title: "Knowledge Vaults",
    subtitle: "Manage pgvector documents and call-shareable spoken answer policies",
    icon: Database,
  },
  connectors: {
    label: "Connectors",
    title: "Connectors",
    subtitle: "Let OpenMeet look things up in your apps and on the web",
    icon: Plug,
  },
  settings: {
    label: "Settings",
    title: "Settings & Diagnostics",
    subtitle: "Configure encrypted provider keys and verify live API endpoints",
    icon: Settings2,
  },
};

function isSettledArchive(session: Session, databaseConfigured: boolean) {
  if (!terminal(session.status)) return false;
  if (session.summary_status === "queued" || session.summary_status === "running") return false;
  if (!databaseConfigured) return true;
  if (session.summary_status === "done" || session.summary_status === "failed") return true;
  return session.transcript.length === 0 && !session.summary_status;
}

function parseView(raw: string | null): ConsoleView {
  if (raw === "knowledge" || raw === "connectors" || raw === "settings" || raw === "meetings") return raw;
  return "meetings";
}

function ConsoleInner() {
  const searchParams = useSearchParams();
  const initialView = parseView(searchParams.get("view"));

  const [view, setView] = useState<ConsoleView>(initialView);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [booting, setBooting] = useState(true);
  const [backendOffline, setBackendOffline] = useState(false);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [selected, setSelected] = useState("");
  const [meeting, setMeeting] = useState<Session | null>(null);
  const [busy, setBusy] = useState("");
  const [refreshingDetail, setRefreshingDetail] = useState(false);
  const [error, setError] = useState("");
  const [checkResult, setCheckResult] = useState<ConnectionCheckResult | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const joinAttempt = useRef<{ id: string; payload: string } | null>(null);

  const signedIn = settings !== null;
  const knowledgeAvailable = settings?.knowledge_available === true;
  const databaseConfigured = settings?.database_configured === true;
  const indexing = bases.some((base) => base.pending_count > 0);
  const activeSession = sessions.find((item) => !terminal(item.status)) ?? null;
  const active = activeSession !== null;

  const clearAuth = useCallback(() => {
    setSettings(null);
    setSessions([]);
    setSelected("");
    setMeeting(null);
    setBases([]);
    setCheckResult(null);
    setCheckedAt(null);
    joinAttempt.current = null;
  }, []);

  const probeSession = useCallback(async () => {
    setBooting(true);
    setBackendOffline(false);
    setError("");
    try {
      const data = await api<Settings>("settings");
      setSettings(data);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        setSettings(null);
      } else if (failure instanceof ApiError && failure.status >= 500) {
        setBackendOffline(true);
        setError(failure.message);
      } else {
        setError(failure instanceof Error ? failure.message : "Could not reach OpenMeet.");
      }
    } finally {
      setBooting(false);
    }
  }, []);

  useEffect(() => {
    void probeSession();
  }, [probeSession]);

  const reloadBases = useCallback(async () => {
    setBases(await api<KnowledgeBase[]>("knowledge"));
  }, []);

  // Knowledge base readiness polling (pauses when tab hidden, refreshes on focus/view change)
  useEffect(() => {
    if (!signedIn || !knowledgeAvailable || view === "settings") return;
    let activeFlag = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function refreshBases() {
      if (document.visibilityState !== "visible") {
        timer = setTimeout(refreshBases, 5000);
        return;
      }
      try {
        const data = await api<KnowledgeBase[]>("knowledge");
        if (!activeFlag) return;
        setBases(data);
        setError("");
        if (!data.some((base) => base.pending_count > 0)) return;
      } catch (failure) {
        if (!activeFlag) return;
        if (failure instanceof ApiError && failure.status === 401) {
          clearAuth();
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load knowledge bases");
      }
      timer = setTimeout(refreshBases, 5000);
    }

    function onFocusOrVis() {
      if (document.visibilityState === "visible" && activeFlag) {
        if (timer) clearTimeout(timer);
        void refreshBases();
      }
    }

    void refreshBases();
    document.addEventListener("visibilitychange", onFocusOrVis);
    window.addEventListener("focus", onFocusOrVis);
    return () => {
      activeFlag = false;
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onFocusOrVis);
      window.removeEventListener("focus", onFocusOrVis);
    };
  }, [signedIn, knowledgeAvailable, view, clearAuth]);

  // Session list polling (pauses when tab hidden, clears recovered errors)
  useEffect(() => {
    if (!signedIn) return;
    let activeFlag = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function refreshList() {
      if (document.visibilityState !== "visible") {
        timer = setTimeout(refreshList, 5000);
        return;
      }
      try {
        const data = await api<SessionItem[]>("sessions");
        if (!activeFlag) return;
        setSessions(data);
        setSelected((current) => current || data[0]?.id || "");
        setError((prev) => (prev.startsWith("Could not load") ? "" : prev));
      } catch (failure) {
        if (!activeFlag) return;
        if (failure instanceof ApiError && failure.status === 401) {
          clearAuth();
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load meeting history");
      }
      timer = setTimeout(refreshList, 5000);
    }

    function onFocusOrVis() {
      if (document.visibilityState === "visible" && activeFlag) {
        if (timer) clearTimeout(timer);
        void refreshList();
      }
    }

    void refreshList();
    document.addEventListener("visibilitychange", onFocusOrVis);
    window.addEventListener("focus", onFocusOrVis);
    return () => {
      activeFlag = false;
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onFocusOrVis);
      window.removeEventListener("focus", onFocusOrVis);
    };
  }, [signedIn, clearAuth]);

  // Selected meeting polling: fast when active (1.6s), moderate when summarizing (3s), stops when settled
  useEffect(() => {
    if (!signedIn || !selected) return;
    let activeFlag = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function refreshDetail() {
      if (document.visibilityState !== "visible") {
        timer = setTimeout(refreshDetail, 3000);
        return;
      }
      try {
        const current = await api<Session>(`sessions/${selected}`);
        if (!activeFlag) return;
        setMeeting(current);
        setSessions((items) => items.map((item) => (item.id === current.id ? current : item)));
        setError((prev) => (prev.startsWith("Could not load the meeting") ? "" : prev));

        if (isSettledArchive(current, databaseConfigured)) {
          return; // Stop polling settled terminal archives
        }
        const delay = terminal(current.status) ? 3000 : 1600;
        timer = setTimeout(refreshDetail, delay);
      } catch (failure) {
        if (!activeFlag) return;
        if (failure instanceof ApiError && failure.status === 401) {
          clearAuth();
          return;
        }
        if (failure instanceof ApiError && failure.status === 404) {
          setSessions((items) => items.filter((item) => item.id !== selected));
          setSelected("");
          setMeeting(null);
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load the meeting");
        timer = setTimeout(refreshDetail, 5000);
      }
    }

    function onVisibility() {
      if (document.visibilityState === "visible" && activeFlag) {
        if (timer) clearTimeout(timer);
        void refreshDetail();
      }
    }

    void refreshDetail();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      activeFlag = false;
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [selected, signedIn, databaseConfigured, clearAuth]);

  async function refreshCurrentMeeting(session: Session) {
    setRefreshingDetail(true);
    try {
      const updated = await api<Session>(`sessions/${session.id}`);
      setMeeting(updated);
      setSessions((items) => items.map((item) => (item.id === updated.id ? updated : item)));
      setError("");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not refresh the meeting");
    } finally {
      setRefreshingDetail(false);
    }
  }

  async function perform(action: string, operation: () => Promise<void>) {
    setBusy(action);
    setError("");
    try {
      await operation();
    } catch (failure) {
      if (action !== "login" && failure instanceof ApiError && failure.status === 401) {
        clearAuth();
      }
      const message = failure instanceof Error ? failure.message : "The request failed.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy("");
    }
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("token");
    void perform("login", async () => {
      const next = await api<Settings>("login", "POST", { token });
      setSettings(next);
      setBackendOffline(false);
      form.reset();
      toast.success("Signed in to OpenMeet Console");
    });
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const keys = Object.fromEntries(new FormData(form));
    void perform("settings", async () => {
      setSettings(await api<Settings>("settings", "PUT", keys));
      for (const field of form.querySelectorAll<HTMLInputElement>("input[data-secret]")) {
        field.value = "";
      }
      setCheckResult(null);
      toast.success("Provider settings saved securely");
    });
  }

  function checkConnections() {
    void perform("check", async () => {
      const result = await api<ConnectionCheckResult>("settings/check", "POST");
      setCheckResult(result);
      setCheckedAt(new Date().toLocaleTimeString());
      const allOk =
        result.public_url &&
        result.recall &&
        result.text_model &&
        (result.speech_model ?? true) &&
        (result.embedding_model ?? true);
      if (allOk) {
        toast.success("All provider endpoints operational");
      } else {
        toast.warning("One or more provider checks failed");
      }
    });
  }

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const valuesByName = Object.fromEntries(values);
    const request = { ...valuesByName, knowledge_id: valuesByName.knowledge_id || null };
    const payload = JSON.stringify(request);
    const previous = joinAttempt.current;
    const attempt =
      previous?.payload === payload ? previous : { id: crypto.randomUUID(), payload };
    joinAttempt.current = attempt;
    void perform("join", async () => {
      const current = await api<Session>(`sessions/${attempt.id}`, "PUT", request);
      joinAttempt.current = null;
      setSessions((items) => [
        { id: current.id, platform: current.platform, status: current.status, name: current.name },
        ...items.filter((item) => item.id !== current.id),
      ]);
      setSelected(current.id);
      setMeeting(current);
      if (current.status !== "failed") {
        form.reset();
        toast.success(`Joining ${platform(current.platform)} as ${current.name}`);
      }
    });
  }

  function switchView(nextView: ConsoleView) {
    setView(nextView);
    setError("");
    setMobileNavOpen(false);
  }

  if (booting) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-background">
        <BrandLogo size="lg" />
        <div className="flex items-center gap-2 font-mono text-xs text-ink-3" role="status">
          <Loader2 className="size-3.5 animate-spin text-primary" aria-hidden="true" />
          Connecting to OpenMeet…
        </div>
      </div>
    );
  }

  if (!settings) {
    return (
      <SignInPanel
        busy={busy}
        error={error}
        backendOffline={backendOffline}
        onLogin={login}
        onRetry={() => void probeSession()}
      />
    );
  }

  const current = meeting?.id === selected ? meeting : null;
  const attachedBase = bases.find((base) => base.id === current?.knowledge_id);
  const viewInfo = VIEW_META[view];
  const needsSetup = !settings.recall_configured || !settings.ai_configured;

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
            activeSession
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
                activeSession ? "text-primary" : "text-ink-4",
              )}
            >
              {activeSession ? (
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

          {activeSession ? (
            <button
              type="button"
              onClick={() => {
                setSelected(activeSession.id);
                switchView("meetings");
              }}
              className="mt-2.5 flex w-full items-center justify-between gap-2 rounded-xl border border-primary/20 bg-surface-sunken/80 px-2.5 py-2 text-left transition-colors hover:border-primary/40"
            >
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-foreground">{activeSession.name}</p>
                <p className="truncate font-mono text-[10px] text-primary">
                  {label(activeSession.status)}
                </p>
              </div>
              <AcousticWaveform bars={6} active heightClass="h-4" className="shrink-0" />
            </button>
          ) : (
            <p className="mt-2 text-xs text-ink-2">Slot available for next call</p>
          )}
        </div>

        {/* Navigation */}
        <nav aria-label="Workspace" className="flex flex-col gap-1">
          {(["meetings", "knowledge", "connectors", "settings"] as const).map((section) => {
            const meta = VIEW_META[section];
            const Icon = meta.icon;
            const currentNav = view === section;
            return (
              <button
                key={section}
                type="button"
                aria-current={currentNav ? "page" : undefined}
                onClick={() => switchView(section)}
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

                {section === "meetings" && sessions.length > 0 && (
                  <span className="relative z-10 rounded-full bg-fill-strong px-2 py-0.5 font-mono text-[10px] tabular-nums text-ink-3">
                    {sessions.length}
                  </span>
                )}
                {section === "knowledge" && indexing && (
                  <span className="relative z-10 size-2 rounded-full bg-signal-cyan" aria-label="Indexing" />
                )}
                {section === "settings" && needsSetup && (
                  <span className="relative z-10 rounded-full bg-warning/20 px-1.5 py-0.5 font-mono text-[9px] text-warning">
                    Setup
                  </span>
                )}
              </button>
            );
          })}
          {(
            <div
              aria-disabled="true"
              title="Arrives with the agent gateway"
              className="flex items-center justify-between gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium text-ink-5"
            >
              <span className="flex items-center gap-2.5">
                <Bot className="size-4" aria-hidden="true" />
                Agents
              </span>
              <span className="rounded-full bg-fill-strong px-1.5 py-0.5 font-mono text-[9px]">Soon</span>
            </div>
          )}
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
          onClick={() =>
            void perform("logout", async () => {
              await api("logout", "POST");
              clearAuth();
              setView("meetings");
              toast.success("Signed out");
            })
          }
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
            <SheetDescription>Switch between meetings, knowledge vaults, and settings.</SheetDescription>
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
                {viewInfo.title}
              </h1>
              <p className="hidden truncate text-xs text-ink-4 sm:block">{viewInfo.subtitle}</p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <ThemeToggle />
            {activeSession && (
              <button
                type="button"
                onClick={() => {
                  setSelected(activeSession.id);
                  switchView("meetings");
                }}
                className="hidden items-center gap-2 rounded-full border border-primary/35 bg-primary/10 px-3 py-1 font-mono text-[11px] text-primary sm:inline-flex"
              >
                <Radio className="size-3" aria-hidden="true" />
                {platform(activeSession.platform)} Live
              </button>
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

          <AnimatePresence mode="wait">
            {view === "knowledge" ? (
              <motion.div
                key="knowledge"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2 }}
              >
                {knowledgeAvailable ? (
                  <Knowledge
                    bases={bases}
                    reload={reloadBases}
                    canIndex={settings.embedding_configured}
                  />
                ) : (
                  <section className="rounded-2xl border border-line bg-card p-8">
                    <h2 className="font-display text-xl font-semibold text-foreground">
                      Knowledge bases unavailable
                    </h2>
                    <p className="mt-2 max-w-lg text-sm text-ink-3">
                      Enable PostgreSQL with <code className="font-mono text-xs">pgvector</code> in
                      your server configuration to create knowledge vaults and cite documents in
                      meetings.
                    </p>
                  </section>
                )}
              </motion.div>
            ) : view === "connectors" ? (
              <motion.div
                key="connectors"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2 }}
              >
                <ConnectorsView aiConfigured={settings.ai_configured} />
              </motion.div>
            ) : view === "settings" ? (
              <motion.div
                key="settings"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2 }}
              >
                <SettingsView
                  settings={settings}
                  busy={busy}
                  active={active}
                  checkResult={checkResult}
                  checkedAt={checkedAt}
                  onSave={save}
                  onCheck={checkConnections}
                />
              </motion.div>
            ) : (
              <motion.div
                key="meetings"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2 }}
                className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[340px_minmax(0,1fr)]"
              >
                <motion.div
                  className="flex flex-col gap-5"
                  initial="hidden"
                  animate="shown"
                  variants={{ shown: { transition: { staggerChildren: 0.08 } } }}
                >
                  <motion.div variants={RISE}>
                  <JoinMeetingForm
                    bases={bases}
                    knowledgeAvailable={knowledgeAvailable}
                    indexing={indexing}
                    recallConfigured={settings.recall_configured}
                    busy={busy}
                    active={active}
                    onJoin={join}
                    onOpenSettings={() => switchView("settings")}
                  />
                  </motion.div>
                  <motion.div variants={RISE}>
                  <MeetingHistory
                    sessions={sessions}
                    selected={selected}
                    onSelect={setSelected}
                  />
                  </motion.div>
                </motion.div>
                <motion.div initial="hidden" animate="shown" variants={RISE} transition={{ delay: 0.12 }}>
                <MeetingDetail
                  current={current}
                  attachedBase={attachedBase}
                  settings={settings}
                  busy={busy}
                  refreshing={refreshingDetail}
                  onStop={(session) =>
                    void perform("stop", async () => {
                      setMeeting(await api<Session>(`sessions/${session.id}/stop`, "POST"));
                      toast.success("Leave request sent");
                    })
                  }
                  onRecover={(session) =>
                    void perform("recover", async () => {
                      setMeeting(await api<Session>(`sessions/${session.id}/recover`, "POST"));
                      toast.success("Bot status refreshed");
                    })
                  }
                  onShare={(session, share) =>
                    void perform("share", async () => {
                      setMeeting(await api<Session>(`sessions/${session.id}/share`, share ? "POST" : "DELETE"));
                      toast.success(share ? "Sharing answers in the meeting" : "Stopped sharing");
                    })
                  }
                  onRelease={(session) =>
                    void perform("release", async () => {
                      const updated = await api<Session>(
                        `sessions/${session.id}/release-join`,
                        "POST",
                      );
                      setMeeting(updated);
                      setSessions((items) =>
                        items.map((item) => (item.id === updated.id ? updated : item)),
                      );
                      toast.success("Meeting slot released");
                    })
                  }
                  onRetrySummary={(session) =>
                    void perform("summary", async () => {
                      await api(`sessions/${session.id}/summary/retry`, "POST");
                      setMeeting({ ...session, summary_status: "queued", summary_error: null });
                      toast.success("Summary regeneration queued");
                    })
                  }
                  onRefresh={(session) => void refreshCurrentMeeting(session)}
                  onDownload={(_session, download) => void perform("download", download)}
                  onDelete={(session) =>
                    void perform("delete", async () => {
                      await api(`sessions/${session.id}`, "DELETE");
                      const remaining = sessions.filter((item) => item.id !== session.id);
                      setSessions(remaining);
                      setSelected(remaining[0]?.id || "");
                      setMeeting(null);
                      toast.success("Meeting deleted");
                    })
                  }
                  onOpenSettings={() => switchView("settings")}
                />
                </motion.div>
              </motion.div>
            )}
          </AnimatePresence>
        </main>
      </div>
    </div>
  );
}

const RISE = {
  hidden: { opacity: 0, y: 14 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] as const } },
};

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

export default function ConsolePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-background">
          <BrandLogo size="lg" />
          <div className="flex items-center gap-2 font-mono text-xs text-ink-3">
            <Loader2 className="size-3.5 animate-spin text-primary" aria-hidden="true" />
            Loading console…
          </div>
        </div>
      }
    >
      <ConsoleInner />
    </Suspense>
  );
}
