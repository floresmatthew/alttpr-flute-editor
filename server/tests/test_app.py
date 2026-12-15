import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from app import create_app, normalize_db_url
from tune import TuneError, check_hex, normalize_title

ORIG = "E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00"
H = {"X-Requested-With": "fetch"}


# ---- tune validation ------------------------------------------------
def test_original_tune_is_valid():
    hx, notes = check_hex(ORIG)
    assert hx == ORIG and notes == 12


@pytest.mark.parametrize("bad", [
    "", "ZZ", "E0 0D 08 46 AB 0",                                   # not hex pairs
    "E0 0D 08 46 AB",                                               # no terminator
    "E0 0C 08 46 AB 00",                                            # wrong instrument
    "E0 0D 08 AB 00",                                               # first note lacks volume
    "E0 0D 08 46 00",                                               # no notes
    "E0 0D 08 46 AB 00 AB 00",                                      # 00 mid-stream
    "E0 0D 08 46 C8 00",                                            # pitch out of range
    "E0 0D 08 46 FF 00",                                            # loop command not allowed
    "E0 0D 08 46 10 AB 00",                                         # volume followed by non-note
    "E0 0D 08 46 AB 08 00",                                         # length with no note
    "E0 0D 08 46 " + "AB " * 17 + "00",                             # 22 bytes
])
def test_bad_tunes_rejected(bad):
    with pytest.raises(TuneError):
        check_hex(bad)


def test_formats_accepted():
    assert check_hex("e00d0846abb000")[0] == "E0 0D 08 46 AB B0 00"
    assert check_hex("0xE0,0x0D,0x08,0x46,0xAB,0x00")[1] == 1


def test_title_normalizing():
    assert normalize_title("  Song ‮of   storms\n") == "Song of storms"
    with pytest.raises(TuneError):
        normalize_title("   ")
    with pytest.raises(TuneError):
        normalize_title("x" * 61)


# ---- API ------------------------------------------------------------
DB_URL = os.environ.get("TEST_DATABASE_URL")  # set to a Postgres URL to run against Postgres


@pytest.fixture
def world(tmp_path):
    people = {}
    url = DB_URL or "sqlite:///" + str(tmp_path / "t.db")
    if DB_URL:
        from sqlalchemy import create_engine, text
        eng = create_engine(normalize_db_url(DB_URL))
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    app = create_app({
        "SECRET_KEY": "test", "DATABASE_URL": url,
        "DISCORD_CLIENT_ID": "id", "DISCORD_CLIENT_SECRET": "sec", "DISCORD_REDIRECT_URI": "http://x/auth/callback",
        "BOOTSTRAP_ADMIN_DISCORD_ID": "900", "COOKIE_SECURE": False, "PROFILE_FN": lambda code: people[code],
    })
    app.people = people
    people.update({"alice": ("100", "Alice"), "bob": ("200", "Bob"), "admin": ("900", "Ada"),
                   "carol": ("300", "Carol")})

    def client(who=None):
        c = app.test_client()
        if who:
            c.get("/auth/login")
            with c.session_transaction() as s:
                state = s["oauth_state"]
            r = c.get("/auth/callback?code=%s&state=%s" % (who, state))
            assert r.status_code == 302 and r.headers["Location"] == "/"
        return c
    return app, client


def submit(c, title="Tune", hx=ORIG):
    return c.post("/api/tracks", json={"title": title, "hex": hx}, headers=H)


def uid(c):
    return c.get("/api/me").get_json()["user"]["id"]


def test_anonymous(world):
    _, client = world
    c = client()
    assert c.get("/api/me").get_json() == {"user": None, "permissions": [], "roles": []}
    assert submit(c).status_code == 401
    assert c.get("/api/tracks").status_code == 200
    assert c.get("/api/tracks?scope=mine").status_code == 401
    assert c.get("/api/tracks?scope=pending").status_code == 403
    assert c.put("/api/tracks/1/rating", json={"score": 5}, headers=H).status_code == 401
    assert c.get("/").status_code == 200 and c.get("/hex-format.html").status_code == 200
    assert c.get("/static/editor.js").status_code == 200 and c.get("/static/library.js").status_code == 200
    assert c.get("/healthz").get_json() == {"ok": True}


def test_first_login_roles_and_bootstrap(world):
    _, client = world
    a = client("alice").get("/api/me").get_json()
    assert a["user"]["name"] == "Alice" and a["roles"] == ["member"]
    assert set(a["permissions"]) == {"track.submit", "track.rate", "track.delete_own"}
    ad = client("admin").get("/api/me").get_json()
    assert ad["roles"] == ["admin", "member"] and "user.manage_roles" in ad["permissions"]


def test_display_name_refreshed(world):
    app, client = world
    alice = client("alice")
    submit(alice, "Mine")
    app.people["alice"] = ("100", "Alicia")
    again = client("alice")
    assert again.get("/api/me").get_json()["user"]["name"] == "Alicia"
    assert again.get("/api/tracks?scope=mine").get_json()["tracks"][0]["author"] == "Alicia"


def test_submit_review_flow(world):
    _, client = world
    alice, admin, anon = client("alice"), client("admin"), client()
    r = submit(alice, "Song of the flute")
    assert r.status_code == 201 and r.get_json()["status"] == "pending"
    tid = r.get_json()["id"]
    assert anon.get("/api/tracks").get_json()["total"] == 0
    assert alice.get("/api/tracks?scope=mine").get_json()["total"] == 1
    assert alice.post("/api/tracks/%d/approve" % tid, headers=H).status_code == 403
    assert admin.get("/api/tracks?scope=pending").get_json()["total"] == 1
    assert admin.post("/api/tracks/%d/approve" % tid, headers=H).status_code == 200
    lst = anon.get("/api/tracks?q=flute").get_json()
    assert lst["total"] == 1 and lst["tracks"][0]["author"] == "Alice" and lst["tracks"][0]["rating"] is None
    assert anon.get("/api/tracks?q=alic").get_json()["total"] == 1
    assert anon.get("/api/tracks?q=100%25").get_json()["total"] == 0


def test_duplicates_and_limits(world):
    _, client = world
    alice, bob = client("alice"), client("bob")
    assert submit(alice).status_code == 201
    assert submit(bob).status_code == 409
    for i in range(4):
        assert submit(alice, "t%d" % i, "E0 0D 08 46 %02X 00" % (0xAB + i)).status_code == 201
    assert submit(alice, "x", "E0 0D 08 46 B5 00").status_code == 429
    assert submit(alice, "", "E0 0D 08 46 B6 00").status_code == 400
    assert submit(alice, "bad", "E0 0D 08 46 AB").status_code == 400


def test_ratings(world):
    _, client = world
    alice, bob, carol, admin = client("alice"), client("bob"), client("carol"), client("admin")
    tid = submit(alice).get_json()["id"]
    # cannot rate before approval
    assert bob.put("/api/tracks/%d/rating" % tid, json={"score": 4}, headers=H).status_code == 404
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    assert alice.put("/api/tracks/%d/rating" % tid, json={"score": 5}, headers=H).status_code == 403
    for bad in (0, 6, "5", 4.5, True, None):
        assert bob.put("/api/tracks/%d/rating" % tid, json={"score": bad}, headers=H).status_code == 400
    j = bob.put("/api/tracks/%d/rating" % tid, json={"score": 4}, headers=H).get_json()
    assert j["rating"] == 4 and j["ratings"] == 1 and j["my_rating"] == 4
    j = bob.put("/api/tracks/%d/rating" % tid, json={"score": 2}, headers=H).get_json()
    assert j["rating"] == 2 and j["ratings"] == 1
    j = carol.put("/api/tracks/%d/rating" % tid, json={"score": 5}, headers=H).get_json()
    assert j["rating"] == 3.5 and j["ratings"] == 2
    assert bob.get("/api/tracks").get_json()["tracks"][0]["my_rating"] == 2
    assert client().get("/api/tracks").get_json()["tracks"][0]["my_rating"] is None
    j = bob.delete("/api/tracks/%d/rating" % tid, headers=H).get_json()
    assert j["rating"] == 5 and j["ratings"] == 1


def test_top_sort_uses_weighted_average(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    raters = [client("bob"), client("carol")]
    one = submit(alice, "one vote", "E0 0D 08 46 AB 00").get_json()["id"]
    many = submit(alice, "two votes", "E0 0D 08 46 B0 00").get_json()["id"]
    for t in (one, many):
        admin.post("/api/tracks/%d/approve" % t, headers=H)
    raters[0].put("/api/tracks/%d/rating" % one, json={"score": 5}, headers=H)
    for r in raters:
        r.put("/api/tracks/%d/rating" % many, json={"score": 5}, headers=H)
    titles = [t["title"] for t in client().get("/api/tracks?sort=top").get_json()["tracks"]]
    assert titles == ["two votes", "one vote"]


def test_delete_permissions(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    t1 = submit(alice, "a", "E0 0D 08 46 AB 00").get_json()["id"]
    t2 = submit(alice, "b", "E0 0D 08 46 B0 00").get_json()["id"]
    assert bob.delete("/api/tracks/%d" % t1, headers=H).status_code == 403
    assert alice.delete("/api/tracks/%d" % t1, headers=H).status_code == 200
    assert admin.delete("/api/tracks/%d" % t2, headers=H).status_code == 200


def test_ban_by_revoking_member_survives_relogin(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    a_id = uid(alice)
    r = admin.post("/api/users/%d/roles" % a_id, json={"role": "member", "action": "revoke", "reason": "spam"}, headers=H)
    assert r.status_code == 200 and r.get_json()["roles"] == []
    assert submit(alice).status_code == 403
    again = client("alice")
    assert again.get("/api/me").get_json()["roles"] == []
    assert submit(again).status_code == 403
    # browsing still works
    assert again.get("/api/tracks").status_code == 200


def test_role_management(world):
    app, client = world
    alice, admin, bob = client("alice"), client("admin"), client("bob")
    a_id, ad_id = uid(alice), uid(admin)
    assert bob.get("/api/users").status_code == 403
    assert bob.post("/api/users/%d/roles" % a_id, json={"role": "moderator", "action": "grant"}, headers=H).status_code == 403
    users = admin.get("/api/users?q=ali").get_json()
    assert [u["name"] for u in users["users"]] == ["Alice"] and users["all_roles"] == ["admin", "member", "moderator"]
    assert admin.get("/api/users?q=100").get_json()["users"][0]["name"] == "Alice"
    r = admin.post("/api/users/%d/roles" % a_id, json={"role": "moderator", "action": "grant"}, headers=H).get_json()
    assert r["changed"] and r["roles"] == ["member", "moderator"]
    assert alice.get("/api/tracks?scope=pending").status_code == 200
    assert admin.post("/api/users/%d/roles" % a_id, json={"role": "nope", "action": "grant"}, headers=H).status_code == 400
    assert admin.post("/api/users/%d/roles" % ad_id, json={"role": "admin", "action": "revoke"}, headers=H).status_code == 400


def test_csrf_and_logout(world):
    _, client = world
    alice = client("alice")
    assert alice.post("/api/tracks", json={"title": "x", "hex": ORIG}).status_code == 400
    assert alice.post("/auth/logout", headers=H).status_code == 200
    assert alice.get("/api/me").get_json()["user"] is None


def test_login_state_checked(world):
    _, client = world
    c = client()
    c.get("/auth/login")
    assert c.get("/auth/callback?code=alice&state=wrong").headers["Location"] == "/?login=failed"


def test_headers_and_secret_required(world):
    _, client = world
    r = client().get("/")
    assert "script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Frame-Options"] == "DENY"
    assert client().get("/api/me").headers["Cache-Control"] == "no-store"
    with pytest.raises(RuntimeError):
        create_app({"SECRET_KEY": ""})


def test_db_url_normalized():
    assert normalize_db_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_db_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"
