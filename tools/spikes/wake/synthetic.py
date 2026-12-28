"""Throwaway spike: checks the detector with Kokoro voices before a person spends time on it.

From backend/: uv run python ../tools/spikes/wake/synthetic.py
"""

import sys
import time
from pathlib import Path

import numpy as np
from kokoro_onnx import Kokoro

sys.path.insert(0, str(Path(__file__).parent))
from detector import BLOCK, RATE, Detector

MODELS = Path(__file__).parents[3] / "models"
VOICES = ["am_liam", "af_heart", "bm_george", "bf_emma"]
WAKE = ["Hey Jarvis.", "Hey Jarvis, what's on my calendar today?"]
OTHER = [
    "Hey Travis, are you coming to the service tonight?",
    "Good morning. You have three meetings today and two overdue tasks.",
    "I can check your calendar, your mail and the news.",
]
SPANISH_WAKE = ["Hey Jarvis."]
SPANISH_OTHER = ["Hoy tengo clase a las ocho y después voy al servicio de jardinería."]


def main() -> None:
    kokoro = Kokoro(str(MODELS / "kokoro/kokoro-v1.0.onnx"), str(MODELS / "kokoro/voices-v1.0.bin"))
    detector = Detector(MODELS / "wake")
    rng = np.random.default_rng(1)
    spent, blocks = 0.0, 0

    def peak(text: str, voice: str, lang: str) -> float:
        nonlocal spent, blocks
        samples, rate = kokoro.create(text, voice=voice, lang=lang)
        count = int(len(samples) * RATE / rate)
        voice16 = np.interp(np.arange(count) * rate / RATE, np.arange(len(samples)), samples)
        audio = np.concatenate([np.zeros(RATE), voice16 * 0.5, np.zeros(RATE)])
        audio = audio + rng.normal(0, 0.002, len(audio))
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
        detector.reset()
        best = 0.0
        for start in range(0, len(pcm) - BLOCK + 1, BLOCK):
            began = time.perf_counter()
            best = max(best, detector.score(pcm[start : start + BLOCK]))
            spent += time.perf_counter() - began
            blocks += 1
        return best

    for title, texts, voices, lang in (
        ("wake, English", WAKE, VOICES, "en-us"),
        ("wake, Spanish voice", SPANISH_WAKE, ["ef_dora", "em_alex"], "es"),
        ("wake, Spanish timbre, English sounds", SPANISH_WAKE, ["ef_dora", "em_alex"], "en-us"),
        ("other, English", OTHER, VOICES[:2], "en-us"),
        ("other, Spanish", SPANISH_OTHER, ["ef_dora", "em_alex"], "es"),
    ):
        print(title)
        for text in texts:
            print("  ", " ".join(f"{v}={peak(text, v, lang):.3f}" for v in voices), "|", text)
    each = 1000 * spent / blocks
    print(f"{each:.2f} ms per 80 ms block = {100 * each / 80:.1f} % of one core")


main()
