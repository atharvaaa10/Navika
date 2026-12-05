<#
.SYNOPSIS
Runs FolioPilot final verification steps A through K, captures redacted raw outputs
to E:\USER\Projects\_evidence\final-<yyyyMMdd-HHmmss>\, and writes summary.md.
#>
param(
    [string[]]$Only = @()
)

$ErrorActionPreference = "Continue"

$Only = @(
    foreach ($entry in $Only) {
        foreach ($part in ($entry -split ',')) {
            if (-not [string]::IsNullOrWhiteSpace($part)) { $part.Trim() }
        }
    }
)

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidenceDir = "E:\USER\Projects\_evidence\final-$timestamp"
New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null

$DC = if (Get-Command "docker-compose" -ErrorAction SilentlyContinue) { "docker-compose" } else { "docker compose" }

$results = [System.Collections.Generic.List[object]]::new()

function Redact-Output {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return "" }
    $r = $Text
    $r = $r -replace 'eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+', '[REDACTED_JWT]'
    $r = $r -replace 'fp_refresh=[^;\s"'']+', 'fp_refresh=[REDACTED_COOKIE]'
    $r = $r -replace '(?i)(Set-Cookie:\s*fp_refresh=)[^;\r\n]+', '$1[REDACTED_COOKIE]'
    $r = $r -replace '(?i)(Authorization:\s*Bearer\s+)[^\s\r\n]+', '$1[REDACTED_TOKEN]'
    $r = $r -replace '(?i)("?(?:password|passwd|secret|jwt_secret|webhook_signing_key|signing_secret|access_token|refresh_token|smtp_password)"?\s*[:=]\s*)"[^"]*"', '$1"[REDACTED]"'
    $r = $r -replace '(?i)((?:postgres(?:ql)?(?:\+asyncpg)?|redis)://[^:/@\s]+:)[^@\s]+(@)', '$1[REDACTED]$2'
    return $r
}

function Parse-KeyCounts {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return "n/a" }
    $counts = [System.Collections.Generic.List[string]]::new()

    if ($Text -match '(\d+\s+passed(?:,\s*\d+\s+(?:failed|skipped|xfailed|xpassed|error(?:s)?))*)') {
        $counts.Add($Matches[1])
    }
    elseif ($Text -match 'Tests\s+(\d+\s+passed[^\r\n]*)') {
        $counts.Add($Matches[1].Trim())
    }
    if ($Text -match '(\d+\s+tests?\s+collected)') {
        $counts.Add($Matches[1])
    }
    if ($Text -match 'Success:\s+no\s+issues\s+found\s+in\s+(\d+)\s+source\s+files') {
        $counts.Add("0 issues / $($Matches[1]) files")
    }
    elseif ($Text -match 'Found\s+(\d+)\s+errors?\s+in\s+(\d+)\s+files') {
        $counts.Add("$($Matches[1]) errors / $($Matches[2]) files")
    }
    if ($Text -match '(\d+)\s+files?\s+checked') {
        $counts.Add("$($Matches[1]) files")
    }
    if ($Text -match '(\d+)/(\d+)\s+passed') {
        $counts.Add("$($Matches[1])/$($Matches[2]) passed")
    }
    if ($Text -match '(\d+)\s+vulnerabilities') {
        $counts.Add("$($Matches[1]) vulnerabilities")
    }
    if ($Text -match 'No\s+known\s+vulnerabilities\s+found') {
        $counts.Add("0 vulnerabilities")
    }
    if ($Text -match 'PASSED:\s*true|All\s+CI\s+eval\s+suites\s+passed') {
        $counts.Add("eval passed")
    }

    if ($counts.Count -eq 0) { return "n/a" }
    return (($counts | Select-Object -Unique) -join "; ")
}

function Should-Run {
    param([string]$StepId)
    if ($Only.Count -eq 0) { return $true }
    foreach ($item in $Only) {
        if ($StepId -eq $item -or $StepId.StartsWith("$item.")) { return $true }
    }
    return $false
}

function Invoke-FinalStep {
    param(
        [string]$StepId,
        [string]$Name,
        [string]$CommandDisplay,
        [string]$FileName,
        [scriptblock]$Action
    )
    if (-not (Should-Run $StepId)) { return }

    Write-Host "`n[$StepId] $Name" -ForegroundColor Cyan
    $outPath = Join-Path $evidenceDir $FileName
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $exitCode = 0

    try {
        cmd /c "exit 0"
        $rawOut = (& $Action 2>&1 | Out-String)
        $exitCode = $LASTEXITCODE
        if ($null -eq $exitCode) { $exitCode = 0 }
    }
    catch {
        $rawOut = ($rawOut + "`nEXCEPTION: " + $_.Exception.Message)
        if ($exitCode -eq 0) { $exitCode = 1 }
    }
    finally {
        $sw.Stop()
    }

    $redacted = Redact-Output $rawOut
    $header = @(
        "Step: $StepId - $Name",
        "Command: $CommandDisplay",
        "ExitCode: $exitCode",
        "DurationSeconds: $([math]::Round($sw.Elapsed.TotalSeconds, 2))",
        ("=" * 72),
        ""
    ) -join "`n"
    Set-Content -Path $outPath -Value ($header + $redacted) -Encoding UTF8

    $keyCount = Parse-KeyCounts $redacted
    $durStr = "$([math]::Round($sw.Elapsed.TotalSeconds, 2))s"

    $color = if ($exitCode -eq 0) { "Green" } else { "Red" }
    Write-Host "  -> exit=$exitCode duration=$durStr counts=$keyCount file=$FileName" -ForegroundColor $color

    $results.Add([PSCustomObject]@{
        Step    = $StepId
        Name    = $Name
        Command = $CommandDisplay
        Exit    = $exitCode
        Duration = $durStr
        Counts  = $keyCount
        File    = $FileName
    })
}

# ---------------------------------------------------------------------------
# STEP A: HYGIENE (NETWORK not needed)
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "A" -Name "Repository Hygiene & Secret Scan" -CommandDisplay "git checks + ls-files + secret scan + top-15 files" -FileName "A-hygiene.txt" -Action {
    $stepFailed = $false

    Write-Host "=== git status -sb ==="
    git status -sb

    Write-Host "`n=== git log --oneline -30 ==="
    git log --oneline -30

    Write-Host "`n=== git branch -a ==="
    git branch -a

    Write-Host "`n=== git remote -v ==="
    git remote -v

    Write-Host "`n=== tracked .env files ==="
    $trackedEnv = git ls-files | findstr /i "\.env"
    $trackedEnv | ForEach-Object { Write-Host $_ }
    $badEnv = $trackedEnv | Where-Object { $_ -and $_ -notin @(".env.example", ".env.prod.example", "apps/web/.env.example") }
    if ($badEnv) {
        Write-Host "[FAIL] Unexpected tracked env files: $($badEnv -join ', ')"
        $stepFailed = $true
    }

    Write-Host "`n=== tracked xlsx/xlsm/pdf files ==="
    $trackedDocs = git ls-files | findstr /i "xlsx xlsm pdf"
    $trackedDocs | ForEach-Object { Write-Host $_ }
    $badDocs = $trackedDocs | Where-Object {
        $_ -and ($_ -match '\.(xlsx|xlsm|pdf)$') -and ($_ -notmatch '^apps/api/(tests|evals)/fixtures/')
    }
    if ($badDocs) {
        Write-Host "[FAIL] Unexpected tracked xlsx/xlsm/pdf outside fixtures: $($badDocs -join ', ')"
        $stepFailed = $true
    }

    Write-Host "`n=== secret scan (tracked files & history) ==="
    if (Get-Command gitleaks -ErrorAction SilentlyContinue) {
        gitleaks detect --source . --redact -v
        if ($LASTEXITCODE -ne 0) { $stepFailed = $true }
    }
    else {
        Write-Host "gitleaks not installed; running regex scan on tracked files and commit diffs (locations only)."
        $secretRegexes = @(
            @{ Name = "PrivateKeyHeader"; Pattern = '-----BEGIN ([A-Z0-9 ]+ )?PRIVATE KEY-----' },
            @{ Name = "AWSKey"; Pattern = 'AKIA[0-9A-Z]{16}' },
            @{ Name = "OpenAIKey"; Pattern = 'sk-[A-Za-z0-9]{20,}' },
            @{ Name = "GitHubPAT"; Pattern = 'ghp_[A-Za-z0-9]{30,}' },
            @{ Name = "SlackToken"; Pattern = 'xox[abp]-' }
        )
        $trackedFiles = git ls-files
        $hits = 0
        foreach ($rel in $trackedFiles) {
            if (-not (Test-Path $rel -PathType Leaf)) { continue }
            if ($rel -match '\.(xlsx|xlsm|pdf|png|jpg|ico|woff2?|db|dump)$') { continue }
            $lines = Get-Content -Path $rel -ErrorAction SilentlyContinue
            for ($idx = 0; $idx -lt $lines.Count; $idx++) {
                $ln = $lines[$idx]
                foreach ($pat in $secretRegexes) {
                    if ($ln -match $pat.Pattern) {
                        Write-Host "FOUND $($pat.Name): ${rel}:$($idx + 1)"
                        $hits++
                    }
                }
                if ($ln -match '(?i)\b(password|passwd|secret_key|jwt_secret|webhook_signing_key|api_key)\b\s*[:=]\s*["'']([^"'']{8,})["'']') {
                    $val = $Matches[2]
                    if (
                        $val -notmatch '\$\{' -and
                        $rel -notmatch '^(apps/(api/tests|web/src/test|web/e2e)|scripts/|\.env\..*example|docs/|Makefile|\.github/)' -and
                        $val -notmatch 'CHANGE_ME|example|placeholder|dev-secret|dev-only|secret-key|redacted'
                    ) {
                        Write-Host "FOUND PasswordAssignment: ${rel}:$($idx + 1)"
                        $hits++
                    }
                }
            }
        }
        Write-Host "Tracked files secret hits: $hits"
        if ($hits -gt 0) { $stepFailed = $true }

        Write-Host "`n=== git history token scan (locations only) ==="
        $combinedHistPat = '(-----BEGIN ([A-Z0-9 ]+ )?PRIVATE KEY-----|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|xox[abp]-)'
        $histHits = 0
        $mLines = git log --all -E -G $combinedHistPat --pretty=format:"COMMIT:%H" --name-only -- . ':!*.json' ':!*.xlsx' ':!*.pdf'
        $curCommit = ""
        foreach ($ml in $mLines) {
            if ($ml -like "COMMIT:*") { $curCommit = $ml }
            elseif (-not [string]::IsNullOrWhiteSpace($ml) -and $ml -ne "scripts/final-check.ps1") {
                Write-Host "HISTORY SecretPattern: $curCommit $ml"
                $histHits++
            }
        }
        Write-Host "History token hits: $histHits"
        if ($histHits -gt 0) { $stepFailed = $true }
    }

    Write-Host "`n=== env files ever committed in git history ==="
    $histEnv = git log --all --diff-filter=A --pretty=format:"" --name-only -- "*.env" ".env*" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    $histEnv | ForEach-Object { Write-Host $_ }
    $badHistEnv = $histEnv | Where-Object { $_ -and $_ -notmatch '\.example$' }
    if ($badHistEnv) {
        Write-Host "[FAIL] .env files found in git history: $($badHistEnv -join ', ')"
        $stepFailed = $true
    }

    Write-Host "`n=== 15 largest tracked files ==="
    git ls-files | ForEach-Object {
        if (Test-Path $_ -PathType Leaf) { Get-Item $_ }
    } | Sort-Object Length -Descending | Select-Object -First 15 |
        ForEach-Object {
            $rel = $_.FullName.Substring($repoRoot.Length + 1).Replace('\', '/')
            "{0,10} bytes  {1}" -f $_.Length, $rel
        }

    if ($stepFailed) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP B: STACK REBUILD, MIGRATIONS, SMOKE & LOG SCAN
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "B" -Name "Stack Rebuild, Migrations, Smoke & Logs" -CommandDisplay "rebuild web/python, migrate, alembic, smoke, ready, logs" -FileName "B-stack.txt" -Action {
    $failed = $false
    Write-Host "=== Rebuilding web ==="
    & $DC up -d --build --no-deps -V web
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== Rebuilding api, worker, beat ==="
    & $DC up -d --build --no-deps -V api worker beat
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== Running alembic upgrade head ==="
    & $DC exec -T api alembic upgrade head
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== Checking alembic current vs heads ==="
    $cur = (& $DC exec -T api alembic current 2>&1 | Out-String).Trim()
    $heads = (& $DC exec -T api alembic heads 2>&1 | Out-String).Trim()
    Write-Host "current: $cur"
    Write-Host "heads:   $heads"
    $headLines = @($heads -split "`n" | Where-Object { $_ -match '\b[0-9a-f]{4,}\b' })
    $curRev = if ($cur -match '\b([0-9a-f]{4,})\b') { $Matches[1] } else { "" }
    $headRev = if ($headLines.Count -eq 1 -and $headLines[0] -match '\b([0-9a-f]{4,})\b') { $Matches[1] } else { "" }
    if ($headLines.Count -ne 1 -or [string]::IsNullOrEmpty($curRev) -or $curRev -ne $headRev) {
        Write-Host "[FAIL] Alembic current ($curRev) != single head ($headRev)"
        $failed = $true
    }

    Write-Host "`n=== Running scripts/smoke.ps1 ==="
    powershell -ExecutionPolicy Bypass -File scripts/smoke.ps1
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== GET /api/v1/health/ready with headers ==="
    curl.exe -i -s http://localhost:8000/api/v1/health/ready
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== docker compose ps ==="
    & $DC ps

    Write-Host "`n=== Log scan (last 50 lines per service; counts and line numbers only) ==="
    $services = @("db", "redis", "api", "worker", "beat", "web")
    foreach ($svc in $services) {
        $lines = @(& $DC logs --tail=50 $svc 2>&1)
        $errLines = [System.Collections.Generic.List[int]]::new()
        $secLines = [System.Collections.Generic.List[int]]::new()
        for ($i = 0; $i -lt $lines.Count; $i++) {
            $ln = [string]$lines[$i]
            if ($ln -match '(?i)(traceback|unhandled|exception|\berror\b|critical)' -and $ln -notmatch '"error":\s*false' -and $ln -notmatch '0 errors') {
                $errLines.Add($i + 1)
            }
            if ($ln -match '(?i)(password=|bearer\s+eyJ|fp_refresh=[^\[;\s]+|jwt_secret=)') {
                $secLines.Add($i + 1)
            }
        }
        Write-Host ("{0,-8}: lines={1} error_lines={2} [{3}] secret_pattern_lines={4} [{5}]" -f `
            $svc, $lines.Count, $errLines.Count, ($errLines -join ','), $secLines.Count, ($secLines -join ','))
        if ($secLines.Count -gt 0) { $failed = $true }
    }

    if ($failed) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP C: DATA FACTS (NETWORK for mfapi)
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "C" -Name "Data Facts, Classification & mfapi" -CommandDisplay "DB classification audit + mfapi 118989/122639 + sha256" -FileName "C-data-facts.txt" -Action {
    $pyCode = @'
import asyncio
import hashlib
import json
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from app.core.db import get_session_factory
from app.models.fund import Fund

CODES = [
    122639, 118989, 111954, 113434, 152957, 113049, 154294,
    153425, 153235, 153234, 153838, 154723, 154503, 153212,
    152306, 153346, 149786, 152127, 154752, 152482, 114984,
    154332, 148382, 153434, 153683, 149221,
]

async def run() -> int:
    failures = 0
    docs_cls = Path("docs/classification.json")
    api_cls = Path("/app/docs/classification.json")
    # In repo mount, docs/classification.json is not mounted unless checked from host; compare via host script too.
    cls_data = json.loads(api_cls.read_text(encoding="utf-8"))
    canonical_subs = {
        entry["sub_category"]
        for entry in cls_data.get("classifications", [])
        if entry.get("sub_category") is not None
    }

    factory = get_session_factory()
    async with factory() as session:
        total_funds = await session.scalar(select(func.count(Fund.id)))
        print(f"Total funds in database: {total_funds}")
        if (total_funds or 0) == 0:
            print("[FAIL] Funds table is empty; run make sync-nav before checking data facts.")
            return 1

        print("\n=== 26 Reference Scheme Codes (no expected column) ===")
        stmt = select(Fund).where(Fund.scheme_code.in_(CODES)).order_by(Fund.scheme_code)
        rows = (await session.execute(stmt)).scalars().all()
        by_code = {r.scheme_code: r for r in rows}
        print(f"{'code':<8} | {'asset_class':<11} | {'sub_category':<16} | {'source':<10} | {'category_raw':<45} | name")
        print("-" * 140)
        for code in CODES:
            f = by_code.get(code)
            if f is None:
                print(f"{code:<8} | MISSING")
                failures += 1
            else:
                cat = (f.category_raw or "")[:45]
                print(f"{f.scheme_code:<8} | {f.asset_class:<11} | {(f.sub_category or ''):<16} | {f.classification_source:<10} | {cat:<45} | {f.name}")

        print("\n=== asset_class x classification_source counts ===")
        res = await session.execute(
            select(Fund.asset_class, Fund.classification_source, func.count(Fund.id))
            .group_by(Fund.asset_class, Fund.classification_source)
            .order_by(Fund.asset_class, Fund.classification_source)
        )
        for ac, src, cnt in res.all():
            print(f"  {ac:<12} | {src:<12} | {cnt}")

        print("\n=== sub_category counts ===")
        res = await session.execute(
            select(Fund.sub_category, func.count(Fund.id))
            .group_by(Fund.sub_category)
            .order_by(func.count(Fund.id).desc())
        )
        outside = []
        for sub, cnt in res.all():
            print(f"  {(sub or 'NULL'):<28} | {cnt}")
            if sub not in canonical_subs:
                outside.append((sub, cnt))

        print(f"\nSub-categories outside docs/classification.json: {len(outside)}")
        for sub, cnt in outside:
            print(f"  [FAIL] outside canonical set: {sub} ({cnt})")
            failures += 1

        fof_bad = await session.scalar(
            text(
                "SELECT count(*) FROM funds "
                "WHERE (category_raw ILIKE '%fof%' OR category_raw ILIKE '%fund of funds%' OR category_raw ILIKE '%solution%') "
                "AND asset_class != 'other'"
            )
        )
        print(f"\nFoF / solution-oriented funds with asset_class != other: {fof_bad} (expected 0)")
        if (fof_bad or 0) != 0:
            print("[FAIL] Non-zero invalid FoF/solution-oriented classification count.")
            failures += 1

        idx_equity_cnt = await session.scalar(
            text(
                "SELECT count(*) FROM funds "
                "WHERE category_raw ILIKE '%index%' "
                "AND sub_category IN ('large-cap', 'mid-cap', 'small-cap', 'flexi-cap')"
            )
        )
        print(f"\nFunds with category_raw ILIKE '%index%' in large-cap/mid-cap/small-cap/flexi-cap: {idx_equity_cnt}")
        idx_examples = (
            await session.execute(
                text(
                    "SELECT scheme_code, name, category_raw, asset_class, sub_category, classification_source "
                    "FROM funds "
                    "WHERE category_raw ILIKE '%index%' "
                    "AND sub_category IN ('large-cap', 'mid-cap', 'small-cap', 'flexi-cap') "
                    "ORDER BY scheme_code LIMIT 20"
                )
            )
        ).all()
        for ex in idx_examples:
            print(f"  {ex[0]} | {ex[3]}/{ex[4]} ({ex[5]}) | {ex[2]} | {ex[1]}")
        if (idx_equity_cnt or 0) > 0:
            failures += 1

        print("\n=== mfapi.in meta vs database row (118989 and 122639) ===")
        async with httpx.AsyncClient(timeout=15.0) as client:
            for code in (118989, 122639):
                db_row = by_code.get(code)
                resp = await client.get(f"https://api.mfapi.in/mf/{code}")
                resp.raise_for_status()
                meta = resp.json().get("meta", {})
                print(f"--- Scheme {code} ---")
                print("  DB:", {
                    "scheme_code": db_row.scheme_code if db_row else None,
                    "name": db_row.name if db_row else None,
                    "category_raw": db_row.category_raw if db_row else None,
                    "asset_class": db_row.asset_class if db_row else None,
                    "sub_category": db_row.sub_category if db_row else None,
                    "classification_source": db_row.classification_source if db_row else None,
                })
                print("  mfapi.meta:", meta)

    return 1 if failures > 0 else 0

raise SystemExit(asyncio.run(run()))
'@
    $tmpPy = Join-Path $repoRoot "apps/api/_tmp_step_c.py"
    Set-Content -Path $tmpPy -Value $pyCode -Encoding UTF8
    $pyExit = 0
    try {
        & $DC exec -T api python _tmp_step_c.py
        $pyExit = $LASTEXITCODE
    }
    finally {
        Remove-Item -Path $tmpPy -Force -ErrorAction SilentlyContinue
    }

    Write-Host "`n=== classification.json SHA-256 comparison ==="
    $hRoot = (Get-FileHash -Path "docs/classification.json" -Algorithm SHA256).Hash
    $hApi = (Get-FileHash -Path "apps/api/docs/classification.json" -Algorithm SHA256).Hash
    Write-Host "docs/classification.json:          $hRoot"
    Write-Host "apps/api/docs/classification.json: $hApi"
    $hashMatch = ($hRoot -eq $hApi)
    Write-Host "Identical: $hashMatch"

    if ($pyExit -ne 0 -or -not $hashMatch) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP D: BACKEND GATES
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "D.1" -Name "Backend ruff check" -CommandDisplay "docker compose exec -T api ruff check ." -FileName "D1-ruff-check.txt" -Action {
    & $DC exec -T api ruff check .
}

Invoke-FinalStep -StepId "D.2" -Name "Backend ruff format --check" -CommandDisplay "docker compose exec -T api ruff format --check ." -FileName "D2-ruff-format.txt" -Action {
    & $DC exec -T api ruff format --check .
}

Invoke-FinalStep -StepId "D.3" -Name "Backend mypy --strict app tests" -CommandDisplay "docker compose exec -T api mypy --strict app tests" -FileName "D3-mypy-strict.txt" -Action {
    & $DC exec -T api mypy --strict app tests
}

Invoke-FinalStep -StepId "D.4" -Name "Backend pytest --collect-only (per-file counts)" -CommandDisplay "docker compose exec -T api pytest --collect-only -q" -FileName "D4-pytest-collect.txt" -Action {
    $lines = & $DC exec -T api pytest --collect-only -q
    $code = $LASTEXITCODE
    $byFile = @{}
    foreach ($ln in $lines) {
        if ($ln -match '^(tests/[^:]+)::') {
            $f = $Matches[1]
            $byFile[$f] = ($byFile[$f] + 1)
        }
    }
    Write-Host "=== Per-file collected test counts ==="
    $byFile.GetEnumerator() | Sort-Object Name | ForEach-Object { "{0,4}  {1}" -f $_.Value, $_.Key }
    Write-Host "`n=== Raw pytest collect tail ==="
    $lines | Select-Object -Last 10
    cmd /c "exit $code"
}

Invoke-FinalStep -StepId "D.5" -Name "Backend full pytest (unit + integration)" -CommandDisplay "docker compose exec -T api pytest -rs --durations=10" -FileName "D5-pytest-full.txt" -Action {
    & $DC exec -T api pytest -rs --durations=10 -q
}

# ---------------------------------------------------------------------------
# STEP E: FRONTEND GATES & CONTRACT DRIFT
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "E.1" -Name "Frontend ESLint" -CommandDisplay "npm --prefix apps/web run lint" -FileName "E1-web-lint.txt" -Action {
    npm --prefix apps/web run lint
}

Invoke-FinalStep -StepId "E.2" -Name "Frontend TypeScript typecheck" -CommandDisplay "npm --prefix apps/web run typecheck" -FileName "E2-web-typecheck.txt" -Action {
    npm --prefix apps/web run typecheck
}

Invoke-FinalStep -StepId "E.3" -Name "Frontend Vitest (--reporter=verbose)" -CommandDisplay "npx vitest run --reporter=verbose (in apps/web)" -FileName "E3-web-vitest.txt" -Action {
    Push-Location apps/web
    try {
        npx vitest run --reporter=verbose
    }
    finally {
        Pop-Location
    }
}

Invoke-FinalStep -StepId "E.4" -Name "Frontend Next.js build & contract check" -CommandDisplay "npm --prefix apps/web run build + make contract + git status" -FileName "E4-web-build-contract.txt" -Action {
    $failed = $false
    npm --prefix apps/web run build
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== Regenerating contract fixtures ==="
    & $DC exec -T api python scripts/generate_contract_fixtures.py
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== git status --short after make contract ==="
    $st = git status --short
    $st | ForEach-Object { Write-Host $_ }
    if (-not [string]::IsNullOrWhiteSpace(($st | Out-String))) {
        Write-Host "[FAIL] Working tree dirty after make contract."
        $failed = $true
    }
    if ($failed) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP F: EARLIER EVIDENCE & MUTATION SCRIPTS
# ---------------------------------------------------------------------------
$fList = Get-ChildItem scripts | Where-Object { $_.Name -like "verify-phase*.ps1" -or $_.Name -like "mutation-check-*.ps1" } | Sort-Object Name
$idxF = 0
foreach ($scriptItem in $fList) {
    $idxF++
    $stepId = "F.$idxF"
    $relScript = "scripts/$($scriptItem.Name)"
    $logName = "F{0:D2}-{1}.txt" -f $idxF, $scriptItem.BaseName
    Invoke-FinalStep -StepId $stepId -Name "Script: $($scriptItem.Name)" -CommandDisplay "powershell -ExecutionPolicy Bypass -File $relScript" -FileName $logName -Action {
        if ($relScript -like "scripts/verify-phase*") {
            & $DC exec -T redis redis-cli EVAL "for _,k in ipairs(redis.call('keys','rl:*')) do redis.call('del',k) end" 0 2>$null | Out-Null
        }
        $beforeStatus = @()
        if ($relScript -like "scripts/mutation-check-*") {
            $beforeStatus = @(git status --short -- apps/ | ForEach-Object { $_.Trim() })
        }
        cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File `"$relScript`" 2>&1"
        $scExit = $LASTEXITCODE
        if ($relScript -like "scripts/mutation-check-*") {
            $afterStatus = @(git status --short -- apps/ | ForEach-Object { $_.Trim() })
            $newDirty = @($afterStatus | Where-Object { $_ -and ($beforeStatus -notcontains $_) })
            if ($newDirty.Count -gt 0) {
                Write-Host "[FAIL] Mutation script left dirty source files:"
                $newDirty | ForEach-Object { Write-Host $_ }
                foreach ($entry in $newDirty) {
                    $pathPart = ($entry -replace '^[MADRCU\?\s]+', '').Trim()
                    if ($entry -notmatch '^\?\?' -and (Test-Path $pathPart)) {
                        git checkout -- $pathPart
                    }
                }
                $scExit = 1
            }
        }
        cmd /c "exit $scExit"
    }.GetNewClosure()
}

# ---------------------------------------------------------------------------
# STEP G: BROWSER E2E TESTS (with temporary fake LLM/Embedding override)
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "G" -Name "Playwright All E2E Specs + Tour Screenshots" -CommandDisplay "PLAYWRIGHT_BROWSERS_PATH=D:\caches\playwright npx playwright test" -FileName "G-playwright-e2e.txt" -Action {
    $overridePath = Join-Path $evidenceDir "compose.e2e-fake.yml"
    @(
        "services:",
        "  api:",
        "    environment:",
        "      LLM_PROVIDER: fake",
        "      EMBEDDING_PROVIDER: fake",
        "  worker:",
        "    environment:",
        "      LLM_PROVIDER: fake",
        "      EMBEDDING_PROVIDER: fake"
    ) | Set-Content -Path $overridePath -Encoding UTF8

    $tourShotsDir = Join-Path $evidenceDir "e2e-tour"
    New-Item -ItemType Directory -Path $tourShotsDir -Force | Out-Null

    $e2eExit = 1
    try {
        Write-Host "=== Enabling temporary LLM_PROVIDER=fake & EMBEDDING_PROVIDER=fake on api & worker ==="
        & $DC -f docker-compose.yml -f $overridePath up -d --no-deps api worker | Out-Host
        for ($w = 0; $w -lt 30; $w++) {
            $code = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8000/api/v1/health/ready
            if ($code -eq "200") { break }
            Start-Sleep -Seconds 2
        }
        & $DC exec -T redis redis-cli EVAL "for _,k in ipairs(redis.call('keys','rl:*')) do redis.call('del',k) end" 0 2>$null | Out-Null

        $prevBrowsers = $env:PLAYWRIGHT_BROWSERS_PATH
        $prevTourDir = $env:TOUR_EVIDENCE_DIR
        $env:PLAYWRIGHT_BROWSERS_PATH = "D:\caches\playwright"
        $env:TOUR_EVIDENCE_DIR = $tourShotsDir
        try {
            Push-Location apps/web
            try {
                npx playwright test
                $e2eExit = $LASTEXITCODE
            }
            finally {
                Pop-Location
            }
        }
        finally {
            $env:PLAYWRIGHT_BROWSERS_PATH = $prevBrowsers
            $env:TOUR_EVIDENCE_DIR = $prevTourDir
        }

        Write-Host "`n=== Tour Screenshots in $tourShotsDir ==="
        Get-ChildItem $tourShotsDir -File | ForEach-Object { Write-Host ("  " + $_.FullName) }
    }
    finally {
        Write-Host "`n=== Restoring api & worker to default .env settings ==="
        & $DC -f docker-compose.yml up -d --no-deps api worker | Out-Host
        for ($w = 0; $w -lt 30; $w++) {
            $code = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8000/api/v1/health/ready
            if ($code -eq "200") { break }
            Start-Sleep -Seconds 2
        }
    }
    cmd /c "exit $e2eExit"
}

# ---------------------------------------------------------------------------
# STEP H: OFFLINE DETERMINISTIC EVALUATIONS
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "H" -Name "Offline Deterministic Evaluations (CI Gate)" -CommandDisplay "eval-seed, eval-retrieval, eval-tools, eval-selftest, eval-calibrate, eval-ci" -FileName "H-evals.txt" -Action {
    $gitSha = (git rev-parse HEAD).Trim()
    $failed = $false
    foreach ($sub in @("seed", "retrieval", "tools", "selftest", "calibrate", "ci")) {
        Write-Host "`n=== python -m app.evals $sub ==="
        & $DC exec -T -e "EVAL_GIT_SHA=$gitSha" api python -m app.evals $sub
        if ($LASTEXITCODE -ne 0) { $failed = $true }
    }

    $scoreDest = Join-Path $evidenceDir "eval-scorecards"
    New-Item -ItemType Directory -Path $scoreDest -Force | Out-Null
    $latestFiles = Get-ChildItem "apps/api/evals/results" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 12
    Write-Host "`n=== Copied Scorecards ($scoreDest) ==="
    foreach ($f in $latestFiles) {
        Copy-Item -Path $f.FullName -Destination (Join-Path $scoreDest $f.Name) -Force
        Write-Host "  $($f.FullName) -> $(Join-Path $scoreDest $f.Name)"
        if ($f.Extension -eq ".json") {
            try {
                $obj = Get-Content $f.FullName -Raw | ConvertFrom-Json
                if ($obj.PSObject.Properties.Name -contains "cases") {
                    $fails = @($obj.cases | Where-Object { $_.passed -eq $false })
                    if ($fails.Count -gt 0) {
                        Write-Host "    Failing cases in $($f.Name):"
                        foreach ($fc in $fails) {
                            Write-Host ("      - id={0} category={1} detail={2}" -f $fc.id, $fc.category, ($fc.reason -or $fc.error -or "failed"))
                        }
                    }
                }
            }
            catch { }
        }
    }

    if ($failed) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP I: PRODUCTION ARTIFACTS & DEV SMOKE RECHECK
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "I" -Name "Production Config Check, Prod Test, Backup/Restore & Dev Smoke" -CommandDisplay "prod check-config + prod-test + backup-restore-test + smoke" -FileName "I-production.txt" -Action {
    $failed = $false
    Write-Host "=== 1. check-config against throwaway production env (synthetic non-secret values) ==="
    $prodCheckPy = @'
from app.core.config import Settings
from app.services.config_check import check_production_config

s = Settings(
    ENVIRONMENT="production",
    OPENAPI_DOCS=False,
    REFRESH_COOKIE_SECURE=True,
    TRUST_PROXY_HEADERS=True,
    JWT_SECRET="SyntheticProdCheckKeyWithMoreThan32Chars01",
    WEBHOOK_SIGNING_KEY="SyntheticWebhookSigningKeyMoreThan32Chars01",
    LLM_PROVIDER="openai_compat",
    LLM_MODEL="gpt-4o-mini",
    LLM_API_KEY="synthetic-llm-key",
    EMBEDDING_PROVIDER="openai_compat",
    EMBEDDING_MODEL="text-embedding-3-small",
    EMBEDDING_BASE_URL="https://api.openai.com/v1",
    EMBEDDING_API_KEY="synthetic-embedding-key",
    CORS_ORIGINS=["https://foliopilot.example.com"],
    DATABASE_URL="postgresql+asyncpg://foliopilot_prod:StrongSyntheticDbPass123!@prod-rds.internal:5432/foliopilot",
    REDIS_URL="redis://:StrongSyntheticRedisPass123!@prod-redis.internal:6379/0",
    EMAIL_PROVIDER="none",
)
issues = check_production_config(s)
print(f"Expected issues: 0 | Actual issues: {len(issues)}")
for issue in issues:
    print(f"  - {issue.name}: {issue.message}")
raise SystemExit(1 if issues else 0)
'@
    $prodCheckPy | & $DC exec -T api python -
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== 2. scripts/prod-test.ps1 ==="
    cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/prod-test.ps1 2>&1"
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== 3. scripts/backup-restore-test.ps1 ==="
    cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/backup-restore-test.ps1 2>&1"
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    Write-Host "`n=== 4. Dev stack smoke check after prod-test ==="
    cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/smoke.ps1 2>&1"
    if ($LASTEXITCODE -ne 0) { $failed = $true }

    if ($failed) { cmd /c "exit 1" } else { cmd /c "exit 0" }
}

# ---------------------------------------------------------------------------
# STEP J: ADVISORY SECURITY AUDITS (NETWORK)
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "J.1" -Name "Advisory npm audit (--omit=dev)" -CommandDisplay "npm --prefix apps/web audit --omit=dev" -FileName "J1-npm-audit.txt" -Action {
    npm --prefix apps/web audit --omit=dev
}

Invoke-FinalStep -StepId "J.2" -Name "Advisory pip-audit (apps/api)" -CommandDisplay "uvx pip-audit on apps/api requirements" -FileName "J2-pip-audit.txt" -Action {
    $reqPath = Join-Path $evidenceDir "api-prod-requirements.txt"
    uv export --directory apps/api --frozen --no-dev --no-hashes -o $reqPath
    if ($LASTEXITCODE -ne 0) { cmd /c "exit 1"; return }
    uvx pip-audit -r $reqPath --progress-spinner off
}

# ---------------------------------------------------------------------------
# STEP K: DISK & DOCKER PRUNE
# ---------------------------------------------------------------------------
Invoke-FinalStep -StepId "K" -Name "Disk & Docker Build Cache Before/After" -CommandDisplay "Get-PSDrive + docker system df + docker builder prune -f + vhdx size" -FileName "K-disk.txt" -Action {
    Write-Host "=== BEFORE docker builder prune -f ==="
    Get-PSDrive C, D | Select-Object Name, @{Name="UsedGB";Expression={[math]::Round($_.Used/1GB,2)}}, @{Name="FreeGB";Expression={[math]::Round($_.Free/1GB,2)}} | Format-Table -AutoSize
    docker system df
    if (Test-Path "D:\DockerDesktopWSL\disk\docker_data.vhdx") {
        Get-Item "D:\DockerDesktopWSL\disk\docker_data.vhdx" | Select-Object FullName, @{Name="SizeGB";Expression={[math]::Round($_.Length/1GB,2)}} | Format-Table -AutoSize
    }

    Write-Host "`n=== Pruning Docker build cache ==="
    docker builder prune -f

    Write-Host "`n=== AFTER docker builder prune -f ==="
    Get-PSDrive C, D | Select-Object Name, @{Name="UsedGB";Expression={[math]::Round($_.Used/1GB,2)}}, @{Name="FreeGB";Expression={[math]::Round($_.Free/1GB,2)}} | Format-Table -AutoSize
    docker system df
    if (Test-Path "D:\DockerDesktopWSL\disk\docker_data.vhdx") {
        Get-Item "D:\DockerDesktopWSL\disk\docker_data.vhdx" | Select-Object FullName, @{Name="SizeGB";Expression={[math]::Round($_.Length/1GB,2)}} | Format-Table -AutoSize
    }
    cmd /c "exit 0"
}

# ---------------------------------------------------------------------------
# SUMMARY REPORT
# ---------------------------------------------------------------------------
$summaryPath = Join-Path $evidenceDir "summary.md"
$failedList = @($results | Where-Object { $_.Exit -ne 0 })

$md = [System.Collections.Generic.List[string]]::new()
$md.Add("# FolioPilot Final Verification Summary")
$md.Add("")
$md.Add("- Generated: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')")
$md.Add("- Evidence Directory: ``$evidenceDir``")
$md.Add("- Git Commit: ``$((git rev-parse --short HEAD).Trim())``")
$md.Add("")
$md.Add("| Step | Name | Command | Exit Code | Duration | Key Counts | Evidence File |")
$md.Add("| --- | --- | --- | ---: | ---: | --- | --- |")
foreach ($r in $results) {
    $cmdEsc = $r.Command -replace '\|', '\\|'
    $md.Add("| $($r.Step) | $($r.Name) | ``$cmdEsc`` | $($r.Exit) | $($r.Duration) | $($r.Counts) | ``$($r.File)`` |")
}
$md.Add("")
$md.Add("## Failed Steps")
if ($failedList.Count -eq 0) {
    $md.Add("None (0 failed steps).")
}
else {
    foreach ($f in $failedList) {
        $md.Add("- **$($f.Step) ($($f.Name))**: exit code $($f.Exit) (see ``$($f.File)``)")
    }
}

Set-Content -Path $summaryPath -Value ($md -join "`n") -Encoding UTF8

Write-Host "`n============================================================" -ForegroundColor Cyan
Write-Host "Final check complete. Summary: $summaryPath" -ForegroundColor Cyan
Write-Host "Failed steps count: $($failedList.Count)" -ForegroundColor $(if ($failedList.Count -eq 0) { "Green" } else { "Red" })
Write-Host "============================================================" -ForegroundColor Cyan

if ($failedList.Count -gt 0) { exit 1 } else { exit 0 }
