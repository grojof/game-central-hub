"""Bellwright driver (spec bellwright-server, change bellwright-driver).

Every file is synthetic and lives in a temporary folder. The admin connection is replayed from what
the real server sent (tests/fixtures/bellwright).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.messages import MessageError
from drivers.bellwright import DRIVER as BELLWRIGHT

EXE_REL = "Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe"


@pytest.fixture
def install(tmp_path) -> Path:
    root = tmp_path / "bellwright"
    exe = root / EXE_REL
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    return root


# -- Start command (design D1) ----------------------------------------------------------------------

def test_start_command_with_the_defaults(install):
    # spec "Start command"
    command = BELLWRIGHT.get_start_command(str(install), {"ServerName": "My Realm", "SaveFile": "Valley"})
    assert command == [
        str(install / EXE_REL), "Karvenia_08?listen", "-PlatformMode=Crossplay", "-ServerName=My Realm",
        "-SaveFile=Valley", f"-UserDir={install / 'Bellwright'}", "-Port=7777", "-PingPort=27265",
        "-nullrhi", "-unattended", "-log"]


def test_a_player_limit_goes_in_the_map_argument(install):
    # spec "Player limit set"
    command = BELLWRIGHT.get_start_command(str(install), {"MaxPlayers": 10})
    assert command[1] == "Karvenia_08?listen?MaxSessionPlayers=10"


@pytest.mark.parametrize("value", [None, "", 0, -3, "many", 2.5, "2.5"])
def test_no_valid_player_limit_keeps_the_game_limit(install, value):
    # spec "Player limit that is not a whole number"
    assert BELLWRIGHT.get_start_command(str(install), {"MaxPlayers": value})[1] == "Karvenia_08?listen"


def test_empty_name_and_world_are_left_to_the_game(install):
    command = BELLWRIGHT.get_start_command(str(install), {"ServerName": "  ", "SaveFile": ""})
    assert not any(part.startswith(("-ServerName=", "-SaveFile=")) for part in command)


def test_the_ports_the_operator_set(install):
    command = BELLWRIGHT.get_start_command(str(install), {"Port": 17850, "PingPort": "27365", "AdminPort": 27966})
    assert "-Port=17850" in command and "-PingPort=27365" in command
    assert not any("27966" in part for part in command), "the admin port goes in the environment only"


def test_a_whole_number_from_the_form_is_a_player_limit(install):
    # the form stores numbers as int or float (routers/servers.py _number)
    assert BELLWRIGHT.get_start_command(str(install), {"MaxPlayers": 12.0})[1] == "Karvenia_08?listen?MaxSessionPlayers=12"


def test_values_cannot_add_arguments_or_quotes(install):
    command = BELLWRIGHT.get_start_command(str(install), {"ServerName": 'Evil "Realm"\r\n-ServerPassword=x\x00'})
    assert "-ServerName=Evil Realm-ServerPassword=x" in command


def test_a_missing_server_program_is_reported(tmp_path):
    # spec "Server program missing"
    with pytest.raises(MessageError) as excinfo:
        BELLWRIGHT.get_start_command(str(tmp_path), {})
    assert excinfo.value.message["key"] == "game.not_installed"


def test_console_follows_the_game_log(tmp_path):
    # spec "Console shows the game's log"
    assert Path(BELLWRIGHT.get_log_path(str(tmp_path))) == tmp_path / "Bellwright" / "Saved" / "Logs" / "Bellwright.log"


def test_the_server_program_is_what_starts_and_it_gets_120_seconds_to_save():
    # spec "Grace period"; the contract tests check the declared executable is the one started
    assert BELLWRIGHT.steam_app_id == 4664430
    assert BELLWRIGHT.server_executable == EXE_REL
    assert BELLWRIGHT.stop_grace_s == 120
    assert set(BELLWRIGHT.prerequisites) == {"vc_runtime", "app_compat", "media_foundation", "dsound"}


# -- Environment: admin connection and password (design D4) -----------------------------------------

def test_the_password_and_the_admin_connection_go_in_the_environment(install):
    # spec "Password and admin connection in the environment"
    import socket
    config = {"ServerPassword": "letmein", "ServerName": "My Realm"}
    env = BELLWRIGHT.get_start_environment(str(install), config)
    assert set(env) == {"MIST_SERVER_PASSWORD", "MIST_ADMIN_PORT", "MIST_ADMIN_SECRET"}
    assert env["MIST_SERVER_PASSWORD"] == "letmein"
    assert len(env["MIST_ADMIN_SECRET"]) == 64 and all(c in "0123456789abcdef" for c in env["MIST_ADMIN_SECRET"])
    port = int(env["MIST_ADMIN_PORT"])
    with socket.socket() as probe:                 # it was free: it can be bound on 127.0.0.1
        probe.bind(("127.0.0.1", port))
    command = " ".join(BELLWRIGHT.get_start_command(str(install), config))
    for value in env.values():
        assert value not in command
    assert not any(p.is_file() and p.name != Path(EXE_REL).name for p in install.rglob("*")), "nothing is written"


def test_no_join_password_no_password_variable(install):
    # spec "No join password"
    assert "MIST_SERVER_PASSWORD" not in BELLWRIGHT.get_start_environment(str(install), {"ServerPassword": ""})


def test_every_start_gets_its_own_secret(install):
    # spec "Fresh values at every start"
    first = BELLWRIGHT.get_start_environment(str(install), {})
    second = BELLWRIGHT.get_start_environment(str(install), {})
    assert first["MIST_ADMIN_SECRET"] != second["MIST_ADMIN_SECRET"]


# -- Admin connection (design D4), replayed from the real server ---------------------------------------

import json  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

from drivers import bellwright  # noqa: E402

EXCHANGE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "bellwright" / "admin-exchange.json")
                      .read_text(encoding="utf-8"))
SECRET = "0123456789abcdef" * 4


class FakeAdmin:
    """One connection on 127.0.0.1, answering like the recorded server. ``mode``: "replay" (the
    recorded replies), "refuse" (the unknown-command reply), "silent" (no reply after the command),
    "bad_hello" (not a hello), "huge" (a reply line over 64 KB)."""

    def __init__(self, mode="replay"):
        self.mode = mode
        self.received: list[dict] = []
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.release = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        conn, _ = self.server.accept()
        with conn:
            f = conn.makefile("rwb")
            self.received.append(json.loads(f.readline()))
            if self.mode == "bad_hello":
                f.write(b"HTTP/1.1 400 Bad Request\n"); f.flush()
                return
            f.write(EXCHANGE["hello"].encode() + b"\n"); f.flush()
            command = json.loads(f.readline())
            self.received.append(command)
            if self.mode == "silent":
                self.release.wait(30)
                return
            if self.mode == "huge":
                f.write(b"x" * (70 * 1024) + b"\n"); f.flush()
                return
            reply = EXCHANGE["replies"]["unknown" if self.mode == "refuse" else command["cmd"]]
            f.write(reply.encode() + b"\n"); f.flush()

    def env(self):
        return {"MIST_ADMIN_PORT": str(self.port), "MIST_ADMIN_SECRET": SECRET}

    def close(self):
        self.release.set()
        self.server.close()


def test_the_request_sends_the_secret_then_shutdown(tmp_path):
    # spec "Accepted"
    admin = FakeAdmin()
    try:
        assert BELLWRIGHT.request_close(str(tmp_path), admin.env()) is True
        admin.thread.join(5)
        assert admin.received == [{"secret": SECRET}, {"id": 1, "cmd": "shutdown", "args": {}}]
    finally:
        admin.close()


def test_a_closed_port_is_not_delivered(tmp_path):
    # spec "No admin connection"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]          # free, and nobody listens on it
    assert BELLWRIGHT.request_close(str(tmp_path), {"MIST_ADMIN_PORT": str(port), "MIST_ADMIN_SECRET": SECRET}) is False


def test_a_refusal_is_not_delivered(tmp_path):
    # spec "Refused"
    admin = FakeAdmin("refuse")
    try:
        assert BELLWRIGHT.request_close(str(tmp_path), admin.env()) is False
    finally:
        admin.close()


def test_a_bad_hello_is_not_delivered_and_no_command_is_sent(tmp_path):
    admin = FakeAdmin("bad_hello")
    try:
        assert BELLWRIGHT.request_close(str(tmp_path), admin.env()) is False
        admin.thread.join(5)
        assert admin.received == [{"secret": SECRET}]
    finally:
        admin.close()


@pytest.mark.parametrize("run_env", [{}, {"MIST_ADMIN_PORT": "27900"}, {"MIST_ADMIN_SECRET": SECRET},
                                     {"MIST_ADMIN_PORT": "nope", "MIST_ADMIN_SECRET": SECRET}])
def test_a_run_without_the_admin_connection_is_not_delivered(tmp_path, run_env):
    assert BELLWRIGHT.request_close(str(tmp_path), run_env) is False


def test_sent_but_never_answered_counts_as_delivered_within_the_limit(tmp_path, monkeypatch):
    # spec "Sent but no answer": the game may be saving; Ctrl+Break would end it mid-save
    monkeypatch.setattr(bellwright, "ADMIN_TIMEOUT_S", 1.5)
    admin = FakeAdmin("silent")
    try:
        started = time.monotonic()
        assert BELLWRIGHT.request_close(str(tmp_path), admin.env()) is True
        assert time.monotonic() - started < 3
    finally:
        admin.close()


def test_the_whole_request_is_bounded_to_ten_seconds():
    assert bellwright.ADMIN_TIMEOUT_S == 10


def test_a_reply_over_64_kb_is_not_read(tmp_path):
    admin = FakeAdmin("huge")
    try:
        sent, reply = bellwright._admin_command(admin.port, SECRET, "shutdown")
        assert sent is True and reply is None    # sent, but no valid answer
    finally:
        admin.close()


def test_the_recorded_status_reply_is_parsed(tmp_path):
    admin = FakeAdmin()
    try:
        sent, reply = bellwright._admin_command(admin.port, SECRET, "status")
        assert sent and reply["ok"] is True and reply["result"]["world_ready"] is True
    finally:
        admin.close()


# -- How to connect and backups (design D5) -------------------------------------------------------

def test_players_use_the_game_and_ping_ports_and_never_the_admin_port(tmp_path):
    # spec "Default ports"
    from drivers.base import Connection, Port
    assert BELLWRIGHT.get_connection(str(tmp_path), {}) == Connection(
        ports=(Port("UDP", 7777, "game"), Port("UDP", 27265, "ping")), known=True)
    ports = BELLWRIGHT.get_connection(str(tmp_path), {"Port": 17850, "PingPort": "27365"}).ports
    assert [p.number for p in ports] == [17850, 27365]


def test_an_invalid_port_falls_back_to_its_default(tmp_path):
    # spec "Invalid port value"
    ports = BELLWRIGHT.get_connection(str(tmp_path), {"Port": 0, "PingPort": "x"}).ports
    assert [p.number for p in ports] == [7777, 27265]


def _restore_plan(root: Path, zip_path: Path):
    from functools import partial

    from core.backup_manager import plan_restore
    return plan_restore(zip_path, root, BELLWRIGHT.get_backup_paths(str(root)),
                        partial(BELLWRIGHT.restore_fallback_path, str(root)))


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    import zipfile
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def test_a_backup_holds_the_world_its_copy_and_the_server_identity(install, tmp_path):
    # spec "Backup contents"
    import zipfile

    from core.backup_manager import create_backup_sync
    saves = install / "Bellwright" / "Saved" / "SaveGames"
    saves.mkdir(parents=True)
    for name in ("Valley_auto.sav", "Valley_auto.sav_backup0", "ServerIdentity.sav"):
        (saves / name).write_bytes(b"save")
    (install / "Bellwright" / "Saved" / "Logs").mkdir()
    (install / "Bellwright" / "Saved" / "Logs" / "Bellwright.log").write_text("log", encoding="utf-8")
    meta = create_backup_sync("bw", BELLWRIGHT.get_backup_paths(str(install)), str(tmp_path / "bk"), str(install))
    with zipfile.ZipFile(meta["path"]) as zf:
        assert sorted(zf.namelist()) == [f"Bellwright/Saved/SaveGames/{n}" for n in
                                         ("ServerIdentity.sav", "Valley_auto.sav", "Valley_auto.sav_backup0")]


def test_a_single_player_world_goes_to_the_saves_folder(tmp_path):
    # spec "A world brought from single-player"
    root = tmp_path / "bw"
    root.mkdir()
    plan = _restore_plan(root, _zip(tmp_path / "w.zip", {"SaveGames/Valley_auto.sav": b"world"}))
    assert [dest for _, dest in plan] == [(root / "Bellwright/Saved/SaveGames/Valley_auto.sav").resolve()]


@pytest.mark.parametrize("member", ["notes.txt", "Bellwright/Binaries/Win64/evil.dll", "World_auto.sav_backup0"])
def test_other_loose_files_are_not_restored(tmp_path, member):
    # spec "Other loose files": an empty plan is refused as "nothing the game recognises"
    root = tmp_path / "bw"
    root.mkdir()
    assert _restore_plan(root, _zip(tmp_path / "o.zip", {member: b"x"})) == []
