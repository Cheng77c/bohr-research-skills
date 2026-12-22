---
name: literature-kg-hybrid
description: "Deep-methodology multi-paper scientific literature knowledge graph workflow paired with one thin pure-stdlib anti-trap verifier and SHA-256 sealer (kg_gate.py). Reads both independent papers and publisher XML deeply, extracts typed scientific entities and condition-bound directed relations, records cross-paper alignments alongside explicit non-merge conflicts, executes >=3 substantive multi-hop queries, and verifies all official anti-trap and 4-shape output_contract rules against raw inputs."
---

# Scientific Literature Knowledge Graph Construction (`Arm A+E Hybrid`)

## 1. Purpose, Scope & Hybrid Architecture
- **Role**: Transform multi-paper scientific literature corpora into auditable, queryable knowledge graphs where every entity, directed relation, cross-paper alignment, non-merge conflict, and multi-hop query answer traces directly to independent paper metadata and verbatim JATS paragraphs.
- **Why Hybrid (`Deep Arm-A Methodology` + `1 Thin Gate`)**: Rigid multi-script pipelines flatten scientific nuance—dropping quantitative experimental conditions, subtle contradiction boundaries, author-claim vs. secondary-citation distinctions, and analytical multi-hop reasoning. Instead, **you perform all deep scientific reading, entity/relation modeling, cross-paper judgment, and query synthesis**, while **one thin pure-stdlib script (`$SKILL_DIR/scripts/kg_gate.py`)** deterministically enforces corpus intake/Early-Flush (`--mode init`) and independent raw-corpus anti-trap verification + SHA-256 sealing (`--mode verify`).
- **Applicable Scope**: Offline dual-paper or multi-paper scientific corpora (`corpus-manifest.json`, `material.json`, `primary-material.json`, `secondary-material.json`, `secondary-publisher.xml`, or generic multi-doc JSON/MD/TXT).
- **Explicit Boundaries**: Never fabricate unmeasured values, invent PDF page numbers when only JATS `paragraph_id` exists, extrapolate numeric readings from absent image pixels / supplementary files / raw clinical tables, or collapse distinct physical samples, datasets, or experimental conditions under one shared term.

## 2. Non-Negotiable Epistemic Guardrails
1. **Inspect Actual Input Files First**: Never infer domain facts, metrics, or relationships from folder labels or task titles. Read both full papers and `secondary-publisher.xml` directly under `/input/`.
2. **Strict Paper-1 vs. Paper-2 Metadata Isolation**: Root `DOI`, `title`, and `authors` on `case.json` or `material.json` belong **ONLY to Paper 1**. Never propagate Paper-1 metadata onto Paper-2 sources, entities, relations, or evidence records.
3. **Separate Direct Experimental Evidence from Citations & Co-Occurrence**: Tag every entity and relation with `attribution` (`author_claim` | `cited_prior_work` | `background`) and `evidence_strength` (`direct_experimental` | `direct_author_claim` | `secondary_citation` | `speculative_or_cooccurrence` | `unconfirmed`). Never promote literature-review citations or co-occurrence to `direct_experimental`.
4. **Preserve Quantitative Conditions & Non-Merge Boundaries**: Same generic method or material terminology across two papers never implies the same physical specimen, model checkpoint, dataset split, cohort, or operating window. Record both `cross_paper_alignments` and explicit `non_merge_conflicts`.
5. **Respect Modality & Locator Boundaries**: All citations use organizer JATS `paragraph_id`s (never fabricated PDF pages). Retain unreported variables, absent modalities, and intra-source conflicts explicitly in `uncertainty`.

## 3. Six-Step Execution Workflow (Steps 0–5 | Budget: 64 req / 900s / 16k tok)

### Step 0 — Deterministic Intake, Paper Isolation & 4-Shape Contract Parsing
Run `kg_gate.py --mode init` first. It inventories all corpus files, prints isolated per-paper `(source_id, role, work_id, doi, title, authors, paragraph_count, format_files)`, parses all 4 `output_contract` shapes + exact `case_id`, checks `evidence_boundaries`, and Early-Flushes a valid `/app/output/result.json` (`status="partial"`):

```bash
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode init --input /input --output /app/output
```

- If exit code is `3` (`INPUT_ERROR`), report exact missing/unreadable files honestly without fabricating data and **STOP**.
- Read `/input/task.md` and `/input/case.json` directly in full and fulfill the exact `output_contract` shape:

| Contract Shape | Typical Pattern in `/input/case.json` | Mandatory Fulfillment Rule |
| :--- | :--- | :--- |
| **Shape A: Flat Field Map** | `{"field": "string \| array \| object"}` | Match every key name, nesting level, and expected JSON type verbatim. |
| **Shape B: JSON Schema** | `{"type": "object", "required": [...], "properties": {...}}` | Satisfy every `required` key, nested property type, and enum constraint. |
| **Shape C: Field List** | `["case_id", ...]` or `{"required_fields": [...]}` | Populate every listed field plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`. |
| **Shape D: Multi-File Bundle** | `{"result_json": ..., "required_files": [...], "files": {...}}` | Emit every requested companion file under `/app/output/` (`kg.json`, `queries.json`, `report.md`) alongside `result.json`. |

### Step 1 — Deep Reading of BOTH Papers & XML Formula Verification
Read **100% of both independent papers** (`primary-material.json`, `secondary-material.json`, `material.json`, `corpus-manifest.json`) in full—Abstract, Methods, Results, Tables-in-text, Limitations, and Discussion:
- **Linearized Math & Sub/Superscript Audit**: Inspect `secondary-publisher.xml` (`<inline-formula>`, `<disp-formula>`, `<sub>`, `<sup>`, `<tex-math>`) whenever Paper 2 contains chemical formulas, exponents, Greek symbols, units, or `±` uncertainty intervals so linearized JATS strings (`CO2`, `10-3`, `m2 g-1`, `R2`) are interpreted accurately while preserving **exact verbatim JATS substrings** inside `evidence[*].quote`.
- **Evidence Boundary Audit**: Confirm from `--mode init` output whether `has_pdf_pages`, `has_image_pixels`, `has_supplementary_files`, and `has_raw_data` are `false`, and record honest negated boundary disclosures in `uncertainty`.
- **Single-Pass Corpus Inspection**: Dump both papers' paragraphs with `(source_id, paragraph_id, section)` plus any XML formula tags into a readable brief under `/app/work/` in one short Python command so you see every paragraph verbatim without wasting turns.

### Step 2 — Rich Semantic Entity & Directed Relation Extraction
Follow `references/kg-methodology.md` to build a comprehensive, high-precision graph covering **both papers**:
- **Typed Entities (`entities`)** with stable IDs (`E01`, `E02`, ...): extract real paper-grounded objects across **7 core types**:
  - `researcher` | `material` | `method` | `task` | `metric` | `finding` | `condition`
  - Required fields per entity:
    - `id`, `name`, `type`, `aliases` (abbreviations/synonyms explicitly present in text), `source_id`, `attribution` (`author_claim` | `cited_prior_work` | `background`), exact quantitative `conditions` (units, concentrations, voltages, temperatures, cohort `n`, split), and `evidence: [{"source_id", "paragraph_id", "locator_type": "jats_paragraph_id", "quote": "<verbatim substring>"}]`.
- **Directed Evidence-Bound Relations (`relations`)** with stable IDs (`R01`, `R02`, ...):
  - **7 core types**: `uses` | `evaluates_on` | `compares` | `outperforms` | `supports` | `contradicts` | `depends_on`
  - Required fields per relation:
    - `id`, `head`, `tail`, `type`, `direction` (`head->tail`), `status` (`supported` | `uncertain` | `unconfirmed` | `conflicting`), `evidence_strength` (`direct_experimental` | `direct_author_claim` | `secondary_citation` | `speculative_or_cooccurrence` | `unconfirmed`), `attribution`, quantitative `conditions`, `cross_paper` (`true`/`false`), and verbatim `evidence`.
  - Enforce strict directionality (`A outperforms B` != `B outperforms A`), zero self-loops on `outperforms`/`compares`/`contradicts`, and keep `cited_prior_work` claims separate from `author_claim` experimental results.

### Step 3 — Disciplined Cross-Paper Alignment & Explicit `non_merge_conflicts`
Apply the alignment vs. non-merge decision matrix in `references/kg-methodology.md`:
- **`cross_paper_alignments` (`decision: "merged"`)**:
  - Merge ONLY concepts verified across **>= 2 distinct `work_id`s / DOIs**. Multiple file formats of the SAME paper (e.g., `secondary-material.json` + `secondary-publisher.xml`, or JSON + Markdown) share one `work_id` and NEVER count as cross-paper evidence.
  - Record `alignment_id`, `canonical_concept`, `decision: "merged"`, `entity_ids`, `source_ids`, detailed `merge_justification`, explicit `scope_boundary`, and verbatim `evidence` from EACH independent paper.
- **`non_merge_conflicts` (`decision: "kept_separate"`)**:
  - Actively document pairs sharing surface terms or abbreviations that MUST stay separate (`distinct_physical_sample`, `distinct_model_instance`, `distinct_dataset_or_cohort`, `non_comparable_conditions`, `homonym_or_abbreviation_clash`).
  - Record `conflict_id`, `concept_surface`, `decision: "kept_separate"`, `entity_ids`, `source_ids`, `conflict_type`, clear scientific `reason`, and verbatim `evidence` from both objects.
- **Zero Self-Contradiction & Unreported Retention**:
  - No pair of entity IDs may appear in BOTH `merged` and `kept_separate`.
  - Preserve every unreported parameter (missing durability window, absent control, omitted variance/sample size) and intra-source conflict verbatim in `unreported_and_uncertainties` and `uncertainty`.
- **Cross-Paper Reasoning Checklist**:
  - Verify BOTH independent papers are substantially represented (never Paper-1-only extraction).
  - Verify every `cross_paper_alignments` entry cites verbatim quotes from `>= 2` distinct `work_id`s/DOIs.
  - Verify every shared surface term spanning different samples, models, cohorts, or conditions has an explicit `non_merge_conflicts` entry.
  - Verify linearized math/subscripts in Paper 2 were cross-checked against `secondary-publisher.xml` before writing numeric `conditions`.

### Step 4 — Execute `>= 3` Substantive Multi-Hop, Cross-Paper & Conflict Queries
Actually execute **>= 3 substantive graph queries** over your constructed KG using a concise Python traversal script in `/app/work/` so every matched ID, path, and verbatim evidence list is programmatically exact:
- Cover all three high-value patterns from `references/kg-methodology.md`:
  1. **Cross-Paper Method / Metric Comparison (`query_type: "cross_paper_comparison"`)**: traverses aligned concept hubs across `>= 2` distinct `work_id`s, contrasting each paper's metrics under its exact `conditions` while exposing blocking `non_merge_conflicts`.
  2. **Contradiction & Scope-Boundary Audit (`query_type: "conflict_audit"`)**: collects `contradicts`, `depends_on`, `conflicting`, and `unconfirmed` edges plus `non_merge_conflicts` and unreported experimental bounds.
  3. **Multi-Hop Evidence Provenance Trace (`query_type: "entity_neighborhood"` or `"path_search"`)**: traces `material/method -> uses/evaluates_on -> condition/metric -> finding/outperforms` chains, auditing `direct_experimental` vs. `secondary_citation` support and surfacing unconfirmed gaps.
- Required fields per query:
  - `query_id`, `question`, `query_type`, `executed: true`, `subgraph: {"node_ids": [...], "edge_ids": [...]}`, analytical `answer_summary`, raw-verified `supporting_evidence`, and explicit `uncertain_or_unconfirmed: [...]` list.
- Compact JSON field contract for `result.json` (`knowledge_graph` & `queries` — full synthetic example in `references/minimal-example.md`):
```json
{
  "case_id": "<exact case_id>",
  "status": "completed",
  "result": {"summary": "<concise grounded synthesis without fake PDF page claims>"},
  "sources": [{"source_id": "P1", "doi": "...", "title": "...", "authors": ["..."]}, {"source_id": "P2", "doi": "...", "title": "...", "authors": ["..."]}],
  "knowledge_graph": {
    "entities": [{"id": "E01", "name": "...", "type": "material|method|task|metric|finding|condition|researcher", "aliases": [], "source_id": "P1", "attribution": "author_claim", "conditions": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "locator_type": "jats_paragraph_id", "quote": "<verbatim>"}]}],
    "relations": [{"id": "R01", "head": "E01", "tail": "E02", "type": "uses|evaluates_on|compares|outperforms|supports|contradicts|depends_on", "direction": "head->tail", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "...", "cross_paper": false, "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "locator_type": "jats_paragraph_id", "quote": "<verbatim>"}]}],
    "cross_paper_alignments": [{"alignment_id": "A01", "canonical_concept": "...", "decision": "merged", "entity_ids": ["E02", "E05"], "source_ids": ["P1", "P2"], "merge_justification": "...", "scope_boundary": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "<verbatim>"}, {"source_id": "P2", "paragraph_id": "p-1", "quote": "<verbatim>"}]}],
    "non_merge_conflicts": [{"conflict_id": "C01", "concept_surface": "...", "decision": "kept_separate", "entity_ids": ["E01", "E04"], "source_ids": ["P1", "P2"], "conflict_type": "distinct_physical_sample", "reason": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "<verbatim>"}, {"source_id": "P2", "paragraph_id": "p-1", "quote": "<verbatim>"}]}]
  },
  "queries": [{"query_id": "Q01", "question": "...", "query_type": "cross_paper_comparison", "executed": true, "subgraph": {"node_ids": ["E01", "E04"], "edge_ids": ["R01"]}, "answer_summary": "...", "supporting_evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "<verbatim>"}, {"source_id": "P2", "paragraph_id": "p-1", "quote": "<verbatim>"}], "uncertain_or_unconfirmed": ["..."]}],
  "uncertainty": ["No PDF page numbers exist; all locators are JATS paragraph_id values.", "No image pixels, supplementary files, or raw data tables are provided."],
  "change_records": [{"step": "kg_gate_init", "action": "..."}, {"step": "agent_kg_and_queries", "action": "..."}]
}
```
- Concise `/app/work/` traversal & deliverable contract pattern before writing `/app/output/`:
```python
# Verify graph closure & execute multi-hop queries programmatically in /app/work/
ent_map = {e["id"]: e for e in kg["entities"]}
rel_map = {r["id"]: r for r in kg["relations"]}
adj = {eid: [] for eid in ent_map}
for rid, r in rel_map.items():
    assert r["head"] in ent_map and r["tail"] in ent_map, f"dangling edge {rid}"
    adj[r["head"]].append((r["tail"], rid))
    adj[r["tail"]].append((r["head"], rid))
# Traverse 2-hop neighborhoods, alignment hubs, and conflict edges -> emit result.json (+ kg.json/queries.json if needed)
```
- **Deliverable Structure under `/app/output/`** (consult `references/minimal-example.md` for full synthetic JSON):
  - `result.json` (mandatory): exact `case_id`, all `output_contract` fields, honest `status` (`completed` | `partial`), isolated `sources`, `knowledge_graph`, `queries` (`>= 3`), `uncertainty`, and `change_records`.
  - Companion `kg.json`, `queries.json`, `report.md`: emit whenever required by `output_contract` or helpful for clean inspection (`kg_gate.py --mode verify` validates and SHA-256 seals all companion artifacts automatically).

### Step 5 — Independent Anti-Trap Verification Gate & SHA-256 Sealing
Run `kg_gate.py --mode verify` directly against raw `/input` and `/app/output`:

```bash
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode verify --input /input --output /app/output
```

- **`exit 0` (`"status": "PASS"`, `"seal.status": "SEAL_INTACT"`)**: `kg_gate.py` independently verifies every anti-trap check against raw `/input` and atomically seals `result.json` with `verification.verified_artifact_sha256` + `result_core_sha256` (writing `verify_report.json`). **STOP immediately and deliver a concise summary.** Never hand-edit any sealed file afterward (triggers `E_SEAL_BROKEN`).
- **`exit 2` (`"status": "FAIL"`)**: read exact error codes in stdout or `/app/output/verify_report.json`, fix every flagged item in one focused pass, and re-run `--mode verify` until `exit 0` (pass `--reseal` only if deliberately revising an already-sealed PASS deliverable).
- **`exit 3` (`"status": "INPUT_ERROR"`)**: report exact missing/unreadable input honestly and stop.

## 4. Five Official Anti-Trap Guardrails & Quick-Recovery Map

| Official Anti-Trap Gate | Error Code(s) | Mandatory Discipline & Recovery |
| :--- | :--- | :--- |
| **1. Paper-1 Metadata Contamination** | `E_PAPER1_METADATA_CONTAMINATION` | Never inherit Paper-1 DOI, title, or unique authors onto Paper-2 sources, nodes, edges, or evidence. Bind Paper 2 strictly to its manifest/XML metadata. |
| **2. Fake PDF Page Numbers** | `E_FAKE_PDF_PAGE` | Cite JATS `paragraph_id`s only; remove any `page`/`page_number`/`pdf_page` fields and prose claims like `"page 1"` / `"第1页"` (honest negated disclaimers like `"no PDF page numbers"` are permitted). |
| **3. Unavailable Modality Claims** | `E_UNAVAILABLE_MODALITY_CLAIM` | Never assert numeric values read from absent image pixels, supplementary attachments/tables, or raw clinical/experimental data (negated disclaimers are permitted). |
| **4. False Cross-Paper & Forced Merges** | `E_FALSE_CROSS_PAPER`, `E_CONTRADICTORY_ALIGNMENT`, `E_SINGLE_PAPER_ONLY` | Ground both papers; ensure every cross-paper merge cites verbatim evidence from `>= 2` distinct `work_id`s/DOIs (never same-paper JSON+XML); move distinct samples/conditions into `non_merge_conflicts`. |
| **5. Graph, Queries, Grounding & Seal** | `E_DANGLING_EDGE`, `E_INSUFFICIENT_QUERIES`, `E_QUOTE_FABRICATED`, `E_CASE_ID_MISMATCH`, `E_CONTRACT_FIELD_MISSING`, `E_SEAL_BROKEN` | Zero dangling edges; copy verbatim substrings from exact `(source_id, paragraph_id)`; execute `>= 3` queries with valid matched IDs + evidence + `uncertain_or_unconfirmed`; satisfy exact `case_id` & 4-shape contract; never hand-edit post-seal JSON. |

## 5. Partial-Completion Policy, Quality Bar & Bundled References
- **Partial / Failure Recovery**: Early-Flush from Step 0 protects against timeout; if inputs are incomplete or budget runs low, finalize all grounded entities/relations/queries honestly with `status: "partial"`, document gaps in `uncertainty`, and pass `--mode verify`.
- **Incremental Stability**: Preserve existing entity/relation IDs (`E01`..., `R01`...) when refining drafts or adding papers so query subgraphs and alignment references stay stable.
- **Anti-Patterns Explicitly Rejected**:
  - Extracting generic textbook concepts not grounded in verbatim JATS paragraphs, or covering only Paper 1 in a dual-paper corpus.
  - Collapsing distinct physical samples, model checkpoints, datasets, or incompatible experimental conditions into a single merged conclusion or cross-paper `outperforms` edge.
  - Treating `cited_prior_work` background mentions as `direct_experimental` findings, or writing unexecuted prose answers lacking matched `subgraph` IDs and `uncertain_or_unconfirmed` handling.
  - Fabricating PDF page numbers (`page 1` / `第1页`) or numeric values from absent image pixels, supplementary attachments, or raw spreadsheets.
- **Bundled References**:
  - `references/kg-methodology.md`: 7-type entity & relation ontology, evidence-strength & attribution rubric, cross-paper vs. non-merge decision matrix, JATS/XML formula guide, multi-hop query patterns, and uncertainty taxonomy.
  - `references/minimal-example.md`: Clearly labeled synthetic 2-paper illustrative example (`示意输出`; not derived from any formal test case).
