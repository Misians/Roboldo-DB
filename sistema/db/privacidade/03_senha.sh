#!/bin/bash
# Define a senha do papel da API a partir do ambiente (não fica no SQL versionado).
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -c "ALTER ROLE api_privacidade PASSWORD '${SENHA_API_PRIVACIDADE}';"
