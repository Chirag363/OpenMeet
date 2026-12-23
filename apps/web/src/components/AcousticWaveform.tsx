import { cn } from "@/lib/utils";

const BAR_HEIGHTS = [
  0.32, 0.54, 0.78, 0.42, 0.92, 0.68, 0.35, 0.84, 1.0, 0.62,
  0.46, 0.88, 0.58, 0.30, 0.74, 0.96, 0.66, 0.44, 0.82, 0.52,
  0.38, 0.90, 0.70, 0.40, 0.76, 0.98, 0.60, 0.34, 0.86, 0.50,
  0.42, 0.72, 0.64, 0.36, 0.56, 0.28,
];

export function AcousticWaveform({
  bars = 36,
  active = true,
  className,
  heightClass = "h-12",
}: {
  bars?: number;
  active?: boolean;
  className?: string;
  heightClass?: string;
}) {
  const count = Math.min(BAR_HEIGHTS.length, Math.max(4, bars));

  return (
    <div
      className={cn("flex items-center justify-center gap-[3px]", heightClass, className)}
      aria-hidden="true"
    >
      {Array.from({ length: count }).map((_, index) => {
        const base = BAR_HEIGHTS[index % BAR_HEIGHTS.length];
        const ratio = count > 1 ? index / (count - 1) : 0;
        const duration = 0.85 + ((index * 17) % 10) * 0.08;
        const delay = ((index * 23) % 14) * 0.09;
        return (
          <span
            key={index}
            className={cn(
              "w-[3px] rounded-full transition-opacity duration-300",
              active ? "eq-bar opacity-95" : "opacity-35",
            )}
            style={{
              height: `${Math.round(base * 100)}%`,
              background:
                ratio < 0.5
                  ? `color-mix(in srgb, var(--primary) ${Math.round((1 - ratio * 1.4) * 100)}%, var(--signal-cyan))`
                  : `color-mix(in srgb, var(--signal-cyan) ${Math.round((ratio - 0.25) * 115)}%, var(--primary))`,
              animationDuration: active ? `${duration.toFixed(2)}s` : undefined,
              animationDelay: active ? `-${delay.toFixed(2)}s` : undefined,
            }}
          />
        );
      })}
    </div>
  );
}
