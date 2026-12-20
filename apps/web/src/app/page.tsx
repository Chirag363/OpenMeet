"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { SignInPanel } from "../features/auth/SignInPanel";
import { Knowledge } from "../features/knowledge/KnowledgeView";
import { JoinMeetingForm } from "../features/meetings/JoinMeetingForm";
import { MeetingDetail } from "../features/meetings/MeetingDetail";
import { MeetingHistory } from "../features/meetings/MeetingHistory";
import { terminal, type Session, type SessionItem } from "../features/meetings/types";
import { SettingsView } from "../features/settings/SettingsView";
import { api, ApiError, type KnowledgeBase, type Settings } from "../lib/api";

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
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [signedIn, knowledgeAvailable, view]);

  useEffect(() => {
    let active = true;
    void api<Settings>("settings")
      .then((data) => {
        if (active) setSettings(data);
      })
      .catch((failure: ApiError) => {
        if (active && failure.status !== 401) setError(failure.message);
      })
      .finally(() => {
        if (active) setBooting(false);
      });
    return () => {
      active = false;
    };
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
          setSettings(null);
          setSessions([]);
          setSelected("");
          setMeeting(null);
          setBases([]);
          joinAttempt.current = null;
          return;
        }
        setError(failure instanceof Error ? failure.message : "Could not load meeting history");
      }
      timer = setTimeout(refreshList, 5000);
    }
    void refreshList();
    return () => {
      active = false;
      clearTimeout(timer);
    };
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
        setSessions((items) => items.map((item) => (item.id === current.id ? current : item)));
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
    return () => {
      active = false;
      clearTimeout(timer);
    };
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

  function checkConnections() {
    void perform("check", async () => {
      const result = await api<{
        recall: boolean;
        text_model: boolean;
        speech_model: boolean;
        embedding_model?: boolean;
      }>("settings/check", "POST");
      const embedding =
        result.embedding_model === undefined
          ? ""
          : ` · Embeddings ${result.embedding_model ? "available" : "unavailable"}`;
      setNotice(
        `Recall ${result.recall ? "connected" : "unavailable"} · Text model ${result.text_model ? "available" : "unavailable"} · Voice model ${result.speech_model ? "available" : "unavailable"}${embedding}`,
      );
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
    const attempt =
      previous?.payload === payload ? previous : { id: crypto.randomUUID(), payload };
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

  return (
    <main>
      <header className="top">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            O
          </span>
          <h1>OpenMeet</h1>
        </div>
        {settings && (
          <button
            className="secondary"
            disabled={!!busy}
            onClick={() =>
              void perform("logout", async () => {
                await api("logout", "POST");
                joinAttempt.current = null;
                setSettings(null);
                setSessions([]);
                setSelected("");
                setMeeting(null);
                setView("meetings");
                setBases([]);
              })
            }
          >
            Sign out
          </button>
        )}
      </header>
      {error && (
        <p className="message error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="message" role="status">
          {notice}
        </p>
      )}
      {settings && (
        <nav aria-label="Workspace" className="navigation">
          {(["meetings", "knowledge", "settings"] as const).map((section) => (
            <button
              key={section}
              className={view === section ? "is-current" : ""}
              aria-current={view === section ? "page" : undefined}
              onClick={() => {
                setView(section);
                setError("");
                setNotice("");
              }}
            >
              {section === "knowledge"
                ? "Knowledge bases"
                : section === "meetings"
                  ? "Meetings"
                  : "Settings"}
            </button>
          ))}
        </nav>
      )}
      {booting ? (
        <p role="status">Connecting to OpenMeet…</p>
      ) : !settings ? (
        <SignInPanel busy={busy} onLogin={login} />
      ) : view === "knowledge" ? (
        knowledgeAvailable ? (
          <Knowledge bases={bases} reload={reloadBases} canIndex={settings.openai_configured} />
        ) : (
          <section className="panel">
            <h2>Knowledge bases</h2>
            <p className="muted">
              Enable PostgreSQL with pgvector in your server configuration to use knowledge bases.
            </p>
          </section>
        )
      ) : view === "settings" ? (
        <SettingsView
          settings={settings}
          busy={busy}
          active={active}
          onSave={save}
          onCheck={checkConnections}
        />
      ) : (
        <div className="columns">
          <aside>
            <JoinMeetingForm
              bases={bases}
              knowledgeAvailable={knowledgeAvailable}
              indexing={indexing}
              recallConfigured={settings.recall_configured}
              busy={busy}
              active={active}
              onJoin={join}
            />
            <MeetingHistory sessions={sessions} selected={selected} onSelect={setSelected} />
          </aside>
          <MeetingDetail
            current={current}
            attachedBase={attachedBase}
            settings={settings}
            busy={busy}
            onStop={(session) =>
              void perform("stop", async () => {
                setMeeting(await api<Session>(`sessions/${session.id}/stop`, "POST"));
              })
            }
            onRecover={(session) =>
              void perform("recover", async () => {
                setMeeting(await api<Session>(`sessions/${session.id}/recover`, "POST"));
              })
            }
            onRelease={(session) =>
              void perform("release", async () => {
                const updated = await api<Session>(`sessions/${session.id}/release-join`, "POST");
                setMeeting(updated);
                setSessions((items) =>
                  items.map((item) => (item.id === updated.id ? updated : item)),
                );
              })
            }
            onRetrySummary={(session) =>
              void perform("summary", async () => {
                await api(`sessions/${session.id}/summary/retry`, "POST");
                setMeeting({ ...session, summary_status: "queued", summary_error: null });
              })
            }
            onDownload={(_session, download) => void perform("download", download)}
            onDelete={(session) =>
              void perform("delete", async () => {
                await api(`sessions/${session.id}`, "DELETE");
                const remaining = sessions.filter((item) => item.id !== session.id);
                setSessions(remaining);
                setSelected(remaining[0]?.id || "");
                setMeeting(null);
              })
            }
          />
        </div>
      )}
    </main>
  );
}
