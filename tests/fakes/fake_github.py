"""A fake of the two GitHub endpoints the panel uses for updates (change panel-updates D3, D5).

Answers are built from a real ``releases/latest`` response recorded in
tests/fixtures/github_release_latest.json, with the tag and the asset renamed to this project's.
``FakeGitHub`` replaces ``core.updates.OPEN``: it serves registered URLs, can redirect, and records
every request (URL and headers).
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
from pathlib import Path

RECORDED = Path(__file__).resolve().parents[1] / "fixtures" / "github_release_latest.json"
LATEST = "https://api.github.com/repos/grojof/game-central-hub/releases/latest"


def release_json(version: str = "1.3.0", body: str = "### Added\n\n- Something new.", package: bytes | None = b"zip",
                 digest: str | None = "auto", asset: bool = True, tag: str | None = None) -> dict:
    data = json.loads(RECORDED.read_text(encoding="utf-8"))
    data.pop("_recorded", None)
    tag = tag or f"v{version}"
    data["tag_name"] = tag
    data["name"] = f"Game Central Hub {version}"
    data["html_url"] = f"https://github.com/grojof/game-central-hub/releases/tag/{tag}"
    data["body"] = body
    first = copy.deepcopy(data["assets"][0])
    name = f"game-central-hub-{version}.zip"
    first["name"] = name
    first["browser_download_url"] = f"https://github.com/grojof/game-central-hub/releases/download/{tag}/{name}"
    first["content_type"] = "application/zip"
    first["size"] = len(package or b"")
    first["digest"] = ("sha256:" + hashlib.sha256(package or b"").hexdigest()) if digest == "auto" else digest
    other = data["assets"][1]
    data["assets"] = [first, other] if asset else [other]
    return data


class _Response(io.BytesIO):
    def __init__(self, body: bytes, final_url: str):
        super().__init__(body)
        self._url = final_url

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeGitHub:
    def __init__(self) -> None:
        self.routes: dict[str, tuple[bytes, str]] = {}
        self.requests: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def serve_release(self, release: dict, package: bytes | None = None, final_url: str | None = None) -> None:
        self.routes[LATEST] = (json.dumps(release).encode("utf-8"), LATEST)
        if package is not None:
            url = release["assets"][0]["browser_download_url"]
            self.routes[url] = (package, final_url or "https://release-assets.githubusercontent.com/github-production/x")

    def __call__(self, url: str, headers: dict, timeout: float):
        self.requests.append((url, dict(headers)))
        if self.error is not None:
            raise self.error
        if url not in self.routes:
            raise OSError(f"HTTP Error 404: Not Found ({url})")
        body, final_url = self.routes[url]
        return _Response(body, final_url)
