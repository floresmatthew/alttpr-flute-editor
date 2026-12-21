"""Run the site on your own machine with test accounts and a few tunes. No Discord or Postgres needed.

    python tools/dev_server.py                 http://127.0.0.1:8765, data in tools/dev.db
    python tools/dev_server.py --port 9000 --fresh

Sign in at /dev as admin, alice or bob. The browser tests (tests/test_browser.py) build the same app.

Never deploy this. It lets anyone sign in as anyone.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from flask import redirect, request, session  # noqa: E402

from app import create_app  # noqa: E402

# code -> (Discord id, name, username). Ada's Discord id is the bootstrap admin, so she gets every role.
PEOPLE = {"admin": ("900", "Ada", "ada"), "alice": ("100", "Alice", "alice"), "bob": ("200", "Bob", "bob")}
ADMIN_ID = "900"
# (author, title, travel tune hex, activation song hex or None, approved)
SONG = ("E0 0D 0E 3C AB B0 B2 B7 B2 66 B4 0E AB B0 B2 B7 B2 66 B4 0E AD B2 B4 B9 B4 66 B5 0E B4 B5 B7 78 B2 "
        "0E B0 B5 B9 BE BB 66 BC 0E BC BB B9 B7 B9 66 B4 0E AB B2 B4 B7 B2 66 B5 0E B5 B2 AF 78 B0 00")   # the game's own
TUNES = [
    ("alice", "Song of Storms-ish", "E0 0D 08 46 AB B0 A9 B0 AB 18 64 AD B0 00", None, True),
    ("alice", "Low hum", "E0 0D 10 46 A0 A2 A4 00", None, True),
    ("bob", "Quarter star", "E0 0D 10 46 A4 A2 00", None, True),
    ("bob", "Waiting for review", "E0 0D 08 46 B0 B2 00", None, False),
    ("alice", "Weathervane", "E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00", SONG, True),
]

DEV_PAGE = """<!DOCTYPE html><meta charset="utf-8"><title>Dev sign-in</title>
<body style="font:16px system-ui;margin:40px">
<h1>Local dev server</h1>
<p>Signed in as: <b>%s</b></p>
<p>Sign in as: %s</p>
<p><a href="/">Open the editor</a></p>
</body>"""


def build_app(db_url, seed=True):
    """The real app, with a stand-in for Discord: signing in with code "alice" signs in as Alice."""
    app = create_app({
        "SECRET_KEY": "dev-only-not-secret", "DATABASE_URL": db_url, "COOKIE_SECURE": False,
        # Any values do: sign-in goes through /dev, never to Discord.
        "DISCORD_CLIENT_ID": "dev", "DISCORD_CLIENT_SECRET": "dev", "DISCORD_REDIRECT_URI": "http://127.0.0.1/auth/callback",
        "BOOTSTRAP_ADMIN_DISCORD_ID": ADMIN_ID,
        "PROFILE_FN": lambda code: PEOPLE[code],
    })
    services = app.extensions["flute"]
    if seed:
        _seed(services)

    @app.get("/dev")
    def dev():
        who = request.args.get("as")
        if who in PEOPLE:
            session.clear()
            session["uid"] = services.auth.sign_in(who)
            session.permanent = True
            nxt = request.args.get("next", "/")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
        me = services.auth.actor(session.get("uid"))
        links = " · ".join('<a href="/dev?as=%s">%s</a>' % (k, v[1]) for k, v in PEOPLE.items())
        return DEV_PAGE % (me.name if me else "nobody", links)

    @app.before_request
    def no_discord():
        if request.path == "/auth/login":   # the menu's "Sign in with Discord" comes here instead
            return redirect("/dev")
        return None

    return app


def _seed(services):
    """Add the sample tunes to an empty database, and a weathervane tune by Bob for his
    "Quarter star" that waits for review."""
    actors = {k: services.auth.actor(services.auth.sign_in(k)) for k in PEOPLE}
    admin = actors["admin"]
    if services.tracks.list(admin, "pending")["total"] or services.tracks.list(None)["total"]:
        return   # already seeded
    for who, title, hx, song, approved in TUNES:
        s = services.tracks.submit(actors[who], title, hx, song)
        if approved:
            parts = ["travel"] + (["activation"] if song else [])
            services.tracks.review_set(admin, s["travel"]["id"], s["activation"] and s["activation"]["id"], "approve", parts)
    quarter = services.tracks.lookup(None, "E0 0D 10 46 A4 A2 00")["set"]["travel"]
    services.ratings.rate(actors["alice"], quarter["id"], 4)
    services.tracks.submit(actors["bob"], None, activation_hex=SONG.replace("78 B0 00", "78 A4 00"), travel_id=quarter["id"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=os.path.join(ROOT, "tools", "dev.db"))
    ap.add_argument("--fresh", action="store_true", help="delete the dev database first")
    a = ap.parse_args()
    if a.fresh and os.path.exists(a.db):
        os.remove(a.db)
    app = build_app("sqlite:///" + a.db)
    print("Dev server: http://127.0.0.1:%d/dev  (sign in as admin, alice or bob)" % a.port, flush=True)
    app.run(host="127.0.0.1", port=a.port, debug=False)


if __name__ == "__main__":
    main()
