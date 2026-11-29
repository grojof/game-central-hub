# Proposal

## Why

The panel mixes Spanish and English on the same page, loses most errors without a word, and
protects the whole server with `admin` / `admin` and an unlimited number of login attempts
(`analysis/2026-11-28-redesign.md` §2.2, §2.3, §4.4; decisions 7, 8 and 16). htmx 1.9 does not
show 4xx/5xx responses, so a refused restore, a failed configuration save or a refused delete
leaves the operator guessing, and an expired session puts the login page inside the status
badges. Change 2 made the server states and job results truthful and stored them as message keys;
this change makes the panel show them in the operator's language, show every refusal where it
happened, and closes the login gaps. It is the first half of `panel-ui-redesign` (§6 change 3,
split by the owner); the live updates and new components follow in change 3b on top of it.

## What Changes

- **English and Spanish interface (`panel-i18n`).** Every text the web panel shows comes from a
  per-language catalog: English is the source, Spanish the first translation. A test fails when a
  translation or one of its parameters is missing, so a new text cannot ship untranslated. Dates,
  numbers, sizes and plural forms follow the chosen language. On the first visit the panel uses the
  browser's language (Spanish if the browser prefers it, English otherwise); a selector changes it
  and the choice is saved in the user's account. Adding a language is copying a catalog file and
  translating it. Stored messages (job results, crash reasons) are rendered in the reader's
  language when shown. This covers templates, route messages, SteamCMD and backup messages, and
  the drivers' configuration labels, help texts and options.
- **htmx 1.9.12 → htmx 4 (owner's decision, replaces decision 10).** The vendored htmx file is
  the newest 4.x release that has been public for at least 14 days, checked by hash against the
  official release. All existing attributes, events and polling are migrated.
- **One way to show errors.** Every refused or failed action shows its reason on the page where
  the operator acted, without reloading, in an alert that screen readers announce, and the
  buttons it locked are usable again. Real status codes are used (404, 409, 422, 429, 500); the 12
  cases found in the inventory where an error is lost or shown wrongly are fixed (refused restore
  and cancel, failed config save, delete that navigates away after a refusal, SteamCMD install
  errors, network errors, unexpected errors that today end as a bare 500). When the session
  expires during an action or a poll, the whole page goes to the login page.
- **Safer login (`panel-auth`).** On the first login with the default admin password the panel
  requires a new password before anything else is reachable. The password can be changed from the
  settings page (current password required); changing it ends the other sessions. Repeated failed
  logins are slowed down and then temporarily locked, with a message saying when to retry.
- **BREAKING (operator-visible):** the interface opens in English unless the browser prefers
  Spanish; an installation still using `admin` / `admin` must set a new password at the next login.

**Out of scope**: live states, job progress and console through SSE, new components (status
badges with next steps, job cards, step guides, "how to connect"), the Hub page layout and the
"requires restart" hints, accessibility work beyond the alert region and the language attribute
(change 3b); translating `manage.py`, `deploy.bat` and the setup scripts (they stay as they are;
`deploy.ps1` parses `manage.py` output); multiple users (decision 7: one admin); HTTPS and exposing
the panel outside the local network (decision 8); moving driver texts into game profiles
(change 5).

**Operator impact**: the panel speaks one language at a time — Spanish for a Spanish browser,
English otherwise, switchable from any page. When something is refused (for example restoring a
backup while the game runs) the panel says why right where the button was, instead of doing
nothing. If the session expires, the panel goes back to the login page instead of showing it
inside a badge. If the panel still uses the default password, the next login asks for a new one;
guessing passwords gets locked out after a few attempts.

## Capabilities

### New Capabilities

- `panel-i18n`: which language the panel shows and how it is chosen and saved, the catalogs and
  their completeness, locale-aware dates, numbers, sizes and plurals, and stored messages rendered
  in the reader's language.
- `panel-ui`: how the web interface reports the outcome of actions — refusals and failures shown
  where the operator acted, controls unlocked after an error, session expiry handled for the whole
  page, unexpected errors — and the pinned, verified htmx it is built on. Change 3b adds its live
  updates and components to this capability.
- `panel-auth`: logging in and out, sessions, the mandatory password change while the default
  password is in use, changing the password from the panel, and limiting failed login attempts.

### Modified Capabilities

None. (`panel-security`'s static-file requirement keeps its example path: htmx 4 still ships as
`htmx.min.js`.)

## Impact

- **Code:** `templates/*` (all texts to catalog keys, `lang` attribute, language selector, alert
  region), `static/js/htmx.min.js` (4.x), a small shared script for `fetch` actions and alerts,
  `routers/*` (status codes, alert fragments, messages as keys), `main.py` (session-expiry
  handling for htmx and `fetch` requests, error handlers, forced password change gate),
  `routers/auth.py`, `auth_utils.py` (session version, rate limiter), `core/messages.py` (catalogs
  move to per-language files), `core/steamcmd_manager.py`, `core/backup_manager.py`, drivers'
  config texts (translated by key), `database.py`, `core/db_schema.py`, a new migration (user
  language, password-change flag, session version).
- **Dependencies:** `babel` (locale data, plural rules, date and number formatting), pinned with
  hashes; browser tests need a development-only browser driver (see design).
- **Data:** migration `0003` adds columns to `users`; existing users keep their passwords.
- **Tests:** API tests that match Spanish texts change to catalog keys or English; new catalog
  completeness tests; browser tests for the htmx 4 error and expiry behaviour.
- **Docs:** `docs/architecture.md` (i18n, errors), a translator's guide, `docs/setup-production.md`
  (first login), the hub-core and game-hub-driver skills, `THIRD_PARTY_NOTICES.md` (htmx 4),
  CHANGELOG.
