#!/bin/sh
set -eu
install -d -o postgres -g postgres -m 0700 /run/schedora-postgres
install -o postgres -g postgres -m 0600 /run/secrets/postgres_private_key \
    /run/schedora-postgres/server.key
install -o postgres -g postgres -m 0644 /run/secrets/postgres_certificate \
    /run/schedora-postgres/server.crt
exec docker-entrypoint.sh postgres -c ssl=on \
  -c ssl_cert_file=/run/schedora-postgres/server.crt \
  -c ssl_key_file=/run/schedora-postgres/server.key \
  -c hba_file=/etc/schedora/pg_hba.conf -c password_encryption=scram-sha-256
