"""Choosing the interface language (spec panel-i18n "Language selection", design D5)."""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import auth_utils
import database
from core import i18n
from core.security_headers import is_https
from core.web import LANG_COOKIE, LANG_COOKIE_MAX_AGE, request_language

router = APIRouter()


@router.post("/language")
async def set_language(request: Request, lang: str = Form(""), next: str = Form("/")):
    # Public (the login page has the selector too): a logged-in user's choice is also saved.
    if lang not in i18n.languages():
        return HTMLResponse(i18n.t(request_language(request), "ui.language.invalid"), status_code=422)
    user = await auth_utils.optional_user(request)
    if user:
        await database.set_user_language(user["id"], lang)
    if request.headers.get("hx-request") == "true":
        response: Response = Response(status_code=204, headers={"HX-Refresh": "true"})
    else:
        response = RedirectResponse(auth_utils.safe_next(next), status_code=303)
    response.set_cookie(LANG_COOKIE, lang, max_age=LANG_COOKIE_MAX_AGE, httponly=True, samesite="lax",
                        secure=is_https(request))
    return response
