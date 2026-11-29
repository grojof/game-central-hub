"""No panel text outside the language catalogs (spec panel-i18n "Every panel text comes from the
language catalogs", "Game driver texts are translated"; design D14).

Pages are rendered in a test-only pseudo language whose texts are the English ones wrapped in
⟦ ⟧. Whatever visible text is left once the wrapped texts and the known data (server names,
paths, product names, units, game output) are removed did not come from the catalog. The same
check covers the attributes people read (title, placeholder, aria-label, alt, button values) and
the message fields of JSON answers the page scripts show. A second check looks for sentences
written directly inside page scripts: scripts must take their texts from ``t()``.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from core import i18n

REPO = Path(__file__).resolve().parents[2]
PSEUDO = "qps"
OPEN, CLOSE = "⟦", "⟧"
WRAPPED = re.compile(OPEN + "[^" + OPEN + CLOSE + "]*" + CLOSE)
LETTER = re.compile(r"[^\W\d_]")
# Proper names, product names and units that are the same in every language.
DATA_WORDS = {"Game Central Hub", "Game Hub", "GAME HUB", "SteamCMD", "Steam", "Windows", "Enshrouded", "Windrose",
              "Conan Exiles Enhanced", "Conan Exiles", "admin", "English", "Español", "KB", "MB", "GB", "TB",
              "B", "CPU", "RAM", "ID", "C:/steamcmd"}
READ_ATTRIBUTES = {"title", "placeholder", "aria-label", "alt"}

def _wrap(entry: i18n.Entry) -> i18n.Entry:
    if isinstance(entry, dict):
        return {form: OPEN + text + CLOSE for form, text in entry.items()}
    return OPEN + entry + CLOSE


@pytest.fixture
def pseudo(monkeypatch):
    real = i18n.load_catalogs(i18n.LOCALES_DIR)
    source = real[i18n.SOURCE]
    texts = {key: _wrap(entry) for key, entry in source.texts.items()}
    from core import driver_texts
    from core.driver_loader import list_drivers, load_drivers

    load_drivers()
    for driver in list_drivers():           # driver texts: English in the driver, keys derived (D4)
        texts |= {key: _wrap(text) for key, text in driver_texts.source_texts(driver).items()}
    fake = i18n.Catalog(code=PSEUDO, name=OPEN + "Pseudo" + CLOSE, texts=texts)
    monkeypatch.setattr(i18n, "catalogs", lambda: {**real, PSEUDO: fake})


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Visible(HTMLParser):
    """Visible text nodes and read attributes of a page, outside scripts and styles.

    Content marked ``translate="no"`` (the HTML attribute for "not to be translated": file names,
    paths, examples) is skipped, unless an inner element says ``translate="yes"``.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts: list[str] = []
        self._skip = 0
        self._translate: list[bool] = [True]      # one entry per open element

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        attributes = dict(attrs)
        if tag not in VOID:
            marked = attributes.get("translate")
            self._translate.append(self._translate[-1] if marked is None else marked != "no")
        if not self._translate[-1]:
            return
        for name, value in attributes.items():
            if value and (name in READ_ATTRIBUTES or (name == "value" and tag == "button")
                          or (name == "value" and tag == "input"
                              and attributes.get("type") in ("submit", "button"))):
                self.texts.append(value)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag not in VOID and len(self._translate) > 1:
            self._translate.pop()

    def handle_data(self, data):
        if not self._skip and self._translate[-1] and data.strip():
            self.texts.append(data)


def _leftovers(texts: list[str], data: set[str]) -> list[str]:
    words = sorted(DATA_WORDS | data, key=len, reverse=True)
    left = []
    for text in texts:
        rest = text
        while WRAPPED.search(rest):               # parameters can hold wrapped texts themselves
            rest = WRAPPED.sub(" ", rest)
        for word in words:
            rest = rest.replace(word, " ")
        if LETTER.search(rest):
            left.append(text.strip())
    return left


def _check(name: str, texts: list[str], data: set[str]) -> None:
    left = _leftovers(texts, data)
    assert left == [], f"{name}: text not taken from the catalog: {left[:15]}"


def _html_texts(html: str) -> list[str]:
    parser = _Visible()
    parser.feed(html)
    return parser.texts


def _create(client, name, driver, path):
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    assert response.status_code == 303, response.text
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.fixture
def client(pseudo, logged_in_client):
    logged_in_client.cookies.set("lang", PSEUDO)
    return logged_in_client


PAGES = [("dashboard", "/"), ("server_add", "/servers/add"), ("settings", "/settings"), ("system", "/system")]


@pytest.mark.parametrize("name, path", PAGES, ids=[p[0] for p in PAGES])
def test_pages(client, name, path, tmp_path):
    _create(client, "Server One", "generic", tmp_path / "one")
    response = client.get(path)
    assert response.status_code == 200
    _check(name, _html_texts(response.text), {"Server One", str(tmp_path / "one"), str(tmp_path)})


def test_error_page(client):
    response = client.get("/servers/999")
    assert response.status_code == 404
    _check("error_page", _html_texts(response.text), set())


def test_alert_fragment(client):
    response = client.post("/servers/999/start", headers={"HX-Request": "true"})
    assert response.status_code == 404
    _check("alert", _html_texts(response.text), set())


def test_password_change_page(client):
    import database

    user = database.get_user_by_username_sync("admin")
    database.set_must_change_password_sync(user["id"], True)
    response = client.get("/account/password")
    assert response.status_code == 200
    _check("password_page", _html_texts(response.text), set())


def test_login_page(pseudo, app_client):
    app_client.cookies.set("lang", PSEUDO)
    response = app_client.get("/login")
    _check("login", _html_texts(response.text), set())


@pytest.mark.parametrize("driver", ["generic", "enshrouded", "windrose", "conan_exiles_enhanced"])
def test_server_page_with_every_tab(client, driver, tmp_path):
    install = tmp_path / driver
    sid = _create(client, f"My {driver}", driver, install)
    response = client.get(f"/servers/{sid}")
    assert response.status_code == 200
    _check(f"server_page:{driver}", _html_texts(response.text), {f"My {driver}", str(install), str(tmp_path)})


FRAGMENTS = [("controls", "/servers/{sid}/controls"), ("install_status", "/servers/{sid}/install/status"),
             ("stats", "/api/stats/{sid}")]


@pytest.mark.parametrize("name, path", FRAGMENTS, ids=[f[0] for f in FRAGMENTS])
def test_fragments(client, name, path, tmp_path):
    sid = _create(client, "Fragment Server", "generic", tmp_path / "frag")
    response = client.get(path.format(sid=sid))
    assert response.status_code == 200, path
    _check(name, _html_texts(response.text), {"Fragment Server", str(tmp_path / "frag"), str(tmp_path)})


def test_json_messages_shown_by_scripts(client):
    body = client.get("/api/steamcmd/status").json()
    texts = [str(body[field]) for field in ("message", "error", "detail") if body.get(field)]
    _check("steamcmd_status", texts, set())


# --- texts written directly inside page scripts ------------------------------------------------

SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)[^>]*>(.*?)</script>", re.S | re.I)
LITERAL = re.compile(r"""'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`""")
INTERPOLATION = re.compile(r"\$\{[^}]*\}|\{\{.*?\}\}|\{%.*?%\}")
# A token that is code, not words: has code punctuation, or is lower-case with hyphens (CSS classes).
CODE_TOKEN = re.compile(r"^(?:.*[:/\[\]().#=_{}<>\"'].*|[a-z0-9%!?&*+,>~-]+)$")
KEY_NAMES = {"Escape", "Enter", "Tab", "ArrowUp", "ArrowDown", "Home", "End"}   # KeyboardEvent.key values
WORD = re.compile(r"^[A-ZÁÉÍÓÚÑ][a-záéíóúñü]+[.!?:…]*$")


def _sentences(script: str) -> list[str]:
    """String literals in a script that read as words for people."""
    found = []
    for match in LITERAL.finditer(script):
        literal = INTERPOLATION.sub(" ", next(group for group in match.groups() if group is not None))
        literal = re.sub(r"<[^>]+>", " ", literal)              # markup inside a template literal
        for word in sorted(DATA_WORDS, key=len, reverse=True):
            literal = re.sub(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])", " ", literal)
        tokens = literal.split()
        if not tokens or not LETTER.search(literal):
            continue
        if len(tokens) == 1 and (not WORD.match(tokens[0]) or tokens[0] in KEY_NAMES):  # ids, events, keys, units
            continue
        if len(tokens) > 1 and all(CODE_TOKEN.match(token) for token in tokens):   # classes, selectors
            continue
        found.append(literal.strip())
    return found


@pytest.mark.parametrize("template", sorted(p.name for p in (REPO / "templates").glob("*.html")))
def test_page_scripts_take_their_texts_from_t(template):
    text = (REPO / "templates" / template).read_text(encoding="utf-8")
    sentences = [s for block in SCRIPT.findall(text) for s in _sentences(block)]
    assert sentences == [], f"{template}: texts written inside scripts: {sentences[:15]}"
