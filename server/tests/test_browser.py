"""Browser tests: the editor's JavaScript in a real browser, against the real app.

They need Playwright (pip install -r requirements-dev.txt). By default they use the Microsoft
Edge already on this machine; set FLUTE_BROWSER=chromium to use Playwright's own Chromium
(after `playwright install chromium`). Without Playwright they are skipped.
"""
import json
import os
import re
import sys
import threading

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.serving import make_server  # noqa: E402

from tools.dev_server import build_app  # noqa: E402

ORIG = "E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00"
ORIG_REVERB = "E0 0D 04 00 A8 08 28 AB B0 B2 B7 B2 60 B4 08 1E AB B0 B2 B7 B2 60 B4 00"
SHORT = "E0 0D 08 46 AB B0 B2 00"
LONG = "E0 0D 08 46 " + " ".join(["AB", "B0"] * 20) + " 00"   # 45 bytes
from tools.dev_server import SONG  # noqa: E402  the game's weathervane tune
ECHO = SONG.replace("0E 3C AB B0", "16 1E AB 0E B0").replace("78 B0 00", "70 B0 00")
H = {"X-Requested-With": "fetch"}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    app = build_app("sqlite:///" + str(tmp_path_factory.mktemp("db") / "browser.db"))
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % server.server_port
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    channel = os.environ.get("FLUTE_BROWSER", "msedge")
    with playwright_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel=None if channel == "chromium" else channel)
        except Exception as e:
            pytest.skip("No browser for Playwright (%s). Set FLUTE_BROWSER=chromium after "
                        "`playwright install chromium`." % e)
        yield b
        b.close()


@pytest.fixture
def open_as(site, browser):
    """open_as("alice") -> a page signed in as Alice (None for signed out)."""
    contexts = []

    def make(who=None, **opts):
        ctx = browser.new_context(base_url=site, accept_downloads=True, **opts)
        contexts.append(ctx)
        if who:
            assert ctx.request.get("/dev?as=%s" % who).ok
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.js_errors = errors
        return page
    yield make
    for c in contexts:
        c.close()


def load(page, hex_text):
    page.evaluate("h => Flute.load(h)", hex_text)


def fake_rom(accomp=0x3E):
    """1 MB of zeros with the bytes Record checks for, like an unheadered US ROM."""
    rom = bytearray(0x100000)
    rom[0xD0BF4:0xD0BF6] = b"\xA0\x23"
    rom[0xD0C4A:0xD0C4C] = b"\xB5\x23"
    rom[0xD0C60] = accomp
    rom[0xD0B9C:0xD0BA0] = b"\x24\x1C\xE3\x1B"   # SFX1 $17 and $18: the activation song and its echo
    rom[0xD0BC6] = 0x18
    return bytes(rom)


def record(page, rom, name="z.sfc"):
    """Press Record with this ROM; returns the patched file's bytes, or None if nothing downloaded."""
    page.evaluate("document.getElementById('msg').textContent=''")
    try:
        with page.expect_download(timeout=5000) as d:
            page.set_input_files("#romfile", {"name": name, "mimeType": "application/octet-stream", "buffer": rom})
        return open(d.value.path(), "rb").read()
    except playwright_api.TimeoutError:
        return None


def hx(b):
    return " ".join("%02X" % x for x in b)


# ---- the editor -------------------------------------------------------
def test_editor_opens_with_the_original_tune(open_as):
    page = open_as()
    page.goto("/")
    assert page.input_value("#hex") == ORIG
    assert page.locator("#totalBytes").text_content() == "21 of 45 bytes"
    assert page.locator(".rvtag:visible").count() == 0
    assert not page.js_errors


def test_no_reverb_tag_shows_only_past_21_bytes(open_as):
    page = open_as()
    page.goto("/")
    load(page, LONG)
    tag = page.locator(".rvtag").first
    assert tag.is_visible()
    tag.focus()
    tip = page.locator("#rvTip1")
    assert tip.is_visible() and "Up to 21 bytes" in tip.text_content()
    load(page, SHORT)
    assert page.locator(".rvtag:visible").count() == 0
    load(page, "E0 0D 08 46 " + " ".join(["AB", "B0"] * 21) + " 00")   # 47 bytes: "over" shows instead
    assert page.locator(".rvtag:visible").count() == 0
    assert page.locator("#totalBytes").text_content() == "47 of 45 bytes · 2 over"


def test_share_links_carry_45_byte_tunes(open_as):
    page = open_as()
    page.goto("/?t=" + LONG.replace(" ", ""))
    assert page.input_value("#hex") == LONG



def test_copy_link_sits_with_the_play_controls_and_copies_the_tune(open_as):
    page = open_as()
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.goto("/?t=" + LONG.replace(" ", ""))
    assert page.locator("#share").is_visible()   # no need to open Details
    page.click("#share")
    page.wait_for_function("navigator.clipboard.readText().then(t => t.includes('?t='))")
    link = page.evaluate("navigator.clipboard.readText()")
    assert link.endswith("/?t=" + LONG.replace(" ", ""))
    page.click("#detailsBtn")
    assert [page.locator(b).text_content() for b in ("#load", "#copy", "#hexClear", "#reset")] == ["Load", "Copy", "Clear", "Reset"]
    page.fill("#hex", "E0 0D 08 46 B0 00"); page.click("#load")
    page.click("#reset")                                   # back to the game's own tune
    assert page.input_value("#hex") == ORIG

# ---- Record -----------------------------------------------------------
def test_record_a_short_tune_keeps_the_reverb(open_as):
    page = open_as()
    page.goto("/")
    out = record(page, fake_rom(accomp=0x00))   # even after a long tune switched it off
    assert out is not None, page.locator("#msg").text_content()
    assert hx(out[0xD1750:0xD1750 + 21]) == ORIG
    assert hx(out[0xD1765:0xD1765 + 24]) == ORIG_REVERB
    assert out[0xD0C60] == 0x3E


def test_record_a_long_tune_switches_the_reverb_off(open_as):
    page = open_as()
    page.goto("/")
    load(page, LONG)
    out = record(page, fake_rom())
    assert out is not None, page.locator("#msg").text_content()
    assert hx(out[0xD1750:0xD1750 + 45]) == LONG
    assert out[0xD0C60] == 0x00


def test_record_with_a_copier_header(open_as):
    page = open_as()
    page.goto("/")
    out = record(page, b"\0" * 0x200 + fake_rom(), "h.smc")
    assert out is not None and hx(out[0xD1950:0xD1950 + 21]) == ORIG and out[0xD0E60] == 0x3E


def test_record_refuses_an_unknown_rom(open_as):
    page = open_as()
    page.goto("/")
    assert record(page, fake_rom(accomp=0x12)) is None
    assert "accompaniment byte" in page.locator("#msg").text_content()
    assert record(page, b"\0" * 1000) is None
    assert "does not look like a SNES ROM" in page.locator("#msg").text_content()


# ---- editing ----------------------------------------------------------
def submit(page, title, hex_text, **more):
    """Submit through the API; returns the travel tune (or with more=..., the whole set)."""
    r = page.request.post("/api/tracks", data=json.dumps(dict({"title": title, "hex": hex_text}, **more)),
                          headers=dict(H, **{"Content-Type": "application/json"}))
    assert r.ok, r.text()
    return r.json() if more else r.json()["travel"]


def test_author_edits_a_tune(open_as):
    page = open_as("alice")
    t = submit(page, "Before", "E0 0D 08 46 A4 A6 A8 00")
    page.goto("/?t=" + t["compact"])
    edit = page.locator("#editBtn")
    edit.wait_for()
    assert edit.text_content() == "Edit"
    edit.click()
    head(page, "editing")
    assert page.locator("#editSave").is_disabled() and page.locator("#submit").is_hidden()
    assert page.locator("#tuneMeta").text_content() == "editing"                 # no "by" for your own tune
    assert page.locator("#title").get_attribute("readonly") is None
    page.fill("#title", "After")
    page.click("#editSave")
    head(page, "pending")
    assert page.input_value("#title") == "After" and page.locator("#title").get_attribute("readonly") is not None
    got = page.request.get("/api/tracks/lookup?hex=" + t["compact"]).json()["pending"]["travel"]
    assert got["id"] == t["id"] and got["title"] == "After"
    assert not page.js_errors


def test_admin_sees_edit_as_admin_on_someone_elses_tune(open_as):
    page = open_as("admin")
    page.goto("/?t=" + "E0 0D 10 46 A0 A2 A4 00".replace(" ", ""))   # Alice's "Low hum"
    edit = page.locator("#editBtn")
    edit.wait_for()
    assert edit.text_content() == "Edit as admin"
    edit.click()
    head(page, "editing")
    assert page.locator("#tuneMeta").text_content() == "editingby Alice"


def test_other_members_cannot_edit(open_as):
    page = open_as("bob")
    page.goto("/?t=" + "E0 0D 10 46 A0 A2 A4 00".replace(" ", ""))
    head(page, "library")
    assert page.locator("#editBtn").is_hidden() and page.locator("#submit").is_hidden()
    assert page.locator("#tuneMeta").text_content() == "by Alice"


# ---- cleanup: title, byte count by the transport, the admin speed slider ----
def test_editor_title_and_byte_count_by_the_transport(open_as):
    page = open_as()
    page.goto("/")
    assert page.title() == "LttP Flute Library"
    assert page.locator("#totalBytes").text_content() == "21 of 45 bytes"
    load(page, "E0 0D 08 46 " + " ".join(["AB", "B0"] * 21) + " 00")   # 47 bytes
    assert page.locator("#totalBytes.over").text_content() == "47 of 45 bytes · 2 over"


def test_no_one_gets_a_speed_slider(open_as):
    page = open_as("admin")
    page.goto("/")
    assert page.locator("#speedBtn").count() == 0 and page.locator("#speed").count() == 0


def test_the_deck_keys_have_words_and_link_is_one_of_them(open_as):
    page = open_as()
    page.goto("/")
    words = page.locator("#deck .key .kl").all_text_contents()
    assert words[:4] == ["Play", "Patch", "Clear", "Link"]
    assert page.locator("#ipsKey").is_hidden()                       # the original tune is not a library tune
    page.click("#play")
    assert page.locator("#playWord").text_content() == "Pause"
    page.click("#play")                                              # paused: the play icon, so "Play"
    assert page.locator("#playWord").text_content() == "Play"
    page.evaluate("FluteCore.stop()")



def staff_values(page):
    return page.evaluate("() => [...document.querySelectorAll('#staff [data-value]')]"
                         ".map(g => g.getAttribute('class') + ':' + g.getAttribute('data-value'))")


def test_length_buttons_and_dotted_switch(open_as):
    page = open_as()
    page.goto("/")
    load(page, SHORT)
    names = page.locator("#chips [data-base]").all_text_contents()
    assert [n.strip() for n in names] == ["32nd", "16th", "8th", "Quarter", "Half", "Whole"]
    page.click("#chips [data-base='Quarter']")
    assert page.input_value("#dur") == "32" and page.locator("#durName").text_content() == "= Quarter"
    page.click("#dotted")
    assert page.input_value("#dur") == "48" and page.locator("#durName").text_content() == "= Dotted quarter"
    page.click("#chips [data-base='8th']")                 # Dotted stays on: a dotted 8th
    assert page.input_value("#dur") == "24"
    page.click("#dotted")
    assert page.input_value("#dur") == "16"
    page.click("#chips [data-base='Whole']")
    assert page.input_value("#dur") == "127" and page.locator("#dotted").is_disabled()
    page.fill("#dur", "40")
    assert page.locator("#durName").text_content() == "= Quarter + 16th (tied)"


def test_the_staff_draws_notes_and_rests_by_length(open_as):
    page = open_as()
    page.goto("/")
    # whole, half, dotted half, quarter, dotted quarter, 8th, 16th, 32nd, then rests
    load(page, "E0 0D 7F 46 B0 40 B2 60 B4 20 B0 30 AB 10 A9 08 AB 04 AD "
               "7F 00 B0 40 B0 20 B0 10 B0 70 46 B0 00")
    assert staff_values(page) == [
        "note:Whole", "note:Half", "note:Dotted half", "note:Quarter", "note:Dotted quarter",
        "note:8th", "note:16th", "note:32nd",
        "rest:Whole", "rest:Half", "rest:Quarter", "rest:8th", "note:Double-dotted half"]
    # the original tune: five 16ths and a dotted half, twice
    load(page, ORIG)
    assert staff_values(page) == (["note:16th"] * 5 + ["note:Dotted half"]) * 2


# ---- library -------------------------------------------------------------
def titles(page):
    return [t.strip() for t in page.locator("tbody .c-tune a").all_text_contents()]


def test_library_sort_applies_at_once(open_as):
    page = open_as()
    page.goto("/library?q=a")
    page.select_option("#sort", "top")
    page.wait_for_url("**/library?q=a&sort=top")
    assert titles(page)[0] == "Quarter star"                        # the only rated one comes first
    assert page.locator("form[role=search] button").count() == 0    # no Search button


def test_library_search_updates_as_you_type(open_as):
    page = open_as("alice")
    page.goto("/library")
    page.evaluate("window.stillHere = true")                        # gone if the page reloads
    page.locator("#q").press_sequentially("bob", delay=30)          # matches the author
    page.wait_for_url("**/library?q=bob")
    assert sorted(titles(page)) == ["Quarter star"]
    assert page.evaluate("document.activeElement.id") == "q"        # still typing in the box
    page.fill("#q", "low")                                          # matches a title
    page.wait_for_url("**/library?q=low")
    assert titles(page) == ["Low hum"]
    assert page.locator("#libStatus").text_content() == "1 tune found"
    assert page.locator("#libTabs a", has_text="My tunes").get_attribute("href") == "/library?q=low&scope=mine"
    page.click("#libClear a")                                       # Clear search puts the whole list back
    page.wait_for_url("**/library")
    assert len(titles(page)) >= 3 and page.input_value("#q") == ""
    assert page.evaluate("window.stillHere") is True                # never a full page load
    page.locator("tbody [data-copy]").first.wait_for(state="visible")   # the swapped-in buttons work


def test_library_more_menu_deletes_after_opening(open_as):
    page = open_as("alice")
    r = page.request.post("/api/tracks", data=json.dumps({"title": "Throwaway", "hex": "E0 0D 08 46 C0 BE 00"}),
                          headers=dict(H, **{"Content-Type": "application/json"}))
    assert r.ok, r.text()
    page.goto("/library?scope=mine")
    row = page.locator("tr", has_text="Throwaway")
    item = row.get_by_role("button", name="Delete tune")
    assert not item.is_visible()
    row.locator("details.more summary").click()
    assert item.is_visible()
    page.mouse.click(5, 5)                                       # an outside click closes it
    assert not item.is_visible()
    row.locator("details.more summary").click()
    page.keyboard.press("Escape")
    assert not item.is_visible()
    row.locator("details.more summary").click()
    with page.expect_navigation():
        item.click()
    assert page.locator("tr", has_text="Throwaway").count() == 0
    assert 'Deleted "Throwaway"' in page.content()


def test_library_on_a_phone_is_cards(open_as):
    page = open_as("alice", viewport={"width": 390, "height": 800})
    page.goto("/library")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390   # nothing hangs off the side
    row = page.locator("tbody tr", has=page.get_by_role("link", name="Weathervane", exact=True))
    box = row.bounding_box()
    assert box["width"] <= 390
    for part in (".c-tune", ".c-travel", ".c-act", ".c-acts", ".c-date"):
        b = row.locator(part).bounding_box()
        assert b["x"] >= box["x"] and b["x"] + b["width"] <= box["x"] + box["width"] + 1, part
    # the title, then a line for each part, each with its label
    tune, travel, act = (row.locator(p).bounding_box() for p in (".c-tune", ".c-travel", ".c-act"))
    assert tune["y"] < travel["y"] < act["y"]
    assert row.locator(".c-travel .plabel").is_visible() and row.locator(".c-act .plabel").text_content() == "Weathervane tune"
    assert row.locator(".c-act .by").text_content().strip() == "by Alice"
    acts = row.locator(".acts .btn")
    assert len({round(acts.nth(i).bounding_box()["y"]) for i in range(acts.count())}) == 1   # buttons on one line
    assert page.locator("thead").bounding_box()["height"] <= 1
    page.set_viewport_size({"width": 1200, "height": 800})
    assert row.locator(".plabel").first.is_hidden()                      # the table's head says it there


def test_library_menu_edit_opens_the_editor_editing(open_as):
    page = open_as("alice")
    page.goto("/library")
    mine, bobs = page.locator("tr", has_text="Low hum"), page.locator("tr", has_text="Quarter star")
    assert bobs.locator("details.more").count() == 0               # nothing in it for Alice
    mine.locator("details.more summary").click()
    items = mine.locator(".menu a, .menu button")
    assert [items.nth(i).text_content().strip() for i in range(items.count())] == ["Edit tune", "Delete tune"]
    items.first.click()
    head(page, "editing")
    assert page.input_value("#title") == "Low hum"
    assert "edit=1" not in page.url and "t=" in page.url           # a reload does not start editing again


def test_edit_flag_is_ignored_for_someone_elses_tune(open_as):
    page = open_as("alice")
    page.goto("/?t=E00D1046A4A200&edit=1")                          # Bob's Quarter star
    head(page, "library")
    assert "edit=1" not in page.url


# ---- the activation song --------------------------------------------------
def label(page, text):
    """Wait until the Submit button says this."""
    page.locator("#submit", has_text=re.compile("^%s$" % re.escape(text))).wait_for()


def head(page, mode):
    """Wait until the header shows this: new, library, pending or editing."""
    page.locator('#tuneHead[data-mode="%s"]' % mode).wait_for(state="attached")


def tab(page, part):
    page.click("#tab-" + part)


def test_the_switch_shows_each_part_and_inserts_the_travel_tune(open_as):
    page = open_as("alice")
    page.goto("/?t=" + SHORT.replace(" ", ""))
    assert page.locator("#tab-travel").get_attribute("aria-selected") == "true"
    assert page.locator("#pstat-activation").text_content() == "None yet"
    label(page, "Submit travel tune")
    ins = page.locator("#insTravel")
    assert "off" in ins.get_attribute("class")                        # hidden on the travel tab, but its space is kept
    y = page.locator("#staffCard").bounding_box()["y"]
    tab(page, "activation")
    assert page.locator("#staffCard").bounding_box()["y"] == y        # the staff does not move
    assert "off" not in ins.get_attribute("class")
    assert page.locator("#totalBytes").text_content() == "3 of 64 bytes"
    ins.click()                                                       # an empty staff: a copy
    assert page.input_value("#hex") == SHORT
    assert page.locator("#pstat-activation").text_content() == "New · 8 of 64 bytes"
    label(page, "Submit both")
    assert "a=" + SHORT.replace(" ", "") in page.evaluate("Flute.query()")
    page.keyboard.press("Escape")
    page.locator("#staff").focus()
    for _ in range(3):
        page.keyboard.press("ArrowLeft")                              # select the first note, then insert after it
    ins.click()
    n = page.evaluate("Flute.state().travel.n")
    assert page.evaluate("Flute.state().activation.n") == 2 * n
    assert page.evaluate("Flute.hexOf('activation')") == "E0 0D 08 46 AB AB B0 B2 B0 B2 00"   # after the first note
    tab(page, "travel")
    assert page.input_value("#hex") == SHORT and page.locator("#totalBytes").text_content() == "8 of 45 bytes"
    assert page.locator("#staffCard").bounding_box()["y"] == y
    assert not page.js_errors


def test_each_tab_has_an_info_button(open_as):
    page = open_as(viewport={"width": 390, "height": 800})
    page.goto("/")
    tip, other = page.locator("#tip-activation"), page.locator("#tip-travel")
    assert tip.is_hidden() and other.is_hidden()
    page.get_by_role("button", name="About the weathervane tune").click()
    tip.wait_for(state="visible")
    assert "Kakariko weathervane" in tip.text_content() and "about 11.5 s" in tip.text_content()   # the length to aim for
    assert "about 2.3 s" in other.text_content()
    assert page.locator("#total").text_content().endswith("(the game\u2019s: 2.3 s)")
    assert page.locator("#tab-travel").get_attribute("aria-selected") == "true"     # it does not switch tabs
    page.get_by_role("button", name="About the travel tune").click()
    other.wait_for(state="visible")
    assert tip.is_hidden() and "every time you play the flute" in other.text_content()
    page.keyboard.press("Escape")
    other.wait_for(state="hidden")
    page.get_by_role("button", name="About the travel tune").click()
    other.wait_for(state="visible")
    page.locator("h1, .card").first.click(position={"x": 5, "y": 5})                # a click elsewhere closes it
    other.wait_for(state="hidden")


def test_a_long_first_note_is_marked_on_the_staff(open_as):
    page = open_as()
    page.goto("/")
    tab(page, "activation")
    load(page, "E0 0D 78 46 AB 00")                                   # 120 ticks: the echo would make it 128
    mark = page.locator("#staff text.firstlong")
    assert mark.count() == 1 and "119" in mark.text_content()
    page.locator("#staff").focus()
    page.keyboard.press("ArrowRight")
    info = page.locator("#selinfo")
    assert "Too long" in info.text_content() and "8 ticks longer" in info.text_content()
    load(page, "E0 0D 77 46 AB 00")
    assert page.locator("#staff text.firstlong").count() == 0
    tab(page, "travel")
    load(page, "E0 0D 78 46 AB 00")                                   # the travel tune has no echo
    assert page.locator("#staff text.firstlong").count() == 0


def test_too_long_is_said_once_above_the_staff(open_as):
    page = open_as("alice")
    page.goto("/?t=" + SHORT.replace(" ", ""))
    tab(page, "activation")
    load(page, "E0 0D 08 46 " + " ".join(["AB"] * 61) + " 00")     # 66 bytes
    assert page.locator("#totalBytes").text_content() == "66 of 64 bytes · 2 over"
    page.locator("#submit:disabled").wait_for()
    assert page.locator("#submit").text_content() == "Submit both"          # greyed, its label unchanged
    assert page.locator("#pstat-activation").text_content() == "New · 66 of 64 bytes"
    assert "bad" not in page.locator("#pstat-activation").get_attribute("class")
    assert page.locator("#tuneHead .hint").count() == 0                     # no "Shorten it" line
    load(page, "E0 0D 78 46 AB 00")                                   # a first note too long for the echo
    page.locator("#submit:disabled").wait_for()
    assert page.locator("#submit").text_content() == "Submit both" and page.locator("#staff text.firstlong").count() == 1
    load(page, "E0 0D 77 46 AB 00")
    page.locator("#submit:enabled").wait_for()


def test_the_staff_stays_put_when_the_header_changes(open_as):
    for size in ({"width": 1280, "height": 900}, {"width": 390, "height": 900}):
        page = open_as("bob", viewport=size)
        page.goto("/?t=E00D0846ABB000")                               # a new tune: the title box
        head(page, "new")
        y = page.evaluate("document.querySelector('.parts').getBoundingClientRect().top + scrollY")
        page.goto("/?t=E00D1046A4A200&a=" + SONG.replace("78 B0 00", "78 A4 00").replace(" ", ""))   # his pair, pending
        head(page, "pending")
        assert page.evaluate("document.querySelector('.parts').getBoundingClientRect().top + scrollY") == y, size
        page.goto("/?t=E00D1046A4A200")                               # his tune in the library
        page.locator("#editBtn").wait_for(state="visible")
        assert page.evaluate("document.querySelector('.parts').getBoundingClientRect().top + scrollY") == y, size
        page.click("#editBtn")
        head(page, "editing")
        assert page.evaluate("document.querySelector('.parts').getBoundingClientRect().top + scrollY") == y, size


def test_a_song_is_added_only_to_your_own_tune(open_as):
    bob, admin = open_as("bob"), open_as("admin")
    t = submit(bob, "Bob's lonely tune", "E0 0D 08 46 B4 B5 B7 00")
    assert admin.request.post("/api/tracks/%d/approve" % t["id"], headers=H).ok
    # Alice: the same travel tune with a song of hers is a tune of her own
    page = open_as("alice")
    page.goto("/?t=" + t["compact"])
    head(page, "library")
    assert page.locator("#pstat-activation").text_content() == "None yet"
    assert page.locator("#prate-travel .stars button").count() == 5           # Alice may rate Bob's travel tune, in its tab
    assert page.locator("#pstat-travel").text_content() == ""                # no "In the library", no "by"
    tab(page, "activation")
    with page.expect_response(lambda r: "/api/tracks/lookup" in r.url and "activation=" in r.url):
        page.click("#insTravel")
    label(page, "Submit both")
    assert page.locator("#title").get_attribute("readonly") is None and page.input_value("#title") == ""
    # Bob: the song is added to his own tune
    page = open_as("bob")
    page.goto("/?t=" + t["compact"])
    head(page, "library")
    tab(page, "activation")
    page.click("#insTravel")
    label(page, "Submit weathervane tune")
    assert page.input_value("#title") == "Bob's lonely tune" and page.locator("#title").get_attribute("readonly") is not None
    with page.expect_navigation():
        page.click("#submit")
    assert "Submitted" in page.content()
    s = page.request.get("/api/tracks?scope=mine").json()["sets"][0]
    assert s["travel"]["id"] == t["id"] and s["activation"]["status"] == "pending"


def test_a_tune_with_a_song_shows_both_parts_and_records_both(open_as):
    page = open_as()
    page.goto("/library")
    row = page.locator("tbody tr", has=page.get_by_role("link", name="Weathervane", exact=True))
    assert row.locator(".c-act [data-play]").count() == 1                  # its own play button
    row.locator(".c-tune a").click()
    head(page, "library")
    assert page.locator("#prate-travel .rating").count() == 1 and page.locator("#prate-activation .rating").count() == 1
    assert page.locator("#ips").is_visible() and page.locator("#ips .kl").text_content() == "Save IPS"
    assert page.locator("#ips").get_attribute("href").endswith(".ips")
    out = record(page, fake_rom())
    assert out is not None, page.locator("#msg").text_content()
    assert "travel tune and the weathervane tune" in page.locator("#msg").text_content()
    assert hx(out[0xD0FD4:0xD0FD4 + 64]) == SONG and hx(out[0xD0F93:0xD0F93 + 65]) == ECHO
    assert hx(out[0xD1750:0xD1750 + 21]) == ORIG


def test_record_without_a_song_leaves_the_roms_song_alone(open_as):
    page = open_as()
    page.goto("/")
    rom = bytearray(fake_rom())
    rom[0xD0FD4:0xD0FD8] = b"\x12\x34\x56\x78"
    out = record(page, bytes(rom))
    assert out is not None and out[0xD0FD4:0xD0FD8] == b"\x12\x34\x56\x78"


def test_the_review_card_is_a_checklist(open_as):
    page = open_as("admin")
    page.goto("/review")
    card = page.locator("article.rcard", has_text="Quarter star")              # Bob's song for his own tune
    assert card.locator(".rline").count() == 2
    travel, song = card.locator(".rline").nth(0), card.locator(".rline").nth(1)
    assert "in the library" in travel.text_content() and travel.locator("input[type=checkbox]").count() == 0
    assert song.locator("input[type=checkbox]").is_checked() and "by Bob" in song.text_content()
    with page.expect_navigation():
        card.get_by_role("button", name="Approve ticked").click()
    assert 'Approved "Quarter star"' in page.content()
    lib = open_as().request.get("/api/tracks?q=quarter").json()["sets"][0]
    assert lib["travel"]["author"] == "Bob" and lib["activation"]["author"] == "Bob"



def test_the_menu_on_the_last_row_is_not_cut_off(open_as):
    page = open_as("alice")
    page.goto("/library?sort=old")
    row = page.locator("tbody tr").last
    row.locator("details.more summary").click()
    item = row.locator(".menu a, .menu button").last
    item.wait_for()
    item.scroll_into_view_if_needed()
    b = item.bounding_box()
    hit = page.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('.menu') !== null",
                        [b["x"] + b["width"] / 2, b["y"] + b["height"] - 4])
    assert hit, "the last menu item is hidden"                  # it is on top, not clipped by the table
