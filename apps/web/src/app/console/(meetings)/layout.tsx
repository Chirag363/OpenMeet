import { type ReactNode, Suspense } from "react";
import { MeetingsLayout } from "@/features/meetings/MeetingsLayout";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    // The selected meeting is in the query string, which is only known in the browser.
    <Suspense>
      <MeetingsLayout>{children}</MeetingsLayout>
    </Suspense>
  );
}
