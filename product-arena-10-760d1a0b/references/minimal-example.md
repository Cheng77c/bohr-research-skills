# Minimal End-to-End Example (Illustrative Only)

> **Notice**: All papers, DOIs, quotes, and outputs below are synthetic **illustrative examples (`示意输出`)** to demonstrate exact schemas and CLI usage; they are NOT formal evaluation case answers.

## 1. Illustrative Input Bundle (`/input/`)

- `case.json`:
```json
{
  "case_id": "EXAMPLE-KG-01",
  "doi": "10.1000/example.p1",
  "title": "Porous Carbon Catalysts for CO2 Electroreduction",
  "authors": ["Alice Chen", "Bob Li"],
  "output_contract": {
    "required_fields": ["case_id", "status", "result", "knowledge_graph", "queries", "sources", "uncertainty"],
    "files": {"kg": "kg.json", "queries": "queries.json"}
  }
}
```

- `corpus-manifest.json`:
```json
{
  "papers": [
    {
      "source_id": "P1",
      "role": "primary",
      "doi": "10.1000/example.p1",
      "title": "Porous Carbon Catalysts for CO2 Electroreduction",
      "authors": ["Alice Chen", "Bob Li"],
      "license": "CC-BY-4.0",
      "source_hash": "sha256:p1-example",
      "file": "primary-material.json"
    },
    {
      "source_id": "P2",
      "role": "secondary",
      "doi": "10.1000/example.p2",
      "title": "Activated Biochar Electrodes in Neutral Electrolytes",
      "authors": ["Clara Wu", "David Park"],
      "license": "CC-BY-4.0",
      "source_hash": "sha256:p2-example",
      "files": ["secondary-material.json", "secondary-publisher.xml"]
    }
  ]
}
```

- `primary-material.json` (excerpt):
```json
{
  "source_id": "P1",
  "paragraphs": [
    {"paragraph_id": "p1-abs-1", "section": "Abstract", "text": "Porous carbon catalyst PC-700 was evaluated for CO2 electroreduction in 0.5 M KHCO3 and achieved a Faradaic efficiency of 84% at -0.8 V vs RHE."},
    {"paragraph_id": "p1-res-2", "section": "Results", "text": "PC-700 outperformed unmodified graphite (41% Faradaic efficiency) under identical 0.5 M KHCO3 electrolyte conditions; long-term durability beyond 12 h was not reported."}
  ]
}
```

- `secondary-material.json` (excerpt):
```json
{
  "source_id": "P2",
  "paragraphs": [
    {"paragraph_id": "p2-sec1-p1", "section": "Methods", "text": "Nitrogen-doped porous carbon biochar (BC-N800) was tested for CO2 electroreduction in 0.1 M NaHCO3 using CO2-saturated flow cells."},
    {"paragraph_id": "p2-sec2-p2", "section": "Results", "text": "BC-N800 reached 76% Faradaic efficiency at -0.9 V vs RHE, whereas prior work by Smith et al. reported higher selectivity at elevated pressure."}
  ]
}
```

## 2. Step-by-Step Invocation

```bash
# Step 1: Scan & Early-Flush
python3 -B "$SKILL_DIR/scripts/kg_scan.py" --input /input --work /app/work --out /app/output

# Step 2: Agent reads /app/work/corpus_brief.md and writes /app/work/kg_draft.json (see below)

# Step 3: Build KG, execute >=3 queries, seal deliverables
python3 -B "$SKILL_DIR/scripts/kg_build_query.py" --work /app/work --out /app/output

# Step 4: Independent raw-corpus verification gate
python3 -B "$SKILL_DIR/scripts/kg_verify.py" --input /input --out /app/output
```

## 3. Illustrative `/app/work/kg_draft.json`

```json
{
  "topic": "Porous Carbon Catalysts for CO2 Electroreduction",
  "entities": [
    {"id": "E01", "name": "PC-700", "type": "sample", "aliases": ["porous carbon catalyst PC-700"], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3, -0.8 V vs RHE", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": ""}]},
    {"id": "E02", "name": "CO2 electroreduction (P1)", "type": "task", "aliases": ["CO2RR"], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": "CO2 electroreduction"}]},
    {"id": "E03", "name": "unmodified graphite", "type": "material", "aliases": [], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3", "evidence": [{"source_id": "P1", "paragraph_id": "p1-res-2", "quote": "unmodified graphite"}]},
    {"id": "E04", "name": "BC-N800", "type": "sample", "aliases": ["nitrogen-doped porous carbon biochar"], "source_id": "P2", "attribution": "author_claim", "conditions": "0.1 M NaHCO3, -0.9 V vs RHE", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec1-p1", "quote": ""}]},
    {"id": "E05", "name": "CO2 electroreduction (P2)", "type": "task", "aliases": ["CO2RR"], "source_id": "P2", "attribution": "author_claim", "conditions": "0.1 M NaHCO3 flow cell", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec1-p1", "quote": "CO2 electroreduction"}]}
  ],
  "relations": [
    {"id": "R01", "head": "E01", "tail": "E02", "type": "evaluates_on", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.5 M KHCO3, -0.8 V vs RHE, 84% FE", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": ""}]},
    {"id": "R02", "head": "E01", "tail": "E03", "type": "outperforms", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.5 M KHCO3 (84% vs 41% FE)", "evidence": [{"source_id": "P1", "paragraph_id": "p1-res-2", "quote": ""}]},
    {"id": "R03", "head": "E04", "tail": "E05", "type": "evaluates_on", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.1 M NaHCO3, -0.9 V vs RHE, 76% FE", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec2-p2", "quote": ""}]},
    {"id": "R04", "head": "E01", "tail": "E04", "type": "compares", "status": "unconfirmed", "evidence_strength": "unconfirmed", "attribution": "author_claim", "conditions": "No head-to-head test under matched electrolyte/potential", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": "0.5 M KHCO3"}, {"source_id": "P2", "paragraph_id": "p2-sec1-p1", "quote": "0.1 M NaHCO3"}]}
  ],
  "cross_paper_alignments": [
    {"alignment_id": "A01", "canonical_concept": "CO2 electroreduction task", "decision": "merged", "entity_ids": ["E02", "E05"], "source_ids": ["P1", "P2"], "merge_justification": "Both independent papers evaluate electrochemical CO2 reduction.", "scope_boundary": "Task family aligned only; electrolytes and potentials remain separate.", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": "CO2 electroreduction"}, {"source_id": "P2", "paragraph_id": "p2-sec1-p1", "quote": "CO2 electroreduction"}]}
  ],
  "non_merge_conflicts": [
    {"conflict_id": "C01", "concept_surface": "porous carbon catalyst", "decision": "kept_separate", "entity_ids": ["E01", "E04"], "source_ids": ["P1", "P2"], "conflict_type": "distinct_physical_sample", "reason": "PC-700 (P1, 0.5 M KHCO3, -0.8 V) and BC-N800 (P2, N-doped biochar, 0.1 M NaHCO3, -0.9 V) are distinct physical samples tested under non-comparable conditions.", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "quote": ""}, {"source_id": "P2", "paragraph_id": "p2-sec1-p1", "quote": ""}]}
  ],
  "unreported_and_uncertainties": [
    {"item": "PC-700 durability beyond 12 h", "category": "unreported_in_text", "source_ids": ["P1"], "detail": "Explicitly noted as not reported in p1-res-2."}
  ],
  "queries": [
    {"query_id": "Q01", "question": "Which catalyst comparisons are directly evidenced for PC-700?", "type": "entity_neighborhood", "seed_entities": ["E01"], "max_hops": 1},
    {"query_id": "Q02", "question": "How do P1 and P2 compare on CO2 electroreduction, and which objects must NOT be merged?", "type": "cross_paper_comparison", "seed_entities": ["E02"], "max_hops": 2},
    {"query_id": "Q03", "question": "What relations or comparisons remain unconfirmed or non-mergeable across the corpus?", "type": "conflict_audit", "keywords": ["porous carbon"]}
  ]
}
```

## 4. Illustrative Verification Output (`verify_report.json` — Example Only)

```json
{
  "status": "PASS",
  "exit_code": 0,
  "case_id": "EXAMPLE-KG-01",
  "error_count": 0,
  "warning_count": 0,
  "seal": {"status": "SEAL_INTACT", "checked": 3, "drift": []},
  "summary": {"distinct_raw_works": 2, "covered_works": 2, "entities": 5, "relations": 4, "executed_queries": 3}
}
```
