from importlib.metadata import version

import jarvis


def test_version_string_is_0_0_1() -> None:
    assert jarvis.__version__ == "0.0.1"


def test_installed_metadata_matches_package_version() -> None:
    assert version("jarvis") == jarvis.__version__
