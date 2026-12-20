#!/usr/bin/env sh
set -eu
if [ "$#" -ne 1 ]; then
  echo "Usage: sh scripts/db-revision.sh \"revision message\"" >&2
  exit 2
fi
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
docker compose --env-file .env -f infra/docker-compose.yml exec api alembic revision --autogenerate -m "$1"
