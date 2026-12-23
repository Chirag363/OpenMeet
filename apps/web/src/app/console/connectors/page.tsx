"use client";

import { ConnectorsView } from "@/features/connectors/ConnectorsView";
import { useConsole } from "@/features/console/ConsoleProvider";

export default function ConnectorsPage() {
  const { settings } = useConsole();
  return <ConnectorsView aiConfigured={settings.ai_configured} hasDatabase={settings.database_configured} />;
}
