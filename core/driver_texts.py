"""Game driver texts in the reader's language (design D4).

Each driver keeps its English texts in its own file (the source). Translations live in the
language catalogs under keys derived from the driver: ``driver.<driver>.name``,
``driver.<driver>.description`` and, for each configuration field,
``driver.<driver>.field.<key>.label|help|placeholder`` and ``...field.<key>.option.<value>``.
"""

from __future__ import annotations

import re

from core import i18n
from drivers.base import GameDriver


def _segment(value: str) -> str:
    """A catalog key segment for a field key or option value (``ServerName`` -> ``servername``)."""
    return re.sub(r"[^a-z0-9_]", "_", str(value).lower()) or "_"


def field_key(driver: GameDriver, field_name: str) -> str:
    return f"driver.{_segment(driver.driver_name)}.field.{_segment(field_name)}"


def source_texts(driver: GameDriver) -> dict[str, str]:
    """Every English text of ``driver`` under its derived key (empty texts are left out)."""
    base = f"driver.{_segment(driver.driver_name)}"
    texts = {f"{base}.name": driver.display_name, f"{base}.description": driver.description}
    for config_field in driver.get_config_schema():
        prefix = field_key(driver, config_field.key)
        texts[f"{prefix}.label"] = config_field.label
        texts[f"{prefix}.help"] = config_field.help_text
        texts[f"{prefix}.placeholder"] = config_field.placeholder
        for value, label in config_field.options:
            texts[f"{prefix}.option.{_segment(value)}"] = label
    return {key: text for key, text in texts.items() if text and text.strip()}


def text(lang: str, key: str, english: str) -> str:
    """The translation of a driver text, or its English source."""
    if not english:
        return english
    entry = i18n.catalogs().get(lang, i18n.catalogs()[i18n.SOURCE]).texts.get(key)
    return entry if isinstance(entry, str) else english


def name(lang: str, driver: GameDriver) -> str:
    return text(lang, f"driver.{_segment(driver.driver_name)}.name", driver.display_name)


def description(lang: str, driver: GameDriver) -> str:
    return text(lang, f"driver.{_segment(driver.driver_name)}.description", driver.description)


def fields(lang: str, driver: GameDriver) -> list[dict]:
    """The driver's configuration fields as dicts, with their texts in ``lang``."""
    shown = []
    for config_field in driver.get_config_schema():
        prefix = field_key(driver, config_field.key)
        shown.append({
            "key": config_field.key, "type": config_field.type, "default": config_field.default,
            "required": config_field.required,
            "label": text(lang, f"{prefix}.label", config_field.label),
            "help_text": text(lang, f"{prefix}.help", config_field.help_text),
            "placeholder": text(lang, f"{prefix}.placeholder", config_field.placeholder),
            "options": [(value, text(lang, f"{prefix}.option.{_segment(value)}", label))
                        for value, label in config_field.options],
        })
    return shown
