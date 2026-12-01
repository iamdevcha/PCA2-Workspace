# PCA V2

Workspace for PCA (Port City Apparel) v2. It holds two repos that run side by side:

| Repo | Stack | Local URL |
| --- | --- | --- |
| [`pca-backend-v2`](pca-backend-v2/README.md) | NestJS API + Postgres (Prisma) | http://localhost:3002/api/v2 (Swagger at `/docs`) |
| [`pca-frontend-v2`](pca-frontend-v2/README.md) | Next.js | http://localhost:3001 |

## Prerequisites

- Node 24 (`nvm install 24 && nvm use 24`)
- Docker Desktop, running (the backend's Postgres runs in Docker)
- `pca-backend-v2/.env` — create it with `cp .env.example .env` inside `pca-backend-v2`

Dependencies (`npm ci`) are installed automatically the first time you run `dev.sh`.

## Running both frontend and backend

First run, set up the local database:

```bash
./dev.sh --setup-db
```

After that:

```bash
./dev.sh
```

This starts Postgres, applies any new migrations, and runs both apps with prefixed, color-coded output. Press `Ctrl+C` to stop both apps.

### Options

| Command | What it does |
| --- | --- |
| `./dev.sh` | Backend on `:3002` (+ Postgres in Docker), frontend on `:3001` |
| `./dev.sh --fixtures` | Same, but every frontend module reads in-memory fixture data |
| `./dev.sh --setup-db` | (Re)create the local database first — **drops the local `pca_backend` database** |
| `./dev.sh --backend` | Backend only |
| `./dev.sh --frontend` | Frontend only |
| `./dev.sh --help` | Show usage |

Change ports with environment variables:

```bash
BACKEND_PORT=4001 FRONTEND_PORT=4000 ./dev.sh
```

### Notes

- Postgres keeps running after `Ctrl+C`. Stop it with `docker compose down` in `pca-backend-v2`.
- Sign-in doesn't work against the local backend (it needs https origins and real Cognito). With `api` data sources in `pca-frontend-v2/.env.local`, the frontend talks to whatever `AUTH_BACKEND_ORIGIN` points to. Use `--fixtures` to run the frontend on local fixture data instead.

## Git in both repos

`./g` runs the same git command in `pca-backend-v2` and `pca-frontend-v2`:

```bash
./g checkout -b PRP-123   # create PRP-123 from latest staging in both repos
./g checkout staging      # switch both back to staging
./g status                # status of both
./g pull                  # pull both
```

It exits non-zero if the command fails in either repo.
