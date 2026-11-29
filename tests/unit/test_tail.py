"""Reading the end of a log and following it efficiently (spec server-console "The console reads
only what it needs", "The console copes with any output"; design D6)."""

from __future__ import annotations

import pytest

from core import tail


class _Counting:
    """A file object that counts the bytes read through it."""

    def __init__(self, handle, counter):
        self.handle, self.counter = handle, counter

    def read(self, size=-1):
        data = self.handle.read(size)
        self.counter["bytes"] += len(data)
        return data

    def __getattr__(self, name):
        return getattr(self.handle, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.handle.close()
        return False


@pytest.fixture
def reads(monkeypatch):
    counter = {"bytes": 0, "opens": 0}
    real = tail._open

    def counting(path):
        counter["opens"] += 1
        return _Counting(real(path), counter)
    monkeypatch.setattr(tail, "_open", counting)
    return counter


def _write(path, text: str | bytes):
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


# --- last_lines ------------------------------------------------------------------------------

def test_the_last_lines_of_a_small_file(tmp_path):
    log = _write(tmp_path / "a.log", "one\ntwo\nthree\nfour\n")
    result = tail.last_lines(log, 2)
    assert result.lines == ["three", "four"] and result.earlier_not_loaded is False


def test_fewer_lines_than_asked(tmp_path):
    log = _write(tmp_path / "a.log", "one\ntwo")
    result = tail.last_lines(log, 10)
    assert result.lines == ["one", "two"] and result.earlier_not_loaded is False


def test_a_large_log_is_read_from_the_end_within_the_byte_limit(tmp_path, reads):
    # Scenario: Large log (a few MB stand for the 500 MB of the spec; the bound is what matters)
    line = "Info: the world ticks along nicely at a steady pace\n"
    log = _write(tmp_path / "big.log", line * 100_000 + "the very last line\n")
    result = tail.last_lines(log, 500)
    assert result.lines[-1] == "the very last line" and len(result.lines) == 500
    assert reads["bytes"] <= 64 * 1024        # 500 short lines fit in one block from the end


def test_the_byte_limit_stops_reading_and_says_so(tmp_path, reads):
    log = _write(tmp_path / "wide.log", ("x" * 2000 + "\n") * 1000)
    result = tail.last_lines(log, 500, max_bytes=256 * 1024)
    assert reads["bytes"] <= 256 * 1024
    assert result.earlier_not_loaded is True and 0 < len(result.lines) < 500


def test_crlf_and_invalid_text(tmp_path):
    # Scenario: Binary garbage
    log = _write(tmp_path / "w.log", b"first\r\nbad \xff\xfe bytes\r\nlast\r\n")
    assert tail.last_lines(log, 5).lines == ["first", "bad �� bytes", "last"]


def test_a_very_long_line_is_cut_and_marked(tmp_path):
    log = _write(tmp_path / "long.log", "short\n" + "y" * 20_000 + "\n")
    lines = tail.last_lines(log, 5).lines
    assert lines[-1].startswith("y" * 100) and lines[-1].endswith(tail.CUT_MARK)
    assert len(lines[-1]) <= tail.MAX_LINE + len(tail.CUT_MARK)


def test_a_missing_file_has_no_lines(tmp_path):
    assert tail.last_lines(tmp_path / "nope.log", 10) is None


def test_lines_are_classified_by_level():
    assert tail.level("LogNet: Error: connection lost") == "error"
    assert tail.level("[2026] Fatal error!") == "error"
    assert tail.level("LogTemp: Warning: slow tick") == "warn"
    assert tail.level("Server started") == "info"


# --- Follower --------------------------------------------------------------------------------

def _append(path, text: str | bytes):
    with open(path, "ab") as handle:
        handle.write(text if isinstance(text, bytes) else text.encode("utf-8"))


def test_following_returns_only_what_was_appended(tmp_path, reads):
    log = _write(tmp_path / "a.log", "old 1\nold 2\n")
    follower = tail.Follower(log, start="end")
    assert follower.read().lines == []
    _append(log, "new 1\nnew 2\n")
    reads["bytes"] = 0
    assert follower.read().lines == ["new 1", "new 2"]
    assert reads["bytes"] == len("new 1\nnew 2\n")


def test_nothing_is_opened_while_the_file_does_not_change(tmp_path, reads):
    log = _write(tmp_path / "a.log", "line\n")
    follower = tail.Follower(log, start="end")
    reads["opens"] = 0
    for _ in range(5):
        follower.read()
    assert reads["opens"] == 0


def test_a_partial_line_waits_until_it_is_complete(tmp_path):
    log = _write(tmp_path / "a.log", "")
    follower = tail.Follower(log, start="start")
    _append(log, "half a li")
    assert follower.read().lines == []
    _append(log, "ne\nnext\n")
    assert follower.read().lines == ["half a line", "next"]


def test_the_rest_of_a_partial_line_is_flushed_at_the_end(tmp_path):
    log = _write(tmp_path / "a.log", "done\nno newline")
    follower = tail.Follower(log, start="start")
    assert follower.read(final=True).lines == ["done", "no newline"]


def test_an_emptied_file_is_followed_from_its_start(tmp_path):
    # Scenario: Log rotated (truncated in place)
    log = _write(tmp_path / "a.log", "a long first life of the file\n" * 10)
    follower = tail.Follower(log, start="end")
    _write(log, "fresh\n")
    assert follower.read().lines == ["fresh"]


def test_a_replaced_file_is_followed_from_its_start(tmp_path):
    # Scenario: Log rotated (a new file put in its place, even a longer one)
    log = _write(tmp_path / "a.log", "old\n")
    follower = tail.Follower(log, start="end")
    replacement = _write(tmp_path / "new.log", "brand new 1\nbrand new 2\nbrand new 3\n")
    log.unlink()
    replacement.rename(log)
    assert follower.read().lines == ["brand new 1", "brand new 2", "brand new 3"]


def test_each_read_is_bounded(tmp_path, reads):
    log = _write(tmp_path / "a.log", "")
    follower = tail.Follower(log, start="start", max_read=1024, skip_over=None)
    _append(log, ("z" * 99 + "\n") * 50)          # 5,000 bytes
    reads["bytes"] = 0
    first = follower.read()
    assert reads["bytes"] <= 1024 and 0 < len(first.lines) <= 11
    seen = len(first.lines)
    while (more := follower.read().lines):
        seen += len(more)
    assert seen == 50                            # caught up over the following reads, nothing lost


def test_a_burst_skips_ahead_and_says_how_much(tmp_path):
    # Scenario: Burst of output
    log = _write(tmp_path / "a.log", "")
    follower = tail.Follower(log, start="start", max_read=64 * 1024, skip_over=1024 * 1024)
    _append(log, ("w" * 99 + "\n") * 30_000 + "the latest line\n")   # about 3 MB at once
    chunk = follower.read()
    assert chunk.skipped > 2_000_000 and chunk.lines[-1] == "the latest line"
    assert all(line == "w" * 99 for line in chunk.lines[:-1])          # no torn line after the skip


def test_a_long_line_is_cut_while_following(tmp_path):
    log = _write(tmp_path / "a.log", "")
    follower = tail.Follower(log, start="start")
    _append(log, "q" * 30_000)
    assert follower.read().lines == []            # still waiting for its end
    _append(log, "q" * 30_000 + "\nafter\n")
    lines = follower.read().lines
    assert lines[0].endswith(tail.CUT_MARK) and len(lines[0]) <= tail.MAX_LINE + len(tail.CUT_MARK)
    assert lines[1:] == ["after"]


def test_a_missing_file_is_waited_for(tmp_path):
    log = tmp_path / "later.log"
    follower = tail.Follower(log, start="end")
    assert follower.read().lines == [] and follower.exists is False
    _write(log, "first line\n")
    assert follower.read().lines == ["first line"] and follower.exists is True
