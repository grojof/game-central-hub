# panel-i18n Specification

## Purpose

Define which language the web panel shows, how it is chosen and remembered, and how every text,
date, number and stored message is shown in that language, with English as the source language
and complete translations for every supported language.

## Requirements

### Requirement: Every panel text comes from the language catalogs
Every text the web panel shows SHALL come from the catalog of the language in use: page and
fragment texts, labels, confirmations, alerts, messages returned by actions, texts written by the
page's scripts, SteamCMD and backup messages, states, job results and crash reasons. English SHALL
be the source catalog and Spanish a supported translation. The command-line tool and the
deployment scripts are not part of the web panel.

#### Scenario: A page in Spanish has no English panel text
- **GIVEN** a user whose language is Spanish
- **WHEN** they open any panel page (dashboard, server page with each tab, add server, settings, system, login)
- **THEN** every panel text on the page is the Spanish catalog text, verified by an automated test that renders each page with a marker catalog and finds no text outside it

#### Scenario: A page in English has no Spanish panel text
- **GIVEN** a user whose language is English
- **WHEN** they open any panel page
- **THEN** every panel text on the page is the English catalog text

### Requirement: Game and SteamCMD output is shown as produced
Lines produced by the games or by SteamCMD themselves (console, logs, last lines) SHALL be shown
as produced, never translated or altered.

#### Scenario: Game output is shown as produced
- **GIVEN** a crashed server whose last lines are in English
- **WHEN** a Spanish user opens its page
- **THEN** the crash reason is in Spanish and the game's last lines are unchanged

### Requirement: Game driver texts are translated
The description of every game driver and the labels, help texts, placeholders and option names of
its configuration fields SHALL be shown in the language in use.

#### Scenario: Configuration tab in Spanish
- **GIVEN** a Spanish user
- **WHEN** they open the configuration tab of a server of each driver, and the add-server page
- **THEN** every driver description, field label, help text, placeholder and option name is in Spanish

### Requirement: Translations are complete
Every supported language SHALL provide every key of the English catalog, each translation SHALL
use exactly the same named parameters as its English text, and no translation SHALL be empty.
Every key the panel uses SHALL exist in the English catalog. These checks SHALL run in the
automated test suite, so a missing or broken translation fails the build.

#### Scenario: Missing translation
- **GIVEN** a key that exists in English and not in Spanish
- **WHEN** the test suite runs
- **THEN** it fails naming the key and the language

#### Scenario: Parameter mismatch
- **GIVEN** a Spanish translation that drops or renames a parameter of the English text
- **WHEN** the test suite runs
- **THEN** it fails naming the key and the parameter

#### Scenario: Unknown key in use
- **GIVEN** panel code or a template that uses a key absent from the English catalog
- **WHEN** the test suite runs
- **THEN** it fails naming the key and where it is used

#### Scenario: Driver texts without translation
- **GIVEN** a game driver whose configuration field has a label, help text, placeholder or option without a Spanish translation
- **WHEN** the test suite runs
- **THEN** it fails naming the driver and the field

### Requirement: Language selection
The panel SHALL show each user one language. A user who has chosen a language SHALL always get
it. Before a choice exists, including on the login page, the panel SHALL use the first supported
language in the browser's preferred languages, and English when none is supported. Every page
SHALL offer a language selector; a choice made while logged in SHALL be saved in the user's
account and apply on every device. The page SHALL declare its language to the browser.

#### Scenario: First visit with a Spanish browser
- **GIVEN** a user without a saved language whose browser prefers `es-ES, en`
- **WHEN** they open the login page
- **THEN** it is in Spanish and declares the page language as Spanish

#### Scenario: Unsupported browser language
- **GIVEN** a user without a saved language whose browser prefers only `fr-FR`
- **WHEN** they open a page
- **THEN** it is in English

#### Scenario: Saved choice wins over the browser
- **GIVEN** a user who chose English and whose browser prefers Spanish
- **WHEN** they log in from another browser
- **THEN** the panel is in English

#### Scenario: Changing the language
- **WHEN** a logged-in user picks Spanish in the selector
- **THEN** the current page reloads in Spanish and the choice is saved in their account

#### Scenario: Invalid language requested
- **WHEN** a client asks to switch to a language code the panel does not support
- **THEN** the request is refused with status 422, nothing is saved and the language stays as it was

### Requirement: Stored messages are shown in the reader's language
Results and reasons the panel stores (job results, crash reasons, refusals) SHALL be stored as a
message key with its parameters, not as finished text, and SHALL be rendered in the language of
whoever reads them. A stored message whose key no longer exists SHALL still be shown, as a
generic text with its parameters, never as an error.

#### Scenario: One result, two languages
- **GIVEN** an install job that failed with a stored result
- **WHEN** an English user and a Spanish user open the server page
- **THEN** each sees the result in their own language with the same details

#### Scenario: Key removed by a later version
- **GIVEN** a stored crash reason whose key is not in the catalog any more
- **WHEN** the server page is opened
- **THEN** the page loads and shows a generic reason with the stored details

### Requirement: Dates, numbers and plurals follow the language
Dates and times, numbers, percentages and sizes SHALL be formatted with the conventions of the
language in use, in the server's local time zone, and texts that depend on a count SHALL use the
language's plural forms.

#### Scenario: Date and size in Spanish
- **GIVEN** a backup of 1536 KiB created on 28 November 2026 at 21:14 server time
- **WHEN** a Spanish user lists the backups
- **THEN** the date uses Spanish day/month order and the size uses a decimal comma (for example `1,5 MB`)

#### Scenario: Plural forms
- **WHEN** a page shows "1" and "3" of a counted item (for example restored files)
- **THEN** each uses the correct singular or plural form of the language
