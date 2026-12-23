"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { MeetingPage } from "@/features/meetings/MeetingPage";

const MOVED = ["knowledge", "connectors", "settings"];

export default function Page() {
  const router = useRouter();
  const view = useSearchParams().get("view"); // Links from before each page had its own address.
  useEffect(() => {
    if (view && MOVED.includes(view)) router.replace(`/console/${view}`);
  }, [router, view]);
  return <MeetingPage />;
}
