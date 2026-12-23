import { useEffect, useEffectEvent, useRef } from "react";
import { api } from "@/lib/api";

const RETRY_MS = 5000;

/**
 * Loads `path` now, on focus, and again after the delay `onData` returns (null stops). A hidden tab does not poll.
 * Pass a null path to turn it off, and change `restart` to load again.
 */
export function usePoll<T>({
  path,
  restart = "",
  onData,
  onError,
}: {
  path: string | null;
  restart?: string;
  onData: (data: T) => number | null;
  /** Called with null once a failed request recovers. */
  onError: (failure: unknown) => void;
}) {
  const receive = useEffectEvent(onData);
  const report = useEffectEvent(onError);
  const failed = useRef(false);

  useEffect(() => {
    if (!path) return;
    let latest = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load() {
      clearTimeout(timer);
      if (document.visibilityState !== "visible") return;
      const request = ++latest;
      let delay: number | null = RETRY_MS;
      try {
        const data = await api<T>(path!);
        if (request !== latest) return;
        if (failed.current) report(null);
        failed.current = false;
        delay = receive(data);
      } catch (failure) {
        if (request !== latest) return;
        failed.current = true;
        report(failure);
      }
      if (delay !== null) timer = setTimeout(load, delay);
    }

    const refresh = () => void load();
    refresh();
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      latest = -1;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [path, restart]);
}
