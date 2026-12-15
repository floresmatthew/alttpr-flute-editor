"""Flute tune library: Flask API, Discord login, role-based permissions, ratings.

Run:  gunicorn -w 2 -b 0.0.0.0:8000 'app:create_app()'
"""
import os
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode

import requests
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from sqlalchemy import create_engine, delete, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from models import (PERMISSIONS, ROLES, Base, Permission, Rating, Role, RoleAudit, Track, User, UserRole,
                    role_permissions, utcnow)
from tune import TuneError, check_hex, normalize_title

DISCORD_AUTHORIZE = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN = "https://discord.com/api/oauth2/token"
DISCORD_ME = "https://discord.com/api/users/@me"

MAX_PENDING_PER_USER = 5
MAX_SUBMISSIONS_PER_DAY = 20
PAGE_MAX = 50
# "Top" sorting pulls every track toward a 3-star average as if it had 5 extra votes,
# so one 5-star vote does not outrank twenty 4.6-star votes.
PRIOR_MEAN, PRIOR_WEIGHT = 3, 5


def discord_profile(cfg, code):
    """Exchange an OAuth code for the Discord user's id and display name."""
    tok = requests.post(
        DISCORD_TOKEN,
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": cfg["DISCORD_REDIRECT_URI"]},
        auth=(cfg["DISCORD_CLIENT_ID"], cfg["DISCORD_CLIENT_SECRET"]),
        timeout=10,
    )
    tok.raise_for_status()
    access = tok.json()["access_token"]
    me = requests.get(DISCORD_ME, headers={"Authorization": "Bearer " + access}, timeout=10)
    me.raise_for_status()
    d = me.json()
    return int(d["id"]), (d.get("global_name") or d.get("username") or "Discord user")[:80]


def normalize_db_url(url):
    """Accept postgres:// and postgresql:// and use the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def init_db(engine):
    """Create tables and seed roles and permissions. Safe to run from several workers at once."""
    for attempt in range(5):
        try:
            with engine.begin() as conn:
                if conn.dialect.name == "postgresql":
                    conn.execute(text("SELECT pg_advisory_xact_lock(7311)"))
                Base.metadata.create_all(conn)
                have_p = {r.name: r.id for r in conn.execute(select(Permission.name, Permission.id))}
                for name, desc in PERMISSIONS.items():
                    if name not in have_p:
                        have_p[name] = conn.execute(
                            Permission.__table__.insert().values(name=name, description=desc).returning(Permission.id)
                        ).scalar_one()
                have_r = {r.name: r.id for r in conn.execute(select(Role.name, Role.id))}
                for name, (desc, perms) in ROLES.items():
                    if name not in have_r:
                        rid = conn.execute(
                            Role.__table__.insert().values(name=name, description=desc).returning(Role.id)
                        ).scalar_one()
                        conn.execute(role_permissions.insert(), [{"role_id": rid, "permission_id": have_p[p]} for p in perms])
            return
        except Exception as e:
            if attempt == 4:
                raise
            print("init_db attempt %d failed, retrying: %s" % (attempt + 1, e), flush=True)
            time.sleep(1 + attempt)


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    cfg = {
        "SECRET_KEY": os.environ.get("SECRET_KEY", ""),
        "DATABASE_URL": os.environ.get("DATABASE_URL", "sqlite:///tracks.db"),
        "DISCORD_CLIENT_ID": os.environ.get("DISCORD_CLIENT_ID", ""),
        "DISCORD_CLIENT_SECRET": os.environ.get("DISCORD_CLIENT_SECRET", ""),
        "DISCORD_REDIRECT_URI": os.environ.get("DISCORD_REDIRECT_URI", ""),
        "BOOTSTRAP_ADMIN_DISCORD_ID": os.environ.get("BOOTSTRAP_ADMIN_DISCORD_ID", ""),
        "COOKIE_SECURE": os.environ.get("COOKIE_SECURE", "1") != "0",
    }
    cfg.update(config or {})
    if not cfg["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY (e.g. python -c 'import secrets; print(secrets.token_hex(32))').")
    try:
        bootstrap_admin = int(cfg["BOOTSTRAP_ADMIN_DISCORD_ID"]) if str(cfg["BOOTSTRAP_ADMIN_DISCORD_ID"]).strip() else None
    except ValueError:
        raise RuntimeError("BOOTSTRAP_ADMIN_DISCORD_ID must be a Discord user ID (a number).")
    app.config.update(
        SECRET_KEY=cfg["SECRET_KEY"],
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg["COOKIE_SECURE"],
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    engine = create_engine(normalize_db_url(cfg["DATABASE_URL"]), pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    init_db(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    profile_fn = cfg.get("PROFILE_FN") or (lambda code: discord_profile(cfg, code))
    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

    def err(msg, code):
        return jsonify(error=msg), code

    def current_user(s):
        uid = session.get("uid")
        return s.get(User, uid) if uid else None

    def perms_of(s, user):
        if not user:
            return set()
        rows = s.execute(
            select(Permission.name)
            .join(role_permissions, role_permissions.c.permission_id == Permission.id)
            .join(UserRole, UserRole.role_id == role_permissions.c.role_id)
            .where(UserRole.user_id == user.id)
        )
        return {r[0] for r in rows}

    def roles_of(s, user_id):
        return sorted(r[0] for r in s.execute(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)))

    def grant(s, user_id, role_name, actor_id=None, reason=None):
        role = s.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            raise KeyError(role_name)
        if s.get(UserRole, (user_id, role.id)):
            return False
        s.add(UserRole(user_id=user_id, role_id=role.id, granted_by=actor_id))
        s.add(RoleAudit(user_id=user_id, role_id=role.id, action="grant", actor_id=actor_id, reason=reason))
        return True

    def revoke(s, user_id, role_name, actor_id=None, reason=None):
        role = s.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            raise KeyError(role_name)
        ur = s.get(UserRole, (user_id, role.id))
        if not ur:
            return False
        s.delete(ur)
        s.add(RoleAudit(user_id=user_id, role_id=role.id, action="revoke", actor_id=actor_id, reason=reason))
        return True

    def track_json(t, my_score=None):
        avg = round(t.rating_sum / t.rating_count, 2) if t.rating_count else None
        return {
            "id": t.id,
            "title": t.title,
            "author": t.author.display_name,
            "author_id": t.user_id,
            "hex": t.hex,
            "status": t.status,
            "rating": avg,
            "ratings": t.rating_count,
            "my_rating": my_score,
            "created": t.created_at.strftime("%Y-%m-%d"),
        }

    @app.before_request
    def csrf_guard():
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-Requested-With") != "fetch":
            return err("Missing X-Requested-With header.", 400)

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        if request.path.startswith("/api/") or request.path.startswith("/auth/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(404)
    def not_found(_):
        return err("Not found.", 404)

    @app.errorhandler(405)
    def bad_method(_):
        return err("Method not allowed.", 405)

    @app.errorhandler(413)
    def too_big(_):
        return err("Request too large.", 413)

    # ---- pages -------------------------------------------------------
    @app.get("/")
    @app.get("/index.html")
    def index():
        return send_from_directory(static_dir, "index.html")

    @app.get("/hex-format.html")
    def hex_doc():
        return send_from_directory(static_dir, "hex-format.html")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(static_dir, name)

    @app.get("/healthz")
    def healthz():
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return jsonify(ok=True)

    # ---- auth --------------------------------------------------------
    @app.get("/auth/login")
    def login():
        if not (cfg["DISCORD_CLIENT_ID"] and cfg["DISCORD_CLIENT_SECRET"] and cfg["DISCORD_REDIRECT_URI"]):
            return err("Discord login is not configured.", 503)
        state = secrets.token_urlsafe(24)
        session["oauth_state"] = state
        q = urlencode({
            "client_id": cfg["DISCORD_CLIENT_ID"], "response_type": "code",
            "redirect_uri": cfg["DISCORD_REDIRECT_URI"], "scope": "identify", "state": state,
        })
        return redirect(DISCORD_AUTHORIZE + "?" + q)

    @app.get("/auth/callback")
    def callback():
        state = session.pop("oauth_state", None)
        given = request.args.get("state", "")
        code = request.args.get("code", "")
        if not state or not code or not secrets.compare_digest(state, given):
            return redirect("/?login=failed")
        try:
            discord_id, name = profile_fn(code)
            discord_id = int(discord_id)
        except Exception:
            return redirect("/?login=failed")
        for attempt in range(2):
            try:
                with Session() as s:
                    user = s.scalar(select(User).where(User.discord_id == discord_id))
                    if user is None:
                        user = User(discord_id=discord_id, display_name=name)
                        s.add(user)
                        s.flush()
                        # Only a brand-new account gets "member". Someone whose member role
                        # was revoked keeps it revoked when they sign in again.
                        grant(s, user.id, "member", reason="first sign-in")
                    else:
                        user.display_name = name
                    user.last_login_at = utcnow()
                    if bootstrap_admin is not None and discord_id == bootstrap_admin:
                        grant(s, user.id, "admin", reason="BOOTSTRAP_ADMIN_DISCORD_ID")
                    s.commit()
                    uid = user.id
                break
            except IntegrityError:
                if attempt:
                    return redirect("/?login=failed")
        session.clear()
        session["uid"] = uid
        session.permanent = True
        return redirect("/")

    @app.post("/auth/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    def me():
        with Session() as s:
            user = current_user(s)
            if not user:
                return jsonify(user=None, permissions=[], roles=[])
            return jsonify(user={"id": user.id, "name": user.display_name},
                           permissions=sorted(perms_of(s, user)), roles=roles_of(s, user.id))

    # ---- tracks ------------------------------------------------------
    def like(q):
        return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    def int_arg(name, default, lo, hi):
        try:
            v = int(request.args.get(name, default))
        except ValueError:
            v = default
        return max(lo, min(hi, v))

    @app.get("/api/tracks")
    def list_tracks():
        scope = request.args.get("scope", "approved")
        sort = request.args.get("sort", "new")
        q = (request.args.get("q") or "").strip()[:60]
        limit = int_arg("limit", 25, 1, PAGE_MAX)
        offset = int_arg("offset", 0, 0, 10**6)
        with Session() as s:
            user = current_user(s)
            perms = perms_of(s, user)
            conds = []
            if scope == "approved":
                conds.append(Track.status == "approved")
            elif scope == "mine":
                if not user:
                    return err("Sign in first.", 401)
                conds.append(Track.user_id == user.id)
            elif scope == "pending":
                if "track.review" not in perms:
                    return err("Moderators only.", 403)
                conds.append(Track.status == "pending")
            else:
                return err("Unknown scope.", 400)
            if q:
                conds.append(or_(Track.title.ilike(like(q), escape="\\"), User.display_name.ilike(like(q), escape="\\")))
            if sort == "top":
                score = (Track.rating_sum + PRIOR_MEAN * PRIOR_WEIGHT) * 1.0 / (Track.rating_count + PRIOR_WEIGHT)
                order = (score.desc(), Track.rating_count.desc(), Track.id.desc())
            else:
                order = (Track.created_at.desc(), Track.id.desc())
            base = select(Track).join(User, User.id == Track.user_id).where(*conds)
            total = s.scalar(select(func.count()).select_from(base.subquery()))
            rows = s.scalars(base.order_by(*order).limit(limit).offset(offset)).all()
            mine = {}
            if user and rows:
                mine = dict(s.execute(select(Rating.track_id, Rating.score).where(
                    Rating.user_id == user.id, Rating.track_id.in_([r.id for r in rows]))).all())
            return jsonify(tracks=[track_json(r, mine.get(r.id)) for r in rows], total=total)

    @app.post("/api/tracks")
    def submit():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err("Send JSON.", 400)
        try:
            title = normalize_title(body.get("title"))
            hex_text, _notes = check_hex(body.get("hex"))
        except TuneError as e:
            return err(str(e), 400)
        with Session() as s:
            user = current_user(s)
            if not user:
                return err("Sign in with Discord to submit.", 401)
            if "track.submit" not in perms_of(s, user):
                return err("Your account cannot submit tracks.", 403)
            pending = s.scalar(select(func.count()).select_from(Track).where(Track.user_id == user.id, Track.status == "pending"))
            if pending >= MAX_PENDING_PER_USER:
                return err("You already have %d tracks waiting for review." % MAX_PENDING_PER_USER, 429)
            recent = s.scalar(select(func.count()).select_from(Track).where(
                Track.user_id == user.id, Track.created_at > utcnow() - timedelta(days=1)))
            if recent >= MAX_SUBMISSIONS_PER_DAY:
                return err("Daily submission limit reached. Try again tomorrow.", 429)
            if s.scalar(select(func.count()).select_from(Track).where(Track.hex == hex_text)):
                return err("That exact tune has already been submitted.", 409)
            t = Track(user_id=user.id, title=title, hex=hex_text, byte_len=len(hex_text.split()), status="pending")
            s.add(t)
            try:
                s.commit()
            except IntegrityError:
                return err("That exact tune has already been submitted.", 409)
            t.author = user
            return jsonify(track_json(t)), 201

    def review(track_id, status):
        with Session() as s:
            user = current_user(s)
            if "track.review" not in perms_of(s, user):
                return err("Moderators only.", 403)
            t = s.get(Track, track_id)
            if not t:
                return err("Not found.", 404)
            t.status = status
            t.reviewed_at = utcnow()
            t.reviewed_by = user.id
            s.commit()
            return jsonify(track_json(t))

    @app.post("/api/tracks/<int:track_id>/approve")
    def approve(track_id):
        return review(track_id, "approved")

    @app.post("/api/tracks/<int:track_id>/reject")
    def reject(track_id):
        return review(track_id, "rejected")

    @app.delete("/api/tracks/<int:track_id>")
    def delete_track(track_id):
        with Session() as s:
            user = current_user(s)
            if not user:
                return err("Sign in first.", 401)
            t = s.get(Track, track_id)
            if not t:
                return err("Not found.", 404)
            perms = perms_of(s, user)
            own = t.user_id == user.id
            if not ("track.delete_any" in perms or (own and "track.delete_own" in perms)):
                return err("You cannot delete this track.", 403)
            s.delete(t)
            s.commit()
            return jsonify(ok=True)

    # ---- ratings -----------------------------------------------------
    def rating_target(s, track_id):
        user = current_user(s)
        if not user:
            return None, None, err("Sign in with Discord to rate.", 401)
        if "track.rate" not in perms_of(s, user):
            return None, None, err("Your account cannot rate tracks.", 403)
        # Lock the track row so concurrent votes keep rating_sum and rating_count in step.
        t = s.scalar(select(Track).where(Track.id == track_id).with_for_update())
        if not t or t.status != "approved":
            return None, None, err("Not found.", 404)
        if t.user_id == user.id:
            return None, None, err("You cannot rate your own track.", 403)
        return user, t, None

    @app.put("/api/tracks/<int:track_id>/rating")
    def rate(track_id):
        body = request.get_json(silent=True)
        score = body.get("score") if isinstance(body, dict) else None
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            return err("Score must be a whole number from 1 to 5.", 400)
        with Session() as s:
            user, t, e = rating_target(s, track_id)
            if e:
                return e
            r = s.get(Rating, (user.id, t.id))
            if r:
                t.rating_sum += score - r.score
                r.score = score
                r.updated_at = utcnow()
            else:
                s.add(Rating(user_id=user.id, track_id=t.id, score=score))
                t.rating_sum += score
                t.rating_count += 1
            s.commit()
            return jsonify(track_json(t, score))

    @app.delete("/api/tracks/<int:track_id>/rating")
    def unrate(track_id):
        with Session() as s:
            user, t, e = rating_target(s, track_id)
            if e:
                return e
            r = s.get(Rating, (user.id, t.id))
            if r:
                t.rating_sum -= r.score
                t.rating_count -= 1
                s.delete(r)
                s.commit()
            return jsonify(track_json(t, None))

    # ---- roles -------------------------------------------------------
    @app.get("/api/users")
    def list_users():
        q = (request.args.get("q") or "").strip()[:80]
        with Session() as s:
            if "user.manage_roles" not in perms_of(s, current_user(s)):
                return err("Admins only.", 403)
            stmt = select(User).order_by(User.display_name).limit(PAGE_MAX)
            if q:
                conds = [User.display_name.ilike(like(q), escape="\\")]
                if q.isdigit():
                    conds.append(User.discord_id == int(q))
                stmt = stmt.where(or_(*conds))
            users = s.scalars(stmt).all()
            return jsonify(users=[{"id": u.id, "name": u.display_name, "discord_id": str(u.discord_id),
                                   "roles": roles_of(s, u.id)} for u in users],
                           all_roles=sorted(ROLES))

    @app.post("/api/users/<int:user_id>/roles")
    def change_role(user_id):
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err("Send JSON.", 400)
        role, action = body.get("role"), body.get("action")
        reason = (body.get("reason") or "").strip()[:200] or None
        if role not in ROLES or action not in ("grant", "revoke"):
            return err("Unknown role or action.", 400)
        with Session() as s:
            actor = current_user(s)
            if "user.manage_roles" not in perms_of(s, actor):
                return err("Admins only.", 403)
            target = s.get(User, user_id)
            if not target:
                return err("Not found.", 404)
            if action == "revoke" and role == "admin" and target.id == actor.id:
                return err("You cannot remove your own admin role.", 400)
            changed = (grant if action == "grant" else revoke)(s, target.id, role, actor.id, reason)
            s.commit()
            return jsonify(changed=changed, roles=roles_of(s, target.id))

    return app


if __name__ == "__main__":
    create_app().run(debug=False)
