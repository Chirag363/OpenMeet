const audio = document.querySelector("audio");
const statusText = document.querySelector("#agent-status-text");
const audioPath = `${location.pathname}/audio`;
const headers = { Authorization: `Bearer ${location.hash.slice(1)}` };
const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

function setState(state, label) {
  if (document.body?.dataset) {
    document.body.dataset.state = state;
  }
  if (statusText) {
    statusText.textContent = label;
  }
}

async function play(blob) {
  const url = URL.createObjectURL(blob);
  const finished = AbortSignal.timeout(50_000);
  setState("speaking", "Speaking");
  try {
    audio.src = url;
    return await new Promise((resolve) => {
      const listeners = new AbortController();
      const complete = (played) => {
        listeners.abort();
        resolve(played);
      };
      const options = { once: true, signal: listeners.signal };
      audio.addEventListener("ended", () => complete(true), options);
      audio.addEventListener("error", () => complete(false), options);
      finished.addEventListener("abort", () => complete(false), options);
      audio.play().catch(() => complete(false));
    });
  } finally {
    audio.pause();
    audio.removeAttribute("src");
    URL.revokeObjectURL(url);
    setState("listening", "Listening");
  }
}

async function acknowledge(clipId, played) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const result = await fetch(`${audioPath}/${encodeURIComponent(clipId)}`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ played }),
        signal: AbortSignal.timeout(2500),
      });
      if (result.ok || result.status < 500) return;
    } catch {
      // Retrying the acknowledgment does not replay the clip.
    }
    await wait(500);
  }
}

async function deliverAudio() {
  if (!location.hash) return;
  setState("listening", "Listening");
  while (true) {
    try {
      const response = await fetch(audioPath, { headers, signal: AbortSignal.timeout(5000) });
      if ([401, 404, 410].includes(response.status)) {
        setState("ended", "Session ended");
        return;
      }
      if (response.status === 200) {
        const clipId = response.headers.get("OpenMeet-Clip-Id");
        const played = await play(await response.blob());
        if (clipId) await acknowledge(clipId, played);
      }
    } catch {
      // Each clip is handed out once so a lost response cannot replay it.
    }
    await wait(500);
  }
}

void deliverAudio();
