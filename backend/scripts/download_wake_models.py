"""Downloads the wake word models into ``models/wake/`` and checks each file (plan 6B, D-125).

The three files come from openWakeWord v0.5.1 (``melspectrogram``, ``embedding_model`` and
``hey_jarvis_v0.1``). Each one is kept only if its size and SHA-256 match the table below; a file
that does not match is never left in the folder. The models are CC BY-NC-SA 4.0, for non-commercial
use only, and they are not committed (see ``scripts/README.md``).

From ``backend/``: ``uv run python scripts/download_wake_models.py [--models-dir <folder>]``.
Exit code 0 when the three files are in place, 1 when one could not be downloaded or checked.
"""

import argparse
import hashlib
import http.client
import os
import sys
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

BASE_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
WAKE_FOLDER = "wake"
USER_AGENT = "jarvis-model-download"
TIMEOUT_SECONDS = 60
MAX_REDIRECTS = 5
MAX_BYTES = 8 * 1024 * 1024
REDIRECTS = frozenset({301, 302, 303, 307, 308})
CHUNK_BYTES = 1 << 16
REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class WakeModel:
    name: str
    size: int
    sha256: str


WAKE_MODELS: tuple[WakeModel, ...] = (
    WakeModel(
        "melspectrogram.onnx",
        1_087_958,
        "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    ),
    WakeModel(
        "embedding_model.onnx",
        1_326_578,
        "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    ),
    WakeModel(
        "hey_jarvis_v0.1.onnx",
        1_271_370,
        "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
    ),
)


class DownloadError(Exception):
    """A file could not be downloaded or does not match its size and hash (the name is safe)."""


def url_of(model: WakeModel) -> str:
    return BASE_URL + model.name


def matches(content: bytes, model: WakeModel) -> bool:
    return len(content) == model.size and hashlib.sha256(content).hexdigest() == model.sha256


def is_verified(path: Path, model: WakeModel) -> bool:
    """A file in place with the right size and hash. Read in chunks, so memory stays small."""
    if not path.is_file() or path.stat().st_size != model.size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest() == model.sha256


def fetch_url(url: str) -> bytes:
    """The file at an https URL, following GitHub's redirects. Only https is ever spoken."""
    for _ in range(MAX_REDIRECTS + 1):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise DownloadError("only https downloads are allowed")
        target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        connection = http.client.HTTPSConnection(
            parts.hostname, parts.port, timeout=TIMEOUT_SECONDS
        )
        try:
            connection.request("GET", target, headers={"User-Agent": USER_AGENT})
            response = connection.getresponse()
            if response.status in REDIRECTS:
                location = response.getheader("Location")
                if not location:
                    raise DownloadError("a redirect without a location")
                url = urllib.parse.urljoin(url, location)
                continue
            if response.status != 200:
                raise DownloadError(f"the server answered {response.status}")
            content = response.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise DownloadError("the file is larger than expected")
            return content
        finally:
            connection.close()
    raise DownloadError("too many redirects")


def install(
    model: WakeModel,
    folder: Path,
    *,
    fetch: Callable[[str], bytes] = fetch_url,
) -> str:
    """Puts one model in ``folder``. Returns ``kept`` or ``downloaded``; raises DownloadError."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / model.name
    if is_verified(target, model):
        return "kept"
    try:
        content = fetch(url_of(model))
    except (OSError, http.client.HTTPException) as exc:
        raise DownloadError(f"{model.name}: download failed ({type(exc).__name__})") from None
    if not matches(content, model):
        raise DownloadError(f"{model.name}: the size or the SHA-256 does not match")
    partial = folder / (model.name + ".part")
    try:
        partial.write_bytes(content)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return "downloaded"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Download and check the wake word models.")
    parser.add_argument("--models-dir", type=Path, default=REPO_ROOT / "models")
    args = parser.parse_args(argv)
    folder: Path = args.models_dir / WAKE_FOLDER
    status = 0
    for model in WAKE_MODELS:
        try:
            print(f"{model.name}: {install(model, folder)}")
        except DownloadError as exc:
            print(f"error: {exc}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
