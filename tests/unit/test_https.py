"""The panel's own HTTPS requests trust what Windows trusts (spec panel-security "Outgoing HTTPS
trusts what Windows trusts"; change update-safety D3, task 3.1)."""

from __future__ import annotations

import re
import ssl
from pathlib import Path

import pytest
import truststore

from core import https

REPO = Path(__file__).resolve().parents[2]


def test_the_context_is_windows_trust_with_full_verification():
    context = https.context()
    assert isinstance(context, truststore.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        raise OSError("recorded")


def test_detect_opens_through_the_shared_opener(monkeypatch):
    from core import connection
    recorder = Recorder()
    monkeypatch.setattr(https, "urlopen", recorder)
    with pytest.raises(connection.DetectError):
        connection.detect_public_address()
    assert recorder.calls and recorder.calls[0][0] == connection.TRACE_URL


def test_the_update_check_opens_through_the_shared_opener():
    from core import updates
    assert updates._open.__module__ == "core.updates"
    source = Path(updates.__file__).read_text(encoding="utf-8")
    assert "https.urlopen(" in source


def test_the_steamcmd_download_opens_through_the_shared_opener(monkeypatch, tmp_path):
    from core import steamcmd_manager
    recorder = Recorder()
    monkeypatch.setattr(https, "urlopen", recorder)
    with pytest.raises(OSError):
        steamcmd_manager.download_zip(tmp_path / "steamcmd.zip")
    assert recorder.calls[0][0] == steamcmd_manager.STEAMCMD_ZIP_URL


def test_no_module_opens_https_any_other_way():
    banned = re.compile(r"\burlopen\(|\burlretrieve\(|create_default_context\(")
    offenders = []
    for path in [*REPO.glob("*.py"), *(REPO / "core").glob("*.py"), *(REPO / "routers").glob("*.py"),
                 *(REPO / "drivers").glob("*.py")]:
        if path.name == "https.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if banned.search(line) and "https.urlopen(" not in line:
                offenders.append(f"{path.relative_to(REPO)}:{number}: {line.strip()}")
    assert offenders == []


def test_a_certificate_error_stays_a_failure(monkeypatch):
    from core import connection

    def untrusted(url, headers, timeout):
        raise ssl.SSLCertVerificationError(1, "certificate verify failed: unable to get local issuer certificate")

    monkeypatch.setattr(https, "urlopen", untrusted)
    with pytest.raises(connection.DetectError) as excinfo:
        connection.detect_public_address()
    assert "certificate verify failed" in str(excinfo.value)
