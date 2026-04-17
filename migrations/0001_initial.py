from yoyo import step

__depends__ = {}

steps = [
    step(
        """
        CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

        CREATE TABLE IF NOT EXISTS events (
          id uuid PRIMARY KEY,
          title varchar(200) NOT NULL,
          description text NULL,
          location varchar(200) NULL,
          starts_at timestamptz NULL,
          ends_at timestamptz NULL,
          is_closed boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT (now() at time zone 'utc')
        );

        CREATE TABLE IF NOT EXISTS attendees (
          id uuid PRIMARY KEY,
          event_id uuid NOT NULL REFERENCES events(id) ON DELETE CASCADE,
          name varchar(200) NOT NULL,
          email varchar(320) NOT NULL,
          phone varchar(50) NULL,
          organization varchar(200) NULL,
          token varchar(64) NOT NULL,
          checked_in_at timestamptz NULL,
          checked_out_at timestamptz NULL,
          certificate_sent_at timestamptz NULL,
          created_at timestamptz NOT NULL DEFAULT (now() at time zone 'utc')
        );

        CREATE UNIQUE INDEX IF NOT EXISTS uq_attendees_event_email ON attendees(event_id, email);
        CREATE UNIQUE INDEX IF NOT EXISTS uq_attendees_token ON attendees(token);
        CREATE INDEX IF NOT EXISTS ix_attendees_event_id ON attendees(event_id);

        CREATE TABLE IF NOT EXISTS certificate_templates (
          id uuid PRIMARY KEY,
          event_id uuid NOT NULL UNIQUE REFERENCES events(id) ON DELETE CASCADE,
          title varchar(200) NOT NULL DEFAULT 'Certificate of Participation',
          body text NOT NULL DEFAULT 'This is to certify that {name} attended {event_title} on {date}.',
          issuer_name varchar(200) NULL,
          background_hex varchar(7) NOT NULL DEFAULT '#FFFFFF',
          logo_url text NULL,
          signature_url text NULL,
          updated_at timestamptz NOT NULL DEFAULT (now() at time zone 'utc')
        );
        """,
        """
        DROP TABLE IF EXISTS certificate_templates;
        DROP TABLE IF EXISTS attendees;
        DROP TABLE IF EXISTS events;
        """,
    )
]

