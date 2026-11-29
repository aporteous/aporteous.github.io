-- Runs once when the Postgres volume is first created. Migrations also ensure these.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
