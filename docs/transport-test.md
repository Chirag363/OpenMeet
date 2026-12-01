# Meeting transport test

This guide exercises bot admission, live English transcripts, question detection, audio playback, and leaving. OpenMeet hosts the API and the playback page. Recall.ai runs the meeting participant. The transport uses Recall's zero-data-retention configuration. The [Compose stack](../README.md) persists transcripts and session state in PostgreSQL. Leave the database URL empty for a temporary in-memory test. An in-memory server restart clears its session records. To end a bot that remains in a call, use the Recall dashboard. Automatic leave timeouts also apply.

## Run locally

1. Set up a public HTTPS origin that forwards to local port 8000. The webhook and playback routes under `/transport` must be reachable from Recall.
2. With Python 3.12 or higher and uv installed, copy `.env.example` to `.env` at the repository root. Set `OPENMEET_PUBLIC_URL` to the HTTPS origin and set a randomly generated operator token of at least 32 characters. Add a Recall API key, workspace webhook verification secret, and their matching Recall region. Use a dedicated test workspace. If the lifecycle endpoint uses a separate legacy signing secret, set `RECALL_LEGACY_LIFECYCLE_SECRET` as well.
3. Run the backend.

   ```sh
   cd backend
   uv sync
   uv run --env-file ../.env uvicorn app.main:app --no-access-log
   ```

4. In the Recall dashboard, subscribe the HTTPS endpoint `/transport/recall/lifecycle` to bot status events. The adapter registers the transcript callback when it creates a bot.

## Run a controlled call

Use the OpenMeet dashboard for a complete voice answer, or use the operator token to authorize requests under `/transport/sessions` in the API explorer at `http://127.0.0.1:8000/docs` to test the transport with your own audio. Generate a fresh session UUID for each manual call (for example, run `uuidgen`).

1. Send `PUT /transport/sessions/{session_id}` with a JSON body containing `meeting_url` and optional `bot_name`. Keep that session ID for retries. Start with a meeting you control and admit the named assistant when prompted.
2. Read `GET /transport/sessions/{session_id}`. Wait for `status: listening` and `agent_ready: true`. Say “OpenMeet, what did we decide?” and verify the transcript and `latest_question` appear. If testing with a custom name, address that name.
3. Play a short MP3 you own from the host. In the shell, set `OPENMEET_ADMIN_TOKEN` and `OPENMEET_SESSION_ID` to the values for this test.

   ```sh
   curl --fail-with-body -X POST \
     -H "Authorization: Bearer ${OPENMEET_ADMIN_TOKEN}" \
     -H "Content-Type: audio/mpeg" --data-binary @response.mp3 \
     "http://127.0.0.1:8000/transport/sessions/${OPENMEET_SESSION_ID}/audio"
   ```

   Confirm someone in the meeting hears the audio. The session reports `played` when the playback page finishes. If the response is interrupted or lost, upload a new clip after the previous one expires or fails.
4. Send `POST /transport/sessions/{session_id}/stop` and confirm that the bot leaves and the final status is `ended`. Repeat for the other platform. Use a separate fresh meeting to test what happens if the host denies admission.

Zoom settings can control guest admission and permission to capture transcripts. Support for externally hosted Zoom meetings needs its own test with the configured Zoom authorization. For an unconfirmed join, choose **Check bot status** in OpenMeet to look up the original session in Recall. Check the provider dashboard if the status remains unknown.

## Local automated checks

```sh
cd backend
uv run pytest -q
```
