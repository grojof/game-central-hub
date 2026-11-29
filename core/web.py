"""What every page shares: the one Jinja environment, the request's language and its texts
(design D2, D5)."""

from __future__ import annotations

from pathlib import Path

from babel.core import negotiate_locale
from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from core import driver_texts, i18n, tail
from core.driver_loader import get_driver

BASE_DIR = Path(__file__).resolve().parent.parent
LANG_COOKIE = "lang"
LANG_COOKIE_MAX_AGE = 365 * 86400


def _accept_language(header: str) -> list[str]:
    """Language tags of an ``Accept-Language`` header, most preferred first (``*`` ignored)."""
    weighted: list[tuple[float, int, str]] = []
    for position, part in enumerate(header.split(",")):
        tag, _, params = part.strip().partition(";")
        tag = tag.strip()
        if not tag or tag == "*":
            continue
        quality = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        if quality > 0:
            weighted.append((-quality, position, tag))
    return [tag for _, _, tag in sorted(weighted)]


def browser_language(header: str | None) -> str | None:
    """The first supported language among the browser's preferences, or None."""
    available = list(i18n.languages())
    return negotiate_locale(_accept_language(header or ""), available, sep="-") if header else None


def request_language(request: Request) -> str:
    """The language of this request: the user's saved choice, then the ``lang`` cookie, then the
    browser's preferences, then English. Computed once per request."""
    cached = getattr(request.state, "lang", None)
    if cached:
        return cached
    supported = i18n.languages()
    user = getattr(request.state, "user", None)
    lang = None
    if user and user.get("language") in supported:
        lang = user["language"]
    elif request.cookies.get(LANG_COOKIE) in supported:
        lang = request.cookies[LANG_COOKIE]
    else:
        lang = browser_language(request.headers.get("accept-language"))
    request.state.lang = lang if lang in supported else i18n.SOURCE
    return request.state.lang


@pass_context
def _t(context, key: str, **params) -> str:
    return i18n.t(request_language(context["request"]), key, **params)


def _current_path(request: Request) -> str:
    query = request.url.query
    return request.url.path + (f"?{query}" if query else "")


templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.globals["t"] = _t
templates.env.globals["languages"] = i18n.languages
templates.env.globals["page_language"] = request_language
templates.env.globals["current_path"] = _current_path


def _fail(message: str):
    """Stop rendering on a template programming error (e.g. an icon that does not exist)."""
    raise ValueError(message)


templates.env.globals["fail"] = _fail
templates.env.globals["tail_level"] = tail.level


@pass_context
def _driver_name(context, driver_name: str) -> str:
    driver = get_driver(driver_name)
    return driver_texts.name(request_language(context["request"]), driver) if driver else driver_name


@pass_context
def _js_texts(context) -> dict:
    """Every ``js.*`` text in the request's language, for ``t()`` in page scripts."""
    lang = request_language(context["request"])
    return {key: i18n.catalogs().get(lang, i18n.catalogs()[i18n.SOURCE]).texts.get(key, entry)
            for key, entry in i18n.catalogs()[i18n.SOURCE].texts.items() if key.startswith("js.")}


@pass_context
def _driver_description(context, driver_name: str) -> str:
    driver = get_driver(driver_name)
    return driver_texts.description(request_language(context["request"]), driver) if driver else ""


def _update_notice(request: Request) -> str | None:
    """The newer version to announce on this page (change panel-updates D4), for a logged-in
    reader only; None when there is none or it cannot be known."""
    from core import updates
    config = getattr(request.app.state, "config", None)
    if not getattr(request.state, "user", None) or not config:
        return None
    release = updates.available(config)
    return release["version"] if release else None


templates.env.globals["update_notice"] = _update_notice
templates.env.globals["driver_name"] = _driver_name
templates.env.globals["driver_description"] = _driver_description
templates.env.globals["js_texts"] = _js_texts


def _filters() -> None:
    """``{{ value|fmt_size }}`` and friends, in the request's language (design D3)."""
    @pass_context
    def fmt_datetime(context, value):
        return i18n.fmt_datetime(request_language(context["request"]), value)

    @pass_context
    def fmt_number(context, value):
        return i18n.fmt_number(request_language(context["request"]), value)

    @pass_context
    def fmt_percent(context, value):
        return i18n.fmt_percent(request_language(context["request"]), value)

    @pass_context
    def fmt_size(context, value):
        return i18n.fmt_size(request_language(context["request"]), value)

    @pass_context
    def disk_use(context, use):
        """What the panel keeps on a drive (core.disk.FOLDERS), in the request's language."""
        return i18n.t(request_language(context["request"]), f"disk.use.{use}")

    templates.env.filters.update(fmt_datetime=fmt_datetime, fmt_number=fmt_number,
                                 fmt_percent=fmt_percent, fmt_size=fmt_size, disk_use=disk_use)


_filters()
