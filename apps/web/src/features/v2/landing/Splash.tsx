"use client";

import { motion } from "motion/react";
import { useEffect } from "react";
import { AGENTS } from "../Speakerphone";
import { EASE } from "./primitives";

const LEDS = [
  { x: 37, y: 47, rotate: -60 },
  { x: 63, y: 47, rotate: 60 },
  { x: 50, y: 71, rotate: 0 },
];

/**
 * A short intro shown once per browser session: the device draws itself, each agent's
 * light comes on, then the screen lifts to reveal the page.
 */
export function Splash({ onDone }: { onDone: () => void }) {
  useEffect(() => {
    const root = document.documentElement;
    const previous = root.style.overflow;
    root.style.overflow = "hidden";
    const timer = setTimeout(onDone, 1750);
    return () => {
      clearTimeout(timer);
      root.style.overflow = previous;
    };
  }, [onDone]);

  return (
    <motion.div
      role="status"
      aria-label="Loading OpenMeet"
      className="fixed inset-0 z-[100] grid place-items-center bg-om-night text-white"
      initial={{ clipPath: "inset(0% 0% 0% 0%)" }}
      exit={{ clipPath: "inset(0% 0% 100% 0%)", transition: { duration: 0.75, ease: [0.76, 0, 0.24, 1] } }}
    >
      <div aria-hidden="true" className="om-halftone pointer-events-none absolute inset-0 opacity-60" />
      <motion.div
        className="relative flex flex-col items-center"
        exit={{ y: -40, opacity: 0, transition: { duration: 0.4, ease: EASE } }}
      >
        <svg viewBox="0 0 100 90" className="w-[112px]" aria-hidden="true">
          <motion.path
            d="M50 8 L92 80 L8 80 Z"
            fill="none"
            stroke="#F2F2ED"
            strokeWidth="5"
            strokeLinejoin="round"
            initial={{ pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.7, ease: EASE }}
          />
          <motion.path
            d="M50 8 L92 80 L8 80 Z"
            fill="#2C2F42"
            stroke="#2C2F42"
            strokeWidth="5"
            strokeLinejoin="round"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.3, delay: 0.6 }}
          />
          {LEDS.map((led, index) => (
            <motion.rect
              key={index}
              x={led.x - 7}
              y={led.y - 1.6}
              width="14"
              height="3.2"
              rx="1.6"
              transform={`rotate(${led.rotate} ${led.x} ${led.y})`}
              fill={AGENTS[index].color}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.2, delay: 0.85 + index * 0.14 }}
            />
          ))}
        </svg>
        <p className="om-display mt-5 flex overflow-hidden text-[30px] font-semibold leading-none tracking-[-0.03em]">
          {"OpenMeet".split("").map((char, index) => (
            <motion.span
              key={index}
              className="inline-block"
              initial={{ y: "110%" }}
              animate={{ y: 0 }}
              transition={{ duration: 0.55, delay: 0.9 + index * 0.035, ease: EASE }}
            >
              {char}
            </motion.span>
          ))}
        </p>
      </motion.div>
    </motion.div>
  );
}
