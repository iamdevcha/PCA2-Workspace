# Implementation Plan

All work is in `pca-frontend-v2` on branch `PRP-346` (from `staging`). No backend change.
Verification per task: the named Vitest files, then `npm run typecheck && npm run lint`.
Before the PR: `npm test && npm run typecheck && npm run lint && npm run lint:unused`
and `npm run test:e2e -- artwork accessibility`.

- [x] 1. Lazy-load artwork pictures in the shared thumbnail
  - In `src/components/shared/artwork/artwork-image.tsx`, add `loading="lazy"` to
    `PictureImage`'s `<img>`; no other behaviour change
  - Component test (`src/components/shared/artwork/artwork-thumb.test.tsx`): an image
    artwork's `<img>` has `loading="lazy"`; existing PDF / failed-image / DST cases still pass
  - _Requirements: Cross-cutting performance_

- [x] 2. Preview column in the Artwork Gallery table
  - [x] 2.1 Map the preview item onto each row
    - `git mv src/features/artwork/list-config.ts list-config.tsx` and
      `list-config.test.ts → list-config.test.tsx`; confirm nothing imports the `.ts` path
    - Add `preview: ArtworkPreviewItem` to `ArtworkRow`; `toArtworkRow` sets
      `{ id, number, name, kindLabel: a.kind || null, fileKind, embroidery }` (no `src` /
      `geometry`, so the tile reads through the staff routes)
    - Unit tests: `toArtworkRow` for an image (kind chip kept), a PDF, and a DST
      (embroidery summary kept); blank kind gives `kindLabel: null`; update the existing
      "shows a row's number…" assertion to include `preview`
    - _Requirements: 1.2, 1.3, 1.4, 3.1_

  - [x] 2.2 Add the Preview column first, rendering `ArtworkThumbs`
    - First entry of `ARTWORK_TABLE.columns`: `key: "preview"`, `label: "Preview"`,
      `sortable: "never"`, `fit: true`, `text: (r) => r.preview.name`, and
      `render` → `<ArtworkThumbs items={[row.preview]} context={…} label={`Artwork ${row.name}`} showLabel={false} />`
    - No `EditDstProvider` (design Decision 3: Edit DST off in the list)
    - Unit tests: column labels are `["Preview", "ID", "Artwork Name", "Customer", "Type",
      "Kind", "Created Date", "Status", "Owner"]`; Preview is `sortable: "never"`;
      `artworkTable(filters)` keeps it first; render the Preview cell with Testing Library:
      DST row → button "View artwork {name}" with the "DST" chip; PDF row → no `<img>`
      (file icon); clicking the button opens the preview dialog and no navigation happens;
      no "Edit DST" in the dialog
    - _Requirements: 1.1, 1.3, 1.6, 2.1, 2.2, 2.4, 2.5_

  - [x] 2.3 Check the rest of the list is unchanged
    - Run `src/components/shared/data-table/list-table.test.tsx`,
      `src/features/artwork/load-artwork-page.test.ts` and
      `src/app/api/artwork/export/route.test.ts`; fix only fallout from 2.1 / 2.2
    - Unit test (in `list-config.test.tsx`): `exportHref` output unchanged (Export has no
      Preview column)
    - _Requirements: 1.7, 3.2_

- [x] 3. End-to-end coverage on the Artwork Gallery
  - [x] 3.1 Update the existing Gallery test for the Preview header
    - `e2e/artwork.spec.ts` › "shows the tiles, the columns and the first page, newest first":
      expect the Preview header first
    - _Requirements: 1.1, 1.7_

  - [x] 3.2 New test: the DST preview in the list (PRP-346)
    - Search a fixture DST artwork; its Preview cell has an SVG stitch drawing and the
      "DST" chip; an image row's cell has an `<img>`
    - Click the DST thumbnail: the preview dialog shows the stitches · threads line and
      Download; Escape closes it, focus is back on the thumbnail, URL still `/crm/artwork…`
    - Run `e2e/accessibility.spec.ts` for the list and keep it green
    - _Requirements: 1.2, 1.3, 1.5, 2.1, 2.2, 2.3, 2.5, 3.1_

## Coverage check

| Acceptance criterion | Task |
|---|---|
| 1.1 Preview column first | 2.2, 3.1 |
| 1.2 image picture | 2.1, 3.2 |
| 1.3 DST stitches + chip | 2.1, 2.2, 3.2 |
| 1.4 PDF icon | 2.1, 2.2 |
| 1.5 loading / failure fallbacks, per row | 3.2 (existing `ArtworkImage` tests cover the fallbacks) |
| 1.6 not sortable / searched | 2.2 |
| 1.7 rest of the list unchanged | 2.3, 3.1 |
| 2.1 opens the preview dialog | 2.2, 3.2 |
| 2.2 button "View artwork {name}" | 2.2, 3.2 |
| 2.3 focus returns | 3.2 |
| 2.4 Edit DST (decided: off) | 2.2 |
| 2.5 no navigation on click | 2.2, 3.2 |
| 3.1 fixtures and API alike | 2.1, 3.2 |
| 3.2 Export unchanged | 2.3 |
| Performance: lazy images | 1 |
