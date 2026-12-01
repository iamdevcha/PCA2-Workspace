# Requirements Document

## Introduction

PRP-346 (bug, found against PRP-306 "DST preview everywhere artwork shows"). On staging,
CRM › Artwork (the Artwork Gallery list) has no preview at all. Its columns are ID,
Artwork Name, Customer, Type, Kind, Created Date, Status, Owner and Actions. It has no
thumbnail column and no grid view, for DST or image artwork. Staff can't recognise an
artwork by its picture there and have to open each one.

The DST preview already shows on Artwork Details, Select Artwork, the quote line, the
preview dialog, the DST tab and Customer Details › Artwork. The ticket's 2026-11-25
retest confirms the Customer Details › Artwork part of the original failure is fixed, so
**the Artwork list is the only open item**.

Ground truth checked in `pca-frontend-v2` (`staging` @ 34e4f19a; branch `PRP-346` has no
commits of its own yet):

- `src/features/artwork/list-config.ts` `ARTWORK_TABLE.columns` has no preview column, and
  `ArtworkRow` / `toArtworkRow` drop the file fields.
- The list's source row `ArtworkListRow` (`src/features/artwork/schemas.ts`) already
  carries `id`, `number`, `fileName`, `fileKind` (`image` | `pdf` | `embroidery`) and
  `embroidery` (thread summary). That is everything `ArtworkPreviewItem` needs.
- `ArtworkThumbs` / `ArtworkThumb` (`src/components/shared/artwork/artwork-thumb.tsx`) is
  the shared 64px thumbnail used on the other screens. It reads a picture through
  `/api/artwork/{id}/file` and draws a DST from `/api/artwork/{id}/embroidery` in its
  saved thread colours, with a spool icon while loading or on failure.
- `Column<R>.render` already lets a `ListTable` column draw its own cell (server-rendered,
  so it can host a client component).
- No backend or API contract change is needed: both file routes already exist for staff.

## Requirements

### Requirement 1: Preview column in the Artwork list

**User Story:** As staff, I want a thumbnail on each row of the Artwork list, so that I
can recognise an artwork by its picture without opening it.

#### Acceptance Criteria

1. The Artwork list SHALL show a Preview column as the first column, before ID.
2. WHEN a row's file is an image THEN the Preview cell SHALL show the picture, cropped
   to fill the 64px tile, as on the quote line.
3. WHEN a row's file is a DST THEN the Preview cell SHALL show its stitch drawing in its
   saved thread colours with the "DST" chip, as on the quote line and in Select Artwork.
4. WHEN a row's file is a PDF THEN the Preview cell SHALL show the PDF icon.
5. WHILE a DST's stitches are loading, or IF they or an image can't be read, THEN the
   cell SHALL show the existing spool / image-off icon. One failed row SHALL NOT affect
   other rows or the list.
6. The Preview column SHALL NOT be sortable and SHALL NOT be searched (`sortable: "never"`,
   no column header sort toggle).
7. The other columns, filters, search, sort, paging, Export and the row's View link SHALL
   behave exactly as today.

### Requirement 2: Opening the preview from the list

**User Story:** As staff, I want to click a thumbnail to see the artwork larger, so that
I can check it without leaving the list.

#### Acceptance Criteria

1. WHEN staff click a row's thumbnail THEN the system SHALL open the shared artwork
   preview dialog for that artwork (for a DST: stitches · threads · size line and
   Download), as the other screens do.
2. The thumbnail SHALL be a button named "View artwork {name}" so it can be reached and
   used with the keyboard.
3. WHEN the dialog closes THEN focus SHALL return to the thumbnail that opened it.
4. WHERE the member can manage artwork, the DST preview MAY offer Edit DST as it does
   elsewhere. Where they can't, it SHALL NOT. (See design Key Decisions.)
5. Clicking the thumbnail SHALL NOT navigate to Artwork Details. The ID link and View
   still do.

### Requirement 3: Fixtures and API sources behave the same

**User Story:** As a developer, I want the preview to work on both data sources, so that
local fixtures and staging show the same list.

#### Acceptance Criteria

1. WHEN the artwork module runs on fixtures THEN the Preview column SHALL render the
   fixture rows' images, PDFs and DSTs as the API source does.
2. The Export CSV SHALL NOT gain a Preview column.

## Cross-Cutting Requirements

- **Authorization:** no new route or permission. The file and embroidery routes already
  require a staff session with artwork read access. The list is already gated the same way.
- **Tenant isolation:** unchanged. The file routes read through the backend's
  organization-scoped `/api/v2` calls.
- **Performance:** a page of up to the largest page size SHALL NOT block the list's
  server render on file or geometry reads. Thumbnails load in the browser after the page
  shows. DST geometry reads are per artwork and de-duplicated in flight
  (`useEmbroideryGeometry`). Images SHALL load lazily (`loading="lazy"`) so off-screen rows
  don't fetch up front.
- **Error handling:** covered by 1.5. No toast for a thumbnail that fails.
- **Accessibility:** covered by 2.2 and 2.3. The list must still pass `e2e/accessibility.spec.ts`.
- **Observability:** N/A. No new server path.
- **Validation zone:** none. This is staff-only UI with no auth, payment, public-link,
  migration or contract change.

## Out of Scope

- A grid / gallery view toggle for the Artwork list (the ticket mentions "no grid view"
  as an observation; the expected result is a preview on the list).
- Any backend or OpenAPI change, including thumbnail-size renditions or presigned URLs in
  the list response.
- Previews in other lists (Quotes, Orders, Customers).
- Changes to the other screens where the DST preview already works.
