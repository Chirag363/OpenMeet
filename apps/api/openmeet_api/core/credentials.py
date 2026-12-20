import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, model_validator

from openmeet_api.core.config import TransportSettings
from openmeet_api.transports.recall.client import REGIONS
from openmeet_api.transports.recall.events import signing_key


class ProviderKeys(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, str_strip_whitespace=True)
    recall_api_key: str = Field(min_length=1, max_length=512, repr=False, pattern=r"^[!-~]+$")
    recall_webhook_secret: str = Field(min_length=1, max_length=512, repr=False)
    openai_key: str = Field(min_length=1, max_length=512, repr=False, pattern=r"^[!-~]+$")
    recall_region: str

    @model_validator(mode="after")
    def validate_recall(self):
        if self.recall_region not in REGIONS:
            raise ValueError("Invalid Recall region")
        signing_key(self.recall_webhook_secret)
        return self


class CredentialStore:
    def __init__(self, settings: TransportSettings, path: Path):
        self.settings = settings
        self.path = path
        self.cipher = Fernet(settings.encryption_key.encode()) if settings.encryption_key else None
        self.saved: ProviderKeys | None = None
        if path.exists():
            if self.cipher is None:
                raise ValueError("The saved provider keys require OPENMEET_ENCRYPTION_KEY")
            try:
                self.saved = ProviderKeys.model_validate_json(self.cipher.decrypt(path.read_bytes()))
            except (InvalidToken, ValueError):
                raise ValueError("The saved OpenMeet provider keys could not be decrypted or loaded") from None

    @property
    def recall_api_key(self) -> str:
        return self.saved.recall_api_key if self.saved else self.settings.api_key

    @property
    def recall_region(self) -> str:
        return self.saved.recall_region if self.saved else self.settings.region

    @property
    def webhook_key(self) -> bytes:
        return signing_key(self.saved.recall_webhook_secret) if self.saved else self.settings.webhook_key

    @property
    def openai_key(self) -> str:
        return self.saved.openai_key if self.saved else self.settings.openai_key

    def save(self, values: ProviderKeys) -> None:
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
