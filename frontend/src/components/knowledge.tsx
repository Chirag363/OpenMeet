"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, type Document, type KnowledgeBase } from "../lib/workspace";

const states: Record<string, string> = { queued: "Queued", running: "Indexing", done: "Ready", failed: "Failed" };

export function Knowledge({
  bases, reload, canIndex,
}: {
  bases: KnowledgeBase[];
  reload: () => Promise<void>;
  canIndex: boolean;
}) {
  const [selected, setSelected] = useState("");
  const base = bases.find((item) => item.id === selected) ?? bases[0];
  const baseId = base?.id;
  const [documents, setDocuments] = useState<Document[]>([]);
  const [issue, setIssue] = useState("");
  const [refreshIssue, setRefreshIssue] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!baseId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const update = await api<Document[]>(`knowledge/${baseId}/documents`);
        if (!active) return;
        setDocuments(update);
        setRefreshIssue("");
        if (update.some((doc) => doc.status === "queued" || doc.status === "running")) {
          timer = setTimeout(refresh, 1800);
        } else {
          await reload();
        }
      } catch (error) {
        if (active) {
          setRefreshIssue(error instanceof Error ? error.message : "Could not load documents.");
          timer = setTimeout(refresh, 5000);
        }
      }
    }
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [baseId, reload, version]);

  async function run(operation: () => Promise<void>) {
    setIssue("");
    setBusy(true);
    try {
      await operation();
      await reload();
      setVersion((value) => value + 1);
    } catch (error) {
      setIssue(error instanceof Error ? error.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const name = new FormData(form).get("name");
    void run(async () => {
      const created = await api<{ id: string }>("knowledge", "POST", { name });
      setSelected(created.id);
      form.reset();
    });
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("document");
    if (!baseId || !(file instanceof File) || file.size === 0) return;
    void run(async () => {
      await api(`knowledge/${baseId}/documents`, "POST", file);
      form.reset();
    });
  }

  return (
    <>
      {(issue || refreshIssue) && <p className="message error" role="alert">{issue || refreshIssue}</p>}
      <div className="columns">
        <section className="panel">
          <h2>Knowledge bases</h2>
          <form onSubmit={create}>
            <label>New knowledge base<input name="name" placeholder="Product documentation" maxLength={80} required /></label>
            <button disabled={busy}>Create knowledge base</button>
          </form>
          {bases.length > 0 && <ul className="record-list">
            {bases.map((item) => <li key={item.id}>
              <button type="button" className={`record ${baseId === item.id ? "is-selected" : ""}`}
                aria-pressed={baseId === item.id} onClick={() => {
                  if (item.id !== baseId) { setDocuments([]); setSelected(item.id); }
                }}>
                <strong>{item.name}</strong><span>{item.ready_count} of {item.document_count} documents ready</span>
                <span>{item.allow_spoken_answers ? "Spoken answers allowed" : "Private for meetings"}</span>
              </button>
            </li>)}
          </ul>}
        </section>
        <section className="panel">
          <div className="heading">
            <h2>{base?.name || "Documents"}</h2>
            {baseId && <button type="button" className="secondary danger" disabled={busy} onClick={() => {
              if (window.confirm(`Delete “${base.name}” and its documents?`)) {
                void run(async () => { await api(`knowledge/${baseId}`, "DELETE"); setDocuments([]); setSelected(""); });
              }
            }}>Delete base</button>}
          </div>
          {base ? (
            <>
              <p className="muted">{base.allow_spoken_answers
                ? "Any participant can ask about documents in this base when it is attached to a meeting. Everyone in the call can hear the answers."
                : "This base is private for meetings. Approve spoken answers to make it available in calls."}</p>
              <button type="button" className="secondary" disabled={busy} onClick={() => {
                if (!base.allow_spoken_answers && !window.confirm("Approve all documents in this base for spoken answers to everyone in a call?")) return;
                void run(async () => {
                  await api(`knowledge/${base.id}`, "PUT", { allow_spoken_answers: !base.allow_spoken_answers });
                });
              }}>{base.allow_spoken_answers ? "Make private" : "Allow spoken answers"}</button>
              <form onSubmit={upload}>
                <label>Document<input type="file" name="document" accept=".pdf,.md,.txt" required /></label>
                <p className="muted compact">PDF, Markdown, or UTF-8 text. Up to 5 MB.</p>
                <button disabled={busy || !canIndex}>Upload and index</button>
              </form>
              {!canIndex && <p className="muted">Set up OpenAI in Settings to index documents.</p>}
              {documents.length === 0 ? <p className="muted">Upload a document to make it available for meeting answers.</p> : (
                <ul className="document-list">
                  {documents.map((item) => <li key={item.id}>
                    <div><strong>{item.filename}</strong>
                      {item.error && <p className="muted compact">{item.error}</p>}
                    </div>
                    <span className={`status ${item.status === "done" ? "live" : ""}`}>{states[item.status] || item.status}</span>
                    <div className="document-actions">
                      {item.status === "failed" && <button className="secondary" disabled={busy || !canIndex}
                        onClick={() => void run(() => api(`knowledge/${base.id}/documents/${item.id}/retry`, "POST").then(() => undefined))}
                        >Retry</button>}
                      <button className="secondary danger" disabled={busy} onClick={() => {
                        if (window.confirm(`Delete “${item.filename}”?`)) {
                          void run(() => api(`knowledge/${base.id}/documents/${item.id}`, "DELETE").then(() => undefined));
                        }
                      }}>Delete</button>
                    </div>
                  </li>)}
                </ul>
              )}
            </>
          ) : <p className="muted">Create a knowledge base to organise and attach documents to meetings.</p>}
        </section>
      </div>
    </>
  );
}
