# Minimal End-to-End Example (100% Synthetic)

> **Notice**: All papers, DOIs, materials, and metrics below are **100% synthetic placeholder data** created solely to demonstrate the Skill's interface and file schema. They do not represent any formal evaluation case or real publication.

## 1. Synthetic Input Layout (`/input/`)

- `case.json`: `{"case_id": "SYN-EX-01", "doi": "10.9999/syn-p1", "title": "Synthetic Solid Electrolyte A", "authors": ["M. Rivera"], "output_contract": {"required_fields": ["case_id", "status", "result", "sources", "knowledge_graph", "queries", "uncertainty", "change_records"]}}`
- `corpus-manifest.json`: declares `S1` (`10.9999/syn-p1`, `M. Rivera`) and `S2` (`10.9999/syn-p2`, `K. Sato`) as two independent synthetic works.
- `primary-material.json` (`S1`):
  - `s1-p1`: `"Sintered Li6PS5Cl-A pellets achieved 3.1 mS cm-1 ionic conductivity at 25 C in symmetric blocking cells."`
  - `s1-p2`: `"Cycle stability beyond 500 cycles at 60 C was not evaluated."`
- `secondary-material.json` (`S2`) + `secondary-publisher.xml`:
  - `s2-p1`: `"Cold-pressed Li6PS5Br-B composite achieved 1.8 mS cm-1 ionic conductivity at 25 C under 100 MPa stack pressure; raw impedance tables are omitted."`

## 2. Three-Stage CLI Invocation

```bash
# Stage 1: prepare reading pack, XML formula check, and alignment candidates
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" prepare \
  --input /input --work /app/work --output /app/output

# Stage 2: agent reads /input/task.md + /app/work/reading/*.md + json hints
# and writes /app/work/kg_draft.json (example snippet below)

# Stage 3: quote_fill, >=5 queries, 8-check audit, multi-format export, SHA-256 seal
python3 -B "$SKILL_DIR/scripts/kg_workflow.py" finalize \
  --input /input --work /app/work --output /app/output
```

## 3. Sample Synthetic `/app/work/kg_draft.json` (Abbreviated)

```json
{
  "case_id": "SYN-EX-01",
  "summary": "Synthetic example contrasting sintered Li6PS5Cl-A (S1) and cold-pressed Li6PS5Br-B (S2) while keeping distinct halide specimens separate.",
  "entities": [
    {
      "id": "E1",
      "name": "Li6PS5Cl-A",
      "canonical_name": "Li6PS5Cl-A",
      "type": "material",
      "source_id": "S1",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "evidence": [{"source_id": "S1", "paragraph_id": "s1-p1", "quote": "Sintered Li6PS5Cl-A pellets"}]
    },
    {
      "id": "E2",
      "name": "ionic conductivity (S1)",
      "canonical_name": "ionic conductivity",
      "type": "metric",
      "source_id": "S1",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "evidence": [{"source_id": "S1", "paragraph_id": "s1-p1", "quote": "3.1 mS cm-1 ionic conductivity at 25 C"}]
    },
    {
      "id": "E3",
      "name": "Li6PS5Br-B",
      "canonical_name": "Li6PS5Br-B",
      "type": "material",
      "source_id": "S2",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "evidence": [{"source_id": "S2", "paragraph_id": "s2-p1", "quote": "Cold-pressed Li6PS5Br-B composite"}]
    },
    {
      "id": "E4",
      "name": "ionic conductivity (S2)",
      "canonical_name": "ionic conductivity",
      "type": "metric",
      "source_id": "S2",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "evidence": [{"source_id": "S2", "paragraph_id": "s2-p1", "quote": "1.8 mS cm-1 ionic conductivity at 25 C"}]
    }
  ],
  "relations": [
    {
      "id": "R1",
      "source": "E1",
      "target": "E2",
      "type": "evaluates_on",
      "status": "supported",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "conditions": {"temperature": "25 C", "value": "3.1 mS cm-1"},
      "statement": "Sintered Li6PS5Cl-A achieved 3.1 mS cm-1 ionic conductivity at 25 C.",
      "evidence": [{"source_id": "S1", "paragraph_id": "s1-p1", "quote": "Sintered Li6PS5Cl-A pellets achieved 3.1 mS cm-1 ionic conductivity at 25 C"}]
    },
    {
      "id": "R2",
      "source": "E3",
      "target": "E4",
      "type": "evaluates_on",
      "status": "supported",
      "attribution": "author_claim",
      "evidence_strength": "direct_experimental",
      "conditions": {"temperature": "25 C", "stack_pressure": "100 MPa", "value": "1.8 mS cm-1"},
      "statement": "Cold-pressed Li6PS5Br-B achieved 1.8 mS cm-1 ionic conductivity at 25 C under 100 MPa.",
      "evidence": [{"source_id": "S2", "paragraph_id": "s2-p1", "quote": "Cold-pressed Li6PS5Br-B composite achieved 1.8 mS cm-1 ionic conductivity at 25 C under 100 MPa"}]
    }
  ],
  "cross_paper_alignments": [
    {
      "id": "AL1",
      "canonical_concept": "Ionic conductivity",
      "entity_type": "metric",
      "aligned_entity_ids": ["E2", "E4"],
      "work_ids": ["S1", "S2"],
      "rationale": "Both papers report room-temperature ionic conductivity (mS cm-1).",
      "evidence": [
        {"source_id": "S1", "paragraph_id": "s1-p1", "quote": "3.1 mS cm-1 ionic conductivity at 25 C"},
        {"source_id": "S2", "paragraph_id": "s2-p1", "quote": "1.8 mS cm-1 ionic conductivity at 25 C"}
      ]
    }
  ],
  "non_merge_conflicts": [
    {
      "id": "NM1",
      "entity_ids": ["E1", "E3"],
      "labels": ["Li6PS5Cl-A", "Li6PS5Br-B"],
      "conflict_type": "distinct_halide_composition_and_processing",
      "decision": "kept_separate",
      "reason": "Cl vs Br argyrodite composition and sintered pellet vs cold-pressed 100 MPa composite cannot be merged.",
      "evidence": [
        {"source_id": "S1", "paragraph_id": "s1-p1", "quote": "Sintered Li6PS5Cl-A pellets"},
        {"source_id": "S2", "paragraph_id": "s2-p1", "quote": "Cold-pressed Li6PS5Br-B composite"}
      ]
    }
  ],
  "unreported_items": [
    {
      "id": "U1",
      "topic": "60 C durability beyond 500 cycles",
      "category": "unreported_experiment",
      "status": "unreported",
      "detail": "S1 explicitly noted cycle stability beyond 500 cycles at 60 C was not evaluated.",
      "evidence": [{"source_id": "S1", "paragraph_id": "s1-p2", "quote": "Cycle stability beyond 500 cycles at 60 C was not evaluated"}]
    }
  ]
}
```

## 4. Sample Stage 3 Console Output (Schematic)

```json
{
  "status": "PASS",
  "exit_code": 0,
  "case_id": "SYN-EX-01",
  "seal_status": "SEAL_INTACT",
  "entity_count": 4,
  "relation_count": 2,
  "query_count": 5,
  "deliverables": [
    "audit_report.json",
    "edges.csv",
    "kg_preview.png",
    "kg_report.md",
    "knowledge_graph.graphml",
    "knowledge_graph.json",
    "knowledge_graph.mmd",
    "nodes.csv",
    "query_results.json",
    "query_results.md",
    "result.json"
  ]
}
```
