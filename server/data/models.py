"""Data layer: database tables and seed data. schema.sql has the same model as plain Postgres DDL."""
from datetime import datetime, timezone

from sqlalchemy import (BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index,
                        Integer, SmallInteger, String, Table, Text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


TS = DateTime(timezone=True)

role_permissions = Table(
    "role_permissions", Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", Integer, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("ix_users_username", "username", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    discord_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    # The Discord username (unique, lowercase), for /user/<username>. Filled in at sign-in, so it is
    # empty for someone who has not signed in since it was added.
    username: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(TS)


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    permissions = relationship("Permission", secondary=role_permissions)


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    granted_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)


class RoleAudit(Base):
    __tablename__ = "role_audit"
    __table_args__ = (
        CheckConstraint("action IN ('grant','revoke')", name="role_audit_action"),
        Index("ix_role_audit_user", "user_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)


# The longest tunes (services/tune.py checks the same): a travel tune 45 bytes (0xD1750-0xD177C),
# an activation song 64 (0xD0FD4-0xD1013). Changing these needs a migration (data/migrations).
TRAVEL_MAX_BYTES, ACTIVATION_MAX_BYTES = 45, 64
TRACK_BYTE_LEN_CHECK = ("(kind = 'travel' AND byte_len BETWEEN 4 AND %d) OR "
                        "(kind = 'activation' AND byte_len BETWEEN 4 AND %d)" % (TRAVEL_MAX_BYTES, ACTIVATION_MAX_BYTES))
# An activation song always belongs to a travel tune; a travel tune never points at one.
TRACK_LINK_CHECK = "(kind = 'travel' AND travel_id IS NULL) OR (kind = 'activation' AND travel_id IS NOT NULL)"


class Track(Base):
    """A tune. kind "travel" is the flute's short tune (SFX2 $13); kind "activation" is the long
    song for the weathervane (SFX1 $17), linked to the travel tune it goes with by travel_id.
    The same notes may be stored more than once: the service layer checks for duplicates
    among approved tunes. Both parts of a set always have the same author."""
    __tablename__ = "tracks"
    __table_args__ = (
        CheckConstraint(TRACK_BYTE_LEN_CHECK, name="tracks_byte_len"),
        CheckConstraint("status IN ('pending','approved','rejected')", name="tracks_status"),
        CheckConstraint("kind IN ('travel','activation')", name="tracks_kind"),
        CheckConstraint(TRACK_LINK_CHECK, name="tracks_link"),
        Index("ix_tracks_status_created", "status", "created_at"),
        Index("ix_tracks_user", "user_id"),
        Index("ix_tracks_hex", "hex"),
        Index("ix_tracks_travel", "travel_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    hex: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="travel", server_default="travel")
    travel_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE", name="fk_tracks_travel"))
    byte_len: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(TS)
    rating_sum: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)
    author = relationship("User", foreign_keys=[user_id])
    travel = relationship("Track", foreign_keys=[travel_id], remote_side=[id])


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5", name="ratings_score"),
        Index("ix_ratings_track", "track_id"),
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True)
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)


# Seed data: roles, permissions and which role gets which permission.
PERMISSIONS = {
    "track.submit": "Submit a track for review",
    "track.rate": "Rate approved tracks",
    "track.delete_own": "Delete own tracks",
    "track.review": "Approve or reject tracks",
    "track.delete_any": "Delete any track",
    "user.manage_roles": "Grant and revoke roles",
    "track.edit_own": "Edit the title and notes of own tracks",
    "track.edit_any": "Edit the title and notes of any track",
}
MEMBER = ["track.submit", "track.rate", "track.delete_own", "track.edit_own"]
ROLES = {
    "member": ("Default for anyone who signs in", MEMBER),
    "moderator": ("Reviews submissions", MEMBER + ["track.review", "track.delete_any"]),
    "admin": ("Manages roles", list(PERMISSIONS)),
}
