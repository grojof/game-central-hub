"""Integration: the installer builds the private Python runtime with real pip (spec panel-installer
"Verified dependency installation", scenarios "Intact locked set", "Dependency file without hashes",
"Hash mismatch"; "The runtime matches the pinned Python and lock", scenario "Building the new runtime
fails"; design D3, D4 of change prerequisites-cache).

The installer's own functions (setup/prerequisites.ps1 and New-PythonRuntime in
setup/setup-server.ps1, dot-sourced in Windows PowerShell 5.1) run against a temporary installation
folder. These tests need the network once: the module fixture downloads the pinned embeddable Python
and pip (checked against prerequisites.json) and fills a wheelhouse from PyPI (checked against the
lock's hashes); every build then installs from that wheelhouse with --no-index. The user's pip
configuration is ignored and no real cache or path is touched.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
SETUP_SCRIPT = REPO_ROOT / "setup" / "setup-server.ps1"
MANIFEST = REPO_ROOT / "prerequisites.json"
LOCK = REPO_ROOT / "requirements.txt"
PIN = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)")


def _powershell(command: str, env: dict[str, str], timeout: int = 900) -> subprocess.CompletedProcess[str]:
    script = f"$ErrorActionPreference = 'Stop'; . '{SETUP_SCRIPT}'; {command}"
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=timeout, env=env,
    )


@pytest.fixture(scope="module")
def prepared(tmp_path_factory) -> dict:
    """The pinned Python and pip, verified, and a wheelhouse of the lock, in a temporary cache."""
    env = dict(os.environ)
    env["PIP_CACHE_DIR"] = str(tmp_path_factory.mktemp("pip-cache"))
    env["PIP_CONFIG_FILE"] = os.devnull
    env.pop("GAMEHUB_CONFIG", None)
    cache = tmp_path_factory.mktemp("prereq-cache")
    tool = tmp_path_factory.mktemp("tool") / "python"
    result = _powershell(
        f"$m = Read-PrerequisiteManifest -Path '{MANIFEST}'; "
        f"$py = Get-Prerequisite -Entry (Get-ManifestEntry -Manifest $m -Id 'python') -CacheRoot '{cache}'; "
        f"$pip = Get-Prerequisite -Entry (Get-ManifestEntry -Manifest $m -Id 'pip') -CacheRoot '{cache}'; "
        f"$tool = New-ToolPython -Zip $py -Folder '{tool}'; "
        f"Get-Wheelhouse -Python $tool -PipWheel $pip -Requirements '{LOCK}' -WheelDir '{cache / 'wheels'}' | Out-Null; "
        "Write-Output ('ZIP=' + $py); Write-Output ('PIP=' + $pip)", env)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if line[:4] in ("ZIP=", "PIP="))
    return {"env": env, "zip": values["ZIP"], "pip": values["PIP"], "wheels": str(cache / "wheels")}


def _build(root: Path, requirements: Path, prepared: dict) -> subprocess.CompletedProcess[str]:
    app = root / "app"
    app.mkdir(parents=True, exist_ok=True)
    return _powershell(
        f"$m = Read-PrerequisiteManifest -Path '{MANIFEST}'; "
        f"New-PythonRuntime -InstallRoot '{root}' -PythonZip '{prepared['zip']}' -PipWheel '{prepared['pip']}' "
        f"-WheelDir '{prepared['wheels']}' -Requirements '{requirements}' -AppDir '{app}' "
        "-PythonEntry (Get-ManifestEntry -Manifest $m -Id 'python')", prepared["env"])


def _installed(runtime: Path, pip_wheel: str) -> dict[str, str]:
    out = subprocess.run([str(runtime / "python.exe"), str(Path(pip_wheel) / "pip"), "list", "--path",
                          str(runtime / "Lib" / "site-packages"), "--format=json", "--disable-pip-version-check"],
                         capture_output=True, text=True, check=True, timeout=120).stdout
    return {item["name"].lower().replace("_", "-"): item["version"] for item in json.loads(out)}


def _locked() -> dict[str, str]:
    pins = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        match = PIN.match(line)
        if match:
            pins[match.group(1).lower().replace("_", "-")] = match.group(2)
    return pins


def test_the_runtime_holds_exactly_the_locked_set(tmp_path, prepared):
    # Scenario: Intact locked set
    result = _build(tmp_path, LOCK, prepared)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    runtime = tmp_path / "python.new"
    assert _installed(runtime, prepared["pip"]) == _locked()
    record = json.loads((runtime / "runtime.json").read_text(encoding="ascii"))
    assert record["python_version"] == "3.14.10"
    check = subprocess.run([str(runtime / "python.exe"), "-c", "import sys, fastapi, yaml; print(sys.flags.isolated)"],
                           capture_output=True, text=True, timeout=60)
    assert check.returncode == 0 and check.stdout.strip() == "1", check.stderr


def test_a_dependency_file_without_hashes_is_refused(tmp_path, prepared):
    # Scenario: Dependency file without hashes. --require-hashes is what stops a fully unhashed file.
    unhashed = tmp_path / "requirements.txt"
    unhashed.write_text("idna==3.20\n", encoding="utf-8")
    result = _build(tmp_path / "root", unhashed, prepared)
    assert result.returncode != 0
    assert "no hash for idna==3.20" in result.stderr
    assert not (tmp_path / "root" / "python.new").exists(), "a failed build leaves nothing behind"


def test_a_hash_mismatch_stops_the_build_naming_the_package(tmp_path, prepared):
    # Scenario: Hash mismatch. Every hash of idna is altered, as if the wheel had been tampered with.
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

    root = tmp_path / "root"
    (root / "python").mkdir(parents=True)
    (root / "python" / "marker.txt").write_text("current runtime", encoding="ascii")
    result = _build(root, tampered, prepared)
    assert result.returncode != 0
    assert "idna==3.20 does not match its hash" in result.stderr
    assert not (root / "python.new").exists()
    assert (root / "python" / "marker.txt").read_text(encoding="ascii") == "current runtime"
