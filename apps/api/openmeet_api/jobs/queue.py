import asyncio
from uuid import UUID, uuid4

from psycopg import Error as DatabaseError


MAX_ATTEMPTS = 3
RENEW_SECONDS = 60


async def enqueue(conn, kind: str, target_id: UUID, *, delay: int = 0):
    await conn.execute(
        """INSERT INTO jobs (kind, target_id, available_at)
           VALUES (%s, %s, now() + make_interval(secs => %s))
           ON CONFLICT (kind, target_id) DO UPDATE
           SET state = 'queued', available_at = EXCLUDED.available_at, attempts = 0,
               lease_token = NULL, lease_until = NULL, error = NULL""",
        (kind, target_id, delay),
    )


async def claim(db, kind: str):
    async with db.transaction() as conn:
        await conn.execute(
            """UPDATE jobs SET state = 'failed', error = 'Worker stopped before the job could finish',
                               lease_token = NULL, lease_until = NULL
               WHERE kind = %s AND state = 'running' AND lease_until <= now() AND attempts >= %s""",
            (kind, MAX_ATTEMPTS),
        )
        return await (await conn.execute(
            """WITH ready AS (
                   SELECT kind, target_id,
                          EXTRACT(EPOCH FROM (now() - GREATEST(available_at, lease_until)))::double precision AS queue_seconds
                   FROM jobs
                   WHERE kind = %s AND attempts < %s AND available_at <= now()
                         AND (state = 'queued' OR (state = 'running' AND lease_until <= now()))
                   ORDER BY available_at, target_id LIMIT 1 FOR UPDATE SKIP LOCKED
               )
               UPDATE jobs j SET state = 'running', attempts = j.attempts + 1,
                                 lease_until = now() + interval '4 minutes', lease_token = %s
               FROM ready WHERE j.kind = ready.kind AND j.target_id = ready.target_id
               RETURNING j.kind, j.target_id, j.attempts, j.lease_token, ready.queue_seconds""",
            (kind, MAX_ATTEMPTS, uuid4()),
        )).fetchone()


async def hold(db, job) -> None:
    """Keep a job that takes longer than its lease. If the worker dies instead, another try starts within minutes."""
    while True:
        await asyncio.sleep(RENEW_SECONDS)
        try:
            async with db.transaction() as conn:
                await conn.execute(
                    """UPDATE jobs SET lease_until = now() + interval '4 minutes'
                       WHERE kind = %s AND target_id = %s AND state = 'running' AND lease_token = %s""",
                    (job["kind"], job["target_id"], job["lease_token"]))
        except DatabaseError:
            pass  # There is time for a few more tries.


async def finish(conn, job, error: str | None = None, *, retryable: bool = True):
    retry = error is not None and retryable and job["attempts"] < MAX_ATTEMPTS
    state = "queued" if retry else ("failed" if error else "done")
    result = await conn.execute(
        """UPDATE jobs SET state = %s, error = %s, lease_token = NULL, lease_until = NULL,
                           available_at = now() + make_interval(secs => %s)
           WHERE kind = %s AND target_id = %s AND state = 'running' AND lease_token = %s""",
        (state, error, 10 * job["attempts"] if retry else 0, job["kind"], job["target_id"], job["lease_token"]),
    )
    return result.rowcount == 1
