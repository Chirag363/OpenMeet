import { useSearchParams } from "next/navigation";
import { useConsole } from "@/features/console/ConsoleProvider";

export const meetingPage = (id: string) => `/console?meeting=${id}`;

/** The meeting in the address, or the latest one at /console. */
export function useSelectedMeeting(): string {
  const id = useSearchParams().get("meeting");
  const { sessions } = useConsole();
  return id ?? sessions[0]?.id ?? "";
}
