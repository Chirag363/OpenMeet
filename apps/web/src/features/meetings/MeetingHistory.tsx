"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Clock, Search } from "lucide-react";
import { StatusPill } from "@/components/StatusPill";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { label, platform, terminal, type SessionItem } from "./types";
import { meetingPage } from "./useSelectedMeeting";

type HistoryFilter = "all" | "active" | "archived";

export function MeetingHistory({
  sessions,
  selected,
}: {
  sessions: SessionItem[];
  selected: string;
}) {
  const [filter, setFilter] = useState<HistoryFilter>("all");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return sessions.filter((item) => {
      if (filter === "active" && terminal(item.status)) return false;
      if (filter === "archived" && !terminal(item.status)) return false;
      if (q && !`${item.name} ${platform(item.platform)} ${label(item.status)}`.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [sessions, filter, query]);

  return (
    <section className="flex flex-col rounded-2xl border border-line bg-card p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-base font-semibold text-foreground">Meeting history</h2>
        <span className="rounded-full border border-line bg-fill px-2 py-0.5 font-mono text-[11px] tabular-nums text-ink-3">
          {sessions.length}
        </span>
      </div>

      {sessions.length > 0 && (
        <div className="mt-3.5 flex flex-col gap-2.5">
          <div className="flex items-center gap-1 rounded-lg border border-line bg-surface-sunken p-1">
            {(["all", "active", "archived"] as HistoryFilter[]).map((key) => {
              const active = filter === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={cn(
                    "flex-1 rounded-md px-2 py-1 text-[11px] font-medium capitalize transition-colors",
                    active
                      ? "bg-accent text-foreground"
                      : "text-ink-4 hover:text-foreground",
                  )}
                >
                  {key}
                </button>
              );
            })}
          </div>

          {sessions.length > 4 && (
            <div className="relative">
              <Search
                className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-5"
                aria-hidden="true"
              />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search sessions…"
                aria-label="Search meeting history"
                className="h-9 border-line bg-surface-sunken pl-8 text-xs placeholder:text-ink-5"
              />
            </div>
          )}
        </div>
      )}

      {!sessions.length ? (
        <div className="mt-4 flex flex-col items-center gap-2 rounded-xl border border-dashed border-line bg-surface-sunken/60 px-4 py-7 text-center">
          <Clock className="size-5 text-ink-5" aria-hidden="true" />
          <p className="text-xs font-medium text-ink-2">No sessions yet</p>
          <p className="text-[11px] text-ink-4">Meetings you start will appear here.</p>
        </div>
      ) : filtered.length === 0 ? (
        <p className="mt-4 py-4 text-center text-xs text-ink-4">
          No sessions match this filter.
        </p>
      ) : (
        <ul className="obsidian-scroll mt-3.5 flex max-h-[380px] flex-col gap-1.5 overflow-y-auto pr-0.5">
          {filtered.map((item) => {
            const isSelected = selected === item.id;
            return (
              <li key={item.id}>
                <Link
                  href={meetingPage(item.id)}
                  scroll={false}
                  aria-current={isSelected ? "page" : undefined}
                  className={cn(
                    "flex w-full flex-col gap-2 rounded-xl border p-3 text-left transition-all",
                    isSelected
                      ? "border-primary/40 bg-primary/[0.08] shadow-[inset_0_1px_0_0_color-mix(in_srgb,var(--glow)_12%,transparent)]"
                      : "border-line bg-sidebar hover:border-line-stronger hover:bg-surface-hover",
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-foreground">{item.name}</p>
                      <p className="font-mono text-[11px] text-ink-4">
                        {platform(item.platform)}
                      </p>
                    </div>
                    <StatusPill status={item.status} label={label(item.status)} className="shrink-0" />
                  </div>
                  {item.created_at && (
                    <p className="font-mono text-[10px] text-ink-5">
                      {new Date(item.created_at).toLocaleString([], {
                        dateStyle: "medium",
                        timeStyle: "short",
                      })}
                    </p>
                  )}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
