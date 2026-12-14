# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["faster-whisper", "kokoro-onnx", "soundfile", "av<19"]  # faster-whisper 1.2.1 passes metadata_errors, removed in PyAV 19
# ///
"""Voice spike (phase 0): can Whisper (hear) and Kokoro (speak) run on CPU, Python 3.12, no PyTorch?

Steps (plan PHASE_0 §8):
1. Download to models/ if missing: Whisper small (CTranslate2) and Kokoro ONNX + voices.
2. Synthesize the Spanish phrase with voice ef_dora (lang="es") -> tools/spikes/results/tts.wav
3. Transcribe that wav with faster-whisper (language="es", int8, CPU).
4. Write metrics to tools/spikes/results/voice.json and print them.

Throwaway code: not production, no linters. Run from tools/spikes/voice/ with:
    uv run --python 3.12 voice_probe.py
"""

from __future__ import annotations

import difflib
import json
import os
import platform
import re
import sys
import time
import unicodedata
import urllib.request
from importlib import metadata
from pathlib import Path
from typing import Any

SPIKE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SPIKE_DIR.parents[2]  # tools/spikes/voice -> repo root
MODELS_DIR = REPO_ROOT / "models"
WHISPER_DIR = MODELS_DIR / "whisper-small"
KOKORO_DIR = MODELS_DIR / "kokoro"
RESULTS_DIR = REPO_ROOT / "tools" / "spikes" / "results"

WHISPER_REPO = "Systran/faster-whisper-small"
KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
KOKORO_FILES = {
    "kokoro-v1.0.onnx": f"{KOKORO_RELEASE}/kokoro-v1.0.onnx",
    "voices-v1.0.bin": f"{KOKORO_RELEASE}/voices-v1.0.bin",
}
VOICE = "ef_dora"
LANG = "es"
PHRASE = "Buenos días. Hoy tienes tres reuniones y dos pagos pendientes."
TRACKED_PACKAGES = ("torch", "onnxruntime", "ctranslate2", "faster-whisper", "kokoro-onnx")

sys.stdout.reconfigure(encoding="utf-8")


def timed(fn: Any, *args: Any, **kwargs: Any) -> tuple[Any, float]:
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  downloading {url}")
    with urllib.request.urlopen(url) as resp, tmp.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    tmp.replace(dest)


def ensure_models() -> None:
    if not (WHISPER_DIR / "model.bin").exists():
        print("Downloading Whisper small (CTranslate2)...")
        from huggingface_hub import snapshot_download

        snapshot_download(repo_id=WHISPER_REPO, local_dir=WHISPER_DIR)
    for name, url in KOKORO_FILES.items():
        if not (KOKORO_DIR / name).exists():
            print(f"Downloading Kokoro {name}...")
            download_file(url, KOKORO_DIR / name)


def dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    no_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    no_punct = re.sub(r"[^\w\s]", " ", no_accents)
    return " ".join(no_punct.split())


def installed_packages() -> dict[str, str]:
    found: dict[str, str] = {}
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name and name.lower() in TRACKED_PACKAGES:
            found[name.lower()] = dist.version
    return found


def main() -> None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("Note: ANTHROPIC_API_KEY is set; this spike does not use it.")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ensure_models()

    from faster_whisper import WhisperModel
    from kokoro_onnx import Kokoro
    import soundfile as sf

    metrics: dict[str, Any] = {}
    kokoro_model = KOKORO_DIR / "kokoro-v1.0.onnx"
    kokoro_voices = KOKORO_DIR / "voices-v1.0.bin"

    # Cold load: first load in this process.
    print("Loading models (cold)...")
    kokoro, t_kokoro_cold = timed(Kokoro, str(kokoro_model), str(kokoro_voices))
    whisper, t_whisper_cold = timed(WhisperModel, str(WHISPER_DIR), device="cpu", compute_type="int8")
    metrics["load_seconds_cold"] = {"kokoro": t_kokoro_cold, "whisper": t_whisper_cold}

    # Synthesis.
    print("Synthesizing...")
    (samples, sample_rate), t_synth = timed(kokoro.create, PHRASE, voice=VOICE, speed=1.0, lang=LANG)
    audio_seconds = len(samples) / sample_rate
    tts_path = RESULTS_DIR / "tts.wav"
    sf.write(str(tts_path), samples, sample_rate)
    metrics["synthesis"] = {
        "seconds": t_synth,
        "audio_seconds": audio_seconds,
        "ratio_synth_over_audio": t_synth / audio_seconds,
        "sample_rate": sample_rate,
        "voice": VOICE,
        "lang": LANG,
    }

    # Transcription (generator: consume it inside the timed call).
    print("Transcribing...")

    def transcribe(model: Any, path: Path) -> str:
        segments, _info = model.transcribe(str(path), language=LANG)
        return " ".join(seg.text.strip() for seg in segments)

    text, t_transcribe = timed(transcribe, whisper, tts_path)
    expected_norm = normalize(PHRASE)
    got_norm = normalize(text)
    metrics["transcription"] = {
        "seconds": t_transcribe,
        "audio_seconds": audio_seconds,
        "text": text,
        "expected": PHRASE,
        "match": expected_norm == got_norm,
        "similarity": difflib.SequenceMatcher(None, expected_norm, got_norm).ratio(),
        "normalized_expected": expected_norm,
        "normalized_got": got_norm,
    }

    # Warm run: reload both models and repeat synthesis + transcription in the same process.
    print("Warm run...")
    kokoro_w, t_kokoro_warm = timed(Kokoro, str(kokoro_model), str(kokoro_voices))
    whisper_w, t_whisper_warm = timed(WhisperModel, str(WHISPER_DIR), device="cpu", compute_type="int8")
    (_s2, _r2), t_synth_warm = timed(kokoro_w.create, PHRASE, voice=VOICE, speed=1.0, lang=LANG)
    text_w, t_transcribe_warm = timed(transcribe, whisper_w, tts_path)
    metrics["warm"] = {
        "load_seconds": {"kokoro": t_kokoro_warm, "whisper": t_whisper_warm},
        "synthesis_seconds": t_synth_warm,
        "transcription_seconds": t_transcribe_warm,
        "text": text_w,
    }

    # Environment, disk and dependencies.
    packages = installed_packages()
    venv_dir = Path(sys.prefix)
    metrics["environment"] = {
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "uv_env_path": str(venv_dir),
        "uv_env_bytes": dir_size(venv_dir),
        "models_bytes": dir_size(MODELS_DIR),
        "models_dir": str(MODELS_DIR),
        "packages": packages,
        "torch_installed": "torch" in packages,
    }

    out = RESULTS_DIR / "voice.json"
    out.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    print(f"\nWrote {out}")
    print(f"Wrote {tts_path}")


if __name__ == "__main__":
    main()
