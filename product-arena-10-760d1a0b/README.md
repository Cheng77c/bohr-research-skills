# Literature Knowledge Graph Construction Skill (Three-Stage Hybrid + Multi-Format Bundle)

A clean, pure-Python-stdlib Agent Skill for building auditable, verbatim-grounded multi-paper scientific literature knowledge graphs with strict anti-trap verification, deterministic multi-hop graph querying, multi-format artifact export, and acyclic SHA-256 sealing.

## Architecture Overview

1. **Stage 1 (`prepare`)** — `scripts/kg_workflow.py prepare`:
   - Loads `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, `material.json`, `secondary-publisher.xml`, and fallback JSON/MD/TXT/PDF inputs.
   - Enforces strict Paper-1 vs Paper-2 metadata isolation and canonical `work_id` deduplication (so same-paper JSON + XML never count as cross-paper).
   - Extracts JATS XML `<inline-formula>`, `<disp-formula>`, `<tex-math>`, `<sub>`, and `<sup>` expressions into `/app/work/jats_xml_formulas.json`.
   - Parses all 4 `output_contract` shapes (`flat_map`, `json_schema`, `field_list`, `multi_file_bundle`) and detects evidence boundaries (`has_pdf_pages`, `has_image_pixels`, `has_supplementary_files`, `has_raw_data`).
   - Emits compact `/app/work/reading/*.md` packs and `/app/work/alignment_candidates.json`.
2. **Stage 2 (LLM Semantic Modeling)**:
   - Agent reads `/input/task.md`, `/app/work/reading/*.md`, `/app/work/jats_xml_formulas.json`, and `/app/work/alignment_candidates.json`.
   - Writes `/app/work/kg_draft.json` modeling 7 entity types, 7 directed relation types, attribution, evidence strength, quantitative conditions, cross-paper alignments, non-merge conflicts, unreported items, and optional custom queries.
3. **Stage 3 (`finalize`)** — `scripts/kg_workflow.py finalize`:
   - Runs safe verbatim phrase backfill (`quote_fill`) without fabricating quotes or guessing paragraphs.
   - Executes `>= 5` deterministic multi-hop graph queries (`cross_paper_comparison`, `multi_hop_provenance`, `conflict_and_boundary_audit`, `quantitative_evidence_audit`, `gap_and_unreported_check`) plus any `custom_queries`.
   - Runs an independent 8-check anti-trap auditor directly against raw `/input/`.
   - On PASS, atomically exports 10 multi-format deliverables into `/app/output/` and writes `result.json` LAST with an acyclic SHA-256 seal (`verified_artifact_sha256` covering all sibling deliverables + `result.json#core`).

## Package Structure

| Path | Role |
|---|---|
| `SKILL.md` | Concise Agent execution instructions, ontology summary, and error-code recovery table |
| `scripts/kg_io.py` | Corpus loader, metadata isolation, JATS XML formula extractor, 4-shape contract parser, reading pack builder |
| `scripts/kg_audit_query.py` | `quote_fill`, deterministic multi-hop query engine, 8-check raw-input auditor, acyclic SHA-256 seal verifier |
| `scripts/kg_workflow.py` | Unified CLI (`prepare`, `finalize`, `verify-seal`) and multi-format exporters (JSON, CSV, GraphML, Mermaid, MD, PNG) |
| `references/kg-ontology-and-rubric.md` | Concise reference for entity/relation ontology, evidence strength ladder, alignment vs non-merge rules |
| `references/minimal-example.md` | Clearly labeled 100% synthetic end-to-end input/command/output walkthrough |
| `RUBRIC.md` | Transparent mapping of official rubric dimensions to delivered artifacts |
| `SUBMISSION.md` | Submission summary (`好任务`, `好作品`, `好效果`) |

## Dependencies & Runtime Requirements

- **Required**: Python 3.9+ standard library only (`json`, `csv`, `re`, `hashlib`, `xml.etree.ElementTree`, `argparse`, `pathlib`, `unicodedata`). Always invoke with `python3 -B` to avoid `__pycache__`.
- **Optional**: `matplotlib` (renders 300-DPI `/app/output/kg_preview.png`; gracefully skipped if absent); `pypdf` or `pdftotext` (used only when actual `.pdf` files are present in `/input/`).

## Quick Usage

```bash
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" prepare \
  --input /input --work /app/work --output /app/output

# (Agent authors /app/work/kg_draft.json)

python3 -B "$SKILL_DIR/scripts/kg_workflow.py" finalize \
  --input /input --work /app/work --output /app/output

# Optional independent seal & re-audit check
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" verify-seal \
  --input /input --output /app/output
```

## Exit Codes

- `0`: PASS (`SEAL_INTACT` verified on `finalize` or `verify-seal`).
- `2`: Audit FAIL or `SEAL_BROKEN` (detailed error codes and repair hints written to `/app/work/audit_report.json`).
- `3`: `INPUT_ERROR` (missing/empty `/input` or invalid/missing `kg_draft.json`).
