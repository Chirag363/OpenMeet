from collections.abc import Sequence
from typing import Literal
from uuid import UUID


Kind = Literal["decision", "commitment", "question", "risk"]
State = Literal["open", "done"]
MAX_ITEMS = 60  # For one meeting.
MAX_EARLIER = 80  # Shown to the model when it compares a meeting with the ones before it.
MAX_LISTED = 300

# Everything, or only what was said in the meetings that one agent was in.
VISIBLE = """visible AS (SELECT * FROM outcomes WHERE %(agent)s::uuid IS NULL
    OR meeting_id IN (SELECT meeting_id FROM meeting_agents WHERE agent_id = %(agent)s::uuid))"""
MENTION = "o.id, o.meeting_id, m.created_at AS met_at, o.kind, o.text, o.said_by, o.at_seconds"
FIELDS = f"""{MENTION}, m.platform, o.topic, o.quote, o.owner, o.due, o.status, o.note, o.closed_in, o.checked_at,
    o.action_id, o.task_id, coalesce(nullif(o.link, ''), nullif(a.link, ''), t.link, '') AS link,
    CASE WHEN o.link = '' THEN a.app END AS app, CASE WHEN o.link = '' AND a.status = 'done' THEN a.result ELSE '' END AS ticket,
    a.status AS action_status, t.title AS task, t.status AS task_status, coalesce(t.private, false) AS private"""
WORK = """JOIN meetings m ON m.id = o.meeting_id LEFT JOIN actions a ON a.id = o.action_id
    LEFT JOIN tasks t ON t.id = o.task_id"""


class OutcomeStore:
    def __init__(self, db):
        self.db = db

    async def _rows(self, query: str, values=()) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(query, values)).fetchall()

    async def any(self) -> bool:
        return bool(await self._rows("SELECT 1 FROM outcomes LIMIT 1"))

    async def all(self, *, meeting_id: UUID | None = None, kind: Kind | None = None, words: str = "", about: str = "",
                  agent_id: str | None = None, limit: int = MAX_LISTED) -> list[dict]:
        """One meeting's, or across meetings only the latest word on each matter. `words` must all appear, as in a
        search box. `about` finds the best matches, for a model that puts it in its own words."""
        values = {"agent": agent_id, "meeting": meeting_id, "kind": kind, "about": about, "limit": limit,
                  "words": [f"%{word}%" for word in words.split()]}
        content = "concat_ws(' ', o.topic, o.text, o.quote, o.owner, o.said_by)"
        rank = f"ts_rank(to_tsvector('english', {content}), looking.query)"
        rows = await self._rows(
            f"""WITH {VISIBLE}, looking AS (
                    SELECT nullif(replace(plainto_tsquery('english', %(about)s)::text, '&', '|'), '')::tsquery AS query)
                SELECT {FIELDS} FROM visible o {WORK} CROSS JOIN looking
                WHERE (%(meeting)s::uuid IS NULL OR o.meeting_id = %(meeting)s) AND (%(kind)s::text IS NULL OR o.kind = %(kind)s)
                  AND (%(meeting)s::uuid IS NOT NULL OR NOT EXISTS (SELECT 1 FROM visible n WHERE n.replaces = o.id))
                  AND {content} ILIKE ALL(%(words)s::text[])
                  AND (%(about)s = '' OR to_tsvector('english', {content}) @@ looking.query)
                ORDER BY CASE WHEN %(about)s = '' THEN 0 ELSE {rank} END DESC, m.created_at DESC, o.at_seconds, o.created_at
                LIMIT %(limit)s""", values)
        if agent_id:  # Who said that it is finished may be from a meeting it was not in.
            known = {row["meeting_id"] for row in await self._rows(
                "SELECT meeting_id FROM meeting_agents WHERE agent_id = %s", (agent_id,))}
            for row in rows:
                if row["closed_in"] and row["closed_in"] not in known:
                    row["note"] = ""
        return await self._with_history(rows, agent_id)

    async def get(self, outcome_id: UUID) -> dict | None:
        rows = await self._rows(f"SELECT {FIELDS} FROM outcomes o {WORK} WHERE o.id = %s", (outcome_id,))
        return (await self._with_history(rows))[0] if rows else None

    async def _with_history(self, rows: list[dict], agent_id: str | None = None) -> list[dict]:
        """What was said about each before, newest first, and what a later meeting made of it."""
        if not rows:
            return rows
        mentions = await self._rows(
            f"""WITH RECURSIVE {VISIBLE}, before AS (
                    SELECT id AS root, replaces, 1 AS step FROM visible WHERE id = ANY(%(ids)s)
                    UNION ALL
                    SELECT before.root, o.replaces, before.step + 1 FROM before JOIN visible o ON o.id = before.replaces
                    WHERE before.step < 20)
                SELECT before.root, before.step, {MENTION} FROM before JOIN visible o ON o.id = before.replaces
                    JOIN meetings m ON m.id = o.meeting_id
                UNION ALL
                SELECT o.replaces, 0, {MENTION} FROM visible o JOIN meetings m ON m.id = o.meeting_id
                    WHERE o.replaces = ANY(%(ids)s)
                ORDER BY step, met_at DESC""", {"agent": agent_id, "ids": [row["id"] for row in rows]})
        for row in rows:
            own = [item for item in mentions if item["root"] == row["id"]]
            row["earlier"] = [item for item in own if item["step"]]
            row["later"] = next((item for item in own if not item["step"]), None)
        return rows

    async def topics(self) -> list[str]:
        """The latest ones, to look for something else when nothing was found."""
        return [row["topic"] for row in await self._rows(
            "SELECT topic FROM outcomes WHERE topic <> '' GROUP BY topic ORDER BY max(created_at) DESC LIMIT 40")]

    # After a meeting

    async def before(self, meeting_id: UUID) -> tuple[list[dict], list[dict]]:
        """What still stands from earlier meetings, and the tickets and tasks that came out of this one."""
        earlier = await self._rows(
            """SELECT o.id, o.kind, o.topic, o.text, o.owner FROM outcomes o JOIN meetings m ON m.id = o.meeting_id
               WHERE m.created_at < (SELECT created_at FROM meetings WHERE id = %(meeting)s) AND o.meeting_id <> %(meeting)s
                 AND o.status = 'open' AND NOT EXISTS (
                     SELECT 1 FROM outcomes n WHERE n.replaces = o.id AND n.meeting_id <> %(meeting)s)
               ORDER BY m.created_at DESC, o.at_seconds LIMIT %(limit)s""", {"meeting": meeting_id, "limit": MAX_EARLIER})
        work = await self._rows(
            """SELECT id, 'action_id' AS field, fields->>'title' AS title FROM actions
               WHERE meeting_id = %(meeting)s AND kind = 'issue' AND status <> 'rejected'
               UNION ALL
               SELECT id, 'task_id', title FROM tasks WHERE meeting_id = %(meeting)s AND status NOT IN ('failed', 'stopped')
               LIMIT 50""", {"meeting": meeting_id})
        return earlier, work

    @staticmethod
    async def save(conn, meeting_id: UUID, found: Sequence[dict], replaces: dict[int, UUID], finished: dict[UUID | int, str],
                   work: dict[UUID | int, tuple[str, UUID]]) -> None:
        """The outcomes of a meeting, and what they mean for the ones before. A number stands for a place in `found`.
        A summary can run again, for captions that came late, so this replaces what the operator has not touched, and
        leaves out what they removed."""
        kept = await (await conn.execute(
            """SELECT id, kind, at_seconds, coalesce(nullif(written, ''), text) AS text FROM outcomes
               WHERE meeting_id = %(meeting)s AND touched
               UNION ALL SELECT NULL, kind, at_seconds, text FROM removed_outcomes WHERE meeting_id = %(meeting)s""",
            {"meeting": meeting_id})).fetchall()
        await conn.execute("DELETE FROM outcomes WHERE meeting_id = %s AND NOT touched", (meeting_id,))
        ids: dict[int, UUID | None] = {}
        # It may be worded differently this time, so what is not there word for word is matched by its caption. One caption
        # can also hold two things, so each match counts once.
        for part in ("text", "at_seconds"):
            for index, item in enumerate(found):
                if index not in ids and item[part] is not None and (same := next(
                        (row for row in kept if (row["kind"], row[part]) == (item["kind"], item[part])), None)):
                    kept.remove(same)
                    ids[index] = same["id"]
        for index, item in enumerate(found):
            if index in ids:
                continue
            row = await (await conn.execute(
                """INSERT INTO outcomes (meeting_id, kind, topic, text, said_by, at_seconds, quote, owner, due, replaces)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, (SELECT id FROM outcomes WHERE id = %s)) RETURNING id""",
                (meeting_id, item["kind"], item["topic"], item["text"], item["said_by"], item["at_seconds"], item["quote"],
                 item["owner"], item["due"], replaces.get(index)))).fetchone()
            ids[index] = row["id"]
        # Someone still working on it has the same ticket as before.
        await conn.execute(
            """UPDATE outcomes o SET link = e.link, action_id = e.action_id, task_id = e.task_id FROM outcomes e
               WHERE e.id = o.replaces AND o.meeting_id = %s AND NOT o.touched AND o.kind = 'commitment'""", (meeting_id,))
        for which, (field, work_id) in work.items():
            await conn.execute(
                f"""UPDATE outcomes SET {field} = %s WHERE id = %s AND link = '' AND action_id IS NULL AND task_id IS NULL
                    AND NOT touched""", (work_id, ids.get(which, which)))
        for which, who in finished.items():
            await conn.execute(
                """UPDATE outcomes SET status = 'done', note = %s, closed_in = %s WHERE id = %s AND status = 'open'""",
                (f"{who or 'Someone'} said it is finished", meeting_id, ids.get(which, which)))

    # From the operator

    async def change(self, outcome_id: UUID, *, status: State | None = None, link: str | None = None,
                     action_id: UUID | None = None, **words: str) -> dict | None:
        """A new link or ticket takes the place of the one before. Opening it again also ends the checks, because the
        operator knows better. `words` corrects the text, owner, or due date."""
        changes, values = ["touched = true"], []
        for name in ("text", "owner", "due"):
            if name in words:
                changes.append(f"{name} = %s")
                values.append(words[name])
        if "text" in words:
            changes.append("written = coalesce(nullif(written, ''), text)")
        if status:
            changes += ["status = %s", "note = %s", "closed_in = NULL", "watch = false"]
            values += [status, "You marked this" if status == "done" else ""]
        if link is not None or action_id:
            changes += ["link = %s", "action_id = %s", "task_id = NULL", "checked_at = NULL", "watch = true"]
            values += [link or "", action_id]
            if not status:
                changes.append("note = ''")
        rows = await self._rows(f"UPDATE outcomes SET {', '.join(changes)} WHERE id = %s RETURNING id", (*values, outcome_id))
        return await self.get(outcome_id) if rows else None

    async def delete(self, outcome_id: UUID) -> bool:
        return bool(await self._rows(
            """WITH gone AS (DELETE FROM outcomes WHERE id = %s RETURNING *)
               INSERT INTO removed_outcomes
               SELECT meeting_id, kind, at_seconds, coalesce(nullif(written, ''), text) FROM gone RETURNING meeting_id""",
            (outcome_id,)))

    # Following the work

    async def due(self, limit: int) -> list[dict]:
        """Open commitments whose ticket or task was not looked at for an hour. After three months nobody expects it."""
        return await self._rows(
            f"""SELECT {FIELDS} FROM outcomes o {WORK}
                WHERE o.kind = 'commitment' AND o.status = 'open' AND o.watch AND m.created_at > now() - interval '90 days'
                  AND (o.link <> '' OR a.status = 'done' OR o.task_id IS NOT NULL)
                  AND (o.checked_at IS NULL OR o.checked_at < now() - interval '1 hour')
                  AND NOT EXISTS (SELECT 1 FROM outcomes n WHERE n.replaces = o.id)
                ORDER BY o.checked_at NULLS FIRST LIMIT %s""", (limit,))

    async def checked(self, outcome_id: UUID, note: str | None, finished: bool) -> None:
        """Leaves it alone if it was closed or removed meanwhile. No note means that the check did not work."""
        await self._rows(
            """UPDATE outcomes SET checked_at = now(), watch = true, note = coalesce(%s, note),
                                   status = CASE WHEN %s THEN 'done' ELSE status END
               WHERE id = %s AND status = 'open' RETURNING id""", (note, finished, outcome_id))
