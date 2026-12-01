# OpenMeet implementation plan

The [Compose stack](../compose.yaml) wires the dashboard, FastAPI, PostgreSQL with pgvector, and the worker. The dashboard supports encrypted provider setup, live meeting Q&A, archived transcripts and summaries, and optional document retrieval. Use the [transport test](transport-test.md) to verify admission, transcription, and audible playback on each platform.

## First release

An operator signs into a self-hosted dashboard, adds model and meeting-provider credentials, and pastes a Google Meet or Zoom link. OpenMeet joins as a named participant, shows admission and connection status, and listens for questions addressed to it. Participants hear the answer in the call. The dashboard shows the live transcript and, after the call, the summary, decisions, and action items. The operator can stop the bot from the dashboard.

An operator can attach a knowledge base to a meeting or use meeting context alone. Meeting-only mode uses the recent transcript and conversation history. Knowledge-base mode also retrieves passages from selected documents and shows source references next to the answer in the dashboard. In either mode, the bot says when it lacks enough information to answer.

## Verify the meeting transport first

Use Recall.ai for joining, lifecycle updates, live transcript events, and voice playback. Verify host admission, transcript delivery, an audible answer, and leaving on both Google Meet and Zoom. For Zoom, test the workspace's authorization and host settings for calls hosted by an external account.

Run the OpenMeet app, worker, and database on the operator's infrastructure. Recall runs the bot on its own infrastructure and bills separately from the model provider. If managed transport is unsuitable, validate a separately deployed bot service with the same join, transcript, playback, and leave contract. Attendee is a candidate for that check. It documents bidirectional audio and self-hosting, and its Elastic License 2.0 limits offering it as a hosted or managed service. Keep its distribution and deployment independent of the MIT-licensed OpenMeet code.

Google has announced that it will turn down the Meet Media API on January 15, 2027. Use a transport that can demonstrably join and speak in Google Meet without that API. Zoom RTMS supplies incoming media and transcripts. Use a transport with verified outbound audio for a speaking participant.

## Repository layout

```text
openmeet/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI entry point
│   │   ├── api/               # Setup, meetings, knowledge, provider callbacks
│   │   ├── meetings/          # Lifecycle, transcript, voice delivery, summaries
│   │   ├── providers/         # Meeting transport and model configuration
│   │   ├── agent/             # LangGraph answer flow and LangChain integrations
│   │   ├── knowledge/         # Document ingestion, embeddings, retrieval
│   │   ├── db/                # Models and persistence
│   │   └── worker.py          # Durable event and job processing
│   ├── migrations/
│   ├── tests/
│   └── pyproject.toml
├── frontend/
│   ├── src/app/
│   │   ├── meetings/          # Join, live meeting, and meeting history
│   │   ├── knowledge/         # Uploads and indexing status
│   │   └── settings/          # Masked credentials and connection tests
│   └── src/lib/               # API client and shared types
├── docs/
├── compose.yaml
├── .env.example
└── README.md
```

## Implementation order

| Milestone | Work | Acceptance check |
| --- | --- | --- |
| 1. Transport proof | Build a small transport adapter for bot creation, lifecycle and transcript events, voice output, and leaving. Record the join requirements for each platform. | Test users hear a spoken reply in controlled Meet and Zoom calls. Waiting-room, denied-admission, and leave states are distinguishable. |
| 2. Runtime and setup | Add FastAPI, PostgreSQL migrations, an authenticated Next.js dashboard, and a worker from the same backend image. Store scoped, encrypted BYOK settings. Let the operator test connections and join or stop a meeting. Use OpenAI for the first chat, speech, and embedding integration. | A fresh Compose install accepts keys from the dashboard and starts a meeting. Duplicate events and a worker restart leave one consistent meeting record. |
| 3. Live Q&A and archive | Normalize provider events, persist final utterances, stabilize short transcript fragments, and match a configurable bot name. Give each invocation a bounded transcript window. Run one LangGraph path to assemble evidence and generate an answer, then synthesize and play it in the meeting. Finalize the transcript and generate a structured summary with decisions and action items. | Both platforms handle spoken questions with RAG disabled. The bot ignores its own audio and unrelated conversation, cancels pending replies when stopped, and produces one archive per meeting. |
| 4. Optional knowledge base | Add PDF, Markdown, and text ingestion. Use LangChain for splitting and embeddings and pgvector for workspace-scoped retrieval in PostgreSQL. Display indexing status, allow the operator to select a knowledge base per meeting, and link answers to document names and pages or sections. | A known answer is grounded in the uploaded material with a matching citation. An unsupported question gets an honest response. Meetings with RAG disabled never call the embedding service. |
| 5. Release verification | Document deployment, provider credentials, HTTPS callbacks, admission settings, data flow, retention, and smoke tests. Rehearse lifecycle and failure cases. Validate the separately deployed transport before describing bot execution as self-hosted. | Publish a reproducible setup with the tested platform and provider configuration, and record the limits of each supported deployment. |

## Runtime and operational decisions

- **State and durability.** PostgreSQL stores meeting state, transcripts, provider event IDs, and jobs. Acknowledge verified callbacks after durable storage. Process turns in order per meeting and deduplicate events and jobs. Reconcile a timed-out join against provider state before creating another bot. Avoid replaying voice output automatically when delivery is uncertain. Use the same database for vector search when RAG is enabled.
- **Keys and ingress.** Keep the first self-hosted deployment to one authenticated workspace. Encrypt provider secrets with an installation key stored outside the database and return only masked status to the UI. Validate Meet and Zoom link hostnames before dispatch, keep join links and keys out of logs, and verify provider signatures and replay windows before processing callbacks. Expose the dashboard via HTTPS with authentication and keep administrative APIs behind it.
- **Conversation and privacy.** Identify OpenMeet to participants and respect host admission and capture controls. Keep transcript and document excerpts as evidence, with a bounded context window. Process documents only for meetings that select them. Avoid storing raw recordings in OpenMeet and document the transport provider's retention and deletion behavior separately.
- **Latency and cost.** Measure admission time, speech-to-final-transcript time, final-transcript-to-audible-reply time, failed turns, and provider usage. Set an initial p95 target of five seconds from final transcript to audible reply for short, named questions in a controlled call. Measure RAG turns separately. Bound meeting duration, transcript context size, and model retries.

## Verification before release

- Replay invalid, duplicate, and out-of-order webhooks. Cover a worker restart, a duplicate join request, a late reply after stop, and provider timeouts.
- Run live calls on Google Meet and Zoom. Verify voice is audible to another participant, the bot does not trigger itself, and a denied or timed-out admission is visible in the dashboard.
- Evaluate a small set of transcript questions, document questions, and questions with unavailable evidence. Check attribution and that action items include an owner or deadline only when stated in the meeting.
- Verify that keys stay server-side, disabled retrieval performs no embedding or search, and document deletion removes its chunks and citations from future answers.

## Provider references

- [Recall.ai Meeting Agent API](https://docs.recall.ai/docs/meeting-agents-overview)
- [Recall.ai real-time transcription and signature verification](https://docs.recall.ai/docs/bot-real-time-transcription)
- [Zoom bot authorization for external meetings](https://developers.zoom.us/docs/meeting-sdk/auth/obf/)
- [Zoom RTMS media handling](https://developers.zoom.us/docs/rtms/meetings/media/)
- [Google Meet release notes](https://developers.google.com/workspace/meet/release-notes)
- [Attendee bidirectional audio](https://docs.attendee.dev/guides/realtimeaudio) and [Attendee license](https://github.com/attendee-labs/attendee/blob/main/LICENSE)
