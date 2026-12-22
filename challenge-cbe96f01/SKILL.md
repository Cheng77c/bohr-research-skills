---
name: citation-fact-audit-lightguard
description: "Evidence-bound scientific citation and fact verification with a lightweight pure-stdlib verify-only guard: init skeleton, full-text LLM audit across 6 review facets without forced defect verdicts, verbatim quote & contract checking, and SHA-256 artifact sealing."
---

# Citation & Fact Verification (Light Verify-Only Guard)

Perform rigorous, evidence-bound scientific quality, citation, and fact verification directly on the actual full input documents.
All semantic reading, claim-citation alignment, and review judgment are done by the Agent;
`scripts/verify_audit.py` is a pure-stdlib verify-only guard that never generates or forces defect verdicts.

## Step 1 — Initialize Skeleton & Inventory

Run `init` first before editing any file under `/app/output`:

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode init --input /input --output /app/output
```

- Read stdout for exact `case_id`, parsed `required_fields` (supporting all 4 `output_contract` shapes), and inventoried `input_files` with sizes and SHA-256 digests.
- A valid initial `/app/output/result.json` (`status: "partial"`) is flushed immediately so timeouts never yield empty output.
- Read `/input/task.md`, `/input/case.json`, and every actual source document under `/input`. For PDFs or rich artifacts, inspect the real content rather than inferring anything from filenames or domain labels.

## Step 2 — Deep Full-Text Semantic Audit (6 Review Facets)

Follow the concrete facets, typed findings, and revision requirements in `/input/task.md` and `/input/case.json`, evaluating every applicable dimension on the actual full scientific text:

1. **Citation Support (`引用支持判定`)**: Classify each audited claim strictly into `supported`, `partially_supported`, `unsupported`, or `unable_to_determine`. Explicitly distinguish **"citation exists"** from **"citation supports the claim"**; flag scope inflation, misattributed conclusions, or reversed direction.
2. **Source Reliability (`事实来源可靠性`)**: Check source tier, peer-reviewed vs. preprint status, version differences, errata, or retraction notes when verifiable from real inputs.
3. **Evidence Localization (`证据定位`)**: Anchor every finding with exact `source_file`, `location` (page/section/paragraph/table/figure/item), and a contiguous verbatim `quote` copied directly from the source (no `...` elisions or paraphrasing).
4. **Numerical & Statistical Consistency (`数值与统计一致性`)**: Cross-check numbers, sample sizes, units, denominators, percentages, confidence intervals, and significance claims across abstract, main text, tables, and figure captions.
5. **Argumentation Chain (`论证链完整性`)**: Identify logical leaps, circular reasoning, overgeneralization, or missing controls/comparisons.
6. **Academic Norms (`学术规范`)**: Check authorship, duplicate reporting, data/code availability, ethics approval, and conflict-of-interest statements.

### Anti-False-Positive & Output Contract Rules

- **No forced or planted defect verdicts**: Report only defects substantiated by actual source text. If a facet or paper is genuinely clean, do not invent findings (`findings: []` is valid).
- **Distinguish issue types cleanly**: Separate true `factual_error` from `insufficient_evidence`, `normative_issue`, and constructive `suggestion`; match `severity` to scientific impact.
- **Honest uncertainty**: When a claim cannot be confirmed (missing external full text, unreadable/scanned PDF, ambiguous citation, or unavailable record), mark it `unable_to_determine`, record concrete gaps in `uncertainty`, and never fabricate missing data.
- **Typed finding schema**: For every finding include:
  - `source_file` (relative path under `/input`) and `location` (re-checkable pointer)
  - `quote` (contiguous verbatim substring from `source_file`; for omissions, quote the relevant section heading or adjacent anchor line)
  - `verdict`: `supported | partially_supported | unsupported | unable_to_determine`
  - `category`: `factual_error | insufficient_evidence | normative_issue | suggestion`
  - `severity`: `critical | high | medium | low | info`
  - `rationale` (evidence-based reasoning) and `suggestion` (concrete revision guidance)
- Write complete `/app/output/result.json` preserving exact `case_id`, all `output_contract` required fields, honest `status`, `sources`, `uncertainty`, and `change_records`.
- Optionally write a companion `/app/output/report.md` summarizing findings for human reviewers; keep its conclusions and `case_id` aligned with `result.json`.

## Step 3 — Verify & Seal

Run independent verification once final outputs are written:

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode verify --input /input --output /app/output
```

- **Exit `0` (PASS)**: `case_id`, `output_contract` fields, verbatim quotes, enums, and SHA-256 artifact seal (`verified_artifact_sha256`) passed. **Stop immediately** — post-seal edits trigger `E_SEAL_BROKEN`.
- **Exit `2` (FAIL)**: Fix only the reported quote/contract/enum errors once (never fabricate quotes or force defects), re-run `--mode verify`, then stop.
- **Exit `3` (INPUT ERROR)**: Document the missing/corrupted `/input` blocker honestly in `/app/output/result.json` (`status: "partial"` or `"failed"`) and stop.

### Scope & Degradation

- Stay strictly within evidence-bound review: do not rewrite manuscripts, fabricate unavailable external citations, or re-run statistical modeling.
- Binary PDFs in `/input` are checked for file existence by the stdlib guard (`W_BINARY_SOURCE_SKIPPED`); verify PDF excerpts carefully during Step 2 and mark unreadable scans `unable_to_determine`.
- See `references/minimal-example.md` for a labeled synthetic walkthrough.
