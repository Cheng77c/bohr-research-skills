# Literature KG Ontology, Evidence Rules & Alignment Guide

## 1. Core Ontology (7 Entity Types & 7 Directed Relation Types)

### Entity Types (`entities[].type`)
| Type | Scope | Modeling Rule |
|---|---|---|
| `researcher` | Paper authors or cited researchers (`Smith et al.`) | Distinguish paper authors from cited prior researchers; never copy Paper-1 authors onto Paper 2. |
| `material` | Catalysts, electrodes, substrates, chemical species, specimens | Keep distinct stoichiometries/morphologies as separate nodes (`Cu85Ag15-NF` vs `Cu70Ag30-GDE`). |
| `method` | Experimental protocols, reactors, synthesis routes, analytical techniques | Record exact reactor/protocol scope (`H-cell`, `flow cell`, `sputtering`). |
| `task` | Scientific problem or benchmark (`CO2RR`, target synthesis) | Good candidate for cross-paper alignment when both papers study the same task. |
| `metric` | Quantitative evaluation quantity (`C2H4 Faradaic efficiency`, `partial current density`) | Align metric definitions across papers while keeping numeric values strictly per-paper in `conditions` or `finding`. |
| `finding` | Paper-specific experimental outcome or mechanistic conclusion | **NEVER merge `finding` nodes across papers** and never collapse multiple papers' numbers into one finding. |
| `condition` | Experimental regime (`0.1 M KHCO3`, `1.0 M KOH`, `-0.8 V vs RHE`, `25 C`, `10 h`) | Preserve exact numeric values and units; link via `depends_on` or `relations[].conditions`. |

### Directed Relation Types (`relations[].type`)
| Type | Direction (`source -> target`) | When to Use |
|---|---|---|
| `uses` | `method/material/researcher -> material/method/condition` | Paper employs a specimen, electrolyte, or technique. |
| `evaluates_on` | `material/method -> task/metric/condition` | Specimen or protocol is tested on a task, metric, or operating regime. |
| `compares` | `material/method -> material/method` | Direct experimental or cited comparison between two systems. |
| `outperforms` | `material/method -> material/method` | Quantitative superiority demonstrated under stated `conditions`. |
| `supports` | `finding/material/method -> finding/method` | Experimental observation supports a claim or mechanism. |
| `contradicts` | `finding/material -> finding/material` | Conflicting outcome across controls or conditions (preserve conditions!). |
| `depends_on` | `finding/metric/material -> condition/method/material` | Result is explicitly contingent on a mechanism, electrolyte, or operating regime. |

## 2. Attribution & Evidence Strength Ladder

Every entity and relation carries both `attribution` and `evidence_strength`:

- **`attribution`**:
  - `author_claim`: tested or argued by the paper's own authors.
  - `cited_prior_work`: reported from an external reference (e.g., `"Prior work by X et al. (2023) reported..."`).
  - `background`: general domain context without new experimental proof.
- **`evidence_strength`** (strictly ordered):
  1. `direct_experimental`: directly measured in the paper's own experiments (`author_claim` only; never for prior citations or unconfirmed clauses).
  2. `direct_author_claim`: author's qualitative interpretation or synthesis directly grounded in paper text.
  3. `secondary_citation`: quantitative or qualitative result attributed to cited prior work.
  4. `speculative_or_cooccurrence`: hypothesis, co-occurrence, or tentative mechanism without direct verification.
  5. `unconfirmed`: explicitly stated as unconfirmed, untested, or not evaluated.

## 3. Cross-Paper Alignment vs Non-Merge Rules

1. **Require `>= 2` distinct `work_id`s**: Same-paper multi-format files (e.g., JSON + JATS XML sharing a DOI) share one `work_id` and NEVER constitute cross-paper alignment.
2. **Align abstract concepts, NOT physical specimens or findings**:
   - Allowed alignments: shared `task` (e.g., `CO2RR`), shared `metric` definition (e.g., `C2H4 FE`), shared generic chemical product (`C2H4`), or shared reference scale (`RHE`).
   - Mandatory non-merge (`non_merge_conflicts`): distinct physical specimens, alloy compositions, synthesis routes, electrolytes, reactor architectures, or experimental conditions (`decision: "kept_separate"`).
   - Forbidden: merging any `finding` node across papers, or placing the same entity pair in both `cross_paper_alignments` and `non_merge_conflicts`.

### Quick Decision Matrix (Align vs Keep Separate)
| Candidate Pair Across Papers | Decision | Rationale |
|---|---|---|
| Same scientific task (`CO2RR` in P1 & P2) | `cross_paper_alignments` | Shared domain problem spanning `>= 2` distinct `work_id`s |
| Same metric definition (`C2H4 FE` in P1 & P2) | `cross_paper_alignments` | Shared metric concept; numeric values stay separate per-paper |
| Distinct catalyst specimens (`Cu85Ag15-NF` vs `Cu70Ag30-GDE`) | `non_merge_conflicts` | Different stoichiometry, morphology, and fabrication route |
| Distinct reactors/electrolytes (`0.1 M KHCO3 H-cell` vs `1.0 M KOH flow cell`) | `non_merge_conflicts` | Non-comparable pH, mass transport, and current-density regime |
| Paper-level experimental conclusions (`finding` nodes) | Never merge | Merging `finding` nodes triggers `E_FINDING_MERGED` |
| Same-paper JSON + JATS XML (`P2` JSON & `P2` XML) | Never cross-paper | Identical canonical `work_id`; aligning triggers `E_FALSE_CROSS_PAPER` |

## 4. JATS XML Formula & Sub/Superscript Verification

When publisher JATS XML (`*.xml`) accompanies linearized JSON paragraphs:
- Stage 1 parses `<inline-formula>`, `<disp-formula>`, `<tex-math>`, `<sub>`, and `<sup>` into `/app/work/jats_xml_formulas.json`.
- Cross-check chemical stoichiometries (`Cu_{70}Ag_{30}` vs `Cu70Ag30`), species (`CO_{2}RR`, `C_{2}H_{4}`), and units (`cm^{-2}` vs `cm-2`) before finalizing entity names and `conditions`.
- Inspect `linearized_matches_json` in `/app/work/jats_xml_formulas.json` to verify no formula term was silently corrupted during text linearization.
- Use verbatim substrings from either the JSON paragraph or XML linearized text for `evidence[].quote`.

## 5. Deterministic Graph Queries (5 Built-In + Custom Specs)

Stage 3 executes five deterministic pure-Python graph queries directly over the normalized KG, plus any `custom_queries` in `kg_draft.json`:

| Query ID | Traversal Scope | Primary Output |
|---|---|---|
| `Q1_cross_paper_comparison` | `cross_paper_alignments` spanning `>= 2` `work_id`s + incident edges + `non_merge_conflicts` | Per-paper breakdown of metrics/conditions without collapsing values, plus blocking boundaries |
| `Q2_multi_hop_provenance` | Directed BFS (up to 4 hops) from `material`/`method` to `metric`/`condition`/`finding` | Multi-hop node/edge chains with per-hop attribution and weakest-link `evidence_strength` |
| `Q3_conflict_and_boundary_audit` | `contradicts`/`depends_on` edges, `conflicting`/`uncertain`/`unconfirmed` relations, `non_merge_conflicts` | Explicit conflict and boundary inventory with grounded quotes |
| `Q4_quantitative_evidence_audit` | All directed relations grouped by `evidence_strength` and `attribution` | Separation of directly tested experimental metrics from cited prior work and speculation |
| `Q5_gap_and_unreported_check` | `unreported_items`, `unconfirmed` edges, and raw `evidence_boundaries` | Honest inventory of untested conditions and absent modalities |

### Supported `custom_queries[]` Specification Keys
- `query_type`: `filter_nodes`, `filter_relations`, `neighbors`, `shortest_path`, or `keyword_search`.
- `entity_types` / `relation_types` / `work_ids` / `keywords`: deterministic filters.
- `node_ids`, `start_node`, `end_node`, `max_hops`: neighborhood or shortest-path traversal seeds.

## 6. Evidence Boundaries, Anti-Trap Checks & Incremental Updates

- **PDF Pages**: When `has_pdf_pages=false`, cite JATS `(source_id, paragraph_id)` only. Never attach `page`/`pdf_page` keys or claim `"page 1"` / `"第1页"`. Negated disclaimers (EN/ZH) are allowed with zero false positives.
- **Absent Modalities**: When `has_image_pixels`, `has_supplementary_files`, or `has_raw_data` is `false`, never report numerical readings or visual features from omitted figures, supplements, or raw tables. Document omissions explicitly in `unreported_items`.
- **Paper-1 Metadata Isolation**: Root `doi`, `title`, and `authors` on `case.json` or `material.json` belong strictly to Paper 1; never propagate them onto Paper 2 `sources`, entities, relations, or evidence.
- **Incremental Update Discipline**: When integrating a second paper into an existing graph, preserve Paper 1 entity IDs, append Paper 2 entities/relations with distinct IDs, and log preserved IDs, added IDs, alignments, and kept-separate conflicts in `change_records[]`.
- **8-Check Audit & Acyclic Sealing**: Stage 3 validates all claims independently against raw `/input` (exiting `2` with repair hints on any violation) and seals all sibling deliverables plus `result.json#core` with SHA-256 hashes inside `result.json["verification"]`.

