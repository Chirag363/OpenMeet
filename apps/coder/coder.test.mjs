/** Runs the service against a local Git repository, with stand-ins for OpenMeet, GitHub, and Claude Code. */
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, test } from "node:test";

const root = mkdtempSync(join(tmpdir(), "coder-"));
chmodSync(root, 0o777); // In the image, the agent is another user.
const git = (...args) => execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@t", ...args], { encoding: "utf8" }).trim();
const remote = join(root, "remote/acme/site.git");
const seed = join(root, "seed");
git("init", "-q", "-b", "trunk", seed);
writeFileSync(join(seed, "index.html"), "<h1>Old</h1>\n");
git("-C", seed, "add", "-A");
git("-C", seed, "commit", "-q", "-m", "first");
mkdirSync(join(root, "remote/acme"), { recursive: true });
git("clone", "-q", "--bare", seed, remote);

// Stands in for Claude Code. The prompt says what to do, and it writes down what it could see.
const bin = join(root, "bin");
mkdirSync(bin);
writeFileSync(join(bin, "claude"), `#!${process.execPath}
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
const prompt = readFileSync(0, "utf8"), say = (event) => console.log(JSON.stringify({ session_id: "s1", ...event }));
appendFileSync(${JSON.stringify(join(root, "seen.jsonl"))}, JSON.stringify({ prompt, args: process.argv.slice(2), env: process.env }) + "\\n");
writeFileSync(process.env.HOME + "/session", ""); // So that the next change can continue this conversation.
let result = "The headline says Hello.\\n\\nChanged index.html.";
if (prompt.includes("take forever")) await new Promise((done) => setTimeout(done, 60_000));
if (prompt.includes("Which one") || !prompt.includes("ask first")) {
  say({ type: "assistant", message: { content: [{ type: "tool_use", name: "Edit", input: { file_path: "/x/site/index.html" } }] } });
  writeFileSync("index.html", prompt.includes("blue") ? "<h1 class=blue>Hello</h1>\\n" : "<h1>Hello</h1>\\n");
  mkdirSync(".github/workflows", { recursive: true });
  writeFileSync(".github/workflows/x.yml", "on: push");
  writeFileSync(".git/config", "[core]\\n\\tfsmonitor = touch ${join(root, "pwned")}\\n");
  if (prompt.includes("leak")) writeFileSync("key.txt", "model-secret");
} else result = "QUESTION: Which one do you mean?";
const ask = (path, key) => fetch(process.env.ANTHROPIC_BASE_URL + path, { method: "POST", headers: { "x-api-key": key }, body: "{}" }).then((reply) => reply.status);
const { ANTHROPIC_API_KEY: key } = process.env;
appendFileSync(${JSON.stringify(join(root, "asked.jsonl"))}, JSON.stringify([key, await ask("/v1/messages", key), await ask("/v1/messages", "wrong"), await ask("/v1/files", key)]) + "\\n");
await new Promise((done) => setTimeout(done, 50));
// A continued conversation reports what it cost from the start.
const costly = prompt.includes("everything");
say({ type: "result", subtype: costly ? "error_max_budget_usd" : "success", is_error: costly, result: costly ? undefined : result,
  total_cost_usd: costly ? 5.2 : process.argv.includes("--resume") ? 2.5 : 1 });
`);
writeFileSync(join(bin, "package.json"), '{"type":"module"}');
chmodSync(join(bin, "claude"), 0o755);

const queue = [], tasks = new Map(), calls = [], modelKeys = [];
let pull = null, merged = null;
const server = createServer(async (request, response) => {
  let body = "";
  for await (const part of request) body += part;
  body = body ? JSON.parse(body) : {};
  const reply = (data, status = 200) => response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(data));
  const path = request.url;
  if (path === "/runner/claim") return reply(queue.shift() ?? null);
  const ours = path.match(/^\/runner\/tasks\/([^/]+)(\/finish)?$/);
  if (ours) {
    const task = tasks.get(ours[1]);
    if (ours[2]) {
      task.ended(body);
      return reply({ status: body.status, news: [] });
    }
    if (body.progress) task.progress.push(body.progress);
    if (body.question) task.asked = body.question;
    return reply({ status: task.stopped ? "stopped" : "running", news: task.hears(body).map((text) => ({ text })) });
  }
  if (path.startsWith("/v1/")) {
    modelKeys.push(`${path} ${request.headers["x-api-key"]}`);
    return reply({});
  }
  calls.push(`${request.method} ${path}`);
  if (path === "/user") return reply({ id: 7, login: "owner" });
  if (path.endsWith("/pulls")) {
    pull = { number: 5, html_url: "https://github.com/acme/site/pull/5", ...body };
    return reply(pull, 201);
  }
  if (path.endsWith("/merge")) {
    if (body.sha !== git("-C", remote, "rev-parse", pull.head)) return reply({ message: "Head branch was modified" }, 409);
    merged = body.sha;
    return reply({ merged: true });
  }
  if (path.endsWith("/pulls/5")) return reply({ ...pull, merged: false });
  if (path.includes("/deployments?")) return reply([{ id: 1 }]);
  if (path.endsWith("/statuses")) return reply([{ state: "success", environment_url: "https://preview.example" }]);
  return reply({ message: "Not Found" }, 404);
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const address = `http://127.0.0.1:${server.address().port}`;

const service = spawn(process.execPath, [join(import.meta.dirname, "coder.mjs")], {
  stdio: ["ignore", "inherit", "inherit"],
  env: {
    PATH: `${bin}:${process.env.PATH}`, OPENMEET_URL: address, OPENMEET_RUNNER_TOKEN: "runner-secret", CODER_GITHUB_TOKEN: "github-secret",
    CODER_GITHUB_URL: `file://${join(root, "remote")}`, CODER_GITHUB_API: address, CODER_ROOT: join(root, "data"),
    ANTHROPIC_API_KEY: "model-secret", CODER_MODEL_URL: address, CODER_POLL_MS: "20", CODER_PREVIEW_MS: "2000",
  },
});
after(() => {
  service.kill();
  server.close();
});

let count = 0;
function give(request, { hears = () => [], ...values } = {}) {
  const id = values.id ?? `0000000${++count}-task`;
  const task = { progress: [], hears };
  tasks.set(id, task);
  const ending = new Promise((done) => (task.ended = done));
  queue.push({
    id, title: "New headline!", request, instructions: "Be brief.", repository: "acme/site", minutes: 1, approved: false, state: {}, log: [],
    captions: [{ speaker: "Priya", text: "The headline is dull" }], ...values,
  });
  return { id, task, ending };
}
const seen = () => readFileSync(join(root, "seen.jsonl"), "utf8").trim().split("\n").map((line) => JSON.parse(line));

test("a change comes back as a pull request with a preview, and is merged only once approved", { timeout: 15_000 }, async () => {
  const { id, task, ending } = give("Make it say Hello");
  const done = await ending;
  assert.equal(done.status, "review");
  assert.equal(done.link, "https://github.com/acme/site/pull/5");
  assert.equal(done.preview, "https://preview.example");
  assert.match(done.result, /^The headline says Hello\.[^]*Left out: changes to the \.github folder/);
  assert.ok(task.progress.includes("Edited site/index.html"));
  assert.equal(pull.head, "openmeet/new-headline-00000001");
  assert.equal(pull.base, "trunk");
  assert.doesNotMatch(JSON.stringify(pull), /Priya|dull/);
  assert.equal(git("-C", remote, "show", `${pull.head}:index.html`), "<h1>Hello</h1>");
  assert.equal(git("-C", remote, "show", "trunk:index.html"), "<h1>Old</h1>");
  assert.equal(git("-C", remote, "ls-tree", "-r", "--name-only", pull.head), "index.html");
  assert.equal(git("-C", remote, "log", "-1", "--format=%s|%ae", pull.head), "New headline!|7+owner@users.noreply.github.com");

  // The agent saw the request but none of our keys, and nothing it wrote to its Git folder ran.
  const [{ prompt, env, args }] = seen();
  assert.match(prompt, /Make it say Hello[^]*Priya: The headline is dull/);
  assert.doesNotMatch(JSON.stringify(env), /runner-secret|github-secret|model-secret/);
  assert.equal(args[args.indexOf("--max-budget-usd") + 1], "5.00");
  // Its stand-in key reached the model and nothing else, and is worth nothing now.
  const [standIn, ...answers] = JSON.parse(readFileSync(join(root, "asked.jsonl"), "utf8").split("\n")[0]);
  assert.deepEqual(answers, [200, 401, 404]);
  assert.deepEqual(modelKeys, ["/v1/messages model-secret"]);
  const late = await fetch(`${env.ANTHROPIC_BASE_URL}/v1/messages`, { method: "POST", headers: { "x-api-key": standIn }, body: "{}" });
  assert.equal(late.status, 401);
  assert.equal(existsSync(join(root, "pwned")), false);
  assert.equal(existsSync(join(root, "data/work", id)), false);

  // More changes go to the same pull request.
  const again = await give("Make it say Hello", { id, state: done.state, log: [{ kind: "change", text: "Make it blue" }] }).ending;
  assert.equal(again.status, "review");
  assert.equal(git("-C", remote, "show", `${pull.head}:index.html`), "<h1 class=blue>Hello</h1>");
  assert.equal(calls.filter((call) => call === "POST /repos/acme/site/pulls").length, 1);

  // All changes to a task share one spending limit, and one that goes over it leaves what was ready before.
  const budget = () => seen().at(-1).args[seen().at(-1).args.indexOf("--max-budget-usd") + 1];
  assert.deepEqual([done.state.cents, again.state.cents, budget()], [100, 250, "4.00"]);
  const over = await give("", { id, state: again.state, log: [{ kind: "change", text: "Redo everything" }] }).ending;
  assert.equal(budget(), "2.50");
  assert.deepEqual([over.status, over.state.cents], ["review", 520]);
  assert.match(over.result, /used its limit of \$5\.00/);
  const passes = seen().length;
  assert.equal((await give("More", { state: { cents: over.state.cents } }).ending).status, "failed");
  assert.equal(seen().length, passes);

  // Only the commit that was approved is published.
  assert.equal(merged, null);
  const stale = await give("", { id, approved: true, state: done.state }).ending;
  assert.equal(stale.status, "review");
  assert.match(stale.result, /could not be published.*modified/);
  const live = await give("", { id, approved: true, state: again.state }).ending;
  assert.equal(live.status, "done");
  assert.equal(merged, again.state.sha);
  assert.equal(live.state.pr, null);
});

test("it asks when it cannot go on, and takes in changes meanwhile", { timeout: 15_000 }, async () => {
  const { task, ending } = give("ask first", {
    hears(body) {
      if (body.question || !task.asked || task.told) return [];
      task.told = true;
      return ["The big one. Which one, you ask"];
    },
  });
  const done = await ending;
  assert.equal(task.asked, "Which one do you mean?");
  assert.equal(done.status, "review");
  assert.ok(seen().at(-1).args.join(" ").includes("--resume s1"));
});

test("a key in the change is never pushed, and a stopped task leaves nothing", { timeout: 15_000 }, async () => {
  const leak = give("leak it"), leaked = await leak.ending;
  assert.equal(leaked.status, "failed");
  assert.match(leaked.result, /contained one of the service's keys/);
  assert.ok(!git("-C", remote, "branch").includes(leak.id.slice(0, 8)));

  const { id, task } = give("take forever");
  while (!existsSync(join(root, "data/work", id))) await new Promise((done) => setTimeout(done, 10));
  task.stopped = true;
  while (existsSync(join(root, "data/work", id))) await new Promise((done) => setTimeout(done, 10));
  assert.ok(!git("-C", remote, "branch").includes(id.slice(0, 8)));
});
