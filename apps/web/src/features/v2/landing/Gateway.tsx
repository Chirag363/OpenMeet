"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { Bot } from "lucide-react";
import { useRef } from "react";
import Noise from "@/components/Noise";
import { cn } from "@/lib/utils";
import { AGENTS, Speakerphone } from "../Speakerphone";
import { Reveal } from "./primitives";

gsap.registerPlugin(ScrollTrigger, useGSAP);

const HUMANS = [
  { name: "Priya", tint: "bg-om-sage" },
  { name: "Marco", tint: "bg-om-ochre" },
  { name: "Dana", tint: "bg-om-plum" },
];

// The middle bot survives the merge, so OpenMeet sits at index 2.
const BOTS = [
  { name: "OpenDual", color: AGENTS[1].color },
  { name: "Claude Code", color: AGENTS[2].color },
  { name: "OpenMeet", color: AGENTS[0].color },
  { name: "Codex", color: "#9BA0B4" },
  { name: "Notetaker", color: "#9BA0B4" },
];

/**
 * Scroll turns five separate meeting bots into one OpenMeet tile with five agents attached,
 * and the numbers beside it count along with the merge.
 */
export function Gateway() {
  const root = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const bots = gsap.utils.toArray<HTMLElement>(".om-bot");
      const main = bots[2];
      const minutes = root.current?.querySelector<HTMLElement>("[data-stat=minutes]");
      const fewer = root.current?.querySelector<HTMLElement>("[data-stat=fewer]");
      const tiles = root.current?.querySelector<HTMLElement>("[data-stat=tiles]");

      const merge = gsap
        .timeline({
          paused: true,
          onUpdate() {
            const p = this.progress();
            if (minutes) minutes.textContent = String(Math.round(300 - 240 * p));
            if (fewer) fewer.textContent = `${Math.round(80 * p)}%`;
            if (tiles) tiles.textContent = String(Math.round(5 - 4 * p));
          },
        })
        .to(
          bots.filter((bot) => bot !== main),
          {
            x: (_index: number, bot: HTMLElement) => main.offsetLeft - bot.offsetLeft,
            scale: 0.55,
            autoAlpha: 0,
            ease: "power2.in",
            stagger: 0.04,
            duration: 0.6,
          },
          0,
        )
        .to(main, { scale: 1.08, autoAlpha: 0, duration: 0.2 }, 0.55)
        .fromTo(".om-merged", { autoAlpha: 0, scale: 0.92 }, { autoAlpha: 1, scale: 1, ease: "back.out(1.6)", duration: 0.35 }, 0.62)
        .to(".om-cap-before", { autoAlpha: 0, y: -8, duration: 0.2 }, 0.6)
        .fromTo(".om-cap-after", { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.2 }, 0.66);

      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        ScrollTrigger.create({
          animation: merge,
          trigger: ".om-stage",
          start: "top 78%",
          end: "top 22%",
          scrub: true,
          invalidateOnRefresh: true,
        });
      });
      mm.add("(prefers-reduced-motion: reduce)", () => {
        merge.progress(1);
      });
      return () => mm.revert();
    },
    { scope: root },
  );

  return (
    <section id="gateway" ref={root} className="scroll-mt-20 bg-om-paper py-24 sm:py-32">
      <div className="mx-auto grid max-w-7xl items-center gap-14 px-4 sm:px-8 lg:grid-cols-[1fr_1fr]">
        <Reveal>
          <div className="flex flex-wrap items-center gap-3">
            <p className="om-label text-om-ink-soft">Agent gateway</p>
            <span className="om-label inline-flex rounded-full bg-om-card px-2.5 py-1 text-[10px] text-om-ink-soft ring-1 ring-inset ring-om-line">
              On the roadmap
            </span>
          </div>
          <h2 className="mt-4 text-[clamp(2.5rem,5vw,4.25rem)] font-semibold leading-[0.95]">
            One bot in the call. Every agent at the table.
          </h2>
          <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-om-ink-soft">
            Five agents in an hour-long call shouldn’t mean five bots crowding the grid. OpenMeet joins once, and each
            agent attaches with its own token, its own permissions, and its own place in the speaking queue.
          </p>
          <dl className="mt-10 grid max-w-xl grid-cols-3 gap-6 border-t border-om-line pt-8">
            {[
              { key: "minutes", label: "Bot-minutes", start: "300", note: "for a 60-minute call" },
              { key: "fewer", label: "Fewer", start: "0%", note: "bot-minutes billed" },
              { key: "tiles", label: "Bot tiles", start: "5", note: "in the participant grid" },
            ].map((stat) => (
              <div key={stat.key}>
                <dt className="om-label text-om-ink-soft">{stat.label}</dt>
                <dd className="om-display mt-2 text-[clamp(2rem,3.4vw,2.75rem)] font-semibold leading-none tabular-nums">
                  <span data-stat={stat.key}>{stat.start}</span>
                </dd>
                <p className="mt-1.5 text-[13px] text-om-ink-soft">{stat.note}</p>
              </div>
            ))}
          </dl>
        </Reveal>

        <div
          className="om-stage om-dark relative overflow-hidden rounded-[22px] bg-om-night p-4 text-white shadow-[0_40px_80px_-40px_rgba(13,15,46,0.6)] sm:p-5"
          role="img"
          aria-label="A meeting grid where five separate agent bots merge into a single OpenMeet participant with five agents attached."
        >
          <div aria-hidden="true" className="om-halftone pointer-events-none absolute inset-0 opacity-70" />
          <Noise opacity={0.08} fps={0} blendMode="overlay" size={1.4} zIndex={0} />

          <div aria-hidden="true" className="relative">
            <div className="om-label flex items-center justify-between text-[10.5px] text-white/60">
              <span>Weekly sync · Google Meet</span>
              <span className="flex items-center gap-1.5">
                <span className="size-1.5 rounded-full bg-om-tally" /> Live
              </span>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-2">
              {HUMANS.map((person) => (
                <div key={person.name} className="relative aspect-video rounded-xl bg-white/[0.07] ring-1 ring-inset ring-white/10">
                  <span
                    className={cn(
                      "absolute left-1/2 top-1/2 grid size-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full text-[14px] font-semibold",
                      person.tint,
                    )}
                  >
                    {person.name[0]}
                  </span>
                  <span className="absolute bottom-1.5 left-2 text-[11px] text-white/70">{person.name}</span>
                </div>
              ))}
            </div>

            <div className="relative mt-2 grid grid-cols-5 gap-2">
              {BOTS.map((bot) => (
                <div
                  key={bot.name}
                  className="om-bot relative flex aspect-[4/3] flex-col items-center justify-center gap-1 rounded-xl bg-white/[0.05] ring-1 ring-inset ring-white/10"
                >
                  <Bot className="size-4" style={{ color: bot.color }} />
                  <span className="max-w-full truncate px-1 text-[9.5px] text-white/65">{bot.name} bot</span>
                </div>
              ))}
              <div className="om-merged invisible absolute inset-0 flex items-center gap-4 rounded-xl bg-white/[0.09] px-4 ring-1 ring-inset ring-om-signal/60">
                <Speakerphone state="docked" className="w-[54px] shrink-0" />
                <div className="min-w-0">
                  <p className="text-[14px] font-medium">OpenMeet</p>
                  <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-white/65">
                    {BOTS.map((bot) => (
                      <span key={bot.name} className="size-2 rounded-full" style={{ background: bot.color }} />
                    ))}
                    <span className="ml-1">5 agents attached</span>
                  </p>
                </div>
              </div>
            </div>

            <div className="relative mt-4 h-5 text-[12.5px] text-white/70">
              <p className="om-cap-before absolute inset-0">5 bots joined · 5 tiles · 300 bot-minutes</p>
              <p className="om-cap-after invisible absolute inset-0">1 bot joined · 1 tile · 60 bot-minutes</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
