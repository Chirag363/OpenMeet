"use client";

import { FormEvent } from "react";
import type { KnowledgeBase } from "../../lib/api";

export function JoinMeetingForm({
  bases,
  knowledgeAvailable,
  indexing,
  recallConfigured,
  busy,
  active,
  onJoin,
}: {
  bases: KnowledgeBase[];
  knowledgeAvailable: boolean;
  indexing: boolean;
  recallConfigured: boolean;
  busy: string;
  active: boolean;
  onJoin: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <section className="panel">
      <h2>Join a meeting</h2>
      <form onSubmit={onJoin}>
        <label>
          Google Meet or Zoom link
          <input name="meeting_url" type="url" placeholder="https://…" required />
        </label>
        <label>
          Bot name
          <input name="bot_name" defaultValue="OpenMeet" maxLength={60} required />
        </label>
        {knowledgeAvailable && (
          <label>
            Context
            <select name="knowledge_id">
              <option value="">Meeting conversation only</option>
              {bases
                .filter((item) => item.allow_spoken_answers && item.ready_count > 0)
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} (spoken answers)
                  </option>
                ))}
            </select>
          </label>
        )}
        {knowledgeAvailable && (
          <p className="muted compact">
            Everyone in the call can hear answers from an attached base.
            {indexing && " Documents are still indexing."}
          </p>
        )}
        <button disabled={!!busy || active || !recallConfigured}>
          {busy === "join" ? "Joining…" : "Join meeting"}
        </button>
      </form>
      {!recallConfigured && <p className="muted">Set up Recall in Settings to join a meeting.</p>}
    </section>
  );
}
