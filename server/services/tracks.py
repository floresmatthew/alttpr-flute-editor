"""Tunes: browsing, submitting, looking up, reviewing, deleting and IPS export.

There are two kinds of tune (services/tune.py): the travel tune, and the weathervane tune (the
flute activation song; kind "activation" in the code) that goes with one. Each is its own record
with its own ratings; a weathervane tune links to its travel tune. The library lists *sets*: an
approved travel tune and its approved weathervane tune, if it has one.

Rules for the two kinds, all checked here (the database only holds the shape):
- Both parts of a set are by the same person. Someone sends a travel tune, or both at once, and
  can add a weathervane tune to their own travel tune later. A travel tune has at most one.
  Nobody adds one to someone else's tune: when the notes match someone else's travel tune, it is
  a separate tune of their own.
- The same notes may be stored more than once, but two approved sets may not be the same: the
  same travel tune alone, or the same travel tune with the same weathervane tune. Only approved
  tunes count, so a pending one never blocks anyone. The checks run when a tune is submitted,
  edited and approved.
- A travel tune and a weathervane tune sent together count as one submission.
"""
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
SCOPES = ("approved", "mine", "user", "pending", "reviewed")
TRAVEL, ACTIVATION = tune.TRAVEL, tune.ACTIVATION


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
        "kind": t.kind,
        "title": t.title,
        "author": t.author.display_name,
        "author_id": t.user_id,
        "author_username": t.author.username,   # None until they sign in again; then no profile link
        "travel_id": t.travel_id,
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


def _check(hex_text, kind):
    try:
        return tune.check_hex(hex_text, kind)[0]
    except tune.TuneError as e:
        raise ServiceError(str(e))


def _who(t):
    return "%s by %s" % (t.title, t.author.display_name)


class TrackService:
    def __init__(self, db):
        self._db = db

    # ---- reading -----------------------------------------------------
    def _set(self, uow, actor, travel, activation, extra=None):
        """One set as plain data: {"title", "travel", "activation"} (+ extra)."""
        ids = [t.id for t in (travel, activation) if t is not None]
        mine = uow.ratings.scores(actor.id, ids) if actor and ids else {}
        out = {"title": travel.title, "travel": track_dict(travel, mine.get(travel.id), actor),
               "activation": track_dict(activation, mine.get(activation.id), actor) if activation else None}
        if extra:
            out.update(extra)
        return out

    def list(self, actor, scope="approved", sort="new", q="", limit=25, offset=0, user_id=None):
        """Returns {"sets": [...], "total": n}.
        - approved: the library (approved travel tunes, each with its approved activation song)
        - user: the same, for sets that `user_id` wrote either part of
        - mine: everything the actor wrote, in any state
        - pending, reviewed: the review queue (moderators), one entry per submission, with checks"""
        q = (q or "").strip()[:60]
        limit = _clamp(limit, 1, PAGE_MAX, 25)
        offset = _clamp(offset, 0, 10**6, 0)
        sort = sort if sort in SORTS else "new"
        if scope not in SCOPES:
            raise ServiceError("Unknown scope.")
        if scope == "mine" and actor is None:
            raise sign_in_needed()
        if scope in ("pending", "reviewed") and not can(actor, "track.review"):
            raise forbidden("Moderators only.")
        with self._db.unit() as uow:
            if scope in ("approved", "user"):
                rows, total = uow.tracks.sets(user_id=user_id if scope == "user" else None, q=q, order=sort,
                                              limit=limit, offset=offset, prior=(PRIOR_MEAN, PRIOR_WEIGHT))
                return {"sets": [self._set(uow, actor, t, a) for t, a in rows], "total": total}
            if scope == "mine":
                pairs = self._mine(uow, actor.id)
                pairs = [p for p in pairs if not q or self._matches(p, q)]
            else:
                pairs = self._queue(uow, scope)
            page = pairs[offset:offset + limit]
            review = scope in ("pending", "reviewed")
            return {"sets": [self._set(uow, actor, t, a, self._review_checks(uow, t, a) if review else None)
                             for t, a in page], "total": len(pairs)}

    @staticmethod
    def _matches(pair, q):
        q = q.lower()
        return any(q in s.lower() for t in pair if t is not None for s in (t.title, t.author.display_name))

    @staticmethod
    def _newest(pair):
        return max(t.created_at for t in pair if t is not None)

    def _mine(self, uow, user_id):
        """The person's sets, newest first: each of their travel tunes with its weathervane tune,
        in any state."""
        pairs = []
        for t in uow.tracks.by_user(user_id):
            if t.kind == TRAVEL:
                acts = uow.tracks.activations(t.id)
                pairs.append((t, acts[0] if acts else None))
        return sorted(pairs, key=self._newest, reverse=True)

    def _queue(self, uow, scope):
        """Review entries. Pending: each pending activation song with its travel tune, and each
        pending travel tune that no pending activation song is sent with; oldest first.
        Reviewed: the same for tunes already decided, newest decision first."""
        pairs, seen = [], set()
        if scope == "pending":
            for a in uow.tracks.all_with(status="pending"):
                if a.kind == ACTIVATION:
                    pairs.append((a.travel, a))
                    seen.add(a.travel_id)
            for t in uow.tracks.all_with(status="pending"):
                if t.kind == TRAVEL and t.id not in seen:
                    pairs.append((t, None))
            return sorted(pairs, key=lambda p: min(x.created_at for x in p if x is not None))
        for a in uow.tracks.all_with(reviewed=True):
            if a.kind == ACTIVATION:
                pairs.append((a.travel, a))
                seen.add(a.travel_id)
        for t in uow.tracks.all_with(reviewed=True):
            if t.kind == TRAVEL and t.id not in seen:
                pairs.append((t, None))
        last = lambda p: max((x.reviewed_at for x in p if x is not None and x.reviewed_at), default=None)
        return sorted([p for p in pairs if last(p)], key=last, reverse=True)

    def highlights(self, actor, count=5):
        """The newest and the top-rated approved sets, for the editor's sidebar."""
        return {"new": self.list(actor, "approved", "new", limit=count)["sets"],
                "top": self.list(actor, "approved", "top", limit=count)["sets"]}

    def pending_count(self, actor):
        """How many submissions wait for review, or None for people who cannot review."""
        if not can(actor, "track.review"):
            return None
        with self._db.unit() as uow:
            return len(self._queue(uow, "pending"))

    # ---- duplicate and partner checks -----------------------------------
    def _twins(self, uow, travel_hex, activation_hex, skip=()):
        """Approved sets with these notes. Returns (same travel tune alone, same pair, travel
        tunes with these notes, activation songs with these notes), skipping the given ids."""
        alone = pair = None
        travels = [t for t in uow.tracks.with_hex(travel_hex, TRAVEL, "approved") if t.id not in skip]
        for t in travels:
            p = uow.tracks.partner(t.id)
            if p is not None and p.id in skip:
                p = None
            if p is None and activation_hex is None and alone is None:
                alone = t
            if p is not None and activation_hex is not None and p.hex == activation_hex and pair is None:
                pair = (t, p)
        acts = ([a for a in uow.tracks.with_hex(activation_hex, ACTIVATION, "approved") if a.id not in skip]
                if activation_hex is not None else [])
        return alone, pair, travels, acts

    def _review_checks(self, uow, travel, activation):
        """What a moderator should know before approving this entry: "warnings" and "blocks"
        (a block means it cannot be approved as it is), each a list of {"part", "text"} where
        part is "travel" or "activation"."""
        warnings, blocks = [], []
        act_hex = activation.hex if activation is not None else None
        alone, pair, travels, acts = self._twins(uow, travel.hex, act_hex,
                                                 skip={x.id for x in (travel, activation) if x is not None})
        if travel.status != "approved" and travels:
            warnings.append({"part": TRAVEL, "text": "The same travel tune is already approved: %s." % _who(travels[0])})
        if alone is not None and travel.status != "approved":
            blocks.append({"part": TRAVEL, "text": "This exact travel tune is already approved on its own (%s)." % _who(alone)})
        if pair is not None:
            blocks.append({"part": ACTIVATION, "text": "This exact pair is already approved (%s)." % _who(pair[0])})
        if activation is not None and activation.status != "approved" and acts:
            warnings.append({"part": ACTIVATION, "text":
                             "The same weathervane tune is already approved with %s." % _who(acts[0].travel)})
        return {"warnings": warnings, "blocks": blocks}

    # ---- the editor's lookup -------------------------------------------
    def lookup(self, actor, hex_text, activation_hex=None):
        """What the library knows about the tunes on the editor's staffs.
        - set: an approved set with exactly these parts (its travel tune and weathervane tune)
        - twin: when there is no such set, an approved travel tune with these notes (someone
          else's, or the actor's own), with its weathervane tune
        - pending: the actor's own submission of exactly these parts that is waiting for review
          (or was turned down), {"travel", "activation", "status"}; reviewers see anyone's.
        - mine: with a weathervane tune on the staff, the actor's own travel tune with these
          notes that has none yet (waiting for review or approved), so it can be added to it.
        Pending tunes never block a submission, so other people's are not described."""
        out = {"set": None, "twin": None, "pending": None, "mine": None}
        try:
            hex_text = tune.check_hex(hex_text, TRAVEL)[0]
            if activation_hex:
                activation_hex = tune.check_hex(activation_hex, ACTIVATION)[0]
            else:
                activation_hex = None
        except tune.TuneError:
            return out
        with self._db.unit() as uow:
            alone, pair, travels, _ = self._twins(uow, hex_text, activation_hex)
            if pair is not None:
                out["set"] = self._set(uow, actor, *pair)
            elif alone is not None:
                out["set"] = self._set(uow, actor, alone, None)
            if out["set"] is not None:
                return out
            if travels:
                out["twin"] = self._set(uow, actor, travels[0], uow.tracks.partner(travels[0].id))
            if actor is not None:
                out["pending"] = self._own_pending(uow, actor, hex_text, activation_hex)
                if out["pending"] is None and activation_hex:
                    own = [t for t in uow.tracks.with_hex(hex_text, TRAVEL)
                           if t.user_id == actor.id and t.status != "rejected" and not uow.tracks.activations(t.id)]
                    if own:
                        out["mine"] = self._set(uow, actor, own[0], None)
            return out

    def _own_pending(self, uow, actor, hex_text, activation_hex):
        reviewer = actor.can("track.review")
        for t in uow.tracks.with_hex(hex_text, TRAVEL):
            if not (reviewer or t.user_id == actor.id):
                continue
            acts = uow.tracks.activations(t.id)
            for a in ([a for a in acts if a.hex == activation_hex] if activation_hex else ([] if acts else [None])):
                parts = [x for x in (t, a) if x is not None]
                if all(x.status == "approved" for x in parts):
                    continue
                status = "rejected" if any(x.status == "rejected" for x in parts) else "pending"
                return dict(self._set(uow, actor, t, a), status=status)
        return None

    # ---- submitting ----------------------------------------------------
    def _limits(self, uow, actor):
        if uow.tracks.count_submissions(actor.id, status="pending") >= MAX_PENDING_PER_USER:
            raise ServiceError("You already have %d tunes waiting for review." % MAX_PENDING_PER_USER, "rate_limited")
        if uow.tracks.count_submissions(actor.id, since=_now() - timedelta(days=1)) >= MAX_SUBMISSIONS_PER_DAY:
            raise ServiceError("Daily submission limit reached. Try again tomorrow.", "rate_limited")

    def submit(self, actor, title, hex_text=None, activation_hex=None, travel_id=None):
        """Send tunes for review. Returns the new set, as list() does.
        - hex_text (and title): a travel tune; with activation_hex, its weathervane tune too.
        - travel_id and activation_hex: a weathervane tune for the actor's own travel tune that
          has none yet (waiting for review or approved)."""
        if actor is None:
            raise sign_in_needed("Sign in with Discord to submit.")
        if not actor.can("track.submit"):
            raise forbidden("Your account cannot submit tracks.")
        act = _check(activation_hex, ACTIVATION) if activation_hex else None
        with self._db.unit() as uow:
            self._limits(uow, actor)
            now = _now()
            if travel_id is not None:
                if act is None:
                    raise ServiceError("Write the weathervane tune first.")
                travel = uow.tracks.get(travel_id)
                if not travel or travel.kind != TRAVEL or travel.user_id != actor.id:
                    raise not_found("You can add a weathervane tune only to your own travel tune.")
                if travel.status == "rejected":
                    raise ServiceError("That travel tune was turned down. Change it with Edit first.")
                if uow.tracks.activations(travel.id):
                    raise ServiceError("That travel tune already has a weathervane tune. Change it with Edit.", "conflict")
                _, pair, _, _ = self._twins(uow, travel.hex, act, skip={travel.id})
                if pair is not None:
                    raise ServiceError("This travel tune and weathervane tune are already in the library together (%s)."
                                       % _who(pair[0]), "conflict")
            else:
                try:
                    title = tune.normalize_title(title)
                except tune.TuneError as e:
                    raise ServiceError(str(e))
                hex_text = _check(hex_text, TRAVEL)
                alone, pair, _, _ = self._twins(uow, hex_text, act)
                if pair is not None:
                    raise ServiceError("This travel tune and weathervane tune are already in the library together (%s)."
                                       % _who(pair[0]), "conflict")
                if alone is not None:
                    raise ServiceError("This exact travel tune is already in the library (%s). Change a note, or "
                                       "send a weathervane tune with it." % _who(alone), "conflict")
                travel = uow.tracks.add(actor.id, title, hex_text, len(hex_text.split()), TRAVEL, created_at=now)
                uow.flush()
            activation = None
            if act is not None:
                activation = uow.tracks.add(actor.id, travel.title, act, len(act.split()), ACTIVATION,
                                            travel_id=travel.id, created_at=now if travel_id is None else None)
            try:
                uow.commit()
            except DuplicateError:
                raise ServiceError("That could not be saved. Try again.", "conflict")
            return self._set(uow, actor, uow.tracks.get(travel.id),
                             uow.tracks.get(activation.id) if activation is not None else None)

    def update(self, actor, track_id, title, hex_text):
        """Change a tune's notes, and for a travel tune its title (its activation songs share it).
        It keeps its id, status and ratings, except that a rejected tune goes back to the review
        queue. An activation song's title is its travel tune's, so `title` is ignored for one."""
        if actor is None:
            raise sign_in_needed("Sign in with Discord to edit.")
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            if not can_edit(actor, t):
                raise forbidden("You cannot edit this tune.")
            hex_text = _check(hex_text, t.kind)
            if t.kind == TRAVEL:
                try:
                    title = tune.normalize_title(title)
                except tune.TuneError as e:
                    raise ServiceError(str(e))
                partner = uow.tracks.partner(t.id)
                alone, pair, _, _ = self._twins(uow, hex_text, partner.hex if partner else None,
                                                skip={t.id} | ({partner.id} if partner else set()))
            else:
                title = t.travel.title
                alone, pair, _, _ = self._twins(uow, t.travel.hex, hex_text, skip={t.id, t.travel_id})
                alone = None   # the travel tune is not changing
            if pair is not None:
                raise ServiceError("That set is already in the library (%s)." % _who(pair[0]), "conflict")
            if alone is not None:
                raise ServiceError("That travel tune is already in the library (%s)." % _who(alone), "conflict")
            if t.status == "rejected":
                if uow.tracks.count_submissions(t.user_id, status="pending") >= MAX_PENDING_PER_USER:
                    raise ServiceError("There are already %d tunes by this author waiting for review." % MAX_PENDING_PER_USER, "rate_limited")
                uow.tracks.reopen(t)
            uow.tracks.set_tune(t, title, hex_text, len(hex_text.split()))
            if t.kind == TRAVEL:
                for a in uow.tracks.activations(t.id):
                    uow.tracks.set_title(a, title)
            uow.commit()
            t = uow.tracks.get(t.id)
            r = uow.ratings.get(actor.id, t.id)
            return track_dict(t, r.score if r else None, actor)

    # ---- reviewing -----------------------------------------------------
    def review(self, actor, track_id, decision):
        """One tune: approve it or reject it (see review_set). Approving a weathervane tune needs
        its travel tune approved first."""
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            travel_id, activation_id = (t.travel_id, t.id) if t.kind == ACTIVATION else (t.id, None)
            parts = ("activation",) if t.kind == ACTIVATION else ("travel",)
        r = self.review_set(actor, travel_id, activation_id, decision, parts)
        return r["activation"] if t.kind == ACTIVATION else r["travel"]

    def review_set(self, actor, travel_id, activation_id, decision, parts=("travel", "activation")):
        """Decide on a review entry: a travel tune and, if it has one, its weathervane tune.
        `parts` says which to decide on (the checklist's ticks). Approving re-checks for
        duplicates against what is approved now. Rejecting a travel tune also rejects the
        weathervane tune waiting with it. Returns the set."""
        if decision not in ("approve", "reject"):
            raise ServiceError("Unknown decision.")
        if not can(actor, "track.review"):
            raise forbidden("Moderators only.")
        parts = set(parts)
        with self._db.unit() as uow:
            travel = uow.tracks.get(travel_id)
            activation = uow.tracks.get(activation_id) if activation_id is not None else None
            if not travel or travel.kind != TRAVEL or (activation_id is not None and
                                                       (not activation or activation.travel_id != travel.id)):
                raise not_found()
            do_t = "travel" in parts and travel.status != ("approved" if decision == "approve" else "rejected")
            do_a = activation is not None and "activation" in parts
            if not (do_t or do_a):
                raise ServiceError("Choose what to %s." % decision)
            if decision == "reject":
                if do_t:
                    uow.tracks.set_review(travel, "rejected", actor.id)
                    for a in uow.tracks.activations(travel.id, status="pending"):
                        uow.tracks.set_review(a, "rejected", actor.id)
                if do_a and activation.status != "rejected":
                    uow.tracks.set_review(activation, "rejected", actor.id)
                uow.commit()
                return self._set(uow, actor, travel, activation)
            # approve
            if do_a and not do_t and travel.status != "approved":
                raise ServiceError("Approve the travel tune first, or both together.")
            checks = self._review_checks(uow, travel, activation if do_a else None)
            blocks = [b for b in checks["blocks"] if (b["part"] == TRAVEL and do_t) or (b["part"] == ACTIVATION and do_a)]
            if blocks:
                raise ServiceError(blocks[0]["text"], "conflict")
            if do_t:
                uow.tracks.set_review(travel, "approved", actor.id)
            if do_a:
                uow.tracks.set_review(activation, "approved", actor.id)
            uow.commit()
            return self._set(uow, actor, travel, activation)

    # ---- deleting ------------------------------------------------------
    def delete(self, actor, track_id):
        """Delete a tune. A travel tune takes its weathervane tune with it. Returns the title."""
        if actor is None:
            raise sign_in_needed()
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t:
                raise not_found()
            own = t.user_id == actor.id
            any_ok = actor.can("track.delete_any")
            if not (any_ok or (own and actor.can("track.delete_own"))):
                raise forbidden("You cannot delete this track.")
            title = t.title
            uow.tracks.delete(t)
            uow.commit()
            return title

    # ---- the ROM -------------------------------------------------------
    @staticmethod
    def rom_patch(hex_text, activation_hex=None):
        """What Patch writes into a ROM for any valid travel tune, with its weathervane tune if
        one is given (the ROM's own is left alone otherwise), and what it checks first.
        Offsets are for a ROM without a copier header; the browser adds 0x200 when there is one."""
        data = tune.parse_hex(_check(hex_text, TRAVEL))
        act = tune.parse_hex(_check(activation_hex, ACTIVATION)) if activation_hex else None
        return {
            "checks": [{"at": off, "want": [tune.format_hex(w) for w in allowed], "what": what}
                       for off, allowed, what in tune.rom_checks(act)],
            "writes": [{"at": off, "bytes": tune.format_hex(b)} for off, b in tune.rom_writes(data, act)],
            "reverb": tune.has_reverb(data),
            "activation": act is not None,
        }

    def ips(self, track_id, header=False):
        """(file name, IPS bytes) for an approved set. Either part's id gives the whole set: a
        travel tune comes with its approved weathervane tune, if it has one."""
        with self._db.unit() as uow:
            t = uow.tracks.get(track_id)
            if not t or t.status != "approved":
                raise not_found()
            if t.kind == ACTIVATION:
                travel, act = t.travel, t
                if travel.status != "approved":
                    raise not_found()
            else:
                travel, act = t, uow.tracks.partner(t.id)
            data = tune.parse_hex(travel.hex)
            act_data = tune.parse_hex(act.hex) if act is not None else None
            name = _file_name(travel.title) + ("-with-weathervane" if act is not None else "")
            return name + (".headered" if header else "") + ".ips", tune.build_ips(data, header, act_data)


def _now():
    return datetime.now(timezone.utc)


def _file_name(title):
    s = re.sub(r"[^\w .-]", "", title, flags=re.UNICODE).strip()
    return (re.sub(r"\s+", "-", s) or "flute-tune")[:60]
