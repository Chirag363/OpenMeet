import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from openmeet_api.core.ai import PROVIDERS
from openmeet_api.transports.recall.client import REGIONS
from openmeet_api.transports.recall.events import signing_key


@dataclass(frozen=True)
class TransportSettings:
    public_url: str
    region: str
    admin_token: str = field(repr=False)
    api_key: str = field(default="", repr=False)
    webhook_key: bytes = field(default=b"", repr=False)
    legacy_lifecycle_key: bytes | None = field(default=None, repr=False)
    ai_keys: dict[str, str] = field(default_factory=dict, repr=False)
    encryption_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "TransportSettings | None":
        admin_token = os.getenv("OPENMEET_ADMIN_TOKEN", "")
        public_url = os.getenv("OPENMEET_PUBLIC_URL", "")
        api_key = os.getenv("RECALL_API_KEY", "")
        secret = os.getenv("RECALL_WEBHOOK_SECRET", "")
        if not any((admin_token, public_url, api_key, secret)):
            return None
        if not admin_token or not public_url:
            raise ValueError("Set OPENMEET_ADMIN_TOKEN and OPENMEET_PUBLIC_URL")
        if bool(api_key) != bool(secret):
            raise ValueError("Set both Recall environment credentials or leave both empty")
        if len(admin_token) < 32 or not admin_token.isascii() or any(char.isspace() for char in admin_token):
            raise ValueError("OPENMEET_ADMIN_TOKEN must be at least 32 ASCII characters without spaces")

        url = urlsplit(public_url)
        if (
            url.scheme != "https" or not url.hostname or url.username is not None
            or url.password is not None or url.path not in ("", "/") or url.query or url.fragment
            or any(ord(char) <= 32 or ord(char) == 127 for char in public_url)
        ):
            raise ValueError("OPENMEET_PUBLIC_URL must be a public HTTPS origin")
        region = os.getenv("RECALL_REGION", "us-west-2")
        if region not in REGIONS:
            raise ValueError("Unsupported RECALL_REGION")
        legacy_secret = os.getenv("RECALL_LEGACY_LIFECYCLE_SECRET", "")
        return cls(
            public_url=public_url.rstrip("/"), region=region, admin_token=admin_token,
            api_key=api_key, webhook_key=signing_key(secret) if secret else b"",
            legacy_lifecycle_key=signing_key(legacy_secret) if legacy_secret else None,
            ai_keys={name: key for name, item in PROVIDERS.items() if item.env and (key := os.getenv(item.env, ""))},
            encryption_key=os.getenv("OPENMEET_ENCRYPTION_KEY", ""),
        )
