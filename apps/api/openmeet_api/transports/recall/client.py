import hashlib
from uuid import UUID

import httpx

from openmeet_api.transports.base import BotSpec, MeetingEvent, TransportError
from openmeet_api.transports.recall.events import BOT_STATUSES, parse_event


REGIONS = frozenset({"us-east-1", "us-west-2", "eu-central-1", "ap-northeast-1"})


class RecallTransport:
    def __init__(self, client: httpx.AsyncClient, *, region: str, api_key: str):
        if region not in REGIONS:
            raise ValueError("Unsupported Recall region")
        self.client = client
        self.base_url = f"https://{region}.recall.ai/api/v1"
        self.headers = {"Authorization": f"Token {api_key}", "Accept": "application/json"}

    async def _post(self, path: str, body: dict | None = None, method: str = "POST") -> httpx.Response:
        try:
            response = await self.client.request(
                method, f"{self.base_url}{path}", json=body, headers=self.headers
            )
        except httpx.RequestError:
            raise TransportError(uncertain=True) from None
        if not response.is_success:
            raise TransportError(uncertain=response.status_code >= 500)
        return response

    async def join(self, spec: BotSpec) -> UUID:
        response = await self._post(
            "/bot/",
            {
                "meeting_url": spec.meeting_url,
                "bot_name": spec.name,
                "metadata": {"openmeet_session_id": str(spec.session_id)},
                "variant": {spec.platform.value: "web_4_core"},
                "automatic_leave": {
                    "waiting_room_timeout": 120,
                    "noone_joined_timeout": 120,
                    "in_call_not_recording_timeout": 120,
                    "in_call_recording_timeout": 3600,
                },
                "recording_config": {
                    "retention": None,
                    "transcript": {
                        "provider": {
                            "recallai_streaming": {
                                "mode": "prioritize_low_latency",
                                "language_code": "en",
                            }
                        }
                    },
                    "realtime_endpoints": [
                        {"type": "webhook", "url": spec.transcript_url, "events": ["transcript.data"]}
                    ],
                },
                "output_media": {
                    "camera": {"kind": "webpage", "config": {"url": spec.agent_url}}
                },
            },
        )
        try:
            return UUID(response.json()["id"])
        except (KeyError, ValueError, TypeError, AttributeError):
            raise TransportError(uncertain=True) from None

    async def leave(self, bot_id: UUID) -> None:
        await self._post(f"/bot/{bot_id}/leave_call/")

    async def start_screenshare(self, bot_id: UUID, url: str) -> None:
        await self._post(f"/bot/{bot_id}/output_media/", {"screenshare": {"kind": "webpage", "config": {"url": url}}})

    async def stop_screenshare(self, bot_id: UUID) -> None:
        # Names only the screen, so the camera page that plays the bot's voice keeps running.
        await self._post(f"/bot/{bot_id}/output_media/", {"screenshare": True}, method="DELETE")

    async def recover(self, session_id: UUID, bot_id: UUID | None) -> MeetingEvent | None:
        path = f"/bot/{bot_id}/" if bot_id else "/bot/"
        params = None if bot_id else {"metadata__openmeet_session_id": str(session_id)}
        try:
            response = await self.client.get(f"{self.base_url}{path}", params=params, headers=self.headers, timeout=12)
            response.raise_for_status()
            record = response.json()
            if bot_id is None:
                matches = [item for item in record["results"]
                           if item.get("metadata", {}).get("openmeet_session_id") == str(session_id)]
                if record.get("next"):
                    raise ValueError("The provider returned an incomplete matching bot list")
                if not matches:
                    return None
                if len(matches) != 1:
                    raise ValueError("More than one provider bot matched the session")
                record = matches[0]
            for state in reversed(record["status_changes"]):
                kind = f"bot.{state['code']}"
                if kind not in BOT_STATUSES:
                    continue
                # The bot record stamps each status with created_at; webhooks call the same field updated_at.
                stamp = state.get("updated_at") or state["created_at"]
                delivery = hashlib.sha256(f"{record['id']}:{kind}:{stamp}".encode()).hexdigest()
                return parse_event(
                    {"event": kind, "data": {"data": {**state, "updated_at": stamp}, "bot": {
                        "id": record["id"], "metadata": {"openmeet_session_id": str(session_id)},
                    }}}, f"recovery-{delivery}", lifecycle=True,
                )
            raise ValueError("The matching bot has no recognized status yet")
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise TransportError from None
