-- Roles for the shopfront sandbox (idempotent; also applied by `nightshift sandbox reset --apply`).
--   app                 — what the api and worker use. NOT a superuser, so it cannot take the reserved slots.
--   nightshift_monitor  — what NIGHTSHIFT measures with: read-only stats + reserved connection slots, so the
--                         on-call agent can still see inside Postgres when the app has exhausted it.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app') THEN
    CREATE ROLE app LOGIN PASSWORD 'app';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'nightshift_monitor') THEN
    CREATE ROLE nightshift_monitor LOGIN PASSWORD 'monitor';
  END IF;
END $$;
GRANT pg_read_all_stats, pg_use_reserved_connections TO nightshift_monitor;
GRANT ALL ON SCHEMA public TO app;
CREATE TABLE IF NOT EXISTS orders (id SERIAL PRIMARY KEY, status TEXT NOT NULL, amount_cents INT NOT NULL,
                                   created_at TIMESTAMPTZ DEFAULT now());
ALTER TABLE orders OWNER TO app;
ALTER SEQUENCE orders_id_seq OWNER TO app;
GRANT SELECT ON orders TO nightshift_monitor;
ALTER DEFAULT PRIVILEGES FOR ROLE app IN SCHEMA public GRANT SELECT ON TABLES TO nightshift_monitor;
