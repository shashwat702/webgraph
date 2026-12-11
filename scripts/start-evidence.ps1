param([switch]$Memory, [ValidateSet('fixture', 'hf')][string]$PolicyExtractor = 'fixture')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path '.venv/Scripts/python.exe')) {
    throw 'Create .venv and install requirements-evidence.txt first; see docs/EVIDENCE_RESEARCH.md.'
}
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
$env:EVIDENCE_GRAPH_ENABLED = '1'
$env:EVIDENCE_GRAPH_EXTRACTOR = 'fixture'
$env:POLICY_GRAPH_EXTRACTOR = $PolicyExtractor
if ($Memory) {
    $env:EVIDENCE_GRAPH_BACKEND = 'memory'
    $env:POLICY_GRAPH_BACKEND = 'memory'
} else {
    $env:EVIDENCE_GRAPH_BACKEND = 'neo4j'
    $env:POLICY_GRAPH_BACKEND = 'neo4j'
    if (-not $env:NEO4J_URI) { $env:NEO4J_URI = 'bolt://localhost:17687' }
    if (-not $env:NEO4J_USERNAME) { $env:NEO4J_USERNAME = 'neo4j' }
    if (-not $env:NEO4J_PASSWORD) {
        $env:NEO4J_PASSWORD = if ($env:EVIDENCE_NEO4J_PASSWORD) { $env:EVIDENCE_NEO4J_PASSWORD } else { 'evidence-local-only' }
    }
    if (-not $env:NEO4J_DATABASE) { $env:NEO4J_DATABASE = 'neo4j' }
}
& ./.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
