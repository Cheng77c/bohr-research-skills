# Citation & Fact Audit Diagnostic Rubric

Compact domain decision matrix for four-way citation support classification, source reliability and version/retraction auditing, numeric/statistical reconciliation, argument-chain and academic-norm review, severity calibration, anti-false-positive enforcement, and container-native ingestion.

---

## 1. Four-Way Citation Support Decision Matrix (`citation_support`)

Always separate **"citation exists"** (matching bibliography entry or DOI) from **"citation supports claim"** (semantic and quantitative entailment).

| Verdict | Operational Definition | Typical Triggers | Required Evidence |
| :--- | :--- | :--- | :--- |
| **`supported`** | Cited source directly entails the manuscript's claim in direction, scope, population/system, magnitude, and epistemic strength (within faithful paraphrasing and display rounding). | Accurate attribution of primary result, definition, protocol, or numerical range. | Verbatim `claim_quote` + verbatim `source_quote` + exact locators; `issue_type: "none"`, `severity: "none"`. |
| **`partially_supported`** | Cited source backs the core topic or direction, but the manuscript omits material caveats, widens/narrows scope, shifts magnitude notably, or mixes supported and unsupported clauses. | Exploratory or subgroup finding stated without caveat; secondary review cited where only part aligns; imprecise quantitative summary. | Verbatim quotes isolating both matching segment and unsupported delta; concrete narrowing/hedging `revision_action`. |
| **`unsupported`** | Cited source contradicts the claim, flips polarity, tests an unrelated endpoint/population, lacks the claimed finding/statistic entirely, or is a misattribution / fabricated citation. | Polarity flip (citing refutation as support); causal claim from correlational source; wrong metric/species/cohort; claim absent after full-text check. | Verbatim `claim_quote` + contradicting or scope-bounding `source_quote` (or exhaustive full-text absence note); `factual_error` or `insufficient_evidence`. |
| **`unable_to_determine`** | Provided materials lack the needed passage to verify entailment (unprovided full text, paywalled source, abstract-only stub lacking cited detail, scanned/unreadable PDF, or ambiguous target). | Reference exists only in bibliography without source file; abstract omits cited subgroup value; image-only PDF without usable text layer. | Exact missing/unreadable locator logged in `uncertainty` and `unverified_items`; **never guess from parametric memory**. |

---

## 2. Four-Way Issue Nature Separation

Assign every audited item an explicit `issue_type` so stylistic preferences or missing external files are never misclassified as confirmed factual falsehoods:

| `issue_type` | Definition | Severity Ceiling | Typical Revision Action |
| :--- | :--- | :--- | :--- |
| **`none`** | Audited claim verified accurate and properly grounded (clean check). | `none` | `"No change required."` |
| **`factual_error`** | Demonstrably contradicted by cited source text, raw table/figure, exact arithmetic recomputation, or retraction/erratum notice. | `critical` | Correct erroneous value/claim, replace misattributed reference, or remove contradicted assertion. |
| **`insufficient_evidence`** | Claim overreaches evidence (scope creep, causal leap, missing control), OR verification is blocked by missing/unreadable source (`unable_to_determine`). | `major` (`info` when solely unprovided external source) | Hedge claim to match evidence scope, supply primary citation/control, or provide missing source for verification. |
| **`normative_issue`** | Omission or conflict in scholarly/reporting norms: IRB/ethics, COI, funding, data/code availability contradiction, authorship inconsistency, duplicate text, incomplete statistical/methodological reporting. | `major` (`critical` only for severe ethics/fabrication/plagiarism red flags) | Add mandatory declaration, reconcile statement with Methods, or replace broken/placeholder repository URL. |
| **`suggestion`** | Non-defect enhancement (clearer phrasing, adding primary citation alongside review, clarifying table footnote). | `minor` (never `major`/`critical`) | Optional refinement clearly marked non-blocking. |

---

## 3. Citation Distortion, Source Reliability & Version/Retraction Patterns

### 3.1 Citation & Claim Distortion Patterns
- **Overclaiming / Scope Creep**: Converting correlation/association into causation; extrapolating *in vitro*, animal, simulation, or single-subgroup findings to general human/universal claims; portraying non-significant trends (`p = 0.08`) as confirmed effects.
- **Citation-Chain Distortion ("Telephone Game")**: Citing a review or secondary article as if it generated primary empirical measurements; propagating misquoted numbers through intermediate citations; citing an umbrella paper for a parameter present only in an uncited sub-study.
- **Polarity Flip & Selective Omission**: Citing a study with null, mixed, or opposite outcomes as unequivocal support; quoting a favorable sub-analysis while hiding the paper's primary negative result or key boundary condition.
- **Reference-to-Claim Misalignment**: Off-by-one reference indices, swapped author-year labels, or citing a software/methods paper as proof of an empirical domain outcome.

### 3.2 Source Reliability, Preprint-vs-VOR & Retraction Matrix

| Source Status / Signal | Audit Check Required | Verdict & Severity Guidance |
| :--- | :--- | :--- |
| **Peer-Reviewed Primary VOR** | Verify semantic/numeric match and bibliographic metadata (author, year, venue, DOI). | Highest authority; clean match -> `supported` / `none`. |
| **Preprint vs. Published VOR** | Diff `n`, primary endpoints, effect sizes, author list, and conclusions if both versions or version notes exist in `/input/`. | Silent reliance on superseded/revised preprint claim -> `unsupported` or `partially_supported` (`major`/`critical`). Unrefereed preprint backing pivotal claim undisclosed -> `normative_issue` / `insufficient_evidence`. |
| **Retracted / Withdrawn / EoC / Erratum** | Scan provided metadata, PDF headers/watermarks, and XML status tags for `Retracted`, `Withdrawn`, `Expression of Concern`, `Corrigendum`, `Erratum`. | Unchallenged reliance on retracted foundational source -> `unsupported` + `factual_error` (`critical`); affected figure revised by erratum -> verify against corrected value. |
| **Bibliographic Metadata Conflict** | Cross-check in-text `(Author, Year)` / `[#]` against References for year/name/DOI mismatches, duplicate entries, orphan refs, or dangling citations. | Local citation mismatch -> `normative_issue` or `factual_error` (`minor` unless wrong paper cited). |
| **Offline / Unprovided External Check** | When container lacks live Crossref/PubMed/Retraction Watch access or omits cited PDFs. | Log `live_registry_check_unavailable` or `missing_source_text` in `uncertainty`; use `unable_to_determine` (`info`) without guessing. |

---

## 4. Numeric, Statistical & Methodological Cross-Check Checklist

Recompute programmatically in `/app/work/` across **Abstract, Methods, Results, Discussion, Tables, Figure Captions, and Supplements**:
1. **Sample Sizes (`n` / `N`)**: Check `enrolled - excluded = analyzed`; verify subgroup counts sum exactly to reported `N`; confirm `n` parity across Abstract, Table 1, flowchart/prose, and reported degrees of freedom (`df`).
2. **Percentages & Arithmetic**: Recompute `100 * k / n` for every reported proportion; check row/column totals against `100%`; verify differences, ratios, and fold changes (`% relative change` vs. `percentage points`). Apply exact rounding tolerance `|reported - exact| <= 0.5 * 10^(-d)` (where `d` = displayed decimal places) before flagging an error.
3. **Statistical & Methodological Reporting (`统计报告` & `方法设计`)**:
   - Verify `p`-values vs. significance prose (e.g., `p = 0.05` or `p = 0.06` described as "significant" under `alpha = 0.05`);
   - Verify 95% CI vs. `p`-value coherence (CI including `0` for difference or `1.0` for OR/HR/RR contradicts `p < 0.05` unless asymmetric transform is explained);
   - Verify dispersion notation (`mean +/- SD` vs. `mean +/- SE` vs. `median [IQR]`), test choice matching data/design in Methods, multiple-comparison adjustment, and explicit controls/comparators.
4. **Units, Scales & Effect Direction**: Check unit parity (`mg` vs. `ug`, `ms` vs. `s`, `log10` vs. linear), axis/legend labels vs. text, and sign/direction match between Tables, Figures, and narrative.

---

## 5. Argument-Chain & Academic-Norms Audit Checklist

- **Argument Chain (`argument_chain`)**: Flag (a) conclusion leaps unsupported by Methods/Results, (b) circular reasoning, (c) cherry-picking favorable metrics/timepoints while ignoring primary null results in Tables, (d) comparative claims lacking baseline/control comparators, and (e) omission of material confounders or study limitations that directly bound the headline claim.
- **Academic Norms (`academic_norms`)**: Audit (a) authorship/CRediT/correspondence consistency, (b) duplicate/redundant publication or unattributed block-reuse cues within provided files, (c) Data & Code Availability statements (missing, placeholder URLs, or contradicting Methods), (d) Ethics/IRB protocol approval and informed consent/animal welfare declarations, and (e) Funding and Conflict-of-Interest (COI) disclosures.

---

## 6. Severity Calibration Matrix

| Severity | Criteria | Concrete Examples |
| :--- | :--- | :--- |
| **`critical`** | Invalidates a central claim/conclusion, relies uncritically on a retracted or fabricated foundational source, reverses polarity of a core finding, or shows severe numeric contradiction / ethics breach. | Citing refutation as core proof; relying on retracted foundational trial; Abstract states `+42%` while Table 2 shows `-4.2%`; missing IRB approval in human interventional study. |
| **`major`** | Materially weakens evidence, overclaims beyond cited scope, introduces notable numeric/statistical mismatch, or omits mandatory scholarly disclosures. | Causal claim from correlational source; 95% CI crosses `1.0` while text states `p < 0.01`; subgroup counts mismatch `N` by >1; contradictory Data Availability statement. |
| **`minor`** | Localized imprecision or bibliographic/formatting defect that does not alter scientific conclusions. | Reference year off by 1; orphan reference; minor caveat omission in secondary background sentence; optional `suggestion`. |
| **`info`** | Honest transparency note, non-blocking observation, or `unable_to_determine` item blocked solely by missing/paywalled source without local evidence of defect. | Cited source PDF omitted from `/input/`; live external retraction DB unavailable offline; optional wording clarification. |
| **`none`** | Audited claim verified clean (`verdict: "supported"`, `issue_type: "none"`). | Verbatim semantic and numerical alignment confirmed against primary source. |

---

## 7. Anti-False-Positive Rules (`No Forced or Planted Defect Verdicts`)

1. **Respect Rounding Tolerance**: Never flag `33.3%` for `1/3` or table percentages summing to `99.9%`/`100.1%` due to standard rounding (`+/- 0.5 * 10^(-d)`).
2. **Allow Faithful Paraphrasing**: Accurate prose paraphrasing that preserves truth value, direction, magnitude, and epistemic scope is `supported`, NOT `partially_supported`.
3. **Allow Explicitly Framed Secondary Citations**: If the text clearly states `"as reviewed in [X]"`, do NOT flag it as misrepresenting a review as primary data.
4. **Never Penalize Missing External Files as Author Fault**: Omitted or paywalled full text in `/input/` yields `unable_to_determine` + `info` (pending verification), never `unsupported` / `factual_error`.
5. **Preserve Clean Sections Honestly**: When a claim or section has zero genuine defects, record clean `supported` verification transparently rather than inventing nitpicks.

---

## 8. Canonical Locator Syntax & Container-Native Modality Snippets

- **Canonical Locator**: `<rel_path> :: p.<page> / <Section> / Para <k>` (or `Table <T> Row <r> Col <c>`, `Fig <F> Caption`, `Ref [<id>]`, `Sheet <S>!<Cell>`).
- **Container-Native Python Ingestion Snippets** (run in `/app/work/`, persist normalized caches to `/app/work/cache/`):
```python
# 1) PDF text + scanned-PDF low-yield guard (pypdf / pdfplumber / fitz)
import fitz, pathlib  # fallback: pdfplumber or pypdf.PdfReader
doc = fitz.open(pdf_path)
pages = [f"=== PAGE {i+1} ===\n" + p.get_text("text") for i, p in enumerate(doc)]
avg_chars = sum(len(p.get_text("text").strip()) for p in doc) / max(len(doc), 1)
if avg_chars < 40: print("WARN_SCANNED_OR_EMPTY_PDF:", pdf_path, avg_chars)
```
```python
# 2) Full text / XML / JSON / Tables -> /app/work/cache/
import openpyxl, xml.etree.ElementTree as ET, pandas as pd
wb_val = openpyxl.load_workbook(xlsx_path, data_only=True)   # cached numeric values
wb_fml = openpyxl.load_workbook(xlsx_path, data_only=False)  # underlying formulas
# XML (JATS/TEI): root = ET.parse(xml_path).getroot(); inspect <sec>, <ref>, <table-wrap>
# CSV/TSV: df = pd.read_csv(csv_path) -> recompute sums, %, and cross-check prose numbers
```
```python
# 3) Paragraph locator indexer, reference cross-check & rounding-tolerance guard
import re
paras = [f"[P{i+1}] {p.strip()}" for i, p in enumerate(re.split(r"\n\s*\n", text)) if p.strip()]
cited_ids = {int(x) for m in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", body) for x in m.split(",")}
ref_ids = {int(x) for x in re.findall(r"(?m)^\s*\[?(\d+)\]?[.)]\s+", refs_block)}
dangling, orphan = sorted(cited_ids - ref_ids), sorted(ref_ids - cited_ids)
pct_mismatch = lambda reported, k, n, d=1: abs(reported - 100.0 * k / n) > 0.5 * (10 ** -d)
```
