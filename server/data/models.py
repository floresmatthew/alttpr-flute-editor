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


# The longest tune: 45 bytes, 0xD1750-0xD177C (services/tune.py checks the same).
# db.init_schema updates this check in a database made when the limit was 21.
TRACK_BYTE_LEN_CHECK = "byte_len BETWEEN 4 AND 45"


class Track(Base):
    __tablename__ = "tracks"
    __table_args__ = (
        CheckConstraint(TRACK_BYTE_LEN_CHECK, name="tracks_byte_len"),
        CheckConstraint("status IN ('pending','approved','rejected')", name="tracks_status"),
        Index("ix_tracks_status_created", "status", "created_at"),
        Index("ix_tracks_user", "user_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    hex: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    byte_len: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(TS)
    rating_sum: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(TS, nullable=False, default=utcnow)
    author = relationship("User", foreign_keys=[user_id])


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
