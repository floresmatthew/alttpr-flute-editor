"""Tunes: browsing, submitting, looking up, reviewing, deleting and IPS export."""
import re
from datetime import datetime, timedelta, timezone

from data import DuplicateError

from . import tune
from .auth import can
from .errors import ServiceError, forbidden, not_found, sign_in_needed

MAX_PENDING_PER_USER = 5
MAX_SUBMISSIONS_PER_DAY = 20
PAGE_MAX = 50
# "Top" sorting pulls every track toward a 3-star average as if it had 5 extra votes,
# so one 5-star vote does not outrank twenty 4.6-star votes.
PRIOR_MEAN, PRIOR_WEIGHT = 3, 5
SORTS = ("new", "top", "most", "old")
SCOPES = ("approved", "mine", "pending", "reviewed")


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def rate_state(actor, t):
    """May this person rate this tune? "yes", or why not: "unapproved", "signin", "own", "blocked"."""
    if t.status != "approved":
        return "unapproved"
    if actor is None:
        return "signin"
    if t.user_id == actor.id:
        return "own"
    return "yes" if actor.can("track.rate") else "blocked"


def can_edit(actor, t):
    """Authors may edit their own tunes; admins may edit any."""
    if actor is None:
        return False
    return actor.can("track.edit_any") or (t.user_id == actor.id and actor.can("track.edit_own"))


def track_dict(t, my_score=None, actor=None):
    """The plain form of a tune that leaves the service layer. "rate" says whether the actor may
    rate it (see rate_state); "edit" whether they may change its title and notes."""
    avg = round(t.rating_sum / t.rating_count, 2) if t.rating_count else None
    return {
        "id": t.id,
        "title": t.title,
        "author": t.author.display_name,
        "author_id": t.user_id,
        "author_username": t.author.username,   # None until they sign in again; then no profile link
        "hex": t.hex,
        "compact": t.hex.replace(" ", ""),
        "bytes": len(t.hex.split()),
        "status": t.status,
        "rating": avg,
        "ratings": t.rating_count,
        "my_rating": my_score,
        "rate": rate_state(actor, t),
        "edit": can_edit(actor, t),
        "created": t.created_at.strftime("%Y-%m-%d"),
        "reviewed": t.reviewed_at.strftime("%Y-%m-%d") if t.reviewed_at else None,
    }


def _clamp(v, lo, hi, default):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


class TrackService:
    def __init__(self, db):
        self._db = db

    def list(self, actor, scope="approved", sort="new", q="", limit=25, offset=0, user_id=None):
        """Returns {"tracks": [...], "total": n}. Scope "user" is one person's approved tunes."""
        q = (q or "").strip()[:60]
        limit = _clamp(limit, 1, PAGE_MAX, 25)
        offset = _clamp(offset, 0, 10**6, 0)
        sort = sort if sort in SORTS else "new"
        opts = {"q": q, "limit": limit, "offset": offset, "order": sort, "prior": (PRIOR_MEAN, PRIOR_WEIGHT)}
        if scope == "approved":
            opts["status"] = "approved"
        elif scope == "user":
            opts.update(status="approved", user_id=user_id)
        elif scope == "mine":
            if actor is None:
                raise sign_in_needed()
            opts["user_id"] = actor.id
        elif scope in ("pending", "reviewed"):
            if not can(actor, "track.review"):
                raise forbidden("Moderators only.")
            if scope == "pending":
                opts["status"] = "pending"
            else:
                opts.update(reviewed=True, order="reviewed")
        else:
            raise ServiceError("Unknown scope.")
        with self._db.unit() as uow:
            rows, total = uow.tracks.search(**opts)
            mine = uow.ratings.scores(actor.id, [r.id for r in rows]) if actor and rows else {}
            return {"tracks": [track_dict(r, mine.get(r.id), actor) for r in rows], "total": total}

    def highlights(self, actor, count=5):
        """The newest and the top-rated approved tunes, for the home page."""
        return {"new": self.list(actor, "approved", "new", limit=count)["tracks"],
                "top": self.list(actor, "approved", "top", limit=count)["tracks"]}

    def pending_count(self, actor):
        """How many tunes wait for review, or None for people who cannot review."""
        if not can(actor, "track.review"):
            return None
        with self._db.unit() as uow:
            return uow.tracks.count(status="pending")

    def lookup(self, actor, hex_text):
        """Is this exact tune already submitted? An unapproved one is described only to its
        author and to reviewers; everyone else learns only that it exists."""
        none = {"track": None, "submitted": False, "status": None}
        try:
            hex_text, _ = tune.check_hex(hex_text)
        except tune.TuneError:
            return none
        with self._db.unit() as uow:
            t = uow.tracks.by_hex(hex_text)
            if not t:
                return none
            if t.status == "approved":
                r = uow.ratings.get(actor.id, t.id) if actor else None
                return {"track": track_dict(t, r.score if r else None, actor), "submitted": True, "status": "approved"}
            if actor and (t.user_id == actor.id or actor.can("track.review")):
                return {"track": track_dict(t, None, actor), "submitted": True, "status": t.status}
            return {"track": None, "submitted": True, "status": None}

    def submit(self, actor, title, hex_text):
        try:
            title = tune.normalize_title(title)
            hex_text, _ = tune.check_hex(hex_text)
        except tune.TuneError as e:
            raise ServiceError(str(e))
        if actor is None:
            raise sign_in_needed("Sign in with Discord to submit.")
        if not actor.can("track.submit"):
            raise forbidden("Your account cannot submit tracks.")
        with self._db.unit() as uow:
            if uow.tracks.count(status="pending", user_id=actor.id) >= MAX_PENDING_PER_USER:
                raise ServiceError("You already have %d tracks waiting for review." % MAX_PENDING_PER_USER, "rate_limited")
            if uow.tracks.count(user_id=actor.id, since=_now() - timedelta(days=1)) >= MAX_SUBMISSIONS_PER_DAY:
                raise ServiceError("Daily submission limit reached. Try again tomorrow.", "rate_limited")
            if uow.tracks.by_hex(hex_text):
                raise ServiceError("That exact tune has already been submitted.", "conflict")
            t = uow.tracks.add(actor.id, title, hex_text, len(hex_text.split()))
            try:
                uow.commit()
            except DuplicateError:
                raise ServiceError("That exact tune has already been submitted.", "conflict")
            t = uow.tracks.get(t.id)
            return track_dict(t, None, actor)

    def update(self, actor, track_id, title, hex_text):
        """Change a tune's title and notes. It keeps its id, status and ratings, except that a
        rejected tune goes back to the review queue."""
        try:
            title = tune.normalize_title(title)
            hex_text, _ = tune.check_hex(hex_text)
        except tune.TuneError as e:
            raise ServiceError(str(e))
        if actor is None:
            raise sign_in_needed("Sign in with Discord to edit.")
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            if not can_edit(actor, t):
                raise forbidden("You cannot edit this tune.")
            other = uow.tracks.by_hex(hex_text)
            if other and other.id != t.id:
                raise ServiceError("That exact tune is already in the library or waiting for review.", "conflict")
            if t.status == "rejected":
                if uow.tracks.count(status="pending", user_id=t.user_id) >= MAX_PENDING_PER_USER:
                    raise ServiceError("There are already %d tunes by this author waiting for review." % MAX_PENDING_PER_USER, "rate_limited")
                uow.tracks.reopen(t)
            uow.tracks.set_tune(t, title, hex_text, len(hex_text.split()))
            try:
                uow.commit()
            except DuplicateError:
                raise ServiceError("That exact tune is already in the library or waiting for review.", "conflict")
            t = uow.tracks.get(t.id)
            r = uow.ratings.get(actor.id, t.id)
            return track_dict(t, r.score if r else None, actor)

    def review(self, actor, track_id, decision):
        """decision is "approve" or "reject"."""
        status = {"approve": "approved", "reject": "rejected"}.get(decision)
        if status is None:
            raise ServiceError("Unknown decision.")
        if not can(actor, "track.review"):
            raise forbidden("Moderators only.")
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            uow.tracks.set_review(t, status, actor.id)
            uow.commit()
            return track_dict(t, None, actor)

    def delete(self, actor, track_id):
        if actor is None:
            raise sign_in_needed()
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            own = t.user_id == actor.id
            if not (actor.can("track.delete_any") or (own and actor.can("track.delete_own"))):
                raise forbidden("You cannot delete this track.")
            title = t.title
            uow.tracks.delete(t)
            uow.commit()
            return title

    @staticmethod
    def rom_patch(hex_text):
        """What Record writes into a ROM for any valid tune, and what it checks first. Offsets
        are for a ROM without a copier header; the browser adds 0x200 when there is one."""
        try:
            hex_text, _ = tune.check_hex(hex_text)
        except tune.TuneError as e:
            raise ServiceError(str(e))
        data = tune.parse_hex(hex_text)
        return {
            "checks": [{"at": off, "want": [tune.format_hex(w) for w in allowed], "what": what}
                       for off, allowed, what in tune.ROM_CHECKS],
            "writes": [{"at": off, "bytes": tune.format_hex(b)} for off, b in tune.rom_writes(data)],
            "reverb": tune.has_reverb(data),
        }

    def ips(self, track_id, header=False):
        """(file name, IPS bytes) for an approved tune."""
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t or t.status != "approved":
                raise not_found()
            data = bytes.fromhex(t.hex.replace(" ", ""))
            return _file_name(t.title) + (".headered" if header else "") + ".ips", tune.build_ips(data, header)


def _now():
    return datetime.now(timezone.utc)


def _file_name(title):
    s = re.sub(r"[^\w .-]", "", title, flags=re.UNICODE).strip()
    return (re.sub(r"\s+", "-", s) or "flute-tune")[:60]
