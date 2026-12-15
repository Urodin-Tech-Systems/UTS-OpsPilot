"""Operator CLI: provision/suspend/activate/rotate a tenant database (SEC-001).

Env: TENANT_ADMIN_DATABASE_URL (cluster admin -> control-plane DB).
Passwords are written only to --secrets-file (JSON, 0600 where supported),
never printed. After rotation, restart/reload the API or call
TenantDatabaseResolver.invalidate_tenant(org) so pools pick up the new
credential; old pooled connections recycle within pool_recycle seconds.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))
from opspilot_api.tenant_provisioning import (
    provision_tenant,
    rotate_tenant_credential,
    set_tenant_status,
    verify_tenant,
)  # noqa: E402


def _write_secrets(path: str | None, data: dict) -> None:
    if not path:
        return
    p = Path(path)
    existing = {}
    if p.exists():
        try:
            existing = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    existing.update({k: v for k, v in data.items() if v})
    p.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("provision", "suspend", "activate", "rotate", "verify"):
        s = sub.add_parser(name)
        s.add_argument("--organisation-id", required=True)
        s.add_argument("--secrets-file")
        if name == "provision":
            s.add_argument("--no-activate", action="store_true")
    args = ap.parse_args()
    admin_url = os.environ.get("TENANT_ADMIN_DATABASE_URL")
    if not admin_url:
        print("TENANT_ADMIN_DATABASE_URL is required", file=sys.stderr)
        return 2
    org = UUID(args.organisation_id)
    if args.cmd == "provision":
        r = provision_tenant(
            admin_url=admin_url, organisation_id=org, activate=not args.no_activate
        )
        _write_secrets(
            args.secrets_file, {r["credential_env_var"]: r["password"]} if r.get("password") else {}
        )
        print(json.dumps({k: v for k, v in r.items() if k != "password"}))
    elif args.cmd == "rotate":
        r = rotate_tenant_credential(admin_url=admin_url, organisation_id=org)
        _write_secrets(args.secrets_file, {r["credential_env_var"]: r["password"]})
        print(json.dumps({k: v for k, v in r.items() if k != "password"}))
    elif args.cmd == "verify":
        pw = os.environ.get(args.secrets_file or "") or None
        # password supplied via env var named in secrets file is caller concern; use TENANT_DB password env from registry name  # noqa: E501
        from opspilot_api.tenant_provisioning import names_for

        pw = os.environ.get(names_for(org).credential_env_var, "")
        verify_tenant(admin_url=admin_url, organisation_id=org, password=pw)
        print("verified")
    else:
        set_tenant_status(
            admin_url=admin_url,
            organisation_id=org,
            status="suspended" if args.cmd == "suspend" else "active",
        )
        print(args.cmd + "d")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
