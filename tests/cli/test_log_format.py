"""Every line the panel writes to its own log starts with the date and time
(spec server-lifecycle "Panel log lines have timestamps", task 8.5)."""

from __future__ import annotations

import re
import subprocess
import sys

STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4} ")


def _first_line(app_copy, code: str) -> str:
    result = subprocess.run([sys.executable, "-c", code], cwd=app_copy, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stderr.strip().splitlines()[0]


def test_the_panel_log_lines_start_with_date_and_time(app_copy):
    # Scenario: Service log (main.py configures logging when the service imports it)
    line = _first_line(app_copy, "import logging, main; logging.getLogger('main').info('hello from the panel')")
    assert STAMP.match(line), line
    assert line.endswith("INFO main hello from the panel")


def test_manage_py_uses_the_same_format(app_copy):
    line = _first_line(app_copy, "import logging, manage; manage.configure_logging(); "
                                 "logging.getLogger('manage').warning('hello from the CLI')")
    assert STAMP.match(line), line
    assert line.endswith("WARNING manage hello from the CLI")
