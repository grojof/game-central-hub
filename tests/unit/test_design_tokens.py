"""The design values are readable and calm (spec panel-ui "Contrast of the design values",
"Reduced motion"; design D1). The values live in the @theme block of static/css/input.css."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parents[2] / "static" / "css" / "input.css").read_text(encoding="utf-8")
SURFACES = ["bg", "surface-1", "surface-2", "surface-3"]
TEXT = ["text", "muted", "faint", "accent", "accent-2", "ok", "warn", "bad", "info"]
CONTROL = ["control", "accent-strong"]


def _theme() -> dict[str, str]:
    block = re.search(r"@theme\s*\{(.*?)\n\}", CSS, re.S)
    assert block, "input.css has an @theme block"
    return dict(re.findall(r"--color-([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", block.group(1)))


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_contrast_formula_matches_wcag():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("text", TEXT)
def test_text_colours_meet_aa_on_every_surface(text, surface):
    theme = _theme()
    assert contrast(theme[text], theme[surface]) >= 4.5, f"{text} on {surface}"


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("boundary", CONTROL)
def test_control_boundaries_meet_3_to_1(boundary, surface):
    theme = _theme()
    assert contrast(theme[boundary], theme[surface]) >= 3.0, f"{boundary} on {surface}"


@pytest.mark.parametrize("fill", ["accent-fill", "danger-fill"])
def test_white_text_on_filled_buttons_meets_aa(fill):
    theme = _theme()
    assert contrast(theme["on-fill"], theme[fill]) >= 4.5, fill


def test_animations_stop_when_reduced_motion_is_asked():
    block = re.search(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{(.*?)\n\}", CSS, re.S)
    assert block, "input.css has a prefers-reduced-motion block"
    rules = block.group(1)
    assert re.search(r"\*,\s*\*::before,\s*\*::after", rules), "it covers every element"
    for prop in ("animation-duration", "animation-iteration-count", "transition-duration", "scroll-behavior"):
        assert re.search(prop + r":[^;]*!important", rules), prop


def test_glass_turns_opaque_when_reduced_transparency_is_asked():
    assert re.search(r"@media\s*\(prefers-reduced-transparency:\s*reduce\)", CSS)


def test_a_meter_is_a_block_wherever_it_is_placed():
    # .gh-meter is written on a <span>; without its own display it collapses outside a flex column.
    rule = re.search(r"\.gh-meter \{([^}]*)\}", CSS).group(1)
    assert "display: block" in rule
