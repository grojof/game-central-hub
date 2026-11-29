"""Characterization tests for core/backup_manager.py (design D4): pin today's behaviour before the
redesign changes it. Synthetic data only."""

from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path

import pytest

from core import backup_manager as bm


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def _names(zip_path: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return sorted(zf.namelist())


# --- safe_name ----------------------------------------------------------------------------

@pytest.mark.parametrize(("raw", "expected"), [
    ("My World 2.0", "My_World_2_0"),
    ("ok-name_1", "ok-name_1"),
    ("a/b\\c:d", "a_b_c_d"),
])
def test_safe_name_keeps_letters_digits_dash_and_underscore(raw, expected):
    assert bm.safe_name(raw) == expected


# --- create_backup ------------------------------------------------------------------------

def test_create_backup_stores_paths_relative_to_the_install_folder(tmp_path):
    install = tmp_path / "game"
    (install / "savegame").mkdir(parents=True)
    (install / "savegame" / "world").write_bytes(b"W")
    (install / "server.json").write_text("{}", encoding="utf-8")
    meta = asyncio.run(bm.create_backup(
        "My Server", [str(install / "savegame"), str(install / "server.json")], str(tmp_path / "bk"), str(install)))
    assert meta["filename"].startswith("My_Server_") and meta["filename"].endswith(".zip")
    assert _names(Path(meta["path"])) == ["savegame/world", "server.json"]
    assert meta["size_bytes"] == Path(meta["path"]).stat().st_size


def test_create_backup_skips_missing_sources_and_uses_the_basename_outside_the_install(tmp_path):
    install = tmp_path / "game"
    install.mkdir()
    outside = tmp_path / "elsewhere.cfg"
    outside.write_text("x", encoding="utf-8")
    meta = asyncio.run(bm.create_backup(
        "s", [str(install / "missing"), str(outside)], str(tmp_path / "bk"), str(install)))
    assert _names(Path(meta["path"])) == ["elsewhere.cfg"]


def test_failed_backup_leaves_neither_a_zip_nor_a_part_file(tmp_path, monkeypatch):
    install = tmp_path / "game"
    install.mkdir()
    (install / "a").write_bytes(b"1")

    def broken_write(self, *args, **kwargs):
        raise OSError("file is locked")

    monkeypatch.setattr(zipfile.ZipFile, "write", broken_write)
    with pytest.raises(OSError):
        asyncio.run(bm.create_backup("s", [str(install / "a")], str(tmp_path / "bk"), str(install)))
    assert list((tmp_path / "bk").iterdir()) == []


# --- import_folder ------------------------------------------------------------------------

def test_import_folder_zips_the_folder_contents_relative_to_it(tmp_path):
    src = tmp_path / "old copy"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("a", encoding="utf-8")
    (src / "sub" / "b").write_bytes(b"b")
    meta = asyncio.run(bm.import_folder("Srv", str(src), str(tmp_path / "bk")))
    assert "_import_old_copy_" in meta["filename"]
    assert _names(Path(meta["path"])) == ["a.txt", "sub/b"]


def test_import_of_an_empty_folder_fails_and_leaves_nothing(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError) as excinfo:
        asyncio.run(bm.import_folder("Srv", str(tmp_path / "empty"), str(tmp_path / "bk")))
    assert excinfo.value.message["key"] == "backup.import.folder_empty"
    assert list((tmp_path / "bk").iterdir()) == []


def test_import_of_a_missing_folder_fails(tmp_path):
    with pytest.raises(FileNotFoundError) as excinfo:
        asyncio.run(bm.import_folder("Srv", str(tmp_path / "nope"), str(tmp_path / "bk")))
    assert excinfo.value.message == {"key": "backup.import.folder_missing", "params": {"path": str(tmp_path / "nope")}}


# --- plan_restore / apply_restore ---------------------------------------------------------

@pytest.fixture
def install(tmp_path) -> Path:
    path = tmp_path / "install"
    (path / "savegame").mkdir(parents=True)
    return path


def _allowed(install: Path) -> list[str]:
    return [str(install / "savegame"), str(install / "server.json")]


def test_direct_layout_is_restored_in_place(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"savegame/w1": b"1", "server.json": b"{}"})
    plan = bm.plan_restore(z, install, _allowed(install))
    assert sorted(dest.relative_to(install.resolve()).as_posix() for _, dest in plan) == ["savegame/w1", "server.json"]
    assert bm.apply_restore(z, plan) == 2
    assert (install / "savegame" / "w1").read_bytes() == b"1"


def test_an_extra_top_level_folder_is_stripped(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"MyWorld/savegame/w1": b"1", "MyWorld/server.json": b"{}"})
    plan = bm.plan_restore(z, install, _allowed(install))
    assert {dest.name for _, dest in plan} == {"w1", "server.json"}


def test_files_outside_the_allowed_paths_are_skipped(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"savegame/w1": b"1", "GameServer.exe": b"MZ", "logs/x.log": b"l"})
    plan = bm.plan_restore(z, install, _allowed(install))
    assert [dest.name for _, dest in plan] == ["w1"]


def test_the_driver_fallback_places_loose_files(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"3ad85aea": b"1", "readme.txt": b"r"})
    fallback = lambda member: f"savegame/{Path(member).name}" if not Path(member).suffix else None  # noqa: E731
    plan = bm.plan_restore(z, install, _allowed(install), fallback)
    assert [dest.relative_to(install.resolve()).as_posix() for _, dest in plan] == ["savegame/3ad85aea"]


def test_two_entries_for_the_same_destination_are_refused(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"savegame/w1": b"new", "copy_a/savegame/w1": b"old"})
    with pytest.raises(ValueError) as excinfo:
        bm.plan_restore(z, install, _allowed(install))
    assert excinfo.value.message["key"] == "backup.restore.several_copies"


def test_zip_slip_entries_are_never_planned(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"../outside.txt": b"x", "savegame/../../escape": b"x", "savegame/ok": b"1"})
    plan = bm.plan_restore(z, install, None)  # even with no driver restrictions
    targets = [dest for _, dest in plan]
    assert all(dest.is_relative_to(install.resolve()) for dest in targets)
    assert [dest.name for dest in targets] == ["ok"]


def test_a_zip_with_nothing_recognisable_plans_nothing(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"random/file.bin": b"x"})
    assert bm.plan_restore(z, install, _allowed(install)) == []


def test_without_a_driver_every_safe_entry_is_restored(tmp_path, install):
    z = _zip(tmp_path / "b.zip", {"anything/here.dat": b"1"})
    plan = bm.plan_restore(z, install, None)
    assert [dest.relative_to(install.resolve()).as_posix() for _, dest in plan] == ["anything/here.dat"]
