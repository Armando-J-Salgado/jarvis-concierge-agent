"""Manual evaluation of the wake word on the server (plan 6B, § 5). Not run in CI.

From ``backend/``: ``uv run python scripts/wake_eval.py``. It takes under a minute and prints:

- how many "Hey Jarvis" clips are detected, and how many other clips give a false wake, with the
  voice gate on (the saving: the detector runs only while there is voice) and off (the detector
  runs on every block), so the two can be compared;
- the processor time of each mode in silence and with speech, as a share of one core.

The clips are synthesised with Kokoro voices (the spike's sentences, see tools/spikes/wake).
No audio is saved: clips live in memory and only counts and percentages are printed.
Exit code 2 when the models are missing (models/kokoro, models/wake or faster-whisper's Silero).
"""

import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from kokoro_onnx import Kokoro

from jarvis.voice.endpoint import SileroSpeechDetector, VoiceFrames
from jarvis.voice.factory import silero_model_path
from jarvis.voice.listening import Listener
from jarvis.voice.service import ModelsMissingError
from jarvis.voice.wake import (
    BLOCK_SAMPLES,
    RATE,
    OpenWakeWordDetector,
    WakeSessions,
    open_session,
)

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "models"
WAKE_FOLDER = MODELS / "wake"
KOKORO_MODEL = MODELS / "kokoro" / "kokoro-v1.0.onnx"
KOKORO_VOICES = MODELS / "kokoro" / "voices-v1.0.bin"
WAKE_TEXTS = ["Hey Jarvis.", "Hey Jarvis, what's on my calendar today?"]
OTHER_TEXTS = [
    "Hey Travis, are you coming to the service tonight?",
    "Good morning. You have three meetings today and two overdue tasks.",
    "I can check your calendar, your mail and the news.",
]
VOICES = ["am_liam", "af_heart"]
NOISE = 0.002
THRESHOLD = 0.8
CPU_SECONDS_OF_AUDIO = 30


def main() -> int:
    missing = [str(path) for path in (KOKORO_MODEL, KOKORO_VOICES) if not path.is_file()]
    if missing:
        print("missing: " + ", ".join(missing), file=sys.stderr)
        return 2
    try:
        sessions = _sessions()
        silero = open_session(silero_model_path())
    except (FileNotFoundError, ModelsMissingError) as exc:
        print(f"missing: {exc}", file=sys.stderr)
        return 2

    kokoro = Kokoro(str(KOKORO_MODEL), str(KOKORO_VOICES))
    wake_clips = _clips(kokoro, WAKE_TEXTS)
    other_clips = _clips(kokoro, OTHER_TEXTS)

    print("detections (wake clips detected / other clips with a false wake)")
    for gated in (True, False):
        hits = sum(_wakes(_listener(sessions, silero, gated), clip) > 0 for clip in wake_clips)
        false = sum(_wakes(_listener(sessions, silero, gated), clip) > 0 for clip in other_clips)
        label = "gate on " if gated else "gate off"
        print(f"  {label}: {hits}/{len(wake_clips)} detected, {false}/{len(other_clips)} false")

    silence = np.zeros(CPU_SECONDS_OF_AUDIO * RATE, dtype=np.int16)
    speech = _loop(other_clips, CPU_SECONDS_OF_AUDIO * RATE)
    print("processor, share of one core (silence / speech):")
    for gated in (True, False):
        quiet = _cpu_percent(_listener(sessions, silero, gated), silence)
        loud = _cpu_percent(_listener(sessions, silero, gated), speech)
        label = "gate on " if gated else "gate off"
        print(f"  {label}: {quiet:.1f} % / {loud:.1f} %")
    return 0


def _sessions() -> WakeSessions:
    return WakeSessions(
        melspectrogram=open_session(WAKE_FOLDER / "melspectrogram.onnx"),
        embedding=open_session(WAKE_FOLDER / "embedding_model.onnx"),
        wake=open_session(WAKE_FOLDER / "hey_jarvis_v0.1.onnx"),
    )


def _listener(sessions: WakeSessions, silero: ort.InferenceSession, gated: bool) -> Listener:
    return Listener(
        OpenWakeWordDetector(sessions),
        VoiceFrames(SileroSpeechDetector(silero)),
        threshold=THRESHOLD,
        silence_ms=1500,
        follow_up_ms=6000,
        gated=gated,
    )


def _clips(kokoro: Kokoro, texts: list[str]) -> list[np.ndarray]:
    """Each sentence in each voice: one second of silence, the speech at 16 kHz, one second of
    silence, with a little noise. int16, in memory only."""
    rng = np.random.default_rng(1)
    clips: list[np.ndarray] = []
    for text in texts:
        for voice in VOICES:
            samples, rate = kokoro.create(text, voice=voice, lang="en-us")
            count = int(len(samples) * RATE / rate)
            speech = np.interp(np.arange(count) * rate / RATE, np.arange(len(samples)), samples)
            audio = np.concatenate([np.zeros(RATE), speech * 0.5, np.zeros(RATE)])
            audio = audio + rng.normal(0, NOISE, len(audio))
            clips.append((np.clip(audio, -1, 1) * 32767).astype(np.int16))
    return clips


def _loop(clips: list[np.ndarray], samples: int) -> np.ndarray:
    audio = np.concatenate(clips)
    repeats = samples // len(audio) + 1
    return np.tile(audio, repeats)[:samples]


def _wakes(listener: Listener, clip: np.ndarray) -> int:
    count = 0
    for start in range(0, len(clip) - BLOCK_SAMPLES + 1, BLOCK_SAMPLES):
        events = listener.feed(clip[start : start + BLOCK_SAMPLES])
        count += sum(event.type == "wake" for event in events)
    return count


def _cpu_percent(listener: Listener, audio: np.ndarray) -> float:
    """Processor time per second of audio, as a share of one core, fed as fast as possible."""
    started_cpu = time.process_time()
    _wakes(listener, audio)
    spent = time.process_time() - started_cpu
    return 100.0 * spent / (len(audio) / RATE)


if __name__ == "__main__":
    sys.exit(main())
