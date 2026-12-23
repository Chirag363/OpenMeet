"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { REPO_URL } from "./primitives";

gsap.registerPlugin(ScrollTrigger, useGSAP);

type Status = "Shipped" | "In progress" | "Planned";

const PHASES: { phase: string; title: string; body: string; status: Status }[] = [
  {
    phase: "Now",
    title: "A complete self-hosted assistant",
    body: "Joins Meet and Zoom, answers when addressed, cites approved documents, archives transcripts and summaries. Console and CLI.",
    status: "Shipped",
  },
  {
    phase: "Phase 0",
    title: "Proven on live calls",
    body: "Measured joins, answers, and voice latency on real Google Meet and Zoom calls.",
    status: "In progress",
  },
  {
    phase: "Phase 1",
    title: "Core meeting skills",
    body: "Say “OpenMeet, stop” to cut it off, share a safe presentation screen, and trace every turn.",
    status: "In progress",
  },
  {
    phase: "Phase 2",
    title: "A harness, not a monolith",
    body: "Clean boundaries for transports, agents, and a typed meeting event bus. The built-in assistant becomes the first client.",
    status: "In progress",
  },
  {
    phase: "Phase 3",
    title: "The agent gateway",
    body: "MCP and live events. Many agents share one bot, take turns through a speech queue, and say who they speak for.",
    status: "In progress",
  },
  {
    phase: "Phase 4",
    title: "Guided setup and SDKs",
    body: "A setup wizard for standalone or agent mode, more model providers, and Python and TypeScript clients.",
    status: "In progress",
  },
  {
    phase: "Phase 5",
    title: "Actions from the meeting",
    body: "Tickets, issues, and to-dos created mid-call, routed to the right agent or tool, with your approval for every change.",
    status: "In progress",
  },
  {
    phase: "Phase 6",
    title: "Handover between people and agents",
    body: "Leave early and hand the floor to your agent with clear limits, then take it back. Notes appear when something you have fits the conversation.",
    status: "In progress",
  },
  {
    phase: "Phase 7",
    title: "Decisions that get done",
    body: "A decision history across meetings, and commitments tracked to the ticket or pull request that closes them.",
    status: "Planned",
  },
  {
    phase: "Phase 8",
    title: "Improves with review, scales out",
    body: "Replay tests score every change, improvements ship only when you approve them, and many meetings run at once.",
    status: "Planned",
  },
];

const BADGE: Record<Status, string> = {
  Shipped: "bg-om-signal text-white",
  "In progress": "bg-om-tally text-white",
  Planned: "bg-om-paper text-om-ink-soft ring-1 ring-inset ring-om-line",
};

export function Roadmap() {
  const section = useRef<HTMLElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const [sideways, setSideways] = useState(false);

  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add("(min-width: 1024px) and (prefers-reduced-motion: no-preference)", () => {
      setSideways(true);
      return () => setSideways(false);
    });
    return () => mm.revert();
  });

  useGSAP(
    () => {
      if (!sideways || !track.current) return;
      const distance = () => Math.max(0, track.current!.scrollWidth - window.innerWidth + 64);
      gsap.to(track.current, {
        x: () => -distance(),
        ease: "none",
        scrollTrigger: {
          trigger: section.current,
          start: "top top",
          end: () => `+=${distance()}`,
          pin: true,
          scrub: 0.6,
          invalidateOnRefresh: true,
          onUpdate(self) {
            if (bar.current) bar.current.style.transform = `scaleX(${self.progress})`;
          },
        },
      });
    },
    { dependencies: [sideways], revertOnUpdate: true },
  );

  return (
    <section id="roadmap" ref={section} className="scroll-mt-20 overflow-hidden border-t border-om-line bg-om-paper">
      <div className={cn("flex flex-col justify-center py-24", sideways && "h-dvh py-16")}>
        <div className="mx-auto w-full max-w-7xl px-4 sm:px-8">
          <p className="om-label text-om-ink-soft">Roadmap</p>
          <div className="mt-4 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
            <h2 className="max-w-3xl text-[clamp(2.5rem,5vw,4.25rem)] font-semibold leading-[0.95]">
              From one assistant to a room full of agents.
            </h2>
            <a
              href={`${REPO_URL}/blob/main/docs/architecture.md`}
              target="_blank"
              rel="noreferrer"
              className="om-label text-om-signal underline-offset-4 hover:underline"
            >
              Read the architecture
            </a>
          </div>
        </div>

        <div
          ref={track}
          className={cn(
            "mt-12 gap-4 px-4 sm:px-8",
            sideways ? "flex w-max pl-[max(2rem,calc((100vw-80rem)/2+2rem))]" : "mx-auto grid max-w-7xl md:grid-cols-2",
          )}
        >
          {PHASES.map((item) => (
            <article
              key={item.phase}
              className={cn(
                "flex flex-col rounded-[22px] border border-om-line bg-om-card p-7",
                sideways && "w-[360px] shrink-0",
                item.status === "Shipped" && "border-transparent bg-om-night text-white",
              )}
            >
              <div className="flex items-center justify-between gap-3">
                <span className={cn("om-label", item.status === "Shipped" ? "text-white/60" : "text-om-ink-soft")}>{item.phase}</span>
                <span className={cn("om-label rounded-full px-2.5 py-1 text-[10px]", BADGE[item.status])}>{item.status}</span>
              </div>
              <h3 className="mt-10 text-[28px] font-semibold leading-[1.02]">{item.title}</h3>
              <p className={cn("mt-3 text-[15px] leading-relaxed", item.status === "Shipped" ? "text-white/70" : "text-om-ink-soft")}>
                {item.body}
              </p>
            </article>
          ))}
        </div>

        {sideways && (
          <div className="mx-auto mt-10 h-[3px] w-full max-w-7xl px-8" aria-hidden="true">
            <div className="h-full rounded-full bg-om-line">
              <div ref={bar} className="h-full origin-left rounded-full bg-om-signal" style={{ transform: "scaleX(0)" }} />
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
