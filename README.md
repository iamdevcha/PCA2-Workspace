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
- Email goes to [Mailpit](https://mailpit.axllent.org) locally, not SES: open http://localhost:8025 to see every message the backend sends. It needs `EMAIL_SMTP_URL=smtp://localhost:1025` and `EMAIL_RECIPIENTS_UNRESTRICTED=true` in `pca-backend-v2/.env` (both are in `.env.example`). `dev.sh` starts Mailpit alongside Postgres.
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

## Opening pull requests

`./pr` opens a PR from the current branch into `staging` in each repo that has commits `staging` doesn't. It pushes the branch, then writes the title and description with the `claude` CLI from the commits and diff (`type(PRP-123): summary`, then What / Why / How to test). When both repos get a PR, each one links to the other.

| Command | What it does |
| --- | --- |
| `./pr` | Push the branch and open a PR into `staging` in both repos |
| `./pr --dry-run` (`-n`) | Preview the title and description; nothing is pushed or opened |
| `./pr --edit` (`-e`) | Review and edit the title and description in `$EDITOR` before opening (empty the file to cancel) |
| `./pr backend` (`be`, `b`) | `pca-backend-v2` only |
| `./pr frontend` (`fe`, `f`) | `pca-frontend-v2` only |
| `./pr --draft` (`-d`) | Open as a draft PR |
| `./pr --no-ai` | Build the description from the commit messages, without Claude |
| `./pr --base main` | Target another branch instead of `staging` |
| `./pr --help` | Show usage |

Options combine, e.g. `./pr backend --draft --edit`.

Typical flow:

```bash
./g checkout -b PRP-123   # branch from latest staging in both repos
# ...commit your work...
./pr --dry-run            # check the generated title and description
./pr                      # open the PR(s)
```

Notes:

- A repo gets no PR when you're on `staging`/`main`, the branch has no commits of its own (merge commits don't count), or its commits change nothing compared with `staging`. So if only the backend has commits, only a backend PR is opened.
- Uncommitted changes aren't included; `./pr` lists them as a warning.
- If a PR is already open for the branch, `./pr` just pushes and prints its link.
- Needs `gh` signed in (`gh auth login`). Without the `claude` CLI it falls back to `--no-ai`.

## Checking review comments

`./pr --check <PR link>` goes through the review comments on a PR that still need an answer and, for each one, has Claude decide whether it's valid:

- **Valid**: Claude makes the change (smallest fix that satisfies the comment, plus a test that would fail without it) and drafts a reply saying what changed.
- **Not valid**: the premise is wrong, it's already handled, or the change would cause a regression. Nothing changes; the reply explains why in plain words, with a concrete example of what would break.
- **Partly valid**, **already addressed** or **needs discussion** are handled the same way: change what's right, and explain or ask about the rest.

After the changes, the script runs the repo's checks itself: lint, format and build and unit tests for the backend (plus any database test that was added or changed); lint, typecheck and unit tests for the frontend. A check that fails because of the change goes back to Claude to fix (twice at most). A check that also fails without the change is reported but doesn't block.

You then see every verdict, the reply, the diff and the commit message, and choose **yes** (commit, push, post the replies), **edit** (change the replies in `$EDITOR` first) or **no** (keep the changes locally, post nothing). Replies to fixed comments end with the commit link and the checks that passed.

```bash
./pr --check https://github.com/Entvas/pca-backend-v2/pull/210
```

| Command | What it does |
| --- | --- |
| `./pr --check <link>` (`-c`) | Check the comments, make the valid changes, test, then ask before committing and posting |
| `./pr --check <link> --dry-run` (`-n`) | Only judge the comments and draft replies; no files change, nothing is posted |
| `./pr --check <link> --yes` (`-y`) | Don't ask; commit, push and post when the checks pass |
| `./pr --check <link> --full` | Also run the slow suites: backend database + e2e tests (needs Docker), frontend build + unused-code check |

Notes:

- Which comments count: unresolved inline threads where you didn't reply last, review summaries, and PR comments from people (bot comments such as deploy previews are skipped). Replies carry a hidden marker, so the same comment isn't answered twice.
- The repo must have no uncommitted changes. If you're not on the PR's branch, it's checked out (`gh pr checkout`) and fast-forwarded to the remote.
- Nothing leaves your machine if a check still fails: the changes stay in the repo for you to look at.
- Draft replies are saved in `.pr-check/<repo>-<number>-replies.md`, and the full Claude and check output in `.pr-check/<repo>-<number>.log`.
- Claude can only read the code, edit files in that repo and run its lint/test/build commands. It can't commit, push, switch branches, run migrations or call GitHub; the script does the commit, push and posting after you say yes.
