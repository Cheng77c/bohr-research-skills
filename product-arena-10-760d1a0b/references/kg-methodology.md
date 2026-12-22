# Scientific Literature Knowledge Graph Methodology Handbook

Deep domain reference for **Arm A+E Hybrid** multi-paper knowledge graph construction, cross-paper scientific reasoning, XML formula verification, and multi-hop graph querying.

---

## 1. Entity & Relation Ontology

### 1.1 Seven Core Entity Types (`entities[*]`)
Every entity MUST correspond to an explicitly named scientific object in the raw JATS text—never a textbook concept invented from prior memory.

| `type` | What Belongs Here | Required Scientific Precision | Anti-Hallucination Guard |
| :--- | :--- | :--- | :--- |
| `researcher` | Named paper authors, study groups, or explicitly cited research teams | Preserve full author names and paper attribution (`P1` vs `P2` vs cited prior work) | Never attach Paper-1 authors to Paper-2 nodes |
| `material` | Physical specimens, catalysts, reagents, compounds, biological samples, cohorts, cell lines, datasets | Keep distinct physical batches, dopings, formulations, or cohorts as **separate nodes** (`PC-700` vs `BC-N800`) | Shared generic nouns (`porous carbon`, `control group`) do NOT imply identical materials |
| `method` | Experimental protocols, synthesis routes, analytical instruments, algorithms, model architectures | Capture key hyperparameters, synthesis temperatures, assay protocols, or statistical tests | Distinguish a named method family from a paper-specific trained model instance |
| `task` | Scientific problem, reaction, clinical endpoint, benchmark task, or diagnostic objective | Record exact domain scope (e.g., `CO2 electroreduction`, `in-vitro cytotoxicity assay`) | Separate broad task family alignment from paper-specific evaluation setups |
| `metric` | Quantitative observables and evaluation criteria (Faradaic efficiency, IC50, AUC, yield, durability) | Bind exact units, baselines, reference electrodes/scales, and error bars (`± SD` / `IQR`) | Never normalize unstated units or invent missing denominator definitions |
| `finding` | Specific empirical outcomes, mechanistic claims, or negative/null results | Include exact numeric values, sample sizes `n`, statistical bounds, and applicability conditions | Never merge findings from two papers with different conditions into one combined number |
| `condition` | Operating parameters, electrolytes, potentials, temperatures, doses, pH, time windows, split protocols | Record explicit tested intervals and unreported boundary limits (e.g., `0.5 M KHCO3, -0.8 V vs RHE`) | Never extrapolate outside the tested parameter range reported in text |

### 1.2 Seven Core Directed Relation Types (`relations[*]`)
Every relation MUST specify `head`, `tail`, `type`, `direction`, `status`, `evidence_strength`, `attribution`, quantitative `conditions`, `cross_paper`, and verbatim `evidence`:

| `type` | Typical `head -> tail` | Direction & Scientific Validity Constraint |
| :--- | :--- | :--- |
| `uses` | `method / material / researcher -> material / method / condition` | Explicitly employed in protocol; distinguish author's own procedure vs. cited prior setup |
| `evaluates_on` | `material / method -> task / metric / condition` | Tested directly under stated experimental parameters; bind exact numeric score in `conditions` |
| `compares` | `material / method / finding -> material / method / finding` | Non-reflexive (`head != tail`); tag `status: "unconfirmed"` across papers lacking matched conditions |
| `outperforms` | `material / method -> material / method` | Strictly directional (`head != tail`); requires controlled comparison under matched conditions in the same study—never infer across unmatched papers |
| `supports` | `finding / metric -> finding / method` | Empirical evidence backing a hypothesis or corroborating prior work; note full vs. partial scope |
| `contradicts` | `finding / metric -> finding / metric` | Non-reflexive (`head != tail`); captures empirical tension, direction reversal, or intra-source/cross-paper numerical discrepancy with exact condition contrasts |
| `depends_on` | `finding / metric / method -> condition / material` | Captures sensitivity to temperature, pH, electrolyte, dose, dataset split, or preprocessing step |

---

## 2. Evidence-Strength Grading & Attribution Rubric

Never collapse literature-review citations, paragraph co-occurrence, or author speculation into direct experimental evidence. Tag EVERY entity and relation on two orthogonal axes:

| Axis 1: `attribution` | Meaning | Mandatory Handling |
| :--- | :--- | :--- |
| `author_claim` | Directly executed, measured, or asserted by the current paper's authors | Eligible for `direct_experimental` or `direct_author_claim` |
| `cited_prior_work` | Summarized from external references in Introduction, Related Work, or Discussion | Cap `evidence_strength` at `secondary_citation`; never merge into current study's experimental claims |
| `background` | General domain definition or textbook framing mentioned in passing | Do not treat as novel empirical finding or controlled comparison |

| Axis 2: `evidence_strength` | Required Proof Standard |
| :--- | :--- |
| `direct_experimental` | Explicit measurement, controlled test, or table/text statistic from the paper's own experiments under stated `conditions` |
| `direct_author_claim` | Explicit qualitative or mechanistic interpretation stated by the authors without isolated quantitative ablation |
| `secondary_citation` | Fact attributed to a cited external work (`Smith et al. reported...`), not independently measured in this corpus |
| `speculative_or_cooccurrence` | Tentative discussion (`may suggest`, `could explain`) or entities merely co-occurring in one paragraph |
| `unconfirmed` | Scientifically relevant comparison or link explicitly lacking direct head-to-head evidence in the corpus |

**Attribution Disambiguation Rule**: When a Results/Discussion sentence contrasts current measurements with prior work (e.g., `"BC-N800 reached 76% FE, whereas Smith et al. reported higher selectivity at elevated pressure"`), split into TWO distinct claims: (1) `author_claim` / `direct_experimental` for the current paper's measurement, and (2) `cited_prior_work` / `secondary_citation` for the cited work—linked via an `uncertain` comparison edge noting unreported pressure/selectivity bounds.

---

## 3. Cross-Paper Alignment vs. Non-Merge Decision Matrix

Cross-paper alignment requires **>= 2 independent works** (`distinct work_id / DOI`). Multiple files representing the **same paper** (e.g., `secondary-material.json` + `secondary-publisher.xml`, or JSON + Markdown of Paper 1) share ONE `work_id` and NEVER constitute cross-paper evidence.

| Candidate Pair Across Papers | Decision | Target Array | Justification & Scope Standard |
| :--- | :--- | :--- | :--- |
| Exact same scientific task, standard metric definition, or canonical chemical/method family (`CO2RR` <-> `CO2 electroreduction`, `FE` <-> `Faradaic efficiency`) | **`merged`** | `cross_paper_alignments` | Cite verbatim JATS paragraphs from BOTH papers (`>= 2` distinct `work_id`s); state `scope_boundary` explicitly (e.g., task aligned only; electrolytes remain separate) |
| Same generic material, catalyst, or model term applied to different synthesis batches, dopings, physical specimens, or trained checkpoints | **`kept_separate`** | `non_merge_conflicts` (`distinct_physical_sample` / `distinct_model_instance`) | Preserve independent nodes; explain exact structural, compositional, or training differences from both texts |
| Same dataset or clinical cohort tested under different splits, preprocessing, sample sizes `n`, or inclusion criteria | **`kept_separate`** | `non_merge_conflicts` (`distinct_dataset_or_cohort`) | Never aggregate metrics across non-identical splits or cohorts |
| Same metric reported under incompatible experimental conditions (electrolyte, voltage, temperature, solvent, assay) | **`kept_separate`** | `non_merge_conflicts` (`non_comparable_conditions`) | Record why direct ranking (`outperforms`) is invalid; add an explicit `unconfirmed` comparison edge |
| Shared acronym or homonym with different meanings across papers (`PC` = porous carbon vs. principal component) | **`kept_separate`** | `non_merge_conflicts` (`homonym_or_abbreviation_clash`) | Quote expanded full forms verbatim from each paper |
| Same paper supplied in two file formats (JSON + XML / MD) | **No cross-paper merge** | Same-paper provenance only | Keep under single `source_id`/`work_id`; NEVER cite as cross-paper alignment |

**Over-Merge Audit Checklist**: Before finalizing `cross_paper_alignments`, verify for every merged pair: *(1) Do both sides cite verbatim evidence from distinct `work_id`s/DOIs? (2) Could distinct physical samples, model checkpoints, or cohorts be conflated? (3) Are differing quantitative conditions explicitly excluded via `scope_boundary` and `non_merge_conflicts`?*

---

## 4. JATS Paragraph & `secondary-publisher.xml` Formula Verification Guide

1. **JATS Locators Only (Zero Fake PDF Pages)**:
   - Input paragraphs are indexed by organizer **JATS `paragraph_id`s** (e.g., `p1-abs-1`, `sec2-p3`), NOT physical PDF page numbers.
   - Never populate `page`, `page_number`, or `pdf_page`, and never write `"page 1"` / `"第1页"` / `"p. 1"` as a locator. When documenting this constraint, use explicit negated wording (`"No PDF page numbers exist in this corpus; all locators are organizer JATS paragraph_id values"`).
2. **Cross-Checking Linearized Math via `secondary-publisher.xml`**:
   - JATS-to-JSON pipelines linearize XML markup (`<inline-formula>`, `<disp-formula>`, `<sub>`, `<sup>`, `<tex-math>`). Inspect `secondary-publisher.xml` whenever Paper 2 reports equations, chemical formulas, exponents, or error bounds:

| Linearized JSON String | Raw XML Markup Pattern (`secondary-publisher.xml`) | Verified Scientific Interpretation (Record in `conditions`/`notes`) |
| :--- | :--- | :--- |
| `CO2`, `KHCO3`, `H2O2` | `CO<sub>2</sub>`, `KHCO<sub>3</sub>`, `H<sub>2</sub>O<sub>2</sub>` | Chemical stoichiometry (`CO₂`, `KHCO₃`, `H₂O₂`), not numeric multipliers |
| `10-3`, `m2 g-1`, `R2 = 0.98` | `10<sup>-3</sup>`, `m<sup>2</sup> g<sup>-1</sup>`, `R<sup>2</sup>` | Scientific exponent (`10⁻³`), surface-area unit (`m²·g⁻¹`), coefficient of determination (`R²`) |
| `p < 10-4`, `IC50` | `<inline-formula>...<sup>-4</sup></inline-formula>`, `IC<sub>50</sub>` | Exact threshold (`p < 10⁻⁴`) and half-maximal metric (`IC₅₀`), while keeping exact verbatim text in `evidence[*].quote` |

---

## 5. High-Value Multi-Hop Query Patterns (`>= 3` Executed Queries)

Run a deterministic Python traversal script in `/app/work/` over your finalized `entities`, `relations`, `cross_paper_alignments`, and `non_merge_conflicts` so every `subgraph: {"node_ids": [...], "edge_ids": [...]}` and `supporting_evidence` list is 100% consistent:

1. **Cross-Paper Method & Metric Comparison (`query_type: "cross_paper_comparison"`)**:
   - Start from an aligned task/metric/method hub spanning `>= 2` distinct `work_id`s -> traverse 2 hops into each paper's materials, conditions, and findings -> report side-by-side paper-isolated values AND explicitly list blocking `non_merge_conflicts` in `uncertain_or_unconfirmed`.
2. **Contradiction, Condition-Dependency & Scope-Boundary Audit (`query_type: "conflict_audit"`)**:
   - Collect all `contradicts`, `depends_on`, `conflicting`, `uncertain`, and `unconfirmed` edges plus `non_merge_conflicts` and `unreported_and_uncertainties` -> distinguish genuine contradictions from condition-dependent shifts and unconfirmed cross-paper rankings.
3. **Multi-Hop Evidence Provenance Trace (`query_type: "entity_neighborhood"` or `"path_search"`)**:
   - Traverse multi-hop chains (`material/method -> uses/evaluates_on -> condition/metric -> finding/outperforms`), audit whether each hop is `direct_experimental` (`author_claim`) vs. `secondary_citation` (`cited_prior_work`), and log absent links or missing controls in `uncertain_or_unconfirmed`.

**Query Verifiability Checklist**: Every executed query MUST satisfy: (a) `executed: true` and concrete `question`; (b) non-empty matched `subgraph.node_ids` and/or `subgraph.edge_ids`, all existing in `kg`; (c) raw-verified `supporting_evidence` quotes (`>= 2` distinct `work_id`s for `cross_paper_comparison`); and (d) explicit `uncertain_or_unconfirmed` list documenting absent, secondary-citation, or non-comparable boundaries.

**Executed Query Field Contract**:
```json
{
  "query_id": "Q01",
  "question": "<concrete scientific question grounded in the corpus>",
  "query_type": "cross_paper_comparison | conflict_audit | entity_neighborhood | path_search",
  "executed": true,
  "subgraph": {"node_ids": ["E01", "E04"], "edge_ids": ["R01", "R05"]},
  "answer_summary": "<analytical answer preserving paper isolation and quantitative conditions>",
  "supporting_evidence": [{"source_id": "P1", "paragraph_id": "p1-abs-1", "locator_type": "jats_paragraph_id", "quote": "<verbatim>"}],
  "uncertain_or_unconfirmed": ["<explicit unconfirmed comparison, secondary citation, or missing measurement>"]
}
```

---

## 6. Unreported Variables, Unavailable Modalities & Conflict Retention Rules

Use these standardized categories inside `unreported_and_uncertainties` and `uncertainty`:

| Tag | Trigger Condition | Mandatory Retention & Safe Disclosure Rule |
| :--- | :--- | :--- |
| `unreported_in_text` | Missing durability window, omitted control, unstated sample size `n`, missing variance/p-value | Cite the exact `(source_id, paragraph_id)` where omission occurs; never estimate missing values |
| `unavailable_modality` | `has_image_pixels=false`, `has_supplementary_files=false`, or `has_raw_data=false` | Disclose with explicit negation (`"No image pixels, supplementary files, or raw clinical data are provided; no values are inferred from them"`) |
| `intra_source_conflict` | Abstract, Methods, Results, or Discussion within one paper disagree on `n`, metric, or condition | Preserve BOTH verbatim JATS paragraphs side-by-side without silently selecting one |
| `cross_paper_condition_mismatch` | Two papers report the same metric under non-comparable setups (electrolyte, voltage, split, cohort) | Link to the blocking `non_merge_conflicts` entry and mark direct ranking `unconfirmed` |
| `xml_formula_linearized` | Inline math or sub/superscripts linearized in JSON text | Record verified markup from `secondary-publisher.xml` in `notes` while keeping verbatim JSON text in `evidence[*].quote` |

- **Negation-Safe Boundary Phrasing**: When stating corpus boundaries in `uncertainty` or `answer_summary`, always use explicit negation (`"No PDF page numbers exist"`, `"Supplementary files and image pixels are unavailable; no numerical values are inferred"`) so human reviewers and `kg_gate.py` immediately distinguish honest disclaimers from fabricated claims.
- **Incremental Update Stability**: When adding a third paper or revising entities after `--mode verify`, preserve existing stable IDs (`E01`..., `R01`...), append new nodes/edges with fresh IDs, log deltas in `change_records`, and document any newly introduced alignment or conflict explicitly.
