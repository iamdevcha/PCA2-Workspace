-- PRP-347 local test helper: a DST artwork for a customer, without a file upload
-- (local file uploads answer 503). It makes the file row, a DST reading with 2 colours
-- and threads (needle 1 Emerald Black, needle 2 Super White), as a real DST upload would.
-- The artwork starts Pending: approve it in the app.
--
-- Usage, from pca-backend-v2:
--   docker compose exec -T postgres psql -U postgres -d pca_backend -v ON_ERROR_STOP=1 \
--     -v customer=100000 -v name=prp347-dst \
--     < ../.kiro/specs/prp-347-artwork-change-resets-sent-quotes/seed-test-dst.sql
-- customer = the customer's account number; name = the artwork name.

BEGIN;

CREATE TEMP TABLE seed ON COMMIT DROP AS
SELECT c.organization_id, c.id AS customer_id, m.id AS membership_id,
       gen_random_uuid() AS file_id, gen_random_uuid() AS artwork_id, gen_random_uuid() AS version_id
FROM crm.customer_accounts c
JOIN iam.organization_memberships m ON m.organization_id = c.organization_id AND m.archived_at IS NULL
JOIN iam.users u ON u.id = m.user_id AND u.email = 'admin@local.example.com'
WHERE c.account_number = :'customer';

DO $$ BEGIN
  IF (SELECT count(*) FROM seed) <> 1 THEN
    RAISE EXCEPTION 'no customer with that account number (or no admin@local.example.com member)';
  END IF;
END $$;

INSERT INTO files.files (id, organization_id, name, purpose, category, mime_type, size_bytes, scan_status, created_by_membership_id)
SELECT file_id, organization_id, :'name' || '.dst', 'artwork', 'Other', 'application/x-tajima-dst', 2048, 'clean', membership_id FROM seed;

INSERT INTO files.file_versions (id, organization_id, file_id, version_number, object_key, size_bytes, mime_type)
SELECT version_id, organization_id, file_id, 1, 'files/' || organization_id || '/' || file_id || '/' || version_id, 2048, 'application/x-tajima-dst' FROM seed;

INSERT INTO crm.artworks (id, organization_id, create_request_id, request_fingerprint, customer_account_id, name, type_code,
  art_kind_code, file_id, created_by_membership_id)
SELECT artwork_id, organization_id, gen_random_uuid(), decode(repeat('cd', 32), 'hex'), customer_id, :'name', 'logo', 'mockup',
  file_id, membership_id FROM seed;

INSERT INTO crm.artwork_embroidery (id, organization_id, artwork_id, file_id, file_version_id, parser_version, design_name,
  stitch_count, color_change_count, color_count, trim_count, jump_count, min_x, max_x, min_y, max_y, width, height, preview)
SELECT gen_random_uuid(), organization_id, artwork_id, file_id, version_id, 1, :'name', 7, 1, 2, 2, 8, -115, 285, -25, 55, 400, 80,
  '[{"position":1,"stitchCount":5,"paths":[[0,0,100,0,100,50]]},{"position":2,"stitchCount":2,"paths":[[-115,55,-115,-25]]}]'::jsonb
FROM seed;

INSERT INTO crm.artwork_thread_sets (id, organization_id, artwork_id, file_version_id, revision, threads)
SELECT gen_random_uuid(), organization_id, artwork_id, version_id, 1,
  '[{"position":1,"code":"madeira_1000"},{"position":2,"code":"madeira_1001"}]'::jsonb
FROM seed;

SELECT a.artwork_number AS "artwork #", a.name, a.state AS status
FROM crm.artworks a JOIN seed s ON s.artwork_id = a.id;

COMMIT;
