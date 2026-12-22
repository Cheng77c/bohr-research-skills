---
name: paper-citation-fact-audit
description: Pure-methodology expert workflow for scientific paper citation and fact auditing across full manuscripts, PDFs, reference lists, and tables, producing verbatim source-localized four-way citation support verdicts, source reliability and version checks, numeric and statistical consistency audits, argument-chain and academic-norm reviews, and programmatic self-verification without forced defects.
---

# Scientific Paper Citation & Fact Audit (Pure Methodology)

## 1. Purpose, Scope & Zero-Script Design
- **Role**: Audit full scientific manuscripts and companion research materials across all six official facets—citation support, source reliability/versioning, verbatim evidence localization, numeric/statistical consistency, argument-chain integrity, and academic norms—delivering second-person-reproducible itemized findings with exact locations, verbatim quotes, calibrated severities, and concrete revision actions.
- **Zero Custom Scripts by Design (`py_files == 0`)**: This Skill ships **zero `.py` or shell wrapper scripts**. Pre-packaged parsers routinely fail on multi-column academic PDFs, scanned text layers, JATS/TEI XML, LaTeX, BibTeX, supplementary spreadsheets, or differing `output_contract` schemas. Instead, drive container-native Python (`pypdf`, `pdfplumber`, `pymupdf`/`fitz`, `openpyxl`, `pandas`, stdlib `json`/`xml`/`csv`/`re`) directly inside `/app/work/` via concise, case-tailored passes.
- **Applicable Material Modalities**:
  - Full electronic manuscripts (`.md`, `.txt`, `.tex`, `.html`, `.xml`) paired with cited primary source texts or bibliographies.
  - Born-digital or scanned scientific PDFs (`.pdf`) alongside reference PDFs, abstract-only dossiers, or structured citation lists (`.bib`, `.ris`, `.json`).
  - Manuscripts paired with quantitative tables or datasets (`.csv`, `.tsv`, `.xlsx`) requiring Abstract/Body/Table/Figure numeric and statistical reconciliation.
- **Explicit Scope Boundaries**: Covers problem discovery, verbatim evidence localization, severity judgment, and actionable revision guidance **only**. Does **not** polish prose, write literature reviews, perform exploratory modeling, or substitute for author/peer judgment on scientific conclusions.

## 2. Non-Negotiable Epistemic Guardrails
1. **Inspect Actual Files First**: Read actual files under `/input/`. Never assume paper content, cited claims, numerical tables, or retraction status from filenames, folder labels, task titles, or parametric memory.
2. **No Forced or Planted Defect Verdicts**: Clean, accurately supported claims MUST stay clean (`verdict: "supported"`, `issue_type: "none"`, `severity: "none"`). Never fabricate or inflate findings to satisfy an imagined defect quota; log verified clean checks transparently alongside genuine defects.
3. **Distinguish "Citation Exists" from "Citation Supports Claim"**: Matching an in-text marker to a bibliography entry proves existence only. Always verify semantic and quantitative entailment (direction, magnitude, scope, population/system, causality, boundary conditions) against the cited source's verbatim text.
4. **Separate Four Issue Natures Strictly**: Classify every finding into exactly one nature—`none` (verified clean), `factual_error` (contradicted by cited source, raw table, arithmetic, or erratum/retraction), `insufficient_evidence` (claim exceeds evidence or source is absent/unverifiable), `normative_issue` (ethics/IRB, COI, authorship, data/code availability, reporting/citation norms), or `suggestion` (optional clarity improvement; never inflated to `critical`/`major`).
5. **Honest Uncertainty Over Guessing**: When a cited source is unprovided, paywalled, abstract-only without the cited detail, corrupted, or scanned-unreadable, mark `verdict: "unable_to_determine"` and record the exact gap in `unverified_items` / `limitations` instead of guessing from memory.
6. **Verbatim Grounding & Ambiguity Preservation**: Every non-empty `claim_quote` and `source_quote` must occur verbatim in its inspected file after whitespace normalization. When sources conflict or remain genuinely ambiguous, quote both passages verbatim rather than collapsing the ambiguity.

## 3. Execution Workflow (Steps 0–4 | Budget: 64 req / 900s / 16k tok)

### Step 0: Exhaustive `/input/` Discovery & 4-Shape Contract Parsing (Minutes 0–1.5)
1. Create `/app/work/` and `/app/output/`. Read `/input/case.json` and `/input/task.md` in full.
2. Run a single recursive inventory of `/input/` (relative paths, extensions, file counts, byte sizes) covering manuscripts, PDFs, reference packages, bibliography files (`.bib`, `.ris`, `.json`, `.xml`), supplements, and tables (`.csv`, `.tsv`, `.xlsx`). Never skip appendices, tables, figure captions, or footnotes, and never trust folder labels without reading actual contents.
3. Record exact `case_id` verbatim and honor any case-specific facets, finding schemas, verdict enums, or evidence/revision rules stated in `/input/task.md` or `/input/case.json`. Decode `output_contract` across **all 4 runtime shapes**:

| Contract Shape | Typical Pattern in `/input/case.json` | Mandatory Fulfillment Rule |
| :--- | :--- | :--- |
| **Shape A: Flat Field Map** | `{"field": "string \| array \| object"}` | Match every key name, nesting level, and JSON primitive/container type verbatim. |
| **Shape B: JSON Schema** | `{"type": "object", "required": [...], "properties": {...}}` | Satisfy every `required` key, nested property type, and allowed enum value. |
| **Shape C: Field List** | `["case_id", ...]` or `{"required_fields": [...]}` | Include every listed field plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`. |
| **Shape D: Multi-File Bundle** | `{"result_json": ..., "required_files": [...], "artifacts": [...]}` | Emit every requested deliverable under `/app/output/` (plus rendered PNG/PDF previews if editable Office/slide/diagram outputs are requested). |

4. **Budget-Aware Container-Native Ingestion into `/app/work/cache/`**: Batch extraction into 1–2 concise Python scripts in `/app/work/` (never spend turns probing one file at a time, and never write temp files into `/app/output/`):
   - **PDFs**: Extract text and tables from **every page** (`pypdf`, `pdfplumber`, or `fitz`) with `=== PAGE N ===` markers; compute chars/page to detect scanned/image-only PDFs and flag unreadable pages honestly under `uncertainty` and `unverified_items`.
   - **Full Text / XML / JSON / BibTeX**: Parse UTF-8 `.md`/`.txt`/`.tex`/`.html`, XML (`xml.etree.ElementTree`), JSON, and `.bib` preserving section headers, paragraph indices, and reference IDs.
   - **Tables / Workbooks**: Read all sheets of `.xlsx` with `openpyxl` (`data_only=True` and `data_only=False`) plus `.csv`/`.tsv` via `pandas`/`csv` so formulas and raw numbers are both auditable.
   - **Bibliography & Source Cross-Index**: Parse the manuscript's References section and any `.bib`/`.ris`/metadata files into a `ref_id -> metadata + local_file` table in `/app/work/ref_index.json`, immediately flagging dangling in-text citations, orphan bibliography entries, and missing source full texts before deep auditing begins.

### Step 1: Early-Flush Valid Skeleton (Within First 3 Minutes)
1. Before heavy claim-by-claim auditing, write a valid, honest `/app/output/result.json` skeleton containing:
   - Exact `case_id` copied verbatim from `/input/case.json`;
   - Every `output_contract` field initialized with contract-matching JSON types (`{}`, `[]`, `""`);
   - Honest `status: "partial"` (or contract-allowed partial enum), initial discovered `sources`, preliminary `unverified_items` / `uncertainty`, and `change_records` entry #1.
2. Re-flush `/app/output/result.json` incrementally after completing major facet groups so a timeout or tool error never leaves an empty or broken file.

### Step 2: Deep Systematic Audit Across All 6 Official Facets
Apply `references/citation-audit-rubric.md` systematically across **all key chapters** (Title, Abstract, Introduction, Methods [`方法设计`], Results [`统计报告`], Discussion, Limitations, Tables, Figure Captions, References, Declarations, and Supplements). Before marking any claim defective, verify: (a) does the source text actually contradict or fail to entail the claim, (b) is the issue a `factual_error`, `insufficient_evidence`, `normative_issue`, or non-blocking `suggestion`, and (c) would a second human reviewer reach the exact same verdict from the cited quotes alone?

| Core Distinction | Clean / Accurate | Defect / Gap | Blocked Verification |
| :--- | :--- | :--- | :--- |
| **Citation Alignment** | `supported` + `issue_type: "none"` + `severity: "none"` | `partially_supported` or `unsupported` (with verbatim delta) | `unable_to_determine` + `info` (never guess) |
| **Claim vs. Evidence** | Faithful paraphrase / within rounding tolerance | Overclaim, polarity flip, scope creep, arithmetic mismatch | Unprovided, paywalled, abstract-only, or unreadable PDF |

1. **Facet 1 — 引用支持判定四分类 (`citation_support`)**:
   - Build a claim-to-citation ledger mapping each attributive claim to its in-text marker and bibliography entry.
   - Inspect the actual cited source text (never just titles or labels) and assign one of four verdicts: `supported`, `partially_supported`, `unsupported`, or `unable_to_determine`.
   - Enforce `"citation exists"` != `"citation supports claim"`. Screen for overclaiming, scope creep (correlation -> causation; *in vitro*/animal/subgroup -> universal), magnitude/polarity distortion, and secondary citation-chain drift. Keep verified accurate citations strictly clean (`supported`).
2. **Facet 2 — 事实来源可靠性与版本/撤稿核查 (`source_reliability`)**:
   - Assess source tier (peer-reviewed primary vs. preprint, narrative review, commentary, grey literature), publication status, and bibliographic metadata alignment (authors, year, venue, DOI, orphan/dangling refs).
   - Diff preprint vs. Version-of-Record (VOR) discrepancies (`n`, endpoints, effect sizes, conclusions) whenever multiple versions or notes are provided, and scan all metadata/headers/watermarks for `Retracted`, `Withdrawn`, `Expression of Concern`, `Erratum`, or `Corrigendum`.
   - If live external registry lookup is unavailable offline, log `live_registry_check_unavailable` honestly in `uncertainty` / `unverified_items` instead of asserting external clean or retracted status.
3. **Facet 3 — 页/段/图表精确原文定位 (`evidence_localization`)**:
   - Anchor every claim and evidence passage with a second-person-reproducible canonical locator (`<rel_path> :: p.<N> / <Section> / Para <M> / Table <T> / Fig <F> / Ref [<K>]`).
   - Extract verbatim `claim_quote` and verbatim `source_quote` directly from `/app/work/cache/` (leave `source_quote` empty only when the cited source text is absent or unreadable).
4. **Facet 4 — 正文-图表-摘要数值与统计一致性 (`numeric_statistical_consistency`)**:
   - Programmatically reconcile all quantitative claims across Abstract, Methods, Results, Discussion, Tables, Figure Captions, and Supplements in `/app/work/`:
     - Sample sizes (`n`, enrolled/excluded/analyzed flow, subgroup sums vs. total `N`, `df` alignment);
     - Percentages (`100 * num / den`), row/column totals, and fold-change vs. percentage-point arithmetic—respecting standard rounding tolerance before flagging errors;
     - Statistical & methodological reporting (`统计报告` & `方法设计`): `p`-values vs. significance prose, CIs crossing null (`0`/`1`), SD vs. SE vs. IQR consistency, test-to-design alignment, and stated controls/comparators;
     - Units, scales, signs, and direction of effect between prose, tables, and figure legends.
5. **Facet 5 — 论证链完整性与过度推断识别 (`argument_chain`)**:
   - Trace the logical chain from research question and study design (`方法设计`) through observed results to Discussion/Abstract claims.
   - Flag conclusion leaps, circular reasoning, cherry-picking, hasty generalization, missing comparators/controls, and unacknowledged confounders or limitations, cleanly separating substantive defects (`factual_error` / `insufficient_evidence`) from non-blocking `suggestion` items.
6. **Facet 6 — 学术规范核查 (`academic_norms`)**:
   - Audit authorship/contributor consistency, duplicate/redundant publication or unattributed reuse cues, Data & Code Availability statements (missing, placeholder URLs, or contradictions with Methods), Ethics/IRB approval & informed consent, trial registration/reporting checklists, and Funding/COI disclosures.

### Step 3: Structured Itemized Findings, Summary Counts & Delivery Blocks
Populate `/app/output/result.json` (and any companion files required by `output_contract`; consult `references/minimal-example.md` for synthetic structure only):
1. **Itemized Finding Record**: Conform top-level keys to `output_contract` verbatim while ensuring every audited entry provides:
   - `finding_id`, `facet`, `verdict` (`supported` | `partially_supported` | `unsupported` | `unable_to_determine`), `issue_type` (`none` | `factual_error` | `insufficient_evidence` | `normative_issue` | `suggestion`), `severity` (`none` | `info` | `minor` | `major` | `critical`),
   - `claim_location`, `claim_quote`, `source_location`, `source_quote`,
   - `reasoning` (concise quote-grounded proof), `revision_action` (specific edit, or `"No change required."` for clean items), `uncertainty` (empty or explicit caveat).
2. **Computed Summary Counts & Honest Boundaries**: Compute `summary` counts programmatically from `findings` (total audited, clean/`supported`, and counts by `facet`, `verdict`, `issue_type`, `severity`). Populate `unverified_items` / `limitations`, `sources`, `uncertainty`, and chronological `change_records`.
3. **Three Official Task Delivery Blocks**:

| Delivery Block | Required Coverage in `/app/output/result.json` |
| :--- | :--- |
| **审查报告 (Audit Report)** | Itemized findings with exact locators, severity, and revision actions spanning all requested facets and chapters. |
| **依据与边界 (Evidence & Boundaries)** | Verbatim manuscript & source/table quotes, strict separation of `factual_error` / `insufficient_evidence` / `normative_issue` / `suggestion`, and pending items. |
| **结果状态 (Result Status)** | Explicit accounting of clean/passed checks, confirmed defects, `unable_to_determine` pending checks, and unchecked scope without fabricating missing info. |

### Step 4: Mandatory Inline Programmatic Self-Audit
Before finishing, run **one concise Python verification pass in `/app/work/`** verifying `/app/output/result.json` and `/app/output/`:
- [ ] Valid UTF-8 JSON; `case_id` equals `/input/case.json`'s `case_id` character-for-character; all `output_contract` keys, types, enums, and required files exist.
- [ ] **Verbatim Quote Verification**: Every non-empty `claim_quote` and `source_quote` occurs verbatim (after `" ".join(s.split())` normalization) in its extracted cache under `/app/work/cache/`.
- [ ] **Statistics & Summary Reconciliation**: Every reported summary count equals the exact itemized `findings` tallies, and every numeric discrepancy matches raw table/text recomputation.
- [ ] **No-Forced-Defect Hygiene**: Clean `supported` items retain `issue_type: "none"` and `severity: "none"`; `suggestion` items never exceed `minor`; missing/unreadable sources remain `unable_to_determine`.
- [ ] **Clean `/app/output/`**: Contains ONLY final contract deliverables (zero stray `.py`, `.tmp`, cache, or debug files).

```bash
python3 -B -c "
import json, pathlib
norm = lambda s: ' '.join(str(s).split())
case = json.loads(pathlib.Path('/input/case.json').read_text(encoding='utf-8'))
res  = json.loads(pathlib.Path('/app/output/result.json').read_text(encoding='utf-8'))
assert res.get('case_id') == case.get('case_id'), 'case_id mismatch'
for k in ('status', 'sources', 'uncertainty', 'change_records'):
    assert k in res and res[k] is not None, f'missing {k}'
oc = case.get('output_contract') or {}
req_keys = oc if isinstance(oc, list) else (oc.get('required') or oc.get('required_fields') or [])
for rk in req_keys:
    assert rk in res, f'missing output_contract key: {rk}'
corpus = norm('\n'.join(p.read_text(encoding='utf-8', errors='ignore') for p in pathlib.Path('/app/work/cache').rglob('*.txt')))
findings = res.get('findings', [])
for f in findings:
    for qk in ('claim_quote', 'source_quote'):
        q = norm(f.get(qk) or '')
        if q:
            assert q in corpus, f'Non-verbatim {qk} in {f.get(\"finding_id\")}: {q[:60]}'
    if f.get('verdict') == 'supported':
        assert f.get('issue_type') in {'none', 'suggestion', None}, f'Forced defect on supported: {f.get(\"finding_id\")}'
    if f.get('issue_type') == 'suggestion':
        assert f.get('severity') in {'info', 'minor'}, f'Inflated suggestion: {f.get(\"finding_id\")}'
if isinstance(res.get('summary'), dict) and 'total_audited' in res['summary']:
    assert res['summary']['total_audited'] == len(findings), 'summary.total_audited mismatch'
stray = [p.name for p in pathlib.Path('/app/output').iterdir() if p.suffix in {'.py', '.tmp', '.pyc'}]
assert not stray, f'Stray files in /app/output: {stray}'
print('SELF_AUDIT_PASS:', res['case_id'], res['status'], 'findings=', len(findings))
"
```

### Partial-Completion & Exception Recovery Policy
- **Missing, Paywalled, or Abstract-Only Sources**: Never fabricate source quotes or guess verdicts from memory; mark blocked claims `unable_to_determine`, log exact gaps in `unverified_items` and `limitations`, and audit all remaining verifiable scope completely.
- **Unreadable / Scanned PDFs or Parse Errors**: Detect near-empty/garbled PDF text layers early, log `unreadable_pdf` / `runtime_error` with exact affected pages in `uncertainty`, and set `status: "partial"` whenever core contract checks are blocked.
- **Budget Guard**: When approaching request or time limits, prioritize finalizing valid `/app/output/result.json` + Step 4 self-audit over secondary checks, documenting unchecked sections transparently in `limitations` and `change_records`.

### Quality Bar — Anti-Patterns Explicitly Rejected
- Returning a narrative essay instead of localized, itemized findings with verbatim quotes and revision actions.
- Equating `"citation exists"` in References with `"citation supports claim"`, or reading only titles/abstracts when full source text is provided.
- Forcing or planting defects on clean, accurately supported claims, or flagging benign rounding within display precision as arithmetic errors.
- Paraphrasing or truncating quotes inaccurately so they fail verbatim verification against source text.
- Inflating `suggestion` or missing-source `unable_to_determine` items to `critical`/`major` `factual_error`, or leaving temporary scripts/caches inside `/app/output/`.

## 4. Bundled References
- `references/citation-audit-rubric.md`: Four-way citation support matrix, issue-type and severity calibration, distortion/versioning/retraction patterns, numeric/statistical & academic-norm checklists, anti-false-positive rules, and container-native ingestion snippets.
- `references/minimal-example.md`: Clearly labeled 100% synthetic example demonstrating a clean `supported` claim, an overclaiming `unsupported` finding, a numeric contradiction, and an `unable_to_determine` missing-source row.
