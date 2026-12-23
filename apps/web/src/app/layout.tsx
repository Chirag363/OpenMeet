import "@fontsource-variable/archivo/wdth.css";
import "@fontsource-variable/instrument-sans";
import "@fontsource/fragment-mono";
import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Toaster } from "sonner";
import { MotionProvider } from "@/components/MotionProvider";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

export const metadata: Metadata = {
  title: "OpenMeet: the open-source meeting harness for AI agents",
  description:
    "Self-hosted harness that brings AI agents into Google Meet and Zoom. One bot in the call, attributed turns, and nothing private said out loud.",
};

// Applies the saved theme (or the system preference) before first paint, so there is no flash.
const THEME_SCRIPT = `try{var t=localStorage.getItem("om-theme");if(t==="dark"||(!t&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.classList.add("dark")}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="bg-background text-foreground font-sans antialiased selection:bg-primary/25 selection:text-foreground">
        <MotionProvider>
          <TooltipProvider delayDuration={200}>{children}</TooltipProvider>
          <Toaster
            position="bottom-right"
            toastOptions={{
              style: {
                background: "var(--popover)",
                border: "1px solid var(--line-strong)",
                color: "var(--popover-foreground)",
              },
            }}
          />
        </MotionProvider>
      </body>
    </html>
  );
}
