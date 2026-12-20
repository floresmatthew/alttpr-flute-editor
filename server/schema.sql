-- Flute tune library schema (PostgreSQL). The app creates these tables and seeds roles
-- and permissions on first start; this file is for reference and manual setup.

CREATE TABLE permissions (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	description TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);

CREATE TABLE roles (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	description TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);

CREATE TABLE users (
	id SERIAL NOT NULL, 
	discord_id BIGINT NOT NULL, 
	display_name TEXT NOT NULL, 
	username TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (discord_id)
);

CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE role_audit (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	role_id INTEGER NOT NULL, 
	action TEXT NOT NULL, 
	actor_id INTEGER, 
	reason TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT role_audit_action CHECK (action IN ('grant','revoke')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(role_id) REFERENCES roles (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_role_audit_user ON role_audit (user_id, created_at);

CREATE TABLE role_permissions (
	role_id INTEGER NOT NULL, 
	permission_id INTEGER NOT NULL, 
	PRIMARY KEY (role_id, permission_id), 
	FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE, 
	FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE CASCADE
);

CREATE TABLE tracks (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	title VARCHAR(60) NOT NULL, 
	hex TEXT NOT NULL, 
	byte_len SMALLINT NOT NULL, 
	status TEXT NOT NULL, 
	reviewed_by INTEGER, 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	rating_sum INTEGER NOT NULL, 
	rating_count INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT tracks_byte_len CHECK (byte_len BETWEEN 4 AND 45), 
	CONSTRAINT tracks_status CHECK (status IN ('pending','approved','rejected')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (hex), 
	FOREIGN KEY(reviewed_by) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_tracks_status_created ON tracks (status, created_at);
CREATE INDEX ix_tracks_user ON tracks (user_id);

CREATE TABLE user_roles (
	user_id INTEGER NOT NULL, 
	role_id INTEGER NOT NULL, 
	granted_by INTEGER, 
	granted_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (user_id, role_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE, 
	FOREIGN KEY(granted_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE ratings (
	user_id INTEGER NOT NULL, 
	track_id INTEGER NOT NULL, 
	score SMALLINT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (user_id, track_id), 
	CONSTRAINT ratings_score CHECK (score BETWEEN 1 AND 5), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(track_id) REFERENCES tracks (id) ON DELETE CASCADE
);
CREATE INDEX ix_ratings_track ON ratings (track_id);

-- Seed data
INSERT INTO permissions (name, description) VALUES
  ('track.submit', 'Submit a track for review'),
  ('track.rate', 'Rate approved tracks'),
  ('track.delete_own', 'Delete own tracks'),
  ('track.review', 'Approve or reject tracks'),
  ('track.delete_any', 'Delete any track'),
  ('user.manage_roles', 'Grant and revoke roles'),
  ('track.edit_own', 'Edit the title and notes of own tracks'),
  ('track.edit_any', 'Edit the title and notes of any track');
INSERT INTO roles (name, description) VALUES
  ('member', 'Default for anyone who signs in'),
  ('moderator', 'Reviews submissions'),
  ('admin', 'Manages roles');
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM roles r JOIN permissions p ON
  (r.name = 'member' AND p.name IN ('track.submit', 'track.rate', 'track.delete_own', 'track.edit_own')) OR
  (r.name = 'moderator' AND p.name IN ('track.submit', 'track.rate', 'track.delete_own', 'track.edit_own', 'track.review', 'track.delete_any')) OR
  (r.name = 'admin');
