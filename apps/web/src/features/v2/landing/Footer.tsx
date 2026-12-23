"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import Link from "next/link";
import { useRef } from "react";
import { ArrowRight, BookOpen, CircleDot, ShieldCheck } from "lucide-react";
import Noise from "@/components/Noise";
import { GithubMark, Pill, REPO_URL, Reveal } from "./primitives";

gsap.registerPlugin(ScrollTrigger, useGSAP);

const WORDMARK = "OpenMeet".split("");

/** The closing wordmark rises letter by letter like a wave as it scrolls in, and ripples again on hover. */
function WaveWordmark() {
  const ref = useRef<HTMLDivElement>(null);
  const { contextSafe } = useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          ".om-char",
          { yPercent: 118, rotate: 7 },
          {
            yPercent: 0,
            rotate: 0,
            ease: "power3.out",
            stagger: { each: 0.09, ease: "sine.inOut" },
            scrollTrigger: {
              trigger: ref.current,
              start: "top 98%",
              end: () => `+=${(ref.current?.offsetHeight ?? 300) * 1.1}`,
              scrub: 0.8,
            },
          },
        );
      });
      return () => mm.revert();
    },
    { scope: ref },
  );

  const wave = contextSafe(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    gsap.to(".om-char", {
      keyframes: { y: [0, -22, 0], ease: "sine.inOut" },
      duration: 0.7,
      stagger: 0.05,
      overwrite: "auto",
    });
  });

  return (
    <div ref={ref} onMouseEnter={wave} className="mt-20 overflow-hidden px-3 pb-2 text-center sm:px-6" aria-hidden="true">
      <p className="om-display inline-flex text-[clamp(5rem,27vw,30rem)] font-semibold leading-[0.82] tracking-[-0.055em] [font-stretch:72%]">
        {WORDMARK.map((char, index) => (
          <span key={index} className="om-char inline-block will-change-transform">
            {char}
          </span>
        ))}
      </p>
    </div>
  );
}

const COLUMNS = [
  {
    title: "Product",
    links: [
      { href: "#how-it-works", label: "How it works" },
      { href: "#gateway", label: "Agent gateway" },
      { href: "#safety", label: "Safety model" },
      { href: "#roadmap", label: "Roadmap" },
      { href: "/console", label: "Console" },
    ],
  },
  {
    title: "Developers",
    links: [
      { href: `${REPO_URL}#quick-start`, label: "Self-host guide" },
      { href: `${REPO_URL}/blob/main/docs/cli.md`, label: "CLI" },
      { href: `${REPO_URL}/blob/main/docs/architecture.md`, label: "Architecture" },
      { href: `${REPO_URL}/blob/main/docs/operations.md`, label: "Operations" },
    ],
  },
  {
    title: "Project",
    links: [
      { href: REPO_URL, label: "GitHub" },
      { href: `${REPO_URL}/blob/main/CONTRIBUTING.md`, label: "Contributing" },
      { href: `${REPO_URL}/issues`, label: "Issues" },
      { href: `${REPO_URL}/blob/main/LICENSE`, label: "MIT license" },
    ],
  },
];

const ICONS = [
  { href: REPO_URL, label: "GitHub repository", icon: GithubMark },
  { href: `${REPO_URL}/blob/main/docs/README.md`, label: "Documentation", icon: BookOpen },
  { href: `${REPO_URL}/issues`, label: "Issues", icon: CircleDot },
  { href: `${REPO_URL}/security`, label: "Security", icon: ShieldCheck },
];

function FooterLink({ href, label }: { href: string; label: string }) {
  const classes = "text-[16px] text-white/85 transition-colors hover:text-white";
  return href.startsWith("http") ? (
    <a href={href} target="_blank" rel="noreferrer" className={classes}>
      {label}
    </a>
  ) : (
    <Link href={href} className={classes}>
      {label}
    </Link>
  );
}

export function Footer({ sessionActive }: { sessionActive: boolean }) {
  return (
    <footer className="om-dark relative isolate overflow-hidden bg-[#121214] text-white">
      <div aria-hidden="true" className="absolute inset-0 -z-10">
        <div
          className="absolute inset-0"
          style={{
            background:
              "radial-gradient(55% 60% at 15% 0%, rgba(43,51,255,0.28), transparent 70%), radial-gradient(45% 55% at 100% 100%, rgba(255,91,46,0.14), transparent 70%)",
          }}
        />
        <div
          className="absolute inset-0 opacity-70"
          style={{
            backgroundImage: "radial-gradient(circle at center, rgba(255,255,255,0.13) 1px, transparent 1.6px)",
            backgroundSize: "6px 6px",
            maskImage: "radial-gradient(ellipse 90% 80% at 50% 100%, #000 20%, transparent 80%)",
          }}
        />
        <Noise opacity={0.1} fps={0} blendMode="overlay" size={1.6} zIndex={0} />
      </div>

      <div className="mx-auto max-w-7xl px-4 pt-24 sm:px-8">
        <div className="grid gap-14 lg:grid-cols-[1.3fr_2fr]">
          <Reveal>
            <h2 className="text-[clamp(2.4rem,4.4vw,3.75rem)] font-semibold leading-[0.95]">
              Bring your agents to the meeting.
            </h2>
            <p className="mt-5 max-w-sm text-[16px] leading-relaxed text-white/65">
              Start with the built-in assistant today. Plug your own agents in as the gateway lands.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <Pill href="/console" tone="light">
                {sessionActive ? "Back to console" : "Open console"}
                <ArrowRight className="size-3.5" aria-hidden="true" />
              </Pill>
              <Pill href={REPO_URL} tone="ghost">
                <GithubMark className="size-3.5" />
                Star on GitHub
              </Pill>
            </div>
          </Reveal>

          <nav aria-label="Footer" className="grid grid-cols-2 gap-10 sm:grid-cols-3">
            {COLUMNS.map((column, index) => (
              <Reveal key={column.title} delay={0.06 * index}>
                <p className="om-label text-white/50">{column.title}</p>
                <ul className="mt-5 space-y-3">
                  {column.links.map((link) => (
                    <li key={link.label}>
                      <FooterLink {...link} />
                    </li>
                  ))}
                </ul>
              </Reveal>
            ))}
          </nav>
        </div>
      </div>

      <WaveWordmark />

      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 pb-8 pt-10 sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <div className="om-label flex flex-wrap gap-x-8 gap-y-2 text-white/55">
          <span>© {new Date().getFullYear()} OpenMeet contributors</span>
          <a href={`${REPO_URL}/blob/main/LICENSE`} target="_blank" rel="noreferrer" className="hover:text-white">
            MIT license
          </a>
          <a href={`${REPO_URL}/security`} target="_blank" rel="noreferrer" className="hover:text-white">
            Report a vulnerability
          </a>
        </div>
        <ul className="flex gap-2.5">
          {ICONS.map((item) => (
            <li key={item.label}>
              <a
                href={item.href}
                target="_blank"
                rel="noreferrer"
                aria-label={item.label}
                className="grid size-11 place-items-center rounded-full bg-white/10 text-white/85 transition-colors hover:bg-white/20 hover:text-white"
              >
                <item.icon className="size-[18px]" />
              </a>
            </li>
          ))}
        </ul>
      </div>
    </footer>
  );
}
