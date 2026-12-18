"""One way to answer a refused or failed action (spec panel-ui, design D6).

Background requests (htmx, and the page's fetch helper, both send ``HX-Request: true``) get an
alert fragment that htmx inserts into the page's ``#alerts`` region (``HX-Retarget`` and
``HX-Reswap``), so the part of the page that asked is never overwritten by an error. Full page
requests get the error page. Both in the reader's language, with the matching status code.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from core import game_runs, messages, security_headers
from core.server_service import Refused
from core.web import request_language, templates


def is_background(request: Request) -> bool:
    return request.headers.get("hx-request") == "true"


def refusal_response(request: Request, message: messages.Message, status: int, details: list | None = None,
                     level: str = "error") -> HTMLResponse:
    lang = request_language(request)
    context = {"text": messages.render(message, lang),
               "details": [messages.render(line, lang) for line in details or []], "level": level}
    if is_background(request):
        html = templates.get_template("partials/alert.html").render(request=request, **context)
        return HTMLResponse(html, status_code=status,
                            headers={"HX-Retarget": "#alerts", "HX-Reswap": "afterbegin"})
    user = getattr(request.state, "user", None)
    return templates.TemplateResponse(request, "error.html", context={**context, "user": user},
                                      status_code=status)


async def _refused(request: Request, exc: Refused) -> HTMLResponse:
    return refusal_response(request, exc.message, exc.status, exc.details)


async def _start_refused(request: Request, exc: game_runs.StartRefused) -> HTMLResponse:
    return refusal_response(request, exc.message, 409)


async def _message_error(request: Request, exc: messages.MessageError) -> HTMLResponse:
    # A driver or backup error that explains itself (bad mod id, empty folder...): invalid input.
    return refusal_response(request, exc.message, 422)


logger = logging.getLogger("gamehub.errors")


async def _unexpected(request: Request, exc: Exception) -> HTMLResponse:
    # Runs in Starlette's ServerErrorMiddleware, which re-raises after the response is sent
    # (checked in Starlette 1.10's middleware/errors.py). The browser never sees the details.
    logger.error("Unexpected error in %s %s", request.method, request.url.path, exc_info=exc)
    response = refusal_response(request, messages.message("error.unexpected"), 500)
    # Answered outside the user middleware: the security headers are added here (secure-remote-access D3)
    security_headers.add_to(response.headers, request.url.scheme)
    return response


def install(app: FastAPI) -> None:
    app.add_exception_handler(Refused, _refused)
    app.add_exception_handler(game_runs.StartRefused, _start_refused)
    app.add_exception_handler(messages.MessageError, _message_error)
    app.add_exception_handler(Exception, _unexpected)
