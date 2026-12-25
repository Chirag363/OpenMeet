import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, model_validator

from openmeet_api.core.ai import AI, PROVIDERS, Endpoint
from openmeet_api.core.config import TransportSettings
from openmeet_api.transports.recall.client import REGIONS
from openmeet_api.transports.recall.events import signing_key


SECRET = {"default": "", "max_length": 512, "repr": False}


class ProviderKeys(BaseModel):
    """What the operator saved. A blank value falls back to the server environment."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, str_strip_whitespace=True)
    recall_api_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    recall_webhook_secret: str = Field(**SECRET)
    openai_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    gemini_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    anthropic_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    meta_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    opencode_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    custom_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    composio_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    treg_key: str = Field(**SECRET, pattern=r"^[!-~]*$")
    composio_apps: str = Field(default="", max_length=300, pattern=r"^[a-z_,]*$")
    # Off by default, because anyone in the call can ask and everyone hears the answer.
    composio_in_meetings: bool = False
    # Otherwise the operator releases each answer first. A name in the call is not proof of who is asking.
    composio_everyone: bool = False
    treg_in_meetings: bool = False
    # The same for what was said in earlier meetings, because people in this call may not have been there.
    past_everyone: bool = False
    # Whether OpenMeet looks things up by itself: never, as notes in the console, or also offering them aloud.
    proactive: Literal["off", "private", "ask"] = "off"
    # Where approved work goes. Blank means OpenMeet does not offer to do it there.
    linear_team: str = Field(default="", max_length=100)
    jira_project: str = Field(default="", max_length=40, pattern=r"^\w*$")
    jira_issue_type: str = Field(default="", max_length=60)
    github_repo: str = Field(default="", max_length=200, pattern=r"^([\w.-]+/[\w.-]+)?$")
    slack_channel: str = Field(default="", max_length=81, pattern=r"^(#?[\w-]+)?$")
    recall_region: str = ""
    custom_base_url: str = Field(default="", max_length=300)
    # A blank provider means automatic, and a blank model means that provider's default.
    chat_provider: str = ""
    chat_model: str = Field(default="", max_length=120, pattern=r"^[!-~]*$")
    speech_provider: str = ""
    wake_names: str = Field(default="", max_length=120)  # Comma-separated, in addition to the bot's name.
    embedding_provider: str = ""

    @model_validator(mode="after")
    def validate_choices(self):
        if self.recall_region and self.recall_region not in REGIONS:
            raise ValueError("Invalid Recall region")
        if self.recall_webhook_secret:
            signing_key(self.recall_webhook_secret)
        if self.custom_base_url:
            url = urlsplit(self.custom_base_url)
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.query or url.fragment:
                raise ValueError("Invalid custom provider URL")
            self.custom_base_url = self.custom_base_url.rstrip("/")
        for job in ("chat", "speech", "embedding"):
            choice = getattr(self, f"{job}_provider")
            if choice and choice != "custom" and not (choice in PROVIDERS and getattr(PROVIDERS[choice], job)):
                raise ValueError(f"Unsupported {job} provider")
            if choice == "custom" and job != "chat":
                raise ValueError(f"Unsupported {job} provider")
        if self.chat_provider == "custom" and not (self.custom_base_url and self.chat_model):
            raise ValueError("A custom provider needs a URL and a model")
        return self

    def merged(self, changes: "ProviderKeys") -> "ProviderKeys":
        """Apply submitted fields. A blank secret keeps the saved one, so keys can be changed one at a time."""
        values = {
            name: value for name, value in changes.model_dump(include=changes.model_fields_set).items()
            if value or not (name.endswith("_key") or name == "recall_webhook_secret")
        }
        return ProviderKeys.model_validate(self.model_dump() | values)


class CredentialStore:
    def __init__(self, settings: TransportSettings, path: Path):
        self.settings = settings
        self.path = path
        self.cipher = Fernet(settings.encryption_key.encode()) if settings.encryption_key else None
        self.saved = ProviderKeys()
        if path.exists():
            if self.cipher is None:
                raise ValueError("The saved provider keys require OPENMEET_ENCRYPTION_KEY")
            try:
                self.saved = ProviderKeys.model_validate_json(self.cipher.decrypt(path.read_bytes()))
            except (InvalidToken, ValueError):
                raise ValueError("The saved OpenMeet provider keys could not be decrypted or loaded") from None

    @property
    def recall_api_key(self) -> str:
        return self.saved.recall_api_key or self.settings.api_key

    @property
    def recall_region(self) -> str:
        return self.saved.recall_region or self.settings.region

    @property
    def webhook_key(self) -> bytes:
        secret = self.saved.recall_webhook_secret
        return signing_key(secret) if secret else self.settings.webhook_key

    def ai_key(self, provider: str) -> str:
        return getattr(self.saved, f"{provider}_key") or self.settings.ai_keys.get(provider, "")

    def has_provider(self, provider: str) -> bool:
        # Local servers such as Ollama have no key, so a custom provider only needs its URL.
        return bool(self.saved.custom_base_url if provider == "custom" else self.ai_key(provider))

    def _endpoint(self, job: str) -> Endpoint | None:
        chosen = getattr(self.saved, f"{job}_provider") or next(
            (name for name, item in PROVIDERS.items() if getattr(item, job) and self.ai_key(name)), "")
        if not chosen or not self.has_provider(chosen):
            return None
        provider = PROVIDERS[chosen]
        model = self.saved.chat_model if job == "chat" else ""
        if not model and chosen == "openai" and job != "embedding":
            model = os.getenv(f"OPENMEET_{job.upper()}_MODEL", "")
        return Endpoint(
            chosen, model or getattr(provider, job), self.ai_key(chosen),
            self.saved.custom_base_url if chosen == "custom" else provider.base_url,
        )

    @property
    def ai(self) -> AI | None:
        chat = self._endpoint("chat")
        return AI(chat, self._endpoint("speech"), self._endpoint("embedding")) if chat else None

    @property
    def wake_names(self) -> tuple[str, ...]:
        return tuple(name.strip() for name in self.saved.wake_names.split(",") if name.strip())

    @property
    def speech(self) -> Endpoint | None:
        return self._endpoint("speech")

    @property
    def embedding(self) -> Endpoint | None:
        return self._endpoint("embedding")

    def save(self, changes: ProviderKeys) -> None:
        values = self.saved.merged(changes)
        if self.cipher is None:
            raise ValueError("Set OPENMEET_ENCRYPTION_KEY to save provider keys")
        encrypted = self.cipher.encrypt(values.model_dump_json().encode())
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(encrypted)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
        self.saved = values
