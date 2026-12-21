"""Activation songs: a tune has a kind (travel or activation), and an activation song links to
its travel tune (the editor calls it the weathervane tune). The same notes may now be stored
more than once (two people's tunes, or two pending submissions), so the unique rule on hex
goes; the service layer checks for duplicates against approved tunes instead.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

BYTES_NOW = ("(kind = 'travel' AND byte_len BETWEEN 4 AND 45) OR "
             "(kind = 'activation' AND byte_len BETWEEN 4 AND 64)")
LINK = "(kind = 'travel' AND travel_id IS NULL) OR (kind = 'activation' AND travel_id IS NOT NULL)"
# Names for constraints SQLite left unnamed, so batch mode can find them.
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _hex_unique_name():
    for u in sa.inspect(op.get_bind()).get_unique_constraints("tracks"):
        if u["column_names"] == ["hex"]:
            return u["name"] or "uq_tracks_hex"
    return None


def upgrade():
    unique = _hex_unique_name()
    with op.batch_alter_table("tracks", naming_convention=NAMING) as b:
        b.add_column(sa.Column("kind", sa.Text, nullable=False, server_default="travel"))
        b.add_column(sa.Column("travel_id", sa.Integer))
        b.create_foreign_key("fk_tracks_travel", "tracks", ["travel_id"], ["id"], ondelete="CASCADE")
        if unique:
            b.drop_constraint(unique, type_="unique")
        b.drop_constraint("tracks_byte_len", type_="check")
        b.create_check_constraint("tracks_byte_len", BYTES_NOW)
        b.create_check_constraint("tracks_kind", "kind IN ('travel','activation')")
        b.create_check_constraint("tracks_link", LINK)
    op.create_index("ix_tracks_hex", "tracks", ["hex"])
    op.create_index("ix_tracks_travel", "tracks", ["travel_id"])


def downgrade():
    # Only works while no activation songs or repeated notes exist.
    op.drop_index("ix_tracks_travel", "tracks")
    op.drop_index("ix_tracks_hex", "tracks")
    with op.batch_alter_table("tracks") as b:
        b.drop_constraint("tracks_link", type_="check")
        b.drop_constraint("tracks_kind", type_="check")
        b.drop_constraint("tracks_byte_len", type_="check")
        b.create_check_constraint("tracks_byte_len", "byte_len BETWEEN 4 AND 45")
        b.create_unique_constraint("tracks_hex_key", ["hex"])
        b.drop_constraint("fk_tracks_travel", type_="foreignkey")
        b.drop_column("travel_id")
        b.drop_column("kind")
