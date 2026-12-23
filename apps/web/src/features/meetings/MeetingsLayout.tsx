"use client";

import { motion } from "motion/react";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useRef } from "react";
import { toast } from "sonner";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type Session } from "@/lib/api";
import { JoinMeetingForm } from "./JoinMeetingForm";
import { MeetingHistory } from "./MeetingHistory";
import { platform } from "./types";
import { meetingPage, useSelectedMeeting } from "./useSelectedMeeting";

const RISE = {
  hidden: { opacity: 0, y: 14 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] as const } },
};

/** The join form and history stay in place while the meeting beside them changes. */
export function MeetingsLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { settings, bases, indexing, sessions, setSessions, live, busy, perform } = useConsole();
  const selected = useSelectedMeeting();
  const joinAttempt = useRef<{ id: string; payload: string } | null>(null);

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const request = { ...values, knowledge_id: values.knowledge_id || null };
    const payload = JSON.stringify(request);
    // Retrying the same form reuses its ID, so a lost response cannot send a second bot.
    const previous = joinAttempt.current;
    const attempt = previous?.payload === payload ? previous : { id: crypto.randomUUID(), payload };
    joinAttempt.current = attempt;
    void perform("join", async () => {
      const current = await api<Session>(`sessions/${attempt.id}`, "PUT", request);
      joinAttempt.current = null;
      setSessions((items) => [current, ...items.filter((item) => item.id !== current.id)]);
      router.push(meetingPage(current.id));
      if (current.status !== "failed") {
        form.reset();
        toast.success(`Joining ${platform(current.platform)} as ${current.name}`);
      }
    });
  }

  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[340px_minmax(0,1fr)]">
      <motion.div
        className="flex flex-col gap-5"
        initial="hidden"
        animate="shown"
        variants={{ shown: { transition: { staggerChildren: 0.08 } } }}
      >
        <motion.div variants={RISE}>
          <JoinMeetingForm
            bases={bases}
            knowledgeAvailable={settings.knowledge_available}
            indexing={indexing}
            recallConfigured={settings.recall_configured}
            busy={busy}
            active={live !== null}
            onJoin={join}
            onOpenSettings={() => router.push("/console/setup")}
          />
        </motion.div>
        <motion.div variants={RISE}>
          <MeetingHistory sessions={sessions} selected={selected} />
        </motion.div>
      </motion.div>
      <motion.div initial="hidden" animate="shown" variants={RISE} transition={{ delay: 0.12 }}>
        {children}
      </motion.div>
    </div>
  );
}
