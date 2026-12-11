# Attribution and contribution boundary

WebToGraph extends the supplied **LLM-WebToGraph** project. The supplied README identifies
[prvnsingh/LLM-WebToGraph](https://github.com/prvnsingh/LLM-WebToGraph) as its
upstream through its images and architecture links. The supplied workspace may
also include changes made by its previous owner; their authorship is preserved.

The [upstream README](https://github.com/prvnsingh/LLM-WebToGraph#license) identifies
the project as MIT-licensed. Its linked LICENSE file is absent from upstream
and from the supplied snapshot. The original authors retain attribution for
their code and materials.

The new contribution is `src/evidence_graph`, its Svelte evidence module,
synthetic fixtures, tests, benchmark, local Neo4j setup and research guide.
The integration changes in `src/app/main.py` defer legacy service imports and
register the additional routes. The unused Svelte 5 CLI was removed to allow
the existing Svelte 4 dependency tree to install normally.

The subsequent extension adds `src/policy_graph`, the five-view policy workspace,
deterministic eligibility and impact tracking, a persistent attempt-budget planner,
independent proof replay, synthetic policy/cohort fixtures, experiments and tests.
It reuses the earlier evidence models/parser/hash conventions and official Neo4j
driver. Captions were added to the shared parser; the health route now checks an
explicitly configured connection instead of always reporting Neo4j connected.
These contributions do not replace or claim authorship of the supplied project.

The Research Studio redesign adds shared visual tokens/status components, an
overview, responsive navigation, indexed verification refresh and portable offline
audit export. These are local contributions relative to the supplied workspace;
they are not claims of prior-art novelty or independent authorship of upstream code.

The semantic drift extension adds bounded extraction rules, graph-level probes,
repair and abstention, verified Neo4j edges, a Svelte audit view and a split
synthetic fees/catalog benchmark. It uses the existing Hugging Face adapter and
local graph setup.

The supplied folder had no `.git` directory. The local `supplied-baseline` commit
preserves that snapshot, and the initial research work took place on
`research/evidence-tracked-updates`. The public history starts with a clean
snapshot because the local baseline contained private connection settings.

For academic submission, credit the supplied project and distinguish this
extension and its measured fixture results. Patent novelty is an open question;
this implementation and its benchmark do not establish novelty or patentability.
