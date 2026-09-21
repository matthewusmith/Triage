<#
.SYNOPSIS
  Runs the Triage web app against a local LM Studio model instead of the Anthropic API.

.DESCRIPTION
  Sets the environment for THIS PROCESS ONLY (your .env and any normal Claude run are
  untouched), checks that LM Studio is reachable and the model is ready, then starts the
  web app. Results go to ./web-projects-local, kept apart from ./web-projects so
  local-model findings never mix with Claude-produced ones.

  Note: the web app's search still calls Tavily (TAVILY_API_KEY in .env) -- that is a
  separate service from Anthropic and is not free-by-default; check your plan.

.EXAMPLE
  .\start-local.ps1                 # check + start on http://127.0.0.1:5001
  .\start-local.ps1 -CheckOnly      # just verify LM Studio is set up, don't start anything
#>
param(
    [string]$Model = "google/gemma-4-12b-qat",
    [string]$LmStudioUrl = "http://localhost:1234",
    [int]$Port = 5001,
    # LM Studio's "Parallel" slot count for the loaded model (`lms ps`). More workers than
    # slots just queue, so this should match it.
    [int]$Concurrency = 4,
    # Below this the loaded context window is likely to reject real news articles.
    [int]$MinContext = 16384,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$problems = 0

function Fail($msg) { Write-Host "  [X] $msg" -ForegroundColor Red; $script:problems++ }
function Warn($msg) { Write-Host "  [!] $msg" -ForegroundColor Yellow }
function Ok($msg)   { Write-Host "  [OK] $msg" -ForegroundColor Green }

Write-Host "Checking LM Studio at $LmStudioUrl ..."

# 1. Is the server up, and does it know the model?
$models = $null
try {
    $models = (Invoke-RestMethod -Uri "$LmStudioUrl/v1/models" -TimeoutSec 5).data
    Ok "LM Studio server is reachable."
} catch {
    Fail "Can't reach LM Studio. Open LM Studio > Developer tab > Start Server (or run: lms server start)."
}

if ($models) {
    if ($models.id -contains $Model) {
        Ok "Model '$Model' is available."
    } else {
        Fail "Model '$Model' not found. LM Studio offers: $($models.id -join ', ')  (pass -Model <id>)"
    }
}

# 2. Is its context window big enough for real articles?
if ($models -and ($models.id -contains $Model)) {
    try {
        $info = Invoke-RestMethod -Uri "$LmStudioUrl/api/v0/models/$Model" -TimeoutSec 5
        if ($info.state -eq "loaded") {
            $ctx = [int]$info.loaded_context_length
            if ($ctx -lt $MinContext) {
                Warn "Loaded context is only $ctx tokens; longer articles will fail. Reload it larger:"
                Write-Host "        lms unload --all; lms load $Model -c 32768 --parallel $Concurrency --ttl 86400" -ForegroundColor Yellow
            } else {
                Ok "Loaded context length is $ctx tokens."
            }
        } else {
            Warn "Model isn't loaded yet. LM Studio will load it on first use with ITS default context (often 8192), which is too small. Load it first:"
            Write-Host "        lms load $Model -c 32768 --parallel $Concurrency --ttl 86400" -ForegroundColor Yellow
        }
    } catch {
        Warn "Couldn't read the model's loaded context ($($_.Exception.Message))."
    }
}

if ($problems -gt 0) { Write-Host "`nFix the [X] items above and run again." -ForegroundColor Red; exit 1 }
if ($CheckOnly) { Write-Host "`nLM Studio looks ready."; exit 0 }

# 3. Point this process (only) at the local model.
$env:ANTHROPIC_BASE_URL      = $LmStudioUrl
$env:ANTHROPIC_API_KEY       = "lm-studio"   # any non-empty string; LM Studio ignores it
$env:TRIAGE_MODEL            = $Model
$env:TRIAGE_MAX_CONCURRENCY  = "$Concurrency"

Write-Host "`nStarting Triage on http://127.0.0.1:$Port using local model '$Model'"
Write-Host "Projects: .\web-projects-local   (Ctrl+C to stop)`n"
& .\.venv\Scripts\python.exe -m triage webapp --projects-dir .\web-projects-local --port $Port
