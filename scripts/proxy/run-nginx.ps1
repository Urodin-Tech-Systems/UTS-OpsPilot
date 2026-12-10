#requires -Version 5.1
<#
.SYNOPSIS
    Run the local Nginx reverse proxy for UTS OpsPilot.

.DESCRIPTION
    Builds a local Nginx image, generates a local-only self-signed certificate if
    needed, validates the rendered configuration, and starts a single Nginx
    container on loopback ports 8080 (HTTP) and 8443 (HTTPS).

    The proxy forwards to the Next.js app and to FastAPI. It does not start,
    stop, recreate or modify the existing PostgreSQL or verification
    containers, and it does not duplicate the database.

.PARAMETER WebUpstream
    Next.js upstream reachable from the container. Default host.docker.internal:3000.

.PARAMETER ApiUpstream
    FastAPI upstream reachable from the container. Default host.docker.internal:8000.

.PARAMETER HttpPort
    Loopback HTTP port. Default 8080.

.PARAMETER HttpsPort
    Loopback HTTPS port. Default 8443.

.PARAMETER OidcStartRate
    Per-source leaky-bucket rate for GET /api/v1/auth/oidc/start. Default 2r/m
    (about 20 starts per 10 minutes).

.PARAMETER OidcStartBurst
    Immediate burst allowance for that route. Default 20.

.PARAMETER Stop
    Remove the proxy container and exit.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/proxy/run-nginx.ps1

.NOTES
    Requires Docker Desktop. The certificate is local-only and untracked.
#>
[CmdletBinding()]
param(
    [string]$WebUpstream = "host.docker.internal:3000",
    [string]$ApiUpstream = "host.docker.internal:8000",
    [int]$HttpPort = 8080,
    [int]$HttpsPort = 8443,
    [string]$ServerName = "localhost",
    [string]$OidcStartRate = "2r/m",
    [int]$OidcStartBurst = 20,
    [switch]$Stop
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Container = "opspilot-nginx"
$Image = "opspilot-nginx:local"
$NginxDir = Join-Path $RepoRoot "infra/nginx"
$CertsDir = Join-Path $NginxDir "certs"
$CertName = "dev.crt"
$KeyName = "dev.key"

function Invoke-Docker {
    param([string[]]$DockerArgs)
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker $($DockerArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is required but was not found on PATH."
}

if ($Stop) {
    & docker rm -f $Container 2>$null | Out-Null
    Write-Host "Removed $Container (if present)."
    exit 0
}

Invoke-Docker -DockerArgs @("info") | Out-Null

if (-not (Test-Path (Join-Path $CertsDir $CertName))) {
    Write-Host "Generating local-only self-signed certificate..."
    $venvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    $certScript = Join-Path $PSScriptRoot "generate-dev-cert.py"
    if (Test-Path $venvPython) {
        & $venvPython $certScript --output-dir $CertsDir --cert-name $CertName --key-name $KeyName
    } else {
        & python $certScript --output-dir $CertsDir --cert-name $CertName --key-name $KeyName
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Certificate generation failed."
    }
}

Write-Host "Building the local Nginx image..."
Invoke-Docker -DockerArgs @("build", "-t", $Image, $NginxDir) | Out-Null

$commonEnv = @(
    "-e", "WEB_UPSTREAM=$WebUpstream",
    "-e", "API_UPSTREAM=$ApiUpstream",
    "-e", "SERVER_NAME=$ServerName",
    "-e", "TLS_CERT_NAME=$CertName",
    "-e", "TLS_KEY_NAME=$KeyName",
    "-e", "OIDC_START_RATE=$OidcStartRate",
    "-e", "OIDC_START_BURST=$OidcStartBurst"
)

Write-Host "Validating the rendered Nginx configuration..."
$validateArgs = @("run", "--rm", "--add-host", "host.docker.internal:host-gateway") +
    $commonEnv + @(
        "-v", "${CertsDir}:/etc/nginx/certs:ro",
        $Image, "nginx", "-t"
    )
Invoke-Docker -DockerArgs $validateArgs

& docker rm -f $Container 2>$null | Out-Null

Write-Host "Starting $Container..."
$runArgs = @(
    "run", "-d", "--name", $Container,
    "--add-host", "host.docker.internal:host-gateway",
    "-p", "127.0.0.1:${HttpPort}:80",
    "-p", "127.0.0.1:${HttpsPort}:443",
    "-v", "${CertsDir}:/etc/nginx/certs:ro"
) + $commonEnv + @($Image)
Invoke-Docker -DockerArgs $runArgs | Out-Null

$deadline = (Get-Date).AddSeconds(60)
$ready = $false
while ((Get-Date) -lt $deadline) {
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:${HttpPort}/nginx-health" -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200) {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $ready) {
    throw "Nginx did not become ready. Inspect with: docker logs $Container"
}

Write-Host ""
Write-Host "Nginx is running."
Write-Host "  HTTP health:  http://127.0.0.1:${HttpPort}/nginx-health"
Write-Host "  HTTPS health: https://127.0.0.1:${HttpsPort}/nginx-health (self-signed)"
Write-Host "  HTTP -> HTTPS redirect: http://127.0.0.1:${HttpPort}/"
Write-Host "  Web upstream: $WebUpstream"
Write-Host "  API upstream (health only): $ApiUpstream"
Write-Host ""
Write-Host "The web and API processes must use the public proxy origin:"
Write-Host "  Web: OPSPILOT_PUBLIC_ORIGIN=https://localhost:${HttpsPort}"
Write-Host "  API: PUBLIC_WEB_ORIGIN=https://localhost:${HttpsPort}"
Write-Host "       TRUSTED_ORIGINS=https://localhost:${HttpsPort} (if set)"
Write-Host "       OIDC_CALLBACK_URL=https://localhost:${HttpsPort}/api/v1/auth/oidc/callback"
Write-Host "Unsafe requests fail closed with 503 ORIGIN_NOT_CONFIGURED when the web"
Write-Host "public origin is missing or invalid. See docs/deployment/DEPLOYMENT-ARCHITECTURE.md."
Write-Host "Stop with: powershell -ExecutionPolicy Bypass -File scripts/proxy/run-nginx.ps1 -Stop"
