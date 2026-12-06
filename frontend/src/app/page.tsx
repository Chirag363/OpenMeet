"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Knowledge } from "../components/knowledge";
import { api, ApiError, type KnowledgeBase, type Source, type Summary } from "../lib/workspace";

type Settings = {
  recall_configured: boolean;
  openai_configured: boolean;
  recall_region: string;
  can_save: boolean;
  database_configured: boolean;
  knowledge_available: boolean;
};
type SessionItem = { id: string; platform: string; status: string; name: string; created_at?: string };
type TranscriptTurn = { speaker_id: number; speaker: string | null; text: string; start_seconds: number };
type Session = SessionItem & {
  reason: string | null;
  agent_ready: boolean;
  provider_bot_id: string | null;
  leave_accepted: boolean;
  can_release_join: boolean;
  playback: string | null;
  latest_question: string | null;
  skipped_question: string | null;
  answer_question: string | null;
  answer: string | null;
  answer_status: string | null;
  answer_sources: Source[];
  knowledge_id: string | null;
  summary?: Summary | null;
  summary_status?: string | null;
  summary_error?: string | null;
  transcript: TranscriptTurn[];
};

const labels: Record<string, string> = {
  starting: "Starting", joining: "Joining", join_unconfirmed: "Join unconfirmed",
  waiting_room: "Waiting for admission", in_call: "In call", listening: "Listening",
  capture_denied: "Capture denied", stopping: "Leaving", ended: "Ended", failed: "Failed",
  thinking: "Preparing an answer", preparing_audio: "Generating voice", ready: "Answer ready",
  answer_failed: "Answer generation failed", audio_failed: "Voice generation failed",
  pending: "Waiting to answer", interrupted: "Answer interrupted",
  cancelled: "Cancelled", queued: "Voice queued", delivered: "Sent to playback agent",
  played: "Playback agent confirmed", expired: "Playback unconfirmed", saved: "Saved answer",
  retrieval_failed: "Could not search the attached knowledge base",
  answer_save_failed: "Could not save the answer",
};
const terminal = (status: string) => status === "ended" || status === "failed";
const platform = (name: string) => name === "google_meet" ? "Google Meet" : "Zoom";
const label = (name: string | null) => name ? labels[name] || name : "";
const nameForTime = (seconds: number) => {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

function replyLabel(session: Session, openaiConfigured: boolean) {
  const status = session.answer_status;
  if (status === "interrupted") return label(status);
  if (!openaiConfigured && (status === "pending" || !status)) return "Set up OpenAI to answer questions";
  if (status === "pending") return label(status);
  if (session.playback === "failed") return "Playback failed";
  return label(session.playback) || label(status) || "Waiting for the answer";
}

export default function Dashboard() {
  const [view, setView] = useState<"meetings" | "knowledge" | "settings">("meetings");
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [booting, setBooting] = useState(true);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [selected, setSelected] = useState("");
  const [meeting, setMeeting] = useState<Session | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const joinAttempt = useRef<{ id: string; payload: string } | null>(null);
  const signedIn = settings !== null;
  const knowledgeAvailable = settings?.knowledge_available === true;
  const indexing = bases.some((base) => base.pending_count > 0);
  const reloadBases = useCallback(async () => {
    setBases(await api<KnowledgeBase[]>("knowledge"));
  }, []);

  useEffect(() => {
    if (!signedIn || !knowledgeAvailable || view !== "meetings") return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refreshBases() {
      try {
        const data = await api<KnowledgeBase[]>("knowledge");
        if (!active) return;
        setBases(data);
        if (!data.some((base) => base.pending_count > 0)) return;
      } catch (failure) {
        if (!active) return;
        setError(failure instanceof Error ? failure.message : "Could not load knowledge bases");
      }
      timer = setTimeout(refreshBases, 5000);
    }
    void refreshBases();
    return () => { active = false; clearTimeout(timer); };
  }, [signedIn, knowledgeAvailable, view]);

  useEffect(() => {
    let active = true;
    void api<Settings>("settings").then((data) => {
      if (active) setSettings(data);
    }).catch((failure: ApiError) => {
      if (active && failure.status !== 401) setError(failure.message);
    }).finally(() => {
      if (active) setBooting(false);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!signedIn) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refreshList() {
      try {
        const data = await api<SessionItem[]>("sessions");
        if (!active) return;
        setSessions(data);
        setSelected((current) => current || data[0]?.id || "");
      } catch (failure) {
        if (!active) return;
        if (failure instanceof ApiError && failure.status === 401) {
          setSettings(null); setSessions([]); setSelected(""); setMeeting(null); setBases([]);
          joinAttempt.current = null;
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load meeting history");
      }
      timer = setTimeout(refreshList, 5000);
    }
    void refreshList();
    return () => { active = false; clearTimeout(timer); };
  }, [signedIn]);

  useEffect(() => {
    if (!signedIn || !selected) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      let delay = 1600;
      try {
        const current = await api<Session>(`sessions/${selected}`);
        if (!active) return;
        setMeeting(current);
        setSessions((items) => items.map((item) => item.id === current.id ? current : item));
        if (terminal(current.status)) delay = 5000;
      } catch (failure) {
        if (!active) return;
        if (failure instanceof ApiError && failure.status === 401) {
          setSettings(null);
          setSessions([]);
          setSelected("");
          setMeeting(null);
          return;
        }
        if (failure instanceof ApiError && failure.status === 404) {
          setSessions((items) => items.filter((item) => item.id !== selected));
          setSelected("");
          setMeeting(null);
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load the meeting");
      }
      timer = setTimeout(refresh, delay);
    }
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [selected, signedIn]);

  async function perform(action: string, operation: () => Promise<void>) {
    setBusy(action);
    setError("");
    setNotice("");
    try {
      await operation();
    } catch (failure) {
      if (action !== "login" && failure instanceof ApiError && failure.status === 401) {
        setSettings(null);
        setSessions([]);
        setSelected("");
        setMeeting(null);
      }
      setError(failure instanceof Error ? failure.message : "The request failed.");
    } finally {
      setBusy("");
    }
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("token");
    void perform("login", async () => {
      setSettings(await api<Settings>("login", "POST", { token }));
      form.reset();
    });
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const keys = Object.fromEntries(new FormData(form));
    void perform("settings", async () => {
      setSettings(await api<Settings>("settings", "PUT", keys));
      for (const field of form.querySelectorAll("input[type=password]")) {
        (field as HTMLInputElement).value = "";
      }
      setNotice("Provider settings saved.");
    });
  }

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const valuesByName = Object.fromEntries(values);
    const request = { ...valuesByName, knowledge_id: valuesByName.knowledge_id || null };
    const payload = JSON.stringify(request);
    const previous = joinAttempt.current;
    const attempt = previous?.payload === payload ? previous : { id: crypto.randomUUID(), payload };
    joinAttempt.current = attempt;
    void perform("join", async () => {
      const current = await api<Session>(`sessions/${attempt.id}`, "PUT", request);
      joinAttempt.current = null;
      setSessions((items) => [
        { id: current.id, platform: current.platform, status: current.status, name: current.name },
        ...items.filter((item) => item.id !== current.id),
      ]);
      setSelected(current.id);
      setMeeting(current);
      if (current.status !== "failed") form.reset();
    });
  }

  const current = meeting?.id === selected ? meeting : null;
  const active = sessions.some((item) => !terminal(item.status));
  const attachedBase = bases.find((base) => base.id === current?.knowledge_id);

  async function exportTranscript(session: Session) {
    const result = await api<{ name: string; transcript: TranscriptTurn[] }>(`sessions/${session.id}/transcript`);
    const text = result.transcript.map((turn) =>
      `[${nameForTime(turn.start_seconds)}] ${turn.speaker || "Participant"}\n${turn.text}`).join("\n\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const download = Object.assign(document.createElement("a"), {
      href: url, download: `openmeet-${session.id.slice(0, 8)}-transcript.txt`,
    });
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <main>
      <header className="top">
        <div className="brand"><span className="brand-mark" aria-hidden="true">O</span><h1>OpenMeet</h1></div>
        {settings && <button className="secondary" disabled={!!busy} onClick={() => void perform("logout", async () => {
          await api("logout", "POST");
          joinAttempt.current = null;
          setSettings(null); setSessions([]); setSelected(""); setMeeting(null); setView("meetings"); setBases([]);
        })}>Sign out</button>}
      </header>
      {error && <p className="message error" role="alert">{error}</p>}
      {notice && <p className="message" role="status">{notice}</p>}
      {settings && <nav aria-label="Workspace" className="navigation">
        {(["meetings", "knowledge", "settings"] as const).map((section) => (
          <button key={section} className={view === section ? "is-current" : ""} aria-current={view === section ? "page" : undefined}
            onClick={() => { setView(section); setError(""); setNotice(""); }}>
            {section === "knowledge" ? "Knowledge bases" : section === "meetings" ? "Meetings" : "Settings"}
          </button>
        ))}
      </nav>}
      {booting ? <p role="status">Connecting to OpenMeet…</p> : !settings ? (
        <section className="panel signin">
          <h2>Sign in</h2>
          <form onSubmit={login}>
            <label>Operator token<input name="token" type="password" autoComplete="current-password" required /></label>
            <button disabled={!!busy}>{busy === "login" ? "Signing in…" : "Sign in"}</button>
          </form>
        </section>
      ) : view === "knowledge" ? (
        knowledgeAvailable ? <Knowledge bases={bases} reload={reloadBases} canIndex={settings.openai_configured} /> :
          <section className="panel"><h2>Knowledge bases</h2><p className="muted">
            Enable PostgreSQL with pgvector in your server configuration to use knowledge bases.
          </p></section>
      ) : view === "settings" ? (
        <div className="columns settings-grid">
            <section className="panel">
              <h2>Provider settings</h2>
              <div className="provider-status"><span>Recall</span><span>{settings.recall_configured ? "Configured" : "Setup needed"}</span></div>
              <div className="provider-status"><span>OpenAI</span><span>{settings.openai_configured ? "Configured" : "Setup needed"}</span></div>
              <form onSubmit={save}>
                <label>Recall region<select name="recall_region" defaultValue={settings.recall_region}>
                  <option value="us-west-2">US West</option><option value="us-east-1">US East</option>
                  <option value="eu-central-1">EU Central</option><option value="ap-northeast-1">Japan</option>
                </select></label>
                <label>Recall API key<input name="recall_api_key" type="password" autoComplete="new-password" required /></label>
                <label>Recall webhook secret<input name="recall_webhook_secret" type="password" autoComplete="new-password" required /></label>
                <label>OpenAI API key<input name="openai_key" type="password" autoComplete="new-password" required /></label>
                <button disabled={!!busy || active || !settings.can_save}>Save provider keys</button>
              </form>
              {!settings.can_save && <p className="muted">Set the server encryption key to save credentials here.</p>}
              <button className="secondary check" disabled={!!busy || !settings.recall_configured || !settings.openai_configured}
                onClick={() => void perform("check", async () => {
                  const result = await api<{ recall: boolean; text_model: boolean; speech_model: boolean; embedding_model?: boolean }>("settings/check", "POST");
                  const embedding = result.embedding_model === undefined ? "" :
                    ` · Embeddings ${result.embedding_model ? "available" : "unavailable"}`;
                  setNotice(`Recall ${result.recall ? "connected" : "unavailable"} · Text model ${result.text_model ? "available" : "unavailable"} · Voice model ${result.speech_model ? "available" : "unavailable"}${embedding}`);
                })}>{busy === "check" ? "Checking…" : "Check connections"}</button>
            </section>
            <section className="panel">
              <h2>Storage</h2>
              <div className="provider-status"><span>PostgreSQL</span><span>{settings.database_configured ? "Configured" : "In-memory meetings"}</span></div>
              <div className="provider-status"><span>Knowledge bases</span><span>{settings.knowledge_available ? "Enabled" : "Disabled"}</span></div>
              <div className="provider-status"><span>Credential encryption</span><span>{settings.can_save ? "Enabled" : "Setup needed"}</span></div>
              <p className="muted">Provider keys stay on your server. Recall processes meeting audio, and OpenAI processes the text needed for replies, summaries, and indexing.</p>
            </section>
        </div>
      ) : (
        <div className="columns">
          <aside>
            <section className="panel">
              <h2>Join a meeting</h2>
              <form onSubmit={join}>
                <label>Google Meet or Zoom link<input name="meeting_url" type="url" placeholder="https://…" required /></label>
                <label>Bot name<input name="bot_name" defaultValue="OpenMeet" maxLength={60} required /></label>
                {knowledgeAvailable && <label>Context<select name="knowledge_id">
                  <option value="">Meeting conversation only</option>
                  {bases.filter((item) => item.allow_spoken_answers && item.ready_count > 0).map((item) => (
                    <option key={item.id} value={item.id}>{item.name} (spoken answers)</option>
                  ))}
                </select></label>}
                {knowledgeAvailable && <p className="muted compact">Everyone in the call can hear answers from an attached base.{indexing && " Documents are still indexing."}</p>}
                <button disabled={!!busy || active || !settings.recall_configured}>{busy === "join" ? "Joining…" : "Join meeting"}</button>
              </form>
              {!settings.recall_configured && <p className="muted">Set up Recall in Settings to join a meeting.</p>}
            </section>
            <section className="panel">
              <h2>Meeting history</h2>
              {!sessions.length ? <p className="muted">Meetings you start will appear here.</p> : <ul className="record-list history">
                {sessions.map((item) => <li key={item.id}>
                  <button className={`record ${selected === item.id ? "is-selected" : ""}`} aria-pressed={selected === item.id}
                    onClick={() => setSelected(item.id)}>
                    <strong>{item.name} · {platform(item.platform)}</strong>
                    <span>{label(item.status)}{item.created_at && ` · ${new Date(item.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`}</span>
                  </button>
                </li>)}
              </ul>}
            </section>
          </aside>
          <div>
            <section className="panel meeting">
              <div className="heading">
                <h2>{current ? `${current.name} · ${platform(current.platform)}` : "Meeting details"}</h2>
                {current && <span className={`status ${current.status === "listening" ? "live" : ""}`}>{label(current.status)}</span>}
              </div>
              {!current ? <p className="muted">Join a meeting to see its transcript and answers.</p> : (
                <>
                  <div className="meeting-controls">
                    <p>{attachedBase?.name || "Meeting conversation only"}{attachedBase && !attachedBase.allow_spoken_answers && " · Spoken answers disabled"}{current.agent_ready && " · Audio connected"}</p>
                    {!terminal(current.status) && <button className="secondary" disabled={!!busy || !current.provider_bot_id || current.leave_accepted}
                      onClick={() => void perform("stop", async () => {
                        setMeeting(await api<Session>(`sessions/${current.id}/stop`, "POST"));
                      })}>Leave meeting</button>}
                  </div>
                  {!terminal(current.status) && <button className="secondary" disabled={!!busy || current.status === "starting"}
                    onClick={() => void perform("recover", async () => {
                      setMeeting(await api<Session>(`sessions/${current.id}/recover`, "POST"));
                    })}>Check bot status</button>}
                  {current.leave_accepted && !terminal(current.status) && <p className="muted">Recall accepted the leave request. Waiting for confirmation that the bot left.</p>}
                  {current.can_release_join && <button className="secondary danger" disabled={!!busy} onClick={() => {
                    if (window.confirm("Check your Recall workspace first. Release this slot only if no matching bot exists. A remote bot could still appear later.")) {
                      void perform("release", async () => {
                        const updated = await api<Session>(`sessions/${current.id}/release-join`, "POST");
                        setMeeting(updated);
                        setSessions((items) => items.map((item) => item.id === updated.id ? updated : item));
                      });
                    }
                  }}>Release meeting slot</button>}
                  {current.reason && <p className="muted">{current.reason === "join_released_by_operator"
                    ? "Meeting slot released after Recall lookup found no matching bot."
                    : current.reason.replaceAll("_", " ")}</p>}
                  {current.latest_question && <div className="answer">
                    <h3>{current.latest_question}</h3>
                    {current.answer && current.answer_question !== current.latest_question && <p className="muted">Previous answer to “{current.answer_question}”</p>}
                    {current.answer && <p>{current.answer}</p>}
                    {!!current.answer_sources?.length && <ul className="sources" aria-label="Sources">
                      {current.answer_sources.map((source) => <li key={source.id}>
                        [{source.id}] {source.filename}{source.page ? `, page ${source.page}` : ""}
                      </li>)}
                    </ul>}
                    <p className="muted" role="status">{replyLabel(current, settings.openai_configured)}</p>
                  </div>}
                  {current.skipped_question && <p className="muted">Last question skipped while busy: “{current.skipped_question}”</p>}
                  {terminal(current.status) && settings.database_configured && <section className="summary">
                    <div className="heading"><h3>Meeting summary</h3>
                      {current.summary_status === "failed" && <button className="secondary" disabled={!!busy || !settings.openai_configured}
                        onClick={() => void perform("summary", async () => {
                          await api(`sessions/${current.id}/summary/retry`, "POST");
                          setMeeting({ ...current, summary_status: "queued", summary_error: null });
                        })}>Retry summary</button>}
                    </div>
                    {current.summary && <>
                      {current.summary_status !== "done" && <p className="muted">Previous version</p>}
                      <p>{current.summary.overview}</p>
                      <h4>Decisions</h4>
                      {current.summary.decisions.length ? <ul>{current.summary.decisions.map((decision, index) => <li key={index}>{decision}</li>)}</ul> :
                        <p className="muted compact">No decisions were recorded.</p>}
                      <h4>Action items</h4>
                      {current.summary.action_items.length ? <ul>{current.summary.action_items.map((item, index) => <li key={index}>
                        {item.task}{item.owner && ` · ${item.owner}`}{item.due && ` · Due ${item.due}`}
                      </li>)}</ul> : <p className="muted compact">No action items were recorded.</p>}
                    </>}
                    {current.summary_status === "queued" || current.summary_status === "running" ?
                      <p className="muted" role="status">Preparing the meeting summary…</p> : current.summary_error ?
                        <p className="muted">{current.summary_error}</p> : !current.summary &&
                          <p className="muted">A summary appears here when a completed meeting has a transcript.</p>}
                  </section>}
                  <div className="heading transcript-title"><h3>Transcript</h3>
                    {!!current.transcript.length && <button className="secondary" disabled={!!busy}
                      onClick={() => void perform("download", () => exportTranscript(current))}>Download transcript</button>}
                  </div>
                  {current.transcript.length === 0 ? <p className="muted">Waiting for speech from the meeting.</p> : (
                    <ol className="transcript">
                      {current.transcript.map((turn, index) => <li key={`${turn.speaker_id}-${turn.start_seconds}-${index}`}>
                        <time>{nameForTime(turn.start_seconds)}</time>
                        <div><strong>{turn.speaker || "Participant"}</strong><p>{turn.text}</p></div>
                      </li>)}
                    </ol>
                  )}
                  {terminal(current.status) && settings.database_configured && <button className="secondary danger archive-delete"
                    disabled={!!busy} onClick={() => {
                      if (window.confirm("Delete this meeting, its transcript, and its summary?")) {
                        void perform("delete", async () => {
                          await api(`sessions/${current.id}`, "DELETE");
                          const remaining = sessions.filter((item) => item.id !== current.id);
                          setSessions(remaining);
                          setSelected(remaining[0]?.id || "");
                          setMeeting(null);
                        });
                      }
                    }}>Delete meeting</button>}
                </>
              )}
            </section>
          </div>
        </div>
      )}
    </main>
  );
}
