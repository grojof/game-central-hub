"""RuneScape: Dragonwilds driver (spec dragonwilds-server, change dragonwilds-driver).

The settings file is the one the real server generated (tests/fixtures/dragonwilds); every other
file is synthetic and lives in a temporary folder.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.messages import MessageError
from drivers.dragonwilds import DRIVER as DRAGONWILDS

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "dragonwilds" / "DedicatedServer.ini"
INI_REL = Path("RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini")


@pytest.fixture
def install(tmp_path) -> Path:
    root = tmp_path / "dragonwilds"
    (root / INI_REL).parent.mkdir(parents=True)
    (root / INI_REL).write_bytes(FIXTURE.read_bytes())
    return root


def _ini(root: Path) -> bytes:
    return (root / INI_REL).read_bytes()


# -- Settings file (design D3) ------------------------------------------------------------------

def test_reads_the_file_the_game_wrote(install):
    # spec "Read the file the game wrote"
    values = DRAGONWILDS.read_config_file(str(install))
    assert values["ServerName"] == "Server-35264"
    assert values["DefaultWorldName"] == "World-36262"
    assert values["PlatformPolicy"] == "Crossplay"
    assert values["OwnerId"] == ""


def test_reads_only_the_fields_of_the_form(install):
    assert set(DRAGONWILDS.read_config_file(str(install))) <= {
        "OwnerId", "ServerName", "DefaultWorldName", "AdminPassword", "WorldPassword", "PlatformPolicy"}


def test_save_changes_only_its_own_lines(install):
    # spec "Save keeps what the panel does not manage"
    before = _ini(install).split(b"\r\n")
    DRAGONWILDS.write_config_file(str(install), {"ServerName": "New Name", "Port": 7777, "BeaconPort": 8888})
    after = _ini(install).split(b"\r\n")
    assert after == [b"ServerName=New Name" if line.startswith(b"ServerName=") else line for line in before]


def test_save_keeps_the_game_format(install):
    DRAGONWILDS.write_config_file(str(install), {"ServerName": "New Name"})
    data = _ini(install)
    assert data.startswith(b";METADATA=(Diff=true, UseCommands=true)\r\n")
    assert b"\n" not in data.replace(b"\r\n", b"")
    assert b"ServerGuid=E3315DD54E5155D9EF1114A768CC26C9\r\n" in data
    assert b"bAllowSendingCrashDumps=True\r\n" in data


def test_new_keys_go_at_the_end_of_the_section(install):
    DRAGONWILDS.write_config_file(str(install), {"AdminPassword": "s3cret"})
    lines = _ini(install).decode("utf-8").split("\r\n")
    assert lines.index("AdminPassword=s3cret") == lines.index("bAllowSendingCrashDumps=True") + 1


def test_empty_values_and_other_fields_are_not_written(install):
    before = _ini(install)
    DRAGONWILDS.write_config_file(str(install), {"ServerName": "", "WorldPassword": None, "Port": 17777})
    assert _ini(install) == before


def test_first_save_creates_the_file_and_its_section(tmp_path):
    # spec "First save creates the file"
    DRAGONWILDS.write_config_file(str(tmp_path), {"OwnerId": "abc", "ServerName": "Mine",
                                                  "PlatformPolicy": "PC"})
    assert (tmp_path / INI_REL).read_bytes() == (
        b"[/Script/Dominion.DedicatedServerSettings]\r\nOwnerId=abc\r\nServerName=Mine\r\n"
        b"PlatformPolicy=PC\r\n")


def test_the_section_is_added_when_missing(tmp_path):
    path = tmp_path / INI_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(b"[SectionsToSave]\r\nbCanSaveAllSections=true\r\n")
    DRAGONWILDS.write_config_file(str(tmp_path), {"ServerName": "Mine"})
    assert path.read_bytes() == (b"[SectionsToSave]\r\nbCanSaveAllSections=true\r\n"
                                 b"[/Script/Dominion.DedicatedServerSettings]\r\nServerName=Mine\r\n")


def test_same_keys_in_other_sections_are_left_alone(tmp_path):
    path = tmp_path / INI_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(b"[Other]\r\nServerName=keep\r\n[/Script/Dominion.DedicatedServerSettings]\r\n"
                     b"ServerName=old\r\n")
    DRAGONWILDS.write_config_file(str(tmp_path), {"ServerName": "new"})
    assert path.read_bytes() == (b"[Other]\r\nServerName=keep\r\n[/Script/Dominion.DedicatedServerSettings]\r\n"
                                 b"ServerName=new\r\n")
    assert DRAGONWILDS.read_config_file(str(tmp_path))["ServerName"] == "new"


def test_reads_utf16_and_writes_utf8_without_bom(tmp_path):
    # The game reads both and writes UTF-8 without a BOM (design, "Context")
    path = tmp_path / INI_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff\xfe" + "[/Script/Dominion.DedicatedServerSettings]\r\nServerName=España\r\n"
                     .encode("utf-16-le"))
    assert DRAGONWILDS.read_config_file(str(tmp_path))["ServerName"] == "España"
    DRAGONWILDS.write_config_file(str(tmp_path), {"DefaultWorldName": "Montaña"})
    assert path.read_bytes() == ("[/Script/Dominion.DedicatedServerSettings]\r\nServerName=España\r\n"
                                 "DefaultWorldName=Montaña\r\n").encode("utf-8")


def test_reads_utf8_with_bom(tmp_path):
    path = tmp_path / INI_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xef\xbb\xbf[/Script/Dominion.DedicatedServerSettings]\r\nOwnerId=abc\r\n")
    assert DRAGONWILDS.read_config_file(str(tmp_path))["OwnerId"] == "abc"


def test_a_value_cannot_add_lines(install):
    DRAGONWILDS.write_config_file(str(install), {"ServerName": "Evil\r\n[Other]\nAdminPassword=x"})
    lines = _ini(install).decode("utf-8").split("\r\n")
    assert "ServerName=Evil[Other]AdminPassword=x" in lines
    assert "[Other]" not in lines


def test_an_unreadable_file_reads_as_empty_and_is_never_overwritten(tmp_path):
    # spec "Unreadable file"
    path = tmp_path / INI_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(b"[/Script/Dominion.DedicatedServerSettings]\r\nServerName=\xff\xc0\r\n")
    assert DRAGONWILDS.read_config_file(str(tmp_path)) == {}
    with pytest.raises(MessageError) as excinfo:
        DRAGONWILDS.write_config_file(str(tmp_path), {"ServerName": "x"})
    assert excinfo.value.message["key"] == "game.config.unreadable"
    assert path.read_bytes() == b"[/Script/Dominion.DedicatedServerSettings]\r\nServerName=\xff\xc0\r\n"


# -- Start command, Owner ID and admin password (design D1, D4) -----------------------------------

OWNER = "0123456789abcdef0123456789abcdef"


def _with_program(root: Path) -> Path:
    exe = root / DRAGONWILDS.server_executable
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return exe


def test_start_command_runs_the_server_program_with_its_ports(install):
    # spec "Start command"
    exe = _with_program(install)
    command = DRAGONWILDS.get_start_command(str(install), {"OwnerId": OWNER})
    assert command == [str(exe), "RSDragonwilds", "-log", "-Port=7777", "-BeaconPort=8888"]


def test_start_command_uses_the_ports_the_operator_set(install):
    # spec "Ports changed by the operator"
    _with_program(install)
    command = DRAGONWILDS.get_start_command(str(install), {"OwnerId": OWNER, "Port": 17777, "BeaconPort": "18888"})
    assert command[-2:] == ["-Port=17777", "-BeaconPort=18888"]


def test_invalid_ports_fall_back_to_the_defaults(install):
    _with_program(install)
    command = DRAGONWILDS.get_start_command(str(install), {"OwnerId": OWNER, "Port": 70000, "BeaconPort": "x"})
    assert command[-2:] == ["-Port=7777", "-BeaconPort=8888"]


def test_a_missing_server_program_is_reported(install):
    # spec "Server program missing"
    with pytest.raises(MessageError) as excinfo:
        DRAGONWILDS.get_start_command(str(install), {"OwnerId": OWNER})
    assert excinfo.value.message["key"] == "game.not_installed"


def test_no_owner_id_refuses_the_start(install):
    # spec "No Owner ID": the fixture's OwnerId is empty and nothing is saved in the panel
    _with_program(install)
    before = _ini(install)
    with pytest.raises(MessageError) as excinfo:
        DRAGONWILDS.get_start_command(str(install), {"OwnerId": "  "})
    assert excinfo.value.message["key"] == "game.dragonwilds.owner_missing"
    assert _ini(install) == before


def test_the_owner_id_of_the_game_file_is_enough(install):
    _with_program(install)
    DRAGONWILDS.write_config_file(str(install), {"OwnerId": OWNER})
    assert DRAGONWILDS.get_start_command(str(install), {})[1] == "RSDragonwilds"


def test_an_owner_id_only_in_the_saved_configuration_is_written_to_the_file(tmp_path):
    # spec "Owner ID only in the saved configuration"
    _with_program(tmp_path)
    DRAGONWILDS.get_start_command(str(tmp_path), {"OwnerId": OWNER, "ServerName": "Mine"})
    assert DRAGONWILDS.read_config_file(str(tmp_path))["OwnerId"] == OWNER


def test_the_admin_password_is_written_back_before_the_start(install):
    # spec "Written back before the start": the game removed it at its previous start
    _with_program(install)
    DRAGONWILDS.write_config_file(str(install), {"OwnerId": OWNER})
    DRAGONWILDS.get_start_command(str(install), {"AdminPassword": "s3cret"})
    assert DRAGONWILDS.read_config_file(str(install))["AdminPassword"] == "s3cret"
    assert b"ServerGuid=E3315DD54E5155D9EF1114A768CC26C9\r\n" in _ini(install)


def test_the_file_owner_id_wins_over_the_saved_copy(install):
    # The game's file is the source of truth for what the operator edited by hand.
    _with_program(install)
    DRAGONWILDS.write_config_file(str(install), {"OwnerId": "from-file"})
    DRAGONWILDS.get_start_command(str(install), {"OwnerId": OWNER})
    assert DRAGONWILDS.read_config_file(str(install))["OwnerId"] == "from-file"


# -- Backups and restore (design D6) --------------------------------------------------------------

def _restore_plan(root: Path, zip_path: Path):
    from functools import partial

    from core.backup_manager import plan_restore
    return plan_restore(zip_path, root, DRAGONWILDS.get_backup_paths(str(root)),
                        partial(DRAGONWILDS.restore_fallback_path, str(root)))


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    import zipfile
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def test_backup_paths_are_the_saves_the_settings_and_the_moderation_list(tmp_path):
    saved = tmp_path / "RSDragonwilds" / "Saved"
    assert [Path(p) for p in DRAGONWILDS.get_backup_paths(str(tmp_path))] == [
        saved / "SaveGames", saved / "Config" / "WindowsServer" / "DedicatedServer.ini",
        saved / "ServerModerationData.json"]


def test_a_backup_holds_the_world_the_settings_and_the_bans(install, tmp_path):
    # spec "Backup contents"
    import zipfile

    from core.backup_manager import create_backup_sync
    saved = install / "RSDragonwilds" / "Saved"
    (saved / "SaveGames").mkdir()
    (saved / "SaveGames" / "MyWorld.sav").write_bytes(b"world")
    (saved / "ServerModerationData.json").write_text("{}", encoding="utf-8")
    (saved / "Logs").mkdir()
    (saved / "Logs" / "RSDragonwilds.log").write_text("log", encoding="utf-8")
    meta = create_backup_sync("dw", DRAGONWILDS.get_backup_paths(str(install)), str(tmp_path / "bk"), str(install))
    with zipfile.ZipFile(meta["path"]) as zf:
        assert sorted(zf.namelist()) == [
            "RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini",
            "RSDragonwilds/Saved/SaveGames/MyWorld.sav",
            "RSDragonwilds/Saved/ServerModerationData.json"]


def test_a_backup_without_a_moderation_list_still_works(install, tmp_path):
    import zipfile

    from core.backup_manager import create_backup_sync
    meta = create_backup_sync("dw", DRAGONWILDS.get_backup_paths(str(install)), str(tmp_path / "bk"), str(install))
    with zipfile.ZipFile(meta["path"]) as zf:
        assert zf.namelist() == ["RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini"]


def test_a_loose_world_save_goes_to_the_saves_folder(tmp_path):
    # spec "A world brought from single-player"
    root = tmp_path / "dw"
    root.mkdir()
    plan = _restore_plan(root, _zip(tmp_path / "w.zip", {"MyWorld.sav": b"world"}))
    assert plan == [("MyWorld.sav", (root / "RSDragonwilds" / "Saved" / "SaveGames" / "MyWorld.sav").resolve())]


def test_a_world_save_inside_folders_is_placed_by_its_name(tmp_path):
    root = tmp_path / "dw"
    root.mkdir()
    plan = _restore_plan(root, _zip(tmp_path / "w.zip", {"Saved/SaveGames/Old/World.SAV": b"world"}))
    assert [dest for _, dest in plan] == [(root / "RSDragonwilds" / "Saved" / "SaveGames" / "World.SAV").resolve()]


def test_a_backup_made_by_the_panel_restores_in_place(tmp_path):
    root = tmp_path / "dw"
    root.mkdir()
    name = "RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini"
    plan = _restore_plan(root, _zip(tmp_path / "b.zip", {name: b"x", "RSDragonwilds/Saved/SaveGames/A.sav": b"a"}))
    assert sorted(dest for _, dest in plan) == sorted([(root / name).resolve(),
                                                     (root / "RSDragonwilds/Saved/SaveGames/A.sav").resolve()])


@pytest.mark.parametrize("member", ["notes.txt", "RSDragonwilds/Binaries/Win64/evil.dll", "MyWorld.sav.bak"])
def test_other_loose_files_are_not_restored(tmp_path, member):
    # spec "Other loose files": an empty plan is refused as "nothing the game recognises"
    root = tmp_path / "dw"
    root.mkdir()
    assert _restore_plan(root, _zip(tmp_path / "o.zip", {member: b"x"})) == []
