param(
    [string]$TestDbName = "rzmedical_test"
)

$ErrorActionPreference = "Stop"

$E2ERoot = Split-Path -Parent $PSScriptRoot
$ProjectsRoot = Split-Path -Parent $E2ERoot
$AppDir = Join-Path $ProjectsRoot "rzmedical"
$TestDbUrl = "postgresql://postgres:password@localhost:5432/${TestDbName}?schema=public"

Write-Host "=== Démarrage de RZMedical en mode test ($TestDbName) ===" -ForegroundColor Cyan

# 1. Vérifier PostgreSQL
docker compose -f (Join-Path $AppDir "docker-compose.yml") up -d db | Out-Null
docker exec rzmedical_db pg_isready -U postgres *> $null
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL n'est pas démarré. Lancez .\scripts\setup-rzmedical.ps1 d'abord."
}

# 2. Lancer backend (:4000) pointant sur la base de test
$backendDir = Join-Path $AppDir "backend"
$backendCmd = "`$env:DATABASE_URL='$TestDbUrl'; `$env:CORS_ORIGIN='*'; Set-Location '$backendDir'; npm run dev"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd -WindowStyle Normal

# 3. Lancer admin-panel (:3001)
$adminDir = Join-Path $AppDir "admin-panel"
$adminCmd = "Set-Location '$adminDir'; npm run dev -- -p 3001"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $adminCmd -WindowStyle Normal

# 4. Lancer web (:3000) avec --webpack (contournement Turbopack Windows)
$webDir = Join-Path $AppDir "web"
$webCmd = "Set-Location '$webDir'; npx next dev --webpack -p 3000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $webCmd -WindowStyle Normal

# 5. Attendre la disponibilité des 3 services
$endpoints = @(
    @{ Name = "Backend API"; Url = "http://localhost:4000/" },
    @{ Name = "Admin Panel"; Url = "http://localhost:3001/signin" },
    @{ Name = "Boutique Web"; Url = "http://localhost:3000/" }
)

Write-Host "Attente de disponibilité des services..." -ForegroundColor Yellow
foreach ($ep in $endpoints) {
    $ok = $false
    for ($i = 0; $i -lt 45; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri $ep.Url -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 500) {
                $ok = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    if ($ok) {
        Write-Host "✅ $($ep.Name) prêt : $($ep.Url)" -ForegroundColor Green
    } else {
        Write-Warning "⚠️ $($ep.Name) ne répond pas encore sur $($ep.Url) (vérifiez sa fenêtre PowerShell)."
    }
}

