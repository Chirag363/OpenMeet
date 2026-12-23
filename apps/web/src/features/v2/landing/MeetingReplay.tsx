"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { AnimatePresence, motion, type Variants } from "motion/react";
import { Check, Lock, Radio } from "lucide-react";
import { useRef, useState } from "react";
import Noise from "@/components/Noise";
import { cn } from "@/lib/utils";
import { AGENTS } from "../Speakerphone";
import { EASE } from "./primitives";

gsap.registerPlugin(ScrollTrigger, useGSAP);

const STEPS = [
  { id: "join", title: "Joins once", body: "One bot enters the Google Meet or Zoom call. The host admits it like any other guest." },
  { id: "listen", title: "Streams the conversation", body: "Live captions reach every attached agent, filtered by what each one is allowed to hear." },
  { id: "name", title: "Knows who was asked", body: "Say “OpenMeet,” or an agent’s name, and the question goes to that agent. Everything else stays conversation." },
  { id: "gate", title: "Checks what may be said", body: "Sources are call-shareable or private. Private notes can go back to their owner, never out loud." },
  { id: "answer", title: "Speaks in turn, by name", body: "A turn queue stops agents talking over each other, and every reply says who it speaks for." },
  { id: "record", title: "Takes the outcome back", body: "Decisions and commitments return to the right person, agent, or ticket, with the moment they were said." },
] as const;

type StepId = (typeof STEPS)[number]["id"];

export function MeetingReplay() {
  const section = useRef<HTMLElement>(null);
  const rail = useRef<HTMLDivElement>(null);
  const trigger = useRef<ScrollTrigger | null>(null);
  const [pinned, setPinned] = useState(false);
  const [active, setActive] = useState(0);

  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add("(min-width: 1024px) and (prefers-reduced-motion: no-preference)", () => {
      setPinned(true);
      return () => setPinned(false);
    });
    return () => mm.revert();
  });

  useGSAP(
    () => {
      if (!pinned) return;
      trigger.current = ScrollTrigger.create({
        trigger: section.current,
        start: "top top",
        end: () => `+=${window.innerHeight * STEPS.length * 0.55}`,
        pin: true,
        invalidateOnRefresh: true,
        onUpdate(self) {
          const index = Math.min(STEPS.length - 1, Math.floor(self.progress * STEPS.length));
          setActive((current) => (current === index ? current : index));
          if (rail.current) rail.current.style.transform = `scaleY(${self.progress})`;
        },
      });
    },
    { dependencies: [pinned], revertOnUpdate: true },
  );

  function jump(index: number) {
    const st = trigger.current;
    if (!st) return setActive(index);
    window.scrollTo({ top: st.start + (st.end - st.start) * ((index + 0.5) / STEPS.length), behavior: "smooth" });
  }

  return (
    <section id="how-it-works" ref={section} className="relative scroll-mt-20 bg-om-paper">
      {pinned ? (
        <div className="mx-auto flex h-dvh max-w-7xl items-center px-8 py-24">
          <div className="grid w-full grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] gap-6">
            <div className="flex flex-col rounded-[22px] border border-om-line bg-om-card p-10 xl:p-12">
              <p className="om-label text-om-ink-soft">What happens in the call</p>
              <div className="mt-8 flex gap-6">
                <div className="relative w-[3px] shrink-0 rounded-full bg-om-line" aria-hidden="true">
                  <div ref={rail} className="absolute inset-0 origin-top rounded-full bg-om-signal" style={{ transform: "scaleY(0)" }} />
                </div>
                <ol className="space-y-1">
                  {STEPS.map((step, index) => (
                    <li key={step.id}>
                      <button
                        type="button"
                        onClick={() => jump(index)}
                        aria-current={index === active ? "step" : undefined}
                        className={cn(
                          "om-display text-left text-[clamp(1.9rem,3vw,2.9rem)] font-semibold leading-[1.08] transition-colors duration-300",
                          index === active ? "text-om-ink" : "text-om-ink-faint hover:text-om-ink-soft",
                        )}
                      >
                        {step.title}
                      </button>
                    </li>
                  ))}
                </ol>
              </div>
              <div className="mt-auto min-h-[4.5rem] pt-8">
                <AnimatePresence mode="wait">
                  <motion.p
                    key={STEPS[active].id}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6, transition: { duration: 0.15 } }}
                    transition={{ duration: 0.35, ease: EASE }}
                    className="max-w-md text-[17px] leading-relaxed text-om-ink-soft"
                  >
                    {STEPS[active].body}
                  </motion.p>
                </AnimatePresence>
                <p className="om-label mt-5 text-[10.5px] text-om-ink-faint">Built-in assistant today · multi-agent routing on the roadmap</p>
              </div>
            </div>
            <Stage index={active} />
          </div>
        </div>
      ) : (
        <div className="mx-auto max-w-3xl px-4 py-24 sm:px-8">
          <p className="om-label text-om-ink-soft">What happens in the call</p>
          <p className="om-label mt-2 text-[10.5px] text-om-ink-faint">Built-in assistant today · multi-agent routing on the roadmap</p>
          <ol className="mt-8 space-y-14">
            {STEPS.map((step, index) => (
              <li key={step.id}>
                <h3 className="text-[clamp(1.9rem,6vw,2.6rem)] font-semibold leading-[1.05]">{step.title}</h3>
                <p className="mt-3 text-[17px] leading-relaxed text-om-ink-soft">{step.body}</p>
                <Stage index={index} className="mt-6 min-h-[360px]" />
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}

function Stage({ index, className }: { index: number; className?: string }) {
  const step = STEPS[index];
  return (
    <div
      className={cn(
        "om-dark relative isolate flex min-h-[520px] items-center justify-center overflow-hidden rounded-[22px] bg-om-night p-6 sm:p-10",
        className,
      )}
    >
      <div
        aria-hidden="true"
        className="absolute inset-0 -z-10"
        style={{
          background:
            "radial-gradient(70% 60% at 20% 100%, rgba(43,51,255,0.5), transparent 70%), radial-gradient(45% 45% at 95% 5%, rgba(122,75,140,0.45), transparent 70%)",
        }}
      />
      <div aria-hidden="true" className="om-halftone absolute inset-0 -z-10" />
      <Noise opacity={0.08} fps={0} blendMode="overlay" size={1.4} zIndex={-1} />
      <p className="om-label absolute left-6 top-6 text-white/60">
        {String(index + 1).padStart(2, "0")} / {String(STEPS.length).padStart(2, "0")}
      </p>
      <AnimatePresence mode="wait">
        <motion.div
          key={step.id}
          variants={panel}
          initial="hidden"
          animate="shown"
          exit="gone"
          className="om-frost w-full max-w-md rounded-2xl p-5 text-white"
        >
          <Visual id={step.id} />
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

const panel: Variants = {
  hidden: { opacity: 0, y: 18, scale: 0.98 },
  shown: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.45, ease: EASE, staggerChildren: 0.12, delayChildren: 0.15 } },
  gone: { opacity: 0, y: -10, transition: { duration: 0.2 } },
};

const item: Variants = {
  hidden: { opacity: 0, y: 8 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.35, ease: EASE } },
};

const PEOPLE = {
  Dana: "bg-om-plum",
  Marco: "bg-om-ochre",
  Priya: "bg-om-sage",
};

function Line({ who, children }: { who: keyof typeof PEOPLE; children: React.ReactNode }) {
  return (
    <motion.div variants={item} className="flex gap-3">
      <span className={cn("mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-[11px] font-semibold", PEOPLE[who])}>
        {who[0]}
      </span>
      <div>
        <p className="om-label text-[10.5px] text-white/55">{who}</p>
        <p className="mt-0.5 text-[15px] leading-snug">{children}</p>
      </div>
    </motion.div>
  );
}

function Visual({ id }: { id: StepId }) {
  switch (id) {
    case "join":
      return (
        <div className="space-y-4">
          <motion.p variants={item} className="rounded-xl bg-white/10 px-3 py-2.5 font-[family-name:var(--font-om-mono)] text-[13px] text-white/85">
            meet.google.com/xqp-ruvw-kbt
          </motion.p>
          <ul className="space-y-2">
            {["Joining", "In the waiting room", "Admitted by the host", "Listening"].map((label, index, all) => (
              <motion.li key={label} variants={item} className="flex items-center gap-3 text-[15px]">
                {index === all.length - 1 ? (
                  <span className="grid size-5 place-items-center rounded-full bg-om-tally">
                    <Radio className="size-3" />
                  </span>
                ) : (
                  <span className="grid size-5 place-items-center rounded-full bg-white/15">
                    <Check className="size-3" />
                  </span>
                )}
                <span className={index === all.length - 1 ? "font-medium" : "text-white/70"}>{label}</span>
              </motion.li>
            ))}
          </ul>
          <motion.p variants={item} className="om-label text-[10.5px] text-white/55">
            1 bot in the call · 3 agents attached
          </motion.p>
        </div>
      );
    case "listen":
      return (
        <div className="space-y-4">
          <motion.p variants={item} className="om-label inline-flex items-center gap-2 rounded-full bg-om-tally px-2.5 py-1 text-[10.5px]">
            <span className="size-1.5 rounded-full bg-white" /> Live captions
          </motion.p>
          <Line who="Dana">The billing fix is in review. I can confirm by Thursday.</Line>
          <Line who="Marco">Then the pricing page can go out with the launch.</Line>
          <motion.div variants={item} className="flex flex-wrap gap-1.5 pt-1">
            {AGENTS.map((agent) => (
              <span key={agent.id} className="om-label inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-1 text-[10px] text-white/80">
                <span className="size-1.5 rounded-full" style={{ background: agent.color }} />
                {agent.name}
              </span>
            ))}
          </motion.div>
        </div>
      );
    case "name":
      return (
        <div className="space-y-4">
          <Line who="Marco">
            <mark className="rounded-[4px] bg-om-signal px-1 text-white">Chirag’s agent,</mark> is the API migration ready?
          </Line>
          <motion.p variants={item} className="om-label inline-flex items-center gap-2 rounded-full bg-white/12 px-2.5 py-1 text-[10.5px] text-white/85">
            <span className="size-1.5 rounded-full" style={{ background: AGENTS[1].color }} />
            Routed to {AGENTS[1].name} · {AGENTS[1].role}
          </motion.p>
        </div>
      );
    case "gate":
      return (
        <div className="space-y-3">
          <motion.div variants={item} className="flex items-center justify-between gap-4 rounded-xl bg-white/10 p-3">
            <div>
              <p className="text-[15px] font-medium">Release checklist</p>
              <p className="text-[13px] text-white/60">Call-shareable · can be spoken</p>
            </div>
            <span className="flex h-6 w-10 items-center rounded-full bg-om-signal p-0.5">
              <span className="ml-auto size-5 rounded-full bg-white" />
            </span>
          </motion.div>
          <motion.div variants={item} className="flex items-center justify-between gap-4 rounded-xl bg-white/5 p-3 text-white/70">
            <div>
              <p className="flex items-center gap-1.5 text-[15px] font-medium">
                <Lock className="size-3.5" /> Chirag’s private notes
              </p>
              <p className="text-[13px] text-white/50">Private only · back to Chirag</p>
            </div>
            <span className="flex h-6 w-10 items-center rounded-full bg-white/15 p-0.5">
              <span className="size-5 rounded-full bg-white/70" />
            </span>
          </motion.div>
          <motion.p variants={item} className="pt-1 text-[13px] text-white/60">
            Only the release checklist can be quoted in this call.
          </motion.p>
        </div>
      );
    case "answer":
      return (
        <div className="space-y-3">
          <motion.div variants={item} className="flex items-center justify-between">
            <span className="om-label flex items-center gap-2 text-[10.5px] text-white/75">
              <span className="size-1.5 rounded-full" style={{ background: AGENTS[1].color }} /> {AGENTS[1].name} · speaking
            </span>
            <span className="flex h-5 items-center gap-[3px]" aria-hidden="true">
              {[0.1, 0.45, 0.2, 0.65, 0.3, 0.8, 0.05, 0.5, 0.25].map((delay) => (
                <span key={delay} className="om-bar h-full w-[3px] rounded-full" style={{ animationDelay: `${delay}s`, background: AGENTS[1].color }} />
              ))}
            </span>
          </motion.div>
          <motion.p variants={item} className="text-[17px] leading-snug">
            Speaking for Chirag: staging checks passed. It’s ready for Friday’s window.
          </motion.p>
          <motion.div variants={item} className="space-y-1.5 border-t border-white/15 pt-3">
            <p className="om-label text-[10.5px] text-white/55">Turn queue</p>
            <p className="flex items-center gap-2 text-[14px] text-white/75">
              <span className="size-1.5 rounded-full" style={{ background: AGENTS[0].color }} />
              Next · {AGENTS[0].name} answers Priya
            </p>
          </motion.div>
        </div>
      );
    case "record":
      return (
        <div className="space-y-4">
          <motion.div variants={item}>
            <p className="om-label text-[10.5px] text-white/55">Decision · 14:32</p>
            <p className="mt-1 text-[15px]">Ship the API migration in Friday’s window.</p>
          </motion.div>
          <motion.div variants={item}>
            <p className="om-label text-[10.5px] text-white/55">Commitments</p>
            <ul className="mt-1.5 space-y-1.5 text-[14px]">
              <li className="flex justify-between gap-3">
                <span>Dana · confirm the billing fix</span>
                <span className="text-white/55">OPS-214</span>
              </li>
              <li className="flex justify-between gap-3">
                <span>Chirag · approve the rollout</span>
                <span style={{ color: AGENTS[1].color }}>Sent to OpenDual</span>
              </li>
            </ul>
          </motion.div>
          <motion.p variants={item} className="flex items-center justify-between border-t border-white/15 pt-3 text-[13px] text-white/65">
            <span>Transcript · 42 min</span>
            <span className="om-label text-[10.5px] text-white">Download</span>
          </motion.p>
        </div>
      );
  }
}
