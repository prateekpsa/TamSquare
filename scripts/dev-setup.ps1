<#
.SYNOPSIS
    Local development setup for TamSquare on Windows. Safe to re-run.

.DESCRIPTION
    1. Checks prerequisites (Python 3.12, Node, Docker, Ollama) and installs uv if missing.
    2. Creates backend/.env from .env.example with random secrets (only if it does not exist).
    3. Starts Postgres 16 + pgvector, Redis and SearXNG in Docker (127.0.0.1 only).
    4. Installs backend dependencies (uv sync) and frontend dependencies (npm).
    5. Waits for Postgres, then runs setup_db_roles (least-privilege app role, when
       DATABASE_OWNER_URL is set), migrate (as the owner), sync_sources and (if the taxonomy
       CSVs exist) load_taxonomy. All are idempotent.
    6. Pulls the Ollama models named in backend/.env if they are missing.
    7. Verifies everything with Django's system check and the local-service tests.

    It does not run create_local_user (asks for a password) or embed_codes (slow); it prints
    both commands at the end.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipFrontend,
    [switch]$SkipModels,
    [switch]$SkipVerify
)

$ErrorActionPreference = 'Stop'
$root     = Split-Path -Parent $PSScriptRoot
$backend  = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$envFile  = Join-Path $backend '.env'
$compose  = Join-Path $root 'infra\docker-compose.dev.yml'

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }

function Invoke-Native([string]$What, [scriptblock]$Block) {
    # Native tools write progress to stderr; do not let PowerShell 5.1 treat that as an error.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $Block; $code = $LASTEXITCODE } finally { $ErrorActionPreference = $previous }
    if ($code -ne 0) { throw "$What failed (exit code $code)" }
}

function New-Secret([int]$Bytes = 32) {
    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()
    return -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

function Read-DotEnv([string]$Path) {
    $values = @{}
    foreach ($line in Get-Content $Path) {
        if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $values[$Matches[1]] = $Matches[2].Trim() }
    }
    return $values
}

# --- 1. Prerequisites ----------------------------------------------------------
Write-Step 'Checking prerequisites'
Invoke-Native 'Python 3.12 check' { py -3.12 --version }
Invoke-Native 'Node check' { node --version }
Invoke-Native 'Docker check (is Docker Desktop running?)' { docker info --format 'Docker {{.ServerVersion}}' }
Invoke-Native 'Ollama check' { ollama --version }

$uvOk = $true
try { Invoke-Native 'uv check' { py -3.12 -m uv --version } } catch { $uvOk = $false }
if (-not $uvOk) {
    Write-Step 'Installing uv for the current user'
    Invoke-Native 'uv install' { py -3.12 -m pip install --user --upgrade uv }
}

# --- 2. backend/.env -----------------------------------------------------------
if (Test-Path $envFile) {
    Write-Step 'backend/.env exists; keeping it'
} else {
    Write-Step 'Creating backend/.env with random secrets'
    $pgPassword    = New-Secret 24
    $redisPassword = New-Secret 24
    $appPassword   = New-Secret 24
    $output = foreach ($line in Get-Content (Join-Path $backend '.env.example')) {
        if ($line -match '^POSTGRES_PASSWORD=')             { "POSTGRES_PASSWORD=$pgPassword" }
        elseif ($line -match '^REDIS_PASSWORD=')            { "REDIS_PASSWORD=$redisPassword" }
        elseif ($line -match '^POSTGRES_APP_PASSWORD=')     { "POSTGRES_APP_PASSWORD=$appPassword" }
        elseif ($line -match '^([A-Z0-9_]+)=__GENERATE__$') { "$($Matches[1])=$(New-Secret 32)" }
        else {
            $line.Replace('__POSTGRES_PASSWORD__', $pgPassword).Replace('__POSTGRES_APP_PASSWORD__', $appPassword).Replace('__REDIS_PASSWORD__', $redisPassword)
        }
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($envFile, (($output -join "`n") + "`n"), $utf8NoBom)
}
$dotenv = Read-DotEnv $envFile
New-Item -ItemType Directory -Force (Join-Path $backend 'var\storage') | Out-Null

# --- 3. Docker services --------------------------------------------------------
Write-Step 'Starting Postgres (pgvector), Redis and SearXNG in Docker'
Invoke-Native 'docker compose up' { docker compose -f $compose --env-file $envFile up -d --wait }

# --- 4. Dependencies -----------------------------------------------------------
Write-Step 'Installing backend dependencies (uv sync)'
Push-Location $backend
try { Invoke-Native 'uv sync' { py -3.12 -m uv sync } } finally { Pop-Location }

if (-not $SkipFrontend -and (Test-Path (Join-Path $frontend 'package.json'))) {
    Write-Step 'Installing frontend dependencies (npm)'
    Push-Location $frontend
    try {
        if (Test-Path 'package-lock.json') { Invoke-Native 'npm ci' { npm ci } }
        else { Invoke-Native 'npm install' { npm install } }
    } finally { Pop-Location }
}

# --- 5. Database ---------------------------------------------------------------
# `up --wait` waits for the health check, but on first start Postgres runs its init scripts on
# a socket-only server; checking over TCP makes sure the real server is up.
Write-Step 'Waiting for Postgres to accept connections'
$pgReady = $false
for ($i = 0; $i -lt 30 -and -not $pgReady; $i++) {
    try {
        Invoke-Native 'pg_isready' {
            docker compose -f $compose --env-file $envFile exec -T postgres `
                sh -c 'pg_isready -q -h 127.0.0.1 -U $POSTGRES_USER -d $POSTGRES_DB' 2>$null | Out-Null
        }
        $pgReady = $true
    } catch { Start-Sleep -Seconds 2 }
}
if (-not $pgReady) { throw 'Postgres did not accept connections within 60 seconds (docker compose logs postgres).' }

Write-Step 'Migrating the database and loading reference data'
Push-Location $backend
try {
    if ($dotenv['DATABASE_OWNER_URL']) {
        # DATABASE_URL is the least-privilege app role (no DDL): create or update it first (the
        # accounts data migration writes through it), migrate as the owner, then re-apply grants.
        Invoke-Native 'setup_db_roles' { py -3.12 -m uv run python manage.py setup_db_roles }
        Invoke-Native 'migrate' { py -3.12 -m uv run python manage.py migrate --noinput --database owner }
        Invoke-Native 'setup_db_roles' { py -3.12 -m uv run python manage.py setup_db_roles }
    } else {
        Invoke-Native 'migrate' { py -3.12 -m uv run python manage.py migrate --noinput }
    }
    Invoke-Native 'sync_sources' { py -3.12 -m uv run python manage.py sync_sources }
    if (Test-Path (Join-Path $backend 'data\taxonomy\*\codes.csv')) {
        Invoke-Native 'load_taxonomy' { py -3.12 -m uv run python manage.py load_taxonomy }
    } else {
        Write-Host '  No data\taxonomy\*\codes.csv found; skipping load_taxonomy.' -ForegroundColor Yellow
        Write-Host '  Run: py -3.12 -m uv run python manage.py fetch_taxonomy, then load_taxonomy.' -ForegroundColor Yellow
    }
} finally { Pop-Location }

# --- 6. Ollama models ----------------------------------------------------------
if (-not $SkipModels) {
    Write-Step 'Checking Ollama models'
    $ollamaUrl = $dotenv['OLLAMA_BASE_URL']
    try { $tags = Invoke-RestMethod -Uri "$ollamaUrl/api/tags" -TimeoutSec 5 }
    catch { throw "Ollama is not answering at $ollamaUrl. Start the Ollama app, then re-run." }
    $installed = @($tags.models | ForEach-Object { $_.name -replace ':latest$', '' })
    foreach ($model in @($dotenv['OLLAMA_CHAT_MODEL'], $dotenv['OLLAMA_EMBED_MODEL'])) {
        $short = $model -replace ':latest$', ''
        if ($installed -contains $short) { Write-Host "  $model present" }
        else { Write-Host "  pulling $model ..."; Invoke-Native "ollama pull $model" { ollama pull $model } }
    }
}

# --- 7. Verify -----------------------------------------------------------------
if (-not $SkipVerify) {
    Write-Step 'Verifying (Django check + local service tests)'
    Push-Location $backend
    try {
        Invoke-Native 'Django system check' { py -3.12 -m uv run python manage.py check }
        $env:TAMSQUARE_SERVICE_TESTS = '1'
        try { Invoke-Native 'pytest' { py -3.12 -m uv run pytest -q } }
        finally { Remove-Item Env:TAMSQUARE_SERVICE_TESTS -ErrorAction SilentlyContinue }
    } finally { Pop-Location }
}

Write-Host "`nTamSquare local setup complete." -ForegroundColor Green
Write-Host 'Next steps (from backend\):'
Write-Host '  Create your sign-in user (asks for a password, at least 12 characters):'
Write-Host '    py -3.12 -m uv run python manage.py create_local_user --email you@company.com --name "Your Name" --role admin'
Write-Host '  Embed industry codes for search (slow on CPU, about an hour; safe to stop and re-run):'
Write-Host '    py -3.12 -m uv run python manage.py embed_codes'
