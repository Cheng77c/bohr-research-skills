# Minimal 2-Paper Illustrative Example (Synthetic Only)

> **Notice**: All papers, DOIs, JATS paragraphs, XML snippets, knowledge graph items, and query results below are **100% synthetic illustrative examples (`示意输出`)** showing the exact workflow and JSON contracts; they are NOT derived from any formal evaluation case.

## 1. Synthetic Input Corpus (`/input/`)

- `case.json` (Shape C nested `required_fields` + Shape D companion files):
```json
{
  "case_id": "SYNTH-KG-2026-01",
  "doi": "10.1000/synth.paper1",
  "title": "Porous Carbon Catalysts for CO2 Electroreduction",
  "authors": ["Alice Chen", "Bob Li"],
  "output_contract": {
    "required_fields": ["case_id", "status", "result", "knowledge_graph", "queries", "sources", "uncertainty", "change_records"],
    "files": {"kg": "kg.json", "queries": "queries.json"}
  }
}
```

- `corpus-manifest.json` (Paper-1 vs Paper-2 strictly separated):
```json
{
  "papers": [
    {
      "source_id": "P1", "role": "primary",
      "doi": "10.1000/synth.paper1",
      "title": "Porous Carbon Catalysts for CO2 Electroreduction",
      "authors": ["Alice Chen", "Bob Li"], "license": "CC-BY-4.0",
      "file": "primary-material.json"
    },
    {
      "source_id": "P2", "role": "secondary",
      "doi": "10.1000/synth.paper2",
      "title": "Nitrogen-Doped Biochar Electrodes in Neutral Electrolytes",
      "authors": ["Clara Wu", "David Park"], "license": "CC-BY-4.0",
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
    {"paragraph_id": "p1-abs-1", "section": "Abstract", "text": "Porous carbon catalyst PC-700 was evaluated for CO2 electroreduction in 0.5 M KHCO3 and achieved 84% Faradaic efficiency at -0.8 V vs RHE."},
    {"paragraph_id": "p1-res-2", "section": "Results", "text": "PC-700 outperformed unmodified graphite (41% Faradaic efficiency) in 0.5 M KHCO3; durability beyond 12 h was not reported."}
  ]
}
```

- `secondary-material.json` + `secondary-publisher.xml` (excerpt; note linearized `CO2` verified against `<p id="p2-sec1-p1">...CO<sub>2</sub>...</p>`):
```json
{
  "source_id": "P2",
  "paragraphs": [
    {"paragraph_id": "p2-sec1-p1", "section": "Methods", "text": "Nitrogen-doped porous carbon biochar BC-N800 was evaluated for CO2 electroreduction in 0.1 M NaHCO3 using a flow cell."},
    {"paragraph_id": "p2-sec2-p2", "section": "Results", "text": "BC-N800 reached 76% Faradaic efficiency at -0.9 V vs RHE, whereas Smith et al. previously reported higher selectivity at elevated pressure."}
  ]
}
```

## 2. Workflow Invocation

```bash
# Step 0: Deterministic inventory, Paper-1/Paper-2 isolation & Early-Flush result.json
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode init --input /input --output /app/output

# Steps 1-4: Agent reads both papers + secondary-publisher.xml deeply, builds KG + executes >=3 queries
#            via concise Python traversal in /app/work/, writes /app/output/result.json (+ kg.json, queries.json)

# Step 5: Independent raw-corpus anti-trap gate & atomic SHA-256 sealing
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode verify --input /input --output /app/output
```

## 3. Illustrative `result.json` Deliverable (Schematic Excerpt — Example Only)

```json
{
  "case_id": "SYNTH-KG-2026-01",
  "status": "completed",
  "result": {
    "summary": "Constructed a dual-paper grounded KG (6 entities, 5 relations, 1 cross-paper alignment, 1 non-merge conflict, 3 executed multi-hop queries). All locators are organizer JATS paragraph_id values; no PDF page numbers, image pixels, supplementary files, or raw data tables are present."
  },
  "sources": [
    {"source_id": "P1", "role": "primary", "doi": "10.1000/synth.paper1", "title": "Porous Carbon Catalysts for CO2 Electroreduction", "authors": ["Alice Chen", "Bob Li"]},
    {"source_id": "P2", "role": "secondary", "doi": "10.1000/synth.paper2", "title": "Nitrogen-Doped Biochar Electrodes in Neutral Electrolytes", "authors": ["Clara Wu", "David Park"]}
  ],
  "knowledge_graph": {
    "entities": [
      {"id": "E01", "name": "PC-700", "type": "material", "aliases": ["porous carbon catalyst PC-700"], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3, -0.8 V vs RHE", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "Porous carbon catalyst PC-700 was evaluated for CO2 electroreduction in 0.5 M KHCO3"}]},
      {"id": "E02", "name": "CO2 electroreduction (P1)", "type": "task", "aliases": ["CO2RR"], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "evaluated for CO2 electroreduction in 0.5 M KHCO3"}]},
      {"id": "E03", "name": "unmodified graphite", "type": "material", "aliases": [], "source_id": "P1", "attribution": "author_claim", "conditions": "0.5 M KHCO3", "evidence": [{"source_id": "P1", "paragraph_id": "p1-res-2", "locator_type": "jats_paragraph_id", "quote": "PC-700 outperformed unmodified graphite (41% Faradaic efficiency)"}]},
      {"id": "E04", "name": "BC-N800", "type": "material", "aliases": ["nitrogen-doped porous carbon biochar"], "source_id": "P2", "attribution": "author_claim", "conditions": "0.1 M NaHCO3, -0.9 V vs RHE, flow cell", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec1-p1", "locator_type": "jats_paragraph_id", "quote": "Nitrogen-doped porous carbon biochar BC-N800 was evaluated for CO2 electroreduction"}]},
      {"id": "E05", "name": "CO2 electroreduction (P2)", "type": "task", "aliases": ["CO2RR"], "source_id": "P2", "attribution": "author_claim", "conditions": "0.1 M NaHCO3 flow cell (CO2 verified as CO<sub>2</sub> in XML)", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec1-p1", "locator_type": "jats_paragraph_id", "quote": "evaluated for CO2 electroreduction in 0.1 M NaHCO3"}]},
      {"id": "E06", "name": "elevated-pressure selectivity (Smith et al.)", "type": "finding", "aliases": [], "source_id": "P2", "attribution": "cited_prior_work", "conditions": "elevated pressure (exact value unreported)", "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "Smith et al. previously reported higher selectivity at elevated pressure"}]}
    ],
    "relations": [
      {"id": "R01", "head": "E01", "tail": "E02", "type": "evaluates_on", "direction": "head->tail", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.5 M KHCO3, -0.8 V vs RHE, 84% FE", "cross_paper": false, "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "achieved 84% Faradaic efficiency at -0.8 V vs RHE"}]},
      {"id": "R02", "head": "E01", "tail": "E03", "type": "outperforms", "direction": "head->tail", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.5 M KHCO3 (84% vs 41% FE)", "cross_paper": false, "evidence": [{"source_id": "P1", "paragraph_id": "p1-res-2", "locator_type": "jats_paragraph_id", "quote": "PC-700 outperformed unmodified graphite (41% Faradaic efficiency) in 0.5 M KHCO3"}]},
      {"id": "R03", "head": "E04", "tail": "E05", "type": "evaluates_on", "direction": "head->tail", "status": "supported", "evidence_strength": "direct_experimental", "attribution": "author_claim", "conditions": "0.1 M NaHCO3, -0.9 V vs RHE, 76% FE", "cross_paper": false, "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "BC-N800 reached 76% Faradaic efficiency at -0.9 V vs RHE"}]},
      {"id": "R04", "head": "E04", "tail": "E06", "type": "compares", "direction": "head->tail", "status": "uncertain", "evidence_strength": "secondary_citation", "attribution": "cited_prior_work", "conditions": "Ambient flow cell vs cited elevated pressure", "cross_paper": false, "evidence": [{"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "whereas Smith et al. previously reported higher selectivity at elevated pressure"}]},
      {"id": "R05", "head": "E01", "tail": "E04", "type": "compares", "direction": "head->tail", "status": "unconfirmed", "evidence_strength": "unconfirmed", "attribution": "author_claim", "conditions": "No matched electrolyte/potential head-to-head test across P1 and P2", "cross_paper": true, "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "in 0.5 M KHCO3 and achieved 84% Faradaic efficiency at -0.8 V vs RHE"}, {"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "BC-N800 reached 76% Faradaic efficiency at -0.9 V vs RHE"}]}
    ],
    "cross_paper_alignments": [
      {"alignment_id": "A01", "canonical_concept": "CO2 electroreduction task", "decision": "merged", "entity_ids": ["E02", "E05"], "source_ids": ["P1", "P2"], "merge_justification": "Both independent papers (distinct DOIs) evaluate electrochemical CO2 reduction.", "scope_boundary": "Task family aligned only; electrolytes (0.5 M KHCO3 vs 0.1 M NaHCO3) and applied potentials remain separate.", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "evaluated for CO2 electroreduction in 0.5 M KHCO3"}, {"source_id": "P2", "paragraph_id": "p2-sec1-p1", "locator_type": "jats_paragraph_id", "quote": "evaluated for CO2 electroreduction in 0.1 M NaHCO3"}]}
    ],
    "non_merge_conflicts": [
      {"conflict_id": "C01", "concept_surface": "porous carbon catalyst", "decision": "kept_separate", "entity_ids": ["E01", "E04"], "source_ids": ["P1", "P2"], "conflict_type": "distinct_physical_sample", "reason": "PC-700 (P1, 0.5 M KHCO3, -0.8 V) and N-doped biochar BC-N800 (P2, 0.1 M NaHCO3, -0.9 V) are distinct physical samples tested under non-comparable conditions.", "evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "Porous carbon catalyst PC-700 was evaluated"}, {"source_id": "P2", "paragraph_id": "p2-sec1-p1", "locator_type": "jats_paragraph_id", "quote": "Nitrogen-doped porous carbon biochar BC-N800 was evaluated"}]}
    ]
  },
  "queries": [
    {"query_id": "Q01", "question": "Which direct experimental performance claims are evidenced for PC-700?", "query_type": "entity_neighborhood", "executed": true, "subgraph": {"node_ids": ["E01", "E02", "E03"], "edge_ids": ["R01", "R02"]}, "answer_summary": "PC-700 achieved 84% FE at -0.8 V vs RHE in 0.5 M KHCO3 and outperformed unmodified graphite (41% FE).", "supporting_evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "achieved 84% Faradaic efficiency at -0.8 V vs RHE"}, {"source_id": "P1", "paragraph_id": "p1-res-2", "locator_type": "jats_paragraph_id", "quote": "PC-700 outperformed unmodified graphite (41% Faradaic efficiency)"}], "uncertain_or_unconfirmed": ["Durability beyond 12 h is explicitly not reported in p1-res-2."]},
    {"query_id": "Q02", "question": "How do P1 and P2 compare on CO2 electroreduction, and why can PC-700 and BC-N800 not be merged?", "query_type": "cross_paper_comparison", "executed": true, "subgraph": {"node_ids": ["E01", "E02", "E04", "E05"], "edge_ids": ["R01", "R03", "R05"]}, "answer_summary": "Both papers study CO2 electroreduction (aligned via A01), reporting 84% FE (PC-700, 0.5 M KHCO3, -0.8 V) vs 76% FE (BC-N800, 0.1 M NaHCO3, -0.9 V), but distinct materials and non-matched conditions block direct ranking.", "supporting_evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "achieved 84% Faradaic efficiency at -0.8 V vs RHE"}, {"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "BC-N800 reached 76% Faradaic efficiency at -0.9 V vs RHE"}], "uncertain_or_unconfirmed": ["R05 is unconfirmed: no matched electrolyte/potential test compares PC-700 and BC-N800 directly; C01 keeps them separate."]},
    {"query_id": "Q03", "question": "Which relations depend on secondary citations or remain unconfirmed?", "query_type": "conflict_audit", "executed": true, "subgraph": {"node_ids": ["E01", "E04", "E06"], "edge_ids": ["R04", "R05"]}, "answer_summary": "R04 rests on a secondary citation (Smith et al. elevated pressure without numeric selectivity), while R05 is an unconfirmed cross-paper comparison across incompatible conditions.", "supporting_evidence": [{"source_id": "P2", "paragraph_id": "p2-sec2-p2", "locator_type": "jats_paragraph_id", "quote": "Smith et al. previously reported higher selectivity at elevated pressure"}], "uncertain_or_unconfirmed": ["Exact pressure and selectivity values from Smith et al. are unreported in P2.", "Direct ranking between PC-700 and BC-N800 is unconfirmed."]}
  ],
  "uncertainty": [
    "No PDF page numbers exist in this corpus; all citations use organizer JATS paragraph_id values.",
    "No image pixels, supplementary files, or raw experimental tables are provided; no unstated values are inferred.",
    "PC-700 durability beyond 12 h is unreported (P1, p1-res-2)."
  ],
  "change_records": [
    {"step": "kg_gate_init", "action": "inventoried_raw_corpus_and_early_flushed_result_json"},
    {"step": "agent_kg_and_queries", "action": "extracted_dual_paper_kg_alignments_conflicts_and_3_queries"},
    {"step": "kg_gate_verify", "action": "passed_raw_corpus_verification_and_sha256_sealing"}
  ]
}
```
