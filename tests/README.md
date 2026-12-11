# Tests

From the project root with the research dependencies installed, run
`python -m pytest -q` using the project's virtual environment. Pytest discovers
the local data, evidence, policy, and drift suites via `pytest.ini`. The default
run uses bundled fixtures and skips the optional Neo4j integrations.

To include Neo4j tests, start the bundled database using the root README.
Set the connection settings and enable the integration marker. In PowerShell:

```powershell
$env:NEO4J_URI = 'bolt://127.0.0.1:17687'
$env:NEO4J_USERNAME = 'neo4j'
$env:NEO4J_PASSWORD = 'evidence-local-only'
$env:NEO4J_DATABASE = 'neo4j'
$env:EVIDENCE_TEST_NEO4J = '1'
.\.venv\Scripts\python.exe -m pytest -q -m neo4j
```

For the current browser audit, install Microsoft Edge and the optional
Playwright dependency, start the app with `-Memory`, and run:

```powershell
npm.cmd install --prefix .tools --no-save --package-lock=false playwright-core
node tests/drift/ui-smoke.mjs
```

The test writes a screenshot to `reports/screenshots/drift-audit.png`.
The evidence and policy browser scripts document the earlier Research Studio
interface. The `smoke/` scripts check imports and loaders with the full hosted
model dependencies installed.
