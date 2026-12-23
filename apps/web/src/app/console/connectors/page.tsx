"use client";

import { ConnectorsView } from "@/features/connectors/ConnectorsView";
import { useConsole } from "@/features/console/ConsoleProvider";

export default function ConnectorsPage() {
  return <ConnectorsView aiConfigured={useConsole().settings.ai_configured} />;
}
