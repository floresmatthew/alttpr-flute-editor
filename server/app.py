"""Flute tune library. Wires the three layers together:

    web/       UI layer: routes, Jinja templates, JSON API      (calls services only)
    services/  business logic: permissions, limits, ratings      (calls data only)
    data/      data layer: models, repositories, unit of work    (talks to the database)

Run:  gunicorn -w 2 -b 0.0.0.0:8000 'app:create_app()'
"""
import os
from datetime import timedelta

from flask import Flask

import web
from data import normalize_db_url  # noqa: F401  (re-exported for tools and tests)
from services import build_services

HERE = os.path.dirname(os.path.abspath(__file__))


def create_app(config=None):
    cfg = {
        "SECRET_KEY": os.environ.get("SECRET_KEY", ""),
        "DATABASE_URL": os.environ.get("DATABASE_URL", "sqlite:///tracks.db"),
        "DISCORD_CLIENT_ID": os.environ.get("DISCORD_CLIENT_ID", ""),
        "DISCORD_CLIENT_SECRET": os.environ.get("DISCORD_CLIENT_SECRET", ""),
        "DISCORD_REDIRECT_URI": os.environ.get("DISCORD_REDIRECT_URI", ""),
        "BOOTSTRAP_ADMIN_DISCORD_ID": os.environ.get("BOOTSTRAP_ADMIN_DISCORD_ID", ""),
        "COOKIE_SECURE": os.environ.get("COOKIE_SECURE", "1") != "0",
    }
    cfg.update(config or {})
    if not cfg["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY (e.g. python -c 'import secrets; print(secrets.token_hex(32))').")
    try:
        bootstrap_admin = int(cfg["BOOTSTRAP_ADMIN_DISCORD_ID"]) if str(cfg["BOOTSTRAP_ADMIN_DISCORD_ID"]).strip() else None
    except ValueError:
        raise RuntimeError("BOOTSTRAP_ADMIN_DISCORD_ID must be a Discord user ID (a number).")

    app = Flask(__name__, static_folder=None, template_folder=os.path.join(HERE, "web", "templates"))
    app.config.update(
        SECRET_KEY=cfg["SECRET_KEY"],
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg["COOKIE_SECURE"],
        # Its own cookie name, so another app on the same host (say localhost:8000) cannot
        # overwrite this one's login. A sign-in lasts 30 days from the last visit:
        # each request sends the cookie again with a fresh expiry, until the user signs out.
        SESSION_COOKIE_NAME="flute_session",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_REFRESH_EACH_REQUEST=True,
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    services = build_services(
        cfg["DATABASE_URL"],
        discord={"client_id": cfg["DISCORD_CLIENT_ID"], "client_secret": cfg["DISCORD_CLIENT_SECRET"],
                 "redirect_uri": cfg["DISCORD_REDIRECT_URI"]},
        profile_fn=cfg.get("PROFILE_FN"),
        bootstrap_admin=bootstrap_admin,
    )
    web.register(app, services)
    return app


if __name__ == "__main__":
    create_app().run(debug=False)
