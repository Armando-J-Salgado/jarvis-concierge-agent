"""``uv run python -m jarvis``: starts the local server on ``127.0.0.1`` (D-046).

A configuration error prints its message and exits with code 1. The token is never printed;
only the path of the file that holds it. uvicorn's own log lines (the WebSocket URL carries the
token) go through a filter that blanks the token, and its access log is off.
"""

import logging
import sys

import uvicorn

from jarvis.api.app import create_app
from jarvis.api.security import RedactTokenFilter, token_path
from jarvis.config.loader import load_profile_config
from jarvis.logging_setup import setup_logging
from jarvis.settings import ConfigError, load_settings

UVICORN_ERROR_LOGGER = "uvicorn.error"


def _redact_uvicorn_lines() -> None:
    """Send uvicorn's messages to stderr through the token filter, and nowhere else."""
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(RedactTokenFilter())
    handler.setFormatter(logging.Formatter("%(levelname)s:     %(message)s"))
    logger = logging.getLogger(UVICORN_ERROR_LOGGER)
    for previous in list(logger.handlers):
        logger.removeHandler(previous)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def main() -> int:
    try:
        settings = load_settings()
        load_profile_config(settings.config_dir / settings.env, settings.env)
    except ConfigError as exc:
        print(f"Jarvis cannot start: {exc}", file=sys.stderr)
        return 1

    setup_logging(settings.data_dir)
    _redact_uvicorn_lines()
    print(f"Jarvis is running at http://{settings.host}:{settings.port}", flush=True)
    print(f"The session token is written to: {token_path(settings.data_dir)}", flush=True)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        access_log=False,
        log_config=None,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
