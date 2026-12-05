# scripts/verify-phase7.ps1
# FolioPilot Phase 7: Comprehensive Verification Script
# Evaluates AI Assistant, Read-Only Tool Calling, Streaming Responses, Usage & Latency Tracking,
# Step 0 carry-over checks, and quality gates.

$ErrorActionPreference = "Continue"

$evidenceDir = "E:\USER\Projects\_evidence"
if (-not (Test-Path $evidenceDir)) {
    New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
}

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$logFile = Join-Path $evidenceDir "verify-phase7-$timestamp.txt"

Write-Host "FolioPilot Phase 7 Verification running..." -ForegroundColor Cyan
Write-Host "Log output will be saved to: $logFile" -ForegroundColor Cyan

$DC = if (Get-Command "docker-compose" -ErrorAction SilentlyContinue) { "docker-compose" } else { "docker compose" }

$global:CheckIndex = 0
$global:VerifyFailureCount = 0

function Run-Step {
    param(
        [string]$Title,
        [scriptblock]$Action,
        [string]$CommandLine
    )
    $global:CheckIndex++
    $header = "`n=== $global:CheckIndex. $Title ==="
    Write-Host $header -ForegroundColor Yellow
    Add-Content -Path $logFile -Value $header

    $cmdLineText = "Command: $CommandLine"
    Write-Host $cmdLineText -ForegroundColor Gray
    Add-Content -Path $logFile -Value $cmdLineText

    cmd /c "exit 0"
    $out = & $Action 2>&1 | Out-String
    $code = $LASTEXITCODE

    # Redact sensitive JWT tokens, passwords, and cookies
    $redacted = $out -replace "eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[REDACTED_JWT]"
    $redacted = $redacted -replace 'fp_refresh=[^;\s]+', 'fp_refresh=[REDACTED_COOKIE]'
    $redacted = $redacted -replace '("password"\s*:\s*)"[^"]+"', '$1"[REDACTED_PASSWORD]"'

    Write-Host $redacted
    Add-Content -Path $logFile -Value $redacted

    $stepFailed = $false
    if ($null -ne $code -and $code -ne 0) {
        $stepFailed = $true
        Write-Host "[FAIL] Non-zero exit code ($code) in step: $Title" -ForegroundColor Red
        Add-Content -Path $logFile -Value "[FAIL] Non-zero exit code ($code) in step: $Title"
    }
    if ($redacted -match '(?m)\bMISMATCH\b') {
        $stepFailed = $true
        Write-Host "[FAIL] Row MISMATCH detected in step: $Title" -ForegroundColor Red
        Add-Content -Path $logFile -Value "[FAIL] Row MISMATCH detected in step: $Title"
    }
    foreach ($m in [regex]::Matches($redacted, 'Expected(?:[^:|`\r\n]*):\s*([^|\r\n]+?)\s*\|\s*Actual(?:[^:|`\r\n]*):\s*([^\r\n]+)')) {
        $expVal = $m.Groups[1].Value.Trim()
        $actVal = $m.Groups[2].Value.Trim()
        if ($expVal -ne $actVal) {
            $stepFailed = $true
            Write-Host "[FAIL] Expected '$expVal' != Actual '$actVal' in step: $Title" -ForegroundColor Red
            Add-Content -Path $logFile -Value "[FAIL] Expected '$expVal' != Actual '$actVal' in step: $Title"
        }
    }
    if ($stepFailed) {
        $global:VerifyFailureCount++
    }

    $exitCodeText = "exit code: $code`n"
    Write-Host $exitCodeText
    Add-Content -Path $logFile -Value $exitCodeText
}

function Run-Sql {
    param(
        [string]$Title,
        [string]$Sql
    )
    Run-Step -Title $Title -CommandLine "psql: $Sql" -Action {
        $Sql | & $DC exec -T db env /bin/sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    }
}

# ==============================================================================
# SECTION A: STEP 0 CARRY-OVER CHECKS
# ==============================================================================
Write-Host "`n--- SECTION A: Step 0 Carry-Over Checks ---" -ForegroundColor Magenta

Run-Step -Title "Git Status Short & Branch" -CommandLine "git status -sb" -Action {
    git status -sb
}

Run-Step -Title "Git Log Recent 20 Commits" -CommandLine "git log --oneline -20" -Action {
    git log --oneline -20
}

Run-Step -Title "Git Branch All" -CommandLine "git branch -a" -Action {
    git branch -a
}

Run-Step -Title "Git Remote Verbose" -CommandLine "git remote -v" -Action {
    git remote -v
}

Run-Step -Title "Verify .env Present, Untracked, and Access Restricted" -CommandLine "Check .env properties and git tracking" -Action {
    $envPath = ".env"
    $envExists = Test-Path $envPath
    $tracked = git ls-files .env
    $acl = (Get-Acl $envPath).AccessToString
    Write-Host "Expected .env Exists: True | Actual: $envExists"
    Write-Host "Expected .env Untracked: True | Actual Untracked: $([string]::IsNullOrEmpty($tracked))"
    Write-Host "File Access Permissions: $acl"
}

Run-Step -Title "Verify No .xlsx Files Tracked by Git" -CommandLine "git ls-files '*.xlsx'" -Action {
    $trackedXlsx = git ls-files "*.xlsx"
    Write-Host "Expected Tracked .xlsx: 0 | Actual: $(if ([string]::IsNullOrEmpty($trackedXlsx)) { '0' } else { $trackedXlsx })"
}

Run-Step -Title "Alembic Migration Current Revision" -CommandLine "alembic current" -Action {
    & $DC exec -T api alembic current
}

Run-Sql -Title "Classification: 26 Reference Funds Table (No Expected Column)" -Sql @"
SELECT
    scheme_code,
    asset_class,
    sub_category,
    classification_source AS source,
    substring(name from 1 for 40) AS name
FROM funds
WHERE scheme_code IN (
    122639, 118989, 111954, 113434, 152957, 113049, 154294,
    153425, 153838, 154723, 154862, 154674, 149454, 150035,
    150085, 150086, 120505, 120503, 120828, 120830, 100033,
    100035, 100037, 100038, 100041, 100042
)
ORDER BY scheme_code;
"@

Run-Step -Title "Live MFAPI Metadata Comparison for 118989 and 122639" -CommandLine "python -c 'fetch and print MFAPI metadata'" -Action {
    $code = @'
import urllib.request, json
for sc in [118989, 122639]:
    try:
        url = f"https://api.mfapi.in/mf/{sc}"
        req = urllib.request.Request(url, headers={"User-Agent": "FolioPilot-Verifier/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())["meta"]
            print(f"Scheme {sc}: Name = {data.get('scheme_name')}")
            print(f"             Category = {data.get('scheme_category')}")
            print(f"             Type = {data.get('scheme_type')}")
    except Exception as e:
        print(f"Scheme {sc}: Error fetching live metadata: {e}")
'@
    & $DC exec -T api python -c $code
}

Run-Step -Title "Phase 4 Worked-Example Exact Holdings Verification (120 units, 6400 cost basis, 53.3333 avg cost)" -CommandLine "python -c 'verify worked-example holdings'" -Action {
    $code = @'
import asyncio
from decimal import Decimal
from pathlib import Path
from app.core.db import get_session_factory
from app.models.portfolio import Portfolio
from app.models.user import User
from app.repositories.transactions import get_portfolio_holdings
from app.services.import_file import inspect_and_read_workbook
from app.services.import_service import ImportService

async def verify():
    factory = get_session_factory()
    async with factory() as session:
        user = User(email="verify_phase7_step0@example.com", password_hash="fake_hash")
        session.add(user)
        await session.flush()
        portfolio = Portfolio(user_id=user.id, name="Step 0 Worked Example Test")
        session.add(portfolio)
        await session.flush()

        path = Path("tests/fixtures/imports/worked-example.xlsx")
        content = path.read_bytes()
        parsed = inspect_and_read_workbook(content, path.name)

        svc = ImportService(session)
        preview = await svc.preview(portfolio.id, user.id, parsed)
        summary = await svc.commit(portfolio.id, user.id, preview.id, preview.plan_fingerprint, False)

        holdings = await get_portfolio_holdings(session, portfolio.id)
        assert len(holdings.items) == 1
        h = holdings.items[0]

        print("=== STEP 0 WORKED-EXAMPLE COMPARISON (Expected vs Actual) ===")
        print(f"Units:        Expected: 120.0000       | Actual: {h.units:.4f}")
        print(f"Cost Basis:   Expected: 6400.00        | Actual: {h.cost_basis:.2f}")
        print(f"Avg Cost NAV: Expected: 53.3333        | Actual: {h.avg_cost_nav:.4f}")

        await session.rollback()

asyncio.run(verify())
'@
    & $DC exec -T api python -c $code
}

# ==============================================================================
# SECTION B: DATABASE SCHEMA & OPENAPI SPECIFICATION
# ==============================================================================
Write-Host "`n--- SECTION B: Database Schema & OpenAPI Spec ---" -ForegroundColor Magenta

Run-Sql -Title "Table Schema: assistant_conversations" -Sql "\d assistant_conversations"
Run-Sql -Title "Table Schema: assistant_messages" -Sql "\d assistant_messages"
Run-Sql -Title "Table Schema: assistant_requests" -Sql "\d assistant_requests"

Run-Step -Title "OpenAPI Schema Phase 7 Endpoints Inspection" -CommandLine "curl.exe -s http://localhost:8000/openapi.json" -Action {
    $openapi = curl.exe -s http://localhost:8000/openapi.json | ConvertFrom-Json
    $phase7Paths = $openapi.paths.PSObject.Properties | Where-Object {
        $_.Name -like "*assistant*"
    }
    foreach ($p in $phase7Paths) {
        Write-Host "Path: $($p.Name)"
        $methods = $p.Value.PSObject.Properties | Select-Object -ExpandProperty Name
        Write-Host "  Methods: $($methods -join ', ')"
    }
}

Run-Step -Title "Verify Cache-Control: no-store on Assistant Status Endpoint" -CommandLine "curl.exe -i http://localhost:8000/api/v1/assistant/status" -Action {
    curl.exe -i -s http://localhost:8000/api/v1/assistant/status
}

# ==============================================================================
# SECTION C: LIVE END-TO-END TEST SUITE
# ==============================================================================
Write-Host "`n--- SECTION C: Live End-to-End Test Suite ---" -ForegroundColor Magenta

Run-Step -Title "Live End-to-End: Assistant Status, SSE Stream, Goal Parsing, Auditing" -CommandLine "docker-compose exec api python scripts/verify_phase7_live.py" -Action {
    & $DC exec -T api python scripts/verify_phase7_live.py
}

# ==============================================================================
# SECTION D: QUALITY GATES & TEST SUITES
# ==============================================================================
Write-Host "`n--- SECTION D: Quality Gates & Test Suites ---" -ForegroundColor Magenta

Run-Step -Title "Backend Linting (Ruff Check)" -CommandLine "ruff check" -Action {
    & $DC exec -T api ruff check .
}

Run-Step -Title "Backend Formatting Check (Ruff Format)" -CommandLine "ruff format --check" -Action {
    & $DC exec -T api ruff format --check .
}

Run-Step -Title "Backend Strict Typecheck (Mypy)" -CommandLine "mypy on Phase 7" -Action {
    & $DC exec -T api mypy app/ai app/schemas/assistant.py app/repositories/assistant.py app/services/assistant_service.py app/api/v1/assistant.py
}

Run-Step -Title "Backend Unit & Integration Tests (Pytest)" -CommandLine "pytest -v" -Action {
    & $DC exec -T api pytest -v
}

Run-Step -Title "Frontend TypeScript Compilation Check (tsc)" -CommandLine "npm run typecheck" -Action {
    Set-Location apps/web
    npm run typecheck
    Set-Location ../..
}

Run-Step -Title "Frontend Linting (ESLint)" -CommandLine "npm run lint" -Action {
    Set-Location apps/web
    npm run lint
    Set-Location ../..
}

Run-Step -Title "Frontend Vitest Test Suite" -CommandLine "npm test -- --run" -Action {
    Set-Location apps/web
    npm test -- --run
    Set-Location ../..
}

Run-Step -Title "Production Next.js Build" -CommandLine "npm run build" -Action {
    Set-Location apps/web
    npm run build
    Set-Location ../..
}

Run-Step -Title "Playwright Phase 7 End-to-End Browser Test" -CommandLine "npx playwright test e2e/phase7-e2e.spec.ts" -Action {
    & $DC exec -T redis redis-cli eval "for _,k in ipairs(redis.call('keys','rl:reg_ip:*')) do redis.call('del',k) end" 0 | Out-Null
    $env:PLAYWRIGHT_BROWSERS_PATH = "D:\caches\playwright"
    Set-Location apps/web
    npx playwright test e2e/phase7-e2e.spec.ts
    Set-Location ../..
}

# ==============================================================================
# SECTION E: EVIDENCE ARTIFACT SUMMARY
# ==============================================================================
Write-Host "`n--- SECTION E: Evidence Verification Complete ---" -ForegroundColor Magenta
Write-Host "Log file written to: $logFile" -ForegroundColor Green
if ($global:VerifyFailureCount -gt 0) {
    Write-Host "VERIFICATION FAILED: $global:VerifyFailureCount step failure(s)/mismatch(es) detected." -ForegroundColor Red
    exit 1
}
exit 0
