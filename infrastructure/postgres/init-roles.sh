#!/bin/sh
set -eu

# Create non-owner, non-superuser application role for PostgreSQL RLS enforcement (SEC-02/SEC-03).
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
  DO \$\$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${POSTGRES_APP_USER:-freightops_app}') THEN
      CREATE ROLE ${POSTGRES_APP_USER:-freightops_app}
        LOGIN
        PASSWORD '${POSTGRES_APP_PASSWORD:-local_synthetic_pw}'
        NOSUPERUSER
        NOCREATEDB
        NOCREATEROLE
        NOINHERIT
        NOBYPASSRLS;
    END IF;
  END
  \$\$;
  GRANT CONNECT ON DATABASE ${POSTGRES_DB:-freightops} TO ${POSTGRES_APP_USER:-freightops_app};
  GRANT USAGE ON SCHEMA public TO ${POSTGRES_APP_USER:-freightops_app};
EOSQL
