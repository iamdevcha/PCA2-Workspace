---
inclusion: always
---

# Tech Steering (PCA V2 workspace)

> The cross-repo stack and the rules that bind the two apps together.
> Approved 26 Nov 2026; generated from both repos.
>
> Each repo's own rules are authoritative for work inside it:
> - Backend: `pca-backend-v2/.kiro/steering/tech.md`, `docs/api-conventions.md`,
>   `docs/database-conventions.md`
> - Frontend: `pca-frontend-v2/docs/architecture.md` (layers, import rules, kits)

## Stack

| | Frontend (`pca-frontend-v2`) | Backend (`pca-backend-v2`) |
|---|---|---|
| Runtime | Node 24 (`.nvmrc`) | Node 24 |
| Framework | Next.js 16 App Router, React 19 | NestJS 11 (Express) |
| Language | TypeScript 5, strict + `noUncheckedIndexedAccess` | TypeScript 5.9 |
| Data | Server-side adapters to `/api/v2`, or fixtures | Prisma 7, PostgreSQL 17 (Aurora) |
| UI / validation | Tailwind v4, Radix, react-hook-form + zod | class-validator DTOs |
| Tests | Vitest + Testing Library, Playwright | Jest 30, Supertest, real-PG suites |
| Hosting | AWS Amplify | AWS ECS Fargate, `us-east-1` |
| IaC | Terraform (`infra/`) | Terraform 1.14.3 (`infra/`) |
| CI/CD | GitHub Actions | GitHub Actions (OIDC, no long-lived keys) |

Shared services: Cognito (sign-in), S3 (presigned uploads), SES (emails), Stripe (Checkout
+ webhook at `/api/v2/webhooks/stripe`).

## Architecture patterns

- **Backend-for-frontend.** Pages call feature loaders and server actions; those call
  `src/server/api/*` adapters, which call `/api/v2`. The browser only talks to the
  frontend origin (plus the S3 upload PUT).
- **Contract-first.** The backend's `openapi/api-v2.json` is the contract, versioned
  (semver). Apply Release publishes it as an artifact; the frontend pulls its subsets with
  `npm run sync:api-contract` into `src/server/api/__fixtures__/`.
- **Two data sources per frontend module.** Every module reads fixtures or the API,
  switched by its `*_DATA_SOURCE` env var (`src/server/env.ts`, wired in
  `src/server/services.ts`). Fixtures must behave like the API (paging, errors, History).
- **Shared command semantics.** Writes send `requestId`; updates send `expectedVersion`;
  the frontend handles 409 `STALE_VERSION`, `REQUEST_REPLAYED_WITH_CHANGES` and `IN_USE`.
- **Server owns the figures.** Totals, balances, aging and sales figures are computed by
  the backend; the frontend shows them, never recomputes them.
- **Mirrored registries.** Some frontend tables mirror a backend registry and must change
  together, e.g. `HISTORY_SOURCES` ↔ `RECORD_HISTORY_REGISTRY`, `lib/merge-fields.ts` ↔
  the backend's merge-field rules.

## Standards

- **Errors**: one body, `ApiErrorResponseDto` (`statusCode`, `code`, `message`,
  `correlationId`, `reason`, `details[]`); the frontend maps it through its one error path.
- **Dates**: calendar days stay `YYYY-MM-DD` strings end to end. Shown dates and times go
  through the frontend's `lib/dates.ts` formatters in the company's Date Format.
- **Money / sizes**: backend formats money via `src/contracts/money.ts`; sizes are stored in
  mm and shown via `lib/measurement-units.ts`.
- **Security**: permission per route (`@RequirePermission`) on the backend; the frontend
  hides what a member can't use but never relies on hiding for access control. Public
  token-link pages are never indexed and send no referrer.
- **Secrets**: never in `.env` files, docs, chat or commits. Never run anything against AWS
  or staging from a laptop.

## Constraints

- Both repos work from `staging` and open PRs against `staging`. Backend PRs merge with a
  merge commit, never squash. [NEEDS INPUT: frontend merge style]
- A contract change bumps the OpenAPI version and is noted in the backend README.
- A new frontend env var is set on Amplify through Terraform before the PR merges
  (`pca-frontend-v2/infra/runbooks/amplify-apply.md`).
- Locally the frontend runs on fixtures only; it can't sign in against a local backend
  (needs https origins and real Cognito). End-to-end against the real API means staging.

## Cross-repo change order

For a feature that changes the API and the screens:

1. Backend: endpoint + DTOs + migration, OpenAPI regenerated (`npm run generate:api-v2`),
   version bumped, tests green, merged to `staging`, released.
2. Frontend: `npm run sync:api-contract`, then the adapter in `src/server/api/`, the
   fixtures in `src/server/fixtures/`, the feature in `src/features/<x>/`, tests.
3. Infra: any new `*_DATA_SOURCE` or env var set through Terraform before the frontend
   merge.

The frontend must not ship against a contract the backend hasn't released.

## Verification commands

```bash
# Backend (in pca-backend-v2)
npm test && npm run lint && npm run format:check && npm run build
npm run test:e2e
npm run test:database           # needs Docker + host psql

# Frontend (in pca-frontend-v2)
npm test && npm run typecheck && npm run lint && npm run lint:unused
npm run test:e2e                # needs Google Chrome
```

Infra drift check (read-only, operator only): see each repo's runbooks.
[NEEDS INPUT: the frontend's Terraform drift-check command]

## Validation zones (human sign-off required)

[NEEDS INPUT: confirm or edit this proposed list]
- Authentication, sessions, CSRF/origin and the frontend's auth BFF routes
- Permissions and tenant isolation (RLS, roles, grants)
- Payments and money: Stripe, payments, payment requests, invoices, the pay page
- Public token-link routes and pages (approval, pay, invoice view)
- Data migrations, especially ones that rewrite data or need maintenance mode
- Breaking API contract changes
- Infrastructure, release roles and CI workflows in either repo
