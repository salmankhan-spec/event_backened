from __future__ import annotations

import base64
import hashlib
from yoyo import step

__depends__ = {"0001_initial"}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _hash_password(password: str, *, salt: bytes, iterations: int = 120_000) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    return f"pbkdf2_sha256${int(iterations)}${_b64url_encode(salt)}${_b64url_encode(dk)}"


# Default seeded super-admin credentials (force change via first_login=true)
SEED_USER_ID = "00000000-0000-0000-0000-000000000001"
SEED_EMAIL = "admin@local"
SEED_PASSWORD = "admin12345"
SEED_SALT = b"event-seed-salt1"  # 16 bytes, deterministic
SEED_PASSWORD_HASH = _hash_password(SEED_PASSWORD, salt=SEED_SALT)


steps = [
    step(
        f"""
        CREATE TABLE IF NOT EXISTS users (
          id uuid PRIMARY KEY,
          role varchar(32) NOT NULL,
          email varchar(320) NOT NULL UNIQUE,
          name varchar(200) NULL,
          password_hash varchar(256) NULL,
          first_login boolean NOT NULL DEFAULT false,
          is_active boolean NOT NULL DEFAULT true,
          created_by_id uuid NULL REFERENCES users(id) ON DELETE SET NULL,
          created_at timestamptz NOT NULL DEFAULT (now() at time zone 'utc')
        );

        CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);
        CREATE INDEX IF NOT EXISTS ix_users_email ON users(email);

        CREATE TABLE IF NOT EXISTS login_otps (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          otp_hash varchar(64) NOT NULL,
          expires_at timestamptz NOT NULL,
          consumed_at timestamptz NULL,
          created_at timestamptz NOT NULL DEFAULT (now() at time zone 'utc')
        );

        CREATE INDEX IF NOT EXISTS ix_login_otps_user_id ON login_otps(user_id);
        CREATE INDEX IF NOT EXISTS ix_login_otps_created_at ON login_otps(created_at);

        ALTER TABLE events ADD COLUMN IF NOT EXISTS organizer_id uuid NULL REFERENCES users(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_events_organizer_id ON events(organizer_id);

        INSERT INTO users (id, role, email, name, password_hash, first_login, is_active)
        SELECT '{SEED_USER_ID}'::uuid, 'super_admin', '{SEED_EMAIL}', 'Super Admin', '{SEED_PASSWORD_HASH}', true, true
        WHERE NOT EXISTS (SELECT 1 FROM users WHERE role = 'super_admin');
        """,
        """
        ALTER TABLE events DROP COLUMN IF EXISTS organizer_id;
        DROP TABLE IF EXISTS login_otps;
        DROP TABLE IF EXISTS users;
        """,
    )
]
