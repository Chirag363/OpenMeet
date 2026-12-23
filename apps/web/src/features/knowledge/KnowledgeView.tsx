"use client";

import { DragEvent, FormEvent, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Database,
  FileText,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Unlock,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import SpotlightCard from "@/components/SpotlightCard";
import { StatusPill } from "@/components/StatusPill";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type Document, type KnowledgeBase } from "@/lib/api";
import { cn } from "@/lib/utils";

const STATES: Record<string, string> = {
  queued: "Queued",
  running: "Indexing",
  done: "Ready",
  failed: "Failed",
};

const MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".md", ".txt"];

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function Knowledge({
  bases,
  reload,
  canIndex,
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
  const [pickedFile, setPickedFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setPickedFile(null);
    setFileError("");
  }, [baseId]);

  useEffect(() => {
    if (!baseId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let backoff = 5000;

    async function refresh() {
      if (document.visibilityState !== "visible") {
        timer = setTimeout(refresh, 4000);
        return;
      }
      try {
        const update = await api<Document[]>(`knowledge/${baseId}/documents`);
        if (!active) return;
        setDocuments(update);
        setRefreshIssue("");
        backoff = 5000;
        if (update.some((doc) => doc.status === "queued" || doc.status === "running")) {
          timer = setTimeout(refresh, 1800);
        } else {
          await reload();
        }
      } catch (error) {
        if (!active) return;
        setRefreshIssue(error instanceof Error ? error.message : "Could not load documents.");
        timer = setTimeout(refresh, backoff);
        backoff = Math.min(15000, backoff * 1.5);
      }
    }

    function onVisibility() {
      if (document.visibilityState === "visible" && active) {
        if (timer) clearTimeout(timer);
        void refresh();
      }
    }

    void refresh();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [baseId, reload, version]);

  async function run(operation: () => Promise<void>, successMessage?: string) {
    setIssue("");
    setBusy(true);
    try {
      await operation();
      await reload();
      setVersion((value) => value + 1);
      if (successMessage) toast.success(successMessage);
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
    }, "Knowledge base created");
  }

  function validateAndStageFile(file: File | null) {
    setFileError("");
    if (!file) {
      setPickedFile(null);
      return;
    }
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setPickedFile(null);
      setFileError("Choose a .pdf, .md, or .txt file.");
      return;
    }
    if (file.size === 0) {
      setPickedFile(null);
      setFileError("This file is empty.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setPickedFile(null);
      setFileError(`File is ${formatBytes(file.size)}. Maximum supported size is 5 MB.`);
      return;
    }
    setPickedFile(file);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0] ?? null;
    validateAndStageFile(file);
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!baseId || !pickedFile) return;
    const file = pickedFile;
    void run(async () => {
      await api(`knowledge/${baseId}/documents`, "POST", file);
      setPickedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }, `Uploaded ${file.name}`);
  }

  return (
    <div className="flex flex-col gap-5">
      {(issue || refreshIssue) && (
        <Alert variant="destructive" className="border-destructive/40 bg-destructive/10">
          <AlertTriangle className="size-4" />
          <AlertDescription className="text-xs text-danger-ink-soft">
            {issue || refreshIssue}
          </AlertDescription>
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
        {/* Left: Vault List & Creator */}
        <section className="flex flex-col gap-5 rounded-2xl border border-line bg-card p-5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex size-8 items-center justify-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
              <Database className="size-4" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-display text-base font-semibold text-foreground">
                Knowledge Vaults
              </h2>
              <p className="text-[11px] text-ink-4">pgvector semantic retrieval bases</p>
            </div>
          </div>

          <form onSubmit={create} className="flex flex-col gap-2.5">
            <Label htmlFor="new-kb-name" className="text-xs font-medium text-ink-2">
              New knowledge base
            </Label>
            <div className="flex gap-2">
              <Input
                id="new-kb-name"
                name="name"
                placeholder="Product documentation"
                maxLength={80}
                required
                className="h-9 border-line-strong bg-surface-sunken text-xs placeholder:text-ink-5"
              />
              <Button
                type="submit"
                size="sm"
                disabled={busy}
                className="h-9 shrink-0 rounded-lg bg-primary px-3 text-primary-foreground hover:bg-primary/90"
              >
                <Plus data-icon="inline-start" />
                Create
              </Button>
            </div>
          </form>

          {bases.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line bg-surface-sunken/60 px-4 py-8 text-center text-xs text-ink-4">
              Create a vault to organize PDF, Markdown, or text documents for cited call replies.
            </div>
          ) : (
            <ul className="flex flex-col gap-2">
              {bases.map((item) => {
                const isSelected = baseId === item.id;
                const progress =
                  item.document_count > 0
                    ? Math.round((item.ready_count / item.document_count) * 100)
                    : 0;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => {
                        if (item.id !== baseId) {
                          setDocuments([]);
                          setSelected(item.id);
                        }
                      }}
                      className={cn(
                        "flex w-full flex-col gap-2.5 rounded-xl border p-3.5 text-left transition-all",
                        isSelected
                          ? "border-primary/40 bg-primary/[0.08]"
                          : "border-line bg-surface-sunken hover:border-line-stronger",
                      )}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <strong className="truncate text-sm font-medium text-foreground">
                          {item.name}
                        </strong>
                        <span
                          className={cn(
                            "inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px]",
                            item.allow_spoken_answers
                              ? "border-primary/30 bg-primary/10 text-primary"
                              : "border-line-strong bg-fill text-ink-3",
                          )}
                        >
                          {item.allow_spoken_answers ? (
                            <>
                              <Unlock className="size-2.5" aria-hidden="true" />
                              Spoken
                            </>
                          ) : (
                            <>
                              <Lock className="size-2.5" aria-hidden="true" />
                              Private
                            </>
                          )}
                        </span>
                      </div>

                      <div className="flex flex-col gap-1.5">
                        <div className="flex items-center justify-between font-mono text-[10px] text-ink-4">
                          <span>
                            {item.ready_count} / {item.document_count} ready
                          </span>
                          {item.pending_count > 0 && (
                            <span className="inline-flex items-center gap-1 text-signal-cyan">
                              <Loader2 className="size-2.5 animate-spin" aria-hidden="true" />
                              {item.pending_count} indexing
                            </span>
                          )}
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-fill-strong">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-primary to-signal-cyan transition-all duration-300"
                            style={{ width: `${progress}%` }}
                          />
                        </div>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Right: Selected Base Inspector */}
        <SpotlightCard
          spotlightColor="var(--signal-cyan)"
          intensity={0.09}
          borderGlow={0.4}
          className="rounded-2xl p-6"
        >
          {!base ? (
            <div className="flex min-h-[340px] flex-col items-center justify-center gap-2 text-center">
              <FileText className="size-6 text-ink-5" aria-hidden="true" />
              <p className="font-display text-lg font-semibold text-foreground">
                No vault selected
              </p>
              <p className="max-w-sm text-xs text-ink-4">
                Create a knowledge base on the left to upload and index documents.
              </p>
            </div>
          ) : (
            <div className="flex flex-col gap-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="font-display text-2xl font-semibold text-foreground">
                    {base.name}
                  </h2>
                  <p className="mt-1 font-mono text-[11px] text-ink-4">
                    {base.ready_count} ready · {base.document_count} total documents
                  </p>
                </div>

                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      className="rounded-lg border-destructive/40 bg-destructive/10 text-danger-ink hover:bg-destructive/20 hover:text-white"
                    >
                      <Trash2 data-icon="inline-start" />
                      Delete base
                    </Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent className="border-line-strong bg-card text-foreground">
                    <AlertDialogHeader>
                      <AlertDialogTitle className="font-display">
                        Delete “{base.name}”?
                      </AlertDialogTitle>
                      <AlertDialogDescription className="text-sm text-ink-3">
                        All uploaded documents and indexed embeddings inside this vault will be
                        permanently removed.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
                        Cancel
                      </AlertDialogCancel>
                      <AlertDialogAction
                        variant="destructive"
                        onClick={() =>
                          void run(async () => {
                            await api(`knowledge/${base.id}`, "DELETE");
                            setDocuments([]);
                            setSelected("");
                          }, `Deleted ${base.name}`)
                        }
                      >
                        Delete base
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </div>

              {/* 2D Call-Shareable Policy Card */}
              <div
                className={cn(
                  "flex flex-col justify-between gap-4 rounded-2xl border p-4 sm:flex-row sm:items-center",
                  base.allow_spoken_answers
                    ? "border-primary/30 bg-primary/[0.06]"
                    : "border-warning/30 bg-warning/[0.06]",
                )}
              >
                <div className="flex items-start gap-3">
                  <span
                    className={cn(
                      "inline-flex size-9 shrink-0 items-center justify-center rounded-xl border",
                      base.allow_spoken_answers
                        ? "border-primary/30 bg-primary/15 text-primary"
                        : "border-warning/30 bg-warning/15 text-warning",
                    )}
                  >
                    {base.allow_spoken_answers ? (
                      <ShieldCheck className="size-4" aria-hidden="true" />
                    ) : (
                      <ShieldAlert className="size-4" aria-hidden="true" />
                    )}
                  </span>
                  <div>
                    <p className="text-sm font-semibold text-foreground">
                      {base.allow_spoken_answers
                        ? "Spoken answers approved for calls"
                        : "Private for meetings"}
                    </p>
                    <p className="mt-0.5 text-xs leading-relaxed text-ink-2">
                      {base.allow_spoken_answers
                        ? "Any participant can ask about these documents when attached to a call. Everyone hears the answer."
                        : "Excluded from call audio until you approve all documents inside this vault for spoken answers."}
                    </p>
                  </div>
                </div>

                {base.allow_spoken_answers ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await api(`knowledge/${base.id}`, "PUT", {
                          allow_spoken_answers: false,
                        });
                      }, "Vault set to private")
                    }
                    className="shrink-0 rounded-lg border-line-stronger bg-surface-sunken hover:bg-surface-raised"
                  >
                    <Lock data-icon="inline-start" />
                    Make private
                  </Button>
                ) : (
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        type="button"
                        size="sm"
                        disabled={busy}
                        className="shrink-0 rounded-lg bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
                      >
                        <Unlock data-icon="inline-start" />
                        Allow spoken answers
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent className="border-line-strong bg-card text-foreground">
                      <AlertDialogHeader>
                        <AlertDialogTitle className="font-display">
                          Approve “{base.name}” for spoken answers?
                        </AlertDialogTitle>
                        <AlertDialogDescription className="text-sm text-ink-3">
                          Once attached to a meeting, any participant — including external guests —
                          can trigger spoken answers drawn from all documents in this vault.
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
                          Keep private
                        </AlertDialogCancel>
                        <AlertDialogAction
                          onClick={() =>
                            void run(async () => {
                              await api(`knowledge/${base.id}`, "PUT", {
                                allow_spoken_answers: true,
                              });
                            }, "Spoken answers approved")
                          }
                        >
                          Approve for calls
                        </AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                )}
              </div>

              {/* Upload Drop Zone */}
              <form onSubmit={upload} className="flex flex-col gap-3">
                <div
                  onDragOver={(event) => {
                    event.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={handleDrop}
                  className={cn(
                    "flex flex-col items-center justify-center gap-2 rounded-2xl border border-dashed px-5 py-7 text-center transition-colors",
                    dragging
                      ? "border-primary bg-primary/[0.08]"
                      : "border-line-strong bg-surface-sunken/80 hover:border-line-stronger",
                  )}
                >
                  <Upload className="size-5 text-primary" aria-hidden="true" />
                  <p className="text-xs font-medium text-foreground">
                    Drop a document here, or{" "}
                    <button
                      type="button"
                      className="text-primary underline underline-offset-4 hover:text-primary/80"
                      onClick={() => fileInputRef.current?.click()}
                    >
                      browse files
                    </button>
                  </p>
                  <p className="font-mono text-[10px] text-ink-4">
                    PDF, Markdown, or UTF-8 text · max 5 MB
                  </p>
                  <input
                    ref={fileInputRef}
                    type="file"
                    name="document"
                    accept=".pdf,.md,.txt"
                    className="sr-only"
                    aria-label="Choose document to upload"
                    onChange={(event) => validateAndStageFile(event.target.files?.[0] ?? null)}
                  />
                  {pickedFile && (
                    <span className="mt-2 inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 font-mono text-[11px] text-primary">
                      <FileText className="size-3" aria-hidden="true" />
                      {pickedFile.name} · {formatBytes(pickedFile.size)}
                    </span>
                  )}
                </div>

                {fileError && <p className="text-xs text-danger-ink">{fileError}</p>}

                <div className="flex flex-wrap items-center gap-3">
                  <Button
                    type="submit"
                    disabled={busy || !canIndex || !pickedFile}
                    className="h-9 rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground hover:bg-primary/90"
                  >
                    {busy ? (
                      <>
                        <Loader2 data-icon="inline-start" className="animate-spin" />
                        Working…
                      </>
                    ) : (
                      <>
                        <Upload data-icon="inline-start" />
                        Upload and index
                      </>
                    )}
                  </Button>
                  {!canIndex && (
                    <p className="text-xs text-ink-3">
                      Add an OpenAI or Gemini key in Settings to index documents.
                    </p>
                  )}
                </div>
              </form>

              {/* Document List */}
              <div className="flex flex-col gap-2">
                <h3 className="font-mono text-[11px] font-medium tracking-wider text-ink-3 uppercase">
                  Indexed Documents
                </h3>
                {documents.length === 0 ? (
                  <p className="rounded-xl border border-line bg-surface-sunken/60 px-4 py-6 text-center text-xs text-ink-4">
                    Upload a document to make it searchable for cited answers.
                  </p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {documents.map((item) => (
                      <li
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface-sunken px-4 py-3"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <FileText
                              className="size-3.5 shrink-0 text-ink-4"
                              aria-hidden="true"
                            />
                            <strong className="truncate text-xs font-medium text-foreground">
                              {item.filename}
                            </strong>
                          </div>
                          {item.error && (
                            <p className="mt-1 text-[11px] text-danger-ink [overflow-wrap:anywhere]">
                              {item.error}
                            </p>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          <StatusPill
                            status={item.status}
                            label={STATES[item.status] || item.status}
                          />

                          {item.status === "failed" && (
                            <Button
                              type="button"
                              variant="outline"
                              size="xs"
                              disabled={busy || !canIndex}
                              onClick={() =>
                                void run(
                                  () =>
                                    api(
                                      `knowledge/${base.id}/documents/${item.id}/retry`,
                                      "POST",
                                    ).then(() => undefined),
                                  "Re-queued document",
                                )
                              }
                              className="border-line-strong bg-card hover:bg-surface-raised"
                            >
                              <RefreshCw data-icon="inline-start" />
                              Retry
                            </Button>
                          )}

                          <AlertDialog>
                            <AlertDialogTrigger asChild>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon-xs"
                                disabled={busy}
                                aria-label={`Delete ${item.filename}`}
                                className="text-ink-3 hover:bg-destructive/15 hover:text-danger-ink"
                              >
                                <Trash2 className="size-3.5" />
                              </Button>
                            </AlertDialogTrigger>
                            <AlertDialogContent className="border-line-strong bg-card text-foreground">
                              <AlertDialogHeader>
                                <AlertDialogTitle className="font-display">
                                  Delete “{item.filename}”?
                                </AlertDialogTitle>
                                <AlertDialogDescription className="text-sm text-ink-3">
                                  This document and its vector chunks will be permanently removed
                                  from “{base.name}”.
                                </AlertDialogDescription>
                              </AlertDialogHeader>
                              <AlertDialogFooter>
                                <AlertDialogCancel className="border-line-strong bg-surface-raised text-foreground hover:bg-surface-raised-2">
                                  Cancel
                                </AlertDialogCancel>
                                <AlertDialogAction
                                  variant="destructive"
                                  onClick={() =>
                                    void run(
                                      () =>
                                        api(
                                          `knowledge/${base.id}/documents/${item.id}`,
                                          "DELETE",
                                        ).then(() => undefined),
                                      `Deleted ${item.filename}`,
                                    )
                                  }
                                >
                                  Delete document
                                </AlertDialogAction>
                              </AlertDialogFooter>
                            </AlertDialogContent>
                          </AlertDialog>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </SpotlightCard>
      </div>
    </div>
  );
}
