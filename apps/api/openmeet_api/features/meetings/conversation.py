import re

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


def _match(text: str, bot_name: str) -> re.Match[str] | None:
    parts = bot_name.split()
    name = OPENMEET if "".join(parts).casefold() == "openmeet" else r"\s*".join(re.escape(part) for part in parts)
    return re.match(
        rf"^(?:(?:hey|hi|hello|okay|ok)[,.!\s]+)*{name}(?=$|[\s,:.!?–—-])[\s,:.!?–—-]*", text.strip(), re.IGNORECASE,
    )


def from_bot(utterance: Utterance, bot_name: str) -> bool:
    return "".join((utterance.speaker or "").split()).casefold() == "".join(bot_name.split()).casefold()


def only_named(utterance: Utterance, bot_name: str) -> bool:
    """The speaker said the name, perhaps with a greeting, and nothing else."""
    match = _match(utterance.text, bot_name)
    return match is not None and match.end() == len(utterance.text.strip()) and not from_bot(utterance, bot_name)


def addressed_question(
    utterance: Utterance, bot_name: str, previous: Utterance | None = None,
    talking_with: tuple[int, float] | None = None,
) -> str | None:
    """The question put to the bot, if any. `talking_with` is who last addressed it, and when."""
    if from_bot(utterance, bot_name):
        return None
    text = utterance.text.strip()
    if match := _match(text, bot_name):
        return text[match.end():].strip() or None
    if previous is not None and previous.speaker_id == utterance.speaker_id and only_named(previous, bot_name):
        gap = utterance.start_seconds - (previous.end_seconds or previous.start_seconds)
        if 0 <= gap <= 2.5:
            return text or None
    if talking_with is not None:
        speaker_id, last = talking_with
        # Without the name, only something shaped like a question counts. The rest may be meant for people.
        if (speaker_id == utterance.speaker_id and 0 <= utterance.start_seconds - last <= FOLLOW_UP_SECONDS
                and QUESTION.match(text)):
            return text
    return None
