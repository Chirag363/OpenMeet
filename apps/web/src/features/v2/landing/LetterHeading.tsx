"use client";

import { motion, useReducedMotion } from "motion/react";
import { cn } from "@/lib/utils";

/**
 * A headline whose letters flip up out of a blur one after another, then lift when hovered.
 * Screen readers get the plain sentence; the split letters are hidden from them.
 */
export function LetterHeading({ lines, play, className }: { lines: string[]; play: boolean; className?: string }) {
  const reduce = useReducedMotion();
  let order = 0;

  return (
    <h1 aria-label={lines.join(" ")} className={className}>
      {lines.map((line) => {
        const words = line.split(" ");
        return (
          <span key={line} aria-hidden="true" className="block text-balance [perspective:900px]">
            {words.map((word, wordIndex) => (
              <span key={wordIndex}>
                <span className="inline-block whitespace-nowrap">
                  {[...word].map((char) => {
                    const index = order++;
                    return (
                      <motion.span
                        key={index}
                        className={cn("inline-block origin-bottom")}
                        initial={reduce ? false : { y: "0.55em", rotateX: -85, opacity: 0, filter: "blur(10px)" }}
                        animate={play ? { y: 0, rotateX: 0, opacity: 1, filter: "blur(0px)" } : undefined}
                        transition={{ type: "spring", stiffness: 170, damping: 19, mass: 0.7, delay: 0.04 + index * 0.024 }}
                        whileHover={{ y: "-0.09em", color: "#DCDDFF", transition: { type: "spring", stiffness: 520, damping: 14 } }}
                      >
                        {char}
                      </motion.span>
                    );
                  })}
                </span>
                {wordIndex < words.length - 1 && " "}
              </span>
            ))}
          </span>
        );
      })}
    </h1>
  );
}
