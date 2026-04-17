# Backend (FastAPI)

## Quick start (local)

1) Create env file:

`cp .env.example .env`

2) Setup Postgres

Default credentials (can change in `.env`):

- host: `localhost`
- port: `5432`
- user: `event_user`
- password: `event_pass`
- db: `event_platform`

Create DB manually (psql):

`CREATE USER event_user WITH PASSWORD 'event_pass';`

`CREATE DATABASE event_platform OWNER event_user;`

3) Apply DB migrations:

`DATABASE_URL=postgresql://event_user:event_pass@localhost:5432/event_platform yoyo apply --batch --database "$DATABASE_URL" migrations`

4) Run API:

`uvicorn app.main:app --reload`

## Auth

### Seeded Super Admin (via migration)

- email: `admin@local`
- password: `admin12345`
- first login: `first_login=true` (change password after login)

### Super Admin

- Login: `POST /auth/superadmin/login`
- Change password: `POST /auth/superadmin/change-password` (Bearer token required)
- Create organizers: `POST /admin/organizers`

### Organizer

- Request OTP: `POST /auth/organizer/request-otp`
- Verify OTP: `POST /auth/organizer/verify-otp`

## Backwards compatibility

Older clients can still use `POST /auth/login` (treated as super-admin login with username=email).
