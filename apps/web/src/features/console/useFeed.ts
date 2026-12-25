import { useEffect, useEffectEvent, useState } from "react";

export type FeedEvent = { type: string; meeting_id?: string | null; status?: string; from_operator?: boolean };
/** `version` goes up when something changed. While connected there is no need to poll quickly. */
export type Feed = { connected: boolean; version: number };

/** Listens to live meeting events. The browser reconnects by itself and is sent what it missed. */
export function useFeed(enabled: boolean, onEvent: (event: FeedEvent) => void): Feed {
  const [feed, setFeed] = useState<Feed>({ connected: false, version: 0 });
  const receive = useEffectEvent(onEvent);

  useEffect(() => {
    if (!enabled) return;
    let source: EventSource;
    let settle: ReturnType<typeof setTimeout> | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;

    function connect() {
      source = new EventSource("/api/workspace/events");
      source.onopen = () => setFeed((now) => ({ connected: true, version: now.version + 1 }));
      source.onerror = () => {
        setFeed((now) => ({ ...now, connected: false }));
        // After an error reply, unlike a dropped connection, the browser gives up. Try again.
        if (source.readyState === EventSource.CLOSED) retry = setTimeout(connect, 5000);
      };
      source.onmessage = (message) => {
        receive(JSON.parse(message.data) as FeedEvent);
        // One answer causes several events at once, so load the result a single time.
        settle ??= setTimeout(() => {
          settle = undefined;
          setFeed((now) => ({ ...now, version: now.version + 1 }));
        }, 150);
      };
    }

    function disconnect() {
      source.close();
      clearTimeout(settle);
      settle = undefined;
      clearTimeout(retry);
      setFeed((now) => ({ ...now, connected: false }));
    }

    // The browser may keep a page you left, along with its connection. It allows only six, so give this one back.
    const back = (event: PageTransitionEvent) => event.persisted && connect();
    connect();
    window.addEventListener("pagehide", disconnect);
    window.addEventListener("pageshow", back);
    return () => {
      disconnect();
      window.removeEventListener("pagehide", disconnect);
      window.removeEventListener("pageshow", back);
    };
  }, [enabled]);

  return feed;
}
