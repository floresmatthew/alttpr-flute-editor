"""1-5 star ratings on approved tunes."""
from .auth import can
from .errors import ServiceError, forbidden, not_found, sign_in_needed
from .tracks import track_dict


class RatingService:
    def __init__(self, db):
        self._db = db

    def _target(self, uow, actor, track_id):
        if actor is None:
            raise sign_in_needed("Sign in with Discord to rate.")
        if not can(actor, "track.rate"):
            raise forbidden("Your account cannot rate tracks.")
        t = uow.tracks.get_for_update(track_id)
        if not t or t.status != "approved":
            raise not_found()
        if t.user_id == actor.id:
            raise forbidden("You cannot rate your own track.")
        return t

    def rate(self, actor, track_id, score):
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            raise ServiceError("Score must be a whole number from 1 to 5.")
        with self._db.unit() as uow:
            t = self._target(uow, actor, track_id)
            r = uow.ratings.get(actor.id, t.id)
            if r:
                t.rating_sum += score - r.score
                uow.ratings.update(r, score)
            else:
                uow.ratings.add(actor.id, t.id, score)
                t.rating_sum += score
                t.rating_count += 1
            uow.commit()
            return track_dict(t, score, actor)

    def clear(self, actor, track_id):
        with self._db.unit() as uow:
            t = self._target(uow, actor, track_id)
            r = uow.ratings.get(actor.id, t.id)
            if r:
                t.rating_sum -= r.score
                t.rating_count -= 1
                uow.ratings.delete(r)
                uow.commit()
            return track_dict(t, None, actor)
