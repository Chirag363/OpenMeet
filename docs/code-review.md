# OpenMeet feature review

OpenMeet runs a single operator workspace for Google Meet and Zoom. Recall runs the meeting bot and sends lifecycle and transcript events to FastAPI. The API handles live answers and playback, PostgreSQL holds meeting and knowledge data, the worker processes summaries and document indexing, and Next.js provides the operator dashboard.

**Reviewed revision** [`893e587`](https://github.com/Chirag363/OpenMeet/tree/893e58707c5c83c32987e9a80ec3744b7b443ef4), with a clean working tree at the start. This was a static review of application source, migrations, Compose setup, documentation, and existing test coverage. The assumed workload was one active meeting, one API process, one worker, and a small knowledge base. The findings below describe the original source and link to that revision. The verification bullets are proposed checks. Browser behavior, live providers, deployment, dependency advisories, and load were outside the review.

## Implementation progress

| Status | Findings |
| --- | --- |
| Implemented in the current source | **1, 2, 4, 6–13.** Join and leave recovery, pending reply recovery, playback acknowledgments, knowledge approval and attachment locking, PDF isolation, readiness refresh, stale summary labels, concurrent worker jobs, and active meeting status refresh. |
| Partial | **3.** Compose runs one API process. Multiple processes still need shared ownership. **5.** Busy questions are recorded as skipped. The dashboard shows the latest skipped question. |
| Open | **14–18.** Archive pagination and answer history, revocable dashboard sessions, worker and callback health, CI, and simplifying the live answer pipeline. |

Implementation status reflects source changes. Use the [release checklist](implementation-plan.md#support-and-verification) for the runtime evidence still needed. The [CLI](cli.md) was added separately from these findings.

## Fix order

| Order | Area | Outcome |
| --- | --- | --- |
| 1 | [Meeting lifecycle](#meeting-lifecycle-and-recall) | A failed join or missed callback cannot leave the only meeting slot occupied indefinitely. |
| 2 | [Live answers](#live-questions-and-voice) | Accepted questions survive process interruptions or end with a visible outcome. |
| 3 | [Knowledge access](#knowledge-access-and-indexing) | An operator can control which material the bot may read aloud to the call. |
| 4 | [Worker and dashboard](#summaries-and-job-processing) | Job status matches the available data, and the operator sees changes without reloading the page. |
| 5 | [Release checks](#deployment-verification-and-maintenance) | The important failure paths have repeatable checks before upgrades. |

**Priority:** P1 is a release blocker for the affected workflow or deployment. P2 is a concrete reliability, usability, or operational improvement. P3 is an improvement to make after the main flows are dependable.

## Meeting lifecycle and Recall

### 1. P1 · An uncertain join can occupy the only meeting slot indefinitely

- **Evidence.** `TransportProbe.start` reserves the meeting before contacting Recall and saves `join_unconfirmed` on an uncertain failure. Restore also maps a persisted `starting` row to `join_unconfirmed`. The database index allows only one nonterminal meeting. If there is no bot ID, stop returns a conflict. If recovery finds no matching bot, it also returns a conflict without changing the state. [Probe](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L134), [join and stop](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L169), [recovery route](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L295), [database constraint](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/migrations/001_meetings.sql#L17)
- **Impact.** When the request never reaches Recall, there may be no bot and no webhook to release the reservation. Every subsequent join is blocked, even after restarting OpenMeet. The existing uncertainty test releases the slot by sending a terminal event, so it doesn't cover this case. [Existing test](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/tests/test_transport.py#L163)
- **Improve.** Save when the join was attempted. Reconcile by the original session ID, and define when a sufficiently reliable provider check can mark the attempt failed. Keep ambiguity visible on provider errors. If the provider cannot confirm absence, offer a separate operator recovery action after checking the Recall workspace, with an explicit warning that a remote bot may still exist. Preserve the original request ID in the dashboard until the outcome is known.
- **Verify.** Simulate a timed-out join with no remote bot, a late visible bot, and a transient provider failure. The first should release the slot via the defined recovery path. The other two should keep OpenMeet from starting a duplicate bot.

### 2. P1 · An accepted leave has no reliable path to terminal state if the callback is missed

- **Evidence.** The service persists `stopping`, marks `leave_accepted` after the provider accepts the request, and returns early on later stop attempts. Terminal state still depends on a lifecycle event or explicit recovery. The dashboard only shows **Check bot status** while `agent_ready` is false, even though an audio heartbeat does not prove the provider lifecycle is current. [Stop flow](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L207), [status actions](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L313)
- **Impact.** The bot can leave remotely while OpenMeet stays in **Leaving** and blocks the next meeting. Clicking **Leave meeting** again can return success without performing any work.
- **Improve.** Reconcile stopping sessions against the provider with bounded retries and backoff, including after restart. Keep a manual status check available in stopping and unconfirmed states. Show whether the leave command was accepted and whether the provider has confirmed the call ended.
- **Verify.** Return a successful leave response, omit the webhook, and have the provider status lookup report an ended call. Confirm the meeting archives and a new join is allowed.

### 3. P2 · PostgreSQL does not make the API safe to scale across processes

- **Evidence.** `TransportProbe` and `LiveReplies` hold session locks, the current clip, and active tasks in memory. The database enforces one active row, but `MeetingStore._write_state` writes a full state snapshot without comparing the persisted lifecycle version. Compose currently starts one API container. [Session state](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L33), [reply tasks](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/replies.py#L20), [state update](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L102), [deployment](../compose.yaml#L42)
- **Impact.** With two API workers, a transcript callback can queue a clip in one process while the playback poll goes to another. The second process can also write a lifecycle snapshot based on stale state. The default single process avoids this cross-process case.
- **Improve.** Document the API as single process and explicitly set one worker in the supported deployment. If replicas become a requirement, give one process ownership of each live meeting and make state transitions conditional on the persisted version before supporting multi-process delivery.
- **Verify.** Treat the single-process topology as a release check. Before advertising replicas, route a callback and an audio poll to different processes and prove the clip and lifecycle transition reach the same meeting owner.

## Live questions and voice

### 4. P1 · A recorded question can be lost after an API restart

- **Evidence.** Webhook handling commits the event and transcript before scheduling a reply in memory. `MeetingStore.load` reconstructs recent utterances and the last saved answer, but does not restore an unanswered question ID. A repeated delivery already in `meeting_events` is ignored. [Webhook handler](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L338), [event transaction](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L81), [restore data](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L46), [reply scheduling](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/replies.py#L31)
- **Impact.** If the API stops after storing the question but before saving its answer, the question still appears in the transcript and may never receive a reply. Re-delivery does not recover it. A saved answer and an in-flight audio clip are also separate outcomes.
- **Improve.** Persist the question ID and a pending reply disposition in the same transaction as its accepted event. On restart, recover recent pending questions while the call remains active, or mark them interrupted when their useful time window has passed. Keep handed-out audio out of automatic replay because a lost acknowledgment leaves playback uncertain.
- **Verify.** Interrupt the API after committing a question and before model completion, then redeliver the same event. Assert a single eventual answer or an explicit interrupted state. Separately interrupt after audio handoff and confirm it is never played twice.

### 5. P2 · A busy bot silently drops intermediate questions

- **Evidence.** `Session.apply` replaces the one `question_delivery_id` when another addressed utterance arrives. The reply coordinator returns while generation or a clip is active. Once it can work again, it sees only the last question. [Question detection](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L90), [reply gating](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/replies.py#L31), [display](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L325)
- **Impact.** If Sam asks a question while the bot is speaking and Lee asks another before playback ends, Sam can receive no answer or indication that the bot skipped the question. The dashboard can also continue showing the earlier answer while a later question waits.
- **Improve.** Use one bounded pending slot with a clear policy. Keep the first pending question and mark additional questions as skipped while busy, or intentionally keep the latest and mark the replaced question as superseded. Persist that outcome alongside the question ID from finding 4. A larger queue is unnecessary for this workload unless controlled calls show demand.
- **Verify.** Deliver three addressed questions during one voice response. Assert the specified order and explicit outcomes for all three, including any expired or skipped question.

### 6. P2 · Playback handoff and audible output are reported as the same stage

- **Evidence.** The server marks a clip `delivered` and drops its bytes before the browser receives them. The dashboard renders `delivered` as **Playing**. The browser acknowledges `played` after its audio element ends. It does not retry the acknowledgment on a failed HTTP response. [Clip delivery](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/probe.py#L78), [playback loop](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/static/meeting-agent.js#L30), [acknowledgment](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L400), [labels](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L33)
- **Impact.** A lost fetch response or acknowledgment can leave the dashboard reporting **Playing** before eventually expiring. A browser acknowledgment alone cannot tell the operator whether participants heard output in the meeting.
- **Improve.** Relabel the handoff **Sent to playback agent** and show an explicit outcome when the acknowledgment is missing. Retry the acknowledgment for the same clip ID within a short window. Preserve one-time audio handoff. Keep provider playback confirmation in the operator's live smoke checklist.
- **Verify.** Exercise failed autoplay, a lost response, and a lost acknowledgment independently. Each should show an accurate dashboard state without issuing another copy of the clip.

## Knowledge access and indexing

### 7. P1 for private material · Attaching a knowledge base grants the whole call access to spoken answers

- **Evidence.** The operator selects one knowledge base at join time. Any transcribed speaker other than the bot can trigger an answer by addressing its name. Retrieval is scoped to the chosen base, but carries no participant permission. The result is synthesized and played into the call. [Join selection](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L218), [wake name detection](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/conversation.py#L6), [retrieval and speech](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/replies.py#L74)
- **Impact.** If an operator attaches an internal policy base to a call with guests, a guest's ordinary question can cause the bot to speak material intended only for internal participants. This is a product access decision, and the current behavior is suitable only when the entire call is allowed to hear the attached material.
- **Improve.** Keep meeting-only mode as the default. Make the selection explicitly say that any participant may ask questions and everyone can hear the answers. Allow spoken retrieval only from bases explicitly approved for use in a call. If some documents are restricted to particular people, keep them out of shared audio. A speaker-name check or citation is insufficient when the full call hears the answer.
- **Verify.** Use synthetic internal and call-approved documents. Confirm that restricted material is unavailable for shared answers and that meeting-only mode makes no embedding or retrieval request during a reply.

### 8. P2 · Joining and deleting a knowledge base can race

- **Evidence.** Join checks readiness in one transaction and reserves the meeting in a later transaction. Base deletion locks the base and checks for active meetings before deleting it. The foreign key uses `ON DELETE SET NULL`. [Join validation](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L218), [reservation](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L15), [deletion](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/knowledge.py#L54), [foreign key](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/migrations/002_knowledge.sql#L8)
- **Impact.** A base can pass validation and disappear before reservation. The foreign key then rejects the reservation, and the generic database error handler returns a 503 instead of telling the operator to choose another base. [Database error handler](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/main.py#L89)
- **Improve.** Lock the base row and verify readiness inside the meeting reservation transaction. Use the same base-row lock protocol for attachment and deletion. Return a conflict with a prompt to choose another base if it disappeared or has no indexed documents.
- **Verify.** Race join and delete on two database connections. Either the base is deleted and join returns a clear conflict, or the meeting reserves the base and deletion is blocked.

### 9. P2 · PDF parsing shares resources with every background job

- **Evidence.** The upload cap limits bytes received. PDF page and extracted text limits apply after the parser has opened the document, and text limits are evaluated after page extraction. The worker calls the parser with `asyncio.to_thread` under an async timeout. Cancelling the await does not terminate the thread that's already parsing. [Upload limit](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/knowledge.py#L58), [PDF processing](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/knowledge/content.py#L17), [worker timeout](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/worker.py#L38)
- **Impact.** An unusually expensive PDF can continue consuming CPU or memory after the job has timed out. In the Compose setup, the same worker also generates meeting summaries. The size cap cannot ensure that a compressed PDF is cheap to process.
- **Improve.** Run PDF extraction in a separate, killable process with a hard wall-clock and memory budget. Keep the existing upload, output, and page limits. Treat resource-limit failures as permanent for the uploaded file and give the operator a clear message to reduce or replace it.
- **Verify.** Stub a parser that exceeds its budget and confirm it terminates and the next summary or indexing job can complete.

### 10. P2 · Document readiness can go stale when leaving the Knowledge view

- **Evidence.** Document polling lives in the `Knowledge` component and stops when it unmounts or when a refresh throws. The dashboard loads the base list on sign-in and passes that cached list to the join form. [Document polling](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/components/knowledge.tsx#L15), [dashboard base refresh](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L63), [conditional view](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L238), [join choices](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L284)
- **Impact.** Upload a document, switch straight to Meetings, and wait until it finishes indexing. The newly ready base may never appear in the join dropdown until the user returns to Knowledge or reloads the app. One transient request error can also stop updates on the Knowledge page.
- **Improve.** Refresh base readiness when opening Meetings or returning focus, then continue at a modest interval while documents remain pending. Retry document polling with backoff on transient failures. Keep document lists keyed to the selected base so stale results cannot replace the new selection.
- **Verify.** Switch views during indexing and confirm the base becomes selectable without a reload. Make one document-list request fail and confirm the next successful refresh clears the stale error and updates status.

## Summaries and job processing

### 11. P2 · Late transcript events can leave an outdated summary visible as current

- **Evidence.** A late transcript turn for a terminal meeting resets the summary job and its lease. The old `meetings.summary` remains in the archive response, and the dashboard renders it even while a replacement is queued, running, or failed. The lease token already prevents the displaced worker from committing a result. [Requeue path](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L81), [job lease](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/jobs.py#L7), [archive response](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L119), [summary display](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L336)
- **Impact.** A meeting can gain a final decision or action item while the screen still presents the earlier summary alongside a small status message. If regeneration fails, that older summary can remain visible indefinitely.
- **Improve.** Label the existing summary **Previous version** while a replacement is queued, running, or failed. If the product later needs exact provenance, store which transcript revision the summary represents. Keep the lease guard and the atomic write of the finished summary.
- **Verify.** Finish a summary, deliver a late transcript event, and fail the replacement job. Confirm that the existing summary is clearly marked outdated in each state and that an older leased job cannot overwrite a newer result.

### 12. P2 · Long jobs delay unrelated work and repeat expensive steps on retry

- **Evidence.** The worker claims one job at a time. Summaries and document indexing share that loop. A summary can issue several sequential model requests followed by a merge. Indexing can require multiple embedding batches. Both share one 190-second deadline, and a retry begins from the start. [Worker](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/worker.py#L38), [claim loop](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/worker.py#L79), [summary batching](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/meetings/summary.py#L50)
- **Impact.** A slow indexing job can delay a just-ended meeting's summary for minutes. A long transcript or large supported document that consistently exceeds the deadline can keep accumulating model calls across retries without delivering anything.
- **Improve.** Measure queue age and job duration by kind with content-free metrics. Set a bounded concurrency limit that lets one summary progress while one document indexes. Use the existing job leases and classify permanent provider failures separately from transient ones. Give summary chunking a total token and time budget before issuing requests. Add checkpointing only if larger inputs still need it.
- **Verify.** Queue a slow index job and a short summary against a fake provider. Verify the summary completes promptly and that a permanent provider rejection does not consume the same automatic retry budget as a transient outage.

## Dashboard, archives, and credentials

### 13. P2 · The dashboard can get stuck showing an ended meeting as active

- **Evidence.** The meeting list loads once on sign-in. Only the selected meeting is polled. The **Join meeting** and **Save provider keys** buttons use the cached statuses across the entire list. [List and detail effects](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L86), [derived active state](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L195), [settings and join controls](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L257)
- **Impact.** If the operator opens an old meeting while the active call ends, the sidebar still treats the active call as running. Join and settings stay disabled until the operator selects that meeting or reloads. The reverse can occur when another tab starts a meeting after the first tab loaded.
- **Improve.** Refresh a lightweight active-meeting status independently of the selected detail. Use that status to gate actions and invalidate history after a mutation. Continue summary polling while work is pending. Once an archive settles, refresh it on focus or explicit request to avoid sending the same transcript every five seconds indefinitely.
- **Verify.** End the active meeting while the operator views a different archive. Confirm the join button becomes available. Repeat with another tab starting a meeting and confirm both tabs converge on the current status.

### 14. P2 · Archive views hide older meetings, earlier transcript turns, and previous answers

- **Evidence.** The meeting list returns at most 200 rows without a cursor. Restored sessions carry at most 300 transcript turns and one answer. The dashboard labels that list **Transcript**. Full transcript download reads all turns, but nothing exposes earlier answers stored in PostgreSQL. [List and restore queries](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/db/meetings.py#L29), [download route](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L242), [transcript view](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/page.tsx#L359)
- **Impact.** Older meetings eventually disappear from the dashboard's list and are difficult to find or delete. A long meeting can look complete even though the on-screen list omits its beginning. Operators cannot audit earlier replies or their citations from the archive UI.
- **Improve.** Label the current panel **Recent transcript** and keep full export visible. Add cursor pagination to archive history, then offer paged transcript and answer history where the operator needs to review what the bot actually said. Put sensible bounds on API pages and keep the live snapshot small.
- **Verify.** Seed more than 200 meetings, a meeting with more than 300 turns, and several answers. Confirm the older items can be reached, export includes every turn, and the live detail call stays bounded.

### 15. P2 for remote dashboards · Signing out does not revoke the credential in an issued cookie

- **Evidence.** The dashboard puts the installation-wide operator token in an `HttpOnly` cookie and forwards its value as the API bearer credential. Sign-out expires the browser cookie. FastAPI accepts the same static token until installation configuration changes. [Cookie and forwarding](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/api/workspace/%5B...path%5D/route.ts#L15), [sign-out](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/src/app/api/workspace/%5B...path%5D/route.ts#L96), [API authorization](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L49)
- **Impact.** Cookie expiration governs normal browser storage. If the cookie value is exposed, it remains a valid operator credential even after sign-out and can access the workspace wherever that credential is accepted. The current cookie flags and documented private API ingress reduce exposure.
- **Improve.** For remote use, exchange the operator token at sign-in for an opaque session ID with server-enforced expiry and revocation. Keep the operator credential server-side, rotate it independently, and retain the current secure cookie attributes. Avoid adding an identity platform for a single operator unless the product actually needs multiple accounts.
- **Verify.** An authentication integration check should confirm that an expired or signed-out test session is rejected and that the browser never receives the original operator token as its session cookie.

## Deployment, verification, and maintenance

### 16. P2 · Connection checks can succeed while core features are unavailable

- **Evidence.** **Check connections** lists Recall bots and looks up OpenAI model metadata. API `/health` checks PostgreSQL connectivity when configured. Neither check exercises the configured webhook route, playback, or worker progress. Compose starts the worker without its own healthcheck, and the dashboard waits only for the API. [Provider checks](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/api/transport.py#L165), [API health](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/main.py#L93), [Compose services](../compose.yaml#L42)
- **Impact.** The dashboard can report that both providers and storage are available with a broken callback route or a worker that's stopped consuming jobs. Operators discover the problem only when a meeting stays in the wrong state or indexing never completes.
- **Improve.** Label the existing results as credential and model availability checks. Add an observable worker heartbeat or last completed job time, queue age, and last verified callback time. Expose a short operator checklist for the full join, transcript, audible reply, leave, and archive flow on both platforms. Keep liveness checks cheap and independent of paid provider calls.
- **Verify.** Stop the worker with a job queued and confirm the operator can distinguish it from a healthy idle worker. Rehearse missing callbacks and failed playback in controlled calls using the existing transport guide. [Smoke guide](transport-test.md)

### 17. P2 · The highest-risk behavior has no tracked CI gate

- **Evidence.** Existing tests cover transport admission and playback, signature and URL handling, encrypted keys, model adapters, and several knowledge and summary paths. The PostgreSQL integration case explicitly skips without `OPENMEET_TEST_DATABASE_URL`. Frontend scripts expose type checking and production build. There is no tracked CI workflow at the reviewed revision. [Transport tests](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/tests/test_transport.py), [knowledge and summary tests](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/tests/test_knowledge_and_summary.py), [database fixture](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/tests/test_postgres.py#L22), [frontend scripts](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/frontend/package.json#L5)
- **Impact.** A branch can appear healthy locally while skipping PostgreSQL behavior. No automated browser or client integration check guards the stale dashboard and playback cases described above.
- **Improve.** Add a small CI workflow with locked dependency installs, the backend suite against disposable PostgreSQL with pgvector, and frontend type checking and build. Add focused regressions for findings 1, 2, 4, 8, 10, and 13 near the behavior they protect. Test with fake providers and keep live calls as a separate release check.
- **Verify.** The database job proves the integration test ran and fails when its service is unavailable. The application checks require no live credentials.

### 18. P3 · The live answer path can be simpler once its behavior is pinned down

- **Evidence.** Each answer compiles a two-step LangGraph with a fixed prepare-then-request sequence. `ChatPromptTemplate` substitutes two strings before the code builds a normal HTTP JSON body. There is no graph branch, persistence, or orchestration in this path today. LangChain's text splitter is used independently by document ingestion. [Answer graph](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/agent/answer.py#L39), [graph construction per reply](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/main.py#L61), [document splitting](https://github.com/Chirag363/OpenMeet/blob/893e58707c5c83c32987e9a80ec3744b7b443ef4/backend/app/knowledge/content.py#L36)
- **Impact.** Every question constructs the graph again, and maintainers have to follow graph state and prompt wrappers to understand a fixed flow. No meaningful runtime savings have been measured.
- **Improve.** If branching or tool use is not on the near-term roadmap, replace the graph and prompt wrapper with a straightforward function that builds bounded evidence, makes the request, and checks the response. Remove direct dependencies only after checking the remaining text splitter and lockfile. If the graph is retained, prefer constructing its static shape once with request-scoped credentials. Preserve the existing explicit exclusion of transcript content from tracing.
- **Verify.** Compare the model request and response for a transcript-only question and a question with document sources. Ensure the same context limits, source markers, and tracing behavior survive the change.

## Original release recommendation

Keep the first release focused on one operator and one API process. Fix join and leave recovery and pending-question durability first. Before enabling document answers in external calls, establish which bases may be spoken aloud. Then protect those paths with the PostgreSQL and dashboard checks above and run controlled Meet and Zoom calls from join through archive.

The existing unique index for active meetings, transaction around transcript persistence, hashed agent tokens, encrypted credential file, and worker lease tokens are useful foundations. The proposed fixes build on those controls. The original review was read-only and did not run tests, provider calls, builds, or deployments.
