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

## Admin auth

Admin endpoints require header `X-API-Key` matching `ADMIN_API_KEY`.
