import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Radio,
  XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

export type StatusTone = "live" | "working" | "warning" | "danger" | "neutral";

const TONE_MAP: Record<string, StatusTone> = {
  listening: "live",
  in_call: "live",
  played: "live",
  spoken: "live",
  ready: "live",
  done: "live",
  saved: "live",
  operational: "live",
  starting: "working",
  joining: "working",
  thinking: "working",
  preparing_audio: "working",
  queued: "working",
  running: "working",
  delivered: "working",
  waiting_room: "warning",
  join_unconfirmed: "warning",
  stopping: "warning",
  pending: "warning",
  expired: "warning",
  awaiting_approval: "warning",
  on_screen: "live",
  unconfirmed: "warning",
  speaking: "working",
  agent_left: "danger",
  interrupted: "warning",
  failed: "danger",
  capture_denied: "danger",
  answer_failed: "danger",
  audio_failed: "danger",
  retrieval_failed: "danger",
  answer_save_failed: "danger",
  unavailable: "danger",
  ended: "neutral",
  cancelled: "neutral",
};

const TONE_STYLES: Record<StatusTone, string> = {
  live: "border-primary/30 bg-primary/10 text-primary",
  working: "border-signal-cyan/30 bg-signal-cyan/10 text-info-ink",
  warning: "border-warning/30 bg-warning/10 text-warning-ink",
  danger: "border-destructive/30 bg-destructive/10 text-danger-ink",
  neutral: "border-line-strong bg-fill text-ink-3",
};

export function resolveStatusTone(status: string | null | undefined, explicit?: StatusTone): StatusTone {
  if (explicit) return explicit;
  if (!status) return "neutral";
  return TONE_MAP[status] ?? "neutral";
}

export function StatusPill({
  status,
  label,
  tone,
  className,
}: {
  status?: string | null;
  label: string;
  tone?: StatusTone;
  className?: string;
}) {
  const resolved = resolveStatusTone(status, tone);

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium tracking-[0.01em] whitespace-nowrap",
        TONE_STYLES[resolved],
        className,
      )}
    >
      {resolved === "live" ? (
        <span className="relative flex size-2 shrink-0" aria-hidden="true">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-primary opacity-55 motion-reduce:hidden" />
          <span className="relative inline-flex size-2 rounded-full bg-primary" />
        </span>
      ) : resolved === "working" ? (
        <Loader2 className="size-3 shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      ) : resolved === "warning" ? (
        <AlertTriangle className="size-3 shrink-0" aria-hidden="true" />
      ) : resolved === "danger" ? (
        <XCircle className="size-3 shrink-0" aria-hidden="true" />
      ) : status === "ended" ? (
        <CheckCircle2 className="size-3 shrink-0 opacity-75" aria-hidden="true" />
      ) : status === "listening" ? (
        <Radio className="size-3 shrink-0" aria-hidden="true" />
      ) : (
        <Clock className="size-3 shrink-0 opacity-75" aria-hidden="true" />
      )}
      <span>{label}</span>
    </span>
  );
}
