"""Test fixtures shared by every layer.

Isolation rules (see openspec/config.yaml): every test gets its own temporary configuration,
database and folders; the repository's config.yaml is never read or written; no network.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import os
import shutil
import socket
import stat
import sys
from pathlib import Path

import pytest
import yaml

from tests.helpers import ADMIN_PASSWORD, secure_admin

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_CONFIG = REPO_ROOT / "config.yaml"

_repo_config_hash: str | None = None


def _hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def pytest_sessionstart(session: pytest.Session) -> None:
    global _repo_config_hash
    _repo_config_hash = _hash(REPO_CONFIG)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Fail the run if any test modified the repository's config.yaml."""
    if _hash(REPO_CONFIG) != _repo_config_hash:
        session.config.get_terminal_writer().line(
            "ERROR: the repository config.yaml was modified during the test run; "
            "tests must use the config_file fixture.",
            red=True,
        )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(scope="session", autouse=True)
def repo_config_read_only():
    """Make the repository config.yaml read-only for the whole run.

    Barrier that does not depend on the code under test being right: even a test written before
    the implementation (TDD red phase) cannot modify the real configuration.
    """
    if not REPO_CONFIG.exists():
        yield
        return
    original_mode = REPO_CONFIG.stat().st_mode
    os.chmod(REPO_CONFIG, stat.S_IREAD)
    try:
        yield
    finally:
        os.chmod(REPO_CONFIG, original_mode | stat.S_IWRITE)


@pytest.fixture(autouse=True)
def repo_config_unchanged():
    """Fail the offending test immediately if the repository config.yaml changed."""
    before = _hash(REPO_CONFIG)
    yield
    assert _hash(REPO_CONFIG) == before, "this test modified the repository config.yaml"


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never inherit a GAMEHUB_CONFIG from the developer's environment, and run the panel without
    its automatic restart and nightly maintenance (main.UNATTENDED_ENV): tests that want them turn
    them on."""
    monkeypatch.delenv("GAMEHUB_CONFIG", raising=False)
    monkeypatch.setenv("GAMEHUB_UNATTENDED", "0")


@pytest.fixture
def config_data(tmp_path: Path) -> dict:
    """A complete configuration whose paths all live under the test's temporary folder."""
    return {
        "app": {
            "host": "127.0.0.1",
            "port": 9099,
            "secret_key": "test-secret-key",
            "session_expire_hours": 1,
            "default_admin_username": "admin",
            "default_admin_password": "test-admin-password",
            # Tests that exercise the firewall turn it on and use the firewall_calls fixture.
            "manage_firewall": False,
        },
        "paths": {
            "steamcmd": str(tmp_path / "steamcmd"),
            "steamcmd_auto_detect": False,
            "servers_base": str(tmp_path / "gameservers"),
            "backups": str(tmp_path / "gameservers" / "backups"),
            "data": str(tmp_path / "data"),
        },
        "steamcmd": {"common_paths": []},
    }


@pytest.fixture
def config_file(isolated_env: None, config_data: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write ``config_data`` to a temporary config.yaml and point GAMEHUB_CONFIG at it."""
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("GAMEHUB_CONFIG", str(path))
    return path


@pytest.fixture
def db(config_data: dict, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Initialise the SQLite schema in the temporary data folder and return the database path."""
    import database

    monkeypatch.setattr(database, "_db_path", database._db_path)  # restored after the test
    path = Path(config_data["paths"]["data"]) / "hub.db"
    asyncio.run(database.init_db(str(path)))
    return path


@pytest.fixture(autouse=True)
def guard_real_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail before touching disk if any code opens a database outside the test folder.

    Applies to every test (app, CLI, unit). Permanent safety net: whatever the configuration
    wiring does, a test can never create or open the operator's real database
    (e.g. C:\\gamehub\\data\\hub.db).
    """
    import database

    real_init_db = database.init_db

    async def guarded_init_db(path: str):
        if not Path(path).resolve().is_relative_to(tmp_path.resolve()):
            pytest.fail(f"The app tried to open a database outside the test folder: {path}")
        return await real_init_db(path)

    monkeypatch.setattr(database, "init_db", guarded_init_db)
    monkeypatch.setattr(database, "_db_path", database._db_path)  # restored after the test


RUNTIME_ITEMS = ("main.py", "run.py", "manage.py", "database.py", "auth_utils.py", "prerequisites.json",
                 "core", "routers", "drivers", "templates", "static", "migrations", "locales")


@pytest.fixture(scope="session")
def app_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A throwaway copy of the application's runtime files, without any config.yaml.

    Tests that start the real entry points as subprocesses (run.py, manage.py) run this copy, so
    by construction they cannot reach the repository's configuration or data.
    """
    target = tmp_path_factory.mktemp("app-copy")
    for name in RUNTIME_ITEMS:
        source = REPO_ROOT / name
        if source.is_dir():
            shutil.copytree(source, target / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(source, target / name)
    return target


@pytest.fixture
def app_client(config_file: Path, guard_real_paths: None):
    """The real FastAPI app (lifespan included) running on the temporary configuration."""
    from fastapi.testclient import TestClient

    import main

    with TestClient(main.app) as client:
        secure_admin()      # a real password, so the panel does not ask for the mandatory change
        yield client


@pytest.fixture
def logged_in_client(app_client, config_data: dict):
    """``app_client`` with an authenticated admin session cookie."""
    response = app_client.post(
        "/login",
        data={"username": config_data["app"]["default_admin_username"],
              "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return app_client


@pytest.fixture(autouse=True)
def fresh_login_limiter(monkeypatch):
    """Failed logins counted by one test never lock another (the limiter lives in memory)."""
    import auth_utils

    monkeypatch.setattr(auth_utils, "login_limiter", auth_utils.LoginLimiter())


@pytest.fixture(autouse=True)
def reset_runtime():
    """Leave no game/installer processes or in-memory install state behind after a test."""
    yield
    runs_module = sys.modules.get("core.game_runs")
    if runs_module is not None:
        runs_module.reset()  # detached games are not our children: kill them explicitly
    servers_module = sys.modules.get("routers.servers")
    if servers_module is not None:
        for task in list(servers_module._job_tasks):   # install jobs still running in a thread
            task.cancel()


# The panel only reaches the internet when the operator presses Detect (spec server-connection "No
# call without the button"); tests never do. Any connection that leaves this machine fails the test.
# Loopback is the panel under test; a UDP "connect" to TEST-NET-1 sends nothing (it is how
# core.connection finds the default-route address).
_ROUTE_PROBE = ipaddress.ip_network("192.0.2.0/24")
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _check_destination(sock: socket.socket, address) -> None:
    if sock.family not in (socket.AF_INET, socket.AF_INET6):
        return
    host = address[0] if isinstance(address, tuple) else address
    if host == "localhost":
        return
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise AssertionError(f"Test made an outgoing connection to {host!r}") from None
    if ip.is_loopback or (sock.type == socket.SOCK_DGRAM and ip in _ROUTE_PROBE):
        return
    raise AssertionError(f"Test made an outgoing connection to {host}")


@pytest.fixture(autouse=True)
def no_outgoing_connections(monkeypatch):
    def connect(self, address):
        _check_destination(self, address)
        return _real_connect(self, address)

    def connect_ex(self, address):
        _check_destination(self, address)
        return _real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


# ── Windows Firewall barrier (core/firewall.py, change game-firewall-and-repair D1) ───────────
# The panel changes the firewall only through firewall.RUNNER. No test may reach the real one: on a
# CI runner (an administrator) it would create or delete real rules.

class FakeFirewall:
    """Records netsh commands and answers an exit code per verb (add, delete, show)."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.codes = {"add": 0, "delete": 0, "show": 1}     # show 1 = no such rule
        self.fail_with = None

    def __call__(self, args: list[str]) -> int:
        self.commands.append(list(args))
        if self.fail_with is not None:
            return self.fail_with(args)
        return self.codes[args[3]]


@pytest.fixture(autouse=True)
def no_firewall_changes(monkeypatch):
    from core import firewall

    def refuse(args):
        raise AssertionError(f"Test reached the real firewall: {args}")

    monkeypatch.setattr(firewall, "RUNNER", refuse)


@pytest.fixture
def firewall_calls(monkeypatch, no_firewall_changes) -> FakeFirewall:
    from core import firewall

    fake = FakeFirewall()
    monkeypatch.setattr(firewall, "RUNNER", fake)
    return fake


# ── Console close request barrier (core/console_signal.py, change unattended-servers D1) ──────
# A test may send Ctrl+Break only to its own test games (Python processes), never to anything
# else running on the machine.

@pytest.fixture(autouse=True)
def console_signal_only_to_test_games(monkeypatch):
    import psutil

    from core import console_signal

    real = console_signal.RUNNER
    allowed = {os.path.normcase(os.path.realpath(p)) for p in
               (sys.executable, getattr(sys, "_base_executable", sys.executable)) if p}

    def guarded(args, **kwargs):
        pid = int(args[-1])
        try:
            exe = os.path.normcase(os.path.realpath(psutil.Process(pid).exe()))
        except psutil.Error:
            exe = None
        if exe not in allowed:
            raise AssertionError(f"Test sent a close request to a process that is not a test game: {pid} ({exe})")
        return real(args, **kwargs)

    monkeypatch.setattr(console_signal, "RUNNER", guarded)


# ── GitHub barrier (core/updates.py, change panel-updates D3) ─────────────────────────────────
# The panel reaches GitHub only through updates.OPEN. No test may reach the real one; tests that
# need answers use the fake_github fixture (tests/fakes/fake_github.py, a recorded real answer).

@pytest.fixture(autouse=True)
def no_github(monkeypatch):
    from core import updates

    def refuse(url, headers, timeout):
        raise AssertionError(f"Test reached the real GitHub: {url}")

    monkeypatch.setattr(updates, "OPEN", refuse)


@pytest.fixture
def fake_github(monkeypatch, no_github):
    from core import updates
    from tests.fakes.fake_github import FakeGitHub

    fake = FakeGitHub()
    monkeypatch.setattr(updates, "OPEN", fake)
    return fake


# ── Panel update barrier (core/updates.py, change panel-updates D5) ───────────────────────────
# An update copies the panel's folder and starts an updater that stops the service. No test may
# start the real updater, and the folder an update would copy is a test folder, never the
# repository; tests that need them set their own.

@pytest.fixture(autouse=True)
def no_real_update(monkeypatch, tmp_path):
    from core import updates

    def refuse(command, cwd, console_log):
        raise AssertionError(f"Test started the real updater: {command}")

    monkeypatch.setattr(updates, "LAUNCH", refuse)
    monkeypatch.setattr(updates, "APP_DIR", tmp_path / "no-app-in-tests" / "app")


# ── Disk space (core/disk.py, change game-updates-and-disk D6) ────────────────────────────────
# No test depends on the free space of the machine it runs on: every drive reports plenty unless
# a test sets its own sizes (monkeypatch disk.USAGE).

@pytest.fixture(autouse=True)
def ample_disk_space(monkeypatch):
    from core import disk

    monkeypatch.setattr(disk, "USAGE", lambda path: disk.Usage(total=1024 ** 4, free=512 * 1024 ** 3))
