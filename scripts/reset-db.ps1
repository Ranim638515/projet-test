param(
    [string]$TestDbName = "rzmedical_test"
)

$ErrorActionPreference = "Stop"

$E2ERoot = Split-Path -Parent $PSScriptRoot
$ProjectsRoot = Split-Path -Parent $E2ERoot
$AppDir = Join-Path $ProjectsRoot "rzmedical"
$BackendDir = Join-Path $AppDir "backend"
$TestDbUrl = "postgresql://postgres:password@localhost:5432/${TestDbName}?schema=public"

if (-not ($TestDbName -match "test")) {
    throw "Sécurité : le nom de la base ($TestDbName) doit contenir 'test' pour éviter d'effacer la base principale."
}

Write-Host "=== Remise à zéro de la base de test '$TestDbName' ===" -ForegroundColor Cyan

# S'assurer que la base existe
$dbExists = docker exec rzmedical_db psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$TestDbName'"
if ($dbExists.Trim() -ne "1") {
    docker exec rzmedical_db psql -U postgres -c "CREATE DATABASE $TestDbName;"
    if ($LASTEXITCODE -ne 0) { throw "Échec création DB $TestDbName." }
}

# Sauvegarder l'éventuelle DATABASE_URL courante et pointer temporairement sur la base de test
$prevDbUrl = $env:DATABASE_URL
$env:DATABASE_URL = $TestDbUrl

Push-Location $BackendDir
try {
    Write-Host "1/4 Génération du client Prisma..." -ForegroundColor DarkCyan
    npx prisma generate
    if ($LASTEXITCODE -ne 0) { throw "Échec prisma generate." }

    Write-Host "2/4 Réinitialisation du schéma (prisma db push --force-reset)..." -ForegroundColor DarkCyan
    npx prisma db push --force-reset
    if ($LASTEXITCODE -ne 0) { throw "Échec prisma db push." }

    Write-Host "3/4 Seed du catalogue produits + exercice fiscal..." -ForegroundColor DarkCyan
    npx tsx prisma/seed.ts
    if ($LASTEXITCODE -ne 0) { Write-Warning "Le seed catalogue a renvoyé un avertissement/erreur (vérifier si accès réseau requis pour les images)." }

    Write-Host "4/4 Seed de l'admin et du client E2E..." -ForegroundColor DarkCyan
    $env:ADMIN_EMAIL = if ($env:E2E_ADMIN_EMAIL) { $env:E2E_ADMIN_EMAIL } else { "admin@randzmedical.com" }
    $env:ADMIN_PASSWORD = if ($env:E2E_ADMIN_PASSWORD) { $env:E2E_ADMIN_PASSWORD } else { "Admin@RZ2024!" }
    npx tsx src/seed-admin.ts
    if ($LASTEXITCODE -ne 0) { throw "Échec seed-admin.ts." }

    # Créer un compte client de test + exercice fiscal actif si absent
    $seedClientScript = Join-Path $PSScriptRoot "seed-test-client.ts"
    npx tsx $seedClientScript
    if ($LASTEXITCODE -ne 0) { throw "Échec seed-test-client.ts." }
} finally {
    Pop-Location
    $env:DATABASE_URL = $prevDbUrl
}

Write-Host "=== Base de test '$TestDbName' prête et propre ===" -ForegroundColor Green
