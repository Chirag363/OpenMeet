import type { ReactNode } from "react";
import { ConsoleProvider } from "@/features/console/ConsoleProvider";
import { ConsoleShell } from "@/features/console/ConsoleShell";

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return (
    <ConsoleProvider>
      <ConsoleShell>{children}</ConsoleShell>
    </ConsoleProvider>
  );
}
