"""Texts in the reader's language: ``t()``, stored messages and plural forms (spec panel-i18n
"Stored messages are shown in the reader's language", "Dates, numbers and plurals follow the
language", design D2)."""

from __future__ import annotations

import textwrap

import pytest

from core import i18n, messages

EN = """
[_meta]
name = "English"

[message]
unknown = "This message comes from another panel version ({key}). Details: {details}"

[exit]
unknown = "The game stopped with exit code {code} ({hex})."

[backup.restored]
one = "Restored {count} file."
other = "Restored {count} files."

[state]
running = "Running"

[job.failed]
server_not_stopped = "The server is {state}; stop it first."
"""

ES = """
[_meta]
name = "Español"

[message]
unknown = "Este mensaje viene de otra versión del panel ({key}). Detalles: {details}"

[exit]
unknown = "El juego se detuvo con el código de salida {code} ({hex})."

[backup.restored]
one = "Restaurado {count} archivo."
other = "Restaurados {count} archivos."

[state]
running = "En marcha"

[job.failed]
server_not_stopped = "El servidor está «{state}»; detenlo primero."
"""


@pytest.fixture
def two_languages(tmp_path, monkeypatch):
    folder = tmp_path / "locales"
    folder.mkdir()
    (folder / "en.toml").write_text(textwrap.dedent(EN), encoding="utf-8")
    (folder / "es.toml").write_text(textwrap.dedent(ES), encoding="utf-8")
    loaded = i18n.load_catalogs(folder)
    monkeypatch.setattr(i18n, "catalogs", lambda: loaded)


def test_a_text_in_each_language(two_languages):
    assert i18n.t("en", "exit.unknown", code=77, hex="0x4D") == "The game stopped with exit code 77 (0x4D)."
    assert i18n.t("es", "exit.unknown", code=77, hex="0x4D") == "El juego se detuvo con el código de salida 77 (0x4D)."


def test_an_unsupported_language_falls_back_to_english(two_languages):
    assert i18n.t("fr", "exit.unknown", code=1, hex="0x1").startswith("The game stopped")


def test_a_key_that_does_not_exist_is_a_programming_error(two_languages):
    with pytest.raises(KeyError):
        i18n.t("es", "no.such.key")


def test_one_stored_result_in_two_languages(two_languages):
    # Scenario: One result, two languages
    stored = messages.loads(messages.dumps({"key": "exit.unknown", "params": {"code": 77, "hex": "0x4D"}}))
    assert messages.render(stored, "en") == "The game stopped with exit code 77 (0x4D)."
    assert messages.render(stored, "es") == "El juego se detuvo con el código de salida 77 (0x4D)."


def test_a_stored_key_removed_by_a_later_version_is_shown_generically(two_languages):
    # Scenario: Key removed by a later version
    stored = {"key": "job.failed.gone", "params": {"code": 7, "path": "C:\\games"}}
    shown = messages.render(stored, "es")
    assert shown.startswith("Este mensaje viene de otra versión del panel (job.failed.gone)")
    assert "code=7" in shown and "path=C:\\games" in shown


def test_a_stored_message_with_wrong_parameters_still_renders(two_languages):
    assert messages.render({"key": "exit.unknown", "params": {}}, "en").startswith("The game stopped")


@pytest.mark.parametrize("lang, one, three", [
    ("en", "Restored 1 file.", "Restored 3 files."),
    ("es", "Restaurado 1 archivo.", "Restaurados 3 archivos."),
])
def test_plural_forms(two_languages, lang, one, three):
    # Scenario: Plural forms
    assert i18n.t(lang, "backup.restored", count=1) == one
    assert i18n.t(lang, "backup.restored", count=3) == three
    assert i18n.t(lang, "backup.restored", count=0) == three.replace("3", "0")


def test_a_language_form_missing_from_a_plural_entry_uses_other(two_languages):
    # Spanish has a "many" form (1 000 000) that the entry does not define.
    assert i18n.t("es", "backup.restored", count=1_000_000) == "Restaurados 1000000 archivos."


def test_a_plural_text_needs_its_count(two_languages):
    with pytest.raises(ValueError, match="count"):
        i18n.t("en", "backup.restored")


def test_a_state_parameter_is_shown_in_the_reader_language(two_languages):
    stored = {"key": "job.failed.server_not_stopped", "params": {"state": "running"}}
    assert messages.render(stored, "es") == "El servidor está «En marcha»; detenlo primero."
    assert i18n.t("en", "job.failed.server_not_stopped", state="running") == "The server is Running; stop it first."
    assert i18n.t("es", "job.failed.server_not_stopped", state="unknown_state").endswith("«unknown_state»; detenlo primero.")
