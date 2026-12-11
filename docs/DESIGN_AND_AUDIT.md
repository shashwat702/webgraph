# Research Studio: interface and workflow upgrade

The frontend now has one application shell: overview, policy desk, evidence lab,
the retained data/graph tools, and research notes. The original FastAPI ingestion
and QA entry points remain unchanged. All work is local and unpushed.

## Visual system

The interface uses a cool neutral canvas, an ink sidebar, white working surfaces,
and restrained blue-to-teal gradients. Gradients identify the brand and the
introductory workflow; they do not obscure tables or evidence. A shared status
component gives consistent meaning to color, always accompanied by text:

| Color | Meaning |
| --- | --- |
| Blue | Primary action, navigation, new evaluation work |
| Teal | Supported evidence, satisfied rules, eligible decisions |
| Amber | Missing, pending, conflicting or unsupported evidence; review needed |
| Rose | Failed extraction, rejected operations or an unsatisfied rule |
| Slate | Historical, reused or informational state |

The overview reads real workspace counts and recent job outcomes from the API.
Its policy-change illustration is explicitly labeled an example. There are no
fabricated charts, growth rates or applicant counts. Local fonts, code-drawn SVG
icons and a bundled favicon keep the interface usable without remote assets.
Responsive navigation, text labels, visible keyboard focus and reduced-motion
support accompany the redesign. Existing model-backed tools have their own page
instead of competing with every research view on the same screen.

Desktop and mobile previews are saved in `reports/screenshots/`. The recorded
browser walkthrough checks the actual rendered interface and its downloaded file.

## Indexed verification, not full-cohort reevaluation

Previously every verification step reevaluated the entire pinned cohort and
regenerated its finalized proofs. The planner now maintains a persisted reverse
index from all scoped lookup keys to applicant IDs. It includes missing-evidence
and conflict watches from the start, not only positively supported claims.

Each projection produces per-lookup signatures covering normalized evidence,
source/occurrence provenance and conservative uncertainty guards. A step compares
these signatures with its prior projection, selects applicants watching changed
keys, and reuses the other case records. Unsupported or ambiguous applicability
retains the existing conservative coverage rules. No-change preflight refreshes
do not repeat decision work. Extraction scheduling and the hard call budget are
unchanged.

An unchanged finalized case retains its original proof checkpoint. That checkpoint
already covers all remaining uncertainty under the pinned manifest; it is not
silently relabeled as a newly verified result. The export includes every referenced
checkpoint so these reused proofs can still be replayed. A later change to a
profile's own dependency invalidates it and produces a new decision/proof record.

Run the comparison:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m policy_graph.architecture_benchmark
```

The report `reports/architecture-upgrade.json` compares full and indexed evaluation
from identical cloned source records, caches, cohorts and deterministic responses.
Evaluation totals count the primary evaluator, including the initial cohort pass;
independent proof replay is validated separately and included in runtime. It checks outcome, rule-result
and citation-ID agreement and independently replays finalized proofs. Timing
includes planning, checkpoints and proof generation, but excludes the shared
baseline preparation. These are single-run synthetic measurements, not production
throughput claims. The original scheduler comparisons remain in the earlier
policy report; this upgrade changes evaluation work rather than its heuristic.

## Portable audit bundles

In **Policy desk → Budget verification**, create or load a run, then select
**Export offline audit bundle**. The backend gathers its immutable run pins, HTML
observations, current and historical proof checkpoints, and current/baseline proof
records. It checks the bundle before returning the download.

The JSON artifact is content-addressed and carries its recorded attempt ledger,
finalized cases and pending cases. It is a concrete handoff artifact: the reviewer
can reproduce the proof checks without the original Neo4j database or a cloud key.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m policy_graph.audit verify path/to/downloaded-bundle.json
```

Verification reconstructs a temporary in-memory repository, binds observation IDs
to HTML hashes, reparses the source blocks, checks complete manifest/unit coverage,
reconciles the recorded budget, and runs the existing independent checker. Current
final decisions must be bound to the correct applicant and run proof. Pending-only
bundles still undergo source and checkpoint coverage checks.

The API sends the canonical JSON file as a lossless string. This matters because
JavaScript reserialization would turn numbers such as `70.0` into `70`, changing
the existing Python proof hashes. The download preserves those values exactly;
the browser-downloaded file is also tested with the offline CLI. Keep the artifact
unmodified. It is a versioned Python-compatible audit format, not a claim of a
universal cross-language canonicalization standard.

The bundle is not a digital signature, an attestation of provider billing, or a
proof that a university's source is correct. It certifies replay within the
supported pinned policy model and validated evidence. Administrators rewriting
the entire corpus and all references are outside its integrity guarantee. Profiles
and source text are included in the export; the bundled cohorts are synthetic.

## Reproduce the interface checks

After local setup from `docs/POLICY_RESEARCH.md`:

```powershell
./scripts/start-policy-demo.ps1 -Memory
# In another terminal:
node tests/policy/design-smoke.mjs
./.venv/Scripts/python -m policy_graph.audit verify reports/design-audit.json
```

The design test saves desktop/mobile screenshots and the actual downloaded audit
artifact. For persistence, use the existing local Neo4j Compose setup and omit
`-Memory`. Backend tests compare indexed and full evaluation across value changes,
negative watches, scope ambiguity, conflicts and failure cases. They also reject
changed HTML, omitted proofs, forged final cases and missing source coverage.

This contribution is an implementation and evaluation improvement over this
workspace's earlier version. No prior-art search or patent novelty conclusion has
been made. The bounded policy grammar, fixture extractor and other limitations in
`docs/POLICY_RESEARCH.md` still apply.
