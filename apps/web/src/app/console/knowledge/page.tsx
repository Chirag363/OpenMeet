"use client";

import { useConsole } from "@/features/console/ConsoleProvider";
import { Knowledge } from "@/features/knowledge/KnowledgeView";

export default function KnowledgePage() {
  const { settings, bases, reloadBases } = useConsole();
  if (!settings.knowledge_available) {
    return (
      <section className="rounded-2xl border border-line bg-card p-8">
        <h2 className="font-display text-xl font-semibold text-foreground">Knowledge bases unavailable</h2>
        <p className="mt-2 max-w-lg text-sm text-ink-3">
          Enable PostgreSQL with <code className="font-mono text-xs">pgvector</code> in your server configuration to
          create knowledge vaults and cite documents in meetings.
        </p>
      </section>
    );
  }
  return <Knowledge bases={bases} reload={reloadBases} canIndex={settings.embedding_configured} />;
}
