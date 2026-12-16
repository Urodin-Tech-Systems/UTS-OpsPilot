"""Contract checks for the P0.1 runnable demonstration environment.

These checks inspect checked-in packaging/configuration only. Runtime
behaviour (container health, OIDC login, seeded counts) is demonstrated by
`bash scripts/demo/demo.sh up` and reported separately; nothing here claims
runtime evidence.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = (ROOT / "compose.yaml").read_text(encoding="utf-8")
SEED = (ROOT / "scripts/demo/seed-demo.sql").read_text(encoding="utf-8")
REALM = json.loads(
    (ROOT / "infra/keycloak/realm-opspilot-demo.json").read_text(encoding="utf-8")
)


def test_demo_stack_services_are_profile_gated_and_loopback_bound() -> None:
    for service in ("keycloak", "api", "worker", "web", "nginx"):
        assert re.search(rf"^  {service}:\n", COMPOSE, flags=re.MULTILINE)
    assert COMPOSE.count('profiles: ["demo"]') == 5
    # Browser-facing ports stay on loopback; api/web publish nothing.
    assert '"127.0.0.1:${KEYCLOAK_PORT:-8081}:8080"' in COMPOSE
    assert '"127.0.0.1:${NGINX_HTTPS_PORT:-8443}:443"' in COMPOSE
    assert '"127.0.0.1:${NGINX_HTTP_PORT:-8080}:80"' in COMPOSE


def test_demo_dockerfiles_exist_and_run_non_root() -> None:
    api = (ROOT / "apps/api/Dockerfile").read_text(encoding="utf-8")
    web = (ROOT / "apps/web/Dockerfile").read_text(encoding="utf-8")
    assert "uv sync --frozen --no-dev --no-install-project" in api
    assert "USER opspilot" in api
    assert "npm ci" in web
    assert "USER nextjs" in web
    assert 'output: "standalone"' in (
        ROOT / "apps/web/next.config.ts"
    ).read_text(encoding="utf-8")


def test_demo_realm_client_matches_api_oidc_configuration() -> None:
    assert REALM["realm"] == "opspilot-demo"
    clients = {c["clientId"]: c for c in REALM["clients"]}
    client = clients["opspilot-demo"]
    assert client["publicClient"] is False
    assert client["standardFlowEnabled"] is True
    assert client["attributes"]["pkce.code.challenge.method"] == "S256"
    assert (
        "https://localhost:8443/api/v1/auth/oidc/callback"
        in client["redirectUris"]
    )
    # The compose API service must present the same client, issuer and
    # callback; any drift here breaks login rather than silently passing.
    assert "OIDC_CLIENT_ID: opspilot-demo" in COMPOSE
    assert "realms/opspilot-demo" in COMPOSE
    assert "OIDC_CALLBACK_URL: https://localhost:" in COMPOSE


def test_demo_seed_subjects_match_realm_user_ids() -> None:
    realm_user_ids = {u["id"] for u in REALM["users"]}
    assert len(realm_user_ids) == 3
    for user_id in realm_user_ids:
        assert user_id in SEED
    # Seed accounts link to the demo organisation with distinct roles.
    for role in ("'owner'", "'member'", "'viewer'"):
        assert role in SEED


def test_demo_seed_counts_and_idempotency() -> None:
    site_ids = set(re.findall(r"'c1000000-[0-9a-f-]{27}'", SEED))
    asset_ids = set(re.findall(r"'e0000000-[0-9a-f-]{27}'", SEED))
    assert len(site_ids) == 3
    assert len(asset_ids) == 25
    assert SEED.count("ON CONFLICT") >= 6


def test_demo_reset_requires_explicit_confirmation() -> None:
    script = (ROOT / "scripts/demo/demo.sh").read_text(encoding="utf-8")
    assert "DEMO_CONFIRM_RESET=destroy-demo-data" in script
    assert "down -v" in script
    assert "up)" in script and "--build" in script
