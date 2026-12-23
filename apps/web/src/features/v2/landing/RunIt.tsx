"use client";

import { AnimatePresence, motion } from "motion/react";
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { EASE, Reveal, REPO_URL } from "./primitives";

const TABS = [
  {
    id: "start",
    label: "Start it",
    note: "Needs Docker. Fill in the generated secrets in .env first; the quick start lists them.",
    lines: [
      "git clone https://github.com/Chirag363/OpenMeet.git",
      "cd OpenMeet && cp .env.example .env",
      "docker compose up -d --build",
    ],
    copy: true,
  },
  {
    id: "join",
    label: "Join a call",
    note: "The CLI asks for the meeting link with input hidden, then reports the bot's status.",
    lines: ["./bin/openmeet join", "./bin/openmeet status", "./bin/openmeet leave"],
    copy: true,
  },
  {
    id: "ask",
    label: "Ask a question",
    note: "Say its name first. Anything that doesn't start with “OpenMeet,” is left alone.",
    lines: [
      "OpenMeet, what did we decide?",
      "OpenMeet, what are the action items so far?",
      "OpenMeet, does the Team plan include SSO?",
    ],
    copy: false,
  },
  {
    id: "agent",
    label: "Connect an agent",
    note: "Planned with the agent gateway: any MCP client gets these tools with a scoped, revocable token.",
    lines: [
      "openmeet.join_meeting",
      "openmeet.get_transcript",
      "openmeet.request_to_speak",
      "openmeet.speak",
      "openmeet.share_screen",
      "openmeet.get_decisions",
    ],
    copy: false,
  },
] as const;

const PREFIX: Record<(typeof TABS)[number]["id"], string> = { start: "$ ", join: "$ ", ask: "“ ", agent: "→ " };
const HEADER: Record<(typeof TABS)[number]["id"], string> = {
  start: "Terminal",
  join: "Terminal",
  ask: "In the call",
  agent: "MCP tools · planned",
};

export function RunIt() {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("start");
  const [copied, setCopied] = useState(false);
  const current = TABS.find((item) => item.id === tab) ?? TABS[0];

  async function copy() {
    try {
      await navigator.clipboard.writeText(current.lines.join("\n"));
      setCopied(true);
      toast.success("Commands copied");
      setTimeout(() => setCopied(false), 1600);
    } catch {
      toast.error("Copy is blocked in this browser. Select the text instead.");
    }
  }

  return (
    <section id="run-it" className="scroll-mt-20 bg-om-paper py-24 sm:py-32">
      <div className="mx-auto grid max-w-7xl gap-12 px-4 sm:px-8 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
        <Reveal>
          <p className="om-label text-om-ink-soft">Self-host</p>
          <h2 className="mt-4 text-[clamp(2.5rem,5vw,4.25rem)] font-semibold leading-[0.95]">
            Your server, three commands.
          </h2>
          <p className="mt-5 max-w-md text-[17px] leading-relaxed text-om-ink-soft">
            Docker Compose starts PostgreSQL with pgvector, the API, the worker, and this dashboard. Drive it from the
            console, the terminal, or, soon, from your own agent.
          </p>
          <a
            href={`${REPO_URL}#quick-start`}
            target="_blank"
            rel="noreferrer"
            className="om-label mt-8 inline-flex items-center gap-2 text-om-signal underline-offset-4 hover:underline"
          >
            Read the quick start
          </a>
        </Reveal>

        <Reveal delay={0.1} className="min-w-0">
          <div role="tablist" aria-label="Setup steps" className="inline-flex max-w-full flex-wrap gap-1 rounded-[22px] bg-om-card p-1 ring-1 ring-inset ring-om-line sm:rounded-full">
            {TABS.map((item) => (
              <button
                key={item.id}
                role="tab"
                type="button"
                aria-selected={item.id === tab}
                onClick={() => setTab(item.id)}
                className={cn(
                  "om-label relative h-10 rounded-full px-4 transition-colors",
                  item.id === tab ? "text-white" : "text-om-ink-soft hover:text-om-ink",
                )}
              >
                {item.id === tab && (
                  <motion.span layoutId="om-tab" className="absolute inset-0 rounded-full bg-om-ink" transition={{ type: "spring", stiffness: 420, damping: 34 }} />
                )}
                <span className="relative">{item.label}</span>
              </button>
            ))}
          </div>

          <div role="tabpanel" className="om-dark mt-4 overflow-hidden rounded-[22px] bg-om-night text-white">
            <div className="flex items-center justify-between border-b border-white/10 px-5 py-3">
              <span className="om-label text-white/55">{HEADER[current.id]}</span>
              {current.copy && (
                <button
                  type="button"
                  onClick={() => void copy()}
                  className="om-label inline-flex h-9 items-center gap-1.5 rounded-full px-3 text-white/75 transition-colors hover:bg-white/10 hover:text-white"
                >
                  {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                  {copied ? "Copied" : "Copy"}
                </button>
              )}
            </div>
            <AnimatePresence mode="wait">
              <motion.div
                key={current.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, transition: { duration: 0.12 } }}
                transition={{ duration: 0.3, ease: EASE }}
                className="px-5 py-6"
              >
                <pre className="overflow-x-auto font-[family-name:var(--font-om-mono)] text-[14px] leading-8">
                  {current.lines.map((line) => (
                    <div key={line}>
                      <span className="select-none text-om-signal-soft/60">{PREFIX[current.id]}</span>
                      {line}
                      {current.id === "ask" && <span className="select-none text-om-signal-soft/60"> ”</span>}
                    </div>
                  ))}
                </pre>
                <p className="mt-5 text-[14px] leading-relaxed text-white/60">{current.note}</p>
              </motion.div>
            </AnimatePresence>
          </div>
        </Reveal>
      </div>
    </section>
  );
}
