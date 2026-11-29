"""The panel's own version (spec panel-updates "The panel shows its version"; change panel-updates
D1, task 2.1)."""

from __future__ import annotations

import pytest

from core import version


def test_a_release_package_has_its_version(tmp_path):
    (tmp_path / "VERSION").write_text("1.2.0\n", encoding="ascii")
    found = version.installed(tmp_path)
    assert found.release and found.number == "1.2.0" and found.stamp is None


def test_a_deploy_from_a_checkout_is_a_development_build_with_its_stamp(tmp_path):
    (tmp_path / "DEPLOYED_VERSION.txt").write_text("2026-11-29 18:00 (3b13280)", encoding="ascii")
    found = version.installed(tmp_path)
    assert not found.release and found.number is None and found.stamp == "2026-11-29 18:00 (3b13280)"


def test_nothing_is_a_development_build_without_a_stamp(tmp_path):
    found = version.installed(tmp_path)
    assert not found.release and found.number is None and found.stamp is None


@pytest.mark.parametrize("text", ["1.2", "v1.2.0", "1.2.0-beta", "", "one"])
def test_a_malformed_version_file_counts_as_development(tmp_path, text):
    (tmp_path / "VERSION").write_text(text, encoding="ascii")
    assert not version.installed(tmp_path).release


@pytest.mark.parametrize("newer, older", [("1.10.0", "1.9.3"), ("2.0.0", "1.99.99"), ("1.2.1", "1.2.0")])
def test_versions_compare_as_numbers(newer, older):
    assert version.is_newer(newer, version.Version(number=older, release=True))
    assert not version.is_newer(older, version.Version(number=newer, release=True))


def test_the_same_version_is_not_newer():
    assert not version.is_newer("1.2.0", version.Version(number="1.2.0", release=True))


def test_any_release_is_newer_than_a_development_build():
    assert version.is_newer("1.0.0", version.Version(number=None, release=False))


@pytest.mark.parametrize("text, parsed", [("1.2.0", (1, 2, 0)), ("v1.2.0", None), ("1.2", None), (None, None)])
def test_parse(text, parsed):
    assert version.parse(text) == parsed


def test_the_panel_reads_its_own_folder():
    assert version.APP_DIR.joinpath("main.py").exists()
