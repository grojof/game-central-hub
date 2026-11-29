"""Game driver texts: English in the driver, every one translated under its derived key (spec
panel-i18n "Driver texts without translation", "Game driver texts are translated"; design D4)."""

from __future__ import annotations

import pytest

from core import driver_texts, i18n
from core.driver_loader import list_drivers, load_drivers

load_drivers()
DRIVERS = sorted(list_drivers(), key=lambda d: d.driver_name)


@pytest.mark.parametrize("driver", DRIVERS, ids=lambda d: d.driver_name)
def test_every_driver_text_has_a_translation_in_every_language(driver):
    catalogs = i18n.catalogs()
    for code, catalog in catalogs.items():
        if code == i18n.SOURCE:
            continue
        missing = [key for key in driver_texts.source_texts(driver) if key not in catalog.texts]
        assert missing == [], f"{code}: {driver.driver_name} texts without translation: {missing}"


@pytest.mark.parametrize("driver", DRIVERS, ids=lambda d: d.driver_name)
def test_driver_texts_in_the_code_are_english(driver):
    # English is the source: the code holds no Spanish (ASCII also keeps them printable everywhere).
    for key, text in driver_texts.source_texts(driver).items():
        assert text.isascii(), f"{key}: {text!r}"


def test_translations_without_a_driver_text_are_reported():
    known = {key for driver in DRIVERS for key in driver_texts.source_texts(driver)}
    for code, catalog in i18n.catalogs().items():
        stale = [key for key in catalog.texts if key.startswith("driver.") and key not in known]
        assert stale == [], f"{code}: translations of driver texts that no longer exist: {stale}"


def test_the_fields_shown_use_the_translation_and_keep_values():
    enshrouded = next(d for d in DRIVERS if d.driver_name == "enshrouded")
    english = {f["key"]: f for f in driver_texts.fields("en", enshrouded)}
    spanish = {f["key"]: f for f in driver_texts.fields("es", enshrouded)}
    assert english.keys() == spanish.keys()
    for key, field in english.items():
        assert [v for v, _ in field["options"]] == [v for v, _ in spanish[key]["options"]]
        assert field["type"] == spanish[key]["type"] and field["default"] == spanish[key]["default"]
