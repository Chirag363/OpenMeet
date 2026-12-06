# Live transport verification

Use a test workspace and meetings you control. A passing mocked test or provider connection check cannot establish whether real participants hear the bot. Record the OpenMeet revision, Recall region, platform, host account relationship, and result for each controlled call. Use synthetic meeting content and a second participant to confirm playback.

## Before the call

- [Start OpenMeet](../README.md#quick-start) and configure Recall and OpenAI. For archive and knowledge checks, also start PostgreSQL and the worker. An API started without a database supports a temporary transport check and loses its state on restart.
- Configure the [public callback routes](operations.md#public-callbacks) and the Recall lifecycle subscription. OpenMeet registers the real-time transcript callback when it creates a bot. [Recall real-time transcription](https://docs.recall.ai/docs/bot-real-time-transcription)
- Use a Google Meet call link on `meet.google.com` or a Zoom join or personal-room link on `zoom.us` or a subdomain. Start with a call hosted by an account you control. Verify externally hosted Zoom calls separately if they are part of your use case. [Zoom developer authorization reference](https://developers.zoom.us/docs/meeting-sdk/auth/obf/)

## Meeting-only check

Run once on Google Meet and once on Zoom with **Meeting conversation only** selected.

1. Join through the dashboard or run `./bin/openmeet join` from the repository root. Save the session ID. Admit the named bot and grant any capture permissions required for the call.
2. Confirm the dashboard reaches **Listening** and shows **Audio connected**, or confirm `status: listening` and `agent_ready: true` in `./bin/openmeet --json status`.
3. Say a synthetic decision, such as “We agreed to ship the sample on Friday.” Ask “OpenMeet, when did we agree to ship?” Use the chosen bot name if you changed it. Confirm that speech becomes transcript text, the answer matches the discussion, and another participant hears it. The agent's playback acknowledgment alone is insufficient.
4. Leave from the dashboard or run `./bin/openmeet leave`. Confirm the bot leaves the call and OpenMeet reaches a terminal state. If PostgreSQL and the worker are configured, inspect the summary, decisions, and action items and download the full transcript. Check that the downloaded transcript includes the beginning and end of the call.

## Knowledge and failure checks

| Scenario | What to verify |
| --- | --- |
| Index and attach a base | Upload a short synthetic document. Wait for **Ready**. The base becomes selectable for joins only after **Allow spoken answers**. Ask a document question and compare the answer and citation with the source. Ask an unsupported question and check that the bot expresses uncertainty. |
| Admission denied | Use a new call and deny the bot. Confirm the reason is visible and the meeting reaches a state that lets the operator start another call. |
| Uncertain join | Keep the original session ID. Use **Check bot status** or `status --recover` before submitting again. A later matching bot should be reconciled to that session. The dashboard release control requires a fresh lookup with no matching bot. [Recovery procedure](operations.md#troubleshooting) |
| Missed terminal callback | In an isolated test, verify that an accepted leave still reaches a terminal state when the API can query Recall. Summary generation is a separate worker check. |
| API restart | With PostgreSQL configured, check that the meeting remains visible and pending questions either resume within their useful window or show **Answer interrupted**. Previously handed-out audio must not replay. |
| Concurrent jobs | Start indexing a test document and end a controlled call with a transcript. Check worker logs for both job types and verify the summary can finish while indexing is still in progress. |

End any leftover bots from the provider dashboard. Do not assume that restarting a temporary OpenMeet process stops a remote bot.

## Isolate audio playback

To check playback separately from model generation, use a controlled call without an answer in progress. Wait for `listening` and `agent_ready: true`. Set `OPENMEET_ADMIN_TOKEN` and `OPENMEET_SESSION_ID` in the shell. With a short MP3 you own named `response.mp3`, submit a clip to the private API:

```sh
printf 'Authorization: Bearer %s\n' "$OPENMEET_ADMIN_TOKEN" | \
  curl --fail-with-body -X POST --header @- -H 'Content-Type: audio/mpeg' \
  --data-binary @response.mp3 \
  "http://127.0.0.1:8000/transport/sessions/${OPENMEET_SESSION_ID}/audio"
```

Confirm another participant hears the clip. A `played` status means the playback page acknowledged completion. If delivery is uncertain, check the call before sending a replacement clip. See the [local checks](../CONTRIBUTING.md#run-checks) for tests using fake providers and disposable storage.
