"""Service layer: the business rules (permissions, limits, ratings, reviews, roles).

The web layer calls only these services. Services talk to the data layer through units of
work and return plain dicts and dataclasses, never database objects.
"""
from dataclasses import dataclass

from .auth import Actor, AuthService
from .errors import ServiceError
from .health import HealthService
from .ratings import RatingService
from .tracks import TrackService
from .users import UserService


@dataclass
class Services:
    auth: AuthService
    tracks: TrackService
    ratings: RatingService
    users: UserService
    health: HealthService


def build_services(database_url, discord, profile_fn=None, bootstrap_admin=None):
    """Connect to the database, create the schema if needed, and wire up every service."""
    from data import Database  # the only place the service layer builds the data layer
    db = Database(database_url)
    db.init_schema()
    return Services(
        auth=AuthService(db, discord, profile_fn, bootstrap_admin),
        tracks=TrackService(db),
        ratings=RatingService(db),
        users=UserService(db),
        health=HealthService(db),
    )


__all__ = ["Actor", "ServiceError", "Services", "build_services"]
