"""WAV in and out of the voice (plan phase 6, feature 1): decoding, limits, resampling, encoding."""

import io
import wave

import numpy as np
import pytest
import soundfile

from jarvis.voice.audio import (
    MAX_AUDIO_SECONDS,
    TARGET_RATE,
    AudioTooLongError,
    InvalidAudioError,
    decode_wav,
    encode_wav,
)


def _wav(seconds: float, *, rate: int = 16000, channels: int = 1, sampwidth: int = 2) -> bytes:
    frames = int(seconds * rate)
    tone = (np.sin(np.linspace(0, 40 * np.pi, frames * channels)) * 8000).astype("<i2")
    raw = ((tone >> 8) + 128).astype(np.uint8).tobytes() if sampwidth == 1 else tone.tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(sampwidth)
        writer.setframerate(rate)
        writer.writeframes(raw)
    return buffer.getvalue()


def test_mono_16k_is_read_as_float_samples_at_16k() -> None:
    samples = decode_wav(_wav(1.0))

    assert samples.dtype == np.float32
    assert samples.ndim == 1
    assert len(samples) == TARGET_RATE
    assert float(np.max(np.abs(samples))) <= 1.0


def test_stereo_48k_becomes_mono_at_16k() -> None:
    samples = decode_wav(_wav(2.0, rate=48000, channels=2))

    assert samples.ndim == 1
    assert len(samples) == 2 * TARGET_RATE


def test_thirty_seconds_is_the_limit_and_is_accepted() -> None:
    assert len(decode_wav(_wav(MAX_AUDIO_SECONDS))) == MAX_AUDIO_SECONDS * TARGET_RATE


def test_more_than_thirty_seconds_is_too_long() -> None:
    with pytest.raises(AudioTooLongError):
        decode_wav(_wav(31.0))


@pytest.mark.parametrize("data", [b"", b"not a wav file at all", b"RIFF\x00\x00\x00\x00WAVE"])
def test_bytes_that_are_not_wav_are_invalid(data: bytes) -> None:
    with pytest.raises(InvalidAudioError):
        decode_wav(data)


def test_eight_bit_audio_is_invalid() -> None:
    with pytest.raises(InvalidAudioError):
        decode_wav(_wav(0.5, sampwidth=1))


def test_three_channels_are_invalid() -> None:
    with pytest.raises(InvalidAudioError):
        decode_wav(_wav(0.5, channels=3))


def test_an_unsupported_rate_is_invalid() -> None:
    with pytest.raises(InvalidAudioError):
        decode_wav(_wav(0.5, rate=4000))


def test_encode_writes_a_pcm16_riff_wav_that_reads_back() -> None:
    samples = np.zeros(12000, dtype=np.float32)

    data = encode_wav(samples, 24000)

    assert data[:4] == b"RIFF"
    assert data[8:12] == b"WAVE"
    info = soundfile.info(io.BytesIO(data))
    assert info.samplerate == 24000
    assert info.subtype == "PCM_16"
    assert info.duration == pytest.approx(0.5)
