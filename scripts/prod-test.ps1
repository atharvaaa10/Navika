$ErrorActionPreference = "Stop"

# Throwaway local production-stack verification script (`make prod-test`).
# Uses isolated project `foliopilot-prodtest` and ports 8080/8443; tears down with `down -v` on exit.

$ProjectName = "foliopilot-prodtest"
$ComposeArgs = @("-p", $ProjectName, "-f", "docker-compose.prod.yml", "-f", "docker-compose.prod-local.yml")

function New-RandomHex([int]$ByteCount = 32) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    } finally {
        $rng.Dispose()
    }
    return ([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant()
}

function Assert-Check([string]$Name, [string]$Expected, [string]$Actual, [bool]$Passed) {
    $status = if ($Passed) { "PASS" } else { "FAIL" }
    Write-Host "[$status] $Name | Expected: $Expected | Actual: $Actual"
    if (-not $Passed) {
        throw "Check failed: $Name (Expected=$Expected, Actual=$Actual)"
    }
}

$TempDir = Join-Path $env:TEMP ("foliopilot-prodtest-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempDir | Out-Null
$EnvFile = Join-Path $TempDir "prodtest.env"
$CookieJar = Join-Path $TempDir "cookies.txt"
$HdrFile = Join-Path $TempDir "headers.txt"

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
    Write-Host "=== 1. Building production images cleanly ==="
    docker compose @ComposeWithEnv build
    if ($LASTEXITCODE -ne 0) { throw "Production image build failed." }

    # Verify image contents exclude secrets/.env/tests/dev-deps and print image sizes
    $apiSizeMb = [math]::Round(((docker image inspect -f "{{.Size}}" foliopilot-prodtest/api:local) / 1MB), 2)
    $webSizeMb = [math]::Round(((docker image inspect -f "{{.Size}}" foliopilot-prodtest/web:local) / 1MB), 2)
    Write-Host "[INFO] Production image sizes: api=${apiSizeMb} MB, web=${webSizeMb} MB"

    $apiLs = (docker run --rm --entrypoint sh foliopilot-prodtest/api:local -c "ls -a /app" | Out-String)
    $webLs = (docker run --rm --entrypoint sh foliopilot-prodtest/web:local -c "ls -a /app" | Out-String)
    $apiClean = (-not ($apiLs -match "(?m)^(\.env|tests)$"))
    $webClean = (-not ($webLs -match "(?m)^(\.env|e2e)$"))
    Assert-Check "API image clean (/app)" "no .env or tests" ("clean=$apiClean") $apiClean
    Assert-Check "Web image clean (/app)" "no .env or e2e" ("clean=$webClean") $webClean

    $noDevPy = ((docker run --rm --entrypoint python foliopilot-prodtest/api:local -c "import importlib.util; print(importlib.util.find_spec('pytest'), importlib.util.find_spec('reportlab'))" | Out-String)).Trim()
    Assert-Check "API image excludes pytest & reportlab" "None None" $noDevPy ($noDevPy -eq "None None")

    Write-Host "=== 2. Testing fail-fast check-config on bad JWT_SECRET ==="
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $badOutput = (docker compose @ComposeWithEnv run --rm --no-deps -T -e JWT_SECRET=too-short api uvicorn --version 2>&1 | Out-String)
    $badExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if (-not ($badOutput -match "JWT_SECRET")) {
        Write-Host "[DEBUG] bad-config output:`n$badOutput"
    }
    Assert-Check "API refuses boot with short JWT_SECRET" "exit!=0 & JWT_SECRET issue" ("exit=$badExit has_msg=" + ($badOutput -match "JWT_SECRET")) ($badExit -ne 0 -and ($badOutput -match "JWT_SECRET"))

    Write-Host "=== 3. Starting DB & Redis and running Alembic migrations ==="
    docker compose @ComposeWithEnv up -d db redis
    if ($LASTEXITCODE -ne 0) { throw "Failed to start db and redis." }

    for ($i = 0; $i -lt 30; $i++) {
        $dbHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-db-1" 2>$null)
        $redHealth = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-redis-1" 2>$null)
        if ($dbHealth -eq "healthy" -and $redHealth -eq "healthy") { break }
        Start-Sleep -Seconds 2
    }

    docker compose @ComposeWithEnv run --rm -T api alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed." }

    Write-Host "=== 4. Starting full production stack ==="
    docker compose @ComposeWithEnv up -d
    if ($LASTEXITCODE -ne 0) { throw "Failed to start full stack." }

    $servicesToCheck = @("api", "web", "worker", "beat", "caddy")
    $allHealthy = $false
    for ($i = 0; $i -lt 45; $i++) {
        $statuses = @()
        foreach ($svc in $servicesToCheck) {
            $st = (docker inspect -f "{{.State.Health.Status}}" "$ProjectName-$svc-1" 2>$null)
            $statuses += "${svc}=$st"
        }
        if (($statuses | Where-Object { $_ -notmatch "=healthy$" }).Count -eq 0) {
            $allHealthy = $true
            break
        }
        Start-Sleep -Seconds 2
    }
    if (-not $allHealthy) {
        Write-Host "[DEBUG] Health statuses: $($statuses -join ', ')"
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        docker compose @ComposeWithEnv logs --tail=30 2>&1 | Out-String | Write-Host
        $ErrorActionPreference = $prevEap
    }
    Assert-Check "All stack containers healthy" "all healthy" ($statuses -join ", ") $allHealthy

    Write-Host "=== 5. Probing Caddy HTTPS endpoint & security headers ==="
    $healthBody = (curl.exe -sS -k -D $HdrFile -w "`nHTTP_CODE:%{http_code}" https://localhost:8443/api/v1/health/ready | Out-String)
    $hdrText = Get-Content $HdrFile -Raw
    $healthOk = ($healthBody -match "HTTP_CODE:200") -and ($healthBody -match '"status":"ready"')
    Assert-Check "Health ready via Caddy" "HTTP 200 ready" ("ok=$healthOk") $healthOk

    foreach ($h in @(
        "strict-transport-security:",
        "x-content-type-options:\s*nosniff",
        "referrer-policy:\s*strict-origin-when-cross-origin",
        "x-frame-options:\s*DENY",
        "permissions-policy:"
    )) {
        $found = ($hdrText -imatch $h)
        Assert-Check "Header $h" "present" ("found=$found") $found
    }

    Write-Host "=== 6. Verifying /docs and /openapi.json disabled (404) ==="
    $docsCode = (curl.exe -s -k -o NUL -w "%{http_code}" https://localhost:8443/api/v1/docs)
    $rootDocsCode = (curl.exe -s -k -o NUL -w "%{http_code}" https://localhost:8443/docs)
    $openApiCode = (curl.exe -s -k -o NUL -w "%{http_code}" https://localhost:8443/openapi.json)
    Assert-Check "/docs disabled" "404" $rootDocsCode ($rootDocsCode -eq "404")
    Assert-Check "/api/v1/docs disabled" "404" $docsCode ($docsCode -eq "404")
    Assert-Check "/openapi.json disabled" "404" $openApiCode ($openApiCode -eq "404")

    Write-Host "=== 7. Verifying Register + Login cookies & Refresh token rotation ==="
    $Email = "prodtest_" + [guid]::NewGuid().ToString("N").Substring(0, 8) + "@example.com"
    $Pass = "ProdTestStrongPass123!"
    $AuthJsonFile = Join-Path $TempDir "auth.json"
    @{ email = $Email; password = $Pass } | ConvertTo-Json -Compress | Set-Content -Path $AuthJsonFile -Encoding ascii

    $regCode = (curl.exe -s -k -o NUL -w "%{http_code}" -H "Content-Type: application/json" -H "Origin: https://localhost:8443" --data-binary "@$AuthJsonFile" https://localhost:8443/api/v1/auth/register)
    Assert-Check "POST /auth/register" "201" $regCode ($regCode -eq "201")

    $loginRes = (curl.exe -sS -k -c $CookieJar -D $HdrFile -H "Content-Type: application/json" -H "Origin: https://localhost:8443" --data-binary "@$AuthJsonFile" -w "`nHTTP_CODE:%{http_code}" https://localhost:8443/api/v1/auth/login | Out-String)
    $loginHdr = Get-Content $HdrFile -Raw
    $cookieOk = ($loginRes -match "HTTP_CODE:200") -and ($loginHdr -imatch "set-cookie:\s*fp_refresh=[^;]+") -and ($loginHdr -imatch "httponly") -and ($loginHdr -imatch "secure") -and ($loginHdr -imatch "samesite=lax") -and ($loginHdr -imatch "path=/api/v1/auth")
    Assert-Check "Login Set-Cookie flags" "HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth" ("ok=$cookieOk") $cookieOk

    $refRes = (curl.exe -sS -k -b $CookieJar -c $CookieJar -X POST -H "Origin: https://localhost:8443" -w "`nHTTP_CODE:%{http_code}" https://localhost:8443/api/v1/auth/refresh | Out-String)
    $refOk = ($refRes -match "HTTP_CODE:200") -and ($refRes -match '"access_token"')
    Assert-Check "POST /auth/refresh with cookie jar" "200 + access_token" ("ok=$refOk") $refOk

    Write-Host "=== 8. Verifying DB & Redis have NO published host ports ==="
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $dbPort = (docker compose @ComposeWithEnv port db 5432 2>&1 | Out-String).Trim()
    $dbBindings = (docker inspect -f "{{json .HostConfig.PortBindings}}" "$ProjectName-db-1" 2>$null | Out-String).Trim()
    $dbUnreachable = (($dbBindings -eq "{}" -or $dbBindings -eq "null") -and ($dbPort -eq "" -or $dbPort -match "invalid IP:0" -or $LASTEXITCODE -ne 0))
    $redisPort = (docker compose @ComposeWithEnv port redis 6379 2>&1 | Out-String).Trim()
    $redisBindings = (docker inspect -f "{{json .HostConfig.PortBindings}}" "$ProjectName-redis-1" 2>$null | Out-String).Trim()
    $redisUnreachable = (($redisBindings -eq "{}" -or $redisBindings -eq "null") -and ($redisPort -eq "" -or $redisPort -match "invalid IP:0" -or $LASTEXITCODE -ne 0))
    $ErrorActionPreference = $prevEap
    Assert-Check "DB host port not published" "no host binding" ("port='$dbPort' bindings=$dbBindings") $dbUnreachable
    Assert-Check "Redis host port not published" "no host binding" ("port='$redisPort' bindings=$redisBindings") $redisUnreachable

    Write-Host "=== 9. Verifying non-root container UIDs ==="
    foreach ($svc in @("api", "worker", "beat", "web")) {
        $uid = (docker compose @ComposeWithEnv exec -T $svc id -u).Trim()
        Assert-Check "$svc runs non-root" "uid != 0" "uid=$uid" ($uid -ne "0" -and [int]$uid -gt 0)
    }

    Write-Host "`nALL PROD-TEST CHECKS PASSED!"
} finally {
    Write-Host "=== Tearing down foliopilot-prodtest stack and volumes ==="
    $ErrorActionPreference = "Continue"
    docker compose @ComposeArgs --env-file $EnvFile down -v 2>&1 | Out-Null
    Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
}
