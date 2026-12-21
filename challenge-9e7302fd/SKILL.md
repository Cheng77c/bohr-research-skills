---
name: method-stats-review
description: "Audit a manuscript's methods and statistics into a verifiable per-finding review sheet (result.json) with verbatim quotes, paragraph/page/table locators, defect class, anchored severity, fix, and separate axes for wrong vs not-reported vs cannot-determine. Covers 5 facets (design, variables, statistics, sample size, reporting) and 6 review types. Runs deterministic batch recomputation (t/z/chi2/F, CI, pct, GRIM/GRIMMER, SD-range, multiplicity, power), phrase quote backfill, delivery gate, and provenance manifest."
---

# Research-Method and Statistics Review

Produce an auditable, line-by-line **review sheet** (`/app/output/result.json`). Run the pipeline immediately. **Do NOT read `scripts/` or `schemas/`** — use CLI flags below and read `reference/*.md` only on demand.

Resolve `SKILL_DIR` to the directory containing this `SKILL.md`. Work in `/app/work`, deliver in `/app/output`. All scripts always exit `0` with structured JSON; check `verdict` / `status` instead of exit codes.

## Core Rules (Zero-Score Traps)

1. **Exact identifiers**: copy `case_id` verbatim from `/input/case.json`; deliverable file is strictly `/app/output/result.json` (never `results.json`). Satisfy every key in `output_contract` (nested, flat map, or list; write file if a field declares a path). Delete scratch dirs if placed inside `/app/output`.
2. **Never fabricate**: no invented quotes, pages, table labels, `n`, or `p`. If missing, record `author_did_not_report` or `cannot_determine` (with `pending_review`), never `author_did_wrong`.
3. **Separate the 3 assertions**:
   - `author_did_wrong` → `factual_error` (requires a `statcheck.py` record or 2 contradicting verbatim quotes).
   - `author_did_not_report` → `insufficient_evidence` or `normative_issue`.
   - `cannot_determine` → `insufficient_evidence`, severity `minor`/`advisory` only, must appear in `pending_review`.
4. **Severity & honesty**: do not grade everything `critical`. Every `critical` needs `conclusion_impact`. Record `passed_checks` with locators. Use `status: "partial"` whenever any facet is unchecked, any item is `pending_review`, or `not_checked` is non-empty.
5. **Out of scope** (copy into `not_checked`, do not silently skip): literature search, verifying cited originals externally, translation, polishing, accept/reject advice, image forensics, raw-data re-analysis.

## Workflow (Early-Flush After Step 2)

Budget: 64 requests / 900 s. Batch tool calls; **write a valid `status: "partial"` `result.json` right after Step 2** and update it after each step so timeouts never yield an empty delivery.

### Step 0 — Preflight
```bash
python3 "$SKILL_DIR/scripts/manuscript.py" preflight --workdir /app/work --outdir /app/output --save /app/work/preflight.json
```
Copy any `degraded` notes into `result.json` `uncertainty`. If `verdict: "blocked"`, fix permissions before spending budget.

### Step 1 — Inspect Input & Contract
Read `/input/case.json` and `/input/task.md` (if present). Inspect **all keys** (`study_materials`, `input_files`, `files`, `manuscript`, `paper`, `attachments`) — never guess content from filenames. Record exact `case_id` and `output_contract` fields. If no manuscript exists, write `result.json` with `status: "unable-to-judge"` and stop.

### Step 2 — Index & Early-Flush Skeleton
```bash
python3 "$SKILL_DIR/scripts/manuscript.py" build --input /input/<manuscript.pdf> --workdir /app/work
```
Outputs `/app/work/paper.txt` and `/app/work/index.json` (sha256, pages, `S#.P#` ids, tables/figures, `limits`). Copy every string in `limits` into `uncertainty` (gate `W7`). If `unreadable_pages` is non-empty, mark dependent items `insufficient_source`. **Immediately save `/app/output/result.json`** with `case_id`, `status: "partial"`, `manuscript`, `sources` (with sha256), empty `findings`/`passed_checks`/`pending_review`/`not_checked`, `uncertainty`, `reproduction`, and all 5 `facet_coverage` entries (`design`, `variables`, `statistics`, `sample_size`, `reporting`).

### Step 3 — Harvest Reported Statistics
Read the indexed manuscript once (open `reference/checklist.md` if needed for the 47-item checklist). Record every printed statistic in `/app/work/reported.md` **at exact printed precision** (`10.20`, not `10.2` — decimals control rounding envelopes), with `paragraph_id`, `page`, and whether dispersion is SD or SEM. Check `n` conservation (enrolled − excluded − lost = analysed), `df` vs `n`, and abstract/text/table consistency.

### Step 4 — Batch Recomputation (1 Call!)
Put all extracted numeric claims into `/app/work/claims.json` (a JSON list or `{"claims": [...]}`) and run once:
```bash
python3 "$SKILL_DIR/scripts/statcheck.py" batch --input /app/work/claims.json \
  --save /app/work/sc_batch.json --save-dir /app/work/sc --compact
```
Supported `check` values: `p-from-t`, `p-from-z`, `p-from-chi2`, `p-from-f`, `ttest-from-desc`, `ci-check` (`scale: "log"` for OR/RR/HR), `pct`, `grim`, `grimmer`, `sd-range`, `multiplicity`, `n-two-means`, `n-two-props`. Repeated `(check, verdict)` rules auto-fold into `suppressed_same_rule` (max 3 representative fragments per rule; full records saved in `--save`/`--save-dir`). Single-claim CLI (`statcheck.py p-from-t --t ... --df ... --reported-p ...`) remains available.

**Obey verdicts & limits**:
- `consistent` → `passed_checks` (never a finding).
- `inconsistent` / `impossible` → `factual_error` / `author_did_wrong` + attached `tool_record`.
- `cannot-evaluate` → `insufficient_evidence` / `cannot_determine` + `pending_review`.
- **GRIM/GRIMMER guard**: require `integer_evidence` (manuscript words proving integer values); never run on continuous lab measures. Check every record's `limits` (paired vs unpaired, Yates, SEM vs SD, adjusted model).

### Step 5 — Backfill Verbatim Quotes via Short Phrases
Draft findings using a short unique `locator.phrase` instead of re-typing sentences, then backfill exact verbatim quotes, `page`, `paragraph_id`, `section`, offsets, and `quote_sha256` (CJK short sentences supported):
```bash
python3 "$SKILL_DIR/scripts/quote_fill.py" fill --index /app/work/index.json \
  --draft /app/output/result.json --output /app/output/result.json --write
```
Unmatched phrases stay `quote_verified: false` and downgrade confidence — repair the phrase or delete the finding. (Single lookup: `quote_fill.py locate --index ... --phrase "..."` or `manuscript.py locate`.)

### Step 6 — Complete Coverage & Review Types
Ensure all 5 facets appear in `facet_coverage` (`defects_found` | `no_defect_verified` | `insufficient_source` | `not_applicable` | `not_checked` + reason) and all 6 `review_type` values appear somewhere: `fact_check`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`. For `citation_support`, only internal checkability is possible here — record `cannot_determine` and name the paper needed. Consult `reference/severity-and-types.md` for severity anchors and `reference/statcheck-methods.md` for formula tolerances only when needed.

### Step 7 — Delivery Gate & Repair Loop
```bash
python3 "$SKILL_DIR/scripts/verify_review.py" \
  --result /app/output/result.json --index /app/work/index.json \
  --case /input/case.json --save /app/work/verify_review.json
```
Checks: schema/enums, exact `case_id`, 4-shape `output_contract`, verbatim quotes & page/table existence, assertion/severity coherence, **E8 p-value band recomputation for `t`/`z`/`chi2`/`F`**, number provenance (`E9`), coverage (`E11`), honest `status` (`E12`), and `E_SEAL_BROKEN` SHA-256 drift. Fix every `must_fix` (target `must_fix_count: 0`, `quote_verification_rate: 1.0`), copy every `must_disclose` into `uncertainty`, and re-run.

### Step 8 — Metadata, Manifest & Artifact Seal
```bash
python3 "$SKILL_DIR/scripts/attach_meta.py" --input /input --output /app/output \
  --engine-cmd "verify_review.py --result /app/output/result.json --index /app/work/index.json --case /input/case.json"
```
Writes `inventory.tsv` and `repro_manifest.json`, merges `metadata_coverage`, `run_state` (中文), `gaps`/`handover`, and seals external delivered artifacts in `verification.verified_artifact_sha256`. Re-run Step 7 once after any final artifact edit so the seal stays intact.

## Exception Handling

| Situation | Action |
|---|---|
| Missing/unreadable pages | Record pages in `uncertainty`; dependent checks → `insufficient_source`; `status: "partial"`. |
| Scanned/encrypted PDF | Never guess content. Scanned (no OCR) → `unable-to-judge`; encrypted → `failed` with cause. |
| Missing/corrupt input JSON | Scripts return structured JSON (exit 0). Disclose in `uncertainty` / `status`. |
| Script error / budget near limit | Keep last saved `result.json`, mark unreached facets `not_checked` with reason, set `status: "partial"`, stop cleanly. |
