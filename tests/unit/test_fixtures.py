"""The isolation fixtures themselves: if these break, every other test stops being trustworthy."""

import os
from pathlib import Path

import yaml

from tests.conftest import REPO_CONFIG


def test_config_file_lives_in_the_temporary_folder_and_is_exported(config_file: Path, tmp_path: Path):
    assert config_file.parent == tmp_path
    assert os.environ["GAMEHUB_CONFIG"] == str(config_file)
    assert config_file.resolve() != REPO_CONFIG.resolve()


def test_config_file_points_every_path_inside_the_temporary_folder(config_file: Path, tmp_path: Path):
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    for key, value in data["paths"].items():
        if isinstance(value, str):
            assert Path(value).is_relative_to(tmp_path), key


def test_gamehub_config_is_not_inherited_from_the_developer_environment():
    assert "GAMEHUB_CONFIG" not in os.environ


def test_the_repository_config_cannot_be_written_during_tests():
    import pytest

    with pytest.raises(PermissionError):
        with open(REPO_CONFIG, "a", encoding="utf-8"):
            pass


def test_opening_a_database_outside_the_test_folder_is_refused_before_touching_disk(tmp_path_factory):
    import asyncio

    import pytest

    import database

    outside = tmp_path_factory.mktemp("not-this-test") / "nested" / "hub.db"
    with pytest.raises(pytest.fail.Exception, match="outside the test folder"):
        asyncio.run(database.init_db(str(outside)))
    assert not outside.parent.exists()


def test_db_fixture_creates_the_schema_in_the_temporary_data_folder(db: Path, tmp_path: Path):
    import sqlite3
    from contextlib import closing

    assert db.is_relative_to(tmp_path)
    # sqlite3's own context manager only commits; closing() actually closes the connection.
    with closing(sqlite3.connect(db)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "server_instances", "backups"} <= tables
