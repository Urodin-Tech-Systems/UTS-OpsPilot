#requires -Version 5.1
<#
.SYNOPSIS
    Run the OpsPilot browser E2E gate against a disposable local stack.

.DESCRIPTION
    Creates an isolated PostgreSQL container, provisions roles, applies every
    checked-in migration, seeds synthetic fixtures, starts a test-only OIDC
    provider plus the FastAPI app in one container, then runs Playwright from
    the Windows host against a Next.js dev server.

    Everything is local and synthetic. No production database, provider,
    credential or infrastructure is used.

.PARAMETER SkipRun
    Start the stack but do not execute Playwright.

.PARAMETER Keep
    Leave the E2E containers and network running for debugging.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1

.NOTES
    Requires Docker Desktop, Node.js 22 and the Playwright Chromium browser
    (npx playwright install chromium).
#>
[CmdletBinding()]
param(
    [switch]$SkipRun,
    [switch]$Keep
)

$ErrorActionPreference = "Stop"

# Ephemeral test-only key for encrypting synthetic outbound integration secrets.
$IntegrationKeyBytes = New-Object byte[] 32
$IntegrationKeyRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $IntegrationKeyRng.GetBytes($IntegrationKeyBytes)
}
finally {
    $IntegrationKeyRng.Dispose()
}
$IntegrationKey = [Convert]::ToBase64String($IntegrationKeyBytes)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Network = "opspilot-e2e"
$DbContainer = "opspilot-e2e-db"
$ApiContainer = "opspilot-e2e-api"
# Pinned image that already contains uv, so the runner never depends on a
# transient pip install of uv inside a bare Python image.
$ApiImage = "ghcr.io/astral-sh/uv:python3.13-bookworm-slim"
$DbPort = 55474
$WebPort = 3100
$ApiPort = 8010
$StubPort = 9000
$AppDbPassword = "e2e-app-password-2026"
$AuthDbPassword = "e2e-auth-password-2026"
$ControlDbPassword = "e2e-control-password-2026"
$ClientId = "opspilot-e2e"
$ClientSecret = "e2e-client-secret-2026"
$OidcStateSecret = "e2e-oidc-state-secret-0123456789abcdef"
$SessionCsrfSecret = "e2e-session-csrf-secret-0123456789abcdef"

function Invoke-Docker {
    param([string[]]$DockerArgs)
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker $($DockerArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Wait-Http {
    param([string]$Url, [int]$TimeoutSeconds = 180)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                return
            }
        } catch {
            # Not ready yet.
        }
        Start-Sleep -Seconds 2
    }
    throw "Timed out waiting for HTTP 200 from $Url"
}

function Invoke-DbSql {
    param([string]$Sql)
    $output = $Sql | docker exec -i $DbContainer `
        psql -U postgres -d opspilot -v ON_ERROR_STOP=1 -q -A -t -f - 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "psql failed: $output"
    }
    return ($output -join "`n").Trim()
}

function Wait-DbQuery {
    param(
        [string]$Sql,
        [string]$Expected,
        [int]$TimeoutSeconds = 90
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $actual = $null
    while ((Get-Date) -lt $deadline) {
        try {
            $actual = Invoke-DbSql -Sql $Sql
        } catch {
            $actual = $null
        }
        if ($actual -eq $Expected) {
            return
        }
        Start-Sleep -Seconds 1
    }
    throw "Database check did not reach expected value '$Expected' (last '$actual'): $Sql"
}

function Show-FailureLogs {
    foreach ($container in @($DbContainer, $ApiContainer)) {
        $running = & docker ps -a --filter "name=^/${container}$" --format "{{.Names}}" 2>$null
        if ($running -eq $container) {
            Write-Host "--- docker logs $container (last 120 lines) ---" -ForegroundColor Yellow
            & docker logs --tail 120 $container 2>&1 | ForEach-Object { Write-Host $_ }
        }
    }
}

function Remove-E2eResources {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try {
        foreach ($container in @($ApiContainer, $DbContainer)) {
            & docker rm -f $container 2>&1 | Out-Null
        }
        & docker network rm $Network 2>&1 | Out-Null
    } finally {
        $ErrorActionPreference = $previous
    }
}

trap {
    Write-Host "E2E runner failed: $_" -ForegroundColor Red
    Show-FailureLogs
    if (-not $Keep) {
        Remove-E2eResources
    }
    exit 1
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is required but was not found on PATH."
}

Invoke-Docker -DockerArgs @("info") | Out-Null
Remove-E2eResources

Write-Host "Creating isolated Docker network and PostgreSQL container..."
Invoke-Docker -DockerArgs @("network", "create", $Network) | Out-Null
Invoke-Docker -DockerArgs @(
    "run", "-d", "--name", $DbContainer, "--network", $Network,
    "-e", "POSTGRES_DB=opspilot",
    "-e", "POSTGRES_USER=postgres",
    "-e", "POSTGRES_PASSWORD=e2e-postgres-admin-2026",
    "-p", "127.0.0.1:${DbPort}:5432",
    "-v", "$(Join-Path $RepoRoot 'infra/db/migrations'):/migrations:ro",
    "-v", "$(Join-Path $RepoRoot 'scripts'):/scripts:ro",
    "postgres:16-alpine"
) | Out-Null

# Wait for the final database instance, not the temporary initdb instance the
# entrypoint briefly serves on the Unix socket.
Write-Host "Waiting for the final PostgreSQL instance..."
Wait-DbQuery -Sql "SELECT 1" -Expected "1" -TimeoutSeconds 120

Write-Host "Provisioning roles..."
$provision = Get-Content (Join-Path $RepoRoot "infra/db/provision/10_provision_roles.sql") -Raw
$provision | docker exec -i `
    -e APP_DB_PASSWORD=$AppDbPassword `
    -e AUTH_DB_PASSWORD=$AuthDbPassword `
    -e CONTROL_DB_PASSWORD=$ControlDbPassword `
    -e POSTGRES_DB=opspilot `
    $DbContainer psql -U postgres -d opspilot -v ON_ERROR_STOP=1 -q -f -
if ($LASTEXITCODE -ne 0) { throw "Role provisioning failed." }
Wait-DbQuery -Sql "SELECT count(*) FROM pg_roles WHERE rolname IN ('opspilot_app','opspilot_auth','opspilot_auth_login','opspilot_identity_resolver_owner','opspilot_session_fn_owner','opspilot_audit_fn_owner','opspilot_migrator','opspilot_control','opspilot_control_login')" -Expected "9"

Write-Host "Applying all discovered migrations..."
docker exec `
    -e PGUSER=postgres `
    -e PGDATABASE=opspilot `
    -e MIGRATIONS_DIR=/migrations `
    $DbContainer sh /scripts/db/apply-migrations.sh
if ($LASTEXITCODE -ne 0) { throw "Migration runner failed." }
$migrationCount = (Get-ChildItem (Join-Path $RepoRoot "infra/db/migrations") -Filter "*.sql").Count
Wait-DbQuery -Sql "SELECT count(*) FROM schema_migrations" -Expected "$migrationCount"
Wait-DbQuery -Sql "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('sites','assets')" -Expected "2"

Write-Host "Seeding synthetic fixtures..."
$fixtures = Get-Content (Join-Path $RepoRoot "tests/e2e/fixtures.sql") -Raw
$fixtures | docker exec -i $DbContainer psql -U postgres -d opspilot -v ON_ERROR_STOP=1 -q -f -
if ($LASTEXITCODE -ne 0) { throw "Fixture seeding failed." }
Wait-DbQuery -Sql "SELECT count(*) FROM auth.external_identities WHERE issuer = 'http://localhost:9000' AND subject IN ('e2e-user-active','e2e-user-viewer','e2e-user-no-membership','e2e-user-disabled','e2e-user-owner','e2e-user-admin')" -Expected "6"
Wait-DbQuery -Sql "SELECT count(*) FROM sites WHERE organisation_id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' AND id IN ('a1000000-0000-4000-8000-000000000001','a1000000-0000-4000-8000-000000000002')" -Expected "2"
Wait-DbQuery -Sql "SELECT count(*) FROM assets WHERE id = 'a2000000-0000-4000-8000-000000000001'" -Expected "1"

Write-Host "Starting OIDC stub and API container..."
$apiCommand = "set -e; export UV_PROJECT_ENVIRONMENT=/tmp/opspilot-venv UV_CACHE_DIR=/tmp/uv-cache; uv sync --project /workspace --frozen --extra dev --no-install-project --quiet; /tmp/opspilot-venv/bin/python /workspace/tests/e2e/oidc_stub.py & exec /tmp/opspilot-venv/bin/python -m uvicorn opspilot_api.main:app --app-dir apps/api --host 0.0.0.0 --port 8000"
Invoke-Docker -DockerArgs @(
    "run", "-d", "--name", $ApiContainer, "--network", $Network,
    "-p", "127.0.0.1:${ApiPort}:8000",
    "-p", "127.0.0.1:${StubPort}:9000",
    "-v", "${RepoRoot}:/workspace:ro",
    "-w", "/workspace",
    "-e", "DATABASE_URL=postgresql+psycopg://opspilot_app:${AppDbPassword}@${DbContainer}:5432/opspilot",
    "-e", "AUTH_DATABASE_URL=postgresql+psycopg://opspilot_auth_login:${AuthDbPassword}@${DbContainer}:5432/opspilot",
    "-e", "APP_ENV=development",
    "-e", "OIDC_ISSUER=http://localhost:${StubPort}",
    "-e", "OIDC_CLIENT_ID=$ClientId",
    "-e", "OIDC_CLIENT_SECRET=$ClientSecret",
    "-e", "OIDC_CALLBACK_URL=http://localhost:${WebPort}/api/v1/auth/oidc/callback",
    "-e", "OIDC_STATE_SECRET=$OidcStateSecret",
    "-e", "SESSION_CSRF_SECRET=$SessionCsrfSecret",
    "-e", "SESSION_COOKIE_SECURE=false",
    "-e", "OPSPILOT_INTEGRATION_KEY=$IntegrationKey",
    "-e", "PUBLIC_WEB_ORIGIN=http://localhost:${WebPort}",
    "-e", "OIDC_TOKEN_AUTH_METHOD=client_secret_basic",
    "-e", "OIDC_STUB_HOST=0.0.0.0",
    "-e", "OIDC_STUB_PORT=$StubPort",
    "-e", "OIDC_STUB_ISSUER=http://localhost:${StubPort}",
    "-e", "OIDC_STUB_CLIENT_ID=$ClientId",
    "-e", "OIDC_STUB_CLIENT_SECRET=$ClientSecret",
    $ApiImage, "sh", "-c", $apiCommand
) | Out-Null

Write-Host "Waiting for the OIDC stub and API..."
Wait-Http -Url "http://localhost:${StubPort}/health" -TimeoutSeconds 240
Wait-Http -Url "http://localhost:${ApiPort}/api/v1/health/live" -TimeoutSeconds 240
Wait-Http -Url "http://localhost:${ApiPort}/api/v1/health/ready" -TimeoutSeconds 120

if ($SkipRun) {
    Write-Host "Stack ready. Skipping Playwright (-SkipRun)."
    exit 0
}

$env:E2E_DB_CONTAINER = $DbContainer
$env:E2E_BASE_URL = "http://localhost:${WebPort}"
$env:E2E_WEB_PORT = "$WebPort"
$env:OPSPILOT_API_BASE_URL = "http://localhost:${ApiPort}"
$env:OPSPILOT_OIDC_ISSUER = "http://localhost:${StubPort}"
# Always start a fresh Next.js dev server so tests cannot reuse a stale one
# with different environment variables.
$env:E2E_REUSE_SERVER = "0"

try {
    Push-Location (Join-Path $RepoRoot "apps/web")
    npx playwright test
    $testExit = $LASTEXITCODE
} finally {
    Pop-Location
}

if (-not $Keep) {
    Write-Host "Removing E2E resources..."
    Remove-E2eResources
}

exit $testExit
