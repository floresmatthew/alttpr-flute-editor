"""Repositories: every query lives here. They return model objects to the service layer,
which turns them into plain data before anything reaches the web layer."""
from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import aliased

from .models import (ROLES, Permission, Rating, Role, RoleAudit, Track, User, UserRole, role_permissions,
                     utcnow)


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class UserRepo:
    def __init__(self, s):
        self.s = s

    def get(self, user_id):
        return self.s.get(User, user_id)

    def by_discord_id(self, discord_id):
        return self.s.scalar(select(User).where(User.discord_id == discord_id))

    def add(self, discord_id, name):
        u = User(discord_id=discord_id, display_name=name)
        self.s.add(u)
        return u

    def by_username(self, username):
        return self.s.scalar(select(User).where(User.username == username))

    def record_login(self, user, name, username=None):
        user.display_name = name
        user.last_login_at = utcnow()
        if username and user.username != username:
            # Discord usernames are unique, but can change hands: whoever had it before has renamed.
            for other in self.s.scalars(select(User).where(User.username == username, User.id != user.id)):
                other.username = None
            self.s.flush()
            user.username = username

    def search(self, q, limit):
        stmt = select(User).order_by(User.display_name).limit(limit)
        if q:
            conds = [User.display_name.ilike(_like(q), escape="\\")]
            if q.isdigit():
                conds.append(User.discord_id == int(q))
            stmt = stmt.where(or_(*conds))
        return self.s.scalars(stmt).all()

    def names(self, ids):
        ids = [i for i in ids if i]
        if not ids:
            return {}
        return dict(self.s.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all())


class RoleRepo:
    def __init__(self, s):
        self.s = s

    @staticmethod
    def all_names():
        return sorted(ROLES)

    def by_name(self, name):
        return self.s.scalar(select(Role).where(Role.name == name))

    def names_for_user(self, user_id):
        return sorted(r[0] for r in self.s.execute(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)))

    def permissions_for_user(self, user_id):
        rows = self.s.execute(
            select(Permission.name)
            .join(role_permissions, role_permissions.c.permission_id == Permission.id)
            .join(UserRole, UserRole.role_id == role_permissions.c.role_id)
            .where(UserRole.user_id == user_id))
        return {r[0] for r in rows}

    def assignment(self, user_id, role_id):
        return self.s.get(UserRole, (user_id, role_id))

    def assign(self, user_id, role_id, granted_by):
        self.s.add(UserRole(user_id=user_id, role_id=role_id, granted_by=granted_by))

    def unassign(self, assignment):
        self.s.delete(assignment)


class TrackRepo:
    def __init__(self, s):
        self.s = s

    def get(self, track_id):
        return self.s.get(Track, track_id)

    def get_for_update(self, track_id):
        """Locks the row so concurrent votes keep rating_sum and rating_count in step."""
        return self.s.scalar(select(Track).where(Track.id == track_id).with_for_update())

    def with_hex(self, hex_text, kind, status=None):
        """Every tune of this kind with these notes (the same notes may be stored more than once)."""
        stmt = select(Track).where(Track.hex == hex_text, Track.kind == kind)
        if status:
            stmt = stmt.where(Track.status == status)
        return self.s.scalars(stmt.order_by(Track.id)).all()

    def activations(self, travel_id, status=None):
        """The activation songs linked to a travel tune, oldest first."""
        stmt = select(Track).where(Track.travel_id == travel_id)
        if status:
            stmt = stmt.where(Track.status == status)
        return self.s.scalars(stmt.order_by(Track.id)).all()

    def partner(self, travel_id):
        """A travel tune's approved activation song, if it has one."""
        return self.s.scalar(select(Track).where(Track.travel_id == travel_id, Track.status == "approved")
                             .order_by(Track.id).limit(1))

    def by_user(self, user_id):
        return self.s.scalars(select(Track).where(Track.user_id == user_id).order_by(Track.id)).all()

    def all_with(self, status=None, reviewed=False):
        stmt = select(Track)
        if status:
            stmt = stmt.where(Track.status == status)
        if reviewed:
            stmt = stmt.where(Track.status != "pending", Track.reviewed_at.is_not(None))
        return self.s.scalars(stmt.order_by(Track.id)).all()

    def add(self, user_id, title, hex_text, byte_len, kind="travel", travel_id=None, created_at=None):
        t = Track(user_id=user_id, title=title, hex=hex_text, byte_len=byte_len, status="pending",
                  rating_sum=0, rating_count=0, kind=kind, travel_id=travel_id)
        if created_at is not None:
            t.created_at = created_at
        self.s.add(t)
        return t

    def set_title(self, track, title):
        track.title = title

    def delete(self, track):
        self.s.delete(track)

    def set_tune(self, track, title, hex_text, byte_len):
        track.title = title
        track.hex = hex_text
        track.byte_len = byte_len

    def reopen(self, track):
        """Back to the review queue, as if never reviewed."""
        track.status = "pending"
        track.reviewed_at = None
        track.reviewed_by = None

    def set_review(self, track, status, reviewer_id):
        track.status = status
        track.reviewed_at = utcnow()
        track.reviewed_by = reviewer_id

    def count(self, status=None, user_id=None, since=None):
        stmt = select(func.count()).select_from(Track)
        if status:
            stmt = stmt.where(Track.status == status)
        if user_id is not None:
            stmt = stmt.where(Track.user_id == user_id)
        if since is not None:
            stmt = stmt.where(Track.created_at > since)
        return self.s.scalar(stmt)

    def count_submissions(self, user_id, status=None, since=None):
        """Like count, but a travel tune and the activation song sent with it (same author, same
        moment) count once."""
        tr = aliased(Track)
        stmt = (select(func.count()).select_from(Track).outerjoin(tr, tr.id == Track.travel_id)
                .where(Track.user_id == user_id,
                       not_(and_(Track.kind == "activation", tr.user_id == user_id, tr.created_at == Track.created_at))))
        if status:
            stmt = stmt.where(Track.status == status)
        if since is not None:
            stmt = stmt.where(Track.created_at > since)
        return self.s.scalar(stmt)

    def counts_by_user(self, user_ids):
        if not user_ids:
            return {}
        return dict(self.s.execute(select(Track.user_id, func.count()).where(
            Track.user_id.in_(user_ids)).group_by(Track.user_id)).all())

    def search(self, *, status=None, reviewed=False, user_id=None, q="", order="new", limit=25, offset=0,
               prior=(3, 5)):
        """Returns (tracks, total). `order` is one of new, old, top, most, reviewed."""
        conds = []
        if status:
            conds.append(Track.status == status)
        if reviewed:
            conds.extend([Track.status != "pending", Track.reviewed_at.is_not(None)])
        if user_id is not None:
            conds.append(Track.user_id == user_id)
        if q:
            conds.append(or_(Track.title.ilike(_like(q), escape="\\"), User.display_name.ilike(_like(q), escape="\\")))
        if order == "top":
            mean, weight = prior
            score = (Track.rating_sum + mean * weight) * 1.0 / (Track.rating_count + weight)
            by = (score.desc(), Track.rating_count.desc(), Track.id.desc())
        elif order == "most":
            by = (Track.rating_count.desc(), Track.id.desc())
        elif order == "old":
            by = (Track.created_at.asc(), Track.id.asc())
        elif order == "reviewed":
            by = (Track.reviewed_at.desc(), Track.id.desc())
        else:
            by = (Track.created_at.desc(), Track.id.desc())
        base = select(Track).join(User, User.id == Track.user_id).where(*conds)
        total = self.s.scalar(select(func.count()).select_from(base.subquery()))
        rows = self.s.scalars(base.order_by(*by).limit(limit).offset(offset)).all()
        return rows, total

    def sets(self, *, user_id=None, q="", order="new", limit=25, offset=0, prior=(3, 5)):
        """Approved travel tunes, each with its approved activation song (or None): the library's
        rows. Returns ([(travel, activation)], total). Both parts of a set have the same author, so
        `user_id` and `q` (the title or the author's name) look at the travel tune. The order is by
        the travel tune: when it was approved (rows from before reviews were dated fall back to
        when it was submitted), or its ratings."""
        act = aliased(Track)
        stmt = (select(Track, act).join(User, User.id == Track.user_id)
                .outerjoin(act, and_(act.travel_id == Track.id, act.status == "approved"))
                .where(Track.kind == "travel", Track.status == "approved"))
        if user_id is not None:
            stmt = stmt.where(Track.user_id == user_id)
        if q:
            like = _like(q)
            stmt = stmt.where(or_(Track.title.ilike(like, escape="\\"), User.display_name.ilike(like, escape="\\")))
        if order == "top":
            mean, weight = prior
            score = (Track.rating_sum + mean * weight) * 1.0 / (Track.rating_count + weight)
            by = (score.desc(), Track.rating_count.desc(), Track.id.desc())
        elif order == "most":
            by = (Track.rating_count.desc(), Track.id.desc())
        elif order == "old":
            by = (func.coalesce(Track.reviewed_at, Track.created_at).asc(), Track.id.asc())
        else:
            by = (func.coalesce(Track.reviewed_at, Track.created_at).desc(), Track.id.desc())
        total = self.s.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = self.s.execute(stmt.order_by(*by).limit(limit).offset(offset)).all()
        return [(t, a) for t, a in rows], total


class RatingRepo:
    def __init__(self, s):
        self.s = s

    def get(self, user_id, track_id):
        return self.s.get(Rating, (user_id, track_id))

    def add(self, user_id, track_id, score):
        self.s.add(Rating(user_id=user_id, track_id=track_id, score=score))

    def update(self, rating, score):
        rating.score = score
        rating.updated_at = utcnow()

    def delete(self, rating):
        self.s.delete(rating)

    def scores(self, user_id, track_ids):
        if not track_ids:
            return {}
        return dict(self.s.execute(select(Rating.track_id, Rating.score).where(
            Rating.user_id == user_id, Rating.track_id.in_(track_ids))).all())


class AuditRepo:
    def __init__(self, s):
        self.s = s

    def add(self, user_id, role_id, action, actor_id, reason):
        self.s.add(RoleAudit(user_id=user_id, role_id=role_id, action=action, actor_id=actor_id, reason=reason))

    def page(self, limit, offset):
        """Returns ([(entry, role_name)], total), newest first."""
        total = self.s.scalar(select(func.count()).select_from(RoleAudit))
        rows = self.s.execute(select(RoleAudit, Role.name).join(Role, Role.id == RoleAudit.role_id)
                              .order_by(RoleAudit.created_at.desc(), RoleAudit.id.desc())
                              .limit(limit).offset(offset)).all()
        return [(a, name) for a, name in rows], total
