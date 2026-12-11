param(
    [switch]$Memory,
    [ValidateSet('fixture', 'hf')][string]$PolicyExtractor = 'fixture',
    [ValidateSet('fixture', 'hf')][string]$DriftProvider = 'fixture'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $projectRoot
foreach ($demoPort in @(8000, 5173)) {
    if (Get-NetTCPConnection -LocalPort $demoPort -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $demoPort is already in use. Stop that server or use the separate-terminal instructions."
    }
}
$pythonPath = Join-Path $projectRoot '.venv/Scripts/python.exe'
$vitePath = Join-Path $projectRoot 'src/frontend/node_modules/vite/bin/vite.js'
if (-not (Test-Path -LiteralPath $pythonPath) -or -not (Test-Path -LiteralPath $vitePath)) {
    throw 'Install requirements-evidence.txt into .venv and run npm ci in src/frontend first.'
}
$runtimePath = Join-Path $projectRoot '.runtime'
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
$env:PYTHONPATH = Join-Path $projectRoot 'src'
$env:EVIDENCE_GRAPH_ENABLED = '1'
$env:EVIDENCE_GRAPH_EXTRACTOR = 'fixture'
$env:POLICY_GRAPH_EXTRACTOR = $PolicyExtractor
$env:DRIFT_AUDIT_PROVIDER = $DriftProvider
$env:EVIDENCE_GRAPH_BACKEND = if ($Memory) { 'memory' } else { 'neo4j' }
$env:POLICY_GRAPH_BACKEND = $env:EVIDENCE_GRAPH_BACKEND
if (-not $Memory) {
    if (-not $env:NEO4J_URI) { $env:NEO4J_URI = 'bolt://127.0.0.1:17687' }
    if (-not $env:NEO4J_USERNAME) { $env:NEO4J_USERNAME = 'neo4j' }
    if (-not $env:NEO4J_PASSWORD) { $env:NEO4J_PASSWORD = if ($env:EVIDENCE_NEO4J_PASSWORD) { $env:EVIDENCE_NEO4J_PASSWORD } else { 'evidence-local-only' } }
}
$apiProcess = $null
$frontendProcess = $null
try {
    $apiProcess = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'policy-api.stdout.log') -RedirectStandardError (Join-Path $runtimePath 'policy-api.stderr.log')
    $nodePath = (Get-Command node -ErrorAction Stop).Source
    $frontendProcess = Start-Process -FilePath $nodePath -ArgumentList @(('"' + $vitePath + '"'), '--host', '127.0.0.1', '--port', '5173', '--strictPort') -WorkingDirectory (Join-Path $projectRoot 'src/frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'policy-ui.stdout.log') -RedirectStandardError (Join-Path $runtimePath 'policy-ui.stderr.log')
    Write-Host 'Local UI: http://localhost:5173'
    Write-Host 'Open Data & graph to add, search, or compare saved sources.'
    Write-Host 'Choose Web extraction audit for the fee-column demo.'
    Write-Host 'Keep this terminal open. Ctrl+C stops both owned servers. Logs: .runtime/'
    while (-not $apiProcess.HasExited -and -not $frontendProcess.HasExited) { Start-Sleep -Seconds 1 }
    throw 'A local server exited; inspect .runtime/policy-*.stderr.log.'
} finally {
    foreach ($ownedProcess in @($apiProcess, $frontendProcess)) {
        if ($null -ne $ownedProcess -and -not $ownedProcess.HasExited) { Stop-Process -Id $ownedProcess.Id -ErrorAction SilentlyContinue }
    }
}
