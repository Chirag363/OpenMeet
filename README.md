# OpenMeet

OpenMeet is an open-source meeting assistant for Google Meet and Zoom. Invite it to a call, ask it a question by name, and hear its answer in the meeting. Afterward, review the transcript, decisions, and action items in your own dashboard.

[Quick start](#quick-start) · [CLI](#use-the-cli) · [Documentation](#documentation) · [Contributing](#contributing)

## What you can do

- **Manage a live meeting.** Join and leave from the dashboard or CLI. Check admission, transcription, and playback status.
- **Ask questions aloud.** OpenMeet answers from recent conversation. Attach an approved knowledge base to include document excerpts and show citations in the dashboard.
- **Keep a meeting archive.** Download the full transcript and review a generated summary with decisions and action items.
- **Bring your own credentials.** Use your Recall.ai workspace and OpenAI project. Save provider keys through the dashboard or configure them through the environment.

## How it runs

You host the Next.js dashboard, FastAPI backend, Python worker, and PostgreSQL. Recall.ai runs the meeting participant and transcribes the call. OpenAI handles answer generation, speech, summaries, and embeddings. Docker Compose starts the app and its database together.

The current deployment supports one operator workspace, one API process, and one active meeting at a time. The default transcription configuration is English. Host admission and capture permissions still apply. Use the [live verification checklist](docs/transport-test.md) to check Google Meet and Zoom with your own accounts, especially if you need the bot to join Zoom meetings hosted by someone outside your account.

## Quick start

**Before you start:** Docker with Compose, Python 3 to generate secrets, a Recall workspace with an API key and webhook signing secret, an OpenAI API key, and a public HTTPS origin for Recall callbacks.

1. **Get the code and prepare `.env`.** For a fresh checkout:

   ```sh
   git clone https://github.com/Chirag363/OpenMeet.git
   cd OpenMeet
   umask 077
   cp .env.example .env
   ```

   Generate the following values and paste them into the matching fields in `.env`. Set `OPENMEET_PUBLIC_URL` to your callback origin, such as `https://meet-callbacks.example.com`, with no path.

   ```sh
   python3 - <<'PY'
   import base64
   import secrets

   print(f"OPENMEET_ADMIN_TOKEN={secrets.token_urlsafe(32)}")
   print(f"OPENMEET_DB_PASSWORD={secrets.token_urlsafe(32)}")
   key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
   print(f"OPENMEET_ENCRYPTION_KEY={key}")
   PY
   ```

2. **Start OpenMeet.** The [Compose stack](compose.yaml) includes PostgreSQL with pgvector, so a separate database is unnecessary for this setup.

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

3. **Connect Recall.** Forward the [callback and playback routes](docs/operations.md#public-callbacks) from your public HTTPS origin to the API and register `/transport/recall/lifecycle` in Recall. Keep the operator API and database private.
4. **Configure providers.** Open [the dashboard](http://localhost:3000) and sign in with `OPENMEET_ADMIN_TOKEN`. In **Settings**, save your Recall region, API key, webhook signing secret, and OpenAI key. **Check connections** checks provider and model access. For a headless install, use the [environment variables](docs/operations.md#configuration) instead.
5. **Try a call you control.** Join through the dashboard and admit the bot. When OpenMeet shows **Listening** and **Audio connected**, make a sample decision and ask, “OpenMeet, what did we decide?” Confirm another participant can hear the answer. Leave the call and check the summary and transcript download.

## Use a knowledge base

In **Knowledge bases**, upload a PDF with selectable text, a Markdown file, or UTF-8 text. Wait for at least one document to be ready, then select **Allow spoken answers** to make the base available when joining. Only attach a base if everyone in the call can hear answers from it. **Meeting conversation only** uses the transcript without searching your documents. [Upload limits and data handling](docs/operations.md#data-and-operational-limits)

## Use the CLI

From the repository root, with the API running:

```sh
./bin/openmeet join
./bin/openmeet status
./bin/openmeet leave
```

The CLI uses the same API as the dashboard. The [CLI guide](docs/cli.md) covers credentials, stdin, JSON output, and recovering an uncertain join.

## Documentation

- [Deployment and operations](docs/operations.md) covers configuration, callbacks, data handling, backups, upgrades, and troubleshooting.
- [CLI guide](docs/cli.md) covers authentication, automation, and recovering an uncertain join.
- [Live transport verification](docs/transport-test.md) covers Meet, Zoom, audible playback, and download and archive checks.
- [Architecture and release plan](docs/implementation-plan.md) maps the codebase, runtime boundaries, and release checks.
- [Feature code review](docs/code-review.md) records the original findings and implementation progress.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for native development, backend tests with PostgreSQL, frontend checks, and how to prepare a change for review. For provider or setup bugs, include the OpenMeet revision, meeting platform, and redacted status or logs.

## License

[MIT](LICENSE)
