"""Persistent timestamped logs for jobs and runs, and their retention (spec game-install-jobs
"Every job has a persistent log", server-lifecycle "Every run has a persistent log")."""

from __future__ import annotations

import os
import re
import time
from datetime import datetime

from core import logfiles

STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2} ")


def test_job_log_path_is_under_the_data_folder(tmp_path):
    assert logfiles.job_log_path(tmp_path, 42) == tmp_path / "jobs" / "42.log"


def test_run_log_path_is_per_server_and_start_time(tmp_path):
    started = datetime(2026, 11, 28, 19, 45, 3)
    assert logfiles.run_log_path(tmp_path, 7, started) == tmp_path / "runs" / "7" / "20261128-194503.log"


def test_every_line_is_timestamped_and_on_disk_at_once(tmp_path):
    path = tmp_path / "jobs" / "1.log"
    log = logfiles.LogWriter(path)
    log.write("Success! App '1007' fully installed.")
    # Flushed line by line: readable before the writer is closed (the panel may stop at any time).
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and STAMP.match(lines[0])
    assert lines[0].endswith(" Success! App '1007' fully installed.")
    log.write("second", source="steamcmd")
    log.close()
    second = path.read_text(encoding="utf-8").splitlines()[1]
    assert STAMP.match(second) and second.endswith(" [steamcmd] second")


def test_text_with_line_breaks_gets_a_timestamp_on_every_line(tmp_path):
    path = tmp_path / "x.log"
    log = logfiles.LogWriter(path)
    log.write("Starting: python -c import sys\nprint('a')\r\nsys.exit(1)", source="panel")
    log.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and all(STAMP.match(line) and "[panel] " in line for line in lines)


def test_a_log_reopened_after_a_restart_keeps_and_extends_its_lines(tmp_path):
    path = tmp_path / "jobs" / "1.log"
    first = logfiles.LogWriter(path)
    first.write("before restart")
    first.close()
    again = logfiles.LogWriter(path)
    again.write("after restart")
    again.close()
    text = path.read_text(encoding="utf-8")
    assert "before restart" in text and "after restart" in text


def test_non_ascii_lines_are_kept(tmp_path):
    path = tmp_path / "x.log"
    log = logfiles.LogWriter(path)
    log.write("[----] Verificando instalación...")
    log.close()
    assert "instalación" in path.read_text(encoding="utf-8")


def test_old_logs_are_removed_and_newer_ones_kept(tmp_path):
    # Scenario: Old logs are removed
    old_job = tmp_path / "jobs" / "1.log"
    new_job = tmp_path / "jobs" / "2.log"
    old_run = tmp_path / "runs" / "7" / "20260101-000000.log"
    other = tmp_path / "jobs" / "notes.txt"
    for path in (old_job, new_job, old_run, other):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    month_ago = time.time() - 31 * 86400
    for path in (old_job, old_run, other):
        os.utime(path, (month_ago, month_ago))
    removed = logfiles.cleanup(tmp_path, days=30)
    assert sorted(p.name for p in removed) == ["1.log", "20260101-000000.log"]
    assert new_job.exists() and other.exists()


def test_cleanup_tolerates_missing_folders(tmp_path):
    assert logfiles.cleanup(tmp_path / "nothing", days=30) == []
