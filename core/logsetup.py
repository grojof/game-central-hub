"""Logging format shared by the panel and manage.py: every line starts with the local date and time
(spec server-lifecycle "Panel log lines have timestamps"), so it can be matched with job and run logs.
"""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def configure(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format=FORMAT, datefmt=DATE_FORMAT, force=True)
