"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { MeetingActions } from "@/features/actions/MeetingActions";
import { HandoverCard } from "@/features/agents/HandoverCard";
import { MeetingAgents } from "@/features/agents/MeetingAgents";
import { PrivateChat } from "@/features/agents/PrivateChat";
import { useConsole } from "@/features/console/ConsoleProvider";
import { usePoll } from "@/features/console/usePoll";
import { Replay } from "@/features/proactive/Replay";
import { api, ApiError, type Session } from "@/lib/api";
import { MeetingDetail } from "./MeetingDetail";
import { terminal } from "./types";
import { useSelectedMeeting } from "./useSelectedMeeting";

/** True once nothing about a finished meeting will change again. */
function settled(session: Session, databaseConfigured: boolean) {
  if (!terminal(session.status)) return false;
  if (session.summary_status === "queued" || session.summary_status === "running") return false;
  if (!databaseConfigured) return true;
  if (session.summary_status === "done" || session.summary_status === "failed") return true;
  return session.transcript.length === 0 && !session.summary_status;
}

export function MeetingPage() {
  const router = useRouter();
  const { settings, bases, setSessions, feed, busy, perform, report } = useConsole();
  const selected = useSelectedMeeting();
  const [meeting, setMeeting] = useState<Session | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const current = meeting?.id === selected ? meeting : null;

  function show(session: Session) {
    setMeeting(session);
    setSessions((items) => items.map((item) => (item.id === session.id ? session : item)));
  }

  function remove(id: string) {
    setSessions((items) => items.filter((item) => item.id !== id));
    router.replace("/console");
  }

  usePoll<Session>({
    path: selected ? `sessions/${selected}` : null,
    // Asking for a new summary makes a settled meeting change again.
    restart: `${feed.version} ${current?.summary_status === "queued"}`,
    onData: (session) => {
      show(session);
      if (settled(session, settings.database_configured)) return null;
      if (terminal(session.status)) return 3000;
      return feed.connected ? 10_000 : 1600; // Events bring the news. This covers what they do not.
    },
    onError: (failure) => {
      if (failure instanceof ApiError && failure.status === 404) {
        toast.error("That meeting no longer exists");
        remove(selected);
      } else report(failure);
    },
  });

  /** Runs an action that returns the updated meeting. */
  const act = (name: string, session: Session, path: string, done: string, method = "POST") =>
    void perform(name, async () => {
      show(await api<Session>(`sessions/${session.id}/${path}`, method));
      toast.success(done);
    });

  async function refresh(session: Session) {
    setRefreshing(true);
    try {
      show(await api<Session>(`sessions/${session.id}`));
      report(null);
    } catch (failure) {
      report(failure);
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <MeetingDetail
      current={current}
      attachedBase={bases.find((base) => base.id === current?.knowledge_id)}
      settings={settings}
      busy={busy}
      refreshing={refreshing}
      agents={
        current && (
          <>
            <MeetingActions key={current.id} meetingId={current.id} />
            <MeetingAgents session={current} onChange={show} />
            {(current.status === "listening" || (current.handover && !terminal(current.status))) && (
              <HandoverCard key={`handover ${current.id}`} session={current} onChange={show} />
            )}
            {settings.database_configured && <PrivateChat key={`chat ${current.id}`} session={current} />}
            {terminal(current.status) && current.transcript.length > 0 && (
              <Replay key={`replay ${current.id}`} meetingId={current.id} />
            )}
          </>
        )
      }
      onStop={(session) => act("stop", session, "stop", "Leave request sent")}
      onRecover={(session) => act("recover", session, "recover", "Bot status refreshed")}
      onShare={(session, share) =>
        act(
          "share", session, "share", share ? "Sharing answers in the meeting" : "Stopped sharing",
          share ? "POST" : "DELETE",
        )
      }
      onRelease={(session) => act("release", session, "release-join", "Meeting slot released")}
      onRetrySummary={(session) =>
        void perform("summary", async () => {
          await api(`sessions/${session.id}/summary/retry`, "POST");
          setMeeting({ ...session, summary_status: "queued", summary_error: null });
          toast.success("Summary regeneration queued");
        })
      }
      onRefresh={(session) => void refresh(session)}
      onDownload={(_session, download) => void perform("download", download)}
      onDelete={(session) =>
        void perform("delete", async () => {
          await api(`sessions/${session.id}`, "DELETE");
          remove(session.id);
          toast.success("Meeting deleted");
        })
      }
      onOpenSettings={() => router.push("/console/settings")}
    />
  );
}
