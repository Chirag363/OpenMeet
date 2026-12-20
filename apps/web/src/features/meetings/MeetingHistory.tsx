"use client";

import { label, platform, type SessionItem } from "./types";

export function MeetingHistory({
  sessions,
  selected,
  onSelect,
}: {
  sessions: SessionItem[];
  selected: string;
  onSelect: (id: string) => void;
}) {
  return (
    <section className="panel">
      <h2>Meeting history</h2>
      {!sessions.length ? (
        <p className="muted">Meetings you start will appear here.</p>
      ) : (
        <ul className="record-list history">
          {sessions.map((item) => (
            <li key={item.id}>
              <button
                className={`record ${selected === item.id ? "is-selected" : ""}`}
                aria-pressed={selected === item.id}
                onClick={() => onSelect(item.id)}
              >
                <strong>
                  {item.name} · {platform(item.platform)}
                </strong>
                <span>
                  {label(item.status)}
                  {item.created_at &&
                    ` · ${new Date(item.created_at).toLocaleString([], {
                      dateStyle: "medium",
                      timeStyle: "short",
                    })}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
