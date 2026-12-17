"""Discord sign-in and sign-out."""
import secrets

from flask import Blueprint, jsonify, redirect, request, session

from .security import services, wants_json

bp = Blueprint("auth", __name__)


@bp.get("/auth/login")
def login():
    state = secrets.token_urlsafe(24)
    url = services().auth.login_url(state)
    if url is None:
        return jsonify(error="Discord login is not configured."), 503
    session["oauth_state"] = state
    return redirect(url)


@bp.get("/auth/callback")
def callback():
    state = session.pop("oauth_state", None)
    given = request.args.get("state", "")
    code = request.args.get("code", "")
    if not state or not code or not secrets.compare_digest(state, given):
        return redirect("/?login=failed")
    uid = services().auth.sign_in(code)
    if uid is None:
        return redirect("/?login=failed")
    session.clear()
    session["uid"] = uid
    session.permanent = True
    return redirect("/")


@bp.post("/auth/logout")
def logout():
    session.clear()
    if wants_json():
        return jsonify(ok=True)
    return redirect("/")
