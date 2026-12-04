"""The Detect request (design D7): fixed HTTPS URL, certificate verified by Windows (core.https,
change update-safety), short timeout, bounded read. ``urlopen`` is replaced; nothing leaves the
machine."""

from __future__ import annotations

import ssl
import urllib.request

import truststore

from core import connection


class _Answer:
    def __init__(self, body: bytes):
        self.body, self.asked = body, []

    def read(self, size=-1):
        self.asked.append(size)
        return self.body if size < 0 else self.body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_request_is_verified_https_with_a_timeout_and_a_bounded_read(monkeypatch):
    seen = {}
    answer = _Answer(b"ip=203.0.113.7\n" + b"x" * 10_000)

    def fake_urlopen(url, timeout=None, context=None):
        seen.update(url=url, timeout=timeout, context=context)
        return answer

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    text = connection.fetch_trace(connection.DETECT_TIMEOUT)
    assert seen["url"].full_url == "https://1.1.1.1/cdn-cgi/trace" and seen["timeout"] == connection.DETECT_TIMEOUT
    assert isinstance(seen["context"], truststore.SSLContext)
    assert seen["context"].verify_mode == ssl.CERT_REQUIRED and seen["context"].check_hostname
    assert answer.asked == [4096] and len(text) == 4096


def test_detection_reads_the_ip_line(monkeypatch):
    monkeypatch.setattr(connection, "fetch_trace", lambda timeout: "h=1.1.1.1\nip=2001:db8:0::7\nloc=ES\n")
    assert connection.detect_public_address() == "2001:db8::7"
