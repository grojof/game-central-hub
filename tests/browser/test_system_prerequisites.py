"""The game prerequisites card of the System page in a real browser, with one prerequisite missing
(spec panel-ui "The System page shows the game prerequisites", "Readable for everyone", "Usable on a
phone"). The panel runs from a copy whose manifest points dsound at a DLL no Windows has, so the
missing state is real: no test hook in the panel."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from playwright.sync_api import expect

from core import i18n

MISSING_DLL = "gamehub-test-missing.dll"


@pytest.fixture(scope="module")
def app_copy(app_copy: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("app-missing-prereq") / "app"
    shutil.copytree(app_copy, target)
    manifest_path = target / "prerequisites.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["game_prerequisites"]:
        if entry["id"] == "dsound":
            entry["check"] = {"system_files": [MISSING_DLL]}
    manifest_path.write_text(json.dumps(manifest), encoding="ascii")
    return target


def test_a_missing_prerequisite_is_explained_in_words(page, panel):
    page.goto("/system")
    entry = page.locator('[data-prereq="dsound"]')
    expect(entry).to_have_attribute("data-state", "missing")
    expect(entry).to_contain_text(i18n.t("en", "system.prereq.state.missing"))     # not by colour alone
    expect(entry).to_contain_text(MISSING_DLL)
    expect(entry).to_contain_text("Windrose")
    expect(entry).to_contain_text(i18n.t("en", "system.prereq.dsound.advice"))


def test_the_card_fits_a_phone(page, panel):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto("/system")
    expect(page.locator('[data-prereq="dsound"]')).to_be_visible()
    widths = page.evaluate("""() => {
      const main = document.querySelector('main');
      return {doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
              main: [main.scrollWidth, main.clientWidth]};
    }""")
    assert widths["doc"][0] <= widths["doc"][1], widths
    assert widths["main"][0] <= widths["main"][1], widths


def test_the_state_text_meets_the_contrast_minimum(page, panel):
    # WCAG AA 4.5:1 for the state label and the advice, against the card they sit on.
    page.goto("/system")
    ratios = page.evaluate("""() => {
      const lum = (rgb) => {
        const [r, g, b] = rgb.match(/[\\d.]+/g).slice(0, 3).map(Number).map((v) => {
          v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const bg = (el) => {
        for (let n = el; n; n = n.parentElement) {
          const c = getComputedStyle(n).backgroundColor;
          if (c && !c.endsWith(', 0)') && c !== 'transparent') return c;
        }
        return 'rgb(0, 0, 0)';
      };
      const ratio = (el) => {
        const a = lum(getComputedStyle(el).color), b = lum(bg(el));
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      };
      const entry = document.querySelector('[data-prereq="dsound"]');
      return [...entry.querySelectorAll('.gh-badge span, p')].map((el) => [el.textContent.trim().slice(0, 30), ratio(el)]);
    }""")
    assert ratios and all(ratio >= 4.5 for _, ratio in ratios), ratios
