---
inclusion: always
---

# Product Steering (PCA V2 workspace)

> Why PCA v2 exists, who it serves, and where its boundaries are, across both repos.
> Approved 26 Nov 2026; generated from both repos.
> Repo-level detail: `pca-backend-v2/.kiro/steering/product.md`.

## Purpose

PCA (Port City Apparel) v2 is the rebuild of the company's business system: a Next.js
frontend (`pca-frontend-v2`) on a NestJS `/api/v2` backend (`pca-backend-v2`). It runs the
quote → order → invoice → payment flow for a decorated-apparel / knit business, plus
customers, catalog, artwork, pricing and expenses.

[NEEDS INPUT: the business problem v2 solves versus PCA v1 / "Legacy", and the cut-over plan.]

## Users

- **Staff** (signed in through Cognito), by role: Admin, Sales, Production, Employee
  (the frontend's `DEV_SESSION_ROLE` values). Access is permission-based
  (`<area>.<action>`); e.g. Production has no invoices, expenses or payments.
- **Customers** (no sign-in) acting through emailed token links: quote approval
  (`/quotes/approve/[token]`), pay online (`/pay/[token]`), invoice view
  (`/invoices/view/[token]`).
- **Operators** who release and run both apps on AWS.

[NEEDS INPUT: what each staff role is trying to get done day to day.]

## Value

- One system of record for quotes, orders, invoices and payments, with a full History of
  who changed what.
- Customers approve quotes and pay online (Stripe) from an emailed link.
- Each company configures its own lists, document defaults, date format, measurement units
  and line layout (Knit or Apparel).

## Scope boundaries

In scope:
- Features that span both repos: an API contract change plus the screens that use it.
- Keeping the two repos' contracts, conventions and docs in step.

Out of scope:
- Refunds (not built; cancelling an order needs its invoices voided first).
- Modules still showing "not available" in the sidebar (Job Cost Report, Production Orders,
  Receiving, Shipping, Email Logs, Email Templates, Shipping Presets, Schedule) until a spec
  picks them up.
- QuickBooks Sync beyond the fixtures prototype (to be rebuilt, not extended).
- [NEEDS INPUT: anything else deliberately excluded]

## Key constraints

- Multi-tenant: each organization's data is isolated (PostgreSQL RLS in the backend).
- The browser never calls the API directly (except the S3 upload PUT); the frontend talks
  to the backend from server-side code only.
- Customer-facing pages and emails never expose staff-only data (e.g. `internalNotes`).
- Card payments go through Stripe only.
- Screens follow the Claude Design project "Legacy v2 UI".
- [NEEDS INPUT: compliance, deadlines, launch date]

## Glossary

- **Organization**: a tenant (one company).
- **Display number**: 6-digit per-organization number shown to people (quote 100123).
- **Reference values / Settings lists**: per-company editable lookup lists.
- **Quote Item Layout**: `knit` or `apparel`; decides a document's line columns.
- **Data source**: a frontend module's `*_DATA_SOURCE` switch, `fixtures` or `api`.
- **Fixtures**: the frontend's in-memory preview data; never production storage.
- **Balance Due**: what is still owed on a document. **Payment Plan**: deposit + remainder.
- **Calendar day**: a plain `YYYY-MM-DD` string, never a moment.
- **PRP-nnn**: Jira issue key used in branches, commits and docs in both repos.
