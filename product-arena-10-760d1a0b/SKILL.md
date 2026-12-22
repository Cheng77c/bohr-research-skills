---
name: literature-kg-hybrid-r3
description: >-
  Constructs auditable, verbatim-grounded multi-paper scientific literature knowledge graphs via a Three-Stage Hybrid Workflow (prepare -> LLM semantic modeling -> finalize). Enforces Paper-1/Paper-2 metadata isolation, JATS XML formula checking, 7 entity and 7 directed relation types, cross-paper alignment vs non-merge boundaries, >=5 deterministic multi-hop graph queries, an 8-check anti-trap auditor against raw /input, and multi-format export with acyclic SHA-256 sealing.
---

# Literature Knowledge Graph Construction — Three-Stage Hybrid Workflow

> **Execution Directive**: Run the 3-stage pipeline directly. **Do NOT read `scripts/` or `schemas/` source code** during task execution—preserve the 64-request / 900s / 16k-token runtime budget for scientific reading, semantic modeling, and verification.

## Stage 1 — Deterministic Corpus Preparation (`prepare`)

Run ONE shell command to ingest raw `/input`, isolate Paper-1 vs Paper-2 metadata (`work_id` deduplication), extract JATS XML formulas/sub/superscripts, parse `output_contract` (all 4 shapes), detect absent modalities, and build compact reading packs:

```bash
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" prepare \
  --input /input --work /app/work --output /app/output
```

Stage 1 produces in `/app/work/`:
- `reading/overview.md` and `reading/<source_id>.md` (verbatim per-paper paragraphs with strict metadata isolation)
- `jats_xml_formulas.json` (extracted `<inline-formula>`, `<disp-formula>`, `<tex-math>`, `<sub>`, `<sup>` vs linearized JSON text)
- `alignment_candidates.json` (cross-paper shared surface candidates + possible non-merge specimen/condition pairs)
- `draft_template.json` (exact JSON key skeleton for `/app/work/kg_draft.json`)

## Stage 2 — LLM Scientific Semantic Modeling

Read **only**:
1. `/input/task.md`
2. `/app/work/reading/*.md`
3. `/app/work/jats_xml_formulas.json`
4. `/app/work/alignment_candidates.json`

Write `/app/work/kg_draft.json` covering **ALL independent papers** (`distinct_work_ids`) with strict fidelity:
- **Exact `case_id`**: copy verbatim from `reading/overview.md` / `/input/case.json`.
- **7 Entity Types**: `researcher`, `material`, `method`, `task`, `metric`, `finding`, `condition`.
- **7 Directed Relation Types**: `uses`, `evaluates_on`, `compares`, `outperforms`, `supports`, `contradicts`, `depends_on`.
- **Attribution**: `author_claim`, `cited_prior_work`, or `background`.
- **Evidence Strength**: `direct_experimental`, `direct_author_claim`, `secondary_citation`, `speculative_or_cooccurrence`, or `unconfirmed`.
- **Quantitative Conditions**: capture exact electrolyte, reactor, potential, current density, temperature, duration, and numerical metrics in `relations[].conditions` without collapsing values across papers.
- **Verbatim Grounding**: every entity and relation MUST include `evidence: [{"source_id": ..., "paragraph_id": ..., "quote": "..."}]` using exact verbatim substrings from the declared paragraph.
- **Cross-Paper Alignments (`cross_paper_alignments`)**: align ONLY genuine shared concepts spanning `>= 2` distinct `work_id`s (same-paper JSON+XML never counts as cross-paper). **NEVER merge `finding` nodes across papers.**
- **Non-Merge Conflicts (`non_merge_conflicts`)**: keep distinct physical specimens, catalyst stoichiometries, electrolytes, reactors, datasets, or experimental conditions explicitly separate (`decision: "kept_separate"`). Never place the same pair in both `cross_paper_alignments` and `non_merge_conflicts`.
- **Honest Gaps (`unreported_items`)**: record explicitly unverified/unreported parameters and absent modalities without fabricating values or PDF page numbers.
- **Optional `custom_queries`**: add domain-specific graph queries (`filter_nodes`, `filter_relations`, `neighbors`, `shortest_path`, `keyword_search`) alongside the 5 built-in queries.
- **Optional `contract_extras`**: supply any non-standard custom fields explicitly demanded by `output_contract`.

### Required `kg_draft.json` Top-Level Structure
- `case_id`: exact string matching `/input/case.json`
- `summary`: concise cross-paper synthesis grounded in raw text
- `entities[]`: `{id, name, canonical_name, type, aliases, source_id, attribution, evidence_strength, attributes, evidence[]}`
- `relations[]`: `{id, source, target, type, direction, status, attribution, evidence_strength, conditions, statement, evidence[]}`
- `cross_paper_alignments[]`: `{id, canonical_concept, entity_type, aligned_entity_ids[], work_ids[], rationale, evidence[]}`
- `non_merge_conflicts[]`: `{id, entity_ids[], labels[], conflict_type, decision, reason, evidence[]}`
- `unreported_items[]`: `{id, topic, category, status, detail, evidence[]}`
- `change_records[]`: incremental integration records preserving earlier paper IDs and documenting additions/alignments/non-merges
- `custom_queries[]` & `contract_extras{}`: optional case-specific queries and contract fields

### Hard Scientific Boundaries
1. **Paper-1 Metadata Isolation**: root `doi`/`title`/`authors` in `case.json` or `material.json` belong ONLY to Paper 1 and must never contaminate Paper 2 sources, entities, edges, or evidence.
2. **No Fabricated PDF Pages**: when `has_pdf_pages=false`, cite JATS `paragraph_id` only; omit all `page`/`pdf_page` fields and never claim `"page 1"` / `"第1页"` (negated disclaimers are safe).
3. **No Absent-Modality Claims**: when image pixels, supplementary files, or raw data tables are absent, never state numbers or observations derived from them.
4. **No Overclaiming**: cited prior work (`Smith et al.`) must use `secondary_citation`, and speculative/unconfirmed/co-occurrence statements must never be labeled `direct_experimental`.

## Stage 3 — Backfill, Query, 8-Check Audit, Multi-Format Export & Sealing (`finalize`)

Run ONE shell command—this performs safe verbatim `quote_fill`, executes `>= 5` deterministic multi-hop graph queries (+ any `custom_queries`), runs the independent 8-check anti-trap auditor against raw `/input`, exports all multi-format deliverables into `/app/output/`, and writes `result.json` **LAST** with an acyclic SHA-256 seal (no separate seal script needed):

```bash
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" finalize \
  --input /input --work /app/work --output /app/output
```

Optional standalone integrity check (e.g., after verifying outputs):
```bash
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" verify-seal \
  --input /input --output /app/output
```

### Built-In Deterministic Queries Executed by Stage 3
1. `Q1_cross_paper_comparison` — traverses `cross_paper_alignments` across `>= 2` `work_id`s, contrasts per-paper metrics/conditions, and surfaces blocking `non_merge_conflicts`.
2. `Q2_multi_hop_provenance` — BFS/path trace `material/method -> uses/evaluates_on -> metric/condition -> finding/outperforms` with attribution & weakest-link strength audit.
3. `Q3_conflict_and_boundary_audit` — gathers `contradicts`, `depends_on`, `conflicting`/`uncertain`/`unconfirmed` relations and all kept-separate boundaries.
4. `Q4_quantitative_evidence_audit` — partitions `direct_experimental` vs `secondary_citation`/`speculative_or_cooccurrence` claims and quantitative conditions per paper.
5. `Q5_gap_and_unreported_check` — summarizes unreported parameters and absent corpus modalities without fabricating missing data.

### Exported Deliverables in `/app/output/` (on PASS)
1. `knowledge_graph.json` — canonical unified KG JSON
2. `nodes.csv` & `edges.csv` — tabular exports with full provenance columns
3. `knowledge_graph.graphml` — validated XML GraphML
4. `knowledge_graph.mmd` — Mermaid diagram (per-paper subgraphs, canonical alignments, non-merge dashed links)
5. `query_results.json` & `query_results.md` — `>= 5` deterministic graph query outputs (+ custom queries)
6. `kg_report.md` — scientific report (metadata isolation, alignments vs non-merge table, XML formula checks, gaps)
7. `audit_report.json` — independent 8-check verification report
8. `kg_preview.png` — 300-DPI cluster preview PNG (when `matplotlib` is installed; skipped gracefully otherwise)
9. `result.json` — written LAST, carrying `case_id`, all `output_contract` fields, and `verification.verified_artifact_sha256` hashing every sibling deliverable + `result.json#core`

## Exit Codes & Error-Code Recovery Table

| Exit Code | Status | Action to Take |
|---|---|---|
| `0` | `PASS` | All 8 checks passed and `SEAL_INTACT` verified. Deliver final summary. |
| `2` | `FAIL` | Inspect `/app/work/audit_report.json`, repair `/app/work/kg_draft.json`, and re-run Stage 3 `finalize`. |
| `3` | `INPUT_ERROR` | Raw `/input` is missing/empty or `kg_draft.json` is missing/invalid JSON. Fix path or JSON syntax and retry. |

| Audit Error Code | Root Cause & Minimal Fix in `kg_draft.json` |
|---|---|
| `E_CASE_ID_MISMATCH` | Copy exact `case_id` from `/app/work/reading/overview.md`. |
| `E_CONTRACT_FIELD_MISSING` | Add missing required fields via `contract_extras` (or verify bundle targets). |
| `E_PAPER1_METADATA_CONTAMINATION` | Strip Paper-1 DOI/title/unique authors from all Paper-2 entities, edges, or `sources`. |
| `E_FAKE_PDF_PAGE` | Delete `page`/`pdf_page` keys and any unnegated PDF page claims; keep JATS `paragraph_id`. |
| `E_UNAVAILABLE_MODALITY_CLAIM` | Delete claims asserting numbers/observations from absent images, supplements, or raw data. |
| `E_UNKNOWN_SOURCE` / `E_UNKNOWN_PARAGRAPH` | Use only exact `source_id` and `paragraph_id` keys listed in `reading/*.md`. |
| `E_QUOTE_FABRICATED` | Replace paraphrased or missing quotes with exact verbatim substrings from the declared paragraph. |
| `E_SINGLE_PAPER_ONLY` | Add grounded entities and relations for every distinct paper (`work_id`) in the corpus. |
| `E_FALSE_CROSS_PAPER` | Align only entities spanning `>= 2` distinct `work_id`s (never same-paper JSON+XML). |
| `E_CONTRADICTORY_ALIGNMENT` | Remove the entity pair from either `cross_paper_alignments` or `non_merge_conflicts`. |
| `E_FINDING_MERGED` | Keep all `finding` entities per-paper; remove `finding` nodes from `cross_paper_alignments`. |
| `E_SPECULATION_OVERCLAIMED` | Downgrade prior-work citations to `secondary_citation` and unconfirmed claims to `unconfirmed`/`speculative_or_cooccurrence`. |
| `E_DANGLING_EDGE` / `E_DUPLICATE_ID` | Ensure every edge/alignment/conflict references unique, existing entity IDs. |
| `E_INSUFFICIENT_QUERIES` / `E_QUERY_UNGROUNDED` | Re-run `finalize` without stripping generated queries or referencing invalid IDs. |
| `E_SEAL_BROKEN` | Never hand-edit sealed outputs; edit `kg_draft.json` and re-run `finalize`. |

For ontology details and a synthetic walkthrough, see [references/kg-ontology-and-rubric.md](references/kg-ontology-and-rubric.md) and [references/minimal-example.md](references/minimal-example.md).
