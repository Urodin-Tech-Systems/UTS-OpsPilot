-- OpsPilot demonstration seed (LOCAL DEMO ONLY, synthetic data).
--
-- Idempotent: every insert uses ON CONFLICT DO NOTHING against the stable
-- UUIDs below, so re-running this script never duplicates records.
-- Run as the PostgreSQL superuser after provisioning + migrations 0001-0009:
--
--   docker compose --env-file .env.demo --profile demo exec -T db \
--     sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 \
--       -f /opt/opspilot-scripts/demo/seed-demo.sql'
--
-- Identity mapping (no shortcuts, no auth bypass):
--   * auth.accounts + auth.external_identities provision the accounts that
--     auth.resolve_verified_identity() requires, keyed by the exact demo
--     issuer and the fixed Keycloak user IDs (the OIDC `sub` claim) from
--     infra/keycloak/realm-opspilot-demo.json.
--   * organisation_members.account_id links those accounts to the demo
--     organisation with owner/member/viewer roles, so the normal session,
--     tenant-context and RLS behaviour applies unchanged.
-- Never run against a shared or production database.

\set demo_issuer 'http://localhost:8081/realms/opspilot-demo'

BEGIN;

INSERT INTO auth.accounts (id, status)
VALUES
    ('a0000000-0000-4000-8000-000000000001', 'active'),
    ('a0000000-0000-4000-8000-000000000002', 'active'),
    ('a0000000-0000-4000-8000-000000000003', 'active')
ON CONFLICT (id) DO NOTHING;

INSERT INTO auth.external_identities (id, account_id, issuer, subject)
VALUES
    (
        'a1000000-0000-4000-8000-000000000001',
        'a0000000-0000-4000-8000-000000000001',
        :'demo_issuer',
        'd1000000-0000-4000-8000-000000000001'
    ),
    (
        'a1000000-0000-4000-8000-000000000002',
        'a0000000-0000-4000-8000-000000000002',
        :'demo_issuer',
        'd1000000-0000-4000-8000-000000000002'
    ),
    (
        'a1000000-0000-4000-8000-000000000003',
        'a0000000-0000-4000-8000-000000000003',
        :'demo_issuer',
        'd1000000-0000-4000-8000-000000000003'
    )
ON CONFLICT (issuer, subject) DO NOTHING;

INSERT INTO organisations (id, slug, name, status)
VALUES
    (
        'c0000000-0000-4000-8000-000000000001',
        'demo-org', 'UTS Demo Organisation', 'active'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO organisation_members (
    id, organisation_id, identity_subject, email, display_name, role, status, account_id
)
VALUES
    (
        'b0000000-0000-4000-8000-000000000001',
        'c0000000-0000-4000-8000-000000000001',
        'demo-admin', 'demo.admin@demo.invalid', 'Demo Admin', 'owner', 'active',
        'a0000000-0000-4000-8000-000000000001'
    ),
    (
        'b0000000-0000-4000-8000-000000000002',
        'c0000000-0000-4000-8000-000000000001',
        'demo-user', 'demo.user@demo.invalid', 'Demo User', 'member', 'active',
        'a0000000-0000-4000-8000-000000000002'
    ),
    (
        'b0000000-0000-4000-8000-000000000003',
        'c0000000-0000-4000-8000-000000000001',
        'demo-viewer', 'demo.viewer@demo.invalid', 'Demo Viewer', 'viewer', 'active',
        'a0000000-0000-4000-8000-000000000003'
    )
ON CONFLICT DO NOTHING;

INSERT INTO sites (id, organisation_id, name, address, status, archived_at)
VALUES
    (
        'c1000000-0000-4000-8000-000000000001',
        'c0000000-0000-4000-8000-000000000001',
        'Demo HQ', '1 Demonstration Way, Blantyre (synthetic)', 'active', NULL
    ),
    (
        'c1000000-0000-4000-8000-000000000002',
        'c0000000-0000-4000-8000-000000000001',
        'Lilongwe Office', '2 Demonstration Way, Lilongwe (synthetic)', 'active', NULL
    ),
    (
        'c1000000-0000-4000-8000-000000000003',
        'c0000000-0000-4000-8000-000000000001',
        'Primary Data Centre', '3 Demonstration Way, Blantyre (synthetic)', 'active', NULL
    )
ON CONFLICT DO NOTHING;

-- 25 synthetic assets: 5 types, statuses active (18) / maintenance (4) /
-- archived (3). HQ = site 1, Lilongwe = site 2, Data Centre = site 3.
INSERT INTO assets (
    id, organisation_id, site_id, name, asset_type, status, hostname, serial_number, archived_at
)
VALUES
    ('e0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Core Server 01', 'server', 'active', 'core-srv-01.demo.invalid', 'DEMO-SRV-001', NULL),
    ('e0000000-0000-4000-8000-000000000002', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Core Server 02', 'server', 'active', 'core-srv-02.demo.invalid', 'DEMO-SRV-002', NULL),
    ('e0000000-0000-4000-8000-000000000003', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'File Server 01', 'server', 'active', 'file-srv-01.demo.invalid', 'DEMO-SRV-003', NULL),
    ('e0000000-0000-4000-8000-000000000004', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Office Server 01', 'server', 'maintenance', 'office-srv-01.demo.invalid', 'DEMO-SRV-004', NULL),
    ('e0000000-0000-4000-8000-000000000005', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'Legacy Server 01', 'server', 'archived', 'legacy-srv-01.demo.invalid', 'DEMO-SRV-005', now()),
    ('e0000000-0000-4000-8000-000000000006', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Core Storage Array 01', 'storage', 'active', 'core-stor-01.demo.invalid', 'DEMO-STO-001', NULL),
    ('e0000000-0000-4000-8000-000000000007', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'Backup Storage 01', 'storage', 'active', 'backup-stor-01.demo.invalid', 'DEMO-STO-002', NULL),
    ('e0000000-0000-4000-8000-000000000008', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Office Storage 01', 'storage', 'maintenance', 'office-stor-01.demo.invalid', 'DEMO-STO-003', NULL),
    ('e0000000-0000-4000-8000-000000000009', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Old Storage Array 01', 'storage', 'archived', 'old-stor-01.demo.invalid', 'DEMO-STO-004', now()),
    ('e0000000-0000-4000-8000-000000000010', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Core Router 01', 'network', 'active', 'core-rtr-01.demo.invalid', 'DEMO-NET-001', NULL),
    ('e0000000-0000-4000-8000-000000000011', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'HQ Switch 01', 'network', 'active', 'hq-sw-01.demo.invalid', 'DEMO-NET-002', NULL),
    ('e0000000-0000-4000-8000-000000000012', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Lilongwe Switch 01', 'network', 'active', 'lil-sw-01.demo.invalid', 'DEMO-NET-003', NULL),
    ('e0000000-0000-4000-8000-000000000013', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'HQ Firewall 01', 'network', 'active', 'hq-fw-01.demo.invalid', 'DEMO-NET-004', NULL),
    ('e0000000-0000-4000-8000-000000000014', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Spare Switch 01', 'network', 'maintenance', 'spare-sw-01.demo.invalid', 'DEMO-NET-005', NULL),
    ('e0000000-0000-4000-8000-000000000015', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Old Router 01', 'network', 'archived', 'old-rtr-01.demo.invalid', 'DEMO-NET-006', now()),
    ('e0000000-0000-4000-8000-000000000016', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'Workstation 01', 'endpoint', 'active', 'ws-01.demo.invalid', 'DEMO-END-001', NULL),
    ('e0000000-0000-4000-8000-000000000017', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'Workstation 02', 'endpoint', 'active', 'ws-02.demo.invalid', 'DEMO-END-002', NULL),
    ('e0000000-0000-4000-8000-000000000018', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Laptop 01', 'endpoint', 'active', 'laptop-01.demo.invalid', 'DEMO-END-003', NULL),
    ('e0000000-0000-4000-8000-000000000019', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Laptop 02', 'endpoint', 'active', 'laptop-02.demo.invalid', 'DEMO-END-004', NULL),
    ('e0000000-0000-4000-8000-000000000020', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'Printer 01', 'endpoint', 'maintenance', 'printer-01.demo.invalid', 'DEMO-END-005', NULL),
    ('e0000000-0000-4000-8000-000000000021', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Management Server 01', 'server', 'active', 'mgmt-srv-01.demo.invalid', 'DEMO-SRV-006', NULL),
    ('e0000000-0000-4000-8000-000000000022', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Virtualisation Host 01', 'server', 'active', 'virt-host-01.demo.invalid', 'DEMO-SRV-007', NULL),
    ('e0000000-0000-4000-8000-000000000023', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'UPS Unit 01', 'other', 'active', 'ups-01.demo.invalid', 'DEMO-OTH-001', NULL),
    ('e0000000-0000-4000-8000-000000000024', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000003', 'Rack Cabinet 01', 'other', 'active', NULL, 'DEMO-OTH-002', NULL),
    ('e0000000-0000-4000-8000-000000000025', 'c0000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000002', 'Label Printer 01', 'other', 'active', 'label-printer-01.demo.invalid', 'DEMO-OTH-003', NULL)
ON CONFLICT DO NOTHING;

COMMIT;
