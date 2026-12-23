"use client";

import Link from "next/link";
import { motion } from "motion/react";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

export const REPO_URL = "https://github.com/Chirag363/OpenMeet";
export const EASE = [0.22, 1, 0.36, 1] as const;

/** The mark is the speakerphone seen from above: OpenMeet is the voice in the middle of the table. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 29" aria-hidden="true" className={cn("size-6", className)}>
      <path
        d="M16 3 L29 26 L3 26 Z"
        fill="currentColor"
        stroke="currentColor"
        strokeWidth="5"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="18" r="3.2" className="fill-om-signal" />
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <Mark />
      <span className="om-display text-[22px] font-semibold leading-none tracking-[-0.03em]">OpenMeet</span>
    </span>
  );
}

export function GithubMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className={cn("size-4", className)}>
      <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
    </svg>
  );
}

const pill = {
  signal: "bg-om-signal text-white hover:bg-[#1F27E6]",
  light: "bg-white text-om-ink hover:bg-om-paper",
  ghost: "bg-white/10 text-white ring-1 ring-inset ring-white/20 hover:bg-white/16",
  outline: "bg-transparent text-om-ink ring-1 ring-inset ring-om-line hover:bg-white",
} as const;

type PillProps = {
  href: string;
  tone?: keyof typeof pill;
  children: ReactNode;
  className?: string;
} & Omit<ComponentProps<"a">, "href" | "className" | "children">;

export function Pill({ href, tone = "signal", children, className, ...rest }: PillProps) {
  const classes = cn(
    "om-label inline-flex h-11 items-center justify-center gap-2 rounded-full px-5 transition-[background-color,transform] duration-200 active:scale-[0.98]",
    pill[tone],
    className,
  );
  if (href.startsWith("http")) {
    return (
      <a href={href} target="_blank" rel="noreferrer" className={classes} {...rest}>
        {children}
      </a>
    );
  }
  return (
    <Link href={href} className={classes} {...rest}>
      {children}
    </Link>
  );
}

export function Reveal({ children, className, delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-80px" }}
      transition={{ duration: 0.7, delay, ease: EASE }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
