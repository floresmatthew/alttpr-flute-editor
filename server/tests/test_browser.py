"""Browser tests: the editor's JavaScript in a real browser, against the real app.

They need Playwright (pip install -r requirements-dev.txt). By default they use the Microsoft
Edge already on this machine; set FLUTE_BROWSER=chromium to use Playwright's own Chromium
(after `playwright install chromium`). Without Playwright they are skipped.
"""
import json
import os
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
def submit(page, title, hex_text):
    r = page.request.post("/api/tracks", data=json.dumps({"title": title, "hex": hex_text}),
                          headers=dict(H, **{"Content-Type": "application/json"}))
    assert r.ok, r.text()
    return r.json()


def test_author_edits_a_tune(open_as):
    page = open_as("alice")
    t = submit(page, "Before", "E0 0D 08 46 A4 A6 A8 00")
    page.goto("/?t=" + t["compact"])
    edit = page.locator("#editBtn")
    edit.wait_for()
    assert edit.text_content() == "Edit"
    edit.click()
    assert page.locator("#editBox").is_visible() and page.locator("#editSave").is_disabled()
    assert page.locator("#editH").text_content() == "Editing your tune"
    page.fill("#editTitle", "After")
    page.click("#editSave")
    page.locator("#editBox").wait_for(state="hidden")
    got = page.request.get("/api/tracks/lookup?hex=" + t["compact"]).json()["track"]
    assert got["id"] == t["id"] and got["title"] == "After"
    assert not page.js_errors


def test_admin_sees_edit_as_admin_on_someone_elses_tune(open_as):
    page = open_as("admin")
    page.goto("/?t=" + "E0 0D 10 46 A0 A2 A4 00".replace(" ", ""))   # Alice's "Low hum"
    edit = page.locator("#editBtn")
    edit.wait_for()
    assert edit.text_content() == "Edit as admin"
    edit.click()
    assert page.locator("#editH").text_content() == "Editing Alice’s tune"


def test_other_members_cannot_edit(open_as):
    page = open_as("bob")
    page.goto("/?t=" + "E0 0D 10 46 A0 A2 A4 00".replace(" ", ""))
    page.locator("#libBox").wait_for()
    assert page.locator("#editBtn").is_hidden()


# ---- cleanup: title, byte count by the transport, the admin speed slider ----
def test_editor_title_and_byte_count_by_the_transport(open_as):
    page = open_as()
    page.goto("/")
    assert page.title() == "LttP Flute Library"
    assert page.locator("#totalBytes").text_content() == "21 of 45 bytes"
    load(page, "E0 0D 08 46 " + " ".join(["AB", "B0"] * 21) + " 00")   # 47 bytes
    assert page.locator("#totalBytes.over").text_content() == "47 of 45 bytes · 2 over"


def test_only_admins_get_the_speed_slider(open_as):
    alice = open_as("alice")
    alice.goto("/")
    assert alice.locator("#speedBtn").count() == 0
    page = open_as("admin")
    page.goto("/")
    assert page.locator("#speedBox").is_hidden()
    page.click("#speedBtn")
    assert page.locator("#speedBox").is_visible()
    assert page.evaluate("FluteCore.msTick()") == 8.5     # the default
    assert page.locator("#total").text_content().startswith("12 notes · about 2.3 s")   # 272 ticks
    before = page.locator("#total").text_content()
    page.locator("#speed").fill("6")
    assert page.locator("#speedOut").text_content() == "6 ms per tick"
    assert page.locator("#total").text_content() != before
    page.reload()                                          # kept in this browser
    assert page.evaluate("FluteCore.msTick()") == 6
    page.click("#speedBtn")
    page.click("#speedReset")
    assert page.evaluate("FluteCore.msTick()") == 8.5
    assert page.locator("#speedReset").text_content() == "Reset to 8.5"


# ---- note values: Length buttons and the staff ----------------------------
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
    row = page.locator("tbody tr").first
    box = row.bounding_box()
    assert box["width"] <= 390
    for part in (".c-tune", ".c-rating", ".c-acts", ".c-date"):
        b = row.locator(part).bounding_box()
        assert b["x"] >= box["x"] and b["x"] + b["width"] <= box["x"] + box["width"] + 1, part
    assert row.locator(".c-author").evaluate("e => getComputedStyle(e, '::before').content") == '"by "'
    title, author = row.locator(".c-tune a").bounding_box(), row.locator(".c-author").bounding_box()
    assert 0 <= author["x"] - (title["x"] + title["width"]) <= 16          # "by Bob" right after the title
    assert abs((author["y"] + author["height"] / 2) - (title["y"] + title["height"] / 2)) <= 4   # on its line
    acts = row.locator(".acts .btn")
    assert len({round(acts.nth(i).bounding_box()["y"]) for i in range(acts.count())}) == 1   # buttons on one line
    assert page.locator("thead").bounding_box()["height"] <= 1


def test_library_menu_edit_opens_the_editor_editing(open_as):
    page = open_as("alice")
    page.goto("/library")
    mine, bobs = page.locator("tr", has_text="Low hum"), page.locator("tr", has_text="Quarter star")
    assert bobs.locator("details.more").count() == 0               # nothing in it for Alice
    mine.locator("details.more summary").click()
    items = mine.locator(".menu a, .menu button")
    assert [items.nth(i).text_content().strip() for i in range(items.count())] == ["Edit tune", "Delete tune"]
    items.first.click()
    page.locator("#editBox").wait_for(state="visible")
    assert page.input_value("#editTitle") == "Low hum"
    assert "edit=1" not in page.url and "t=" in page.url           # a reload does not start editing again


def test_edit_flag_is_ignored_for_someone_elses_tune(open_as):
    page = open_as("alice")
    page.goto("/?t=E00D1046A4A200&edit=1")                          # Bob's Quarter star
    page.locator("#libBox").wait_for(state="visible")
    assert page.locator("#editBox").is_hidden() and "edit=1" not in page.url
