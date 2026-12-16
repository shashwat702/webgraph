# WebToGraph

WebToGraph imports public web pages and local files into Neo4j. Search for an
answer with its supporting passage, follow saved edits to a local file, and
inspect what changed and how the app checked it. The Svelte frontend talks to
FastAPI through Vite's local proxy.

## Quick start

Install Python 3.11 or later, Node.js 22 or later with npm, and Docker with the
Compose plugin. Start Docker before running the Compose command. The local
workflow and bundled audit fixtures use no model downloads or cloud keys.

### Windows PowerShell

```powershell
git clone https://github.com/shashwat702/webgraph.git
cd webgraph
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-evidence.txt
npm.cmd --prefix src/frontend ci
docker compose -p evidence-research -f compose.evidence.yml up -d --wait --wait-timeout 90
.\scripts\start-policy-demo.ps1
```

### Linux and macOS

```bash
git clone https://github.com/shashwat702/webgraph.git
cd webgraph
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-evidence.txt
npm --prefix src/frontend ci
docker compose -p evidence-research -f compose.evidence.yml up -d --wait --wait-timeout 90
bash run.sh
```

Open the [app](http://127.0.0.1:5173) or [API documentation](http://127.0.0.1:8000/docs).
Press Ctrl+C in the launcher terminal to stop the app. To stop the database while
keeping the saved data, run `docker compose -p evidence-research -f compose.evidence.yml stop`.

For a Docker-free run of **Web extraction audit** and the bundled comparison
example, skip Compose and launch with `.\scripts\start-policy-demo.ps1 -Memory`
or `bash run.sh --memory`. Memory-mode audit data lasts until the backend exits.
Importing, searching, and comparing your own saved sources requires Neo4j.

## Workspaces

| Workspace | What you can do |
| --- | --- |
| **Data & graph → Local sources** | Import a public HTTPS page or an HTML, CSV, or TXT file up to 2 MiB. Ask questions, save them for future comparisons, and download excerpts or a comparison report. |
| **Web extraction audit** | See the latest operation, the checks it performed, and the evidence it used. Expand the separate Riverbend fee-table example to see what a column swap or a missing field label does to structured extraction. |
| **Research notes** | See recorded fixture results for edge recovery, extraction reuse, and indexed policy evaluation. |
| **Data & graph → Hosted model** | Use Hugging Face models to extract graph data from HTML and CSV and ask questions against a configured Neo4j graph. |

Use **Try comparison example** to see a question's supporting passages across
two versions and download the comparison report. Update
[`src/datalayer/datasources.yml`](src/datalayer/datasources.yml) to change the
bundled source catalog and preselected web pages.

### Find an answer with evidence

1. Enter a site's public HTTPS address and choose **Import website**. Choose
   the site in **Source**, enter a question, and click **Find answer**.
2. WebToGraph ranks passages and can follow up to six relevant site pages across
   two levels using links and the sitemap. Linked content can include HTML,
   plain text, CSV, and the first 24 pages of a text-based PDF. Results cite a
   page, report, or saved excerpt. **Most relevant search** shows the passages
   and links available when the evidence is insufficient for a direct answer.
3. For NSE, try `highest stock price`. The app compares reported closing
   prices for EQ-series stock entries in a dated cash-market report. The
   result names the security, gives the price and trading date, and links to
   the report and the security's NSE page. Publication of the daily report
   determines what date is available.

### Track saved edits and audit the difference

1. For a project file, choose the entry labeled **Project · src/…** after
   importing it from **Bundled websites and files**. For a file elsewhere on
   your computer, choose **Link a local file** in Chrome or Edge. If you
   previously imported a snapshot, select it and choose **Link original file**
   once to continue its version history.
2. Save the file in your editor. **Find answer** and **Compare versions**
   reread the file automatically. A change to the extracted title, headings,
   passage text, or reading order creates a version. Formatting changes that
   preserve the extracted content keep the current version. An open file
   comparison also checks for saved edits.
3. **Compare versions** opens the latest two file versions. Removed words are
   struck through and additions are underlined. With **Save question**, you
   can also see whether the passages retrieved for that question changed.
   Use **Refresh website** to capture another snapshot of a public page.
4. In **Web extraction audit**, **Latest source check** shows the outcome and
   supporting evidence from the last operation in this browser. For a file
   comparison, it shows the version numbers, section heading, and a preview
   of the highlighted change. Open the comparison for the full available
   report.

## Configuration

The launchers use Neo4j at `bolt://127.0.0.1:17687` by default. Neo4j Browser
runs on [port 17474](http://127.0.0.1:17474). The bundled Compose service uses
the user `neo4j` and the development password `evidence-local-only`. Set
`EVIDENCE_NEO4J_PASSWORD` before creating the database volume to choose a different
password. The API accepts `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and
`NEO4J_DATABASE` for an existing instance. See the
[environment example](.env.evidence.example).

For **Hosted model**, install `requirements.txt` into the same virtual
environment. Copy [`src/app/config.example.yml`](src/app/config.example.yml)
to `src/app/config.yml` and enter the graph connection settings. In a root
`.env` file, set `HF_TOKEN` or `HUGGINGFACEHUB_API_TOKEN`. Set `HF_MODEL_ID`
to choose a model. Restart the app after changing these settings.
Git ignores both credential files.

## Checks

Run these commands from the repository root in PowerShell. On Linux or macOS,
use `.venv/bin/python` and `npm`.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix src/frontend run check
npm.cmd --prefix src/frontend run build
```

See [test setup](tests/README.md) for Neo4j integration and browser checks, and
[script usage](scripts/README.md) for launchers, diagnostics, and reports.

## Research and repository layout

Open **Research notes** in the app to view the recorded fixture results.
The repository includes benchmark runners, fixture data, and recorded reports.

| Area | Code and documentation |
| --- | --- |
| Source ingest, comparison, and question evidence | [Local data service](src/services/local_data.py), [source-backed answers](src/services/source_answers.py), and [comparison walkthrough](docs/QUESTION_EVIDENCE.md) |
| Semantic drift and verified graph updates | [Drift audit code](src/drift_audit) and [method and benchmark](docs/SEMANTIC_DRIFT.md) |
| Revision history and extraction caches | [Evidence graph code](src/evidence_graph), [research guide](docs/EVIDENCE_RESEARCH.md), and [results](docs/EVIDENCE_RESULTS.md) |
| Policy changes and budgeted verification | [Policy graph code](src/policy_graph), [research guide](docs/POLICY_RESEARCH.md), and [results](docs/POLICY_RESULTS.md) |
| Research Studio and portable audits | [Earlier interface and audit design](docs/DESIGN_AND_AUDIT.md) and [results](docs/STUDIO_RESULTS.md) |
| App and fixtures | [FastAPI](src/app), [Svelte](src/frontend), [samples](src/data), and [recorded reports](reports) |

The Evidence Lab and Policy Desk guides describe earlier interfaces. Their
backend modules, fixtures, and evaluation reports are included here.

## Attribution and licensing

This project extends [Praveen Singh's LLM-WebToGraph](https://github.com/prvnsingh/LLM-WebToGraph).
The upstream README identifies the project as MIT-licensed. The linked license
file is absent from the upstream repository and the supplied snapshot. See
[attribution and contribution history](ATTRIBUTION.md).
