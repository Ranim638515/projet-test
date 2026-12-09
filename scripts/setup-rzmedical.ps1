param(
    [switch]$ForceInstall,
    [string]$RepoUrl = "https://github.com/emnaghorbel16/rzmedical.git",
    [string]$TestDbName = "rzmedical_test"
)

$ErrorActionPreference = "Stop"

$E2ERoot = Split-Path -Parent $PSScriptRoot
$ProjectsRoot = Split-Path -Parent $E2ERoot
$AppDir = Join-Path $ProjectsRoot "rzmedical"
$TestDbUrl = "postgresql://postgres:password@localhost:5432/${TestDbName}?schema=public"

Write-Host "=== Préparation de RZMedical (dossier voisin : $AppDir) ===" -ForegroundColor Cyan

# 1. Vérifier les prérequis
foreach ($cmd in @("git", "node", "npm", "docker")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "Outil requis manquant dans le PATH : $cmd"
    }
}

# 2. Cloner le dépôt RZMedical s'il n'existe pas encore à côté
if (-not (Test-Path $AppDir)) {
    Write-Host "Clonage de RZMedical dans $AppDir ..." -ForegroundColor Yellow
    git clone --depth 1 $RepoUrl $AppDir
    if ($LASTEXITCODE -ne 0) { throw "Échec du clonage de RZMedical." }
} else {
    Write-Host "Dépôt RZMedical déjà présent : $AppDir" -ForegroundColor Green
    $commit = git -C $AppDir rev-parse --short HEAD 2>$null
    if ($commit) { Write-Host "Commit actuel de RZMedical : $commit" -ForegroundColor DarkGray }
}

# 3. Initialiser les fichiers .env / .env.local s'ils sont absents (sans écraser l'existant)
$envCopies = @(
    @{ Src = Join-Path $AppDir ".env.example"; Dst = Join-Path $AppDir ".env" },
    @{ Src = Join-Path $AppDir "backend\.env.example"; Dst = Join-Path $AppDir "backend\.env" },
    @{ Src = Join-Path $AppDir "admin-panel\.env.example"; Dst = Join-Path $AppDir "admin-panel\.env.local" },
    @{ Src = Join-Path $AppDir "web\.env.example"; Dst = Join-Path $AppDir "web\.env.local" }
)

foreach ($pair in $envCopies) {
    if ((Test-Path $pair.Src) -and -not (Test-Path $pair.Dst)) {
        Copy-Item $pair.Src $pair.Dst
        Write-Host "Créé : $($pair.Dst) (pensez à vérifier les valeurs locales)" -ForegroundColor Yellow
    } else {
        Write-Host "Conservé : $($pair.Dst)" -ForegroundColor DarkGray
    }
}

# 4. Démarrer PostgreSQL via Docker Compose et attendre qu'il soit prêt
Write-Host "Démarrage de PostgreSQL (docker compose up -d db)..." -ForegroundColor Cyan
Push-Location $AppDir
try {
    docker compose up -d db
    if ($LASTEXITCODE -ne 0) { throw "Impossible de démarrer PostgreSQL via Docker Compose." }

    $ready = $false
    for ($i = 0; $i -lt 20; $i++) {
        docker exec rzmedical_db pg_isready -U postgres *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { throw "PostgreSQL n'est pas prêt après 40 secondes." }

    # 5. Créer la base dédiée aux tests si elle n'existe pas (rzmedical_db reste intacte)
    $dbExists = docker exec rzmedical_db psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$TestDbName'"
    if ($dbExists.Trim() -ne "1") {
        Write-Host "Création de la base de test isolée '$TestDbName'..." -ForegroundColor Yellow
        docker exec rzmedical_db psql -U postgres -c "CREATE DATABASE $TestDbName;"
        if ($LASTEXITCODE -ne 0) { throw "Échec de création de la base $TestDbName." }
    } else {
        Write-Host "Base de test '$TestDbName' déjà existante." -ForegroundColor Green
    }
} finally {
    Pop-Location
}

# 6. Installer les dépendances de backend, admin-panel et web
$modules = @(
    @{ Name = "backend"; Path = Join-Path $AppDir "backend" },
    @{ Name = "admin-panel"; Path = Join-Path $AppDir "admin-panel" },
    @{ Name = "web"; Path = Join-Path $AppDir "web" }
)

foreach ($mod in $modules) {
    $nodeModules = Join-Path $mod.Path "node_modules"
    if ($ForceInstall -or -not (Test-Path $nodeModules)) {
        Write-Host "Installation npm dans $($mod.Name)..." -ForegroundColor Cyan
        Push-Location $mod.Path
        try {
            npm ci
            if ($LASTEXITCODE -ne 0) { throw "Échec npm ci dans $($mod.Name)." }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "Dépendances déjà installées : $($mod.Name)" -ForegroundColor Green
    }
}

# 7. Générer Prisma, pousser le schéma sur la base de test et lancer le seed
Write-Host "Initialisation Prisma + Seed sur '$TestDbName'..." -ForegroundColor Cyan
& (Join-Path $PSScriptRoot "reset-db.ps1") -TestDbName $TestDbName

Write-Host "`n=== Préparation terminée ===" -ForegroundColor Green
Write-Host "Prochaine étape : .\scripts\start-rzmedical.ps1" -ForegroundColor Cyan

