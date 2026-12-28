"""Manual evaluation of the voice with the real models (plan phase 6, feature 1). Not run in CI.

Run it from backend/: ``uv run python scripts/voice_eval.py``

It synthesizes fixed English command phrases with Kokoro (``am_liam``), converts them with the same
code the server uses (``encode_wav`` then ``decode_wav``) and transcribes them with Whisper
``small`` and, if ``models/whisper-small-en/`` exists, with ``small.en``. It prints the word error
rate (WER, approximate) and the latency of each step. Nothing is downloaded unless
``--download-small-en`` is given, which fetches ``Systran/faster-whisper-small.en`` into
``models/whisper-small-en/``. It reads no stdin and writes no audio to disk.
"""

import argparse
import re
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field

from jarvis.settings import REPO_ROOT
from jarvis.voice.audio import decode_wav, encode_wav
from jarvis.voice.engines import KokoroTTS, WhisperSTT
from jarvis.voice.factory import (
    KOKORO_FOLDER,
    KOKORO_MODEL_FILE,
    KOKORO_VOICES_FILE,
    WHISPER_FOLDERS,
    WHISPER_MODEL_FILE,
)

MODELS_DIR = REPO_ROOT / "models"
SMALL_EN_REPO = "Systran/faster-whisper-small.en"
VOICE = "am_liam"
LANG = "en-us"
LANGUAGE = "en"
PHRASES: tuple[str, ...] = (
    "Open my mail for today.",
    "What is on my calendar tomorrow?",
    "Read me the top news headlines.",
    "Mark the report task as finished.",
    "Give me a summary of my day.",
)


@dataclass(frozen=True)
class EngineResult:
    wer: float
    seconds: float
    exact: bool


@dataclass(frozen=True)
class PhraseResult:
    phrase: str
    audio_seconds: float
    synth_seconds: float
    engines: dict[str, EngineResult] = field(default_factory=dict)


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word-level edit distance over the reference length, after lowercasing and dropping
    punctuation and accents. Approximate: it checks the voice, it is not a benchmark."""
    ref = _words(reference)
    hyp = _words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            cost = 0 if ref_word == hyp_word else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1] / len(ref)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument(
        "--download-small-en",
        action="store_true",
        help="download Systran/faster-whisper-small.en into models/whisper-small-en/",
    )
    args = parser.parse_args(argv)

    if args.download_small_en:
        _download_small_en()

    kokoro_model = MODELS_DIR / KOKORO_FOLDER / KOKORO_MODEL_FILE
    kokoro_voices = MODELS_DIR / KOKORO_FOLDER / KOKORO_VOICES_FILE
    small_dir = MODELS_DIR / WHISPER_FOLDERS["small"]
    small_en_dir = MODELS_DIR / WHISPER_FOLDERS["small.en"]
    required = (kokoro_model, kokoro_voices, small_dir / WHISPER_MODEL_FILE)
    if not all(path.is_file() for path in required):
        print("The models are missing in models/. See tools/spikes/README.md.")
        return 2

    from faster_whisper import WhisperModel
    from kokoro_onnx import Kokoro

    print("Loading models...")
    started = time.perf_counter()
    kokoro = KokoroTTS(
        Kokoro(str(kokoro_model), str(kokoro_voices)), voice=VOICE, speed=1.0, lang=LANG
    )
    engines: dict[str, WhisperSTT] = {
        "small": WhisperSTT(
            WhisperModel(str(small_dir), device="cpu", compute_type="int8"), language=LANGUAGE
        )
    }
    if (small_en_dir / WHISPER_MODEL_FILE).is_file():
        engines["small.en"] = WhisperSTT(
            WhisperModel(str(small_en_dir), device="cpu", compute_type="int8"),
            language=LANGUAGE,
        )
    else:
        print("models/whisper-small-en/ is missing: small.en is not evaluated.")
    print(f"Loaded in {time.perf_counter() - started:.2f} s: {', '.join(engines)}")

    results = [_evaluate(phrase, kokoro, engines) for phrase in PHRASES]
    _print_report(results, list(engines))
    return 0


def _evaluate(phrase: str, kokoro: KokoroTTS, engines: dict[str, WhisperSTT]) -> PhraseResult:
    started = time.perf_counter()
    samples, rate = kokoro.synthesize(phrase)
    synth_seconds = time.perf_counter() - started
    pcm16k = decode_wav(encode_wav(samples, rate))
    result = PhraseResult(
        phrase=phrase, audio_seconds=len(samples) / rate, synth_seconds=synth_seconds
    )
    for name, engine in engines.items():
        started = time.perf_counter()
        heard = engine.transcribe(pcm16k)
        result.engines[name] = EngineResult(
            wer=word_error_rate(phrase, heard),
            seconds=time.perf_counter() - started,
            exact=_normal(heard) == _normal(phrase),
        )
    return result


def _print_report(results: list[PhraseResult], names: list[str]) -> None:
    header = f"{'phrase':<34} {'audio s':>7} {'synth s':>7}"
    for name in names:
        header += f" | {name + ' WER':>12} {'s':>6}"
    print(header)
    for result in results:
        line = f"{result.phrase[:34]:<34} {result.audio_seconds:>7.2f} {result.synth_seconds:>7.2f}"
        for name in names:
            engine = result.engines[name]
            line += f" | {engine.wer:>12.2f} {engine.seconds:>6.2f}"
        print(line)
    for name in names:
        rows = [result.engines[name] for result in results]
        mean_wer = sum(row.wer for row in rows) / len(rows)
        mean_seconds = sum(row.seconds for row in rows) / len(rows)
        exact = sum(row.exact for row in rows)
        print(
            f"{name}: mean WER {mean_wer:.3f}, mean latency {mean_seconds:.2f} s, "
            f"exact matches {exact}/{len(rows)}"
        )


def _words(text: str) -> list[str]:
    return _normal(text).split()


def _normal(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^\w\s]", " ", plain).split())


def _download_small_en() -> None:
    from huggingface_hub import snapshot_download

    target = MODELS_DIR / WHISPER_FOLDERS["small.en"]
    print(f"Downloading {SMALL_EN_REPO} to {target} ...")
    snapshot_download(repo_id=SMALL_EN_REPO, local_dir=target)


if __name__ == "__main__":
    raise SystemExit(main())
