<#
.SYNOPSIS
    OpenAPI schema -> TypeScript types for frontend/ and addin/ (api_contracts.md §13).
    Useful from Phase 1 onwards, once endpoints exist.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$schema = Join-Path $root 'backend\var\openapi.yml'

Push-Location (Join-Path $root 'backend')
try {
    py -3.12 -m uv run python manage.py spectacular --file $schema --validate
    if ($LASTEXITCODE -ne 0) { throw 'Schema generation failed' }
} finally { Pop-Location }

foreach ($client in 'frontend', 'addin') {
    $dir = Join-Path $root $client
    if (-not (Test-Path (Join-Path $dir 'package.json'))) { continue }
    $out = Join-Path $dir 'src\api\generated\schema.ts'
    New-Item -ItemType Directory -Force (Split-Path $out) | Out-Null
    Push-Location $dir
    try {
        # Run on demand: openapi-typescript 7 needs TypeScript 5, while the apps use TypeScript 7.
        npx --yes openapi-typescript@7 $schema -o $out
        if ($LASTEXITCODE -ne 0) { throw "Type generation failed for $client" }
    } finally { Pop-Location }
}
Write-Host 'API types regenerated.' -ForegroundColor Green
