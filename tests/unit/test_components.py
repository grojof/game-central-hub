"""The shared components render accessibly in each language (design D2, D3)."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from core import i18n
from core.web import templates

STATES = ["not_installed", "installing", "stopped", "starting", "running", "stopping", "crashed"]


def _request(lang: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "state": {},
                    "headers": [(b"cookie", f"lang={lang}".encode())]})


def _render(source: str, lang: str = "en", **context) -> str:
    template = templates.env.from_string('{% from "components/ui.html" import button, link_button, badge, stat, '
                                         'copy_value, card_header, restart_chip, status with context %}' + source)
    return template.render(request=_request(lang), **context)


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("state", STATES)
def test_a_state_badge_shows_its_name_and_an_icon(lang, state):
    html = _render("{{ badge(state) }}", lang, state=state)
    assert i18n.t(lang, f"state.{state}") in html
    assert "<svg" in html and 'aria-hidden="true"' in html and f'data-state="{state}"' in html
    assert "gh-badge-" in html


def test_buttons_carry_their_attributes_escaped():
    html = _render("{{ button('Go <now>', 'play', 'primary', attrs={'hx-post': '/x?a=1&b=2', 'id': 'go'}) }}")
    assert 'class="gh-btn gh-btn-primary"' in html and 'type="button"' in html
    assert 'hx-post="/x?a=1&amp;b=2"' in html and 'id="go"' in html
    assert "Go &lt;now&gt;" in html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_copy_value_copies_exactly_the_value(lang):
    html = _render("{{ copy_value('192.168.1.20:17061', 'local') }}", lang)
    assert 'data-copy="192.168.1.20:17061"' in html and ">192.168.1.20:17061</code>" in html
    assert i18n.t(lang, "ui.copy") in html and i18n.t(lang, "ui.copy_named", name="local") in html


def test_unknown_icons_fail_loudly():
    with pytest.raises(Exception):
        _render("{{ button('x', 'no-such-icon') }}")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_restart_chip_and_stats(lang):
    html = _render("{{ restart_chip() }}{{ stat('CPU', '42 %', 'cpu') }}{{ card_header('T', 'server') }}", lang)
    assert i18n.t(lang, "ui.after_restart") in html and "gh-stat-value" in html and "42 %" in html


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("state", STATES)
def test_every_state_has_its_next_step(lang, state):
    # Scenario: Every state has its phrase
    phrase = i18n.t(lang, f"state.next.{state}")
    html = _render("{{ status(state) }}", lang, state=state)
    assert i18n.t(lang, f"state.{state}") in html and phrase in html and "<svg" in html


def test_a_crashed_server_points_to_the_reason():
    # Scenario: Crashed server
    assert "reason" in i18n.t("en", "state.next.crashed").lower() or "why" in i18n.t("en", "state.next.crashed").lower()
    html = _render("{{ status('crashed', link='/servers/3#crash-report') }}")
    assert 'href="/servers/3#crash-report"' in html
