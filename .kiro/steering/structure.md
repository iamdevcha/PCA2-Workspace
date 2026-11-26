---
inclusion: always
---

# Structure Steering (PCA V2 workspace)

> Where things live across the two repos and how a feature maps from API to screen.
> Approved 26 Nov 2026; generated from both repos.
> Repo-level layout: `pca-backend-v2/.kiro/steering/structure.md` and
> `pca-frontend-v2/docs/architecture.md`.

## Directory layout

```
PCA V2/                          # workspace folder (not a git repo)
├── .kiro/
│   ├── steering/                # this file + product.md, tech.md (cross-repo)
│   └── specs/<feature>/         # specs that span both repos
├── pca-backend-v2/              # github.com/Entvas/pca-backend-v2
│   ├── src/<domain>/            # one Nest module per domain
│   ├── prisma/                  # schema + migrations
│   ├── openapi/api-v2.json      # the API contract
│   ├── infra/                   # Terraform (ECS, Aurora, Cognito, ...)
│   └── .kiro/steering/, docs/specs/
└── pca-frontend-v2/             # github.com/Entvas/pca-frontend-v2
    ├── src/app/                 # routes only: (app), (auth), (print), (public), api
    ├── src/features/<x>/        # one business module per folder
    ├── src/components/          # legacy-ui, ui, shared, layout
    ├── src/lib/                 # pure shared helpers
    ├── src/server/              # api adapters, fixtures, env, services
    ├── e2e/                     # Playwright specs (incl. visual-*)
    ├── infra/                   # Terraform (Amplify)
    └── .kiro/specs/, docs/specs/
```

## Where specs go

- **Spans both repos** → `PCA V2/.kiro/specs/<feature>/`. Each task names its repo
  (`[backend]`, `[frontend]`, `[infra]`) and file paths relative to that repo.
- **One repo only** → that repo's `.kiro/specs/<feature>/`.
- Older specs in each repo's `docs/specs/` stay where they are.
- Name specs in kebab-case, prefixed with the Jira key when there is one
  (`prp-123-<slug>`).

[NEEDS INPUT: this folder isn't a git repo, so root specs and steering aren't
version-controlled or shared. Keep them local, or move them into a repo?]

## Naming conventions

- **Branches/commits** (both repos): `feature|fix|chore/prp-nnn-<slug>`, commit message
  prefixed with the PRP key.
- **Backend files**: kebab-case with a role suffix (`.controller.ts`, `.service.ts`, ...).
- **Frontend files**: kebab-case; tests beside the code as `<file>.test.ts(x)`; e2e as
  `e2e/<feature>.spec.ts`.
- **Permissions**: `<area>.<action>`, identical in both repos.
- **Data-source switches**: `<MODULE>_DATA_SOURCE`.

## Module map (backend ↔ frontend)

> When a feature ships, propose a new row for human approval; never append automatically.

| Feature | Backend module(s) | Frontend feature | Data source |
|---|---|---|---|
| Auth & sessions | `authentication` | `authentication` | (BFF `/api/v2/auth`) |
| Member, roles, maintenance | `iam`, `maintenance` | `identity`, `user-management`, `profile`, `maintenance` | `IDENTITY` |
| Customers | `customer-accounts`, `customer-sales` | `customers` | `CUSTOMERS` |
| Products | `products` | `products` | `PRODUCTS` |
| Settings lists | `catalog`, `reference-values` | `catalog-values` | `CATALOG` |
| Vendors & factories | `suppliers` | `suppliers` | `VENDORS` |
| Artwork | `artwork` | `artwork` | `ARTWORK` |
| Company profile | `organization-profile` | `company-profile` | `ORGANIZATION_PROFILE` |
| Pricing sheets & defaults | `pricing-sheets` | `pricing` | `PRICING` |
| Materials | `materials` | `materials` | `MATERIALS` |
| Sales settings | `sales-settings` | `sales-settings` | `SALES_SETTINGS` |
| Quotes & approval | `quotes` | `quotes`, `quote-approval`, `quote-approval-settings` | `QUOTES` |
| Orders | `sales-orders` | `orders` | `ORDERS` |
| Invoices | `finance` | `invoices` | `INVOICES` |
| Expenses | `expenses` | `expenses` | `EXPENSES` |
| Payments & pay page | `finance`, `stripe` | `payments`, `pay` | `PAYMENTS` |
| Files | `files` | (shared upload kit) | per module |
| History | `history`, `record-trail` | `lib/history.ts`, History panel | per module |
| QuickBooks Sync | none | `quickbooks-sync` (prototype) | fixtures only |

[NEEDS INPUT: confirm the mapping; inferred from both `src/` trees and READMEs.]

## Shared contracts

Exact shapes live in `pca-backend-v2/openapi/api-v2.json` and `docs/api-conventions.md`;
the frontend's copies are in `src/server/api/__fixtures__/api-v2.<subset>.json`.

- List: `{ data, total, page, pageSize, pages }`; append-only feeds use cursor paging.
- Error: `ApiErrorResponseDto`.
- Commands: `requestId` (UUID); updates `expectedVersion`; 409 codes `STALE_VERSION`,
  `REQUEST_REPLAYED_WITH_CHANGES`, `IN_USE`.
- Public routes: `/api/v2/public/{quote-approvals,payments,invoices}/{token}`; 410 →
  gone, 429 → too many attempts.
- A new backend path prefix the frontend needs means a new entry in the frontend's
  `scripts/sync-api-contract.mjs` `SUBSETS`.
