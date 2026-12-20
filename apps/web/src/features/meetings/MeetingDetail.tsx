"use client";

import type { KnowledgeBase, Settings } from "../../lib/api";
import { exportTranscript, label, nameForTime, platform, replyLabel, terminal, type Session } from "./types";

export function MeetingDetail({
  current,
  attachedBase,
  settings,
  busy,
  onStop,
  onRecover,
  onRelease,
  onRetrySummary,
  onDownload,
  onDelete,
}: {
  current: Session | null;
  attachedBase?: KnowledgeBase;
  settings: Settings;
  busy: string;
  onStop: (session: Session) => void;
  onRecover: (session: Session) => void;
  onRelease: (session: Session) => void;
  onRetrySummary: (session: Session) => void;
  onDownload: (session: Session, download: () => Promise<void>) => void;
  onDelete: (session: Session) => void;
}) {
  return (
    <div>
      <section className="panel meeting">
        <div className="heading">
          <h2>{current ? `${current.name} · ${platform(current.platform)}` : "Meeting details"}</h2>
          {current && (
            <span className={`status ${current.status === "listening" ? "live" : ""}`}>
              {label(current.status)}
            </span>
          )}
        </div>
        {!current ? (
          <p className="muted">Join a meeting to see its transcript and answers.</p>
        ) : (
          <>
            <div className="meeting-controls">
              <p>
                {attachedBase?.name || "Meeting conversation only"}
                {attachedBase && !attachedBase.allow_spoken_answers && " · Spoken answers disabled"}
                {current.agent_ready && " · Audio connected"}
              </p>
              {!terminal(current.status) && (
                <button
                  className="secondary"
                  disabled={!!busy || !current.provider_bot_id || current.leave_accepted}
                  onClick={() => onStop(current)}
                >
                  Leave meeting
                </button>
              )}
            </div>
            {!terminal(current.status) && (
              <button
                className="secondary"
                disabled={!!busy || current.status === "starting"}
                onClick={() => onRecover(current)}
              >
                Check bot status
              </button>
            )}
            {current.leave_accepted && !terminal(current.status) && (
              <p className="muted">
                Recall accepted the leave request. Waiting for confirmation that the bot left.
              </p>
            )}
            {current.can_release_join && (
              <button
                className="secondary danger"
                disabled={!!busy}
                onClick={() => {
                  if (
                    window.confirm(
                      "Check your Recall workspace first. Release this slot only if no matching bot exists. A remote bot could still appear later.",
                    )
                  ) {
                    onRelease(current);
                  }
                }}
              >
                Release meeting slot
              </button>
            )}
            {current.reason && (
              <p className="muted">
                {current.reason === "join_released_by_operator"
                  ? "Meeting slot released after Recall lookup found no matching bot."
                  : current.reason.replaceAll("_", " ")}
              </p>
            )}
            {current.latest_question && (
              <div className="answer">
                <h3>{current.latest_question}</h3>
                {current.answer && current.answer_question !== current.latest_question && (
                  <p className="muted">Previous answer to “{current.answer_question}”</p>
                )}
                {current.answer && <p>{current.answer}</p>}
                {!!current.answer_sources?.length && (
                  <ul className="sources" aria-label="Sources">
                    {current.answer_sources.map((source) => (
                      <li key={source.id}>
                        [{source.id}] {source.filename}
                        {source.page ? `, page ${source.page}` : ""}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="muted" role="status">
                  {replyLabel(current, settings.openai_configured)}
                </p>
              </div>
            )}
            {current.skipped_question && (
              <p className="muted">Last question skipped while busy: “{current.skipped_question}”</p>
            )}
            {terminal(current.status) && settings.database_configured && (
              <section className="summary">
                <div className="heading">
                  <h3>Meeting summary</h3>
                  {current.summary_status === "failed" && (
                    <button
                      className="secondary"
                      disabled={!!busy || !settings.openai_configured}
                      onClick={() => onRetrySummary(current)}
                    >
                      Retry summary
                    </button>
                  )}
                </div>
                {current.summary && (
                  <>
                    {current.summary_status !== "done" && <p className="muted">Previous version</p>}
                    <p>{current.summary.overview}</p>
                    <h4>Decisions</h4>
                    {current.summary.decisions.length ? (
                      <ul>
                        {current.summary.decisions.map((decision, index) => (
                          <li key={index}>{decision}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted compact">No decisions were recorded.</p>
                    )}
                    <h4>Action items</h4>
                    {current.summary.action_items.length ? (
                      <ul>
                        {current.summary.action_items.map((item, index) => (
                          <li key={index}>
                            {item.task}
                            {item.owner && ` · ${item.owner}`}
                            {item.due && ` · Due ${item.due}`}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted compact">No action items were recorded.</p>
                    )}
                  </>
                )}
                {current.summary_status === "queued" || current.summary_status === "running" ? (
                  <p className="muted" role="status">
                    Preparing the meeting summary…
                  </p>
                ) : current.summary_error ? (
                  <p className="muted">{current.summary_error}</p>
                ) : (
                  !current.summary && (
                    <p className="muted">
                      A summary appears here when a completed meeting has a transcript.
                    </p>
                  )
                )}
              </section>
            )}
            <div className="heading transcript-title">
              <h3>Transcript</h3>
              {!!current.transcript.length && (
                <button
                  className="secondary"
                  disabled={!!busy}
                  onClick={() => onDownload(current, () => exportTranscript(current))}
                >
                  Download transcript
                </button>
              )}
            </div>
            {current.transcript.length === 0 ? (
              <p className="muted">Waiting for speech from the meeting.</p>
            ) : (
              <ol className="transcript">
                {current.transcript.map((turn, index) => (
                  <li key={`${turn.speaker_id}-${turn.start_seconds}-${index}`}>
                    <time>{nameForTime(turn.start_seconds)}</time>
                    <div>
                      <strong>{turn.speaker || "Participant"}</strong>
                      <p>{turn.text}</p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
            {terminal(current.status) && settings.database_configured && (
              <button
                className="secondary danger archive-delete"
                disabled={!!busy}
                onClick={() => {
                  if (window.confirm("Delete this meeting, its transcript, and its summary?")) {
                    onDelete(current);
                  }
                }}
              >
                Delete meeting
              </button>
            )}
          </>
        )}
      </section>
    </div>
  );
}
