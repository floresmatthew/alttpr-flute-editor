import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from app import create_app, normalize_db_url
from services.tune import TuneError, check_hex, normalize_title, parse_hex, reverb, reverb_volume, build_ips

ORIG = "E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00"
ORIG_REVERB = "E0 0D 04 00 A8 08 28 AB B0 B2 B7 B2 60 B4 08 1E AB B0 B2 B7 B2 60 B4 00"   # 0xD1765 in the US ROM
H = {"X-Requested-With": "fetch"}
# The game's flute activation song (SFX1 $17, 0xD0FD4) and its echo (SFX1 $18, 0xD0F93), from a US ROM.
MEL = ("E0 0D 0E 3C AB B0 B2 B7 B2 66 B4 0E AB B0 B2 B7 B2 66 B4 0E AD B2 B4 B9 B4 66 B5 0E B4 B5 B7 78 B2 "
       "0E B0 B5 B9 BE BB 66 BC 0E BC BB B9 B7 B9 66 B4 0E AB B2 B4 B7 B2 66 B5 0E B5 B2 AF 78 B0 00")
ECH = ("E0 0D 16 1E AB 0E B0 B2 B7 B2 66 B4 0E AB B0 B2 B7 B2 66 B4 0E AD B2 B4 B9 B4 66 B5 0E B4 B5 B7 78 B2 "
       "0E B0 B5 B9 BE BB 66 BC 0E BC BB B9 B7 B9 66 B4 0E AB B2 B4 B7 B2 66 B5 0E B5 B2 AF 70 B0 00")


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
    "E0 0D 08 46 90 00",                                            # below the staff ($91)
    "E0 0D 08 46 C1 00",                                            # above the staff ($C0)
    "E0 0D 08 46 FF 00",                                            # loop command not allowed
    "E0 0D 08 46 10 AB 00",                                         # volume followed by non-note
    "E0 0D 08 46 AB 08 00",                                         # length with no note
    "E0 0D 08 00 00",                                               # volume 00 with no note
    "E0 0D 08 46 " + "AB " * 41 + "00",                             # 46 bytes
])
def test_bad_tunes_rejected(bad):
    with pytest.raises(TuneError):
        check_hex(bad)


def test_tunes_up_to_45_bytes_are_accepted():
    assert check_hex("E0 0D 08 46 " + "AB " * 40 + "00")[1] == 40   # 45 bytes
    assert check_hex("E0 0D 08 46 " + "AB " * 17 + "00")[1] == 17   # 22 bytes


def test_staff_range_ends_are_accepted():
    assert check_hex("E0 0D 08 46 91 C0 00")[1] == 2


def test_volume_zero_is_a_rest():
    hx, notes = check_hex("E0 0D 04 00 A8 08 46 AB 00")
    assert notes == 2


# ---- reverb (SFX2 $3E) ------------------------------------------------
def test_reverb_of_original_matches_the_game():
    assert " ".join("%02X" % b for b in reverb(parse_hex(ORIG))) == ORIG_REVERB


@pytest.mark.parametrize("v,want", [(70, 40), (60, 30), (100, 70), (40, 20), (127, 97), (1, 1), (0, 0)])
def test_reverb_volume_30_lower_but_never_below_half(v, want):
    assert reverb_volume(v) == want


def test_reverb_is_three_bytes_longer_and_copies_rests():
    t = parse_hex("E0 0D 08 46 AB 08 00 AB 08 46 B0 00")
    assert reverb(t).hex(" ").upper() == "E0 0D 04 00 A8 08 28 AB 08 00 AB 08 28 B0 00"
    full = parse_hex("E0 0D 08 46 " + "AB " * 16 + "00")   # 21 bytes
    assert len(reverb(full)) == 24


def test_ips_writes_tune_and_reverb():
    t = parse_hex(ORIG)
    ips = build_ips(t)
    assert ips == (b"PATCH" + b"\x0d\x17\x50" + b"\x00\x15" + t
                   + b"\x0d\x17\x65" + b"\x00\x18" + parse_hex(ORIG_REVERB)
                   + b"\x0d\x0c\x60" + b"\x00\x01" + b"\x3e" + b"EOF")   # reverb on
    assert build_ips(t, header=True)[5:8] == b"\x0d\x19\x50"


def test_ips_for_a_long_tune_switches_the_reverb_off():
    t = parse_hex("E0 0D 08 46 " + "AB " * 18 + "00")   # 23 bytes
    assert build_ips(t) == (b"PATCH" + b"\x0d\x17\x50" + b"\x00\x17" + t
                            + b"\x0d\x0c\x60" + b"\x00\x01" + b"\x00" + b"EOF")
    assert build_ips(t, header=True)[-9:-3] == b"\x0d\x0e\x60\x00\x01\x00"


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
    people.update({"alice": ("100", "Alice", "alice"), "bob": ("200", "Bob", "bob"), "admin": ("900", "Ada", "ada"),
                   "carol": ("300", "Carol", "carol"), "dave": ("400", "Dave", "dave")})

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


def pair(c, title="Tune", hx=ORIG, act=None, **extra):
    return c.post("/api/tracks", json=dict({"title": title, "hex": hx, "activation": act or MEL}, **extra), headers=H)


def approve(admin, *ids):
    for i in ids:
        r = admin.post("/api/tracks/%d/approve" % i, headers=H)
        assert r.status_code == 200, r.get_json()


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
    for page, code in (("/library", 200), ("/about", 200), ("/release-notes", 200), ("/roadmap", 200),
                       ("/review", 401), ("/admin/users", 401)):
        r = c.get(page)
        assert r.status_code == code and b'class="nav"' in r.data, page
    for js in ("theme", "site", "core", "editor", "editor-page"):
        assert c.get("/static/%s.js" % js).status_code == 200, js
    assert c.get("/static/site.css").status_code == 200
    assert c.get("/healthz").get_json() == {"ok": True}
    assert c.get("/api/audit").status_code == 403
    assert c.get("/api/tracks?scope=reviewed").status_code == 403


def test_first_login_roles_and_bootstrap(world):
    _, client = world
    a = client("alice").get("/api/me").get_json()
    assert a["user"]["name"] == "Alice" and a["roles"] == ["member"]
    assert set(a["permissions"]) == {"track.submit", "track.rate", "track.delete_own", "track.edit_own"}
    ad = client("admin").get("/api/me").get_json()
    assert ad["roles"] == ["admin", "member"] and "user.manage_roles" in ad["permissions"]


def test_display_name_refreshed(world):
    app, client = world
    alice = client("alice")
    submit(alice, "Mine")
    app.people["alice"] = ("100", "Alicia")
    again = client("alice")
    assert again.get("/api/me").get_json()["user"]["name"] == "Alicia"
    assert again.get("/api/tracks?scope=mine").get_json()["sets"][0]["travel"]["author"] == "Alicia"


def test_submit_review_flow(world):
    _, client = world
    alice, admin, anon = client("alice"), client("admin"), client()
    r = submit(alice, "Song of the flute")
    assert r.status_code == 201 and r.get_json()["travel"]["status"] == "pending"
    tid = r.get_json()["travel"]["id"]
    assert anon.get("/api/tracks").get_json()["total"] == 0
    assert alice.get("/api/tracks?scope=mine").get_json()["total"] == 1
    assert alice.post("/api/tracks/%d/approve" % tid, headers=H).status_code == 403
    assert admin.get("/api/tracks?scope=pending").get_json()["total"] == 1
    assert admin.post("/api/tracks/%d/approve" % tid, headers=H).status_code == 200
    lst = anon.get("/api/tracks?q=flute").get_json()
    assert lst["total"] == 1 and lst["sets"][0]["travel"]["author"] == "Alice" and lst["sets"][0]["travel"]["rating"] is None
    assert anon.get("/api/tracks?q=alic").get_json()["total"] == 1
    assert anon.get("/api/tracks?q=100%25").get_json()["total"] == 0


def test_duplicates_and_limits(world):
    _, client = world
    alice, bob, carol, admin = client("alice"), client("bob"), client("carol"), client("admin")
    first = submit(alice).get_json()["travel"]["id"]
    second = submit(bob).get_json()["travel"]["id"]                 # a pending tune never blocks anyone
    assert admin.post("/api/tracks/%d/approve" % first, headers=H).status_code == 200
    assert submit(carol).status_code == 409                          # the same travel tune alone is in the library
    r = admin.post("/api/tracks/%d/approve" % second, headers=H)     # checked again when approving
    assert r.status_code == 409 and "already approved" in r.get_json()["error"]
    for i in range(4):                                              # a pair counts as one submission
        assert pair(carol, "t%d" % i, "E0 0D 08 46 %02X 00" % (0xAB + i)).status_code == 201
    assert submit(carol, "t4", "E0 0D 08 46 B5 00").status_code == 201
    assert submit(carol, "x", "E0 0D 08 46 B6 00").status_code == 429
    assert submit(alice, "", "E0 0D 08 46 B6 00").status_code == 400
    assert submit(alice, "bad", "E0 0D 08 46 AB").status_code == 400


def test_ratings(world):
    _, client = world
    alice, bob, carol, admin = client("alice"), client("bob"), client("carol"), client("admin")
    tid = submit(alice).get_json()["travel"]["id"]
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
    assert bob.get("/api/tracks").get_json()["sets"][0]["travel"]["my_rating"] == 2
    assert client().get("/api/tracks").get_json()["sets"][0]["travel"]["my_rating"] is None
    j = bob.delete("/api/tracks/%d/rating" % tid, headers=H).get_json()
    assert j["rating"] == 5 and j["ratings"] == 1


def test_top_sort_uses_weighted_average(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    raters = [client("bob"), client("carol")]
    one = submit(alice, "one vote", "E0 0D 08 46 AB 00").get_json()["travel"]["id"]
    many = submit(alice, "two votes", "E0 0D 08 46 B0 00").get_json()["travel"]["id"]
    for t in (one, many):
        admin.post("/api/tracks/%d/approve" % t, headers=H)
    raters[0].put("/api/tracks/%d/rating" % one, json={"score": 5}, headers=H)
    for r in raters:
        r.put("/api/tracks/%d/rating" % many, json={"score": 5}, headers=H)
    titles = [t["title"] for t in client().get("/api/tracks?sort=top").get_json()["sets"]]
    assert titles == ["two votes", "one vote"]


def test_delete_permissions(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    t1 = submit(alice, "a", "E0 0D 08 46 AB 00").get_json()["travel"]["id"]
    t2 = submit(alice, "b", "E0 0D 08 46 B0 00").get_json()["travel"]["id"]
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


def test_sign_in_lasts_30_days_from_last_visit(world):
    from email.utils import parsedate_to_datetime
    from datetime import datetime, timezone
    app, client = world
    c = app.test_client()
    go = c.get("/auth/login").headers.get("Location", "")
    assert go.startswith("https://discord.com/oauth2/authorize?") and "prompt=none" in go
    with c.session_transaction() as s:
        state = s["oauth_state"]
    cookie = c.get("/auth/callback?code=alice&state=%s" % state).headers.get("Set-Cookie", "")
    assert cookie.startswith("flute_session=") and "HttpOnly" in cookie
    expires = parsedate_to_datetime(cookie.split("Expires=")[1].split(";")[0])
    assert 29 <= (expires - datetime.now(timezone.utc)).days <= 30
    renewed = c.get("/api/me").headers.get("Set-Cookie", "")   # every visit renews the 30 days
    assert renewed.startswith("flute_session=")
    expires = parsedate_to_datetime(renewed.split("Expires=")[1].split(";")[0])
    assert 29 <= (expires - datetime.now(timezone.utc)).days <= 30
    page = c.get("/").data.decode()
    assert '<span class="who">Alice</span>' in page and 'class="role"' not in page
    c.post("/auth/logout", headers=H)
    assert c.get("/api/me").get_json()["user"] is None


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


def test_lookup(world):
    _, client = world
    alice, bob, admin, anon = client("alice"), client("bob"), client("admin"), client()
    empty = {"set": None, "twin": None, "pending": None, "mine": None}
    assert anon.get("/api/tracks/lookup?hex=E00D0846AB00").get_json() == empty
    assert anon.get("/api/tracks/lookup?hex=nonsense").get_json() == empty
    tid = submit(alice, "Secret").get_json()["travel"]["id"]
    compact = ORIG.replace(" ", "")
    # pending: it never blocks anyone, so others learn nothing; the author and moderators see it
    assert bob.get("/api/tracks/lookup?hex=" + compact).get_json() == empty
    assert alice.get("/api/tracks/lookup?hex=" + compact).get_json()["pending"]["status"] == "pending"
    assert admin.get("/api/tracks/lookup?hex=" + compact).get_json()["pending"]["title"] == "Secret"
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    bob.put("/api/tracks/%d/rating" % tid, json={"score": 4}, headers=H)
    j = bob.get("/api/tracks/lookup?hex=" + compact).get_json()
    assert j["set"]["travel"]["id"] == tid and j["set"]["travel"]["my_rating"] == 4 and j["set"]["activation"] is None
    assert anon.get("/api/tracks/lookup?hex=" + compact).get_json()["set"]["travel"]["author"] == "Alice"
    # with a weathervane tune on the other staff: no such set, but the same travel tune is in the library
    q = "/api/tracks/lookup?hex=%s&activation=%s" % (compact, MEL.replace(" ", ""))
    j = bob.get(q).get_json()
    assert j["set"] is None and j["twin"]["travel"]["id"] == tid and j["mine"] is None   # Alice's, not his to add to
    assert alice.get(q).get_json()["mine"]["travel"]["id"] == tid                       # hers, so she can add one


def test_review_scopes_sorts_and_pending_count(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    first = submit(alice, "first", "E0 0D 08 46 AB 00").get_json()["travel"]["id"]
    second = submit(alice, "second", "E0 0D 08 46 B0 00").get_json()["travel"]["id"]
    assert admin.get("/api/me").get_json()["pending_reviews"] == 2
    assert alice.get("/api/me").get_json()["pending_reviews"] is None
    old = admin.get("/api/tracks?scope=pending&sort=old").get_json()["sets"]
    assert [t["title"] for t in old] == ["first", "second"] and old[0]["activation"] is None
    assert old[0]["blocks"] == [] and old[0]["warnings"] == []
    assert bob.get("/api/tracks?scope=reviewed").status_code == 403
    admin.post("/api/tracks/%d/reject" % first, headers=H)
    admin.post("/api/tracks/%d/approve" % second, headers=H)
    done = admin.get("/api/tracks?scope=reviewed").get_json()
    assert done["total"] == 2 and {t["travel"]["status"] for t in done["sets"]} == {"approved", "rejected"}
    assert all(t["travel"]["reviewed"] for t in done["sets"])
    assert admin.get("/api/me").get_json()["pending_reviews"] == 0
    bob.put("/api/tracks/%d/rating" % second, json={"score": 3}, headers=H)
    third = submit(bob, "third", "E0 0D 08 46 B2 00").get_json()["travel"]["id"]
    admin.post("/api/tracks/%d/approve" % third, headers=H)
    most = [t["title"] for t in client().get("/api/tracks?sort=most").get_json()["sets"]]
    assert most == ["second", "third"]


def test_users_detail_and_audit(world):
    _, client = world
    alice, admin, bob = client("alice"), client("admin"), client("bob")
    submit(alice)
    a_id = uid(alice)
    admin.post("/api/users/%d/roles" % a_id, json={"role": "moderator", "action": "grant", "reason": "helps out"}, headers=H)
    u = admin.get("/api/users?q=ali").get_json()["users"][0]
    assert u["tunes"] == 1 and u["last_login"].endswith("Z")
    assert bob.get("/api/audit").status_code == 403
    log = admin.get("/api/audit").get_json()
    top = log["entries"][0]
    assert top["action"] == "grant" and top["role"] == "moderator" and top["user"] == "Alice"
    assert top["actor"] == "Ada" and top["reason"] == "helps out"
    # first sign-in grants have no actor
    assert any(e["actor"] is None and e["reason"] == "first sign-in" for e in log["entries"])
    assert log["total"] == len(admin.get("/api/audit?limit=50").get_json()["entries"])


# ---- pages (forms) --------------------------------------------------
import re


def csrf(c, path="/"):
    m = re.search(rb'name="csrf_token" value="([^"]+)"', c.get(path).data)
    return m.group(1).decode()


def test_pages_render_for_each_role(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    tid = submit(alice, "Pending one").get_json()["travel"]["id"]
    page = alice.get("/").data
    assert b"Alice" in page and b'href="/review"' not in page and b'href="/admin/users"' not in page
    assert alice.get("/review").status_code == 403 and alice.get("/admin/users").status_code == 403
    a = admin.get("/").data
    assert b'href="/review"' in a and b'<span class="count">1</span>' in a and b'href="/admin/users"' in a
    r = admin.get("/review")
    assert r.status_code == 200 and b"Pending one" in r.data
    assert b"Alice" in admin.get("/admin/users?q=ali").data
    assert b"Pending one" in alice.get("/library?scope=mine").data
    assert b"Pending one" not in client().get("/library").data
    assert client().get("/tracks/%d.ips" % tid).status_code == 404  # not approved yet


def test_forms_need_a_token(world):
    _, client = world
    alice = client("alice")
    r = alice.post("/submit", data={"title": "x", "hex": ORIG})
    assert r.status_code == 400
    r = alice.post("/submit", data={"title": "x", "hex": ORIG, "csrf_token": "wrong"})
    assert r.status_code == 400


def test_submit_review_rate_delete_through_forms(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    r = alice.post("/submit", data={"title": "Form tune", "hex": ORIG, "csrf_token": csrf(alice)})
    assert r.status_code == 302 and r.headers["Location"].startswith("/?t=")
    tid = alice.get("/api/tracks?scope=mine").get_json()["sets"][0]["travel"]["id"]
    r = admin.post("/review/%d/approve" % tid, data={"csrf_token": csrf(admin), "next": "/review"})
    assert r.status_code == 302 and r.headers["Location"] == "/review"
    assert b"Approved" in admin.get("/review").data
    tok = csrf(bob, "/library")
    bob.post("/tracks/%d/rate" % tid, data={"score": "4", "csrf_token": tok, "next": "/library"})
    t = bob.get("/api/tracks").get_json()["sets"][0]["travel"]
    assert t["my_rating"] == 4 and t["ratings"] == 1
    bob.post("/tracks/%d/rate" % tid, data={"score": "clear", "csrf_token": tok})
    assert bob.get("/api/tracks").get_json()["sets"][0]["travel"]["ratings"] == 0
    # unsafe "next" values fall back to the library
    r = bob.post("/tracks/%d/rate" % tid, data={"score": "5", "csrf_token": tok, "next": "//evil.example"})
    assert r.headers["Location"] == "/library"
    ips = client().get("/tracks/%d.ips" % tid)
    assert ips.status_code == 200 and ips.data.startswith(b"PATCH\x0d\x17\x50") and ips.data.endswith(b"EOF")
    assert "Form-tune.ips" in ips.headers["Content-Disposition"]
    r = bob.post("/tracks/%d/delete" % tid, data={"csrf_token": tok})
    assert r.status_code == 302 and b"cannot delete" in bob.get("/library").data
    alice.post("/tracks/%d/delete" % tid, data={"csrf_token": csrf(alice, "/library")})
    assert alice.get("/api/tracks?scope=mine").get_json()["total"] == 0


def test_library_rows_and_stars(world):
    _, client = world
    alice, bob, carol, admin = client("alice"), client("bob"), client("carol"), client("admin")
    tid = submit(alice, "Star tune").get_json()["travel"]["id"]
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    for c, score in ((bob, 5), (carol, 4), (admin, 4)):   # average 4.33 -> 4.25 stars
        c.put("/api/tracks/%d/rating" % tid, json={"score": score}, headers=H)
    page = client().get("/library").data.decode()
    # the title opens the tune in the editor; each part has its play/pause button, stars and author
    assert re.search(r'<a href="/\?t=[0-9A-F]+"[^>]*>Star tune</a>.*?data-play="[^"]+" data-title="Star tune"', page, re.S)
    assert '<p class="by small muted">by <a href="/user/alice">Alice</a></p>' in page
    assert re.search(r'class="c-part c-act"><span class="plabel">Weathervane tune</span><span class="small muted">None</span>', page)
    assert "Open in editor" not in page and 'href="/release-notes"' in page
    # stars are laid out 5..1: the fifth is a quarter full, the rest full
    fills = re.findall(r'<span style="--f:(\d+)%"><span>', page)
    assert fills == ["25", "100", "100", "100", "100"] and "Rated 4.25 out of 5" in page
    # someone who has not rated sees the average on buttons; a rater sees their own score
    own = alice.get("/library").data.decode()   # the author cannot rate, so read-only stars too
    assert '<button type="submit" name="score"' not in own and "your tune" in own
    # every tune says whether this person may rate it, and why not
    rate = lambda c: c.get("/api/tracks").get_json()["sets"][0]["travel"]["rate"]
    assert (rate(client()), rate(alice), rate(bob)) == ("signin", "own", "yes")
    lk = bob.get("/api/tracks/lookup?hex=" + ORIG.replace(" ", "")).get_json()["set"]["travel"]
    assert lk["rate"] == "yes" and lk["my_rating"] == 5
    assert bob.put("/api/tracks/%d/rating" % tid, json={"score": 3}, headers=H).get_json()["my_rating"] == 3
    b = bob.get("/library").data.decode()
    assert 'class="stars mine"' in b and b.count('style="--f:100%"') == 3 and ">Weathervane tune<" in b  # his 3, not the average
    assert 'name="next" value="/library#t-%d"' % tid in b
    carol.delete("/api/tracks/%d/rating" % tid, headers=H)
    c2 = carol.get("/library").data.decode()
    assert 'class="stars"' in c2 and re.findall(r'name="score" value="\d" style="--f:(\d+)%"', c2) == ["0", "50", "100", "100", "100"]  # bob 3 + admin 4 = 3.5



SHORT = "E0 0D 10 46 A0 A2 A4 00"


def test_user_page_lists_their_approved_tunes(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    for c, title, hx in ((alice, "Alice one", ORIG), (alice, "Alice pending", SHORT), (bob, "Bob one", "E0 0D 10 46 A4 A2 00")):
        tid = submit(c, title, hx).get_json()["travel"]["id"]
        if "pending" not in title:
            admin.post("/api/tracks/%d/approve" % tid, headers=H)
    page = client().get("/user/alice").data.decode()
    assert "<title>LttP Flute Library · Alice</title>" in page and "<h1" in page and ">Alice</h1>" in page
    assert "Alice one" in page and "Alice pending" not in page and "Bob one" not in page
    # the library links each author to their page
    lib = client().get("/library").data.decode()
    assert '<a href="/user/alice">Alice</a>' in lib and '<a href="/user/bob">Bob</a>' in lib
    # one address per person, and a missing one is a 404
    r = client().get("/user/Alice?sort=top")
    assert r.status_code == 301 and r.headers["Location"].endswith("/user/alice?sort=top")
    assert client().get("/user/nobody").status_code == 404
    # search and sort stay on the page
    found = client().get("/user/alice?q=one&sort=top").data.decode()
    assert 'action="/user/alice"' in found and "Alice one" in found and 'href="/user/alice?sort=top">Clear search' in found


def test_usernames_come_from_discord(world):
    app, client = world
    # someone whose profile has no usable username has no page, so their name is not a link
    app.people.update({"dave": ("400", "Dave"), "erin": ("500", "Erin", "Old#1234")})
    dave, erin, admin = client("dave"), client("erin"), client("admin")
    tid = submit(dave, "Dave one").get_json()["travel"]["id"]
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    lib = client().get("/library").data.decode()
    assert "<p class=\"by small muted\">by Dave</p>" in lib and "/user/dave" not in lib
    # a username changes hands: whoever had it before loses it (they have renamed on Discord)
    app.people["dave"] = ("400", "Dave", "Erin_2")
    client("dave")
    app.people["newbie"] = ("600", "Newbie", "erin_2")
    client("newbie")
    assert ">Newbie</h1>" in client().get("/user/erin_2").data.decode()
    assert "<p class=\"by small muted\">by Dave</p>" in client().get("/library").data.decode()


def test_old_database_gets_the_username_column(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from data.db import Database
    url = "sqlite:///" + str(tmp_path / "old.db")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, discord_id BIGINT NOT NULL UNIQUE, "
                       "display_name TEXT NOT NULL, created_at TIMESTAMP NOT NULL, last_login_at TIMESTAMP)"))
    eng.dispose()
    db = Database(url)
    db.init_schema()
    db.init_schema()                                               # and running it again is fine
    assert "username" in {c["name"] for c in inspect(db.engine).get_columns("users")}
    assert any(i["name"] == "ix_users_username" and i["unique"] for i in inspect(db.engine).get_indexes("users"))


def test_days_ago():
    from datetime import datetime, timedelta, timezone
    from web.security import days_ago
    today = datetime.now(timezone.utc).date()                      # days are counted in UTC, like created_at
    d = lambda n: (today - timedelta(days=n)).isoformat()
    assert [days_ago(d(n)) for n in (0, 1, 3, 13, 14, 59, 60, 400)] == [
        "today", "yesterday", "3 days ago", "13 days ago", "2 weeks ago", "8 weeks ago", "2 months ago", "1 year ago"]
    assert days_ago("not a date") == "not a date"


def test_library_layout(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    tid = submit(alice, "Mine").get_json()["travel"]["id"]
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    out = client().get("/library").data.decode()
    assert "tunes approved" not in out and ">IPS patch<" in out
    assert 'class="tabs"' not in out                               # nothing to switch to when signed out
    hint = out.find("</a> to rate tunes.")
    assert 0 < hint < out.find('role="search"')                     # the sign-in hint is at the top
    assert "to rate tunes." not in alice.get("/library").data.decode()
    assert "Delete tune" not in out and 'class="more"' not in out  # nor anything to delete
    assert "Delete tune" not in bob.get("/library").data.decode()   # not his
    mine = alice.get("/library").data.decode()
    assert re.search(r'<nav class="tabs" id="libTabs" aria-label="Show">\s*<a href="/library" aria-current="page">All tunes</a>', mine)
    assert re.search(r'<details class="more">.*?Delete tune', mine, re.S)
    assert '<time datetime="' in mine and ">today</time>" in mine
    assert 'aria-current="page">My tunes' in alice.get("/library?scope=mine").data.decode()
    assert "Clear search" not in mine and 'href="/library">Clear search' in alice.get("/library?q=zz").data.decode()
    assert "data-live-search" in mine and '<noscript><button type="submit" class="btn">Search</button></noscript>' in mine

def test_role_form_and_reason(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    a_id = uid(alice)
    tok = csrf(admin, "/admin/users")
    r = admin.post("/admin/users/roles", data={"change": "%d:moderator:grant" % a_id, "reason": "trusted",
                                               "csrf_token": tok, "next": "/admin/users?q=ali"})
    assert r.status_code == 302 and r.headers["Location"] == "/admin/users?q=ali"
    page = admin.get("/admin/users?q=ali").data.decode()
    assert "Gave the moderator role to Alice." in page and '"trusted"' in page
    assert admin.post("/admin/users/roles", data={"change": "junk", "csrf_token": tok}).status_code == 302
    assert client("bob").post("/admin/users/roles", data={"change": "%d:admin:grant" % a_id,
                                                          "csrf_token": tok}).status_code == 400  # other session's token


# ---- editing a tune ----------------------------------------------------
NEW = "E0 0D 08 46 AB B0 B2 00"


def edit_tune(c, tid, title="Edited", hx=NEW):
    return c.patch("/api/tracks/%d" % tid, json={"title": title, "hex": hx}, headers=H)


def test_author_edits_own_tune_in_place(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    tid = submit(alice, "First").get_json()["travel"]["id"]
    assert alice.get("/api/tracks/lookup?hex=" + ORIG).get_json()["pending"]["travel"]["edit"] is True
    r = edit_tune(alice, tid, "  Second  ", NEW)
    assert r.status_code == 200
    t = r.get_json()
    assert t["id"] == tid and t["title"] == "Second" and t["hex"] == NEW and t["status"] == "pending"
    assert alice.get("/api/tracks/lookup?hex=" + ORIG).get_json()["pending"] is None   # nothing has the old notes now
    # approved stays approved, and ratings stay
    admin.post("/api/tracks/%d/approve" % tid, headers=H)
    bob.put("/api/tracks/%d/rating" % tid, json={"score": 4}, headers=H)
    t = edit_tune(alice, tid, "Third", ORIG).get_json()
    assert t["status"] == "approved" and t["ratings"] == 1 and t["rating"] == 4
    assert bob.get("/api/tracks/lookup?hex=" + ORIG).get_json()["set"]["travel"]["edit"] is False


def test_who_may_edit(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    tid = submit(alice).get_json()["travel"]["id"]
    assert edit_tune(client(), tid).status_code == 401
    assert edit_tune(bob, tid).status_code == 403
    assert edit_tune(admin, tid, "By the admin").status_code == 200   # admins may edit anyone's
    assert edit_tune(alice, 9999).status_code == 404
    assert edit_tune(alice, tid, "", NEW).status_code == 400            # still validated
    assert edit_tune(alice, tid, "x", "E0 0D 08 46 90 00").status_code == 400
    other = submit(bob, "Bob's", "E0 0D 08 46 B0 00").get_json()["travel"]["id"]
    assert edit_tune(alice, tid, "Clash", "E0 0D 08 46 B0 00").status_code == 200   # pending never blocks
    admin.post("/api/tracks/%d/approve" % other, headers=H)
    assert edit_tune(alice, tid, "Clash", "E0 0D 08 46 B0 00").status_code == 409   # an approved one does


def test_editing_a_rejected_tune_sends_it_back_to_review(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    tid = submit(alice).get_json()["travel"]["id"]
    admin.post("/api/tracks/%d/reject" % tid, headers=H)
    t = edit_tune(alice, tid).get_json()
    assert t["status"] == "pending" and t["reviewed"] is None


def test_new_permissions_reach_existing_roles(tmp_path):
    if DB_URL:
        pytest.skip("uses its own SQLite file")
    from sqlalchemy import create_engine, text
    url = "sqlite:///" + str(tmp_path / "old.db")
    cfg = {"SECRET_KEY": "t", "DATABASE_URL": url, "COOKIE_SECURE": False}
    create_app(cfg)
    eng = create_engine(url)
    with eng.begin() as c:   # a database from before editing existed
        c.execute(text("DELETE FROM role_permissions WHERE permission_id IN "
                       "(SELECT id FROM permissions WHERE name LIKE 'track.edit_%')"))
        c.execute(text("DELETE FROM permissions WHERE name LIKE 'track.edit_%'"))
    create_app(cfg)
    with eng.connect() as c:
        rows = c.execute(text("SELECT r.name, p.name FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
                              "JOIN permissions p ON p.id = rp.permission_id WHERE p.name LIKE 'track.edit_%'")).all()
    eng.dispose()
    assert sorted(rows) == [("admin", "track.edit_any"), ("admin", "track.edit_own"),
                            ("member", "track.edit_own"), ("moderator", "track.edit_own")]


def test_a_45_byte_tune_can_be_submitted_and_patched(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    long_hex = "E0 0D 08 46 " + " ".join(["AB", "B0"] * 20) + " 00"   # 45 bytes
    r = submit(alice, "Long", long_hex)
    assert r.status_code == 201, r.get_json()
    t = r.get_json()["travel"]
    admin.post("/api/tracks/%d/approve" % t["id"], headers=H)
    ips = client().get("/tracks/%d.ips" % t["id"]).data
    assert ips.endswith(b"\x0d\x0c\x60\x00\x01\x00EOF")   # reverb switched off


# ---- weathervane tunes ----------------------------------------------------
MEL2 = MEL.replace("78 B0 00", "78 AB 00")                          # the same song, a different last note


def test_echo_matches_the_game():
    from services.tune import echo, format_hex
    assert check_hex(MEL, "activation")[1] == 44
    assert format_hex(echo(parse_hex(MEL))) == ECH
    with pytest.raises(TuneError):
        check_hex(MEL)                                              # 64 bytes is too long for a travel tune
    with pytest.raises(TuneError):
        check_hex("E0 0D 78 3C AB 00", "activation")                # no room to make the echo's first note longer


def test_a_pair_is_submitted_reviewed_and_patched_together(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    s = pair(alice, "Duet").get_json()
    t, a = s["travel"], s["activation"]
    assert (t["kind"], a["kind"], a["travel_id"], a["title"]) == ("travel", "activation", t["id"], "Duet")
    queue = admin.get("/api/tracks?scope=pending").get_json()
    assert queue["total"] == 1 and queue["sets"][0]["activation"]["id"] == a["id"]
    r = admin.post("/api/tracks/%d/approve" % a["id"], headers=H)
    assert r.status_code == 400 and "travel tune first" in r.get_json()["error"]
    r = admin.post("/review/set", data={"travel_id": t["id"], "activation_id": a["id"], "decision": "approve",
                                        "part": ["travel", "activation"], "csrf_token": csrf(admin, "/review")})
    assert r.status_code == 302
    lib = client().get("/api/tracks").get_json()["sets"]
    assert len(lib) == 1 and lib[0]["activation"]["hex"] == MEL
    for tid in (t["id"], a["id"]):                                  # either part gives the whole set
        ips = client().get("/tracks/%d.ips" % tid)
        assert b"\x0d\x0f\xd4\x00\x40" + parse_hex(MEL) in ips.data
        assert b"\x0d\x0f\x93\x00\x41" + parse_hex(ECH) in ips.data
        assert "Duet-with-weathervane.ips" in ips.headers["Content-Disposition"]
    # renaming the travel tune renames its weathervane tune
    alice.patch("/api/tracks/%d" % t["id"], json={"title": "Duet 2", "hex": ORIG}, headers=H)
    assert client().get("/api/tracks").get_json()["sets"][0]["activation"]["title"] == "Duet 2"


def test_rejecting_a_travel_tune_rejects_its_waiting_song(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    s = pair(alice).get_json()
    admin.post("/api/tracks/%d/reject" % s["travel"]["id"], headers=H)
    mine = alice.get("/api/tracks?scope=mine").get_json()["sets"][0]
    assert mine["travel"]["status"] == mine["activation"]["status"] == "rejected"


def test_a_weathervane_tune_goes_only_with_your_own_travel_tune(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    bobs = submit(bob, "Bob's").get_json()["travel"]["id"]
    approve(admin, bobs)
    r = alice.post("/api/tracks", json={"travel_id": bobs, "activation": MEL}, headers=H)
    assert r.status_code == 404 and "your own travel tune" in r.get_json()["error"]
    s = bob.post("/api/tracks", json={"travel_id": bobs, "activation": MEL}, headers=H)
    assert s.status_code == 201 and s.get_json()["travel"]["id"] == bobs and s.get_json()["title"] == "Bob's"
    r = bob.post("/api/tracks", json={"travel_id": bobs, "activation": MEL2}, headers=H)
    assert r.status_code == 409 and "already has a weathervane tune" in r.get_json()["error"]
    # Alice writes the same travel tune with a song of her own: a set of her own, both parts hers
    a = pair(alice, "Alice's", ORIG, MEL2).get_json()
    assert a["travel"]["id"] != bobs and a["travel"]["author"] == a["activation"]["author"] == "Alice"
    entry = [e for e in admin.get("/api/tracks?scope=pending").get_json()["sets"] if e["travel"]["id"] == a["travel"]["id"]][0]
    assert any("same travel tune is already approved" in w["text"] for w in entry["warnings"]) and not entry["blocks"]
    # deleting Bob's tune takes his song with it, and leaves Alice's alone
    approve(admin, s.get_json()["activation"]["id"])
    assert bob.delete("/api/tracks/%d" % bobs, headers=H).status_code == 200
    mine = alice.get("/api/tracks?scope=mine").get_json()["sets"]
    assert len(mine) == 1 and mine[0]["activation"]["hex"] == MEL2
    assert client().get("/api/tracks").get_json()["total"] == 0


def test_same_parts_in_different_sets(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    s = pair(alice).get_json()
    approve(admin, s["travel"]["id"], s["activation"]["id"])
    r = pair(bob)                                                   # the same pair: blocked
    assert r.status_code == 409 and "already in the library together" in r.get_json()["error"]
    # the same travel tune with another song: a new set of Bob's own, with a warning for the moderator
    b = pair(bob, "Bob's", ORIG, MEL2).get_json()
    assert b["travel"]["id"] != s["travel"]["id"] and b["travel"]["author"] == "Bob"
    # the same song with another travel tune: allowed, with a warning
    c = pair(bob, "Other", NEW, MEL).get_json()
    queue = {e["activation"]["id"]: e for e in admin.get("/api/tracks?scope=pending").get_json()["sets"]}
    assert any("same travel tune is already approved" in w["text"] for w in queue[b["activation"]["id"]]["warnings"])
    assert any("same weathervane tune is already approved" in w["text"] for w in queue[c["activation"]["id"]]["warnings"])
    assert not queue[b["activation"]["id"]]["blocks"] and not queue[c["activation"]["id"]]["blocks"]
    approve(admin, b["travel"]["id"], b["activation"]["id"], c["travel"]["id"], c["activation"]["id"])
    assert client().get("/api/tracks").get_json()["total"] == 3
    # Alice's travel tune has a song, so the same notes alone are still free to submit
    assert submit(bob, "Alone").status_code == 201


def test_the_same_travel_tune_and_a_song_is_a_new_set(world):
    _, client = world
    alice, bob, admin = client("alice"), client("bob"), client("admin")
    t = submit(alice, "Plain").get_json()["travel"]["id"]
    approve(admin, t)
    s = pair(bob, "Mine").get_json()                                # Bob wrote the same travel tune and a song
    assert s["travel"]["id"] != t and s["title"] == "Mine" and s["travel"]["author"] == "Bob"
    j = bob.get("/api/tracks/lookup?hex=%s&activation=%s" % (ORIG, MEL)).get_json()
    assert j["set"] is None and j["pending"]["activation"]["id"] == s["activation"]["id"]
    alone = admin.post("/api/tracks/%d/approve" % s["travel"]["id"], headers=H)   # alone it would be a duplicate
    assert alone.status_code == 409 and "on its own" in alone.get_json()["error"]
    admin.post("/review/set", data={"travel_id": s["travel"]["id"], "activation_id": s["activation"]["id"], "decision": "approve",
                                    "part": ["travel", "activation"], "csrf_token": csrf(admin, "/review")})
    sets = {x["title"]: x for x in client().get("/api/tracks").get_json()["sets"]}
    assert sets["Plain"]["activation"] is None and sets["Mine"]["activation"]["author"] == "Bob"


def test_authors_add_a_song_to_their_own_tune_later(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    t = submit(alice, "Solo").get_json()["travel"]["id"]
    j = alice.get("/api/tracks/lookup?hex=%s&activation=%s" % (ORIG, MEL)).get_json()
    assert j["mine"]["travel"]["id"] == t and j["pending"] is None   # the editor offers to add the song to it
    s = alice.post("/api/tracks", json={"travel_id": t, "activation": MEL}, headers=H)   # pending, but hers
    assert s.status_code == 201 and s.get_json()["travel"]["id"] == t
    assert alice.get("/api/tracks?scope=mine").get_json()["total"] == 1


def test_rom_patch_with_and_without_a_song(world):
    _, client = world
    c = client()
    plain = c.get("/api/rom-patch?hex=" + ORIG.replace(" ", "")).get_json()
    assert {w["at"] for w in plain["writes"]} == {0xD1750, 0xD1765, 0xD0C60} and plain["activation"] is False
    assert all(ch["at"] not in (0xD0B9C, 0xD0B9E, 0xD0BC6) for ch in plain["checks"])   # the song is left alone
    both = c.get("/api/rom-patch?hex=%s&activation=%s" % (ORIG, MEL.replace(" ", ""))).get_json()
    writes = {w["at"]: w["bytes"] for w in both["writes"]}
    assert writes[0xD0FD4] == MEL and writes[0xD0F93] == ECH and both["activation"] is True
    assert {ch["at"] for ch in both["checks"]} >= {0xD0B9C, 0xD0B9E, 0xD0BC6}
    assert c.get("/api/rom-patch?hex=%s&activation=E00D" % ORIG).status_code == 400


def test_a_database_from_before_migrations_is_upgraded(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from data.db import Database
    url = "sqlite:///" + str(tmp_path / "old.db")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, discord_id BIGINT NOT NULL UNIQUE, "
                       "display_name TEXT NOT NULL, created_at TIMESTAMP NOT NULL, last_login_at TIMESTAMP)"))
        c.execute(text("CREATE TABLE tracks (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), "
                       "title VARCHAR(60) NOT NULL, hex TEXT NOT NULL UNIQUE, byte_len SMALLINT NOT NULL, "
                       "status TEXT NOT NULL, reviewed_by INTEGER, reviewed_at TIMESTAMP, rating_sum INTEGER NOT NULL, "
                       "rating_count INTEGER NOT NULL, created_at TIMESTAMP NOT NULL, "
                       "CONSTRAINT tracks_byte_len CHECK (byte_len BETWEEN 4 AND 45))"))
        c.execute(text("INSERT INTO users VALUES (1, 5, 'Old', '2025-01-01', NULL)"))
        c.execute(text("INSERT INTO tracks VALUES (1, 1, 'Old tune', :h, 21, 'approved', NULL, NULL, 0, 0, '2025-01-01')"),
                  {"h": ORIG})
    eng.dispose()
    db = Database(url)
    db.init_schema()
    db.init_schema()
    tables = set(inspect(db.engine).get_table_names())
    assert {"alembic_version", "ratings", "roles", "user_roles"} <= tables
    with db.engine.begin() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002"
        assert c.execute(text("SELECT kind FROM tracks WHERE id = 1")).scalar() == "travel"
        c.execute(text("INSERT INTO tracks (user_id, title, hex, kind, byte_len, status, rating_sum, rating_count, "
                       "created_at) VALUES (1, 'Again', :h, 'travel', 21, 'pending', 0, 0, '2025-01-02')"), {"h": ORIG})


# ---- one source for the tune rules -------------------------------------
def test_record_gets_its_writes_from_the_server(world):
    _, client = world
    c = client()   # anyone, signed in or not: Record works for any tune
    short = c.get("/api/rom-patch?hex=" + ORIG.replace(" ", "")).get_json()
    assert short["reverb"] is True
    assert [(w["at"], w["bytes"]) for w in short["writes"]] == [
        (0xD1750, ORIG), (0xD1765, ORIG_REVERB), (0xD0C60, "3E")]
    assert [(k["at"], k["want"]) for k in short["checks"]] == [
        (0xD0BF4, ["A0 23"]), (0xD0C4A, ["B5 23"]), (0xD0C60, ["3E", "00"])]
    long_hex = "E0 0D 08 46 " + "AB " * 18 + "00"
    long = c.get("/api/rom-patch?hex=" + long_hex.replace(" ", "")).get_json()
    assert long["reverb"] is False and [(w["at"], w["bytes"]) for w in long["writes"]] == [
        (0xD1750, long_hex.strip()), (0xD0C60, "00")]
    assert c.get("/api/rom-patch?hex=E00D0846C800").status_code == 400


def test_the_limits_agree_everywhere(world):
    """The byte limit is written in services/tune.py; the database check, schema.sql and the
    docs page must agree with it."""
    import re
    from data.models import TRACK_BYTE_LEN_CHECK
    from services import tune
    want = ("(kind = 'travel' AND byte_len BETWEEN 4 AND %d) OR (kind = 'activation' AND byte_len BETWEEN 4 AND %d)"
            % (tune.MAX_BYTES, tune.ACTIVATION_MAX_BYTES))
    assert TRACK_BYTE_LEN_CHECK == want
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert "CHECK (%s)" % want in open(os.path.join(root, "schema.sql")).read()
    _, client = world
    docs = client().get("/hex-format.html").get_data(as_text=True)
    assert "ending at <code>0x%X</code>" % (tune.ROM_OFFSET + tune.MAX_BYTES - 1) in docs
    page = client().get("/").get_data(as_text=True)
    assert "Up to %d bytes" % tune.REVERB_MAX_TUNE in page
    rules = re.search(r'<script type="application/json" id="tuneRules">(.*?)</script>', page).group(1)
    import json
    assert json.loads(rules) == tune.editor_rules()


# ---- static files ------------------------------------------------------
def test_static_links_carry_a_content_hash(world):
    import re
    _, client = world
    c = client()
    page = c.get("/").get_data(as_text=True)
    links = re.findall(r'(?:src|href)="(/static/[^"]+)"', page)
    assert links and all(re.search(r"\?v=[0-9a-f]{10}$", u) for u in links), links
    hashed = c.get(links[0])
    assert hashed.status_code == 200 and "immutable" in hashed.headers["Cache-Control"]
    plain = c.get(links[0].split("?")[0])
    assert plain.headers["Cache-Control"] == "no-cache"


def test_the_editor_page_knows_who_is_signed_in(world):
    _, client = world
    alice = client("alice")
    assert 'data-me="%d"' % uid(alice) in alice.get("/").get_data(as_text=True)
    assert 'data-me=""' in client().get("/").get_data(as_text=True)


def test_page_titles_start_with_the_site_name(world):
    _, client = world
    c = client()
    assert "<title>LttP Flute Library</title>" in c.get("/").get_data(as_text=True)
    assert "<title>LttP Flute Library · About</title>" in c.get("/about").get_data(as_text=True)
    assert "<title>LttP Flute Library · Release notes</title>" in c.get("/release-notes").get_data(as_text=True)


def test_newest_means_most_recently_approved(world):
    _, client = world
    alice, admin = client("alice"), client("admin")
    first = submit(alice, "Sent first", "E0 0D 08 46 AB 00").get_json()["travel"]["id"]
    second = submit(alice, "Sent second", "E0 0D 08 46 B0 00").get_json()["travel"]["id"]
    approve(admin, second, first)                                   # the first one sent is approved last
    titles = lambda sort: [x["title"] for x in client().get("/api/tracks?sort=" + sort).get_json()["sets"]]
    assert titles("new") == ["Sent first", "Sent second"]
    assert titles("old") == ["Sent second", "Sent first"]
    page = client().get("/library").get_data(as_text=True)
    assert page.index("Sent first") < page.index("Sent second") and 'title="Approved ' in page
