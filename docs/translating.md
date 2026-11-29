---
type: how-to
title: "Translating the panel"
description: "How the web panel's language catalogs work and how to fix a translation or add a new language."
tags: [i18n, translation, languages, catalogs]
audience: contributor
related: [architecture.md, setup-dev-windows.md, adding-drivers.md]
---

# Translating the panel

Every text the web panel shows comes from a language catalog in `locales/`: one TOML file per
language. `en.toml` is the source (English); `es.toml` is the Spanish translation. The panel
offers every language that has a file there, and a test fails when a translation is missing,
empty or breaks a placeholder, so an untranslated text cannot be merged.

The command-line tool (`manage.py`) and the deployment scripts are not translated.

## What a catalog looks like

```toml
[_meta]
name = "Español"            # the language's own name, shown in the selector

[job.failed]
executable_missing = "SteamCMD dio el juego por instalado, pero falta su programa de servidor {executable}. Haz una reparación."

[job.failed.stalled]        # a text that depends on a number: one entry per plural form
one = "SteamCMD dejó de trabajar durante un minuto (...)."
other = "SteamCMD dejó de trabajar durante {count} minutos (...)."
```

- **Keys** are the table names plus the entry name (`job.failed.executable_missing`). Never
  rename or translate them.
- **Placeholders** such as `{executable}` or `{count}` are filled in by the panel. Keep every
  one of them, spelled exactly as in English; you can move them inside the sentence.
- **Plural forms** use the CLDR categories of the language (`one`, `few`, `many`, `other`...).
  `other` is always required; a form you leave out uses `other`. English and Spanish only need
  `one` and `other`.
- A placeholder named `{state}` shows a server state; the panel translates it for you.
- Write `\n` for a line break inside a text.
- Do not put HTML in a text: the panel escapes everything.
- English stays ASCII (it is also printed on Windows PowerShell consoles); other languages are
  UTF-8.

## Game driver texts

The texts of each game's configuration fields (label, help, placeholder, options) and its
description are written in English in the driver file (`drivers/<game>.py`). Translations go in
the language file under keys derived from the driver: `driver.<driver>.description`,
`driver.<driver>.field.<key>.label`, `.help`, `.placeholder` and `.option.<value>`.

## Add a language

1. Copy `locales/en.toml` to `locales/<code>.toml`, where `<code>` is the language code (`fr`,
   `pt`, `de`...).
2. Set `_meta.name` to the language's own name (`Français`) and translate every text.
3. Add the driver texts as in `es.toml`.
4. Run the completeness test and fix what it reports:

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/unit/test_i18n_catalogs.py tests/unit/test_i18n_keys.py tests/unit/test_driver_texts.py
   ```

The language appears in the selector on the next panel start. Dates, numbers and plural rules
come from Babel's locale data for that code.

## Change or add an English text

Edit `en.toml` (or the driver) and the same key in every other language in the same pull request.
New texts are always added to `en.toml` first; code refers to them by key (`message("key", ...)`,
`t(lang, "key", ...)` in Python, `t('key')` in templates and page scripts).
