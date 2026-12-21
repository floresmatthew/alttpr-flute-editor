"""Baseline: the schema as it was when migrations were brought in (December 2026).

A database made before then already has some or all of these tables: this revision makes only
the ones it lacks (data/db.py first brings the ones it has up to date). Do not change this
file: later changes go in new revisions.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade():
    have = set(sa.inspect(op.get_bind()).get_table_names())

    def create_table(name, *cols, indexes=()):
        if name not in have:
            op.create_table(name, *cols)
            for ix, columns, unique in indexes:
                op.create_index(ix, name, columns, unique=unique)

    create_table(
        "permissions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("description", sa.Text))
    create_table(
        "roles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("description", sa.Text))
    create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("discord_id", sa.BigInteger, nullable=False, unique=True),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("username", sa.Text),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("last_login_at", TS),
        indexes=[("ix_users_username", ["username"], True)])
    create_table(
        "role_audit",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", sa.Integer, sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reason", sa.Text),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint("action IN ('grant','revoke')", name="role_audit_action"),
        indexes=[("ix_role_audit_user", ["user_id", "created_at"], False)])
    create_table(
        "role_permissions",
        sa.Column("role_id", sa.Integer, sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_id", sa.Integer, sa.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True))
    create_table(
        "tracks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(60), nullable=False),
        sa.Column("hex", sa.Text, nullable=False),
        sa.Column("byte_len", sa.SmallInteger, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("reviewed_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", TS),
        sa.Column("rating_sum", sa.Integer, nullable=False),
        sa.Column("rating_count", sa.Integer, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint("byte_len BETWEEN 4 AND 45", name="tracks_byte_len"),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="tracks_status"),
        # Postgres's own name for UNIQUE (hex), so a database made before migrations matches.
        sa.UniqueConstraint("hex", name="tracks_hex_key"),
        indexes=[("ix_tracks_status_created", ["status", "created_at"], False), ("ix_tracks_user", ["user_id"], False)])
    create_table(
        "user_roles",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.Integer, sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("granted_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("granted_at", TS, nullable=False))
    create_table(
        "ratings",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("track_id", sa.Integer, sa.ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("score", sa.SmallInteger, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint("score BETWEEN 1 AND 5", name="ratings_score"),
        indexes=[("ix_ratings_track", ["track_id"], False)])


def downgrade():
    for t in ("ratings", "user_roles", "tracks", "role_permissions", "role_audit", "users", "roles", "permissions"):
        op.drop_table(t)
