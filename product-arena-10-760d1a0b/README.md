# Literature Knowledge Graph Skill (`Arm E`: Early-Flush + Strict Graph Structure Gate)

A pure Python 3.9+ standard-library Skill for **Reading 15 · Knowledge Graphs from Research Literature (`阅读15｜文献知识图谱构建`)**.

## Design Philosophy (Arm E)
Semantic extraction, relation qualification, and cross-paper concept alignment require careful scientific reading by the Agent, whereas provenance isolation, JATS paragraph indexing, verbatim quote binding, graph query execution, output contract compliance, and anti-trap auditing must be deterministic and machine-verifiable.

Arm E separates these responsibilities cleanly across **3 focused stdlib scripts**:

| Script | Responsibility | Exit Codes |
| :--- | :--- | :--- |
| `scripts/kg_scan.py` | Scans `/input/case.json`, `corpus-manifest.json`, `material.json`, `primary-material.json`, `secondary-material.json`, `secondary-publisher.xml` (or generic multi-doc JSON/MD/TXT). Isolates Paper-1 root metadata from Paper-2, indexes exact `(source_id, paragraph_id)` JATS text + XML formula/sub-superscript snippets, parses all 4 `output_contract` shapes, writes `/app/work/corpus_index.json` + `/app/work/corpus_brief.md`, and flushes Early-Flush `/app/output/result.json`. | `0` OK, `3` input error |
| `scripts/kg_build_query.py` | Consumes Agent's `/app/work/kg_draft.json`, normalizes stable IDs, resolves empty (`""`) or anchor quotes to exact verbatim JATS paragraph excerpts, constructs the adjacency graph, executes all declared queries (`>= 3`) returning subgraphs + supporting evidence + uncertain/unconfirmed items, and emits SHA-256 sealed `kg.json`, `queries.json`, `report.md`, and `result.json`. | `0` OK, `3` input error |
| `scripts/kg_verify.py` | Independently re-reads raw `/input` files (never trusting `/app/work/corpus_index.json` or emitted metadata) and enforces verbatim grounding, Paper-1 metadata contamination checks, fake PDF page detection, same-paper multi-format false cross-paper detection, graph closure, `>= 3` executed queries, 4-shape `output_contract`, exact `case_id`, and SHA-256 seal (`E_SEAL_BROKEN`). | `0` PASS, `2` errors, `3` input error |

## Dependencies & Environment
- Python 3.9+ standard library only (`argparse`, `collections`, `hashlib`, `json`, `pathlib`, `re`, `sys`, `typing`, `unicodedata`, `xml.etree.ElementTree`).
- Zero third-party packages, zero network calls, zero writes to `/input` or `$SKILL_DIR`.

## Usage
```bash
# 1. Scan raw corpus & emit Early-Flush result.json + corpus_brief.md
python3 -B "$SKILL_DIR/scripts/kg_scan.py" --input /input --work /app/work --out /app/output

# 2. Agent reads /app/work/corpus_brief.md and writes /app/work/kg_draft.json
#    (see references/minimal-example.md for the exact draft structure)

# 3. Build graph, execute >=3 queries, and seal deliverables
python3 -B "$SKILL_DIR/scripts/kg_build_query.py" --work /app/work --out /app/output

# 4. Run independent raw-corpus structure & anti-trap verification gate
python3 -B "$SKILL_DIR/scripts/kg_verify.py" --input /input --out /app/output
```

## Supported Query Types (`queries` in `kg_draft.json`)
- `entity_neighborhood` — multi-hop BFS around seed entities/aliases/keywords with optional `relation_types` and `source_ids` filters.
- `relation_filter` — edge filter by `relation_types`, `source_ids`, `keywords`, returning the induced subgraph.
- `cross_paper_comparison` — traverses merged `cross_paper_alignments` across `>= 2` distinct `work_id`s while surfacing `non_merge_conflicts` as explicit boundaries.
- `path_search` — shortest evidenced paths between seed pairs; records `unconfirmed_path` in `uncertain_or_unconfirmed` when no evidenced path exists.
- `conflict_audit` — collects uncertain/unconfirmed/conflicting relations, `non_merge_conflicts`, and `unreported_and_uncertainties`.

## Known Scope & Limitations
- Designed for text/JSON/JATS-XML multi-paper corpora; does not run OCR or inspect figure pixels when images/supplements/raw data tables are absent.
- `kg_build_query.py` preserves explicit unknown node references or unmatched quotes as warnings rather than silently inventing data so `kg_verify.py` catches structural or grounding errors deterministically.

## Self-Check
Re-run `kg_verify.py` on any output directory after edits:
```bash
python3 -B "$SKILL_DIR/scripts/kg_verify.py" --input /input --out /app/output
```
A clean deliverable returns exit code `0`, `"status": "PASS"`, `"error_count": 0`, and `"seal": {"status": "SEAL_INTACT"}`.
