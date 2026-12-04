# Tasks

## 1. The new pin

- [x] 1.1 Confirm the panel uses none of what 4.0.2 removes or changes: no `sse-*`/`ws-*` attributes and no `delay`/`throttle` triggers in `templates/` or `static/js/panel.js`.
- [x] 1.2 Change `vendor.json` to 4.0.2 (version, `released` 2026-11-18, the v4.0.2 asset address and the SHA256 of GitHub's digest) and the version in `THIRD_PARTY_NOTICES.md`. Verify `tests/unit/test_vendored_js.py` fails because the vendored file is still 4.0.1.
- [x] 1.3 Download the `htmx.min.js` asset of v4.0.2 twice into the scratchpad, check that both match the digest GitHub publishes, and copy it to `static/js/htmx.min.js`. Verify `test_vendored_js.py` passes.

## 2. Verification and notes

- [x] 2.1 Run the browser tests in Edge (htmx flows, live updates, accessibility, errors). Verify they pass.
- [x] 2.2 Add the update to `CHANGELOG.md` under Unreleased. Verify `docs-check` and `openspec validate --all --strict`.
- [ ] 2.3 The full pytest suite with `--cov` (the CI `python` job) passes, and coverage meets the ratchet. Ticked in the archive PR once CI has passed.

## Workflow follow-up

- Open the pull request and get every check green, then wait: the owner confirms the squash merge himself (he is testing the panel's own update on his friend's server).
