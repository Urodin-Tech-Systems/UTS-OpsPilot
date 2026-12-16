-- Synthetic browser E2E fixtures. Run as the PostgreSQL superuser against a
-- disposable database after migrations 0001-0014. Never run against a shared
-- or production database.
--
-- Stable IDs are part of the E2E contract:
--   E2E-USER-ACTIVE         11111111-1111-4111-8111-111111111111 (member)
--   E2E-USER-VIEWER         22222222-2222-4222-8222-222222222222 (viewer)
--   E2E-USER-NO-MEMBERSHIP  33333333-3333-4333-8333-333333333333
--   E2E-USER-DISABLED       44444444-4444-4444-8444-444444444444
--   E2E-USER-OWNER          55555555-5555-4555-8555-555555555555 (owner)
--   E2E-USER-ADMIN          66666666-6666-4666-8666-666666666666 (admin)
--   E2E-ORG-A               aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa
--   E2E-ORG-B               bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb
--
-- The issuer must match OIDC_STUB_ISSUER / OIDC_ISSUER.

BEGIN;

INSERT INTO auth.accounts (id, status)
VALUES
    ('11111111-1111-4111-8111-111111111111', 'active'),
    ('22222222-2222-4222-8222-222222222222', 'active'),
    ('33333333-3333-4333-8333-333333333333', 'active'),
    ('44444444-4444-4444-8444-444444444444', 'active'),
    ('55555555-5555-4555-8555-555555555555', 'active'),
    ('66666666-6666-4666-8666-666666666666', 'active')
ON CONFLICT (id) DO NOTHING;

UPDATE auth.accounts
   SET status = 'disabled', disabled_at = now()
 WHERE id = '44444444-4444-4444-8444-444444444444';

INSERT INTO auth.external_identities (id, account_id, issuer, subject)
VALUES
    (
        '11000000-0000-4000-8000-000000000001',
        '11111111-1111-4111-8111-111111111111',
        'http://localhost:9000', 'e2e-user-active'
    ),
    (
        '22000000-0000-4000-8000-000000000002',
        '22222222-2222-4222-8222-222222222222',
        'http://localhost:9000', 'e2e-user-viewer'
    ),
    (
        '33000000-0000-4000-8000-000000000003',
        '33333333-3333-4333-8333-333333333333',
        'http://localhost:9000', 'e2e-user-no-membership'
    ),
    (
        '44000000-0000-4000-8000-000000000004',
        '44444444-4444-4444-8444-444444444444',
        'http://localhost:9000', 'e2e-user-disabled'
    ),
    (
        '55000000-0000-4000-8000-000000000005',
        '55555555-5555-4555-8555-555555555555',
        'http://localhost:9000', 'e2e-user-owner'
    ),
    (
        '66000000-0000-4000-8000-000000000006',
        '66666666-6666-4666-8666-666666666666',
        'http://localhost:9000', 'e2e-user-admin'
    )
ON CONFLICT (issuer, subject) DO NOTHING;

INSERT INTO organisations (id, slug, name, status)
VALUES
    (
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-org-a', 'E2E Organisation A', 'active'
    ),
    (
        'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        'e2e-org-b', 'E2E Organisation B', 'active'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO organisation_members (
    id, organisation_id, identity_subject, email, display_name, role, status, account_id
)
VALUES
    (
        '10000000-0000-4000-8000-000000000001',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-subject-active', 'active@e2e.invalid', 'E2E Active', 'member', 'active',
        '11111111-1111-4111-8111-111111111111'
    ),
    (
        '10000000-0000-4000-8000-000000000002',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-subject-viewer', 'viewer@e2e.invalid', 'E2E Viewer', 'viewer', 'active',
        '22222222-2222-4222-8222-222222222222'
    ),
    (
        '10000000-0000-4000-8000-000000000004',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-subject-disabled', 'disabled@e2e.invalid', 'E2E Disabled', 'member', 'active',
        '44444444-4444-4444-8444-444444444444'
    ),
    (
        '10000000-0000-4000-8000-000000000005',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-subject-owner', 'owner@e2e.invalid', 'E2E Owner', 'owner', 'active',
        '55555555-5555-4555-8555-555555555555'
    ),
    (
        '10000000-0000-4000-8000-000000000006',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'e2e-subject-admin', 'admin@e2e.invalid', 'E2E Admin', 'admin', 'active',
        '66666666-6666-4666-8666-666666666666'
    )
ON CONFLICT DO NOTHING;

-- Synthetic inventory rows. Organisation A has an active and an archived site;
-- organisation B is a foreign tenant used by cross-tenant denial tests and has
-- its own site so selectors can be probed without leaking anything.
INSERT INTO sites (id, organisation_id, name, address, status, archived_at)
VALUES
    (
        'a1000000-0000-4000-8000-000000000001',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'E2E Site A1', 'Synthetic address', 'active', NULL
    ),
    (
        'a1000000-0000-4000-8000-000000000002',
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'E2E Archived Site A2', 'Synthetic archived address', 'archived', now()
    ),
    (
        'b1000000-0000-4000-8000-000000000001',
        'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        'E2E Site B1', 'Foreign synthetic address', 'active', NULL
    )
ON CONFLICT DO NOTHING;

INSERT INTO assets (
    id, organisation_id, site_id, name, asset_type, status, hostname
)
VALUES (
    'a2000000-0000-4000-8000-000000000001',
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    'a1000000-0000-4000-8000-000000000001',
    'E2E Asset A1', 'server', 'active', 'e2e-asset-a1.invalid'
)
ON CONFLICT DO NOTHING;

-- Synthetic service-registry row (MVP 2A): org A service linked to the
-- seeded site and asset. It has no monitoring events, so the workspace
-- must report it as not monitored rather than healthy.
INSERT INTO services (
    id, organisation_id, identifier, name, description, category,
    environment, criticality, owner_member_id, primary_site_id, status
)
VALUES (
    'a3000000-0000-4000-8000-000000000001',
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    'e2e-service-a1', 'E2E Service A1', 'Synthetic seeded service',
    'backend', 'production', 'high',
    '10000000-0000-4000-8000-000000000001',
    'a1000000-0000-4000-8000-000000000001', 'active'
)
ON CONFLICT DO NOTHING;

INSERT INTO service_assets (organisation_id, service_id, asset_id)
VALUES (
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    'a3000000-0000-4000-8000-000000000001',
    'a2000000-0000-4000-8000-000000000001'
)
ON CONFLICT DO NOTHING;

-- Synthetic seeded incident (MVP 2B) on the seeded service. The
-- reference sequence is parked high so UI-created incidents during a
-- run never collide with the seeded INC-000001 reference.
INSERT INTO incidents (
    id, organisation_id, reference, title, description, severity, status,
    service_id, site_id, source, creator_member_id
)
VALUES (
    'a4000000-0000-4000-8000-000000000001',
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    'INC-000001', 'E2E seeded incident', 'Synthetic seeded incident',
    'high', 'open',
    'a3000000-0000-4000-8000-000000000001',
    'a1000000-0000-4000-8000-000000000001', 'manual',
    '10000000-0000-4000-8000-000000000001'
)
ON CONFLICT DO NOTHING;
SELECT setval('incidents_reference_seq', 1000);

DELETE FROM auth.web_sessions;
DELETE FROM auth.oidc_transactions;

COMMIT;
