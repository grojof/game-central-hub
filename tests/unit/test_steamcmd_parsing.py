"""Parsing recorded SteamCMD output, its content log and app manifests (design D5.3-D5.5).

Every expectation here comes from tests/fixtures/steamcmd (real output, see its README).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core import steamcmd_job as sj

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


def _text(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("fixture, app_id, outcome, reason", [
    ("install-1007-validate.txt", 1007, "installed", None),
    ("update-1007-up-to-date.txt", 1007, "up_to_date", None),
    ("install-70-no-subscription.txt", 70, "failed", "No subscription"),
    ("install-invalid-app.txt", 999999999, "failed", "Missing configuration"),
    ("download-1963720.txt", 1963720, "installed", None),
])
def test_the_result_line(fixture, app_id, outcome, reason):
    result = sj.parse_result(_text(fixture), app_id)
    assert (result.outcome, result.reason) == (outcome, reason)


@pytest.mark.parametrize("fixture", ["first-run-self-update.txt", "second-run-quit.txt"])
def test_a_session_without_an_app_update_has_no_result(fixture):
    assert sj.parse_result(_text(fixture), 1007).outcome is None


def test_the_result_must_be_for_the_requested_app():
    assert sj.parse_result(_text("download-1963720.txt"), 1007).outcome is None


def test_localised_lines_are_never_needed():
    # The self-check lines are in the Windows display language; removing them changes nothing.
    text = "\n".join(line for line in _text("install-1007-validate.txt").splitlines() if not line.startswith("["))
    assert sj.parse_result(text, 1007).outcome == "installed"


def test_content_log_phases_follow_the_download():
    lines = _text("download-1963720.content_log.txt").splitlines()
    phases = [p for p in (sj.content_log_phase(line, 1963720) for line in lines) if p]
    # Collapse repeats to see the order
    order = [p for i, p in enumerate(phases) if i == 0 or p != phases[i - 1]]
    assert "downloading" in order and "verifying" in order and "committing" in order
    assert order.index("downloading") < order.index("verifying") < order.index("committing")
    assert order[-1] == "finished"


def test_content_log_lines_of_other_apps_are_ignored():
    line = "[2026-11-28 19:46:07] AppID 1963720 App update changed : Running Update,Downloading,Staging,"
    assert sj.content_log_phase(line, 1007) is None
    assert sj.content_log_phase(line, 1963720) == "downloading"


def test_manifest_of_a_complete_install():
    state = sj.read_manifest(FIX / "appmanifest_1963720.acf")
    assert state.state_flags == 4 and state.update_result == 0
    assert state.bytes_to_stage == 485323820 and state.fully_installed


def test_manifest_written_when_the_update_starts():
    state = sj.read_manifest(FIX / "appmanifest_1963720.during-1.acf")
    assert state.state_flags == 1026 and not state.fully_installed
    assert state.bytes_to_stage == 485323820 and state.bytes_downloaded == 0


def test_keyvalues_nesting_and_escapes():
    data = sj.parse_keyvalues(_text("appmanifest_1963720.acf"))
    app = data["AppState"]
    assert app["appid"] == "1963720"
    assert app["LauncherPath"] == "C:\\gamehub\\steamcmd\\steamcmd.exe"
    assert "1004" in app["InstalledDepots"] and app["InstalledDepots"]["1004"]["size"] == "67863136"


def test_a_missing_or_damaged_manifest_reads_as_none(tmp_path):
    assert sj.read_manifest(tmp_path / "nope.acf") is None
    broken = tmp_path / "broken.acf"
    broken.write_text('"AppState"\n{\n\t"StateFlags"\t\t"4"\n', encoding="utf-8")  # unterminated
    assert sj.read_manifest(broken) is None


@pytest.mark.parametrize("on_disk, total, expected", [
    (0, 485323820, 0.0),
    (242661910, 485323820, 50.0),
    (485323820, 485323820, 99.0),   # capped until the result is known
    (600000000, 485323820, 99.0),
    (10, 0, None),                  # total unknown
    (10, None, None),
])
def test_progress_from_bytes_on_disk(on_disk, total, expected):
    assert sj.progress_percent(on_disk, total) == expected
