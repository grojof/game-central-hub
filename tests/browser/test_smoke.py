"""The browser harness itself: a real panel, a real Edge, a logged-in session."""

from __future__ import annotations

from playwright.sync_api import expect


def test_the_dashboard_lists_a_server_created_through_the_panel(page, panel):
    panel.create_mock_server("Smoke Mock")
    page.reload()
    expect(page.get_by_text("Smoke Mock")).to_be_visible()
