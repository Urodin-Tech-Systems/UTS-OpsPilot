"""Operator CLI: copy one tenant's rows shared DB -> its tenant DB (SEC-001).

Env: SOURCE_DATABASE_URL (admin, shared DB), TENANT_ADMIN_DATABASE_URL.
Prints a JSON reconciliation report (no secrets). Tenant stays
'provisioning' until this reports reconciled and operator activates it.
Rollback: source untouched; tenant DB can be dropped/reprovisioned.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))
from urllib.parse import quote_plus, urlsplit, urlunsplit

from opspilot_api.tenant_provisioning import migrate_tenant_data, names_for  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--organisation-id", required=True)
    args = ap.parse_args()
    org = UUID(args.organisation_id)
    src = os.environ.get("SOURCE_DATABASE_URL")
    admin = os.environ.get("TENANT_ADMIN_DATABASE_URL")
    if not src or not admin:
        print("SOURCE_DATABASE_URL and TENANT_ADMIN_DATABASE_URL are required", file=sys.stderr)
        return 2
    names = names_for(org)
    p = urlsplit(admin)
    netloc = (
        f"{quote_plus(p.username or 'postgres')}:{quote_plus(p.password or '')}@{p.hostname}:{p.port or 5432}"  # noqa: E501
    )
    tenant_admin = urlunsplit((p.scheme, netloc, f"/{names.db_name}", "", ""))
    report = migrate_tenant_data(  # noqa: E501
        source_url=src, tenant_admin_url=tenant_admin, organisation_id=org
    )
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
