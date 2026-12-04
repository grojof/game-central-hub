# Proposal

## Why

The panel vendors htmx 4.0.1 (`static/js/htmx.min.js`, pinned in `static/js/vendor.json`).
htmx 4.0.2 was released on 2026-11-18. It has now been public for 14 days, which spec panel-ui
"The client library is pinned and verified" requires before pinning. It is the newest 4.x release,
and it fixes swaps in Chrome 124–145, where 4.0.1's workaround for newer Chrome versions broke them.
That workaround is what 4.0.2 reverts (htmx #4215, #4182). It also fixes:
- a spurious history restore on fragment navigation in Firefox 159+;
- `makeFragment` in old Chrome versions.

The owner planned this bump after change 4, to be done once it became eligible on 2026-12-02.

## What Changes

- **The vendored file.** `static/js/htmx.min.js` becomes the `htmx.min.js` asset of release
  v4.0.2. `vendor.json` records its version, release date, address and SHA256, which must equal
  the digest GitHub publishes for that asset (`sha256:fd25ba3f…bc8aabd`). `THIRD_PARTY_NOTICES.md`
  names the new version.
- **The 4.0.2 changes that could matter to the panel do not apply to it:**
  - the legacy `sse-*` and `ws-*` attributes are removed, and the panel uses none: its live updates
    use `EventSource` in `static/js/panel.js`;
  - a pending `delay` or `throttle` trigger is no longer cancelled by an `hx-on` handler, and the
    panel uses neither `delay` nor `throttle`.

  Task 1.1 checks both again, and the full browser suite runs the htmx flows in Edge.
- **No behaviour of the panel changes.** There are no spec deltas (`skip_specs`).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: spec panel-ui "The client library is pinned and verified" already states the rule this
follows)

## Impact

- **Files:** `static/js/htmx.min.js`, `static/js/vendor.json`, `THIRD_PARTY_NOTICES.md`, `CHANGELOG.md`.
- **Tests:**
  - `tests/unit/test_vendored_js.py` checks the file against the new pin;
  - the browser tests (`tests/browser/test_htmx_flows.py` and the others) exercise htmx in Edge.
- **Servers:** the new file arrives with the next panel version, through the normal update.
