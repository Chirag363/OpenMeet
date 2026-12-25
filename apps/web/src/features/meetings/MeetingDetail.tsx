"use client";

import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  Check,
  CheckCircle2,
  ClipboardCopy,
  Download,
  FileText,
  Loader2,
  Lock,
  Mic,
  MonitorUp,
  PhoneOff,
  Radio,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Unlock,
  Volume2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { AcousticWaveform } from "@/components/AcousticWaveform";
import SpotlightCard from "@/components/SpotlightCard";
import { StatusPill } from "@/components/StatusPill";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { KnowledgeBase, Settings } from "@/lib/api";
import { cn } from "@/lib/utils";
import { type DeviceState, Speakerphone } from "@/features/v2/Speakerphone";
import {
  exportTranscript,
  formatTranscriptMarkdown,
  label,
  nameForTime,
  platform,
  replyLabel,
  terminal,
  type Session,
} from "./types";

const SPEAKER_COLORS = [
  "bg-primary/15 text-primary border-primary/25",
  "bg-signal-cyan/15 text-info-ink border-signal-cyan/25",
  "bg-violet/15 text-violet-ink border-violet/25",
  "bg-warning/15 text-warning-ink border-warning/25",
  "bg-destructive/15 text-danger-ink border-destructive/25",
];

function speakerStyle(speakerId: number) {
  return SPEAKER_COLORS[Math.abs(speakerId) % SPEAKER_COLORS.length];
}

function speakerInitials(name: string | null) {
  const source = (name || "P").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return source.slice(0, 2).toUpperCase();
}

function renderHighlighted(text: string, query: string) {
  const trimmed = query.trim();
  if (!trimmed) return text;
  const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const regex = new RegExp(`(${escaped})`, "ig");
  const segments = text.split(regex);
  return segments.map((part, idx) =>
    part.toLowerCase() === trimmed.toLowerCase() ? (
      <mark key={idx} className="rounded bg-primary/25 px-0.5 text-foreground">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export function MeetingDetail({
  current,
  attachedBase,
  settings,
  busy,
  refreshing,
  agents,
  outcomes,
  untracked,
  onStop,
  onRecover,
  onShare,
  onRelease,
  onRetrySummary,
  onRefresh,
  onDownload,
  onDelete,
  onOpenSettings,
}: {
  current: Session | null;
  attachedBase?: KnowledgeBase;
  settings: Settings;
  busy: string;
  refreshing: boolean;
  agents?: ReactNode;
  /** What the meeting led to, in place of the plain lists. */
  outcomes: ReactNode;
  /** It was summarized before OpenMeet kept track of decisions. */
  untracked: boolean;
  onStop: (session: Session) => void;
  onRecover: (session: Session) => void;
  onShare: (session: Session, share: boolean) => void;
  onRelease: (session: Session) => void;
  onRetrySummary: (session: Session) => void;
  onRefresh: (session: Session) => void;
  onDownload: (session: Session, download: () => Promise<void>) => void;
  onDelete: (session: Session) => void;
  onOpenSettings: () => void;
}) {
  const [searchQuery, setSearchQuery] = useState("");
  const [autoFollow, setAutoFollow] = useState(true);
  const [copiedMd, setCopiedMd] = useState(false);
  const scrollContainerRef = useRef<HTMLDivElement>(null);

  const sessionId = current?.id;
  const isActive = current ? !terminal(current.status) : false;
  const turnCount = current?.transcript.length ?? 0;

  // Reset search and re-enable auto-follow when switching sessions
  useEffect(() => {
    setSearchQuery("");
    setAutoFollow(true);
  }, [sessionId]);

  // Sticky auto-follow for live meetings
  useEffect(() => {
    if (!autoFollow || !isActive || searchQuery.trim()) return;
    const container = scrollContainerRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [turnCount, autoFollow, isActive, searchQuery]);

  function handleTranscriptScroll() {
    const container = scrollContainerRef.current;
    if (!container) return;
    const distanceFromBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    if (distanceFromBottom > 72 && autoFollow) {
      setAutoFollow(false);
    } else if (distanceFromBottom <= 24 && !autoFollow && isActive) {
      setAutoFollow(true);
    }
  }

  function resumeLiveScroll() {
    setAutoFollow(true);
    const container = scrollContainerRef.current;
    if (container) {
      container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
    }
  }

  async function copyMarkdown() {
    if (!current) return;
    try {
      await navigator.clipboard.writeText(formatTranscriptMarkdown(current));
      setCopiedMd(true);
      toast.success("Copied transcript Markdown");
      setTimeout(() => setCopiedMd(false), 1800);
    } catch {
      toast.error("Could not access clipboard");
    }
  }

  const filteredTranscript = useMemo(() => {
    if (!current) return [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return current.transcript;
    return current.transcript.filter(
      (turn) =>
        turn.text.toLowerCase().includes(q) ||
        (turn.speaker || "Participant").toLowerCase().includes(q),
    );
  }, [current, searchQuery]);

  if (!current) {
    return (
      <section className="glass-panel flex min-h-[460px] flex-col items-center justify-center rounded-2xl p-8 text-center">
          <div className="relative w-full max-w-sm overflow-hidden rounded-[22px] bg-om-night px-6 pb-6 pt-8">
          <div aria-hidden="true" className="om-halftone absolute inset-0" />
          <div
            aria-hidden="true"
            className="absolute inset-0"
            style={{ background: "radial-gradient(70% 60% at 50% 100%, rgba(43,51,255,0.45), transparent 70%)" }}
          />
          <Speakerphone state="listening" className="relative mx-auto w-[170px]" />
          <p className="om-label relative mt-4 text-white/60">Waiting for a meeting link</p>
        </div>
        <h2 className="mt-6 font-display text-2xl font-semibold text-foreground">
          Ready for your next meeting
        </h2>
        <p className="mt-2 max-w-md text-sm leading-relaxed text-ink-3">
          Paste a Google Meet or Zoom link on the left to deploy a bot, listen to live
          transcription, and answer spoken questions with cited sources.
        </p>

        <div className="mt-7 grid w-full max-w-md grid-cols-1 gap-2.5 text-left sm:grid-cols-3">
          <ReadinessChip label="Recall.ai" ok={settings.recall_configured} />
          <ReadinessChip label="AI provider" ok={settings.ai_configured} />
          <ReadinessChip label="pgvector Vaults" ok={settings.knowledge_available} optional />
        </div>

        {(!settings.recall_configured || !settings.ai_configured) && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onOpenSettings}
            className="mt-6 rounded-full border-line-strong bg-card hover:bg-accent"
          >
            Finish provider setup in Settings
          </Button>
        )}
      </section>
    );
  }

  const answerActive =
    current.answer_status === "thinking" ||
    current.answer_status === "preparing_audio" ||
    current.playback === "queued" ||
    current.playback === "delivered";

  return (
    <div className="flex flex-col gap-5">
      {/* Control Header */}
      <section className="rounded-2xl border border-line bg-card p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-4">
            {(
              <div className="grid size-16 shrink-0 place-items-center rounded-2xl bg-om-night" aria-hidden="true">
                <Speakerphone state={deviceState(current)} className="w-[46px]" />
              </div>
            )}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="truncate font-display text-xl font-semibold text-foreground sm:text-2xl">
                {current.name}
              </h2>
              <Badge
                variant="outline"
                className="border-line-strong bg-fill font-mono text-[11px] text-ink-2"
              >
                {platform(current.platform)}
              </Badge>
              <StatusPill status={current.status} label={label(current.status)} />
            </div>

            <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs text-ink-3">
              <span className="inline-flex items-center gap-1.5">
                {attachedBase ? (
                  attachedBase.allow_spoken_answers ? (
                    <Unlock className="size-3.5 text-primary" aria-hidden="true" />
                  ) : (
                    <Lock className="size-3.5 text-warning" aria-hidden="true" />
                  )
                ) : (
                  <Mic className="size-3.5 text-ink-4" aria-hidden="true" />
                )}
                {attachedBase?.name || "Meeting conversation only"}
                {attachedBase && !attachedBase.allow_spoken_answers && " (spoken answers disabled)"}
              </span>
              {current.agent_ready && (
                <span className="inline-flex items-center gap-1.5 text-primary">
                  <Volume2 className="size-3.5" aria-hidden="true" />
                  Audio playback connected
                </span>
              )}
              <span className="font-mono text-[11px] text-ink-5">
                ID {current.id.slice(0, 8)}
              </span>
            </div>
          </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              disabled={refreshing || !!busy}
              onClick={() => onRefresh(current)}
              aria-label="Refresh meeting"
              className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
            >
              <RefreshCw
                className={cn("size-3.5", refreshing && "animate-spin")}
                aria-hidden="true"
              />
            </Button>

            {isActive && (
              <>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!!busy || current.status !== "listening"}
                  onClick={() => onShare(current, !current.sharing)}
                  className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
                >
                  {busy === "share" ? (
                    <Loader2 data-icon="inline-start" className="animate-spin" />
                  ) : (
                    <MonitorUp data-icon="inline-start" />
                  )}
                  {current.sharing ? "Stop sharing" : "Share answers on screen"}
                </Button>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!!busy || current.status === "starting"}
                  onClick={() => onRecover(current)}
                  className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
                >
                  {busy === "recover" ? (
                    <Loader2 data-icon="inline-start" className="animate-spin" />
                  ) : (
                    <Radio data-icon="inline-start" />
                  )}
                  Check bot status
                </Button>

                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={!!busy || !current.provider_bot_id || current.leave_accepted}
                  onClick={() => onStop(current)}
                  className="rounded-lg"
                >
                  {busy === "stop" ? (
                    <Loader2 data-icon="inline-start" className="animate-spin" />
                  ) : (
                    <PhoneOff data-icon="inline-start" />
                  )}
                  Leave meeting
                </Button>
              </>
            )}

            {current.can_release_join && (
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={!!busy}
                    className="rounded-lg border-destructive/40 bg-destructive/10 text-danger-ink hover:bg-destructive/20 hover:text-white"
                  >
                    Release meeting slot
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent className="border-line-strong bg-card text-foreground">
                  <AlertDialogHeader>
                    <AlertDialogTitle className="font-display">
                      Release this meeting slot?
                    </AlertDialogTitle>
                    <AlertDialogDescription className="text-sm text-ink-3">
                      Check your Recall.ai workspace first. Release this slot only if no matching
                      bot exists — a remote bot could still appear later and require manual removal.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
                      Cancel
                    </AlertDialogCancel>
                    <AlertDialogAction
                      variant="destructive"
                      onClick={() => onRelease(current)}
                    >
                      Release slot
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            )}
          </div>
        </div>

        {current.leave_accepted && isActive && (
          <Alert className="mt-4 border-warning/30 bg-warning/10 text-warning-ink">
            <Loader2 className="size-4 animate-spin text-warning" />
            <AlertDescription className="text-xs">
              Recall accepted the leave request. Waiting for confirmation that the bot exited the call.
            </AlertDescription>
          </Alert>
        )}

        {current.reason && (
          <p className="mt-3 rounded-lg border border-line bg-surface-sunken px-3 py-2 text-xs text-ink-3">
            {current.reason === "join_released_by_operator"
              ? "Meeting slot released after Recall lookup found no matching bot."
              : current.reason.replaceAll("_", " ")}
          </p>
        )}
      </section>

      {agents}

      {/* Live Spoken Q&A Stage */}
      {(current.latest_question || current.answer || current.status === "listening") && (
        <SpotlightCard
          spotlightColor={answerActive ? "var(--signal-cyan)" : "var(--primary)"}
          intensity={0.12}
          borderGlow={0.5}
          className="rounded-2xl p-5 sm:p-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Sparkles className="size-4 text-primary" aria-hidden="true" />
              <h3 className="font-display text-base font-semibold text-foreground">
                Live Spoken Q&amp;A Stage
              </h3>
            </div>
            <div className="flex items-center gap-3">
              {answerActive && <AcousticWaveform bars={12} active heightClass="h-5" />}
              {(current.latest_question || current.answer) && (
                <StatusPill
                  status={current.playback || current.answer_status}
                  label={replyLabel(current, settings.ai_configured)}
                />
              )}
            </div>
          </div>

          {current.latest_question || current.answer ? (
            <div className="mt-4 flex flex-col gap-3">
              {current.latest_question && (
                <div className="rounded-xl border border-line bg-surface-sunken p-4">
                  <p className="font-mono text-[10px] tracking-wider text-ink-4 uppercase">
                    Addressed Question
                  </p>
                  <p className="mt-1 text-sm font-medium text-foreground">
                    “{current.latest_question}”
                  </p>
                </div>
              )}

              {current.answer && (
                <div className="rounded-xl border border-primary/20 bg-primary/[0.05] p-4">
                  {current.answer_question &&
                    current.answer_question !== current.latest_question && (
                      <p className="mb-1.5 text-[11px] text-warning">
                        Previous answer to “{current.answer_question}”
                      </p>
                    )}
                  {current.answer_by && (
                    <p className="mb-1 text-xs font-medium text-primary">{current.answer_by}</p>
                  )}
                  <p className="text-sm leading-relaxed text-ink-1">{current.answer}</p>
                  {current.answer_ms != null && (
                    <p className="mt-2 text-xs text-ink-4">
                      Ready to speak in {(current.answer_ms / 1000).toFixed(1)}s
                    </p>
                  )}
                  {!!current.answer_sources?.length && (
                    <div className="mt-3 flex flex-wrap gap-2" aria-label="Sources">
                      {current.answer_sources.map((source) => (
                        <Badge
                          key={source.id}
                          variant="outline"
                          className="border-line-strong bg-surface-sunken font-mono text-[10px] text-ink-2"
                        >
                          <FileText className="mr-1 size-3 text-primary" aria-hidden="true" />
                          {source.id !== source.filename && `[${source.id}] `}
                          {source.filename}
                          {source.page ? `, p. ${source.page}` : ""}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {current.skipped_question && (
                <div className="flex items-start gap-2 rounded-xl border border-warning/30 bg-warning/10 px-3.5 py-2.5 text-xs text-warning-ink">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />
                  <span>Last question skipped while busy: “{current.skipped_question}”</span>
                </div>
              )}
            </div>
          ) : (
            <div className="mt-4 flex items-center gap-4 rounded-xl border border-line bg-surface-sunken px-4 py-3.5">
              <AcousticWaveform bars={16} active heightClass="h-7" className="shrink-0" />
              <p className="text-xs text-ink-3">
                Listening live in call. Address the bot as{" "}
                <span className="font-medium text-foreground">“{current.name}, …”</span> to ask a
                spoken question.
              </p>
            </div>
          )}
        </SpotlightCard>
      )}

      {/* Post-Meeting Summary Bento */}
      {!isActive && settings.database_configured && (
        <section className="rounded-2xl border border-line bg-card p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <h3 className="font-display text-lg font-semibold text-foreground">
                Meeting summary
              </h3>
              {current.summary && current.summary_status !== "done" && (
                <StatusPill status="warning" label="Previous version" />
              )}
              {(current.summary_status === "queued" || current.summary_status === "running") && (
                <StatusPill
                  status={current.summary_status}
                  label={current.summary_status === "running" ? "Generating" : "Queued"}
                />
              )}
            </div>

            {current.summary_status === "failed" && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!!busy || !settings.ai_configured}
                onClick={() => onRetrySummary(current)}
                className="rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
              >
                <RefreshCw data-icon="inline-start" />
                Retry summary
              </Button>
            )}
          </div>

          {current.summary_status === "queued" || current.summary_status === "running" ? (
            <div className="mt-4 flex flex-col gap-3">
              <Skeleton className="h-4 w-3/4 bg-fill-strong" />
              <Skeleton className="h-4 w-full bg-fill-strong" />
              <Skeleton className="h-4 w-2/3 bg-fill-strong" />
            </div>
          ) : null}

          {current.summary && (
            <div className="mt-4 flex flex-col gap-4">
              <p className="text-sm leading-relaxed text-ink-1">{current.summary.overview}</p>
              {untracked && (current.summary.decisions.length > 0 || current.summary.action_items.length > 0) && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!!busy || !settings.ai_configured}
                  onClick={() => onRetrySummary(current)}
                  className="self-start rounded-lg border-line-strong bg-surface-sunken hover:bg-surface-raised"
                >
                  Keep track of these
                </Button>
              )}
              {outcomes ?? <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-line bg-surface-sunken p-4">
                  <h4 className="font-mono text-[11px] font-medium tracking-wider text-primary uppercase">
                    Decisions
                  </h4>
                  {current.summary.decisions.length ? (
                    <ul className="mt-2.5 flex flex-col gap-2 text-xs leading-relaxed text-ink-1">
                      {current.summary.decisions.map((decision, index) => (
                        <li key={index} className="flex items-start gap-2">
                          <CheckCircle2
                            className="mt-0.5 size-3.5 shrink-0 text-primary"
                            aria-hidden="true"
                          />
                          <span>{decision}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-xs text-ink-4">No decisions were recorded.</p>
                  )}
                </div>

                <div className="rounded-xl border border-line bg-surface-sunken p-4">
                  <h4 className="font-mono text-[11px] font-medium tracking-wider text-signal-cyan uppercase">
                    Action items
                  </h4>
                  {current.summary.action_items.length ? (
                    <ul className="mt-2.5 flex flex-col gap-2.5 text-xs leading-relaxed text-ink-1">
                      {current.summary.action_items.map((item, index) => (
                        <li key={index} className="flex flex-col gap-1">
                          <span>{item.task}</span>
                          {(item.owner || item.due) && (
                            <div className="flex flex-wrap gap-1.5 font-mono text-[10px] text-ink-3">
                              {item.owner && (
                                <span className="rounded bg-fill-strong px-1.5 py-0.5">
                                  {item.owner}
                                </span>
                              )}
                              {item.due && (
                                <span className="rounded bg-signal-cyan/10 px-1.5 py-0.5 text-info-ink">
                                  Due {item.due}
                                </span>
                              )}
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-xs text-ink-4">No action items were recorded.</p>
                  )}
                </div>
              </div>}
            </div>
          )}

          {current.summary_error && (
            <Alert variant="destructive" className="mt-4 border-destructive/35 bg-destructive/10">
              <AlertTriangle className="size-4" />
              <AlertDescription className="text-xs text-danger-ink-soft">
                {current.summary_error}
              </AlertDescription>
            </Alert>
          )}

          {!current.summary &&
            !current.summary_error &&
            current.summary_status !== "queued" &&
            current.summary_status !== "running" && (
              <p className="mt-3 text-xs text-ink-4">
                A summary appears here when a completed meeting has a transcript.
              </p>
            )}
        </section>
      )}

      {/* Transcript Panel with Sticky Auto-Follow & Search */}
      <section className="relative overflow-hidden rounded-2xl border border-line bg-card p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <h3 className="font-display text-lg font-semibold text-foreground">
              {isActive ? "Live transcript" : "Recent transcript"}
            </h3>
            <span className="rounded-full border border-line bg-fill px-2 py-0.5 font-mono text-[11px] tabular-nums text-ink-3">
              {current.transcript.length} turns
            </span>
          </div>

          {current.transcript.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {isActive && (
                <button
                  type="button"
                  onClick={() => (autoFollow ? setAutoFollow(false) : resumeLiveScroll())}
                  className={cn(
                    "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 font-mono text-[11px] transition-colors",
                    autoFollow
                      ? "border-primary/35 bg-primary/10 text-primary"
                      : "border-line-strong bg-surface-sunken text-ink-3 hover:text-foreground",
                  )}
                >
                  <ArrowDown className="size-3" aria-hidden="true" />
                  Auto-follow
                </button>
              )}

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void copyMarkdown()}
                className="h-8 rounded-lg border-line-strong bg-surface-sunken text-xs hover:bg-surface-raised"
              >
                {copiedMd ? (
                  <>
                    <Check data-icon="inline-start" className="text-primary" />
                    Copied
                  </>
                ) : (
                  <>
                    <ClipboardCopy data-icon="inline-start" />
                    Copy Markdown
                  </>
                )}
              </Button>

              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!!busy}
                onClick={() => onDownload(current, () => exportTranscript(current))}
                className="h-8 rounded-lg border-line-strong bg-surface-sunken text-xs hover:bg-surface-raised"
              >
                <Download data-icon="inline-start" />
                Download .txt
              </Button>
            </div>
          )}
        </div>

        {current.transcript.length > 0 && (
          <div className="relative mt-4">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-ink-5"
              aria-hidden="true"
            />
            <Input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Filter transcript by speaker or keyword…"
              aria-label="Search transcript"
              className="h-9 border-line bg-surface-sunken pr-9 pl-9 text-xs placeholder:text-ink-5"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                aria-label="Clear transcript filter"
                className="absolute top-1/2 right-2 -translate-y-1/2 inline-flex size-6 items-center justify-center rounded text-ink-4 hover:bg-fill-strong hover:text-foreground"
              >
                <X className="size-3.5" />
              </button>
            )}
          </div>
        )}

        {current.transcript.length === 0 ? (
          <div className="mt-4 flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-line bg-surface-sunken/60 px-4 py-10 text-center">
            <Mic className="size-5 text-ink-5" aria-hidden="true" />
            <p className="text-xs text-ink-3">Waiting for speech from the meeting.</p>
          </div>
        ) : filteredTranscript.length === 0 ? (
          <p className="mt-5 text-center text-xs text-ink-4">
            No transcript turns match “{searchQuery}”.
          </p>
        ) : (
          <div className="relative mt-4">
            <div
              ref={scrollContainerRef}
              onScroll={handleTranscriptScroll}
              className="obsidian-scroll max-h-[540px] overflow-y-auto pr-2"
            >
              <ol className="flex flex-col divide-y divide-line">
                {filteredTranscript.map((turn, index) => (
                  <li
                    key={`${turn.speaker_id}-${turn.start_seconds}-${index}`}
                    className="grid grid-cols-[64px_1fr] gap-3 py-3.5"
                  >
                    <time className="pt-0.5 font-mono text-[11px] tabular-nums text-ink-4">
                      {nameForTime(turn.start_seconds)}
                    </time>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={cn(
                            "inline-grid size-5 shrink-0 place-items-center rounded-md border font-mono text-[9px] font-semibold",
                            speakerStyle(turn.speaker_id),
                          )}
                          aria-hidden="true"
                        >
                          {speakerInitials(turn.speaker)}
                        </span>
                        <strong className="text-xs font-semibold text-foreground">
                          {renderHighlighted(turn.speaker || "Participant", searchQuery)}
                        </strong>
                      </div>
                      <p className="mt-1.5 text-sm leading-relaxed text-ink-1 [overflow-wrap:anywhere]">
                        {renderHighlighted(turn.text, searchQuery)}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>

            {isActive && !autoFollow && !searchQuery.trim() && (
              <div className="pointer-events-none sticky bottom-3 flex justify-center pt-2">
                <Button
                  type="button"
                  size="sm"
                  onClick={resumeLiveScroll}
                  className="pointer-events-auto h-8 rounded-full bg-primary px-4 text-xs font-semibold text-primary-foreground shadow-[0_8px_28px_-6px_color-mix(in_srgb,var(--glow)_65%,transparent)] hover:bg-primary/90"
                >
                  Resume live scroll
                  <ArrowDown data-icon="inline-end" />
                </Button>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Archive Deletion Zone */}
      {!isActive && settings.database_configured && (
        <div className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/20 bg-destructive/[0.04] px-5 py-4">
          <div>
            <p className="text-xs font-semibold text-danger-ink-soft">Delete archived meeting</p>
            <p className="text-[11px] text-ink-3">
              Permanently removes this session, its transcript, its summary, and what was decided in it.
            </p>
          </div>
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!!busy}
                className="shrink-0 rounded-lg border-destructive/40 bg-destructive/10 text-danger-ink hover:bg-destructive/20 hover:text-white"
              >
                <Trash2 data-icon="inline-start" />
                Delete meeting
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent className="border-line-strong bg-card text-foreground">
              <AlertDialogHeader>
                <AlertDialogTitle className="font-display">
                  Delete this meeting archive?
                </AlertDialogTitle>
                <AlertDialogDescription className="text-sm text-ink-3">
                  “{current.name}”, its full transcript, its summary, and what was decided in it will be
                  deleted permanently. This cannot be undone.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
                  Cancel
                </AlertDialogCancel>
                <AlertDialogAction variant="destructive" onClick={() => onDelete(current)}>
                  Delete permanently
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      )}
    </div>
  );
}

function ReadinessChip({
  label: chipLabel,
  ok,
  optional = false,
}: {
  label: string;
  ok: boolean;
  optional?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-line bg-sidebar px-3 py-2.5 text-xs">
      <span className="text-ink-2">{chipLabel}</span>
      <span
        className={cn(
          "font-mono text-[10px]",
          ok ? "text-primary" : optional ? "text-ink-4" : "text-warning",
        )}
      >
        {ok ? "Ready" : optional ? "Optional" : "Setup"}
      </span>
    </div>
  );
}

/** Maps the live session onto the speakerphone's lights in the new UI. */
function deviceState(session: Session): DeviceState {
  if (session.playback === "delivered") return "speaking";
  if (session.answer_status === "thinking" || session.answer_status === "preparing_audio") return "thinking";
  if (session.status === "listening") return "listening";
  return "idle";
}
