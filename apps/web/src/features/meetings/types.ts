import { api, type Source, type Summary } from "../../lib/api";

export type SessionItem = {
  id: string;
  platform: string;
  status: string;
  name: string;
  created_at?: string;
};

export type TranscriptTurn = {
  speaker_id: number;
  speaker: string | null;
  text: string;
  start_seconds: number;
};

export type Session = SessionItem & {
  reason: string | null;
  agent_ready: boolean;
  provider_bot_id: string | null;
  leave_accepted: boolean;
  can_release_join: boolean;
  playback: string | null;
  latest_question: string | null;
  skipped_question: string | null;
  answer_question: string | null;
  answer: string | null;
  answer_status: string | null;
  answer_sources: Source[];
  knowledge_id: string | null;
  summary?: Summary | null;
  summary_status?: string | null;
  summary_error?: string | null;
  transcript: TranscriptTurn[];
};

const labels: Record<string, string> = {
  starting: "Starting",
  joining: "Joining",
  join_unconfirmed: "Join unconfirmed",
  waiting_room: "Waiting for admission",
  in_call: "In call",
  listening: "Listening",
  capture_denied: "Capture denied",
  stopping: "Leaving",
  ended: "Ended",
  failed: "Failed",
  thinking: "Preparing an answer",
  preparing_audio: "Generating voice",
  ready: "Answer ready",
  answer_failed: "Answer generation failed",
  audio_failed: "Voice generation failed",
  pending: "Waiting to answer",
  interrupted: "Answer interrupted",
  cancelled: "Cancelled",
  queued: "Voice queued",
  delivered: "Sent to playback agent",
  played: "Playback agent confirmed",
  expired: "Playback unconfirmed",
  saved: "Saved answer",
  retrieval_failed: "Could not search the attached knowledge base",
  answer_save_failed: "Could not save the answer",
};

export const terminal = (status: string) => status === "ended" || status === "failed";
export const platform = (name: string) => (name === "google_meet" ? "Google Meet" : "Zoom");
export const label = (name: string | null) => (name ? labels[name] || name : "");
export const nameForTime = (seconds: number) => {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

export function replyLabel(session: Session, openaiConfigured: boolean) {
  const status = session.answer_status;
  if (status === "interrupted") return label(status);
  if (!openaiConfigured && (status === "pending" || !status)) return "Set up OpenAI to answer questions";
  if (status === "pending") return label(status);
  if (session.playback === "failed") return "Playback failed";
  return label(session.playback) || label(status) || "Waiting for the answer";
}

export async function exportTranscript(session: Session) {
  const result = await api<{ name: string; transcript: TranscriptTurn[] }>(
    `sessions/${session.id}/transcript`,
  );
  const text = result.transcript
    .map((turn) => `[${nameForTime(turn.start_seconds)}] ${turn.speaker || "Participant"}\n${turn.text}`)
    .join("\n\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const download = Object.assign(document.createElement("a"), {
    href: url,
    download: `openmeet-${session.id.slice(0, 8)}-transcript.txt`,
  });
  download.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
