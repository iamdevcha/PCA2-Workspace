# Design Document

## Overview

Add a **Preview** column, first in the Artwork Gallery list (CRM › Artwork), that renders
the shared `ArtworkThumbs` for the row's artwork. Everything the thumbnail needs is
already in the list response (`ArtworkListRow.id`, `number`, `name`, `kind`, `fileKind`,
`embroidery`), and the thumbnail reads the picture / DST stitches through the existing
staff routes `/api/artwork/{id}/file` and `/api/artwork/{id}/embroidery`. So this is a
**frontend-only** change in `pca-frontend-v2`: no backend, OpenAPI, env var or infra
change.

Touched files:

| File | Change |
|---|---|
| `src/features/artwork/list-config.ts` → `list-config.tsx` | `ArtworkRow.preview`, the Preview column, `toArtworkRow` fills it |
| `src/features/artwork/list-config.test.ts` → `list-config.test.tsx` | columns + row mapping + cell render |
| `src/components/shared/artwork/artwork-image.tsx` | `loading="lazy"` on the `<img>` |
| `src/components/shared/artwork/artwork-thumb.test.tsx` (or `artwork-image` test) | asserts lazy loading |
| `e2e/artwork.spec.ts` | Gallery column list + a DST / image thumbnail test |

`src/app/(app)/crm/artwork/page.tsx` does not change: it already maps rows through
`toArtworkRow` and hands `ListTable` the config.

## Key Decisions

1. **Where the thumbnail comes from**
   - A. Reuse `ArtworkThumbs` (one item per row) in a `render` column. **Recommended.**
     Same tile, chip, DST drawing, fallbacks, preview dialog, focus return and a11y name
     as the quote line and Select Artwork, which satisfies "the same preview everywhere"
     (PRP-306) by construction.
   - B. A new list-specific thumbnail component. Duplicates `ArtworkThumb` and drifts.
   - C. Backend-rendered thumbnail URLs in the list response. Contract change, a release
     dependency, and not needed: the routes already exist.

2. **Click behaviour**
   - A. Thumbnail opens the shared preview dialog; ID / View still go to Details.
     **Recommended** (Req 2). It matches every other screen. `TableBody` has no row-level
     click handler, so a button in a cell doesn't trigger navigation.
   - B. Thumbnail links to Artwork Details. Loses the quick look the ticket is about.

3. **Edit DST in the list's preview** (Req 2.4 left this open)
   - A. **Off. Recommended.** Same as Customer Details › Artwork, the other list that
     shows DSTs. `EditDstProvider` takes a function, which a server page can't pass to
     a client component, so turning it on needs a new client wrapper plus a `from=list`
     return target for the DST Editor's Back button (`DstEditorFrom` has no list case).
     That's scope the ticket didn't ask for. Staff reach Edit DST from Details in one click.
   - B. On for `artwork.manage`. Needs the wrapper and a new `DstEditorFrom` value.
     Possible follow-up.

4. **One dialog per row vs. one per page**
   - A. Each row's `ArtworkThumbs` owns its dialog (closed by default, Radix doesn't
     mount content until open). **Recommended**: zero new code, at most 50 rows.
   - B. One page-level dialog browsing all rows. Nicer arrows, but needs a client
     wrapper around the whole table. Not worth it for this bug.

5. **Loading cost** (Req cross-cutting: performance)
   - Images: add `loading="lazy"` to `PictureImage`'s `<img>` in the shared
     `artwork-image.tsx`. A no-risk improvement for every screen that uses it.
   - DSTs: `useEmbroideryGeometry` reads on mount, de-duplicated per artwork in flight.
     At the 50-row page size that's up to 50 small JSON reads after the page shows,
     never blocking the server render. **Accept for now**. Read-on-visible
     (IntersectionObserver) is noted as a follow-up in Gotchas, not built.

## Architecture

```mermaid
graph TD
  P["crm/artwork/page.tsx (server)"] -->|loadArtworkList| L[load-artwork-page.ts]
  L -->|ArtworkListRow[]| P
  P -->|rows.map toArtworkRow| R["ArtworkRow (+ preview: ArtworkPreviewItem)"]
  R --> T["ListTable / TableBody (server)"]
  T -->|column.render| TH["ArtworkThumbs (client island, 1 item)"]
  TH -->|image| F["/api/artwork/{id}/file"]
  TH -->|DST| E["/api/artwork/{id}/embroidery"]
  TH -->|click| D[ArtworkPreviewDialog]
```

## Components and Interfaces

### `list-config.tsx` (renamed from `.ts`; JSX in a `render`, as `catalog-values/list-config.tsx`)

```tsx
import { ArtworkThumbs, type ArtworkPreviewItem } from "@/components/shared/artwork/...";

export type ArtworkRow = {
  preview: ArtworkPreviewItem; // new
  id: string; routeId: string; name: string; customer: string; type: string;
  kind: string; created: string; status: string; owner: string;
};

// First column:
{
  key: "preview",
  label: "Preview",
  sortable: "never",
  fit: true,
  text: (row) => row.preview.name,          // never "[object Object]" anywhere a cell's text is read
  render: (row) => (
    <ArtworkThumbs items={[row.preview]} context={row.customer === BLANK ? "Artwork" : row.customer} label={`Artwork ${row.name}`} showLabel={false} />
  ),
}

// toArtworkRow adds:
preview: { id: a.id, number: a.number, name: a.name, kindLabel: a.kind || null, fileKind: a.fileKind, embroidery: a.embroidery },
```

- `ArtworkThumbs` already returns a `<ul>` with an accessible `label`, the 64px
  `ArtworkThumb` button "View artwork {name}", the DST chip, and the preview dialog with
  focus return. No new component.
- `kindLabel` gives an image/PDF tile its kind chip ("Proof") as on quote lines. A DST
  shows "DST" (`thumbChip`).
- `src` / `geometry` stay unset so the tile reads through the staff routes, as the quote
  screens do.

### `artwork-image.tsx`

`PictureImage`'s `<img>` gains `loading="lazy"`. No other behaviour change.

## Integration Points

- Depends on: `ArtworkListRow` (`features/artwork/schemas.ts`), `ArtworkThumbs`
  (`components/shared/artwork`), `Column.render` / `sortable` / `fit`
  (`components/shared/table/column.ts`), routes `/api/artwork/{id}/file` and
  `/api/artwork/{id}/embroidery`.
- Exposes: nothing new. Export CSV (`src/app/api/artwork/export/route.ts`) doesn't read
  `ARTWORK_TABLE.columns` (checked), so it gains no Preview column (Req 3.2) with no change.
- Import boundaries: a feature may import `components/shared` (`eslint.boundaries.mjs`).

## Data Models

No schema or API change. `ArtworkRow` gains `preview: ArtworkPreviewItem` (frontend view
model only).

## Security Considerations

- No new route, permission or data. The thumbnail's reads go through the existing
  staff-session file routes, which call the organization-scoped backend (RLS). A member
  who can see the list can already open each artwork's file.
- No public-link, payment, auth or migration surface. **No validation zone.**

## Migration & Rollout

None. Frontend-only, ships with the next frontend release. Rollback is a revert.

## Error Handling

All in the existing `ArtworkImage`: image `onError` → image-off icon; DST read fails →
spool icon; PDF → file icon. Failures are per row and silent (no toast), per Req 1.5.

## Testing Strategy

- **Unit (Vitest)** `list-config.test.tsx`:
  - columns are `["Preview", "ID", …, "Owner"]`; Preview is `sortable: "never"`.
  - `toArtworkRow` maps `preview` for image, PDF and DST (embroidery summary kept, blank
    kind → `kindLabel: null`); the existing row assertion updated.
  - rendering the Preview cell for a DST row gives a button "View artwork {name}" and the
    "DST" chip; for a PDF, the file icon.
- **Component** `artwork-thumb.test.tsx` / image test: the `<img>` has `loading="lazy"`.
- **E2E (Playwright, fixtures)** `e2e/artwork.spec.ts` › Artwork Gallery:
  - update "shows the tiles, the columns…" for the Preview header.
  - new "each row shows its preview; a DST is drawn from its stitches and opens the
    stitch preview (PRP-346)": search a fixture DST, expect an SVG in its Preview cell,
    click it, expect the dialog with the stitches · threads line, close, focus back on
    the thumbnail, URL still `/crm/artwork`.
  - `e2e/accessibility.spec.ts` stays green for the list.
- Verification commands: `npm test && npm run typecheck && npm run lint && npm run lint:unused`,
  then `npm run test:e2e -- artwork`.

## Gotchas

- `list-config.ts` must become `.tsx` for the JSX `render`. Update imports that name the
  extension (none expected) and the test file name.
- `Column.key` must be a row field, so `preview` lives on `ArtworkRow` as an object. Give
  the column a `text` so anything reading cell text (search, a11y caption) never shows
  `[object Object]`.
- The list's table is server-rendered. `render` returns `ArtworkThumbs`, a client
  component, which is fine. Don't pass functions (e.g. `EditDstProvider`'s `href`) from
  the server page; that's why Edit DST is off (Decision 3).
- Follow-up, not built: DST geometry is read for every DST row on mount (up to 50 at the
  largest page size). If staging shows this is slow, read on visible
  (IntersectionObserver in `useEmbroideryGeometry`'s caller).
