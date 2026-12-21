# Flute tune library

The A Link to the Past flute SFX editor plus a community library: Discord sign-in,
moderated submissions, 1–5 star ratings and role-based permissions.

- Anyone can use the editor, copy hex or links, patch their own ROM (in the browser) and browse approved tunes.
- Signing in with Discord gives the `member` role: submit, rate, delete own tunes.
- `moderator` also approves, rejects and deletes any tune. `admin` also grants and revokes roles.
- Banning someone = revoking `member`. It stays revoked when they sign in again.

## Layers

The code is split into three layers. Each one calls only the layer below it.

| Layer | Folder | What it does | May not import |
|---|---|---|---|
| UI | `web/` | Flask routes, Jinja pages, forms, the JSON API, CSRF, security headers | `data`, `sqlalchemy` |
| Business | `services/` | Rules: who may do what, submission limits, ratings, roles, tune checks, IPS files | `web`, `flask` |
| Data | `data/` | Tables, the database connection, unit of work and repositories | `web`, `services`, `flask` |

Services return plain dicts and an `Actor` (the signed-in user's id, name, roles and permissions), never database rows. `tests/test_layers.py` reads the imports of every file and fails if a layer imports one it may not.

## Files

| Path | What it is |
|---|---|
| `app.py` | Builds the app: reads settings, creates the services, registers the web layer |
| `web/pages.py` | The HTML pages and their forms |
| `web/api.py` | The JSON API (used by the editor page) |
| `web/auth.py` | Discord sign-in, callback and sign-out |
| `web/security.py` | Current user, CSRF guard, security headers, error pages |
| `web/templates/` | Jinja templates. `base.html` holds the shared menu, `_ui.html` small shared pieces |
| `services/` | `auth.py`, `tracks.py`, `ratings.py`, `users.py`, `roles.py`, `health.py`, `tune.py` (tune rules, limits, ROM writes and IPS), `errors.py` |
| `data/` | `models.py` (tables and the role/permission seed data), `db.py` (runs the migrations at startup), `repositories.py` |
| `data/migrations/`, `alembic.ini` | Alembic migrations. The app upgrades the database to the newest one when it starts; to add one, run `alembic revision -m "what changes"` here and fill it in |
| `schema.sql` | The same schema as plain Postgres DDL, as of the newest migration (reference) |
| `static/` | `site.css`, `editor.css` and the JavaScript listed below |
| `Dockerfile` | Production image (gunicorn on port 8000, non-root) |
| `deploy/Dockerrun.aws.json` | Beanstalk file that points at your image in ECR |
| `tests/` | `pytest` suite: `test_app.py` (server), `test_layers.py`, `test_browser.py` (the editor in a real browser) |
| `tools/dev_server.py` | The site on your machine with test accounts and sample tunes, no Discord needed. Never deployed |

JavaScript is used only where it has to be: `editor.js` (the staff editor and Patch), `core.js` (byte format and sound), `editor-page.js` (share box, library bar, editing), `theme.js` (light/dark, loaded first) and `site.js` (theme button, Help menu, play and copy buttons). Every other page works without JavaScript.

## Pages

| Path | Who |
|---|---|
| `/` | Everyone. Editor, share box for new tunes, "New tunes" and "Top rated" lists, IPS patch for library tunes. `?t=<hex>` opens a tune |
| `/library` | Everyone. Search, sort, rate, delete, "My tunes" when signed in |
| `/review` | Moderators and admins. Pending and reviewed tabs |
| `/admin/users` | Admins. Search users, grant and revoke roles, audit log |
| `/about` | Everyone (Help menu) |
| `/hex-format.html` | Everyone (Help → Documentation) |
| `/tracks/<id>.ips` | Everyone. IPS patch of an approved tune (`?header=1` for headered ROMs) |

Every page uses the same menu. Review and Users show only to people who can use them, and the services check permissions on every action. The light/dark choice is saved in the browser (`flute-theme` in localStorage); with no saved choice the pages follow the system setting.

Forms post to `/submit`, `/tracks/<id>/rate`, `/tracks/<id>/delete`, `/review/<id>/approve|reject` and `/admin/users/roles`. Each form carries a CSRF token.

## One place for the tune rules

The limits (45 bytes for a travel tune, 21 with reverb, 64 for a weathervane tune, the pitch range) and everything Patch and IPS files write into a ROM (including the weathervane tune's echo) live in `services/tune.py`. Pages get the limits through `tune_rules` (and `core.js` reads them from the `tuneRules` block in `base.html`); Patch asks `/api/rom-patch` what to check and write. A test fails if the database check, `schema.sql` or the docs page disagree with `tune.py`.

Static files are linked with a hash of their contents (`asset('editor.js')` in templates gives `/static/editor.js?v=…`), so browsers can keep them for a year and still get the new file after a deploy.

## Run locally

The quick way, with test accounts (admin, alice, bob) and a few tunes:

```
pip install -r requirements.txt
python tools/dev_server.py            # http://127.0.0.1:8765/dev to sign in; --fresh to start over
```

With your own settings and real Discord sign-in:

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
pip install -r requirements-dev.txt
pytest -q                                   # SQLite
TEST_DATABASE_URL=postgresql://user:pw@localhost/flutetest pytest -q   # Postgres (wipes that database)
```

The browser tests use the Microsoft Edge installed on the machine. Set `FLUTE_BROWSER=chromium` to use Playwright's Chromium instead (after `playwright install chromium`). Without Playwright installed they are skipped.

## Docker

```
docker compose up -d --build    # build and start; run again after changes
docker compose logs -f          # follow the logs
docker compose down             # stop and remove the container
```

The container is named `flute-library`, is reached at http://localhost:8080 and restarts with Docker unless you stop it. Settings come from `.env`. To reach Postgres on the same computer, use `host.docker.internal` instead of `localhost` in `DATABASE_URL`.

Without Compose: `docker build -t flute-library .` then `docker run -d --name flute-library -p 8000:8000 --env-file .env --restart unless-stopped flute-library`.

### Deploy to Elastic Beanstalk

```
.\deploy\deploy.ps1            # add -Yes to skip the one question
```

It runs the tests, picks the next version (`v3`, `v4`, …), signs in to ECR, builds and pushes the image, updates `deploy/Dockerrun.aws.json` and `deploy/flute-eb.zip`, deploys, waits and checks `/healthz`. It needs the AWS CLI and Docker Desktop running; if the CLI is not signed in, the script opens the browser to sign in first (`aws sso login` for an SSO profile, otherwise `aws login`). Options: `-Environment <name>` if there is more than one environment, `-Platform linux/amd64` to override the ARM/Intel choice, `-SkipTests`.

AWS t4g servers are ARM. On an Intel/AMD machine build with
`docker buildx build --platform linux/arm64 -t flute-library .`

## API

| Method | Path | Needs |
|---|---|---|
| GET | `/api/me` (includes `pending_reviews` for reviewers) | – |
| GET | `/api/tracks?scope=approved\|mine\|pending\|reviewed&sort=new\|top\|most\|old&q=&limit=&offset=` | `mine`: signed in; `pending`, `reviewed`: `track.review` |
| GET | `/api/tracks/lookup?hex=` | – (an unapproved tune shows details only to its author and reviewers) |
| GET | `/api/rom-patch?hex=` (what Patch checks and writes; offsets for an unheadered ROM) | – |
| POST | `/api/tracks` `{title, hex}` | `track.submit` |
| POST | `/api/tracks/<id>/approve`, `/reject` | `track.review` |
| DELETE | `/api/tracks/<id>` | `track.delete_any`, or own + `track.delete_own` |
| PUT / DELETE | `/api/tracks/<id>/rating` `{score: 1-5}` | `track.rate`, approved, not your own |
| GET | `/api/users?q=` (includes tune count and last sign-in) | `user.manage_roles` |
| GET | `/api/audit?limit=&offset=` | `user.manage_roles` |
| POST | `/api/users/<id>/roles` `{role, action: grant\|revoke, reason}` | `user.manage_roles` |
| GET | `/healthz` | – (checks the database) |

Every non-GET API request must send `X-Requested-With: fetch` (CSRF guard). Forms send a `csrf_token` field instead.
