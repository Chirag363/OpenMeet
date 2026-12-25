# Deployment and operations

Start with the [Compose quick start](../README.md#quick-start). Compose runs `db`, `api`, `worker`, and `dashboard`. The API and dashboard bind to host loopback on ports 8000 and 3000. PostgreSQL has no published host port. Run one API process per installation because live sessions, agent polling, and audio handoff use process memory even when PostgreSQL is enabled.

## Public callbacks

`./bin/openmeet setup` sets `OPENMEET_PUBLIC_URL` and can start a tunnel or Caddy for it. You can also use your own proxy.

On a public hostname, OpenMeet itself answers only the routes below and `/health`. Everything else returns `404`, even if your proxy or tunnel forwards the whole port. Private addresses get everything: `localhost`, private IP addresses, names without a dot, and names ending in `.local`, `.internal`, or `.ts.net`. List any other hostname you want to use for the console, API, or agents in `OPENMEET_CONSOLE_HOSTS`. A proxy must pass on the original `Host` header. Forward the original path, method, request body, signing headers, and playback authorization header. Avoid redirects and additional gateway authentication on these routes.

| Public path | Method | Purpose |
| --- | --- | --- |
| `/transport/recall/lifecycle` | `POST` | Bot lifecycle events. Registering this URL in the Recall dashboard gives instant status updates. Without it, OpenMeet checks the bot status with Recall every few seconds. |
| `/transport/recall/transcript` | `POST` | Live transcript data. OpenMeet registers this URL for each bot it creates. |
| `/transport/agent.js`, `/transport/agent.css`, `/transport/*.woff2` | `GET` | Script, styles, and fonts for the pages shown in the call. |
| `/transport/agent/{session_id}/state`, `/transport/stage/{session_id}`, `/transport/stage/{session_id}/state` | `GET` | What the bot's tile and shared screen show. The shared screen has its own token, which cannot fetch audio. |
| `/transport/agent/{session_id}` | `GET` | Load the playback page. |
| `/transport/agent/{session_id}/audio` | `GET` | Fetch the next clip using the meeting agent token. |
| `/transport/agent/{session_id}/audio/{clip_id}` | `POST` | Report playback completion using the meeting agent token. |

Use the Recall workspace verification secret for real-time transcript callbacks and for lifecycle callbacks carrying `webhook-*` headers. If your lifecycle endpoint uses `svix-*` headers and a separate signing secret, set `RECALL_LEGACY_LIFECYCLE_SECRET` on the server. Keep the workspace secret configured in either case. [Recall lifecycle setup](https://docs.recall.ai/docs/status-change-webhooks-setup-verification), [Recall signature verification](https://docs.recall.ai/docs/authenticating-requests-from-recallai)

For a console on another machine, use SSH port forwarding or a private network, or list its hostname in `OPENMEET_CONSOLE_HOSTS` and serve it over HTTPS. [VPS guide](vps.md)

## Configuration

Copy [`.env.example`](../.env.example) to `.env` for Compose. Use the same database, credential file, and encryption key in the API and worker when running them separately.

| Variable | Where and what it does |
| --- | --- |
| `OPENMEET_ADMIN_TOKEN` | API operator token. Use a generated value with at least 32 ASCII characters and no whitespace. Also accepted by the CLI as an environment variable. |
| `OPENMEET_PUBLIC_URL` | API public HTTPS origin for Recall callbacks and playback pages. Supply an origin without a path, query, or fragment. |
| `OPENMEET_CONSOLE_HOSTS` | Extra hostnames, separated by commas, where the console, API, and agents may be reached. Blank allows only private addresses. |
| `OPENMEET_TOOL_HOSTS` | Private hosts, separated by commas, that your own MCP servers may use, also over plain HTTP. Blank allows only public HTTPS addresses. |
| `COMPOSE_PROFILES` | `tunnel` starts a temporary Cloudflare address, `domain` starts Caddy for your own domain. Blank starts neither. |
| `OPENMEET_ENCRYPTION_KEY` | API and worker. Required in Compose and for dashboard credential storage. Use the base64 key generated in the quick start. Preserve it to decrypt saved credentials after a restart or restore. |
| `OPENMEET_DB_PASSWORD` | Compose database password. Required for the bundled database and separate from the operator token. |
| `OPENMEET_DATABASE_URL` | Database DSN outside Compose. The bundled stack sets its own DSN. A blank DSN runs the API in memory, without background jobs. |
| `OPENMEET_RUN_WORKER` | Set `1` to run summaries and indexing inside the API. The image sets it. Set `0` there if you run `python -m openmeet_api.worker` separately. |
| `OPENMEET_WEB_DIR` | Folder with the built console. Defaults to `apps/web/out`. The image sets its own. |
| `OPENMEET_ENABLE_KNOWLEDGE` | API and worker. Defaults to `1`. Set `0` to skip knowledge features and their migrations. Existing knowledge data stays in PostgreSQL. |
| `OPENMEET_CREDENTIALS_FILE` | API and worker. Defaults to `../../.openmeet/provider-keys.bin` relative to `apps/api/` (repo root `.openmeet/provider-keys.bin`). Compose sets `/var/lib/openmeet/provider-keys.bin` on the shared `credentials` volume. |
| `RECALL_REGION` | Defaults to `us-west-2`. Use your workspace region. The adapter accepts `us-east-1`, `us-west-2`, `eu-central-1`, and `ap-northeast-1`. |
| `RECALL_API_KEY`, `RECALL_WEBHOOK_SECRET` | Set both for environment-based setup, or leave both blank and save them in the dashboard. Use the workspace verification secret in `whsec_…` format. |
| `RECALL_LEGACY_LIFECYCLE_SECRET` | Optional separate `whsec_…` signing secret for lifecycle callbacks using legacy Svix headers. |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `META_API_KEY`, `OPENCODE_API_KEY` | API and worker. One is enough to answer questions. OpenAI and Gemini also provide voice and knowledge search. May be set in the environment or saved in the dashboard, where you can choose a provider for each job or add any OpenAI-compatible endpoint. |
| `OPENMEET_CHAT_MODEL`, `OPENMEET_SPEECH_MODEL` | Model overrides used when OpenAI is the provider. For other providers, set the answer model in the dashboard. Vectors from different embedding models are kept apart, so upload documents again after changing the knowledge search provider. |
| `OPENMEET_BACKEND_URL` | Where `npm run dev` sends API requests. Defaults to `http://127.0.0.1:8000`. |
| `OPENMEET_API_URL` | Optional CLI API origin. Defaults to `http://127.0.0.1:8000`. An explicit `--api-url` overrides it. |

Saved dashboard credentials take precedence over provider environment variables, field by field. Both processes read the same encrypted file. To rotate provider keys through the dashboard, end the active meeting first, then save the key you want to change and check connections. Blank fields keep their saved value. Changing the encryption key alone makes the existing file unreadable. Retain the original key with its backup, or set up the provider credentials again with a new file.

For a separate PostgreSQL deployment, configure the API and worker with a DSN and grant the role permission to create tables and use the `vector` extension when knowledge is enabled. Have your database administrator install the extension if the runtime role cannot. The API and worker apply the tracked migrations at startup and serialize migration execution with a PostgreSQL lock.

## Signing in

The console trades the operator token for a sign-in that lasts 30 days, kept in a cookie that scripts cannot read. **Settings** lists every signed-in device and can end each one at once. Changing `OPENMEET_ADMIN_TOKEN` ends them all. Other apps can do the same with `POST /transport/login`, sending `{"token": "...", "device": "My phone"}`, and use the returned token as a bearer token.

## Data and operational limits

- **Meetings.** Join links are submitted to Recall. OpenMeet keeps a digest of the link, meeting state, transcript text, answers and citations, and summaries in PostgreSQL. Audio clips awaiting playback are kept in API memory. Recall handles meeting audio and transcription. Verify retention and deletion separately in your Recall workspace and with the model provider, including after deleting an OpenMeet archive.
- **Model inputs.** The chosen AI provider receives recent transcript context and selected source excerpts for answers, transcript sections for summaries, and text chunks or a question for embeddings. The speech model receives the answer text. With **Meeting conversation only**, live answering skips knowledge retrieval. Uploads still go through indexing even when a base is private for meetings. Gemini voice requests are sent with storage turned off. Google may use free-tier Gemini content to improve its products.
- **Knowledge.** An upload can be a PDF with selectable text, Markdown, or UTF-8 text up to 5 MiB. PDFs must be unlocked and have at most 100 pages. Extraction has a 20-second deadline, a 512 MiB address-space limit, and a 20-second CPU budget. All documents are limited to 300,000 extracted text characters and 400 chunks. Successful indexing discards the upload binary. Deleting a document removes its chunks from future retrieval. Past answers and their citations remain with their meeting.
- **Spoken access.** New and previously existing bases start private for meetings. Approve a base in **Knowledge bases** to allow answers from its indexed content. Only attach material that the whole call is allowed to hear. End the meeting before changing spoken access for its attached base.
- **Live answers.** A recent pending question can resume after an API restart when the session returns to listening. The pending window is 90 seconds. Questions asked while the bot is busy are recorded as skipped. The dashboard shows the latest skipped question. Clip handoff is one-time. A playback acknowledgment confirms the audio element ended, and someone in the call should confirm the reply was audible.
- **Connectors.** Composio and Treg are optional, and looking things up is read-only. When a question needs them, the search terms go to that service and the results go to your AI provider. They stay off in meetings until you turn them on. Answers from your own accounts (Composio) then wait for your approval in the console before they are spoken, unless you choose to skip that. Web search results are spoken directly.
- **Actions.** OpenMeet can draft Linear, Jira, and GitHub issues, Slack messages, and calls to your own MCP tools. Each draft waits under **Approvals** until a signed-in operator runs it, and what runs is exactly what the page shows. Nobody can approve by speaking. If a request was sent but its outcome is unknown, for example after a timeout, OpenMeet marks it **Check if it went through** and does not retry by itself. Deleting a meeting deletes its drafts and their record.
- **Work given to agents.** If an outside agent in the call takes on work, OpenMeet passes requests to it instead of drafting them. The agent uses its own tools, so its own approval rules apply. Turn this off for each agent on the **Agents** page.
- **Notes OpenMeet finds by itself.** Off by default, under **Connectors**. When on, your AI provider gets the latest captions up to 30 times per meeting, at least 40 seconds apart, to see whether the topic changed. A new topic is looked up once, at most 10 per meeting, in your connected apps, your read-only MCP tools, and the attached knowledge base, never with paid web search. This happens even if **Use in meetings** is off, because only you see the result. **Also offer it aloud** adds up to three spoken offers per meeting that do not say what was found. "OpenMeet, not now" drops the offer. A spoken "yes" does nothing, because a voice does not prove who is speaking.
- **Trying it on a past meeting.** **What would it have offered?** on an ended meeting sends its transcript to your AI provider in parts and searches your apps as they are today. Nothing is saved.
- **Stepping out.** The agent you choose gets your brief and answers questions that start or end with your name. An outside agent is told the limits but OpenMeet cannot enforce what it writes, so leave **Ask me before each answer** on unless you trust it.
- **Private chat.** Messages between you and agents are kept with the meeting and deleted with it. People in the call never see them.
- **Your own MCP servers.** Every tool starts turned off. What a server says about its tools is shown only as a hint. A tool whose description or inputs changed is turned off again when you refresh. Addresses and tokens are encrypted with `OPENMEET_ENCRYPTION_KEY`. Private and local addresses are refused unless listed in `OPENMEET_TOOL_HOSTS`, and the address is checked each time a connection is made.
- **Archives and worker.** The dashboard lists up to 200 recent meetings and shows a recent transcript window of up to 300 turns. Download retrieves the complete persisted transcript. The worker processes one summary and one index job concurrently and logs wait and processing time by type. A long transcript is summarized in parts, which are then combined. That covers about ten hours of talking. Each request to the model may take up to three minutes, so slower and local models work too. If a transcript is even longer, use its full download. Late transcript events can queue a replacement and the dashboard labels the older summary **Previous version**.

The default transcription configuration is English. Use the [platform verification checklist](transport-test.md) before relying on other account, admission, or capture scenarios.

## Tasks

Longer work asked for in a call goes on in the background, under **Tasks**.

- **Agents.** Work apps, Research, and Website are ready to edit. When none fits, OpenMeet makes a temporary agent for that one task, with at most the tools you allow under **Temporary agents**. None of them can make another agent.
- **Limits.** Three tasks run at a time, and the rest wait. Each has a time limit and can have a token limit. After an API restart a task goes on from its last step, up to three times. People in a call can start at most five coding tasks per meeting. You can start more in the console.
- **What is sent.** An agent gets the request and the last few captions, not the transcript. Its own tools and model decide the rest.
- **Approvals.** Tickets and messages are drafts under **Approvals**, as always. A website change stays a pull request until you choose **Publish it**. A result that draws on your own accounts is said aloud only once you release it.
- **After the call.** Tasks go on, and the results are under **Tasks**. Deleting a meeting deletes its tasks.

### Coding service

Optional. It lets Claude Code or Codex change one GitHub repository and opens a pull request. It runs in a container of its own.

1. On GitHub, create a [fine-grained token](https://github.com/settings/personal-access-tokens/new) for that one repository, with **Contents** and **Pull requests** set to **Read and write**. For previews of a private repository, also set **Deployments** to **Read-only**.
2. Add this to `.env`:

   ```sh
   COMPOSE_PROFILES=tunnel,coder   # keep what is there, and add coder
   CODER_GITHUB_TOKEN=github_pat_...
   CODER_ANTHROPIC_API_KEY=sk-ant-...
   ```

   Use `CODER_CLAUDE_TOKEN` instead for a Claude subscription (from `claude setup-token`), or `CODER_AGENT=codex` with `CODER_OPENAI_API_KEY`.
3. If `OPENMEET_RUNNER_TOKEN` is empty, run `./bin/openmeet setup`. It fills in only what is missing.
4. Run `docker compose up -d --build`.
5. In the console, open **Tasks**, choose **Website**, and enter the repository, such as `your-name/your-site`.

People in the call decide what the coding agent is asked, and it runs commands, so it is trusted with little. It gets a copy of the files and never sees the GitHub token or your AI key: its requests to the model go through the service, with a stand-in key that stops working when it is done. It can reach the internet, for packages and documentation, but nothing on a private network, so not your database, the console, or other machines near this one. The service needs `NET_ADMIN` inside its own container to set that up, and does not start if it cannot. Because the agent can reach the internet, do not give it a repository with secrets in it. Changes to `.github` are left out.

**Costs.** People in a call can start a coding task without your approval. Only publishing needs it. These limits apply to one task with all its later changes:

- **Claude:** `CODER_MAX_DOLLARS`, 5 by default. Claude Code estimates the cost itself, so your bill can differ a little.
- **Codex:** `CODER_MAX_TOKENS`, 3,000,000 by default. Codex does not say what it costs.

With five tasks per meeting, one call normally uses at most about 25 dollars with Claude. These limits depend on the coding agent behaving, and a request that is already running still finishes. The only hard limit is a spending limit on the key itself, so set one at Anthropic or OpenAI.

A preview shows if your host reports one to GitHub, as Vercel and Netlify do. **Publish it** merges exactly the commit you saw. If the branch changed since, it asks you to look again. Protect your main branch on GitHub if others may push to the repository too.

## Decisions and commitments

After a meeting, OpenMeet writes down decisions, commitments, open questions, and risks. They are on the meeting's page and, across all meetings, under **Decisions**.

- **Who said it.** The AI model only points at a caption. The name, time, and quote come from the saved transcript. A model can still miss or misread something, so **Details** on each item has **Correct it** and **This is wrong, remove it**. Both also apply to the notes you copy, and last if the meeting is summarized again. Who said it, when, and the quote cannot be changed.
- **Compared with earlier meetings.** A second request to your AI provider sends the new items with up to 80 earlier ones that still stand, not the transcripts. It finds decisions that changed and commitments someone reported as finished.
- **Following a commitment.** It is linked to a ticket or task from the same meeting when one clearly fits. Otherwise choose **Make a ticket**, **Find the work**, or paste a link under **Details**. **Find the work** searches your connected apps and only accepts an address it found there.
- **Proof.** OpenMeet looks at linked GitHub, Linear, and Jira tickets about once an hour, for 90 days. A merged pull request or a completed ticket finishes the commitment. One that was cancelled does not. Linear, Jira, and private repositories need their app under **Connectors**. A public GitHub repository does not. If you open an item again, the checks stop until you choose **Check now** on it or link something else.
- **In calls.** Anyone can ask "OpenMeet, what did we decide about pricing?". You release the answer first, because people in this call may not have been in the earlier one. **Talk about past meetings without asking me** turns that off.
- **Agents.** `get_decisions` and `get_commitments` only cover meetings the agent was in until the end.
- **Older meetings.** Open one and choose **Keep track of these**. This summarizes it again.
- **Deleting.** Deleting a meeting deletes what came out of it. A decision it had replaced stands again.

## Agent gateway

Outside agents connect to `/mcp` and `/gateway/events` with their own tokens from the console's **Agents** page. [Connect an agent](../integrations/README.md)

- **Tokens.** OpenMeet stores only a digest. Replacing a token or removing the agent takes effect at once. An agent token cannot reach the operator API, and the operator token does not work on `/mcp`.
- **Exposure.** Compose publishes the API on `127.0.0.1` only, which is enough for agents on the same machine. For an agent elsewhere, prefer a VPN. To use a public hostname, list it in `OPENMEET_CONSOLE_HOSTS`, use HTTPS, and turn off response buffering for `/gateway/events`. That hostname then also serves the console and operator API, so let your proxy forward only these two paths and the callbacks if you do not want that.
- **One workspace.** A deployment is one workspace. Agents registered here can read captions of the meetings they are in, and nothing in other deployments.
- **Database.** Agents need PostgreSQL.

## Back up and upgrade

Back up PostgreSQL and the encrypted credential file if you saved keys in the dashboard. Store the installation encryption key separately from the backup. Prefer a backup taken with no active meeting. Treat the dump as sensitive because it contains transcripts and document text.

From the Compose host, choose a private backup directory outside the repository, assign its path to `OPENMEET_BACKUP_DIR`, and run:

```sh
umask 077
mkdir -p "$OPENMEET_BACKUP_DIR"
docker compose exec -T db pg_dump -Fc -U openmeet openmeet > "$OPENMEET_BACKUP_DIR/openmeet.dump"
```

If you saved keys via the dashboard, copy the encrypted file as well:

```sh
docker compose exec -T api cat /var/lib/openmeet/provider-keys.bin > "$OPENMEET_BACKUP_DIR/provider-keys.bin"
```

Restore into a fresh Compose project on a separate host or a staging installation. Use the original encryption key if restoring the provider file. Start only `db` and wait for it to be healthy. Restore `openmeet.dump` into its empty `openmeet` database, then restore the encrypted file into the fresh credentials volume before starting the API. For example, on the restore host with the corresponding `.env`:

```sh
docker compose -p openmeet-restore up -d --wait db
docker compose -p openmeet-restore exec -T db pg_restore --exit-on-error --no-owner \
  -U openmeet -d openmeet < "$OPENMEET_BACKUP_DIR/openmeet.dump"
```

If restoring saved provider settings, first build the API image, then write the encrypted file with permissions for the API user:

```sh
docker compose -p openmeet-restore build api
docker compose -p openmeet-restore run --rm --no-deps -T --user 0 api sh -c \
  'umask 077; cat > /var/lib/openmeet/provider-keys.bin && chown 10001 /var/lib/openmeet/provider-keys.bin' \
  < "$OPENMEET_BACKUP_DIR/provider-keys.bin"
```

On the restore host, start the restored stack and verify archive access, credential status, and controlled transport with its own callback origin. Keep the source installation intact until the restore is verified. [Docker Compose one-off commands](https://docs.docker.com/reference/cli/docker/compose/run/)

For an upgrade, end active meetings, take a backup, and rebuild with `docker compose up -d --build --remove-orphans` from the target revision. The last option matters when upgrading from a version with separate `worker` and `dashboard` containers, which would otherwise keep running. Check `docker compose ps` and `docker compose logs api` for migration failures. Use a matching backup and compatible revision to roll back a schema change. Keep the named volumes when stopping the stack.

## Troubleshooting

| Symptom | Where to look |
| --- | --- |
| The temporary address stopped working | It changes when the tunnel restarts. Run `./bin/openmeet setup` again. |
| A page says "Not available at this address" | You are using a public hostname. Use `localhost`, or see [Public callbacks](#public-callbacks). |
| The database rejects the password after a fresh `.env` | The database keeps the password it was created with. Restore the old `OPENMEET_DB_PASSWORD`. |
| Compose cannot start or `/health` fails | Check required variables and run `docker compose ps` and `docker compose logs db api`. `/health` includes a PostgreSQL connection check when configured. |
| The dashboard shows provider or model unavailable | Check region and API keys, and verify the configured model is available to the OpenAI project. The connection check reads provider access and model metadata. It does not exercise callbacks, voice playback, or worker progress. |
| Bot is waiting for admission or capture | Open the meeting as host, admit the bot, and check capture permissions. Compare the status with the matching bot in Recall. |
| Callback returns `401` or OpenMeet never reaches listening | Check the exact public path and HTTPS ingress, the Recall lifecycle subscription, the workspace signing secret, any legacy lifecycle secret, and the server clock. Inspect provider delivery logs. |
| Join is unconfirmed, or leave is stuck | Use **Check bot status** or `status --recover`. OpenMeet also checks unresolved joins and pending leaves in the background. After two minutes, an unconfirmed join without a bot ID may expose **Release meeting slot**. Check the Recall workspace first. Release requires a new lookup with no matching bot. If a remote bot appears later, remove it through Recall before starting another call. |
| Transcript appears, but answer or playback fails | Address the bot by name. Confirm an AI provider with voice is configured and check `docker compose logs api`. A text answer alone does not verify audio. Check the agent URL routes and ask another participant whether the reply was audible. |
| Summary or indexing stays queued | Check `docker compose logs api`. The API health endpoint does not track worker progress. The dashboard exposes job errors and retry controls when available. |

The private [FastAPI explorer](http://127.0.0.1:8000/docs) describes the operator routes. Authenticate operator requests with `Authorization: Bearer <operator token>`. Use the [CLI](cli.md) for common meeting operations and the [transport checklist](transport-test.md) for live checks.
