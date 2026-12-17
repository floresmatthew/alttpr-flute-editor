"""Who is signed in, and signing in with Discord."""
from dataclasses import dataclass, field
from urllib.parse import urlencode

import requests

from data import DuplicateError

from . import roles

DISCORD_AUTHORIZE = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN = "https://discord.com/api/oauth2/token"
DISCORD_ME = "https://discord.com/api/users/@me"


@dataclass(frozen=True)
class Actor:
    """The signed-in person, as the rest of the app sees them."""
    id: int
    name: str
    roles: tuple = ()
    permissions: frozenset = field(default_factory=frozenset)

    def can(self, permission):
        return permission in self.permissions

    @property
    def top_role(self):
        for r in ("admin", "moderator"):
            if r in self.roles:
                return r
        return None


def can(actor, permission):
    return actor is not None and actor.can(permission)


def discord_profile(client_id, client_secret, redirect_uri, code):
    """Exchange an OAuth code for the Discord user's id and display name."""
    tok = requests.post(
        DISCORD_TOKEN,
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri},
        auth=(client_id, client_secret),
        timeout=10,
    )
    tok.raise_for_status()
    access = tok.json()["access_token"]
    me = requests.get(DISCORD_ME, headers={"Authorization": "Bearer " + access}, timeout=10)
    me.raise_for_status()
    d = me.json()
    return int(d["id"]), (d.get("global_name") or d.get("username") or "Discord user")[:80]


class AuthService:
    def __init__(self, db, discord, profile_fn=None, bootstrap_admin=None):
        """`discord` holds client_id, client_secret and redirect_uri. `profile_fn(code)` replaces the
        Discord call in tests."""
        self._db = db
        self._discord = discord
        self._profile = profile_fn or (lambda code: discord_profile(
            discord["client_id"], discord["client_secret"], discord["redirect_uri"], code))
        self._bootstrap = bootstrap_admin

    def login_url(self, state):
        """Where to send the browser to sign in, or None when Discord sign-in is not set up."""
        d = self._discord
        if not (d.get("client_id") and d.get("client_secret") and d.get("redirect_uri")):
            return None
        return DISCORD_AUTHORIZE + "?" + urlencode({
            "client_id": d["client_id"], "response_type": "code",
            "redirect_uri": d["redirect_uri"], "scope": "identify", "state": state,
        })

    def actor(self, user_id):
        """The Actor for a signed-in user id, or None if there is no such user."""
        if not user_id:
            return None
        with self._db.unit() as uow:
            u = uow.users.get(user_id)
            if not u:
                return None
            return Actor(id=u.id, name=u.display_name, roles=tuple(uow.roles.names_for_user(u.id)),
                         permissions=frozenset(uow.roles.permissions_for_user(u.id)))

    def sign_in(self, code):
        """Finish Discord sign-in. Returns the user id, or None if Discord did not confirm the user."""
        try:
            discord_id, name = self._profile(code)
            discord_id = int(discord_id)
        except Exception:
            return None
        for attempt in range(2):
            try:
                with self._db.unit() as uow:
                    user = uow.users.by_discord_id(discord_id)
                    if user is None:
                        user = uow.users.add(discord_id, name)
                        uow.flush()
                        # Only a brand-new account gets "member". Someone whose member role
                        # was revoked keeps it revoked when they sign in again.
                        roles.grant(uow, user.id, "member", reason="first sign-in")
                    uow.users.record_login(user, name)
                    if self._bootstrap is not None and discord_id == self._bootstrap:
                        roles.grant(uow, user.id, "admin", reason="BOOTSTRAP_ADMIN_DISCORD_ID")
                    uow.commit()
                    return user.id
            except DuplicateError:
                if attempt:
                    return None
        return None
