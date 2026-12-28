"""Throwaway spike: the test of the wake word with the user's voice (plan phase 6B, step 1).

From backend/: uv run python ../tools/spikes/wake/trial.py   (then open http://127.0.0.1:8770/)

The page sends the microphone; this server scores it and leads each test. Time is counted in
samples, not in the page's timers. Only scores and counts are kept, never audio.
"""

import json
import sys
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from detector import BLOCK, RATE, Detector

ROOT = HERE.parents[2]
RESULTS = ROOT / "tools/spikes/results"
SPEECH = RESULTS / "wake_speech.wav"
PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8770
FAST = "--fast" in sys.argv  # short tests, to check this script itself
BLOCK_S = BLOCK / RATE
THRESHOLDS = [0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
SAY, PAUSE = 3.0, 1.2
TESTS = {
    "phrase": {"times": 3 if FAST else 20},
    "over": {"times": 3 if FAST else 10},
    "short": {"seconds": 8 if FAST else 60},
    "self": {"seconds": 8 if FAST else 300},
    "room": {"seconds": 8 if FAST else 1800},
}
TEXTS = [
    "Good morning. You have three meetings today, and the first one starts at nine.",
    "Two of your tasks are overdue. I would start with the statistics report, because it is due first.",
    "There are five important emails. One of them is about your registration, and it needs an answer today.",
    "In the news, the central bank kept its rates, and a new space telescope sent its first pictures.",
    "The service will be closed on Friday, so you may want to finish the paperwork before Thursday.",
]


def make_speech() -> None:
    if SPEECH.exists():
        return
    from kokoro_onnx import Kokoro

    print("Preparing the voice of Jarvis (about 20 s, only once)...", flush=True)
    models = ROOT / "models/kokoro"
    kokoro = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
    parts: list[np.ndarray] = []
    rate = 24_000
    for text in TEXTS:
        samples, rate = kokoro.create(text, voice="am_liam", speed=0.9, lang="en-us")
        parts += [samples, np.zeros(int(rate * 0.4), np.float32)]
    RESULTS.mkdir(exist_ok=True)
    sf.write(SPEECH, np.concatenate(parts), rate)


def activations(scores: list[float], threshold: float) -> int:
    """How many times it would wake: 2 s of silence after each one, as in the plan."""
    count, quiet_until = 0, -1
    for index, score in enumerate(scores):
        if score >= threshold and index >= quiet_until:
            count += 1
            quiet_until = index + int(2 / BLOCK_S)
    return count


def lead(name: str, scores: list[float]) -> Iterator[dict | None]:
    """One step per block. Yields what the page must show, or None."""
    test = TESTS[name]
    if "times" in test:
        peaks: list[float] = []
        for _ in range(int(2 / BLOCK_S)):
            yield None
        for turn in range(1, test["times"] + 1):
            yield {"say": turn, "of": test["times"]}
            start = len(scores)
            for _ in range(int(SAY / BLOCK_S)):
                yield None
            yield {"wait": True, "heard": max(scores[start:]) >= 0.5}
            for _ in range(int(PAUSE / BLOCK_S)):
                yield None
            peaks.append(max(scores[start:]))
        yield {
            "done": True,
            "peaks": [round(p, 3) for p in peaks],
            "hits": {str(t): sum(p >= t for p in peaks) for t in THRESHOLDS},
        }
        return
    total = int(test["seconds"] / BLOCK_S)
    for index in range(total):
        yield {"left": round((total - index) * BLOCK_S)} if index % 12 == 0 else None
    loud = [[round(i * BLOCK_S, 1), round(s, 3)] for i, s in enumerate(scores) if s >= 0.1]
    yield {
        "done": True,
        "wakes": {str(t): activations(scores, t) for t in THRESHOLDS},
        "peak": round(max(scores), 3),
        "above_0.1": loud,
    }


app = FastAPI()
detector = Detector(ROOT / "models/wake")


@app.get("/")
def page() -> FileResponse:
    return FileResponse(HERE / "trial.html", headers={"Cache-Control": "no-store"})


@app.get("/worklet.js")
def worklet() -> FileResponse:
    return FileResponse(HERE / "worklet.js", media_type="text/javascript")


@app.get("/speech.wav")
def speech() -> FileResponse:
    return FileResponse(SPEECH)


@app.websocket("/listen/{name}")
async def listen(ws: WebSocket, name: str, mic: str = "", rate: int = 0) -> None:
    allowed = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
    if ws.headers.get("origin") not in allowed or name not in TESTS:
        await ws.close(code=1008)
        return
    await ws.accept()
    detector.reset()
    scores: list[float] = []
    steps = lead(name, scores)
    spent = loudest = longest_gap = 0.0
    began = last = time.perf_counter()
    hidden_blocks = 0
    try:
        while True:
            data = await ws.receive_bytes()
            now = time.perf_counter()
            longest_gap = max(longest_gap, now - last) if scores else 0.0
            if not scores:
                began = now
            last = now
            missing, elapsed = np.frombuffer(data[1:9], dtype="<u4")
            block = np.frombuffer(data[9:], dtype="<i2")
            if len(block) != BLOCK:
                await ws.close(code=1003)
                return
            hidden_blocks += data[0]
            loudest = max(loudest, float(np.abs(block.astype(np.float32)).max()) / 32768)
            scores.append(detector.score(block))
            spent += time.perf_counter() - now
            message = next(steps, None)
            if message is None:
                continue
            if message.get("done"):
                heard = len(scores) * BLOCK_S
                message |= {
                    "test": name,
                    "mic": mic if mic in ("full", "echo", "raw") else "",
                    "device_rate": rate,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "audio_s": round(heard, 1),
                    "clock_s": round(last - began, 1),
                    "context_s": round(int(elapsed) / 1000, 1),
                    "no_input_s": round(int(missing) / 1000, 1),
                    "longest_gap_s": round(longest_gap, 2),
                    "hidden_s": round(hidden_blocks * BLOCK_S),
                    "microphone_peak": round(loudest, 3),
                    "core_pct": round(100 * spent / heard, 1),
                }
                stamp = datetime.now().strftime("%H%M%S")
                kind = "check" if FAST else "trial"
                path = RESULTS / f"wake_{kind}_{name}_{message['mic']}_{stamp}.json"
                path.write_text(json.dumps(message, indent=1), encoding="utf-8")
            await ws.send_json(message)
            if message.get("done"):
                await ws.close()
                return
    except WebSocketDisconnect:
        return


if __name__ == "__main__":
    make_speech()
    print(f"Ready: open http://127.0.0.1:{PORT}/", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
