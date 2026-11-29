"""Characterization tests for manage.py, the admin CLI used by the deploy tool (design D4).

manage.py runs in-process against the temporary configuration (config_file) and database (db).
"""

from __future__ import annotations

import base64
import json
import sys
import zipfile

import pytest


@pytest.fixture
def run_manage(config_file, db, monkeypatch, capsys):
    """Run ``manage.py <args>`` in-process; returns (exit code, stdout lines)."""
    import manage

    def _run(*args: str):
        monkeypatch.setattr(sys, "argv", ["manage.py", *args])
        code = manage.main()
        return code, capsys.readouterr().out.splitlines()

    return _run


def _server_id(lines: list[str]) -> int:
    return int(next(line for line in lines if line.startswith("ID=")).split("=", 1)[1])


def test_create_server_creates_it_under_servers_base(run_manage, config_data, tmp_path):
    code, out = run_manage("create-server", "--driver", "enshrouded", "--name", "My World")
    assert code == 0
    sid = _server_id(out)
    code, out = run_manage("servers")
    assert code == 0
    row = next(line for line in out if line.startswith(f"{sid}|"))
    sid_, name, driver, path = row.split("|")
    assert (name, driver) == ("My World", "enshrouded")
    assert path.endswith("My_World") and path.startswith(config_data["paths"]["servers_base"])


def test_create_server_reuses_an_existing_server_with_the_same_name(run_manage):
    first = _server_id(run_manage("create-server", "--driver", "enshrouded", "--name", "Twin")[1])
    code, out = run_manage("create-server", "--driver", "enshrouded", "--name", "twin")
    assert code == 0 and _server_id(out) == first


def test_create_server_refuses_the_same_name_with_another_driver(run_manage):
    run_manage("create-server", "--driver", "enshrouded", "--name", "Clash")
    code, out = run_manage("create-server", "--driver", "windrose", "--name", "Clash")
    assert code == 1
    assert any(line.startswith("ERROR:") for line in out)


def test_create_server_rejects_an_unknown_driver(run_manage):
    code, out = run_manage("create-server", "--driver", "no-such-game", "--name", "X")
    assert code == 1 and any("no-such-game" in line for line in out)


def test_restore_registers_the_backup_restores_and_reports_notes(run_manage, config_data, tmp_path):
    sid = _server_id(run_manage("create-server", "--driver", "enshrouded", "--name", "Restore Me")[1])
    backup = tmp_path / "old_copy.zip"
    with zipfile.ZipFile(backup, "w") as zf:
        zf.writestr("enshrouded_server.json", json.dumps({"name": "Old", "ip": "203.0.113.45",
                                                          "queryPort": 17000, "saveDirectory": "./savegame"}))
        zf.writestr("savegame_backup/3ad85aea", b"world")
        zf.writestr("savegame_backup/3ad85aea-2.new", b"half written")
    code, out = run_manage("restore", "--id", str(sid), "--zip", str(backup))
    assert code == 0, out
    assert any("Restored 2 files." in line for line in out)
    assert any("203.0.113.45" in line for line in out)  # foreign bind IP reset note
    backups_dir = tmp_path / "gameservers" / "backups"
    assert len(list(backups_dir.glob("Restore_Me_import_old_copy_*.zip"))) == 1


def test_restore_of_an_unknown_server_fails(run_manage, tmp_path):
    zip_path = tmp_path / "x.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("a", b"1")
    code, out = run_manage("restore", "--id", "999", "--zip", str(zip_path))
    assert code == 1 and any("999" in line for line in out)


def test_ports_lists_the_game_ports(run_manage):
    sid = _server_id(run_manage("create-server", "--driver", "enshrouded", "--name", "Ports")[1])
    code, out = run_manage("ports", "--id", str(sid))
    assert code == 0 and out == ["UDP 15637"]


def test_secure_requires_the_password_variable(run_manage, monkeypatch):
    monkeypatch.delenv("GAMEHUB_NEW_PASSWORD_B64", raising=False)
    code, out = run_manage("secure")
    assert code == 1 and any("GAMEHUB_NEW_PASSWORD_B64" in line for line in out)


def test_secure_rejects_a_short_password(run_manage, monkeypatch):
    monkeypatch.setenv("GAMEHUB_NEW_PASSWORD_B64", base64.b64encode(b"short").decode())
    code, out = run_manage("secure")
    assert code == 1 and any("8" in line for line in out)


def test_secure_changes_the_admin_password(run_manage, monkeypatch, config_data):
    import asyncio

    import database
    from auth_utils import verify_password

    monkeypatch.setenv("GAMEHUB_NEW_PASSWORD_B64", base64.b64encode("Contraseña-ñ-123".encode()).decode())
    code, _ = run_manage("secure")
    assert code == 0
    user = asyncio.run(database.get_user_by_username("admin"))
    assert verify_password("Contraseña-ñ-123", user["hashed_password"])


def test_secure_ends_the_sessions_and_counts_as_replacing_the_default(run_manage, monkeypatch):
    # Specs panel-auth "Password already set with manage.py" and D10: old sessions end.
    import asyncio

    import database

    monkeypatch.setenv("GAMEHUB_NEW_PASSWORD_B64", base64.b64encode(b"first-password-1").decode())
    assert run_manage("secure")[0] == 0
    before = asyncio.run(database.get_user_by_username("admin"))
    database.set_must_change_password_sync(before["id"], True)
    monkeypatch.setenv("GAMEHUB_NEW_PASSWORD_B64", base64.b64encode(b"second-password-2").decode())
    assert run_manage("secure")[0] == 0
    after = asyncio.run(database.get_user_by_username("admin"))
    assert after["session_version"] == before["session_version"] + 1
    assert after["must_change_password"] == 0


def test_output_is_ascii_only(run_manage, monkeypatch):
    # The deploy tool reads this output through PowerShell remoting pipes.
    code, out = run_manage("create-server", "--driver", "no-such-game", "--name", "Ñandú")
    assert all(line.isascii() for line in out)


# --- the operator messages are English, the lines the deploy tool parses keep their format -----
# (change game-firewall-and-repair, D9)

def test_messages_are_english_and_machine_lines_keep_their_format(run_manage, monkeypatch, tmp_path):
    code, out = run_manage("create-server", "--driver", "enshrouded", "--name", "Words")
    assert code == 0
    sid = _server_id(out)
    assert any(line.startswith(f"Server created: id {sid} in ") for line in out)
    assert f"ID={sid}" in out
    code, out = run_manage("create-server", "--driver", "enshrouded", "--name", "Words")
    assert any(line.startswith(f"Already exists: id {sid} in ") for line in out) and f"ID={sid}" in out
    code, out = run_manage("create-server", "--driver", "windrose", "--name", "Words")
    assert code == 1 and out[-1] == "ERROR: 'Words' already exists with another driver (enshrouded)."
    code, out = run_manage("create-server", "--driver", "no-such-game", "--name", "X")
    assert out[-1] == "ERROR: Unknown driver: no-such-game"
    code, out = run_manage("restore", "--id", "999", "--zip", str(tmp_path / "x.zip"))
    assert code == 1 and out[-1] == "ERROR: There is no server with id 999."
    monkeypatch.delenv("GAMEHUB_NEW_PASSWORD_B64", raising=False)
    code, out = run_manage("secure")
    assert code == 1 and out[-1].startswith("ERROR: GAMEHUB_NEW_PASSWORD_B64 is missing")
    code, out = run_manage("servers")
    assert any(line.startswith(f"{sid}|Words|enshrouded|") for line in out)
