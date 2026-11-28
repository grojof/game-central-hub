"""Integration: the installer's verified dependency installation with real pip (spec panel-installer,
scenarios "Intact locked set" and "Hash mismatch"; task 5.7).

The installer function itself (Install-AppDependency in setup/setup-server.ps1, dot-sourced in
Windows PowerShell 5.1) runs against a throwaway venv. These tests need PyPI: they download the
locked wheels once into a temporary pip cache shared by both tests, and ignore the user's pip
configuration, so they never read or write the real pip cache or settings.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
SETUP_SCRIPT = REPO_ROOT / "setup" / "setup-server.ps1"
LOCK = REPO_ROOT / "requirements.txt"
PIN = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)")


@pytest.fixture(scope="module")
def pip_env(tmp_path_factory) -> dict[str, str]:
    env = dict(os.environ)
    env["PIP_CACHE_DIR"] = str(tmp_path_factory.mktemp("pip-cache"))
    env["PIP_CONFIG_FILE"] = os.devnull
    env.pop("GAMEHUB_CONFIG", None)
    return env


def _new_venv(path: Path) -> Path:
    subprocess.run([sys.executable, "-m", "venv", str(path)], check=True, timeout=300)
    return path / "Scripts" / "python.exe"


def _install(venv_python: Path, requirements: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    command = (
        f". '{SETUP_SCRIPT}'; "
        f"Install-AppDependency -VenvPython '{venv_python}' -Requirements '{requirements}'"
    )
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, text=True, timeout=900, env=env,
    )


def _installed(venv_python: Path) -> dict[str, str]:
    out = subprocess.run([str(venv_python), "-m", "pip", "list", "--format=freeze", "--disable-pip-version-check"],
                         capture_output=True, text=True, check=True, timeout=120).stdout
    pins = dict(line.split("==", 1) for line in out.splitlines() if "==" in line)
    pins.pop("pip", None)  # bundled with Python, not part of the lock
    return {name.lower().replace("_", "-"): version for name, version in pins.items()}


def _locked() -> dict[str, str]:
    pins = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        match = PIN.match(line)
        if match:
            pins[match.group(1).lower().replace("_", "-")] = match.group(2)
    return pins


def test_the_installer_installs_exactly_the_locked_set(tmp_path, pip_env):
    # Scenario: Intact locked set
    venv_python = _new_venv(tmp_path / "venv")
    result = _install(venv_python, LOCK, pip_env)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert "Dependencias instaladas y verificadas" in result.stdout
    assert _installed(venv_python) == _locked()


def test_a_dependency_file_without_hashes_is_refused(tmp_path, pip_env):
    # Scenario: Dependency file without hashes. pip turns hash checking on by itself only when some
    # line has a hash; --require-hashes is what stops a fully unhashed file from installing anything.
    unhashed = tmp_path / "requirements.txt"
    unhashed.write_text("idna==3.20\n", encoding="utf-8")
    venv_python = _new_venv(tmp_path / "venv")
    result = _install(venv_python, unhashed, pip_env)
    assert result.returncode != 0
    assert "idna==3.20" in result.stderr
    assert _installed(venv_python) == {}


def test_a_hash_mismatch_stops_the_installer_naming_the_package(tmp_path, pip_env):
    # Scenario: Hash mismatch. Every hash of idna is altered, as if the download had been tampered with.
    lines, in_idna = [], False
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if line.startswith("idna=="):
            in_idna = True
        elif in_idna and line.lstrip().startswith("--hash=sha256:"):
            line = re.sub(r"sha256:[0-9a-f]{8}", "sha256:00000000", line)
        elif in_idna:
            in_idna = False
        lines.append(line)
    tampered = tmp_path / "requirements.txt"
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert tampered.read_text(encoding="utf-8") != LOCK.read_text(encoding="utf-8")

    venv_python = _new_venv(tmp_path / "venv")
    result = _install(venv_python, tampered, pip_env)
    assert result.returncode != 0
    assert "idna==3.20" in result.stderr and "hash" in result.stderr
    assert "Dependencias instaladas y verificadas" not in result.stdout
    assert _installed(venv_python) == {}, "pip must not install anything when a hash does not match"
