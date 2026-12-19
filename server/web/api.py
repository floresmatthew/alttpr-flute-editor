"""JSON API. The editor page's script uses it (tune lookup); the rest is for scripts and tools.
Every route is a thin call into a service."""
from flask import Blueprint, jsonify, request

from .security import actor, services

bp = Blueprint("api", __name__, url_prefix="/api")


def body():
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else None


def bad_json():
    return jsonify(error="Send JSON."), 400


@bp.get("/me")
def me():
    a = actor()
    if not a:
        return jsonify(user=None, permissions=[], roles=[])
    return jsonify(user={"id": a.id, "name": a.name}, permissions=sorted(a.permissions), roles=list(a.roles),
                   pending_reviews=services().tracks.pending_count(a))


@bp.get("/tracks")
def list_tracks():
    a = request.args
    return jsonify(services().tracks.list(actor(), a.get("scope", "approved"), a.get("sort", "new"),
                                          a.get("q", ""), a.get("limit", 25), a.get("offset", 0)))


@bp.get("/tracks/lookup")
def lookup():
    return jsonify(services().tracks.lookup(actor(), request.args.get("hex")))


@bp.post("/tracks")
def submit():
    b = body()
    if b is None:
        return bad_json()
    return jsonify(services().tracks.submit(actor(), b.get("title"), b.get("hex"))), 201


@bp.patch("/tracks/<int:track_id>")
def update(track_id):
    b = body()
    if b is None:
        return bad_json()
    return jsonify(services().tracks.update(actor(), track_id, b.get("title"), b.get("hex")))


@bp.get("/rom-patch")
def rom_patch():
    """For Record: the bytes to write into a ROM for this tune (any valid tune, in the library
    or not). The ROM itself never leaves the browser."""
    return jsonify(services().tracks.rom_patch(request.args.get("hex")))


@bp.post("/tracks/<int:track_id>/approve")
def approve(track_id):
    return jsonify(services().tracks.review(actor(), track_id, "approve"))


@bp.post("/tracks/<int:track_id>/reject")
def reject(track_id):
    return jsonify(services().tracks.review(actor(), track_id, "reject"))


@bp.delete("/tracks/<int:track_id>")
def delete_track(track_id):
    services().tracks.delete(actor(), track_id)
    return jsonify(ok=True)


@bp.put("/tracks/<int:track_id>/rating")
def rate(track_id):
    b = body()
    return jsonify(services().ratings.rate(actor(), track_id, b.get("score") if b else None))


@bp.delete("/tracks/<int:track_id>/rating")
def unrate(track_id):
    return jsonify(services().ratings.clear(actor(), track_id))


@bp.get("/users")
def list_users():
    return jsonify(services().users.search(actor(), request.args.get("q", "")))


@bp.post("/users/<int:user_id>/roles")
def change_role(user_id):
    b = body()
    if b is None:
        return bad_json()
    r = services().users.change_role(actor(), user_id, b.get("role"), b.get("action"), b.get("reason"))
    return jsonify(changed=r["changed"], roles=r["roles"])


@bp.get("/audit")
def audit():
    return jsonify(services().users.audit(actor(), request.args.get("limit", 20), request.args.get("offset", 0)))
