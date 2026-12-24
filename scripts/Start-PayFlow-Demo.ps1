<#  Starts the PayFlow demo (MockLLMProvider) backend and the Vite frontend.
    -Offline    : throwaway mock-embedding index; no .env or network needed
    -NoBrowser  : do not open the frontend
    Production configuration is not changed.  #>
param([switch]$Offline, [switch]$NoBrowser, [int]$BackendPort = 8000, [int]$FrontendPort = 5173)
$ErrorActionPreference = 'Stop'
$onWindows = $env:OS -eq 'Windows_NT'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$runtime = Join-Path $root '.payflow-runtime'
$logs = Join-Path $root 'logs'
$state = Join-Path $runtime 'state.json'

function Fail($message) { Write-Host "ERROR: $message" -ForegroundColor Red; exit 1 }
function Test-PortFree($port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', $port); return $false } catch { return $true } finally { $client.Close() }
}

if (Test-Path $state) { Fail "A launcher state file exists. Run scripts\Stop-PayFlow-Demo.ps1 first." }

$pythonRelative = if ($onWindows) { '.venv\Scripts\python.exe' } else { '.venv/bin/python' }
$python = Join-Path $backend $pythonRelative
if (-not (Test-Path $python)) { Fail "Backend virtual environment not found: backend/$pythonRelative" }
$vite = Join-Path $frontend 'node_modules/vite/bin/vite.js'
if (-not (Test-Path $vite)) { Fail "Frontend dependencies missing. Run: cd frontend; npm ci" }
$node = (Get-Command node -ErrorAction SilentlyContinue).Source
if (-not $node) { Fail "Node.js is not on PATH." }
if (-not $Offline) {
    if (-not (Test-Path (Join-Path $backend '.env'))) { Fail "backend/.env not found (or use -Offline)." }
    Push-Location $backend
    try { & $python scripts/ingest_kb.py --check } finally { Pop-Location }
    if ($LASTEXITCODE -eq 2) { Write-Warning "The index is out of date. Run: python scripts/ingest_kb.py" }
    elseif ($LASTEXITCODE -ne 0) { Fail "The FAISS index could not be loaded." }
}
foreach ($port in @($BackendPort, $FrontendPort)) {
    if (-not (Test-PortFree $port)) { Fail "Port $port is already in use. Nothing was stopped." }
}

New-Item -ItemType Directory -Force -Path $runtime, $logs | Out-Null
$processes = @()
function Start-Tracked($name, $file, $arguments, $directory) {
    $options = @{
        FilePath = $file; ArgumentList = $arguments; WorkingDirectory = $directory; PassThru = $true
        RedirectStandardOutput = (Join-Path $logs "$name.out.log")
        RedirectStandardError = (Join-Path $logs "$name.err.log")
    }
    if ($onWindows) { $options.WindowStyle = 'Hidden' }
    $p = Start-Process @options
    $script:processes += [pscustomobject]@{ name = $name; id = $p.Id; started = $p.StartTime.ToUniversalTime().Ticks.ToString() }
    ConvertTo-Json -InputObject @($script:processes) | Set-Content -Path $state
}
function Wait-Ready($url) {
    for ($i = 0; $i -lt 60; $i++) {
        try { return Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 5 } catch { Start-Sleep -Seconds 1 }
    }
    return $null
}

# Child processes inherit these; the previous values are restored afterwards.
$oldEmbeddings = $env:PAYFLOW_DEMO_EMBEDDINGS
$oldApi = $env:VITE_API_BASE_URL
$oldCors = $env:CORS_ALLOWED_ORIGINS
$ok = $false
try {
    $env:PAYFLOW_DEMO_EMBEDDINGS = if ($Offline) { 'mock' } else { 'gemini' }
    $env:VITE_API_BASE_URL = "http://127.0.0.1:$BackendPort"
    $env:CORS_ALLOWED_ORIGINS = "http://127.0.0.1:$FrontendPort,http://localhost:$FrontendPort"
    Start-Tracked 'backend' $python @('-m', 'uvicorn', 'app.demo:create_demo_app', '--factory', '--host', '127.0.0.1', '--port', "$BackendPort") $backend
    Start-Tracked 'frontend' $node @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', "$FrontendPort", '--strictPort') $frontend

    $health = Wait-Ready "http://127.0.0.1:$BackendPort/health"
    if (-not $health) { throw "Backend did not become ready. See logs/backend.err.log" }
    $info = $health.Content | ConvertFrom-Json
    if ($info.llm_provider -ne 'mock' -or -not $info.index_available) { throw "Unexpected health response: $($health.Content)" }
    if (-not (Wait-Ready "http://127.0.0.1:$FrontendPort")) { throw "Frontend did not become ready. See logs/frontend.err.log" }
    foreach ($entry in $processes) {
        if (-not (Get-Process -Id $entry.id -ErrorAction SilentlyContinue)) { throw "The $($entry.name) process exited. See logs." }
    }
    $ok = $true
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
} finally {
    $env:PAYFLOW_DEMO_EMBEDDINGS = $oldEmbeddings
    $env:VITE_API_BASE_URL = $oldApi
    $env:CORS_ALLOWED_ORIGINS = $oldCors
}
if (-not $ok) { & (Join-Path $PSScriptRoot 'Stop-PayFlow-Demo.ps1'); exit 1 }

Write-Host "DEMO MODE (mock LLM, not ALLaM): $($info.indexed_chunks) chunks, model $($info.llm_model)"
Write-Host "Frontend http://127.0.0.1:$FrontendPort  |  API http://127.0.0.1:$BackendPort  |  logs in $logs"
if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$FrontendPort" }
exit 0
