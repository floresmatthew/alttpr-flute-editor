"""Pages, rendered from Jinja templates. Forms post back here; each handler calls a service
and redirects, so the pages work without JavaScript (except the staff editor itself)."""
import hashlib
import math
import os

from flask import Blueprint, Response, flash, redirect, render_template, request, send_from_directory, url_for

from services import ServiceError

from .security import STATUS, actor, services

bp = Blueprint("pages", __name__)
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
PAGE_SIZE = 25


def safe_next(value, default):
    """Only redirect back to a path on this site."""
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return default


def page_number():
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        return 1


def pager(total, page):
    pages = max(1, math.ceil(total / PAGE_SIZE))
    return {"page": min(page, pages), "pages": pages, "total": total}


def page_url(page, **extra):
    """The current page's URL with `page` (and any extra arguments) replaced."""
    args = request.args.to_dict()
    args.update({k: v for k, v in extra.items() if v is not None})
    args["page"] = page
    args.update(request.view_args or {})
    return url_for(request.endpoint, **{k: v for k, v in args.items() if v not in ("", None)})


bp.add_app_template_global(page_url, "page_url")


def attempt(fn, ok_message):
    """Run a service call for a form; flash its result either way."""
    try:
        result = fn()
        if ok_message:
            flash(ok_message(result) if callable(ok_message) else ok_message, "ok")
        return result
    except ServiceError as e:
        flash(e.message, "err")
        return None


_hashes = {}   # file name -> (mtime, short content hash)


def asset(name):
    """The URL for a static file, with a hash of its contents, so a deploy that changes the file
    changes its URL and browsers fetch the new one."""
    path = os.path.join(STATIC_DIR, name)
    mtime = os.path.getmtime(path)
    seen = _hashes.get(name)
    if not seen or seen[0] != mtime:
        with open(path, "rb") as f:
            seen = _hashes[name] = (mtime, hashlib.sha256(f.read()).hexdigest()[:10])
    return "/static/%s?v=%s" % (name, seen[1])


bp.add_app_template_global(asset, "asset")


@bp.get("/static/<path:name>")
def static_files(name):
    """A hashed URL never changes its contents, so browsers may keep it for a year. Without the
    hash, they must check back each time."""
    resp = send_from_directory(STATIC_DIR, name)
    if request.args.get("v"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.get("/healthz")
def healthz():
    services().health.check()
    return {"ok": True}


# ---- editor ----------------------------------------------------------
@bp.get("/index.html")
def index_alias():
    return redirect(url_for("pages.editor", **request.args), 301)


@bp.get("/")
def editor():
    a = actor()
    return render_template("editor.html", page="editor", lists=services().tracks.highlights(a))


@bp.post("/submit")
def submit():
    """The editor's Submit without script: a travel tune and/or weathervane tune (see TrackService.submit)."""
    f = request.form
    title, hx, act = f.get("title", ""), f.get("hex", ""), f.get("activation", "")
    travel_id = f.get("travel_id", type=int)
    res = attempt(lambda: services().tracks.submit(actor(), title, hx or None, act or None, travel_id), submitted)
    if res:
        hx = res["travel"]["hex"]
    args = {k: "".join(v.split()) for k, v in (("t", hx), ("a", act)) if v and v.strip()}
    return redirect(url_for("pages.editor", **args))


def submitted(s):
    return 'Submitted "%s". A moderator will review it.' % s["title"]


@bp.get("/tracks/<int:track_id>.ips")
def ips(track_id):
    name, data = services().tracks.ips(track_id, header=request.args.get("header") == "1")
    return Response(data, mimetype="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % name})


# ---- library ---------------------------------------------------------
@bp.get("/library")
def library():
    a = actor()
    q = request.args.get("q", "").strip()[:60]
    sort = request.args.get("sort", "new")
    sort = sort if sort in ("new", "top", "most") else "new"
    scope = "mine" if request.args.get("scope") == "mine" and a else "approved"
    page = page_number()
    res = services().tracks.list(a, scope, sort, q, PAGE_SIZE, (page - 1) * PAGE_SIZE)
    return render_template("library.html", page="library", sets=res["sets"], pager=pager(res["total"], page),
                           q=q, sort=sort, scope=scope, here=request.full_path.rstrip("?"))


@bp.get("/user/<username>")
def user_page(username):
    """One person's approved tunes. Same list as the library, without the author column."""
    a = actor()
    person = services().users.profile(username)
    if person["username"] != username:   # one address per person: /user/Alice -> /user/alice
        return redirect(url_for("pages.user_page", username=person["username"], **request.args.to_dict()), 301)
    q = request.args.get("q", "").strip()[:60]
    sort = request.args.get("sort", "new")
    sort = sort if sort in ("new", "top", "most") else "new"
    page = page_number()
    res = services().tracks.list(a, "user", sort, q, PAGE_SIZE, (page - 1) * PAGE_SIZE, user_id=person["id"])
    return render_template("library.html", page="library", sets=res["sets"], pager=pager(res["total"], page),
                           q=q, sort=sort, scope="user", person=person, here=request.full_path.rstrip("?"))


@bp.post("/tracks/<int:track_id>/rate")
def rate(track_id):
    back = safe_next(request.form.get("next"), url_for("pages.library"))
    score = request.form.get("score", "")
    if score == "clear":
        attempt(lambda: services().ratings.clear(actor(), track_id),
                lambda t: 'Removed your rating for "%s".' % t["title"])
    else:
        try:
            n = int(score)
        except ValueError:
            n = None
        attempt(lambda: services().ratings.rate(actor(), track_id, n),
                lambda t: 'Rated "%s" %d %s.' % (t["title"], n, "star" if n == 1 else "stars"))
    return redirect(back)


@bp.post("/tracks/<int:track_id>/delete")
def delete(track_id):
    back = safe_next(request.form.get("next"), url_for("pages.library"))
    attempt(lambda: services().tracks.delete(actor(), track_id), lambda title: 'Deleted "%s".' % title)
    return redirect(back)


# ---- review ----------------------------------------------------------
def denied(template, what, **ctx):
    a = actor()
    code = STATUS["unauthenticated"] if a is None else STATUS["forbidden"]
    return render_template(template, denied=what, signed_in=a is not None, **ctx), code


@bp.get("/review")
def review():
    a = actor()
    tab = "done" if request.args.get("tab") == "done" else "pending"
    if not (a and a.can("track.review")):
        return denied("review.html", "The review queue is for moderators and admins.", page="review", tab=tab)
    page = page_number()
    res = services().tracks.list(a, "pending" if tab == "pending" else "reviewed", "old",
                                 "", PAGE_SIZE, (page - 1) * PAGE_SIZE)
    return render_template("review.html", page="review", tab=tab, sets=res["sets"],
                           pager=pager(res["total"], page), here=request.full_path.rstrip("?"))


@bp.post("/review/set")
def decide_set():
    """The review card's checklist: approve the ticked parts, or reject them."""
    f = request.form
    back = safe_next(f.get("next"), url_for("pages.review"))
    decision = f.get("decision", "")
    parts = f.getlist("part")
    attempt(lambda: services().tracks.review_set(actor(), f.get("travel_id", type=int), f.get("activation_id", type=int),
                                                 decision, parts),
            lambda s: '%s "%s".' % ("Approved" if decision == "approve" else "Rejected", s["title"]))
    return redirect(back)


@bp.post("/review/<int:track_id>/<decision>")
def decide(track_id, decision):
    back = safe_next(request.form.get("next"), url_for("pages.review"))
    attempt(lambda: services().tracks.review(actor(), track_id, decision),
            lambda t: '%s "%s".' % ("Approved" if t["status"] == "approved" else "Rejected", t["title"]))
    return redirect(back)


# ---- users -----------------------------------------------------------
@bp.get("/admin/users")
def users():
    a = actor()
    if not (a and a.can("user.manage_roles")):
        return denied("users.html", "User management is for admins.", page="users")
    q = request.args.get("q", "").strip()[:80]
    page = page_number()
    found = services().users.search(a, q)
    log = services().users.audit(a, 20, (page - 1) * 20)
    log_pages = max(1, math.ceil(log["total"] / 20))
    return render_template("users.html", page="users", q=q, users=found["users"],
                           roles=services().users.role_order(found["all_roles"]),
                           log=log["entries"], log_pager={"page": min(page, log_pages), "pages": log_pages},
                           here=request.full_path.rstrip("?"))


@bp.post("/admin/users/roles")
def change_role():
    """One form covers the whole table, so the Reason box goes with whichever role button is
    pressed. The button's value is "<user id>:<role>:<grant|revoke>"."""
    back = safe_next(request.form.get("next"), url_for("pages.users"))
    try:
        uid, role, action = request.form.get("change", "").split(":")
        uid = int(uid)
    except ValueError:
        flash("Unknown role change.", "err")
        return redirect(back)

    def ok(r):
        if not r["changed"]:
            return "Nothing changed for %s." % r["user"]
        return ("Gave the %s role to %s." if action == "grant" else "Removed the %s role from %s.") % (role, r["user"])
    attempt(lambda: services().users.change_role(actor(), uid, role, action, request.form.get("reason")), ok)
    return redirect(back)


# ---- help ------------------------------------------------------------
@bp.get("/about")
def about():
    return render_template("about.html", page="about")


@bp.get("/release-notes")
def release_notes():
    return render_template("release_notes.html", page="releases")


@bp.get("/roadmap")
def roadmap():
    return render_template("roadmap.html", page="roadmap")


@bp.get("/hex-format.html")
def hex_format():
    return render_template("hex_format.html", page="docs")
