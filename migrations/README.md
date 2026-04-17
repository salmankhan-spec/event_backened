Yoyo migrations live in this folder.

Apply migrations (from `backened/`):

`DATABASE_URL=postgresql://event_user:event_pass@localhost:5432/event_platform yoyo apply --batch --database "$DATABASE_URL" migrations`
