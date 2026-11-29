"""The build of a game on Steam and in its installation (spec game-updates "The panel checks each
Steam game for an update"; change game-updates-and-disk D1, task 1.2). Real recorded output."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import game_updates, steamcmd_job

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


def _recorded(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_the_public_build_is_read_from_the_recorded_output():
    assert game_updates.parse_build(_recorded("app-info-2278520.txt"), 2278520) == 26430253


def test_the_build_is_the_branches_one_not_a_depot_manifest():
    # Each depot also has a "manifests" -> "public" entry (a manifest id), which is not the build.
    text = _recorded("app-info-2278520.txt")
    assert '"manifests"' in text and game_updates.parse_build(text, 2278520) == 26430253


def test_an_app_that_does_not_exist_is_a_failure_with_the_last_lines():
    with pytest.raises(game_updates.CheckFailed) as excinfo:
        game_updates.parse_build(_recorded("app-info-unknown.txt"), 999999990)
    assert "999999990" in str(excinfo.value) or "Verificando" in str(excinfo.value)


def test_output_for_another_app_is_a_failure():
    with pytest.raises(game_updates.CheckFailed):
        game_updates.parse_build(_recorded("app-info-2278520.txt"), 1963720)


@pytest.mark.parametrize("change", [
    ('"buildid"\t\t"26430253"', '"buildid"\t\t"latest"'),
    ('"branches"', '"leaves"'),
    ('"public"\n\t\t\t{\n\t\t\t\t"buildid"', '"beta"\n\t\t\t{\n\t\t\t\t"buildid"'),
])
def test_a_missing_or_malformed_build_is_a_failure(change):
    text = _recorded("app-info-2278520.txt")
    assert change[0] in text, change[0]
    with pytest.raises(game_updates.CheckFailed):
        game_updates.parse_build(text.replace(change[0], change[1], 1), 2278520)


def test_garbage_is_a_failure():
    with pytest.raises(game_updates.CheckFailed):
        game_updates.parse_build("Connecting anonymously to Steam Public...FAILED (No Connection)\n", 2278520)


def test_the_manifest_gives_the_installed_build():
    state = steamcmd_job.read_manifest(FIXTURES / "appmanifest_1963720.acf")
    assert state.build_id == 26331994
    assert steamcmd_job.read_manifest(FIXTURES / "appmanifest_1963720.during-1.acf").build_id == 0


@pytest.mark.parametrize("installed, latest, pending", [
    (26331994, 26430253, True), (26430253, 26430253, False), (26430253, 26331994, False),
    (None, 26430253, False), (26331994, None, False), (0, 26430253, False),
])
def test_pending_only_when_steam_has_a_later_build(installed, latest, pending):
    assert game_updates.is_pending(installed, latest) is pending
