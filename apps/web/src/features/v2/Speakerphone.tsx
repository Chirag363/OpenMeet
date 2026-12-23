"use client";

import { motion } from "motion/react";
import { cn } from "@/lib/utils";

/** The agents that share one bot. Each owns one LED on the device. */
export const AGENTS = [
  { id: "openmeet", name: "OpenMeet", role: "Built-in assistant", color: "#7C82FF" },
  { id: "opendual", name: "OpenDual", role: "For Chirag", color: "#FF8A5C" },
  { id: "claude", name: "Claude Code", role: "For the platform team", color: "#C9A2FF" },
] as const;

export type DeviceState = "idle" | "listening" | "thinking" | "speaking" | "docked";

const LEDS = [
  { x: 102, y: 147, rotate: -60 },
  { x: 218, y: 147, rotate: 60 },
  { x: 160, y: 248, rotate: 0 },
];

const OFF = "#4B4E63";

/**
 * A conference speakerphone seen from above. OpenMeet is the one device on the table;
 * every attached agent speaks through it, and its LED shows whose turn it is.
 */
export function Speakerphone({
  state,
  agent = 0,
  className,
}: {
  state: DeviceState;
  agent?: number;
  className?: string;
}) {
  const speaking = state === "speaking";
  const thinking = state === "thinking";
  const docked = state === "docked";
  const glow = speaking ? AGENTS[agent].color : "#2B33FF";

  return (
    <div className={cn("relative w-[min(72vw,300px)]", className)}>
      <motion.div
        aria-hidden="true"
        className="absolute inset-x-[10%] bottom-[2%] h-[60%] rounded-full blur-3xl"
        animate={{ opacity: speaking ? 0.65 : thinking || docked ? 0.35 : 0.12, backgroundColor: glow }}
        transition={{ duration: 0.6 }}
      />
      <svg viewBox="0 0 320 290" aria-hidden="true" className="relative w-full drop-shadow-[0_34px_40px_rgba(5,6,25,0.55)]">
        <defs>
          <linearGradient id="om-body" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#3A3D52" />
            <stop offset="1" stopColor="#12131F" />
          </linearGradient>
          <linearGradient id="om-top" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#2C2F42" />
            <stop offset="1" stopColor="#1A1B29" />
          </linearGradient>
          <pattern id="om-grille" width="7" height="7" patternUnits="userSpaceOnUse">
            <circle cx="3.5" cy="3.5" r="1.5" fill="#05060F" />
          </pattern>
          <clipPath id="om-grille-clip">
            <circle cx="160" cy="181" r="58" />
          </clipPath>
        </defs>
        <path d="M160 18 L302 262 L18 262 Z" fill="url(#om-body)" stroke="url(#om-body)" strokeWidth="36" strokeLinejoin="round" />
        <path d="M160 42 L280 250 L40 250 Z" fill="url(#om-top)" stroke="url(#om-top)" strokeWidth="22" strokeLinejoin="round" />
        <path d="M160 42 L280 250" stroke="rgba(255,255,255,0.08)" strokeWidth="1.5" />
        <rect x="100" y="121" width="120" height="120" fill="url(#om-grille)" clipPath="url(#om-grille-clip)" />
        <circle cx="160" cy="181" r="66" fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth="2" />
        {LEDS.map((led, index) => {
          const mine = index === agent;
          const lit = docked || (speaking && mine);
          return (
            <motion.rect
              key={index}
              x={led.x - 23}
              y={led.y - 3.5}
              width="46"
              height="7"
              rx="3.5"
              transform={`rotate(${led.rotate} ${led.x} ${led.y})`}
              animate={{
                fill: lit ? AGENTS[index].color : thinking && mine ? "#2B33FF" : OFF,
                opacity: thinking ? [0.3, 1, 0.3] : lit ? 1 : state === "listening" ? [0.5, 0.9, 0.5] : 0.75,
              }}
              transition={{
                fill: { duration: 0.35 },
                opacity: { duration: thinking ? 0.8 : 2.4, repeat: thinking || state === "listening" ? Infinity : 0, delay: index * 0.2 },
              }}
            />
          );
        })}
      </svg>
    </div>
  );
}
