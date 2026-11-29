"""Every catalog key the panel uses exists in English (spec panel-i18n "Unknown key in use").

Keys are found statically: ``message("...")`` and ``t(lang, "...")`` in Python, ``t('...')`` in
templates and page scripts. Keys built at run time (``f"state.{state}"``) are allowed only for
the families below, and every member of each family must exist.
"""

from __future__ import annotations

import re
from pathlib import Path

from core import i18n, prerequisites, steamcmd_job
from core.db_schema import JOB_KINDS
from core.runtime import State

REPO = Path(__file__).resolve().parents[2]
KEY = r"([a-z0-9_]+(?:\.[a-z0-9_]+)+)"
PYTHON_KEYS = [re.compile(r"""\bmessage\(\s*["']""" + KEY + r"""["']"""),
               re.compile(r"""\bt\(\s*[\w.\[\]"']+\s*,\s*["']""" + KEY + r"""["']""")]
TEMPLATE_KEYS = [re.compile(r"""\bt\(\s*["']""" + KEY + r"""["']""")]
DYNAMIC = re.compile(r"""\b(?:message|t)\((?:[^()]*?,\s*)?f["']([a-z0-9_.]+\.)\{""")

FAMILIES = {
    "state.": [state.value for state in State],
    "state.next.": [state.value for state in State],     # templates: t('state.next.' ~ state)
    "guide.status.": ["done", "next", "pending"],           # templates/partials/guide.html
    "console.source.": ["game", "console"],                 # server_detail.html console toolbar
    "js.console.paused.": ["manual", "hidden", "idle", "left", "limit", "lost"],   # panel.js liveConsole
    **{f"guide.{step}.": ["title", "text"] for step in ("install", "configure", "ports", "start")},
    "job.busy.": list(JOB_KINDS),
    "job.phase.": list(steamcmd_job.PHASES),
    # core/prerequisites.describe: one name, impact and advice per game prerequisite of the manifest.
    "system.prereq.state.": [prerequisites.PRESENT, prerequisites.MISSING, prerequisites.OUTDATED],
    "system.prereq.": [f"{entry['id']}.{part}" for entry in prerequisites.load_manifest()["game_prerequisites"]
                       for part in ("name", "impact", "advice")],
}


def used_keys(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(static keys, dynamic prefixes) used under ``root``, each with the first file using it."""
    static: dict[str, str] = {}
    dynamic: dict[str, str] = {}
    sources = [p for folder in ("core", "routers", "drivers") for p in (root / folder).rglob("*.py")]
    sources += [root / name for name in ("main.py", "manage.py", "run.py", "auth_utils.py", "database.py")]
    for path in (p for p in sources if p.exists()):
        text = path.read_text(encoding="utf-8")
        for pattern in PYTHON_KEYS:
            for key in pattern.findall(text):
                static.setdefault(key, str(path.relative_to(root)))
        for prefix in DYNAMIC.findall(text):
            dynamic.setdefault(prefix, str(path.relative_to(root)))
    pages = list((root / "templates").rglob("*.html")) + [p for p in (root / "static" / "js").glob("*.js")
                                                          if p.name != "htmx.min.js"]
    for path in pages:
        text = path.read_text(encoding="utf-8")
        for pattern in TEMPLATE_KEYS:
            for key in pattern.findall(text):
                static.setdefault(key, str(path.relative_to(root)))
    return static, dynamic


def _unknown(root: Path, english: dict) -> dict[str, str]:
    static, dynamic = used_keys(root)
    problems = {key: where for key, where in static.items() if key not in english}
    problems |= {f"{prefix}*": where for prefix, where in dynamic.items() if prefix not in FAMILIES}
    return problems


def test_every_key_used_by_the_panel_exists_in_english():
    english = i18n.catalogs()[i18n.SOURCE].texts
    assert _unknown(REPO, english) == {}


def test_every_member_of_a_dynamic_family_exists():
    english = i18n.catalogs()[i18n.SOURCE].texts
    missing = [prefix + member for prefix, members in FAMILIES.items() for member in members
               if prefix + member not in english]
    assert missing == []


def test_a_planted_unknown_key_is_reported_with_where_it_is_used(tmp_path):
    (tmp_path / "routers").mkdir()
    (tmp_path / "routers" / "x.py").write_text('m = message("no.such.key")\ns = t(lang, "also.missing")\n'
                                               'd = message(f"made.up.{x}")\n', encoding="utf-8")
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "p.html").write_text("<p>{{ t('page.missing') }}</p>", encoding="utf-8")
    code, page = str(Path("routers", "x.py")), str(Path("templates", "p.html"))
    assert _unknown(tmp_path, {}) == {"no.such.key": code, "also.missing": code, "made.up.*": code,
                                      "page.missing": page}
