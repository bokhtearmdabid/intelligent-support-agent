#!/bin/bash
# শুধু প্রথমবার (ফাঁকা data-ডিরেক্টরিতে) একবার চলে
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
     -v dbuser="$DB_USER" -v dbname="$DB_NAME" -v dbpass="$DB_PASSWORD" <<'EOSQL'
CREATE ROLE :"dbuser" LOGIN PASSWORD :'dbpass';
CREATE DATABASE :"dbname" OWNER :"dbuser";
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$DB_NAME" \
     -c "CREATE EXTENSION IF NOT EXISTS vector;"