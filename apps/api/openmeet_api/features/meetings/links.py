import re
from urllib.parse import urlsplit

from openmeet_api.transports.base import Platform


def identify_platform(url: str) -> Platform:
    if len(url) > 2048 or any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise ValueError("Enter a valid meeting link")
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or parts.port is not None
        or parts.fragment
    ):
        raise ValueError("Enter a Google Meet or Zoom HTTPS join link")

    host = parts.hostname or ""
    if host == "meet.google.com" and re.fullmatch(r"/[a-z]{3}-[a-z]{4}-[a-z]{3}/?", parts.path):
        return Platform.GOOGLE_MEET
    if re.fullmatch(r"(?:[a-z0-9-]+\.)*zoom\.us", host) and re.fullmatch(
        r"/(?:j/[0-9]{9,11}|my/[a-zA-Z0-9._-]+)/?", parts.path
    ):
        return Platform.ZOOM
    raise ValueError("Enter a Google Meet or Zoom HTTPS join link")


def meeting_key(url: str) -> str:
    """The same meeting gives the same key, whatever subdomain, passcode, or account hint the link carries."""
    platform, parts = identify_platform(url), urlsplit(url)
    return f"{platform.value}:{parts.path.strip('/').removeprefix('j/')}"
