"""Application logging set-up.

Uvicorn configures only its own loggers; without this, INFO messages from PakFind
(access log, development e-mails, delivery retries) were silently dropped.
"""

import logging
import sys

from app.core.config import settings

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    for name in ("pakfind", "app"):
        logger = logging.getLogger(name)
        logger.setLevel(level)
        if not any(getattr(h, "_pakfind", False) for h in logger.handlers):
            handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(logging.Formatter(_FORMAT))
            handler._pakfind = True  # type: ignore[attr-defined]
            logger.addHandler(handler)
        logger.propagate = False
