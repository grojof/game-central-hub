"""Language catalogs: loading, structure and completeness (spec panel-i18n "Translations are
complete", design D1). Each case writes its own catalog folder."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from core import i18n

EN = """
[_meta]
name = "English"

[job.failed]
not_downloaded = "SteamCMD finished, but the game is not in {path}."

[backup.restored]
one = "Restored {count} file."
other = "Restored {count} files."
"""

ES = """
[_meta]
name = "Español"

[job.failed]
not_downloaded = "SteamCMD terminó, pero el juego no está en {path}."

[backup.restored]
one = "Restaurado {count} archivo."
other = "Restaurados {count} archivos."
"""


def _folder(tmp_path: Path, **files: str) -> Path:
    folder = tmp_path / "locales"
    folder.mkdir(exist_ok=True)
    for code, text in files.items():
        (folder / f"{code}.toml").write_text(textwrap.dedent(text), encoding="utf-8")
    return folder


def _problems(tmp_path, **files):
    return i18n.check_complete(i18n.load_catalogs(_folder(tmp_path, **files)))


# --- loading and structure --------------------------------------------------------------------

def test_languages_are_discovered_from_the_folder_with_their_names(tmp_path):
    catalogs = i18n.load_catalogs(_folder(tmp_path, en=EN, es=ES))
    assert sorted(catalogs) == ["en", "es"]
    assert catalogs["es"].name == "Español"
    assert catalogs["en"].texts["job.failed.not_downloaded"].startswith("SteamCMD finished")
    assert catalogs["en"].texts["backup.restored"] == {"one": "Restored {count} file.",
                                                       "other": "Restored {count} files."}


def test_english_is_required(tmp_path):
    with pytest.raises(i18n.CatalogError, match="en.toml"):
        i18n.load_catalogs(_folder(tmp_path, es=ES))


def test_a_catalog_needs_a_language_name(tmp_path):
    with pytest.raises(i18n.CatalogError, match=r"es\.toml.*_meta\.name"):
        i18n.load_catalogs(_folder(tmp_path, en=EN, es='[job]\nx = "y"\n'))


def test_a_key_cannot_be_both_a_text_and_a_group(tmp_path):
    clash = EN + '\n[job]\nfailed = "a text where a group already is"\n'
    with pytest.raises(i18n.CatalogError, match="en.toml"):
        i18n.load_catalogs(_folder(tmp_path, en=clash))


def test_a_plural_entry_needs_other(tmp_path):
    bad = EN.replace('other = "Restored {count} files."', "")
    with pytest.raises(i18n.CatalogError, match=r"backup\.restored.*other"):
        i18n.load_catalogs(_folder(tmp_path, en=bad))


def test_a_table_mixing_plural_forms_and_other_keys_is_rejected(tmp_path):
    bad = EN + '\n[mixed]\none = "1"\nother = "n"\nlabel = "not a plural form"\n'
    with pytest.raises(i18n.CatalogError, match="mixed"):
        i18n.load_catalogs(_folder(tmp_path, en=bad))


def test_values_must_be_text(tmp_path):
    with pytest.raises(i18n.CatalogError, match=r"job\.failed\.count"):
        i18n.load_catalogs(_folder(tmp_path, en=EN.replace("[backup.restored]", "count = 3\n\n[backup.restored]")))


@pytest.mark.parametrize("value", ['""', '"  "'])
def test_empty_texts_are_rejected(tmp_path, value):
    # Scenario: empty translation
    bad = ES.replace('"SteamCMD terminó, pero el juego no está en {path}."', value)
    with pytest.raises(i18n.CatalogError, match=r"es\.toml.*job\.failed\.not_downloaded"):
        i18n.load_catalogs(_folder(tmp_path, en=EN, es=bad))


def test_invalid_toml_names_the_file(tmp_path):
    with pytest.raises(i18n.CatalogError, match="es.toml"):
        i18n.load_catalogs(_folder(tmp_path, en=EN, es="[_meta\nname = 1"))


# --- completeness ------------------------------------------------------------------------------

def test_a_complete_translation_has_no_problems(tmp_path):
    assert _problems(tmp_path, en=EN, es=ES) == []


def test_missing_translation(tmp_path):
    # Scenario: Missing translation
    problems = _problems(tmp_path, en=EN, es=ES.replace('[backup.restored]\none = "Restaurado {count} archivo."\n'
                                                        'other = "Restaurados {count} archivos."', ""))
    assert problems == ["es: missing backup.restored"]


def test_parameter_dropped_or_renamed(tmp_path):
    # Scenario: Parameter mismatch
    renamed = ES.replace("está en {path}.", "está en {folder}.")
    assert _problems(tmp_path, en=EN, es=renamed) == [
        "es: job.failed.not_downloaded uses {folder} instead of {path}"]


def test_a_translation_must_keep_plural_forms_where_english_has_them(tmp_path):
    flat = ES.replace('[backup.restored]\none = "Restaurado {count} archivo."\nother = "Restaurados {count} archivos."',
                      '[backup]\nrestored = "Restaurados {count} archivos."')
    assert _problems(tmp_path, en=EN, es=flat) == ["es: backup.restored must have plural forms like English"]


def test_a_plural_form_the_language_does_not_have_is_reported(tmp_path):
    extra = ES.replace('other = "Restaurados {count} archivos."',
                       'other = "Restaurados {count} archivos."\nfew = "Unos pocos {count}."')
    assert _problems(tmp_path, en=EN, es=extra) == ["es: backup.restored has plural form 'few', which es does not use"]


def test_keys_only_in_a_translation_are_reported(tmp_path):
    assert _problems(tmp_path, en=EN, es=ES + '\n[old]\ntext = "Ya no existe"\n') == [
        "es: old.text is not in English"]


def test_the_repository_catalogs_are_complete():
    from core import driver_texts
    from core.driver_loader import list_drivers, load_drivers

    load_drivers()
    drivers = {key: text for d in list_drivers() for key, text in driver_texts.source_texts(d).items()}
    catalogs = i18n.load_catalogs(i18n.LOCALES_DIR)
    assert {"en", "es"} <= set(catalogs)
    assert i18n.check_complete(catalogs, extra_source=drivers) == []
