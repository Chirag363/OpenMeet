import re
from collections.abc import Sequence

from openmeet_api.transports.base import Utterance


FOLLOW_UP_SECONDS = 30
# Fast captions cannot be taught the name, so accept what they usually hear instead.
OPENMEET = r"open\s*m(?:ee|ea|e|i|a|ai)(?:t|tt|te|d|de)s?"
QUESTION = re.compile(
    r"^(?:(?:so|and|but|ok|okay|yeah|yes|hello|hey|hi|um|uh)[,\s]+)*"
    r"(?:what|when|where|who|whose|why|how|which|can|could|do|does|did|is|are|was|were|will|would|should|has|have|had|"
    r"tell|explain|summari[sz]e|give|show|list|repeat|please)\b",
    re.IGNORECASE,
)


STOP = re.compile(
    r"^(?:please\s+)?(?:stop|be quiet|quiet|shut up|never\s*mind|cancel|that'?s enough|enough)"
    r"(?:\s+(?:it|that|now|please|talking|speaking|thanks|thank you))*[.!\s]*$",
    re.IGNORECASE,
)


def words(name: str) -> list[str]:
    """The words in a name as captions would write it: "OpenDual" may be heard as "open dual"."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("-", " ").replace("_", " ").split()


def calls(utterance: Utterance, names: Sequence[str]) -> bool:
    return _match(utterance.text, names) is not None


def _match(text: str, names: Sequence[str]) -> re.Match[str] | None:
    """`names` starts with the bot's display name, followed by any others it answers to."""
    patterns = [
        OPENMEET if "".join(name.split()).casefold() == "openmeet" else r"[\s-]*".join(map(re.escape, words(name)))
        for name in names if words(name)
    ]
    return re.match(
        rf"^(?:(?:hey|hi|hello|okay|ok)[,.!\s]+)*(?:{'|'.join(patterns)})(?=$|[\s,:.!?–—-])[\s,:.!?–—-]*",
        text.strip(), re.IGNORECASE,
    )


def _still_talking(utterance: Utterance, talking_with: tuple[int, float] | None) -> bool:
    return (talking_with is not None and talking_with[0] == utterance.speaker_id
            and 0 <= utterance.start_seconds - talking_with[1] <= FOLLOW_UP_SECONDS)


def asks_to_stop(utterance: Utterance, names: Sequence[str], talking_with: tuple[int, float] | None = None) -> bool:
    """Anyone can stop the bot by name. Whoever it is talking with can just say stop."""
    if from_bot(utterance, names[0]):
        return False
    text = utterance.text.strip()
    if match := _match(text, names):
        return STOP.match(text[match.end():]) is not None
    return _still_talking(utterance, talking_with) and STOP.match(text) is not None


def from_bot(utterance: Utterance, bot_name: str) -> bool:
    return "".join((utterance.speaker or "").split()).casefold() == "".join(bot_name.split()).casefold()


def only_named(utterance: Utterance, names: Sequence[str]) -> bool:
    """The speaker said the name, perhaps with a greeting, and nothing else."""
    match = _match(utterance.text, names)
    return match is not None and match.end() == len(utterance.text.strip()) and not from_bot(utterance, names[0])


def addressed_question(
    utterance: Utterance, names: Sequence[str], previous: Utterance | None = None,
    talking_with: tuple[int, float] | None = None,
) -> str | None:
    """The question put to the bot, if any. `talking_with` is who last addressed it, and when."""
    if from_bot(utterance, names[0]):
        return None
    text = utterance.text.strip()
    if match := _match(text, names):
        return text[match.end():].strip() or None
    if previous is not None and previous.speaker_id == utterance.speaker_id and only_named(previous, names):
        gap = utterance.start_seconds - (previous.end_seconds or previous.start_seconds)
        if 0 <= gap <= 2.5:
            return text or None
    # Without the name, only something shaped like a question counts. The rest may be meant for people.
    if _still_talking(utterance, talking_with) and QUESTION.match(text):
        return text
    return None
