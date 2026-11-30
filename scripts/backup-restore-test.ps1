$ErrorActionPreference = "Stop"

# End-to-end backup and restore verification (`make backup-restore-test`) in `foliopilot-prodtest`.
# Creates a user, portfolio, and transactions via HTTPS API, runs scripts/backup.sh,
# restores into a new database via scripts/restore.sh, and compares row counts.

$ProjectName = "foliopilot-prodtest"
$ComposeArgs = @("-p", $ProjectName, "-f", "docker-compose.prod.yml", "-f", "docker-compose.prod-local.yml")

function New-RandomHex([int]$ByteCount = 24) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    } finally {
        $rng.Dispose()
    }
    return ([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant()
}

function Assert-CountMatch([string]$Table, [int]$Expected, [int]$Actual) {
    $ok = ($Expected -eq $Actual -and $Actual -gt 0)
    $label = if ($ok) { "PASS" } else { "FAIL" }
    Write-Host "[$label] Table '$Table' | Expected: $Expected | Actual: $Actual"
    if (-not $ok) {
        throw "Row count mismatch for table '$Table' (Expected=$Expected, Actual=$Actual)"
    }
}

$GitBash = "C:\Program Files\Git\bin\bash.exe"
if (-not (Test-Path $GitBash)) {
    throw "Git Bash not found at '$GitBash' to execute scripts/backup.sh and scripts/restore.sh."
}

$TempDir = Join-Path $env:TEMP ("foliopilot-baktest-" + [guid]::NewGuid().ToString("N"))
$BackupDir = Join-Path $TempDir "backups"
New-Item -ItemType Directory -Path $BackupDir | Out-Null
$EnvFile = Join-Path $TempDir "prodtest.env"

$DbPass = New-RandomHex 20
$RedisPass = New-RandomHex 20
$JwtSecret = New-RandomHex 32
$WebhookKey = New-RandomHex 32

$EnvLines = @(
    "DOMAIN=https://localhost:8443",
    "CADDY_TLS_DIRECTIVE=tls internal",
    "CADDY_HTTP_PORT=8080",
    "CADDY_HTTPS_PORT=8443",
    "IMAGE_PREFIX=foliopilot-prodtest",
    "TAG=local",
    "NEXT_PUBLIC_API_URL=https://localhost:8443",
    "APP_NAME=FolioPilot",
    "ENVIRONMENT=production",
    "LOG_LEVEL=INFO",
    "CORS_ORIGINS=https://localhost:8443",
    "TRUST_PROXY_HEADERS=true",
    "POSTGRES_USER=foliopilot_prodtest",
    "POSTGRES_PASSWORD=$DbPass",
    "POSTGRES_DB=foliopilot",
    "REDIS_PASSWORD=$RedisPass",
    "JWT_SECRET=$JwtSecret",
    "JWT_ALGORITHM=HS256",
    "ACCESS_TOKEN_TTL_MINUTES=15",
    "REFRESH_TOKEN_TTL_DAYS=7",
    "REFRESH_GRACE_SECONDS=10",
    "REFRESH_COOKIE_NAME=fp_refresh",
    "WEBHOOK_SIGNING_KEY=$WebhookKey",
    "EMAIL_PROVIDER=none",
    "LLM_PROVIDER=",
    "EMBEDDING_PROVIDER=none"
)
Set-Content -Path $EnvFile -Value $EnvLines -Encoding ascii
$ComposeWithEnv = $ComposeArgs + @("--env-file", $EnvFile)

try {
    Write-Host "=== 1. Starting throwaway prod-test stack for backup/restore test ==="
    docker compose @ComposeWithEnv build
    if ($LASTEXITCODE -ne 0) { throw "Build failed." }

    docker compose @ComposeWithEnv up -d db redis
    for ($i = 0; $i -lt 30; $i++) {
        $dbHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-db-1" 2>$null)
        $redHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-redis-1" 2>$null)
        if ($dbHealth -eq "healthy" -and $redHealth -eq "healthy") { break }
        Start-Sleep -Seconds 2
    }

    docker compose @ComposeWithEnv run --rm -T api alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Migration failed." }

    docker compose @ComposeWithEnv up -d api web caddy
    for ($i = 0; $i -lt 45; $i++) {
        $cHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-caddy-1" 2>$null)
        $aHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-api-1" 2>$null)
        if ($cHealth -eq "healthy" -and $aHealth -eq "healthy") { break }
        Start-Sleep -Seconds 2
    }

    Write-Host "=== 2. Seeding a fund and creating user, portfolio & transactions via API ==="
    docker compose @ComposeWithEnv exec -T db psql -U foliopilot_prodtest -d foliopilot -v ON_ERROR_STOP=1 -c `
      "INSERT INTO funds (id, scheme_code, name, name_normalized, amc, category_raw, asset_class, sub_category, classification_source, plan_type, option_type, latest_nav, latest_nav_date, is_active, is_tracked, first_seen_at, last_seen_at) VALUES (gen_random_uuid(), 122639, 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth', 'parag parikh flexi cap fund direct plan growth', 'PPFAS', 'Equity Scheme - Flexi Cap Fund', 'equity', 'flexi-cap', 'synthetic', 'direct', 'growth', 50.00, '2026-11-01', true, false, now(), now()) ON CONFLICT (scheme_code) DO NOTHING;" | Out-Null

    $Email = "baktest_" + [guid]::NewGuid().ToString("N").Substring(0, 8) + "@example.com"
    $Pass = "BackupTestPass123!"
    $JsonFile = Join-Path $TempDir "payload.json"
    @{ email = $Email; password = $Pass } | ConvertTo-Json -Compress | Set-Content -Path $JsonFile -Encoding ascii
    $RegJson = (curl.exe -sS -k -H "Content-Type: application/json" -H "Origin: https://localhost:8443" --data-binary "@$JsonFile" https://localhost:8443/api/v1/auth/register | ConvertFrom-Json)
    $Token = $RegJson.data.access_token
    if (-not $Token) { throw "Failed to register user via API." }

    @{ name = "Backup Portfolio"; description = "Backup test" } | ConvertTo-Json -Compress | Set-Content -Path $JsonFile -Encoding ascii
    $PortJson = (curl.exe -sS -k -H "Authorization: Bearer $Token" -H "Content-Type: application/json" --data-binary "@$JsonFile" https://localhost:8443/api/v1/portfolios | ConvertFrom-Json)
    $PortId = $PortJson.data.id
    if (-not $PortId) { throw "Failed to create portfolio via API." }

    foreach ($txn in @(
        '{"scheme_code":122639,"txn_type":"buy","units":"100.0000","nav":"50.00","txn_date":"2026-10-01","amount":"5000.00"}',
        '{"scheme_code":122639,"txn_type":"buy","units":"50.0000","nav":"50.00","txn_date":"2026-10-15","amount":"2500.00"}'
    )) {
        Set-Content -Path $JsonFile -Value $txn -Encoding ascii
        $TxnJson = (curl.exe -sS -k -H "Authorization: Bearer $Token" -H "Content-Type: application/json" --data-binary "@$JsonFile" "https://localhost:8443/api/v1/portfolios/$PortId/transactions" | ConvertFrom-Json)
        if (-not $TxnJson.success) { throw "Failed to create transaction via API." }
    }

    $Tables = @("users", "portfolios", "transactions", "funds")
    $ExpectedCounts = @{}
    foreach ($tbl in $Tables) {
        $cnt = [int](docker compose @ComposeWithEnv exec -T db psql -U foliopilot_prodtest -d foliopilot -tAc "SELECT count(*) FROM $tbl;").Trim()
        $ExpectedCounts[$tbl] = $cnt
        Write-Host "[INFO] Source DB '$tbl' row count = $cnt"
    }

    Write-Host "=== 3. Running scripts/backup.sh ==="
    $EnvFilePosix = ($EnvFile -replace "\\", "/")
    $BackupDirPosix = ($BackupDir -replace "\\", "/")
    $env:MSYS_NO_PATHCONV = "1"
    & $GitBash -lc "COMPOSE_PROJECT_NAME='$ProjectName' COMPOSE_FILE='docker-compose.prod.yml' ENV_FILE='$EnvFilePosix' BACKUP_DIR='$BackupDirPosix' bash scripts/backup.sh"
    if ($LASTEXITCODE -ne 0) { throw "scripts/backup.sh failed." }

    $DumpFile = Get-ChildItem -Path $BackupDir -Filter "foliopilot_*.dump" | Select-Object -First 1
    if (-not $DumpFile) { throw "No .dump file produced by scripts/backup.sh." }
    $DumpPosix = ($DumpFile.FullName -replace "\\", "/")

    Write-Host "=== 4. Verifying scripts/restore.sh refuses live overwrite without --confirm-overwrite ==="
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $refusalOut = (& $GitBash -lc "COMPOSE_PROJECT_NAME='$ProjectName' COMPOSE_FILE='docker-compose.prod.yml' ENV_FILE='$EnvFilePosix' bash scripts/restore.sh '$DumpPosix' --target-db foliopilot 2>&1" | Out-String)
    $refusalExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($refusalExit -eq 0 -or -not ($refusalOut -match "REFUSED")) {
        throw "restore.sh should refuse live DB overwrite without --confirm-overwrite."
    }
    Write-Host "[PASS] restore.sh refused live overwrite without --confirm-overwrite."

    Write-Host "=== 5. Dropping live transactions to simulate loss, then restoring backup into NEW DB 'foliopilot_restored' ==="
    docker compose @ComposeWithEnv exec -T db psql -U foliopilot_prodtest -d foliopilot -v ON_ERROR_STOP=1 -c "DELETE FROM transactions;" | Out-Null

    & $GitBash -lc "COMPOSE_PROJECT_NAME='$ProjectName' COMPOSE_FILE='docker-compose.prod.yml' ENV_FILE='$EnvFilePosix' bash scripts/restore.sh '$DumpPosix' --target-db foliopilot_restored"
    if ($LASTEXITCODE -ne 0) { throw "scripts/restore.sh failed." }

    Write-Host "=== 6. Comparing row counts (Expected pre-drop vs Actual in 'foliopilot_restored') ==="
    foreach ($tbl in $Tables) {
        $restoredCnt = [int](docker compose @ComposeWithEnv exec -T db psql -U foliopilot_prodtest -d foliopilot_restored -tAc "SELECT count(*) FROM $tbl;").Trim()
        Assert-CountMatch $tbl $ExpectedCounts[$tbl] $restoredCnt
    }

    Write-Host "`nALL BACKUP-RESTORE CHECKS PASSED!"
} finally {
    Write-Host "=== Tearing down foliopilot-prodtest stack and volumes ==="
    $ErrorActionPreference = "Continue"
    docker compose @ComposeArgs --env-file $EnvFile down -v 2>&1 | Out-Null
    Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
}
