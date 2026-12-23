"use client";

import { AnimatePresence, motion, useInView, useReducedMotion } from "motion/react";
import { ArrowRight, FileText, GitPullRequest } from "lucide-react";
import { type RefObject, useEffect, useRef, useState } from "react";
import Noise from "@/components/Noise";
import { cn } from "@/lib/utils";
import { AGENTS, type DeviceState, Speakerphone } from "../Speakerphone";
import { LetterHeading } from "./LetterHeading";
import { EASE, GithubMark, Pill, REPO_URL } from "./primitives";

type Phase = "listening" | "question" | "thinking" | "speaking";

const SCRIPTS = [
  {
    speaker: "Priya",
    tint: "bg-om-sage",
    address: "OpenMeet,",
    question: "what did we decide about the launch date?",
    agent: 0,
    answer: "March 12, once Dana confirms the billing fix.",
    source: { icon: FileText, label: "This call · 14:32" },
  },
  {
    speaker: "Marco",
    tint: "bg-om-ochre",
    address: "Chirag’s agent,",
    question: "is the API migration ready?",
    agent: 1,
    answer: "Speaking for Chirag: staging checks passed. It’s ready for Friday’s window.",
    source: { icon: GitPullRequest, label: "PR #214 · checks passed" },
  },
];

const TIMING: Record<Phase, number> = { listening: 1600, question: 2400, thinking: 1200, speaking: 4400 };
const NEXT: Record<Phase, Phase> = { listening: "question", question: "thinking", thinking: "speaking", speaking: "listening" };

function useConversation(running: boolean, still: boolean) {
  // With reduced motion the exchange is shown complete and static; otherwise it starts by listening.
  const [phase, setPhase] = useState<Phase>(still ? "speaking" : "listening");
  const [turn, setTurn] = useState(0);

  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(() => {
      if (phase === "speaking") setTurn((value) => (value + 1) % SCRIPTS.length);
      setPhase(NEXT[phase]);
    }, TIMING[phase]);
    return () => clearTimeout(timer);
  }, [phase, running]);

  return { phase, script: SCRIPTS[turn] };
}

export function Hero({
  sessionActive,
  deviceRef,
  ready,
}: {
  sessionActive: boolean;
  deviceRef: RefObject<HTMLDivElement | null>;
  ready: boolean;
}) {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const inView = useInView(ref, { amount: 0.25 });
  const { phase, script } = useConversation(ready && inView && !reduce, Boolean(reduce));
  const asked = phase !== "listening";
  const answered = phase === "speaking";
  const device: DeviceState = phase === "question" ? "idle" : phase;
  const speaker = AGENTS[script.agent];

  return (
    <section ref={ref} className="om-dark relative bg-om-night text-white">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
        <div
          className="absolute inset-0"
          style={{
            background:
              "radial-gradient(70% 55% at 50% 100%, rgba(43,51,255,0.55), transparent 70%), radial-gradient(38% 40% at 88% 8%, rgba(255,91,46,0.2), transparent 70%), radial-gradient(40% 45% at 6% 30%, rgba(122,75,140,0.35), transparent 72%)",
          }}
        />
        <div className="om-halftone absolute inset-0" />
        <div className="om-halftone-top absolute inset-0" />
        <Noise opacity={0.09} fps={0} blendMode="overlay" size={1.4} />
      </div>

      <div className="relative mx-auto max-w-7xl px-4 pt-32 text-center sm:px-8 sm:pt-[7.5rem]">
        <motion.p
          initial={{ opacity: 0 }}
          animate={ready ? { opacity: 1 } : undefined}
          transition={{ duration: 0.6, ease: EASE }}
          className="om-label mx-auto max-w-xs text-balance text-white/75 sm:max-w-none"
        >
          <span className="mr-2 inline-block size-1.5 rounded-full bg-om-tally align-middle" aria-hidden="true" />
          The open-source meeting harness for AI agents
        </motion.p>

        <LetterHeading
          lines={["One seat at the table", "for every AI agent."]}
          play={ready}
          className="mx-auto mt-5 text-[clamp(3.1rem,8.6vw,6.75rem)] font-semibold leading-[0.94] tracking-[-0.045em] [font-stretch:76%]"
        />

        <motion.p
          initial={{ opacity: 0, y: 16 }}
          animate={ready ? { opacity: 1, y: 0 } : undefined}
          transition={{ duration: 0.7, delay: 0.75, ease: EASE }}
          className="mx-auto mt-6 max-w-[40rem] text-[17px] leading-relaxed text-white/75 sm:text-lg"
        >
          OpenMeet joins Google Meet and Zoom once, then gives AI agents a fair way to take part: they listen,
          wait their turn, say who they speak for, and never read out what they shouldn’t. You host it.
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={ready ? { opacity: 1, y: 0 } : undefined}
          transition={{ duration: 0.7, delay: 0.9, ease: EASE }}
          className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row"
        >
          <Pill href="/console">
            {sessionActive ? "Back to console" : "Open console"}
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </Pill>
          <Pill href={REPO_URL} tone="ghost">
            <GithubMark className="size-3.5" />
            View on GitHub
          </Pill>
        </motion.div>
      </div>

      {/* The table: a paper slab with one device and the agents speaking through it. */}
      <div className="relative mt-10 sm:mt-12">
        <div aria-hidden="true" className="absolute inset-0 overflow-hidden">
          <div className="absolute inset-x-0 bottom-0 h-[40%] rounded-t-[28px] bg-om-paper shadow-[0_-1px_0_rgba(255,255,255,0.6),0_-30px_80px_-30px_rgba(0,0,0,0.6)] sm:mx-6 lg:mx-10" />
        </div>
        <p className="sr-only">
          Example: a participant asks “{script.address} {script.question}” and {speaker.name} answers “{script.answer}”.
        </p>

        <div className="relative mx-auto grid max-w-6xl grid-cols-1 items-end gap-6 px-4 pb-12 sm:px-8 lg:grid-cols-[1fr_auto_1fr] lg:gap-10">
          <div aria-hidden="true" className="contents">
            <div className="om-bubble-col order-2 flex justify-center lg:order-1 lg:justify-end lg:pb-28">
              <AnimatePresence mode="wait">
                {asked && (
                  <motion.div
                    key={`q-${script.speaker}`}
                    initial={{ opacity: 0, y: 14, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: -8, transition: { duration: 0.25 } }}
                    transition={{ duration: 0.5, ease: EASE }}
                    className="om-bubble w-full max-w-sm rounded-2xl bg-white/90 p-4 text-left text-om-ink shadow-[0_24px_48px_-24px_rgba(5,6,25,0.6)] ring-1 ring-black/5 backdrop-blur-md"
                  >
                    <div className="flex items-center gap-2">
                      <span className={cn("grid size-6 place-items-center rounded-full text-[11px] font-semibold text-white", script.tint)}>
                        {script.speaker[0]}
                      </span>
                      <span className="om-label opacity-70">{script.speaker}</span>
                    </div>
                    <p className="mt-2 text-[15px] leading-snug">
                      <mark className="rounded-[4px] bg-om-signal px-1 text-white">{script.address}</mark> {script.question}
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            <div className="om-bubble-col order-3 flex justify-center lg:order-3 lg:justify-start lg:pb-28">
              <AnimatePresence mode="wait">
                {answered && (
                  <motion.div
                    key={`a-${script.speaker}`}
                    initial={{ opacity: 0, y: 14, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: -8, transition: { duration: 0.25 } }}
                    transition={{ duration: 0.5, ease: EASE }}
                    className="om-bubble w-full max-w-sm rounded-2xl bg-om-ink p-4 text-left text-white shadow-[0_24px_48px_-24px_rgba(5,6,25,0.7)]"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <span className="om-label flex items-center gap-2 text-white/75">
                        <span className="size-1.5 rounded-full" style={{ background: speaker.color }} />
                        {speaker.name} · {speaker.role}
                      </span>
                      <Bars color={speaker.color} />
                    </div>
                    <p className="mt-2 text-[15px] leading-snug">{script.answer}</p>
                    <p className="om-label mt-3 inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-1 text-[10.5px] text-white/80">
                      <script.source.icon className="size-3" />
                      {script.source.label}
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 60 }}
            animate={ready ? { opacity: 1, y: 0 } : undefined}
            transition={{ type: "spring", stiffness: 90, damping: 14, delay: 0.7 }}
            className="relative order-1 flex justify-center lg:order-2"
          >
            <div ref={deviceRef} className="relative z-30 will-change-transform">
              <Speakerphone state={device} agent={script.agent} />
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}

export function Bars({ color = "#DCDDFF" }: { color?: string }) {
  return (
    <span className="flex h-4 items-center gap-[3px]" aria-hidden="true">
      {[0.2, 0.55, 0.1, 0.7, 0.35, 0.05, 0.45].map((delay) => (
        <span key={delay} className="om-bar h-full w-[3px] rounded-full" style={{ animationDelay: `${delay}s`, background: color }} />
      ))}
    </span>
  );
}
