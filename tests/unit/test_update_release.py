"""Reading GitHub's latest release (spec panel-updates "A newer version is announced"; change
panel-updates D3, task 3.1). The answers come from a real recorded response."""

from __future__ import annotations

import hashlib

import pytest

from core import updates
from tests.fakes.fake_github import release_json


def test_the_release_and_its_package_are_read():
    release = updates.parse_release(release_json("1.3.0", package=b"the package"))
    assert release.version == "1.3.0" and release.tag == "v1.3.0"
    assert release.asset_name == "game-central-hub-1.3.0.zip"
    assert release.asset_url == "https://github.com/grojof/game-central-hub/releases/download/v1.3.0/game-central-hub-1.3.0.zip"
    assert release.size == len(b"the package")
    assert release.sha256 == hashlib.sha256(b"the package").hexdigest()
    assert release.notes.startswith("### Added")
    assert release.url.endswith("/releases/tag/v1.3.0")


def test_long_notes_are_capped():
    release = updates.parse_release(release_json(body="x" * 50_000))
    assert len(release.notes) <= updates.NOTES_LIMIT + 1


def test_a_release_without_this_projects_package_is_not_installable():
    with pytest.raises(updates.NotInstallable):
        updates.parse_release(release_json(asset=False))


@pytest.mark.parametrize("digest", [None, "", "md5:abc", "sha256:not-hex", "sha256:" + "a" * 63])
def test_a_package_without_a_sha256_digest_is_not_installable(digest):
    with pytest.raises(updates.NotInstallable):
        updates.parse_release(release_json(digest=digest))


@pytest.mark.parametrize("tag", ["1.3.0", "v1.3", "v1.3.0-beta", "latest"])
def test_a_tag_that_is_not_vX_Y_Z_is_ignored(tag):
    assert updates.parse_release(release_json(tag=tag)) is None


def test_a_draft_or_prerelease_is_ignored():
    data = release_json()
    data["prerelease"] = True
    assert updates.parse_release(data) is None
    data = release_json()
    data["draft"] = True
    assert updates.parse_release(data) is None


def test_no_test_reaches_github():
    with pytest.raises(AssertionError, match="GitHub"):
        updates.OPEN("https://api.github.com/", {}, 1)
