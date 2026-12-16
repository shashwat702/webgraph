# Scripts

Run the launch and research commands from the repository root.

| Script | Purpose |
| --- | --- |
| `start-policy-demo.ps1` | Starts the API and Svelte frontend on Windows. Add `-Memory` for the fixture audit without Neo4j. |
| `start-evidence.ps1` | Starts only the API on Windows. Start Vite separately with `npm.cmd --prefix src/frontend run dev`. |
| `create_evidence_fixtures.py` | Regenerates the synthetic evidence fixtures. |
| `render_policy_results.py` | Renders the policy results document from recorded experiment outputs. |
| `render_conference_results.py` | Builds vector figures, CSVs, and the app benchmark summary from the conference benchmark reports. |
| `capture_conference_ui.mjs` | Captures the running app for the paper and saves the audit and comparison outputs. |
| `verify/` | Checks Neo4j and Hugging Face connectivity for the hosted-model workflow. |
| `diagnostics/` | Inspects installed dependencies and discovers available models. |
| `debug/` | Diagnoses ingestion and graph QA. |
| `finetune_*.py` | Runs optional model fine-tuning with the bundled QA data and full model dependencies. |

See the [app setup](../README.md) and [research guides](../docs) for required
dependencies and example commands.
