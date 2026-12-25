"use client";

import { Loader2 } from "lucide-react";
import { useRouter, useSelectedLayoutSegments } from "next/navigation";
import {
  createContext,
  type Dispatch,
  type FormEvent,
  type ReactNode,
  type SetStateAction,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import { toast } from "sonner";
import { BrandLogo } from "@/components/BrandLogo";
import { SignInPanel } from "@/features/auth/SignInPanel";
import { terminal } from "@/features/meetings/types";
import { meetingPage } from "@/features/meetings/useSelectedMeeting";
import { type Action, api, ApiError, type KnowledgeBase, type SessionItem, type Settings, type Task } from "@/lib/api";
import { type Feed, useFeed } from "./useFeed";
import { usePoll } from "./usePoll";

export type Section = "setup" | "meetings" | "decisions" | "tasks" | "approvals" | "agents" | "knowledge" | "connectors" | "settings";

type Console = {
  section: Section;
  settings: Settings;
  /** The bot cannot join and speak yet. */
  needsSetup: boolean;
  setSettings: (settings: Settings) => void;
  bases: KnowledgeBase[];
  reloadBases: () => Promise<void>;
  indexing: boolean;
  sessions: SessionItem[];
  setSessions: Dispatch<SetStateAction<SessionItem[]>>;
  /** Work drafted for other apps, with what is waiting first. */
  actions: Action[];
  reloadActions: () => void;
  /** Work in the background, with what needs the operator first. */
  tasks: Task[];
  reloadTasks: () => void;
  /** The meeting the bot is in now, if any. */
  live: SessionItem | null;
  feed: Feed;
  /** The action in progress, or an empty string. */
  busy: string;
  perform: (action: string, operation: () => Promise<void>) => Promise<void>;
  error: string;
  /** Shows a failed request, or signs out if the session expired. Null clears it. */
  report: (failure: unknown) => void;
  logout: () => void;
};

const ConsoleContext = createContext<Console | null>(null);

export function useConsole(): Console {
  const value = useContext(ConsoleContext);
  if (!value) throw new Error("useConsole needs a ConsoleProvider");
  return value;
}

const TASK_NEWS: Record<string, string> = {
  waiting: "A background agent has a question",
  review: "A change is ready for you to check",
  done: "Work in the background is finished",
  failed: "Work in the background did not go well",
};

const setupNeeded = (settings: Settings) => !settings.recall_configured || !settings.speech_configured;

/** Such as "Chrome on macOS", to tell sign-ins apart. */
function deviceName() {
  const agent = navigator.userAgent;
  const find = (names: [string, string][]) => names.find(([mark]) => agent.includes(mark))?.[1];
  const browser = find([["Edg/", "Edge"], ["OPR/", "Opera"], ["Firefox/", "Firefox"], ["Chrome/", "Chrome"], ["Safari/", "Safari"]]);
  const system = find([["iPhone", "iPhone"], ["iPad", "iPad"], ["Android", "Android"], ["Mac OS", "macOS"], ["Windows", "Windows"], ["Linux", "Linux"]]);
  return `${browser ?? "Browser"} on ${system ?? "an unknown system"}`;
}

/** What every console page shares. Shows the sign-in screen, at any address, until there is a session. */
export function ConsoleProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const segment = useSelectedLayoutSegments().find((item) => !item.startsWith("("));
  const section: Section =
    segment === "setup" || segment === "decisions" || segment === "tasks" || segment === "approvals" || segment === "agents" || segment === "knowledge" || segment === "connectors" || segment === "settings" ? segment : "meetings";

  const [settings, setSettings] = useState<Settings | null>(null);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [actions, setActions] = useState<Action[]>([]);
  const [actionsChanged, setActionsChanged] = useState(0);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [tasksChanged, setTasksChanged] = useState(0);
  const [booting, setBooting] = useState(true);
  const [backendOffline, setBackendOffline] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const signedIn = settings !== null;
  const indexing = bases.some((base) => base.pending_count > 0);
  const live = sessions.find((item) => !terminal(item.status)) ?? null;

  const clearAuth = useCallback(() => {
    setSettings(null);
    setSessions([]);
    setBases([]);
    setActions([]);
    setTasks([]);
  }, []);

  const report = useCallback(
    (failure: unknown) => {
      if (failure instanceof ApiError && failure.status === 401) clearAuth();
      setError(failure === null ? "" : failure instanceof Error ? failure.message : "The request failed.");
    },
    [clearAuth],
  );

  const boot = useCallback(async () => {
    setBooting(true);
    setBackendOffline(false);
    setError("");
    try {
      setSettings(await api<Settings>("settings"));
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.status === 401)) {
        setBackendOffline(!(failure instanceof ApiError) || failure.status >= 500);
        setError(failure instanceof Error ? failure.message : "Could not reach OpenMeet.");
      }
    } finally {
      setBooting(false);
    }
  }, []);

  useEffect(() => {
    void boot();
  }, [boot]);

  // An error belongs to the page it happened on.
  useEffect(() => setError(""), [section]);

  const reloadBases = useCallback(async () => {
    setBases(await api<KnowledgeBase[]>("knowledge"));
  }, []);

  const feed = useFeed(signedIn, (event) => {
    const page = event.meeting_id ? meetingPage(event.meeting_id) : "no meeting";
    if (event.type === "turn.updated" && event.status === "awaiting_approval" && !location.href.endsWith(page)) {
      toast("Something is waiting for your approval", {
        id: "approval",
        action: { label: "Review", onClick: () => router.push(page) },
      });
    }
    if (event.meeting_id && !location.href.endsWith(page)) {
      if (event.type === "turn.updated" && event.status === "noted") {
        toast("OpenMeet found something that may help", {
          id: "note",
          action: { label: "Look", onClick: () => router.push(page) },
        });
      }
      if (event.type === "message.added" && event.from_operator === false) {
        toast("An agent sent you a private message", {
          id: "message",
          action: { label: "Read", onClick: () => router.push(page) },
        });
      }
    }
    const news = event.type === "task.updated" && TASK_NEWS[event.status ?? ""];
    if (news && !location.href.endsWith(page) && section !== "tasks") {
      toast(news, { id: "task", action: { label: "Look", onClick: () => router.push("/console/tasks") } });
    }
    // The meeting's own page and the approvals page already show it.
    if (event.type === "action.updated" && event.status === "awaiting_approval" && !location.href.endsWith(page) && section !== "approvals") {
      toast("Some work is waiting for your approval", {
        id: "action",
        action: { label: "Review", onClick: () => router.push("/console/approvals") },
      });
    }
  });

  usePoll<Task[]>({
    path: settings?.database_configured ? "tasks" : null,
    restart: `${feed.version} ${tasksChanged}`,
    onData: (data) => {
      setTasks(data);
      return feed.connected ? 30_000 : 5000;
    },
    onError: report,
  });

  usePoll<KnowledgeBase[]>({
    path: settings?.knowledge_available && section !== "settings" ? "knowledge" : null,
    restart: `${section} ${indexing}`,
    onData: (data) => {
      setBases(data);
      return data.some((base) => base.pending_count > 0) ? 5000 : null;
    },
    onError: report,
  });

  usePoll<SessionItem[]>({
    path: signedIn ? "sessions" : null,
    restart: String(feed.version),
    onData: (data) => {
      setSessions(data);
      return feed.connected ? 30_000 : 5000;
    },
    onError: report,
  });

  usePoll<Action[]>({
    path: settings?.database_configured ? "actions" : null,
    restart: `${feed.version} ${actionsChanged}`,
    onData: (data) => {
      setActions(data);
      return feed.connected ? 30_000 : 5000;
    },
    onError: report,
  });

  async function perform(action: string, operation: () => Promise<void>) {
    setBusy(action);
    setError("");
    try {
      await operation();
    } catch (failure) {
      report(failure);
      toast.error(failure instanceof Error ? failure.message : "The request failed.");
    } finally {
      setBusy("");
    }
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("token");
    void perform("login", async () => {
      const entered = await api<Settings>("login", "POST", { token, device: deviceName() });
      setSettings(entered);
      if (setupNeeded(entered)) router.push("/console/setup");
      setBackendOffline(false);
      form.reset();
      toast.success("Signed in to OpenMeet Console");
    });
  }

  function logout() {
    void perform("logout", async () => {
      await api("logout", "POST");
      clearAuth();
      router.push("/console");
      toast.success("Signed out");
    });
  }

  if (booting) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-background">
        <BrandLogo size="lg" />
        <div className="flex items-center gap-2 font-mono text-xs text-ink-3" role="status">
          <Loader2 className="size-3.5 animate-spin text-primary" aria-hidden="true" />
          Connecting to OpenMeet…
        </div>
      </div>
    );
  }

  if (!settings) {
    return (
      <SignInPanel
        busy={busy}
        error={error}
        backendOffline={backendOffline}
        onLogin={login}
        onRetry={() => void boot()}
      />
    );
  }

  return (
    <ConsoleContext
      value={{
        section, settings, needsSetup: setupNeeded(settings), setSettings, bases, reloadBases, indexing, sessions, setSessions, actions,
        reloadActions: () => setActionsChanged((count) => count + 1), tasks,
        reloadTasks: () => setTasksChanged((count) => count + 1), live, feed, busy, perform,
        error, report, logout,
      }}
    >
      {children}
    </ConsoleContext>
  );
}
