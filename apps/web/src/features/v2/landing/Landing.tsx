"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import Link from "next/link";
import Lenis from "lenis";
import "lenis/dist/lenis.css";
import { AnimatePresence, motion, useMotionValueEvent, useScroll } from "motion/react";
import { Check, Info } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import AnimatedContent from "@/components/AnimatedContent";
import LogoLoop from "@/components/LogoLoop";
import Noise from "@/components/Noise";
import { api, type Settings } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Footer } from "./Footer";
import { Gateway } from "./Gateway";
import { Hero } from "./Hero";
import { MeetingReplay } from "./MeetingReplay";
import { Roadmap } from "./Roadmap";
import { RunIt } from "./RunIt";
import { Splash } from "./Splash";
import { EASE, GithubMark, Pill, REPO_URL, Reveal, Wordmark } from "./primitives";

gsap.registerPlugin(ScrollTrigger, useGSAP);

/** Document position that ignores transforms, so it stays valid while things spin and scale. */
function pagePos(element: HTMLElement) {
  let x = 0;
  let y = 0;
  for (let node: HTMLElement | null = element; node; node = node.offsetParent as HTMLElement | null) {
    x += node.offsetLeft;
    y += node.offsetTop;
  }
  return { x, y };
}

export function Landing() {
  const [sessionActive, setSessionActive] = useState(false);
  const [splash, setSplash] = useState(true);
  const [ready, setReady] = useState(false);
  const deviceRef = useRef<HTMLDivElement>(null);
  const beamRef = useRef<HTMLDivElement>(null);
  const spreadRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    void api<Settings>("settings")
      .then(() => {
        if (active) setSessionActive(true);
      })
      .catch(() => {
        // Signed-out visitors get a 401 here; the landing page works the same for them.
      });
    return () => {
      active = false;
    };
  }, []);

  // Show the intro once per browser session, and never to people who prefer reduced motion.
  useEffect(() => {
    let seen = false;
    try {
      seen = sessionStorage.getItem("om-splash") === "1";
    } catch {
      // Storage can be blocked; the intro then simply plays.
    }
    if (seen || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setSplash(false);
      setReady(true);
    }
  }, []);

  const finishSplash = useCallback(() => {
    try {
      sessionStorage.setItem("om-splash", "1");
    } catch {
      // Without storage the intro plays again next visit, which is harmless.
    }
    setSplash(false);
  }, []);

  // Smooth, inertial scrolling that drives every ScrollTrigger from one clock.
  useEffect(() => {
    if (splash || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const lenis = new Lenis({ lerp: 0.09, anchors: { offset: -72 } });
    lenis.on("scroll", ScrollTrigger.update);
    const tick = (time: number) => lenis.raf(time * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, [splash]);

  // Scroll story, all scrubbed 1:1 with the (Lenis-smoothed) scroll:
  // 1. the speakerphone spins 180° in place, so its apex points down;
  // 2. it fires a beam: a bright head with a comet trail that streaks down through the next sections;
  // 3. the beam strikes the statement, a shockwave bursts, and light spreads through the words.
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      const device = deviceRef.current;
      const beam = beamRef.current;
      const spread = spreadRef.current;
      if (!device || !beam || !spread) return;
      const spinEnd = () => window.innerHeight * 0.6;

      gsap
        .timeline({
          scrollTrigger: { trigger: device.closest("section"), start: "top top", end: spinEnd, scrub: true, invalidateOnRefresh: true },
        })
        .to(device, { rotation: 180, transformOrigin: "50% 62%", ease: "none" }, 0)
        .to(".om-bubble-col", { autoAlpha: 0, duration: 0.3, ease: "none" }, 0);

      // Where the apex ends up after the spin (centre at 62% of the box, apex mirrored below it),
      // and how far the beam must travel to reach the top of the statement.
      const geometry = () => {
        const from = pagePos(device);
        const to = pagePos(spread);
        const apexX = from.x + device.offsetWidth / 2;
        const apexY = from.y + device.offsetHeight * 1.18;
        return { apexX, apexY, distance: Math.max(0, to.y - apexY), hitX: apexX - to.x };
      };
      let hit = geometry();
      const place = () => {
        hit = geometry();
        gsap.set(beam, { left: hit.apexX, top: hit.apexY, height: hit.distance });
        spread.style.setProperty("--x", `${hit.hitX}px`);
      };
      place();

      const head = beam.querySelector<HTMLElement>(".om-beam-head");
      const ring = spread.querySelector<HTMLElement>(".om-spread-ring");
      let burst: gsap.core.Timeline | null = null;

      const strike = () => {
        burst?.kill();
        burst = gsap
          .timeline()
          .to(head, { scale: 3, autoAlpha: 0, duration: 0.35, ease: "power2.out" }, 0)
          .fromTo(ring, { scale: 0.2, autoAlpha: 0.9 }, { scale: 14, autoAlpha: 0, duration: 1.1, ease: "power3.out" }, 0)
          .fromTo(spread, { "--r": "0px" }, { "--r": "1900px", duration: 2.4, ease: "sine.out" }, 0.05)
          .to(".om-beam-trail", { autoAlpha: 0, duration: 0.9, ease: "power1.out" }, 0.2);
      };
      const unstrike = () => {
        burst?.kill();
        gsap.set(head, { scale: 1, autoAlpha: 1 });
        gsap.set(".om-beam-trail", { autoAlpha: 1 });
        gsap.set(spread, { "--r": "0px" });
        gsap.set(ring, { autoAlpha: 0 });
      };

      gsap
        .timeline({
          scrollTrigger: {
            start: spinEnd,
            end: () => pagePos(spread).y - window.innerHeight * 0.55,
            scrub: true,
            invalidateOnRefresh: true,
            onRefresh: place,
            onLeave: strike,
            onEnterBack: unstrike,
          },
        })
        .fromTo(beam, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.03, ease: "none" }, 0)
        .fromTo(".om-beam-trail", { scaleY: 0 }, { scaleY: 1, ease: "none", duration: 1 }, 0)
        .fromTo(head, { y: 0 }, { y: () => geometry().distance, ease: "none", duration: 1 }, 0);
    });
    mm.add("(prefers-reduced-motion: reduce)", () => {
      spreadRef.current?.style.setProperty("--r", "4000px");
    });
    void document.fonts?.ready.then(() => ScrollTrigger.refresh());
    return () => mm.revert();
  });

  return (
    <div className="om-root relative min-h-dvh">
      <div ref={beamRef} aria-hidden="true" className="om-beam pointer-events-none invisible absolute z-20 w-0">
        <span className="om-beam-trail" />
        <span className="om-beam-head" />
      </div>
      <AnimatePresence onExitComplete={() => setReady(true)}>
        {splash && <Splash key="splash" onDone={finishSplash} />}
      </AnimatePresence>
      <a
        href="#main"
        className="om-label sr-only z-[60] rounded-full bg-om-ink px-4 py-2 text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to content
      </a>
      <Nav sessionActive={sessionActive} />
      <main id="main">
        <Hero sessionActive={sessionActive} deviceRef={deviceRef} ready={ready} />
        <WorksWith />
        <Gateway />
        <Statement spreadRef={spreadRef} />
        <Modes />
        <MeetingReplay />
        <Safety />
        <RunIt />
        <Roadmap />
      </main>
      <Footer sessionActive={sessionActive} />
    </div>
  );
}

const NAV_LINKS = [
  { href: "#how-it-works", label: "How it works" },
  { href: "#gateway", label: "Agents" },
  { href: "#safety", label: "Safety" },
  { href: "#roadmap", label: "Roadmap" },
];

function Nav({ sessionActive }: { sessionActive: boolean }) {
  const { scrollY } = useScroll();
  const [solid, setSolid] = useState(false);
  useMotionValueEvent(scrollY, "change", (value) => setSolid(value > 48));

  return (
    <motion.header
      initial={{ opacity: 0, y: -12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: EASE }}
      className={cn(
        "fixed inset-x-0 top-0 z-50 transition-[background-color,color,box-shadow] duration-300",
        solid
          ? "bg-om-paper/85 text-om-ink shadow-[0_1px_0_var(--color-om-line)] backdrop-blur-md"
          : "om-dark bg-transparent text-white",
      )}
    >
      <nav className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-6 px-4 sm:px-8" aria-label="Main">
        <Link href="/" aria-label="OpenMeet home">
          <Wordmark />
        </Link>
        <ul className="hidden items-center gap-8 md:flex">
          {NAV_LINKS.map((link) => (
            <li key={link.href}>
              <a href={link.href} className="om-label opacity-80 transition-opacity hover:opacity-100">
                {link.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-2">
          <a
            href={REPO_URL}
            target="_blank"
            rel="noreferrer"
            aria-label="OpenMeet on GitHub"
            className="grid size-11 place-items-center rounded-full opacity-80 transition-opacity hover:opacity-100"
          >
            <GithubMark className="size-[18px]" />
          </a>
          <Pill href="/console" className="h-10">
            {sessionActive ? "Console" : "Open console"}
          </Pill>
        </div>
      </nav>
    </motion.header>
  );
}

const STACK = ["Google Meet", "Zoom", "MCP", "REST + SSE", "A2A", "OpenDual", "Claude Code", "Codex", "Recall.ai", "OpenAI", "pgvector", "Docker"];

function WorksWith() {
  return (
    <section className="border-b border-om-line bg-om-paper py-14" aria-label="Works with">
      <p className="om-label text-center text-om-ink-soft">Built on open protocols, for any agent</p>
      <div className="mt-7">
        <LogoLoop
          logos={STACK.map((name) => ({
            node: <span className="om-display text-[26px] font-medium tracking-[-0.02em] text-om-ink-faint">{name}</span>,
            title: name,
          }))}
          speed={36}
          logoHeight={30}
          gap={64}
          pauseOnHover
          fadeOut
          fadeOutColor="#F2F2ED"
          ariaLabel="Platforms, protocols, and agents OpenMeet works with"
        />
      </div>
    </section>
  );
}

function StatusTag({ children, tone = "planned" }: { children: string; tone?: "now" | "planned" }) {
  return (
    <span
      className={cn(
        "om-label inline-flex rounded-full px-2.5 py-1 text-[10px]",
        tone === "now" ? "bg-om-signal text-white" : "bg-om-card text-om-ink-soft ring-1 ring-inset ring-om-line",
      )}
    >
      {children}
    </span>
  );
}

const CHIP_POSITIONS = ["left-0 top-6", "right-0 top-16", "bottom-2 left-1/2 -translate-x-1/2"];

const STATEMENT =
  "Decisions get made in meetings. Your agents should be in the room: speaking for someone, taking turns, and saying only what they’re allowed to.";

/**
 * Three stacked copies of the same text: a faint base, the fully inked text revealed as the light
 * spreads from where the beam hits, and a blue band riding the edge of that spread.
 */
function Statement({ spreadRef }: { spreadRef: React.RefObject<HTMLDivElement | null> }) {
  const type = "om-display text-[clamp(2rem,4.6vw,3.9rem)] font-semibold leading-[1.04]";
  return (
    <section className="bg-om-paper pb-24 pt-8 sm:pb-32">
      <div className="mx-auto max-w-5xl px-4 sm:px-8">
        <div ref={spreadRef} className="om-spread relative">
          <h2 className={cn(type, "om-spread-dim")}>{STATEMENT}</h2>
          <p aria-hidden="true" className={cn(type, "om-spread-lit absolute inset-0")}>
            {STATEMENT}
          </p>
          <p aria-hidden="true" className={cn(type, "om-spread-wave absolute inset-0")}>
            {STATEMENT}
          </p>
          <span aria-hidden="true" className="om-spread-ring" />
        </div>
      </div>
    </section>
  );
}

const MODES = [
  {
    tag: "Standalone · available now",
    tone: "now" as const,
    title: "OpenMeet’s own assistant",
    body: "Bring nothing but API keys. The built-in agent answers out loud from the conversation and the documents you approve, then writes up what was decided.",
    points: ["Answers that cite their sources", "Knowledge bases private until approved", "Transcripts, decisions, and action items", "Console and command line"],
    dark: false,
  },
  {
    tag: "Integrated · on the roadmap",
    tone: "planned" as const,
    title: "Your agent, in the call",
    body: "OpenDual, Claude Code, Codex, or any MCP client attaches with a scoped token. It keeps its own memory and reasoning; OpenMeet runs the meeting.",
    points: ["MCP, REST with live events, and A2A", "Scoped tokens you can revoke", "Speaks for a named person", "Hands tasks back to your tools"],
    dark: true,
  },
];

function Modes() {
  return (
    <section className="border-t border-om-line bg-om-paper py-24 sm:py-32">
      <div className="mx-auto max-w-7xl px-4 sm:px-8">
        <Reveal className="max-w-3xl">
          <p className="om-label text-om-ink-soft">Two modes, one runtime</p>
          <h2 className="mt-4 text-[clamp(2.5rem,5vw,4.25rem)] font-semibold leading-[0.95]">
            Use ours, bring yours, or run both.
          </h2>
        </Reveal>
        <div className="mt-14 grid gap-4 lg:grid-cols-2">
          {MODES.map((mode, index) => (
            <AnimatedContent key={mode.title} distance={80} direction="horizontal" reverse={index === 0} duration={0.9} ease="power3.out" blur={6}>
              <article
                className={cn(
                  "relative h-full overflow-hidden rounded-[22px] p-8 sm:p-10",
                  mode.dark ? "om-dark bg-om-night text-white" : "border border-om-line bg-om-card",
                )}
              >
                {mode.dark && (
                  <div aria-hidden="true" className="absolute inset-0">
                    <div className="om-halftone absolute inset-0" />
                    <Noise opacity={0.08} fps={0} blendMode="overlay" size={1.4} zIndex={0} />
                  </div>
                )}
                <div className="relative">
                  <span
                    className={cn(
                      "om-label inline-flex rounded-full px-2.5 py-1 text-[10px]",
                      mode.tone === "now" ? "bg-om-signal text-white" : "bg-white/12 text-white/85",
                    )}
                  >
                    {mode.tag}
                  </span>
                  <h3 className="mt-10 text-[clamp(2rem,3.2vw,2.75rem)] font-semibold leading-[1]">{mode.title}</h3>
                  <p className={cn("mt-4 max-w-lg text-[17px] leading-relaxed", mode.dark ? "text-white/70" : "text-om-ink-soft")}>
                    {mode.body}
                  </p>
                  <ul className="mt-8 grid gap-3 sm:grid-cols-2">
                    {mode.points.map((point) => (
                      <li key={point} className="flex items-start gap-2.5 text-[15px]">
                        <span
                          className={cn(
                            "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full",
                            mode.dark ? "bg-white/12" : "bg-om-signal-soft text-om-signal",
                          )}
                        >
                          <Check className="size-3" aria-hidden="true" />
                        </span>
                        {point}
                      </li>
                    ))}
                  </ul>
                </div>
              </article>
            </AnimatedContent>
          ))}
        </div>
      </div>
    </section>
  );
}

const RISKS = ["Reads", "Drafts", "Changes things"];
const CELLS = [
  { action: "Quote the approved pricing sheet", outcome: "Spoken in the call", tone: "ok" },
  { action: "Check Chirag’s calendar", outcome: "Told to Chirag only", tone: "private" },
  { action: "Draft the meeting notes", outcome: "Shown to everyone", tone: "ok" },
  { action: "Draft a reply to the client", outcome: "Sent to its owner to review", tone: "private" },
  { action: "Open a Jira ticket", outcome: "Waits for approval", tone: "approve" },
  { action: "Change billing settings", outcome: "Never from a call", tone: "blocked" },
] as const;

const TONE = {
  ok: "bg-om-signal text-white",
  private: "bg-om-night text-white",
  approve: "bg-om-tally text-white",
  blocked: "bg-om-paper text-om-ink-soft ring-1 ring-inset ring-om-line",
};

function Safety() {
  return (
    <section id="safety" className="scroll-mt-20 border-t border-om-line bg-om-paper py-24 sm:py-32">
      <div className="mx-auto max-w-7xl px-4 sm:px-8">
        <div className="grid gap-10 lg:grid-cols-[0.8fr_1.2fr] lg:items-end">
          <Reveal>
            <p className="om-label text-om-ink-soft">Safety model</p>
            <h2 className="mt-4 text-[clamp(2.5rem,5vw,4.25rem)] font-semibold leading-[0.95]">
              Nothing private gets said out loud.
            </h2>
          </Reveal>
          <Reveal delay={0.1}>
            <p className="max-w-xl text-[17px] leading-relaxed text-om-ink-soft">
              Every source and tool is rated twice: what it can change, and who may hear the result. Reading something
              isn’t automatically safe in a call full of guests, so OpenMeet checks both before anyone speaks.
            </p>
          </Reveal>
        </div>

        <div className="mt-14 overflow-x-auto">
          <div className="min-w-[640px] rounded-[22px] border border-om-line bg-om-card p-3 sm:p-4">
            <div className="grid grid-cols-[130px_1fr_1fr] gap-3">
              <span />
              <p className="om-label px-3 py-2 text-om-ink-soft">Anyone in the call may hear</p>
              <p className="om-label px-3 py-2 text-om-ink-soft">Only its owner may see</p>
            </div>
            <AnimatedContent distance={24} duration={0.6} stagger={0.08} className="mt-1 grid grid-cols-[130px_1fr_1fr] gap-3">
              {CELLS.flatMap((cell, index) => {
                const row = Math.floor(index / 2);
                const items = [];
                if (index % 2 === 0) {
                  items.push(
                    <p key={`r-${row}`} className="om-label flex items-center px-3 text-om-ink">
                      {RISKS[row]}
                    </p>,
                  );
                }
                items.push(
                  <div key={cell.action} className="flex min-h-[112px] flex-col justify-between gap-4 rounded-2xl bg-om-paper p-4">
                    <p className="text-[16px] font-medium leading-snug">{cell.action}</p>
                    <span className={cn("om-label inline-flex w-fit rounded-full px-2.5 py-1 text-[10px]", TONE[cell.tone])}>
                      {cell.outcome}
                    </span>
                  </div>,
                );
                return items;
              })}
            </AnimatedContent>
          </div>
        </div>

        <Reveal delay={0.1}>
          <p className="mt-8 flex max-w-3xl items-start gap-2.5 text-[15px] leading-relaxed text-om-ink-soft">
            <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            Available now: every knowledge base stays private until you turn on spoken answers for it. Per-agent
            policies and approval gates arrive with the agent gateway.
          </p>
        </Reveal>
      </div>
    </section>
  );
}
