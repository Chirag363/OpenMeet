const audio = document.querySelector("audio");
const find = (id) => document.getElementById(id);
const headers = { Authorization: `Bearer ${location.hash.slice(1)}` };
const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const hint = find("answer").textContent;
const labels = { listening: "Listening", thinking: "Thinking", speaking: "Speaking", silent: "Voice unavailable", ended: "Left the call" };
const camera = document.body.dataset.view === "camera";
let ended = false;
let playing = null; // { id, since, stop } while a clip is audible
let shown = ""; // The finished work on the shared screen

function show(state) {
  // The camera knows exactly when sound is playing. The shared screen goes by what the server reports.
  const now = playing ? "speaking" : camera && state.state === "speaking" ? "thinking" : state.state;
  const answer = state.answer || (state.question ? "…" : hint);
  document.body.dataset.state = now;
  find("status-text").textContent = labels[now];
  find("question").textContent = state.question ? `“${state.question}”` : "";
  find("by").textContent = camera && now === "listening" ? "" : state.by || "";
  find("answer").textContent = camera && now === "listening" ? hint : answer;
  find("answer").classList.toggle("long", answer.length > 150);
  find("sources").replaceChildren(...(state.sources || []).map((source) => {
    const item = document.createElement("li");
    item.textContent = source.page ? `${source.filename}, page ${source.page}` : source.filename;
    return item;
  }));
  find("captions").replaceChildren(...(state.captions || []).map((line) => {
    const item = document.createElement("p");
    const speaker = document.createElement("b");
    speaker.textContent = `${line.speaker} `;
    item.append(speaker, line.text);
    return item;
  }));
}

function showWork(work) {
  document.body.classList.toggle("has-work", !!work);
  const key = work ? JSON.stringify([work, innerWidth, innerHeight]) : "";
  if (key === shown) return;
  shown = key;
  if (!work) return;
  const text = find("work-text");
  find("work-title").textContent = work.title;
  find("work-by").textContent = work.by;
  text.textContent = work.text;
  text.classList.toggle("columns", work.text.length > 700 || work.text.split("\n").length > 14);
  // The largest size at which everything fits, in the page's own unit.
  for (let size = 3; size >= 1.2; size -= 0.1) {
    text.style.fontSize = `calc(var(--unit) * ${size})`;
    if (text.scrollHeight <= text.clientHeight && text.scrollWidth <= text.clientWidth) break;
  }
}

document.fonts.addEventListener("loadingdone", () => { shown = ""; }); // Text sizes changed, so fit it again.

function finish() {
  ended = true;
  document.body.dataset.state = "ended";
  find("status-text").textContent = labels.ended;
}

async function watch() {
  while (!ended) {
    const asked = performance.now();
    try {
      const response = await fetch(`${location.pathname}/state`, { headers, signal: AbortSignal.timeout(5000) });
      if ([401, 404, 410].includes(response.status)) return finish();
      if (response.ok) {
        const state = await response.json();
        // "OpenMeet, stop" cancels the clip on the server. Ignore replies older than the clip itself.
        if (playing && asked > playing.since && state.clip !== playing.id) playing.stop();
        show(state);
        if (!camera) showWork(state.work);
      }
    } catch {
      // Keep the last known screen while the connection recovers.
    }
    await wait(400);
  }
}

async function play(blob, id) {
  const url = URL.createObjectURL(blob);
  try {
    audio.src = url;
    return await new Promise((resolve) => {
      playing = { id, since: performance.now(), stop: () => resolve(false) };
      const options = { once: true };
      audio.addEventListener("ended", () => resolve(true), options);
      audio.addEventListener("error", () => resolve(false), options);
      AbortSignal.timeout(50_000).addEventListener("abort", () => resolve(false), options);
      audio.play().catch(() => resolve(false));
    });
  } finally {
    playing = null;
    audio.pause();
    audio.removeAttribute("src");
    URL.revokeObjectURL(url);
  }
}

async function acknowledge(clipId, played) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const result = await fetch(`${location.pathname}/audio/${encodeURIComponent(clipId)}`, {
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

async function speak() {
  while (!ended) {
    try {
      const response = await fetch(`${location.pathname}/audio`, { headers, signal: AbortSignal.timeout(5000) });
      if ([401, 404, 410].includes(response.status)) return finish();
      if (response.status === 200) {
        const clipId = response.headers.get("OpenMeet-Clip-Id");
        const played = await play(await response.blob(), clipId);
        if (clipId) await acknowledge(clipId, played);
      }
    } catch {
      // Each clip is handed out once so a lost response cannot replay it.
    }
    await wait(500);
  }
}

if (location.hash) {
  void watch();
  if (camera) void speak();
}
