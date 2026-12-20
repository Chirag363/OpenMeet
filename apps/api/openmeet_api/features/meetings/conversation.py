import re

from openmeet_api.transports.base import Utterance


def addressed_question(
    utterance: Utterance, bot_name: str, previous: Utterance | None = None,
) -> str | None:
    canonical_name = "".join(bot_name.split()).casefold()
    if utterance.speaker and "".join(utterance.speaker.split()).casefold() == canonical_name:
        return None

    name = r"open\s*meet" if canonical_name == "openmeet" else r"\s*".join(
        re.escape(part) for part in bot_name.split()
    )
    prefix = re.compile(
        rf"^(?:(?:hey|hi|okay|ok)[,\s]+)?{name}(?=$|[\s,:.!?–—-])[\s,:.!?–—-]*",
        re.IGNORECASE,
    )
    text = utterance.text.strip()
    match = prefix.match(text)
    if match is not None:
        return text[match.end():].strip() or None
    if previous is None or previous.speaker_id != utterance.speaker_id:
        return None
    gap = utterance.start_seconds - (previous.end_seconds or previous.start_seconds)
    if 0 <= gap <= 2.5 and prefix.fullmatch(previous.text.strip()):
        return text or None
    return None
