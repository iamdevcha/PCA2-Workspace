#!/usr/bin/env bash
# Run pca-backend-v2 and pca-frontend-v2 together for local development,
# with local sign-in (both READMEs, "Run locally").
#
#   ./dev.sh                 backend on :3002 (+ Postgres and Mailpit in Docker), frontend on :3001
#   ./dev.sh --fixtures      same, but every frontend module reads the in-memory fixtures
#   ./dev.sh --setup-db      (re)create the local database first (DROPS local pca_backend)
#   ./dev.sh --backend       backend only
#   ./dev.sh --frontend      frontend only
#
# Sign in at http://localhost:3001/login as admin@local.example.com (or sales@,
# production@, employee@) with LOCAL_AUTH_PASSWORD from pca-backend-v2/.env.
# Use Chrome or Firefox: Safari drops the session cookies on http://localhost.
#
# Ports can be changed with BACKEND_PORT / FRONTEND_PORT. Ctrl+C stops everything
# (Postgres and Mailpit keep running; stop them with `docker compose down` in pca-backend-v2).

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT/pca-backend-v2"
FRONTEND_DIR="$ROOT/pca-frontend-v2"
BACKEND_PORT="${BACKEND_PORT:-3002}"
FRONTEND_PORT="${FRONTEND_PORT:-3001}"
BACKEND_ORIGIN="http://localhost:$BACKEND_PORT"
FRONTEND_ORIGIN="http://localhost:$FRONTEND_PORT"
MIGRATOR_URL="postgresql://pca_migrator:pca_migrator_local@localhost:5432/pca_backend?schema=public"

RUN_BACKEND=1
RUN_FRONTEND=1
FIXTURES=0
SETUP_DB=0

for arg in "$@"; do
  case "$arg" in
    --backend)  RUN_FRONTEND=0 ;;
    --frontend) RUN_BACKEND=0 ;;
    --fixtures) FIXTURES=1 ;;
    --setup-db) SETUP_DB=1 ;;
    -h|--help)  sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)" >&2; exit 1 ;;
  esac
done

blue=$'\033[34m'; magenta=$'\033[35m'; yellow=$'\033[33m'; red=$'\033[31m'; reset=$'\033[0m'
info() { echo "${yellow}[dev]${reset} $*"; }
fail() { echo "${red}[dev]${reset} $*" >&2; exit 1; }

# Prefix every line of a command's output, flushing as it goes.
prefix() { awk -v p="$1" '{ print p " " $0; fflush() }'; }

port_free() { ! lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

# Stop whatever listens on a port (usually a leftover run of this script),
# plus its parent watchers from this workspace (nest --watch, next dev) so
# they can't respawn it. TERM first, KILL after 5s.
free_port() {
  local port="$1" pids pid ppid all=()
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  [ -n "$pids" ] || return 0
  for pid in $pids; do
    all+=("$pid")
    ppid="$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')"
    while [ -n "$ppid" ] && [ "$ppid" -gt 1 ] && ps -o command= -p "$ppid" 2>/dev/null | grep -qF "$ROOT"; do
      all+=("$ppid")
      ppid="$(ps -o ppid= -p "$ppid" 2>/dev/null | tr -d ' ')"
    done
  done
  info "Port $port is in use; stopping PID(s) ${all[*]}"
  kill "${all[@]}" 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do port_free "$port" && return 0; sleep 0.5; done
  kill -9 "${all[@]}" 2>/dev/null || true
  sleep 0.5
  port_free "$port"
}

# Value of KEY in an env file (last one wins, quotes stripped), or empty.
env_value() { grep -E "^$2=" "$1" 2>/dev/null | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/' || true; }

# --- checks -----------------------------------------------------------------

command -v node >/dev/null || fail "Node isn't installed. Install Node 24 (nvm install 24)."
node_major="$(node -p 'process.versions.node.split(".")[0]')"
[ "$node_major" = "24" ] || info "Node $node_major found; both repos expect Node 24 (nvm use 24)."

if [ "$RUN_BACKEND" = 1 ]; then
  env_file="$BACKEND_DIR/.env"
  [ -d "$BACKEND_DIR" ] || fail "Missing $BACKEND_DIR"
  [ -f "$env_file" ] || fail "Missing pca-backend-v2/.env. In pca-backend-v2: cp .env.example .env, then add LOCAL_AUTH_KEY (README step 1.2)."
  [ "$(env_value "$env_file" AUTH_MODE)" = "local" ] \
    || fail "pca-backend-v2/.env needs AUTH_MODE=local (see .env.example)."
  [ -n "$(env_value "$env_file" LOCAL_AUTH_KEY)" ] \
    || fail "pca-backend-v2/.env has no LOCAL_AUTH_KEY. Run in pca-backend-v2: echo \"LOCAL_AUTH_KEY=\$(openssl rand -base64 32)\" >> .env"
  [ -d "$BACKEND_DIR/node_modules" ] || { info "Installing backend dependencies"; (cd "$BACKEND_DIR" && npm ci); }
  docker info >/dev/null 2>&1 || fail "Docker isn't running. Start Docker Desktop."
  free_port "$BACKEND_PORT" || fail "Couldn't free port $BACKEND_PORT (set BACKEND_PORT=...)."
fi

if [ "$RUN_FRONTEND" = 1 ]; then
  [ -d "$FRONTEND_DIR" ] || fail "Missing $FRONTEND_DIR"
  [ -d "$FRONTEND_DIR/node_modules" ] || { info "Installing frontend dependencies"; (cd "$FRONTEND_DIR" && npm ci); }
  if [ "$FIXTURES" = 0 ] && [ ! -f "$FRONTEND_DIR/.env.local" ]; then
    info "Creating pca-frontend-v2/.env.local from .env.example"
    cp "$FRONTEND_DIR/.env.example" "$FRONTEND_DIR/.env.local"
  fi
  free_port "$FRONTEND_PORT" || fail "Couldn't free port $FRONTEND_PORT (set FRONTEND_PORT=...)."
fi

# --- backend database -------------------------------------------------------

if [ "$RUN_BACKEND" = 1 ]; then
  cd "$BACKEND_DIR"
  # Mailpit is only in docker-compose.yml on branches that include PRP-348.
  if docker compose config --services 2>/dev/null | grep -qx mailpit; then
    info "Starting Postgres and Mailpit (Docker)"
    docker compose up -d --wait postgres mailpit
  else
    info "Starting Postgres (Docker); this branch has no Mailpit service, so local email won't be caught"
    docker compose up -d --wait postgres
  fi

  if [ "$SETUP_DB" = 1 ]; then
    info "Recreating the local pca_backend database"
    npm run db:setup:local
  elif ! docker compose exec -T postgres psql -U postgres -d pca_backend -tAc \
        "select 1 from public._prisma_migrations limit 1" >/dev/null 2>&1; then
    fail "The local database isn't set up yet. Run: ./dev.sh --setup-db"
  else
    info "Applying any new migrations"
    DATABASE_URL="$MIGRATOR_URL" npx prisma migrate deploy | prefix "${blue}[backend]${reset}"
  fi

  [ -d src/generated/prisma ] || { info "Generating the Prisma client"; npm run prisma:generate; }

  # Safe to repeat: leaves existing data alone (result=unchanged).
  info "Adding the local organization and users"
  npm run --silent db:seed:local | prefix "${blue}[backend]${reset}"
  cd "$ROOT"
fi

# --- run --------------------------------------------------------------------

# Ctrl+C or either app exiting stops the rest.
cleanup() {
  trap - INT TERM EXIT
  echo; info "Stopping"
  kill 0 2>/dev/null || true
}
trap cleanup INT TERM EXIT

if [ "$RUN_BACKEND" = 1 ]; then
  info "Backend  → $BACKEND_ORIGIN/api/v2  (Swagger: /docs)"
  (
    cd "$BACKEND_DIR"
    # Shell values win over .env, so the origins always match the ports used here.
    PORT="$BACKEND_PORT" \
    NODE_ENV=development \
    AUTH_MODE=local \
    ALLOWED_ORIGINS="$FRONTEND_ORIGIN" \
    APP_BASE_URL="$FRONTEND_ORIGIN" \
      npm run start:dev 2>&1 | prefix "${blue}[backend]${reset}"
  ) &
fi

if [ "$RUN_FRONTEND" = 1 ]; then
  frontend_env=(PORT="$FRONTEND_PORT" SITE_URL="$FRONTEND_ORIGIN" AUTH_BACKEND_ORIGIN="$BACKEND_ORIGIN")
  if [ "$FIXTURES" = 1 ]; then
    info "Frontend uses fixtures for every module"
    for ds in IDENTITY CUSTOMERS PRODUCTS CATALOG VENDORS ARTWORK ORGANIZATION_PROFILE \
              PRICING SALES_SETTINGS MATERIALS QUOTES ORDERS INVOICES EXPENSES PAYMENTS; do
      frontend_env+=("${ds}_DATA_SOURCE=fixtures")
    done
  fi
  info "Frontend → $FRONTEND_ORIGIN/login"
  (
    cd "$FRONTEND_DIR"
    env "${frontend_env[@]}" npm run dev 2>&1 | prefix "${magenta}[frontend]${reset}"
  ) &
fi

# Exit (and stop the other one) as soon as either app stops.
wait -n 2>/dev/null || wait
