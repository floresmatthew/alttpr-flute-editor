"""Engine, schema setup and the unit of work."""
import os
import time
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from .models import PERMISSIONS, ROLES, Permission, Role, role_permissions
from .repositories import AuditRepo, RatingRepo, RoleRepo, TrackRepo, UserRepo


class DuplicateError(Exception):
    """A write broke a unique constraint (for example, the same tune submitted twice)."""


def normalize_db_url(url):
    """Accept postgres:// and postgresql:// and use the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class UnitOfWork:
    """One database session and the repositories that share it. Nothing is saved until commit()."""

    def __init__(self, session):
        self._s = session
        self.users = UserRepo(session)
        self.roles = RoleRepo(session)
        self.tracks = TrackRepo(session)
        self.ratings = RatingRepo(session)
        self.audit = AuditRepo(session)

    def flush(self):
        try:
            self._s.flush()
        except IntegrityError as e:
            self._s.rollback()
            raise DuplicateError(str(e.orig)) from e

    def commit(self):
        try:
            self._s.commit()
        except IntegrityError as e:
            self._s.rollback()
            raise DuplicateError(str(e.orig)) from e


def _alembic(conn):
    """Alembic, set up to work on this connection (see data/migrations/env.py)."""
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations"))
    cfg.attributes["connection"] = conn
    return cfg


def _catch_up_before_migrations(conn):
    """A database made before migrations were brought in has some or all of its tables but no
    alembic_version. These two fixes (the ones the app used to make by hand at startup) bring the
    tables it has to the baseline, which then makes the rest. Postgres only for the first: SQLite
    cannot alter a check."""
    tables = set(inspect(conn).get_table_names())
    if conn.dialect.name == "postgresql" and "tracks" in tables:
        have = conn.execute(text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'tracks_byte_len' AND conrelid = 'tracks'::regclass")).scalar()
        if have is not None and "<= 21" in have:
            conn.execute(text("ALTER TABLE tracks DROP CONSTRAINT tracks_byte_len"))
            conn.execute(text("ALTER TABLE tracks ADD CONSTRAINT tracks_byte_len CHECK (byte_len BETWEEN 4 AND 45)"))
    if "users" in tables and "username" not in {c["name"] for c in inspect(conn).get_columns("users")}:
        conn.execute(text("ALTER TABLE users ADD COLUMN username TEXT"))
        conn.execute(text("CREATE UNIQUE INDEX ix_users_username ON users (username)"))


def migrate(conn):
    """Bring the database to the newest schema: data/migrations, in order."""
    from alembic import command
    cfg = _alembic(conn)
    if "alembic_version" not in set(inspect(conn).get_table_names()):
        _catch_up_before_migrations(conn)
    command.upgrade(cfg, "head")


class Database:
    def __init__(self, url):
        self.engine = create_engine(normalize_db_url(url), pool_pre_ping=True)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def _fk_on(dbapi_conn, _):
                dbapi_conn.execute("PRAGMA foreign_keys=ON")
        self._Session = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def unit(self):
        s = self._Session()
        try:
            yield UnitOfWork(s)
        finally:
            s.close()

    def ping(self):
        with self.engine.connect() as c:
            c.execute(text("SELECT 1"))

    def init_schema(self):
        """Migrate the schema to the newest version and seed roles and permissions. Safe to run
        from several workers at once: on Postgres they take turns behind an advisory lock."""
        for attempt in range(5):
            try:
                with self.engine.begin() as conn:
                    if conn.dialect.name == "postgresql":
                        conn.execute(text("SELECT pg_advisory_xact_lock(7311)"))
                    migrate(conn)
                    have_p = {r.name: r.id for r in conn.execute(select(Permission.name, Permission.id))}
                    added = set()
                    for name, desc in PERMISSIONS.items():
                        if name not in have_p:
                            have_p[name] = conn.execute(
                                Permission.__table__.insert().values(name=name, description=desc).returning(Permission.id)
                            ).scalar_one()
                            added.add(name)
                    have_r = {r.name: r.id for r in conn.execute(select(Role.name, Role.id))}
                    for name, (desc, perms) in ROLES.items():
                        if name not in have_r:
                            rid = conn.execute(
                                Role.__table__.insert().values(name=name, description=desc).returning(Role.id)
                            ).scalar_one()
                            conn.execute(role_permissions.insert(), [{"role_id": rid, "permission_id": have_p[p]} for p in perms])
                        else:
                            # A permission new to this database goes to the existing roles that list it.
                            # (Only new ones, so a link someone removed by hand is not put back.)
                            new = [p for p in perms if p in added]
                            if new:
                                conn.execute(role_permissions.insert(),
                                             [{"role_id": have_r[name], "permission_id": have_p[p]} for p in new])
                return
            except Exception as e:
                if attempt == 4:
                    raise
                print("init_schema attempt %d failed, retrying: %s" % (attempt + 1, e), flush=True)
                time.sleep(1 + attempt)
