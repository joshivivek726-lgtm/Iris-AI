"""Speech-to-text service using Whisper"""

import logging
import re
import whisper

logger = logging.getLogger(__name__)

_model = None


def get_model(name: str = "base"):
    """Load the Whisper model once and reuse it."""
    global _model
    if _model is None:
        logger.info(f"Loading Whisper model: {name}")
        _model = whisper.load_model(name)
    return _model


WHISPER_LANGUAGE = "en"  # pinned: auto-detect misfires on short clips


class AudioDecodeError(ValueError):
    """The uploaded file could not be decoded as audio (client error)."""


def transcribe_file(path: str) -> str:
    """Transcribe an audio file to text."""
    try:
        result = get_model().transcribe(path, fp16=False, language=WHISPER_LANGUAGE)
    except RuntimeError as e:
        # whisper.load_audio raises RuntimeError("Failed to load audio: ...") when ffmpeg rejects the file
        if str(e).startswith("Failed to load audio"):
            logger.warning("Undecodable audio upload: %s", str(e)[:200])
            raise AudioDecodeError("could not decode audio") from e
        raise
    text = result["text"].strip()
    return re.sub(r"\b(Eris|Irish|Ayris)\b", "Iris", text)