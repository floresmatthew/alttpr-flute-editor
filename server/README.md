# Flute tune library

The A Link to the Past flute SFX editor plus a community library: Discord sign-in,
moderated submissions, 1–5 star ratings and role-based permissions.

- Anyone can use the editor, copy hex or links, patch their own ROM (in the browser) and browse approved tunes.
- Signing in with Discord gives the `member` role: submit, rate, delete own tunes.
- `moderator` also approves, rejects and deletes any tune. `admin` also grants and revokes roles.
- Banning someone = revoking `member`. It stays revoked when they sign in again.

## Files

| Path | What it is |
|---|---|
| `app.py` | Flask app: pages, Discord OAuth, API |
| `models.py` | Tables and the role/permission seed data |
| `schema.sql` | The same schema as plain Postgres DDL (reference) |
| `tune.py` | Validates the 21-byte flute tune |
| `static/` | Editor (`index.html`, `editor.js`), library UI (`library.js`), `hex-format.html` |
| `Dockerfile` | Production image (gunicorn on port 8000, non-root) |
| `deploy/Dockerrun.aws.json` | Beanstalk file that points at your image in ECR |
| `tests/` | `pytest` suite |

## Run locally

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
cp .env.example .env            # fill in, set COOKIE_SECURE=0 for http
set -a; . ./.env; set +a
flask --app 'app:create_app()' run
```

`DATABASE_URL` can be `sqlite:///tracks.db` for quick local tries. Production uses Postgres.

## Tests

```
pytest -q                                   # SQLite
TEST_DATABASE_URL=postgresql://user:pw@localhost/flutetest pytest -q   # Postgres (wipes that database)
```

## Docker

```
docker build -t flute-library .
docker run --rm -p 8000:8000 --env-file .env flute-library
```

AWS t4g servers are ARM. On an Intel/AMD machine build with
`docker buildx build --platform linux/arm64 -t flute-library .`

## API

| Method | Path | Needs |
|---|---|---|
| GET | `/api/me` | – |
| GET | `/api/tracks?scope=approved\|mine\|pending&sort=new\|top&q=&limit=&offset=` | `mine`: signed in; `pending`: `track.review` |
| POST | `/api/tracks` `{title, hex}` | `track.submit` |
| POST | `/api/tracks/<id>/approve`, `/reject` | `track.review` |
| DELETE | `/api/tracks/<id>` | `track.delete_any`, or own + `track.delete_own` |
| PUT / DELETE | `/api/tracks/<id>/rating` `{score: 1-5}` | `track.rate`, approved, not your own |
| GET | `/api/users?q=` | `user.manage_roles` |
| POST | `/api/users/<id>/roles` `{role, action: grant\|revoke, reason}` | `user.manage_roles` |
| GET | `/healthz` | – (checks the database) |

Every non-GET request must send `X-Requested-With: fetch` (CSRF guard).
