"""Only automatic backups are pruned, oldest first (spec server-maintenance "Only automatic backups
are pruned"; change unattended-servers D6, task 4.2)."""

from __future__ import annotations

import pytest

import database
from core import server_service


def _b(id_, created, auto) -> dict:
    return {"id": id_, "created_at": created, "is_auto": 1 if auto else 0, "path": f"C:/b/{id_}.zip"}


def test_the_oldest_automatic_backups_beyond_the_limit_are_selected():
    # Scenario: Eighth automatic backup
    backups = [_b(i, f"2026-11-{i:02d} 05:00:00", True) for i in range(1, 9)] + \
              [_b(20, "2026-10-01 10:00:00", False), _b(21, "2026-10-02 10:00:00", False)]
    assert [b["id"] for b in server_service.prunable(backups, 7)] == [1]


def test_keep_fewer():
    # Scenario: Keep fewer
    backups = [_b(i, f"2026-11-{i:02d} 05:00:00", True) for i in range(1, 8)]
    assert sorted(b["id"] for b in server_service.prunable(backups, 3)) == [1, 2, 3, 4]


def test_manual_uploaded_and_imported_backups_are_never_selected():
    backups = [_b(i, f"2026-01-{i:02d} 10:00:00", False) for i in range(1, 30)] + [_b(99, "2026-11-29 05:00:00", True)]
    assert server_service.prunable(backups, 1) == []


def test_backups_of_the_same_second_are_ordered_by_creation():
    backups = [_b(1, "2026-11-29 05:00:00", True), _b(2, "2026-11-29 05:00:00", True)]
    assert [b["id"] for b in server_service.prunable(backups, 1)] == [1]


def test_pruning_deletes_the_files_and_records_of_that_server_only(db, tmp_path):
    sid = database.create_instance_sync("A", "generic", str(tmp_path / "a"))
    other = database.create_instance_sync("B", "generic", str(tmp_path / "b"))
    files = []
    for i in range(4):
        path = tmp_path / f"a_{i}.zip"
        path.write_bytes(b"zip")
        files.append(path)
        database.create_backup_record_sync(sid, path.name, str(path), 3, is_auto=True)
    manual = tmp_path / "manual.zip"
    manual.write_bytes(b"zip")
    database.create_backup_record_sync(sid, manual.name, str(manual), 3)
    theirs = tmp_path / "b_0.zip"
    theirs.write_bytes(b"zip")
    database.create_backup_record_sync(other, theirs.name, str(theirs), 3, is_auto=True)

    removed = server_service.prune_auto_backups(sid, 2)
    assert [r["filename"] for r in removed] == ["a_0.zip", "a_1.zip"]
    assert not files[0].exists() and not files[1].exists() and files[2].exists() and files[3].exists()
    assert manual.exists() and theirs.exists()
    left = {b["filename"] for b in database.list_backups_sync(sid)}
    assert left == {"a_2.zip", "a_3.zip", "manual.zip"}
    assert len(database.list_backups_sync(other)) == 1


@pytest.mark.parametrize("keep", [0, -1, None])
def test_an_invalid_limit_deletes_nothing(db, tmp_path, keep):
    sid = database.create_instance_sync("A", "generic", str(tmp_path / "a"))
    path = tmp_path / "a.zip"
    path.write_bytes(b"zip")
    database.create_backup_record_sync(sid, path.name, str(path), 3, is_auto=True)
    assert server_service.prune_auto_backups(sid, keep) == []
    assert path.exists()
