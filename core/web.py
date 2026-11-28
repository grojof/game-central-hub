"""What every page shares: the one Jinja environment, the request's language and its texts
(design D2, D5)."""

from __future__ import annotations

from pathlib import Path

from babel.core import negotiate_locale
from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from core import i18n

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

    templates.env.filters.update(fmt_datetime=fmt_datetime, fmt_number=fmt_number,
                                 fmt_percent=fmt_percent, fmt_size=fmt_size)


_filters()
