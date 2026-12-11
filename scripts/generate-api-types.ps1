<#
.SYNOPSIS
    OpenAPI schema -> TypeScript types for the web clients (api_contracts.md section 13).

.DESCRIPTION
    1. Dumps the drf-spectacular schema to backend/var/openapi.yml (gitignored).
    2. Runs openapi-typescript on it and writes <client>/src/api/generated/schema.ts.

    The output is committed, so a diff in review shows API drift. The hand-written types in
    frontend/src/api/types.ts stay the source for response shapes until the views declare
    response serializers (most responses are still "No response body" in the schema).

.PARAMETER Client
    Which clients to generate for. Defaults to 'frontend'; pass 'frontend','addin' for both.

.EXAMPLE
    ./scripts/generate-api-types.ps1
    npm run generate:api-types      # from frontend/
#>
[CmdletBinding()]
param(
    [ValidateSet('frontend', 'addin')]
    [string[]]$Client = @('frontend')
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$varDir = Join-Path $root 'backend\var'
$schema = Join-Path $varDir 'openapi.yml'
New-Item -ItemType Directory -Force $varDir | Out-Null

Push-Location (Join-Path $root 'backend')
try {
    $env:PYTHONUTF8 = '1'
    # Settings come from backend/.env, like manage.py runserver. No database access is needed.
    py -3.12 -m uv run python manage.py spectacular --file $schema --validate
    if ($LASTEXITCODE -ne 0) { throw 'Schema generation failed' }
} finally { Pop-Location }

foreach ($name in $Client) {
    $dir = Join-Path $root $name
    if (-not (Test-Path (Join-Path $dir 'package.json'))) { Write-Warning "Skipping $name (no package.json)"; continue }
    $out = Join-Path $dir 'src\api\generated\schema.ts'
    New-Item -ItemType Directory -Force (Split-Path $out) | Out-Null
    Push-Location $dir
    try {
        # Run on demand: openapi-typescript 7 needs TypeScript 5, while the apps use TypeScript 7.
        npx --yes openapi-typescript@7 $schema -o $out
        if ($LASTEXITCODE -ne 0) { throw "Type generation failed for $name" }
    } finally { Pop-Location }
}
Write-Host 'API types regenerated.' -ForegroundColor Green
