"""User management for admins: finding users, roles, and the audit log."""
from . import roles
from .auth import can
from .errors import ServiceError, forbidden, not_found
from .tracks import PAGE_MAX, _clamp, iso

ROLE_ORDER = ("member", "moderator", "admin")


class UserService:
    def __init__(self, db):
        self._db = db

    @staticmethod
    def _require(actor):
        if not can(actor, "user.manage_roles"):
            raise forbidden("Admins only.")

    def search(self, actor, q=""):
        """Returns {"users": [...], "all_roles": [...]} (at most PAGE_MAX users)."""
        self._require(actor)
        q = (q or "").strip()[:80]
        with self._db.unit() as uow:
            users = uow.users.search(q, PAGE_MAX)
            counts = uow.tracks.counts_by_user([u.id for u in users])
            return {
                "users": [{"id": u.id, "name": u.display_name, "discord_id": str(u.discord_id),
                           "roles": uow.roles.names_for_user(u.id), "tunes": counts.get(u.id, 0),
                           "last_login": iso(u.last_login_at)} for u in users],
                "all_roles": uow.roles.all_names(),
            }

    def profile(self, username):
        """The public face of a person, for /user/<username>: {"id", "name", "username", "joined"}.
        Anyone may look, signed in or not."""
        with self._db.unit() as uow:
            u = uow.users.by_username((username or "").lower())
            if not u:
                raise not_found()
            return {"id": u.id, "name": u.display_name, "username": u.username,
                    "joined": u.created_at.strftime("%Y-%m-%d")}

    @staticmethod
    def role_order(names):
        """Roles in the order the page shows them: member, moderator, admin, then any others."""
        return [r for r in ROLE_ORDER if r in names] + sorted(r for r in names if r not in ROLE_ORDER)

    def change_role(self, actor, user_id, role, action, reason=None):
        """Returns {"changed": bool, "roles": [...], "user": name}."""
        self._require(actor)
        reason = (reason or "").strip()[:200] or None
        with self._db.unit() as uow:
            if role not in uow.roles.all_names() or action not in ("grant", "revoke"):
                raise ServiceError("Unknown role or action.")
            target = uow.users.get(user_id)
            if not target:
                raise not_found()
            if action == "revoke" and role == "admin" and target.id == actor.id:
                raise ServiceError("You cannot remove your own admin role.")
            changed = (roles.grant if action == "grant" else roles.revoke)(uow, target.id, role, actor.id, reason)
            uow.commit()
            return {"changed": changed, "roles": uow.roles.names_for_user(target.id), "user": target.display_name}

    def audit(self, actor, limit=20, offset=0):
        """Returns {"entries": [...], "total": n}, newest first."""
        self._require(actor)
        limit = _clamp(limit, 1, PAGE_MAX, 20)
        offset = _clamp(offset, 0, 10**6, 0)
        with self._db.unit() as uow:
            rows, total = uow.audit.page(limit, offset)
            names = uow.users.names({a.user_id for a, _ in rows} | {a.actor_id for a, _ in rows})
            return {"total": total, "entries": [{
                "id": a.id, "when": iso(a.created_at), "action": a.action, "role": role,
                "user": names.get(a.user_id), "user_id": a.user_id,
                "actor": names.get(a.actor_id) if a.actor_id else None, "reason": a.reason,
            } for a, role in rows]}
