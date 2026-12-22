---
name: literature-kg-structgate
description: "Build, query, and independently verify a multi-paper scientific literature knowledge graph (Arm E: Early-Flush State Machine + Strict Graph Structure Gate). Separates Paper-1 vs Paper-2 provenance strictly, indexes organizer JATS paragraph IDs and publisher XML formulas, resolves verbatim quotes, executes >=3 real graph queries with supporting evidence and unconfirmed boundaries, enforces 4-shape output_contract + exact case_id, and seals deliverables with SHA-256."
---

# Literature Knowledge Graph — Early-Flush + Strict Structure Gate (`Arm E`)

Pure Python 3.9+ standard library (`$SKILL_DIR/scripts/`). Fully offline (`network_used=false`).
Do **NOT** inspect script source files unless fixing a specific verifier error, and do **NOT** hand-edit sealed JSON files under `/app/output/` after Step 3. Follow the 4 steps below in order.

## 4-Step State Machine Workflow

### Step 1 — Deterministic Corpus Scan & Early-Flush
Run `kg_scan.py` first. It reads `/input/case.json`, `corpus-manifest.json`, `material.json`, `primary-material.json`, `secondary-material.json`, and `secondary-publisher.xml` (or generic multi-doc JSON/MD/TXT), isolates Paper-1 root metadata from Paper-2, extracts exact `(source_id, paragraph_id)` JATS text + XML formula/sub-superscript snippets, parses all 4 `output_contract` shapes, and flushes an honest Early-Flush `/app/output/result.json` skeleton with exact `case_id`:

```bash
python3 -B "$SKILL_DIR/scripts/kg_scan.py" --input /input --work /app/work --out /app/output
```

- Check stdout JSON: if `exit_code == 3`, input corpus is missing/unreadable — report honest blocked status without fabricating data and **STOP**.
- Read `/app/work/corpus_brief.md` next. It displays strictly separated Paper-1 vs Paper-2 metadata, `evidence_boundaries`, XML formula snippets, and every `[source_id | paragraph_id | section]` paragraph in one compact file.

### Step 2 — Agent Semantic Extraction, Alignment & Query Design
Using `/app/work/corpus_brief.md` (never assuming facts from domain labels or unseen figures/supplements), write **one** structured draft at `/app/work/kg_draft.json`:

1. **`entities`**: real scientific objects from **both** papers (`researcher|material|method|task|metric|finding|dataset|condition|sample`) with stable `id` (`E01`...), `name`, `type`, `aliases`, `source_id`, `attribution` (`author_claim|cited_prior_work|background`), `conditions`, and `evidence: [{"source_id", "paragraph_id", "quote"}]`.
2. **`relations`**: directed, evidenced edges (`uses|compares|outperforms|supports|contradicts|measures|evaluates_on|trained_on|derived_from|associated_with|unconfirmed`) with `id` (`R01`...), `head`, `tail`, `type`, `direction`, `status` (`supported|uncertain|unconfirmed|conflicting`), `evidence_strength` (`direct_experimental|direct_author_claim|secondary_citation|weak_or_cooccurrence|unconfirmed`), `attribution`, `conditions`, and `evidence`. Never elevate co-occurrence, secondary citation, or speculation to `direct_experimental`.
3. **`cross_paper_alignments`**: ONLY concepts verified across **>= 2 distinct `work_id`s/DOIs**, recording `alignment_id`, `canonical_concept`, `decision: "merged"`, `entity_ids`, `source_ids`, `merge_justification`, `scope_boundary`, and grounded `evidence` from each paper.
4. **`non_merge_conflicts`**: explicit non-merge boundaries (`decision: "kept_separate"`) for distinct physical samples, model instances, datasets, experimental conditions, homonyms, incomparable numerical results, or intra-source conflicts, recording `conflict_id`, `concept_surface`, `entity_ids`, `source_ids`, `conflict_type`, `reason`, and `evidence`.
5. **`unreported_and_uncertainties`**: unreported measurements, absent modalities (no figure pixels/supplements/raw data), linearized-formula checks against `secondary-publisher.xml`, and intra-source conflicts.
6. **`queries`** (**minimum 3 real queries**): choose concrete executable queries from the table below.

> **Zero-typo verbatim quote shortcut**: set `"quote": ""` (full verbatim JATS excerpt) or supply a short exact anchor phrase from the paragraph — Step 3 automatically snaps it to an exact verbatim substring of the raw JATS paragraph.

#### Supported Query Types (`queries[*].type`)
| `type` | Required / Useful Fields | Graph Execution Behavior |
| :--- | :--- | :--- |
| `entity_neighborhood` | `seed_entities`, `max_hops`, `relation_types`, `source_ids` | Multi-hop BFS around seed nodes/aliases, returning induced subgraph & quotes. |
| `relation_filter` | `relation_types`, `source_ids`, `keywords` | Filters edges by type/paper/keyword and collects incident nodes & quotes. |
| `cross_paper_comparison` | `seed_entities` or `keywords`, `max_hops` | Expands across merged `cross_paper_alignments` and surfaces `non_merge_conflicts`. |
| `path_search` | `seed_entities` (2+ IDs), `max_hops` | Shortest evidenced paths; emits `unconfirmed_path` if no evidenced path exists. |
| `conflict_audit` | `source_ids`, `keywords` | Collects uncertain/unconfirmed/conflicting edges, non-merge conflicts & unreported items. |

Minimal `/app/work/kg_draft.json` skeleton (full illustrative example in `$SKILL_DIR/references/minimal-example.md`):

```json
{
  "topic": "<research theme>",
  "entities": [
    {"id": "E01", "name": "...", "type": "sample", "aliases": [], "source_id": "P1", "attribution": "author_claim", "conditions": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": ""}]}
  ],
  "relations": [
    {"id": "R01", "head": "E01", "tail": "E02", "type": "evaluates_on", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": ""}]}
  ],
  "cross_paper_alignments": [
    {"alignment_id": "A01", "canonical_concept": "...", "decision": "merged", "entity_ids": ["E02", "E05"], "source_ids": ["P1", "P2"], "merge_justification": "...", "scope_boundary": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": ""}, {"source_id": "P2", "paragraph_id": "p-1", "quote": ""}]}
  ],
  "non_merge_conflicts": [
    {"conflict_id": "C01", "concept_surface": "...", "decision": "kept_separate", "entity_ids": ["E01", "E04"], "source_ids": ["P1", "P2"], "conflict_type": "distinct_physical_sample", "reason": "...", "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": ""}, {"source_id": "P2", "paragraph_id": "p-1", "quote": ""}]}
  ],
  "unreported_and_uncertainties": [
    {"item": "...", "category": "unreported_in_text", "source_ids": ["P1"], "detail": "..."}
  ],
  "queries": [
    {"query_id": "Q01", "question": "...", "type": "entity_neighborhood", "seed_entities": ["E01"], "max_hops": 2},
    {"query_id": "Q02", "question": "...", "type": "cross_paper_comparison", "seed_entities": ["E02"], "max_hops": 2},
    {"query_id": "Q03", "question": "...", "type": "conflict_audit", "keywords": ["..."]}
  ]
}
```

### Step 3 — Build Graph, Execute `>= 3` Real Queries & Seal Deliverables
Run `kg_build_query.py` to normalize stable IDs, resolve verbatim JATS excerpts, build the adjacency graph, execute every declared query returning subgraphs + supporting evidence + `uncertain_or_unconfirmed` items, and emit SHA-256 sealed deliverables:

```bash
python3 -B "$SKILL_DIR/scripts/kg_build_query.py" --work /app/work --out /app/output
```

Verify stdout shows `"executed_query_count" >= 3` and `"resolution_warnings": []`.

### Step 4 — Independent Raw-Corpus Verification Gate
Run `kg_verify.py` directly against `/input` and `/app/output`. It independently reloads raw `/input` files (never trusting `/app/work/corpus_index.json` or emitted metadata) and writes `/app/output/verify_report.json`:

```bash
python3 -B "$SKILL_DIR/scripts/kg_verify.py" --input /input --out /app/output
```

- **`exit 0` (`"status": "PASS"`, `"error_count": 0`, `"seal.status": "SEAL_INTACT"`)**: deliverables are verified and sealed — **STOP IMMEDIATELY and deliver a concise summary**.
- **`exit 2` (`"status": "FAIL"`)**: inspect `errors` in stdout or `/app/output/verify_report.json`, fix `/app/work/kg_draft.json`, re-run Step 3 → Step 4 until `exit 0`. Never patch `/app/output/*.json` manually (breaks `E_SEAL_BROKEN`).
- **`exit 3` (`"status": "INPUT_ERROR"`)**: report exact missing/unreadable input honestly and stop.

## Hard Anti-Trap Guardrails (Enforced by `kg_verify.py`)

| Trap | Mandatory Discipline | Gate Code(s) |
| :--- | :--- | :--- |
| **1. Paper-1 Metadata Contamination** | Root `DOI`/`title`/`authors` belong **ONLY** to Paper 1. Never propagate Paper-1 DOI, title, or unique authors onto Paper-2 paper records, nodes, edges, or evidence. | `E_PAPER1_METADATA_CONTAMINATION` |
| **2. Fake PDF Page Numbers** | Locators are organizer **JATS `paragraph_id`s**, NOT PDF pages. Never claim `"page 1"` / `"第1页"` / `"p. 1"` as an original PDF page when `has_pdf_pages=false`. | `E_FAKE_PDF_PAGE` |
| **3. False Cross-Paper & Forced Merges** | Multiple formats of the SAME paper (JSON+MD, JSON+XML) share one `work_id` and NEVER count as cross-paper evidence. Record both `merge_justification` and `non_merge_conflicts`; never collapse distinct physical samples, model instances, datasets, or experimental conditions. | `E_FALSE_CROSS_PAPER`, `E_CONTRADICTORY_ALIGNMENT`, `E_SINGLE_PAPER_ONLY` |
| **4. Fake / Unexecuted Queries** | Execute **>= 3 real queries** over the built graph returning grounded node/edge subgraphs, verbatim JATS evidence, and explicit `uncertain_or_unconfirmed` lists. | `E_INSUFFICIENT_QUERIES`, `E_QUERY_UNGROUNDED` |
| **5. Missing Modalities & Fabricated Quotes** | No figure pixels, supplementary attachments, or raw clinical/experimental tables exist. Never infer missing numbers; cross-check linearized formulas/sub-superscripts via `secondary-publisher.xml`; retain unreported items & intra-source conflicts. | `E_QUOTE_FABRICATED`, `E_UNAVAILABLE_MODALITY_CLAIM` |
| **6. Graph, Contract & Seal Integrity** | No dangling edge endpoints or duplicate IDs; exact `case_id`; all 4 `output_contract` shapes fulfilled; intact `verified_artifact_sha256` & `result_core_sha256`. | `E_DANGLING_EDGE`, `E_CASE_ID_MISMATCH`, `E_CONTRACT_FIELD_MISSING`, `E_SEAL_BROKEN` |

## Gate Error Quick-Recovery Map
- `E_UNKNOWN_PARAGRAPH` / `E_QUOTE_FABRICATED`: copy the exact `(source_id, paragraph_id)` from `/app/work/corpus_brief.md` and set `"quote": ""` in `kg_draft.json`, then re-run Step 3 → Step 4.
- `E_PAPER1_METADATA_CONTAMINATION`: strip custom `doi`/`paper_title`/`authors` overrides from Paper-2 entities/evidence in `kg_draft.json` so `kg_build_query.py` binds Paper 2's own metadata from `corpus_index.json`.
- `E_FALSE_CROSS_PAPER` / `E_CONTRADICTORY_ALIGNMENT`: move same-paper or distinct-sample pairs out of `cross_paper_alignments` into `non_merge_conflicts` with an explicit `reason`.
- `E_FAKE_PDF_PAGE` / `E_UNAVAILABLE_MODALITY_CLAIM`: remove page-number fields or claims (`page 1` / `第1页`) and unavailable modality locators; cite JATS `paragraph_id`s only.
- `E_DANGLING_EDGE` / `E_INSUFFICIENT_QUERIES` / `E_SEAL_BROKEN`: ensure every relation endpoint exists in `entities`, declare `>= 3` queries returning grounded subgraphs, and re-run Step 3 to re-seal cleanly.

## Attribution, Incremental Stability & Deliverables

- **Author claims vs cited prior work**: always tag `attribution` (`author_claim` vs `cited_prior_work`) and `conditions` so reviewed literature claims are never confused with new experimental findings.
- **Stable node numbering**: preserve existing entity/relation IDs (`E01`..., `R01`...) when iterating on `/app/work/kg_draft.json` or adding new papers.
- **Sealed deliverables under `/app/output/`**:
  - `kg.json` — full grounded graph (papers, evidence boundaries, entities, relations, alignments, non-merge conflicts, unreported/uncertainties, XML formula checks).
  - `queries.json` — `>= 3` executed graph queries with subgraphs, supporting verbatim JATS evidence, and uncertain/unconfirmed relations.
  - `report.md` — concise human-readable Markdown summary.
  - `result.json` — contract-compliant root deliverable with exact `case_id`, honest status, sources, uncertainty, change records, and SHA-256 seal.
  - `verify_report.json` — independent raw-corpus verification report (`exit 0` PASS).
