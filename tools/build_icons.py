"""Build templates/partials/icons.html from the Lucide SVGs at a pinned tag (needs gh).

    python tools/build_icons.py templates/partials/icons.html
"""
import re
import subprocess
import sys
from pathlib import Path

TAG = "1.73.0"
NAMES = ["play", "square", "rotate-cw", "download", "upload", "copy", "check", "server", "cpu",
         "memory-stick", "hard-drive", "globe", "wifi", "shield", "settings", "triangle-exclamation-point", "info",
         "chevron-right", "menu", "x", "log-out", "plus", "gamepad-2", "layout-dashboard", "activity",
         "folder-open", "trash", "terminal", "archive", "puzzle", "circle-check", "circle-x", "loader-circle",
         "network", "lock", "key-round", "languages", "external-link", "circle-dot", "pause", "wrench"]
out = Path(sys.argv[1])
paths = {}
for name in NAMES:
    svg = subprocess.run(["gh", "api", f"repos/lucide-icons/lucide/contents/icons/{name}.svg?ref={TAG}",
                          "-H", "Accept: application/vnd.github.raw"], capture_output=True, text=True, check=True).stdout
    inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
    inner = " ".join(line.strip() for line in inner.strip().splitlines())
    assert "<script" not in inner and "on" not in re.findall(r"\s(on\w+)=", inner), name
    paths[name] = inner
lines = [
    "{#- Icons from Lucide " + TAG + " (https://lucide.dev, ISC licence, see THIRD_PARTY_NOTICES.md).",
    "    Generated from the SVGs at that tag; always decorative: aria-hidden, next to a text label. -#}",
    "{%- set _icons = {",
]
for name, inner in paths.items():
    lines.append(f"  {name!r}: {inner!r},")
lines += [
    "} -%}",
    "{%- macro icon(name, cls='w-4 h-4') -%}",
    "{%- if name not in _icons %}{{ fail('unknown icon: ' ~ name) }}{% endif -%}",
    '<svg class="{{ cls }} shrink-0" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"'
    ' stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    ' aria-hidden="true" focusable="false">{{ _icons[name]|safe }}</svg>',
    "{%- endmacro %}",
]
out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(len(paths), "icons")
