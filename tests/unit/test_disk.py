"""The drives the panel uses and when they are low (spec disk-space "Low disk space is announced";
change game-updates-and-disk D6, task 4.1). Sizes come from an injected usage function."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import disk

GB = 1024 ** 3


@pytest.fixture
def drives(monkeypatch):
    """Each path's drive is its first letter; usage per drive is set by the test."""
    sizes = {}

    def usage(path):
        total, free = sizes[str(Path(path).anchor)[0].upper()]
        return disk.Usage(total=total, free=free)

    monkeypatch.setattr(disk, "USAGE", usage)
    monkeypatch.setattr(disk, "nearest_existing", lambda path: Path(path))
    return sizes


def _cfg(games="D:/gameservers", backups="D:/gameservers/backups", data="C:/gamehub/data"):
    return {"paths": {"servers_base": games, "backups": backups, "data": data}}


def test_the_drives_of_the_three_folders_merged_by_drive(drives):
    drives.update({"C": (100 * GB, 50 * GB), "D": (500 * GB, 300 * GB)})
    found = disk.drives(_cfg())
    assert [(d.drive, d.uses) for d in found] == [("D:\\", ("games", "backups")), ("C:\\", ("data",))]
    assert found[0].free == 300 * GB and found[0].total == 500 * GB


@pytest.mark.parametrize("total, free, low", [
    (500 * GB, 8 * GB, True),          # Scenario: Backups drive almost full (under 10 GB)
    (1000 * GB, 60 * GB, True),        # under 10 %
    (500 * GB, 60 * GB, False),        # Scenario: Enough space
    (50 * GB, 11 * GB, False),
])
def test_low_below_10_gb_or_10_percent(drives, total, free, low):
    drives.update({"C": (total, free), "D": (total, free)})
    assert bool(disk.low(_cfg())) is low


def test_only_the_low_drives_are_listed(drives):
    drives.update({"C": (100 * GB, 5 * GB), "D": (500 * GB, 300 * GB)})
    assert [d.drive for d in disk.low(_cfg())] == ["C:\\"]


def test_a_drive_that_cannot_be_read_is_left_out(drives, monkeypatch):
    def broken(path):
        raise OSError("device not ready")

    monkeypatch.setattr(disk, "USAGE", broken)
    assert disk.drives(_cfg()) == [] and disk.low(_cfg()) == []


def test_free_space_of_a_folder_not_created_yet_is_its_parents(tmp_path):
    assert disk.nearest_existing(str(tmp_path / "not" / "yet")) == tmp_path
    assert disk.free_bytes(tmp_path / "not" / "yet") > 0
