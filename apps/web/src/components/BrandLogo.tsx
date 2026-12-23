import { Mark } from "@/features/v2/landing/primitives";
import { cn } from "@/lib/utils";

type BrandLogoProps = {
  className?: string;
  showWordmark?: boolean;
  size?: "sm" | "md" | "lg";
};

const SIZES = {
  sm: { mark: "size-5", wordmark: "text-[15px]" },
  md: { mark: "size-6", wordmark: "text-[17px]" },
  lg: { mark: "size-8", wordmark: "text-[21px]" },
};

export function BrandLogo({ className, showWordmark = true, size = "md" }: BrandLogoProps) {
  const styles = SIZES[size];
  return (
    <span className={cn("inline-flex items-center gap-2 select-none text-foreground", className)}>
      <Mark className={styles.mark} />
      {showWordmark && (
        <span className={cn("font-display font-semibold leading-none tracking-[-0.03em]", styles.wordmark)}>OpenMeet</span>
      )}
    </span>
  );
}
