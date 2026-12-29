"""``scripts/download_wake_models.py``: the three files are checked by size and SHA-256 before they
are kept, a bad download is removed, and the table matches tools/spikes/README.md § wake. No
network: the tests give the script a fetch function."""

import hashlib
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "download_wake_models.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("download_wake_models", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


download = _load()


def _model(content: bytes, name: str = "tiny.onnx") -> Any:
    return download.WakeModel(
        name=name,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )


def test_the_table_matches_the_spike_readme() -> None:
    table = {model.name: (model.size, model.sha256) for model in download.WAKE_MODELS}

    assert table == {
        "melspectrogram.onnx": (
            1_087_958,
            "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
        ),
        "embedding_model.onnx": (
            1_326_578,
            "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
        ),
        "hey_jarvis_v0.1.onnx": (
            1_271_370,
            "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
        ),
    }
    assert download.BASE_URL == "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"


def test_a_file_is_good_only_with_the_right_size_and_hash(tmp_path: Path) -> None:
    content = b"model bytes"
    model = _model(content)
    path = tmp_path / "tiny.onnx"

    path.write_bytes(content)
    assert download.is_verified(path, model)

    path.write_bytes(content + b"x")
    assert not download.is_verified(path, model)

    path.write_bytes(b"x" * len(content))
    assert not download.is_verified(path, model)


def test_a_missing_file_is_not_verified(tmp_path: Path) -> None:
    assert not download.is_verified(tmp_path / "absent.onnx", _model(b"abc"))


def test_install_writes_a_verified_file_and_leaves_no_partial(tmp_path: Path) -> None:
    content = b"fresh model"
    model = _model(content)

    download.install(model, tmp_path, fetch=lambda url: content)

    assert (tmp_path / "tiny.onnx").read_bytes() == content
    assert not list(tmp_path.glob("*.part"))


def test_install_keeps_a_good_file_without_fetching(tmp_path: Path) -> None:
    content = b"already here"
    model = _model(content)
    (tmp_path / "tiny.onnx").write_bytes(content)

    def must_not_fetch(url: str) -> bytes:
        raise AssertionError("a verified file is not downloaded again")

    download.install(model, tmp_path, fetch=must_not_fetch)


def test_a_bad_download_is_refused_and_removed(tmp_path: Path) -> None:
    model = _model(b"the real model")

    with pytest.raises(download.DownloadError):
        download.install(model, tmp_path, fetch=lambda url: b"tampered")

    assert not (tmp_path / "tiny.onnx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_the_url_is_the_base_plus_the_file_name() -> None:
    model = download.WAKE_MODELS[0]

    assert download.url_of(model) == download.BASE_URL + model.name
