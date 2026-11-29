"""Copy buttons copy exactly address:port, also over plain HTTP on the LAN (spec server-connection
"Copy the local address", "Copy the public address"; design D8)."""

from __future__ import annotations

import json

from playwright.sync_api import expect

from core import i18n
from tests.browser.conftest import ADMIN_PASSWORD

# Plain HTTP from another machine has no navigator.clipboard and is not a secure context; this
# makes 127.0.0.1 behave the same, and records what the fallback copies.
INSECURE = """
Object.defineProperty(window, 'isSecureContext', {get: () => false});
Object.defineProperty(Navigator.prototype, 'clipboard', {get: () => undefined});
window.__copied = [];
const original = Document.prototype.execCommand;
Document.prototype.execCommand = function (command, ...rest) {
  if (command === 'copy') {
    const el = document.activeElement;
    window.__copied.push(el && 'value' in el ? el.value : String(window.getSelection()));
  }
  return original.call(this, command, ...rest);
};
"""


def _ensh_server(panel, port=17061):
    install = panel.root / "gameservers" / "ensh"
    install.mkdir(parents=True, exist_ok=True)
    (install / "enshrouded_server.json").write_text(json.dumps({"queryPort": port}), encoding="utf-8")
    response = panel.http.post("/servers", data={"name": "Ensh", "driver_name": "enshrouded",
                                                "install_path": str(install)})
    return int(response.headers["location"].rsplit("/", 1)[1])


def _login(page, panel):
    page.goto("/login")
    page.fill("input[name=username]", "admin")
    page.fill("input[name=password]", ADMIN_PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url(f"{panel.url}/")


def test_copy_on_a_secure_origin_puts_exactly_address_and_port(edge, panel):
    # Scenario: Copy the local address (secure origin: the clipboard API)
    sid = _ensh_server(panel)
    context = edge.new_context(base_url=panel.url, locale="en-US",
                               permissions=["clipboard-read", "clipboard-write"])
    page = context.new_page()
    try:
        _login(page, panel)
        page.goto(f"/servers/{sid}")
        button = page.locator("#connect [data-copy]").first
        value = button.get_attribute("data-copy")
        assert value.endswith(":17061") and "http" not in value and " " not in value
        button.click()
        expect(button).to_contain_text(i18n.t("en", "js.ui.copied"))
        assert page.evaluate("navigator.clipboard.readText()") == value
    finally:
        context.close()


def test_copy_over_plain_http_uses_the_fallback_and_copies_exactly_the_value(edge, panel):
    # Scenarios: Copy the local address and Copy the public address, over plain HTTP on the LAN
    # (no clipboard API)
    sid = _ensh_server(panel)
    saved = panel.http.post("/settings/public-address", data={"public_address": "2001:db8::7"},
                            headers={"HX-Request": "true"})
    assert saved.status_code == 200, saved.text
    context = edge.new_context(base_url=panel.url, locale="es-ES")
    context.add_init_script(INSECURE)
    page = context.new_page()
    try:
        _login(page, panel)
        page.goto(f"/servers/{sid}")
        buttons = page.locator("#connect [data-copy]")
        assert "[2001:db8::7]:17061" in [buttons.nth(i).get_attribute("data-copy") for i in range(buttons.count())]
        for i in range(buttons.count()):
            button = buttons.nth(i)
            value = button.get_attribute("data-copy")
            button.click()
            expect(button).to_contain_text(i18n.t("es", "js.ui.copied"))
            assert page.evaluate("window.__copied.at(-1)") == value
    finally:
        context.close()


def test_the_address_on_a_dashboard_card_stays_on_one_line(page, panel):
    # A copied address that wraps in the middle of its port reads as another address.
    _ensh_server(panel)
    panel.http.post("/settings/public-address", data={"public_address": "mygames.duckdns.org"},
                    headers={"HX-Request": "true"})
    for width in (1440, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto("/")
        code = page.locator("[data-copy-row] code", has_text="mygames.duckdns.org:17061")
        lines = code.evaluate("""el => { const s = getComputedStyle(el);
            const inner = el.getBoundingClientRect().height - parseFloat(s.paddingTop) - parseFloat(s.paddingBottom)
                          - parseFloat(s.borderTopWidth) - parseFloat(s.borderBottomWidth);
            return Math.round(inner / parseFloat(s.lineHeight)); }""")
        assert lines == 1, f"wraps at {width}px"
