"""Regression tests for the panel's HTTP security properties (spec panel-security).

They guard the advisories fixed by pinning starlette >= 1.10 and python-multipart >= 0.0.34
(GHSA-wqp7-x3pw-xc5r UNC paths in StaticFiles, GHSA-86qp-5c8j-p5mr Host header vs request.url.path,
multipart DoS advisories), so they keep holding whatever the library versions.
"""

from __future__ import annotations

import io
import os
import time
import zipfile

import pytest


# --- Requirement: Static files stay inside the static folder -------------------------------

def test_a_normal_static_file_is_served(app_client):
    # Scenario: Normal static file
    response = app_client.get("/static/js/htmx.min.js")
    assert response.status_code == 200 and len(response.content) > 1000


@pytest.mark.parametrize("path", [
    "/static/..%2Fmain.py",
    "/static/%2e%2e/%2e%2e/main.py",
    "/static/..%5Cmain.py",
    "/static/js/..%2F..%2F..%2Fmain.py",
])
def test_traversal_out_of_the_static_folder_is_rejected(app_client, path):
    # Scenario: Traversal attempt
    response = app_client.get(path)
    assert response.status_code in (400, 404)
    assert b"FastAPI" not in response.content  # main.py's content never leaks


@pytest.mark.parametrize("path", [
    "/static/%5C%5C127.0.0.1%5Cc$%5Cwindows%5Cwin.ini",
    "/static/%5C%5Cattacker.invalid%5Cshare%5Cx.css",
    "/static/js/%5C%5C127.0.0.1%5Cshare%5Cx",
])
def test_unc_paths_are_rejected_without_touching_the_network(app_client, monkeypatch, path):
    # Scenario: UNC path attempt. GHSA-wqp7: os.path.realpath() on a UNC path opens an SMB
    # connection (leaking NTLM credentials) before any containment check. Record every path that
    # reaches realpath/stat and never let a UNC path hit the real functions, so even a
    # vulnerable version cannot make this test touch the network.
    unc_calls: list[str] = []
    real_realpath, real_stat = os.path.realpath, os.stat

    def is_unc(p) -> bool:
        return os.fspath(p).startswith(("\\\\", "//"))

    def guarded_realpath(p, *args, **kwargs):
        if is_unc(p):
            unc_calls.append(os.fspath(p))
            return os.fspath(p)
        return real_realpath(p, *args, **kwargs)

    def guarded_stat(p, *args, **kwargs):
        if is_unc(p):
            unc_calls.append(os.fspath(p))
            raise FileNotFoundError(p)
        return real_stat(p, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", guarded_realpath)
    monkeypatch.setattr(os, "stat", guarded_stat)
    response = app_client.get(path)
    assert response.status_code in (400, 404)
    assert unc_calls == [], f"the server tried to resolve network paths: {unc_calls}"


# --- Requirement: Access control ignores client-controlled host information ----------------

@pytest.mark.parametrize("host", ["testserver/static", "testserver/login", "testserver/static/..", "x/ws/"])
def test_a_forged_host_header_cannot_make_a_protected_page_public(app_client, host):
    # Scenario: Forged Host header
    response = app_client.get("/settings", headers={"Host": host}, follow_redirects=False)
    assert response.status_code in (302, 400)
    if response.status_code == 302:   # to the login page, returning to /settings afterwards
        assert response.headers["location"] == "/login?next=%2Fsettings"


@pytest.mark.parametrize("headers", [
    {"X-Forwarded-Host": "testserver/static"},
    {"X-Forwarded-Prefix": "/static"},
    {"X-Forwarded-Host": "evil.invalid", "X-Forwarded-Proto": "https"},
])
def test_forwarded_headers_cannot_make_a_protected_page_public(app_client, headers):
    # Scenario: Forwarded headers
    response = app_client.get("/settings", headers=headers, follow_redirects=False)
    assert response.status_code == 302 and response.headers["location"] == "/login?next=%2Fsettings"


# --- Requirement: Multipart uploads are bounded -------------------------------------------

def _create_server(client) -> int:
    response = client.post("/servers", data={"name": "Sec Test", "driver_name": "enshrouded",
                                             "install_path": "unused"}, follow_redirects=False)
    assert response.status_code == 303
    return int(response.headers["location"].rsplit("/", 1)[1])


def test_a_valid_backup_upload_is_stored_and_listed(logged_in_client, tmp_path):
    # Scenario: Valid backup upload
    sid = _create_server(logged_in_client)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as zf:
        zf.writestr("savegame/3ad85aea", b"world")
    response = logged_in_client.post(f"/servers/{sid}/backup/upload",
                                     files={"file": ("old.zip", payload.getvalue(), "application/zip")})
    assert response.status_code == 200 and "<tr" in response.text
    assert list((tmp_path / "gameservers" / "backups").glob("Sec_Test_upload_old_*.zip"))


def test_an_oversized_multipart_part_header_is_rejected_as_malformed(logged_in_client, tmp_path):
    # Scenario: Oversized multipart part header (GHSA-pp6c: no limit on part header size/count)
    sid = _create_server(logged_in_client)
    body = (b"--XYZ\r\n"
            b"Content-Disposition: form-data; name=\"file\"; filename=\"a.zip\"\r\n"
            b"X-Padding: " + b"A" * 1_000_000 + b"\r\n\r\n"
            b"PK\x05\x06" + b"\x00" * 18 + b"\r\n--XYZ--\r\n")
    response = logged_in_client.post(f"/servers/{sid}/backup/upload", content=body,
                                     headers={"Content-Type": "multipart/form-data; boundary=XYZ"})
    assert response.status_code == 400  # rejected by the parser, not processed as an upload
    assert not list((tmp_path / "gameservers" / "backups").glob("*.zip"))
    assert logged_in_client.get("/login").status_code == 200  # still serving


def test_a_pathological_urlencoded_login_body_is_answered_in_bounded_time(app_client):
    # Scenario: Pathological url-encoded form (GHSA-5rvq: quadratic ';' separator scan).
    # The login form is public, so this would be an unauthenticated CPU denial of service.
    body = b"a;" * 500_000  # ~1 MiB
    started = time.monotonic()
    response = app_client.post("/login", content=body,
                               headers={"Content-Type": "application/x-www-form-urlencoded"},
                               follow_redirects=False)
    elapsed = time.monotonic() - started
    assert 400 <= response.status_code < 500
    assert elapsed < 3, f"parsing took {elapsed:.1f}s"
    assert app_client.get("/login").status_code == 200  # still serving
