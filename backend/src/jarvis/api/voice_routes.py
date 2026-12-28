"""Voice routes (plan phase 6, feature 1): status, transcription and speech. All need the token
(D-046). They do not go through the command queue: the text they return is sent by the frontend
through the normal order route (feature 3, D-104).

Limits are checked before anything is decoded: 1 MiB for the WAV (streamed, never more than the
limit plus one byte), 8 KiB for the speech body. Error bodies are fixed codes and never echo the
request. Nothing here logs the text, the audio or the transcript (plan phase 6, NFR).
"""

import json
import logging
import unicodedata
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.requests import Request

from jarvis.api.security import require_token
from jarvis.api.state import Services, get_services
from jarvis.voice.audio import (
    TARGET_RATE,
    AudioTooLongError,
    InvalidAudioError,
    decode_wav,
    encode_wav,
)
from jarvis.voice.service import VoiceNotReadyError, VoiceService, VoiceStatus
from jarvis.voice.wake_service import WakeStatus

logger = logging.getLogger(__name__)

MAX_WAV_BYTES = 1024 * 1024
MAX_SPEECH_BODY_BYTES = 8 * 1024
MAX_TEXT_CHARACTERS = 600
WAV_MEDIA_TYPE = "audio/wav"
# Control characters, and lone surrogates (they cannot be encoded for the engine).
REJECTED_CATEGORIES = frozenset({"Cc", "Cs"})

voice_router = APIRouter(dependencies=[Depends(require_token)])
ServicesDep = Annotated[Services, Depends(get_services)]


class VoiceStatusOut(BaseModel):
    status: VoiceStatus
    reason: str | None
    voice: str
    speed: float
    wake: WakeStatus
    wake_follow_up_ms: int


class TranscriptOut(BaseModel):
    text: str


class _BodyTooLargeError(Exception):
    """The body is over the limit of its route."""


@voice_router.get("/voice", response_model=VoiceStatusOut)
async def voice_status(services: ServicesDep) -> VoiceStatusOut:
    voice = services.voice
    wake = services.wake
    return VoiceStatusOut(
        status=voice.status,
        reason=voice.reason,
        voice=voice.voice,
        speed=voice.speed,
        wake=wake.status,
        wake_follow_up_ms=wake.follow_up_ms,
    )


@voice_router.post("/voice/transcribe", response_model=TranscriptOut)
async def transcribe(request: Request, services: ServicesDep) -> TranscriptOut:
    voice = _ready(services.voice)
    if _media_type(request) != WAV_MEDIA_TYPE:
        raise HTTPException(status_code=400, detail={"code": "invalid_audio"})
    try:
        body = await _read_capped(request, MAX_WAV_BYTES)
    except _BodyTooLargeError:
        raise HTTPException(status_code=413, detail={"code": "audio_too_large"}) from None
    try:
        pcm = decode_wav(body)
    except AudioTooLongError:
        raise HTTPException(status_code=413, detail={"code": "audio_too_large"}) from None
    except InvalidAudioError:
        raise HTTPException(status_code=400, detail={"code": "invalid_audio"}) from None

    try:
        text = await voice.transcribe(pcm)
    except VoiceNotReadyError as exc:
        raise _not_ready(exc) from None
    except Exception as exc:
        raise _engine_failed("transcription", exc) from None
    logger.info("voice transcription done: %.2f s of audio", len(pcm) / TARGET_RATE)
    return TranscriptOut(text=text)


@voice_router.post("/voice/speak", response_class=Response)
async def speak(request: Request, services: ServicesDep) -> Response:
    voice = _ready(services.voice)
    text = await _speech_text(request)
    try:
        samples, rate = await voice.synthesize(text)
    except VoiceNotReadyError as exc:
        raise _not_ready(exc) from None
    except Exception as exc:
        raise _engine_failed("speech", exc) from None
    logger.info("voice speech done: %.2f s of audio", len(samples) / rate)
    return Response(content=encode_wav(samples, rate), media_type=WAV_MEDIA_TYPE)


def _ready(voice: VoiceService) -> VoiceService:
    if voice.status != "ready":
        raise HTTPException(
            status_code=503,
            detail={"code": "voice_not_ready", "status": voice.status},
        )
    return voice


def _not_ready(exc: VoiceNotReadyError) -> HTTPException:
    return HTTPException(status_code=503, detail={"code": "voice_not_ready", "status": exc.status})


def _engine_failed(stage: str, exc: Exception) -> HTTPException:
    # The exception text can hold the input, so only its name is logged (D-050).
    logger.warning("voice %s failed: %s", stage, type(exc).__name__)
    return HTTPException(status_code=500, detail={"code": "voice_error"})


def _media_type(request: Request) -> str:
    raw = request.headers.get("content-type", "")
    return raw.split(";", 1)[0].strip().lower()


async def _read_capped(request: Request, limit: int) -> bytes:
    """Reads the body up to ``limit`` bytes. A declared length over the limit is refused first."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise _BodyTooLargeError
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise _BodyTooLargeError
        chunks.append(chunk)
    return b"".join(chunks)


async def _speech_text(request: Request) -> str:
    """The ``{text}`` body of /voice/speak: 1 to 600 characters, no control or surrogate characters.

    Anything else is a 400 with the fixed code; the text itself is never echoed.
    """
    try:
        body = await _read_capped(request, MAX_SPEECH_BODY_BYTES)
    except _BodyTooLargeError:
        raise HTTPException(status_code=400, detail={"code": "invalid_text"}) from None
    text = _text_of(body)
    if text is None or not 1 <= len(text) <= MAX_TEXT_CHARACTERS or not text.strip():
        raise HTTPException(status_code=400, detail={"code": "invalid_text"})
    if any(unicodedata.category(char) in REJECTED_CATEGORIES for char in text):
        raise HTTPException(status_code=400, detail={"code": "invalid_text"})
    return text


def _text_of(body: bytes) -> str | None:
    """The ``text`` of a JSON object with that single key, or None if the body is anything else."""
    try:
        parsed: object = json.loads(body)
    except (ValueError, RecursionError):
        # Too deep to parse is a malformed body too; the parser's message is never used or logged.
        return None
    if not isinstance(parsed, dict) or set(parsed) != {"text"}:
        return None
    text: object = parsed["text"]
    return text if isinstance(text, str) else None
