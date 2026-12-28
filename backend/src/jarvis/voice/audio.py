"""WAV in and out of the voice. Pure functions: no file is ever written (plan phase 6, § 4).

Input is PCM16 WAV, mono or stereo, 8 kHz to 48 kHz, at most ``MAX_AUDIO_SECONDS`` long. It
leaves as float32 mono at 16 kHz, which is what Whisper takes. Resampling is linear with numpy.
"""

import io
import wave

import numpy as np
import soundfile

TARGET_RATE = 16000
MAX_AUDIO_SECONDS = 30
MIN_INPUT_RATE = 8000
MAX_INPUT_RATE = 48000
MAX_CHANNELS = 2
PCM16_SCALE = 32768.0


class InvalidAudioError(Exception):
    """The bytes are not a WAV this voice accepts (PCM16, 1 or 2 channels, 8 to 48 kHz)."""


class AudioTooLongError(Exception):
    """The WAV is valid but longer than ``MAX_AUDIO_SECONDS``."""


def decode_wav(data: bytes) -> np.ndarray:
    """Decode a WAV to float32 mono samples at ``TARGET_RATE``. Raises the two errors above."""
    raw, channels, rate = _read_pcm16(data)
    pcm = np.frombuffer(raw, dtype="<i2")
    if pcm.size == 0 or pcm.size % channels != 0:
        raise InvalidAudioError("the audio data is incomplete")
    mono = pcm.reshape(-1, channels).astype(np.float64).mean(axis=1) / PCM16_SCALE
    return _resample(mono.astype(np.float32), rate, TARGET_RATE)


def encode_wav(samples: np.ndarray, sample_rate: int) -> bytes:
    """Encode float samples in [-1, 1] as a PCM16 WAV, in memory."""
    buffer = io.BytesIO()
    soundfile.write(buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def _read_pcm16(data: bytes) -> tuple[bytes, int, int]:
    """The raw frames, the channel count and the rate of a WAV, after the format checks."""
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            channels = reader.getnchannels()
            rate = reader.getframerate()
            if reader.getsampwidth() != 2:
                raise InvalidAudioError("the audio is not PCM16")
            if not 1 <= channels <= MAX_CHANNELS:
                raise InvalidAudioError("the audio must be mono or stereo")
            if not MIN_INPUT_RATE <= rate <= MAX_INPUT_RATE:
                raise InvalidAudioError("the sample rate is not supported")
            frames = reader.getnframes()
            if frames == 0:
                raise InvalidAudioError("the audio is empty")
            if frames > MAX_AUDIO_SECONDS * rate:
                raise AudioTooLongError("the audio is longer than 30 seconds")
            return reader.readframes(frames), channels, rate
    except (wave.Error, EOFError, ValueError) as exc:
        raise InvalidAudioError("not a WAV file") from exc


def _resample(samples: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate:
        return samples
    count = max(1, round(len(samples) * target_rate / source_rate))
    positions = np.linspace(0, len(samples) - 1, count)
    return np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)
