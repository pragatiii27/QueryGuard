#!/bin/sh
# Start command of the hosted version. See docs/DEPLOY.md.
set -eu
cd /srv/backend

# Render tells us our own address. Only that website may use the login.
export CORS_ORIGINS="${CORS_ORIGINS:-$RENDER_EXTERNAL_URL}"

python -m app.devtools.setup --keep-demo

# The API runs without the admin and owner passwords. One process only: questions are
# answered in its background.
unset POSTGRES_PASSWORD OWNER_DB_PASSWORD DEMO_OWNER_DB_PASSWORD
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips '*' --no-server-header --no-access-log
