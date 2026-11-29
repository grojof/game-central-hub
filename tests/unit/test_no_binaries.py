"""The repository holds no third-party binaries (spec prerequisites-cache "No third-party binaries
in the repository", scenario "Repository contents"). They come from their official sources at
install time, pinned in prerequisites.json."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BINARY_SUFFIXES = {".exe", ".dll", ".msi", ".cab", ".whl", ".pyd", ".zip"}


def _tracked_files() -> list[str]:
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("not a git checkout: nothing tracked to check")
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, check=True)
    return [name for name in out.stdout.decode("utf-8").split("\0") if name]


def test_no_tracked_file_is_a_third_party_binary():
    offenders = [name for name in _tracked_files() if Path(name).suffix.lower() in BINARY_SUFFIXES]
    assert offenders == []


def test_nothing_is_tracked_in_the_old_redist_folder():
    assert [name for name in _tracked_files() if name.startswith("setup/redist/")] == []
