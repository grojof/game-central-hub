"""Logging in and out, and changing the password (spec panel-auth, design D10-D12)."""

from __future__ import annotations

import hmac
import logging
import math
from functools import lru_cache

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import auth_utils
import database
from auth_utils import check_new_password, create_session_token, hash_password, verify_password
from core import i18n, messages
from core.security_headers import is_https
from core.server_service import Refused
from core.web import request_language, templates

router = APIRouter()
PASSWORD_PAGE = "/account/password"
logger = logging.getLogger("gamehub.auth")


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Checked for unknown usernames, so both kinds of failure cost one bcrypt check (D12)."""
    return hash_password("no user has this password")


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _locked_text(request: Request, wait: float) -> str:
    return i18n.t(request_language(request), "login.locked", count=max(1, math.ceil(wait / 60)))


def _count_failure(request: Request, username: str) -> None:
    address = _address(request)
    started = auth_utils.login_limiter.failed(address, username)
    if started:
        logger.warning("Login lock (%s) for user %r from %s: too many failed attempts", started, username, address)


def _login_page(request: Request, next_page: str, error: str | None = None, status: int = 200):
    return templates.TemplateResponse(request, "login.html", status_code=status,
                                      context={"error": error, "next": auth_utils.safe_next(next_page)})


def _set_session(request: Request, response: Response, user_id: int, session_version: int) -> None:
    # Secure behind the local HTTPS proxy only, so the panel keeps working over HTTP on the network
    response.set_cookie("session", create_session_token(user_id, session_version), httponly=True,
                        samesite="lax", max_age=auth_utils.session_max_age(), secure=is_https(request))


def _default_password(request: Request) -> str:
    return str(request.app.state.config["app"].get("default_admin_password", ""))


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, next: str = "/"):
    return _login_page(request, next)


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    address = _address(request)
    wait = auth_utils.login_limiter.locked(address, username)
    if wait:
        logger.info("Login refused for user %r from %s: locked for %.0f s more", username, address, wait)
        return _login_page(request, next, _locked_text(request, wait), status=429)
    user = await database.get_user_by_username(username)
    password_ok = verify_password(password, user["hashed_password"] if user else _dummy_hash())
    if not user or not password_ok:
        _count_failure(request, username)
        return _login_page(request, next, i18n.t(request_language(request), "login.failed"), status=401)
    auth_utils.login_limiter.succeeded(address, username)
    # Still the default password (a new installation, or one that never set its own): it only
    # opens the page that replaces it (design D11).
    if hmac.compare_digest(password.encode("utf-8"), _default_password(request).encode("utf-8")):
        await database.set_must_change_password(user["id"], True)
        user = {**user, "must_change_password": 1}
    target = PASSWORD_PAGE if user["must_change_password"] else auth_utils.safe_next(next)
    response = RedirectResponse(url=target, status_code=303)
    _set_session(request, response, user["id"], user["session_version"])
    return response


@router.post("/logout")
async def logout(request: Request):
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("session", httponly=True, samesite="lax", secure=is_https(request))
    return resp


def _password_page(request: Request, error: str | None = None, status: int = 200):
    return templates.TemplateResponse(request, "account_password.html", status_code=status,
                                      context={"error": error, "user": request.state.user})


@router.get(PASSWORD_PAGE, response_class=HTMLResponse)
async def password_page(request: Request):
    if not request.state.user["must_change_password"]:
        return RedirectResponse(url="/settings#security", status_code=303)
    return _password_page(request)


@router.post(PASSWORD_PAGE)
async def change_password(
    request: Request,
    new: str = Form(""),
    again: str = Form(""),
    current: str = Form(""),
):
    """The mandatory change (new password twice) and the change from the settings page (current
    password, then the new one twice). A successful change ends every other session of the
    account and keeps this browser logged in (design D10)."""
    user = request.state.user
    forced = bool(user["must_change_password"])
    lang = request_language(request)
    if not forced:
        wait = auth_utils.login_limiter.locked(_address(request), user["username"])
        if wait:
            raise Refused(messages.message("login.locked", count=max(1, math.ceil(wait / 60))), status=429)
        if not verify_password(current, user["hashed_password"]):
            _count_failure(request, user["username"])     # guessing the current password is guessing a login
            raise Refused(messages.message("password.current_wrong"), status=422)
    problem = check_new_password(new, again, current_hash=user["hashed_password"],
                                 default_password=_default_password(request))
    if problem:
        if forced:
            return _password_page(request, messages.render(problem, lang), status=422)
        raise Refused(problem, status=422)

    version = await database.change_user_password(user["id"], hash_password(new))
    if forced:
        response: Response = RedirectResponse(url="/", status_code=303)
    else:
        response = HTMLResponse(f'<span class="text-emerald-400 text-sm">'
                                f'{messages.render(messages.message("password.changed"), lang)}</span>')
    _set_session(request, response, user["id"], version)
    return response
