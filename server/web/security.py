"""Request setup shared by every route: who is signed in, CSRF checks, security headers,
error pages, and the helpers templates use."""
import secrets
from datetime import datetime, timezone

from flask import current_app, g, jsonify, render_template, request, session

from services import ServiceError
from services.tune import editor_rules

STATUS = {"invalid": 400, "unauthenticated": 401, "forbidden": 403, "not_found": 404,
          "conflict": 409, "rate_limited": 429}


def services():
    return current_app.extensions["flute"]


def actor():
    return g.get("actor")


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def wants_json():
    return request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "fetch"


def ago(value):
    """ISO time -> "5m ago", "3d ago" or a date."""
    if not value:
        return "Never"
    try:
        d = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return value
    s = (datetime.now(timezone.utc) - d).total_seconds()
    if s < 60:
        return "Just now"
    for limit, size, unit in ((3600, 60, "m"), (86400, 3600, "h"), (86400 * 30, 86400, "d")):
        if s < limit:
            return "%d%s ago" % (s // size, unit)
    return d.strftime("%Y-%m-%d")


def days_ago(value):
    """A date ("2026-12-19") -> "today", "yesterday", "3 days ago", "2 weeks ago", "5 months ago"."""
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return value or ""
    n = (datetime.now(timezone.utc).date() - d).days
    if n <= 0:
        return "today"
    if n == 1:
        return "yesterday"
    for limit, size, unit in ((14, 1, "day"), (60, 7, "week"), (365, 30, "month"), (10**6, 365, "year")):
        if n < limit:
            k = n // size
            return "%d %s%s ago" % (k, unit, "" if k == 1 else "s")
    return value


def init(app):
    @app.before_request
    def load_actor():
        g.actor = services().auth.actor(session.get("uid"))

    @app.before_request
    def csrf_guard():
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        # Scripts send this header, which other sites cannot add without a CORS preflight.
        if request.headers.get("X-Requested-With") == "fetch":
            return None
        # Page forms carry a token tied to the session.
        sent = request.form.get("csrf_token", "")
        if sent and secrets.compare_digest(sent, session.get("csrf", "")):
            return None
        if wants_json() or request.path.startswith("/auth/"):
            return jsonify(error="Missing X-Requested-With header."), 400
        return render_template("error.html", message="This form expired. Go back, reload the page and try again."), 400

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self' https://discord.com"
        )
        if request.path.startswith("/api/") or request.path.startswith("/auth/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(ServiceError)
    def service_error(e):
        code = STATUS.get(e.kind, 400)
        if wants_json():
            return jsonify(error=e.message), code
        return render_template("error.html", message=e.message), code

    def simple(code, msg):
        def handler(_):
            if wants_json():
                return jsonify(error=msg), code
            return render_template("error.html", message=msg), code
        return handler

    app.register_error_handler(404, simple(404, "Not found."))
    app.register_error_handler(405, simple(405, "Method not allowed."))
    app.register_error_handler(413, simple(413, "Request too large."))

    @app.context_processor
    def template_helpers():
        a = actor()
        return {
            "actor": a,
            "csrf_token": csrf_token,
            "pending_reviews": services().tracks.pending_count(a) if a else None,
            "login_failed": request.args.get("login") == "failed",
            "tune_rules": editor_rules(),
        }

    app.jinja_env.filters["ago"] = ago
    app.jinja_env.filters["days_ago"] = days_ago
