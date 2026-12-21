---
name: paper-argument-audit
description: Audit a manuscript's argument and cross-section consistency, not wording. Extracts claims with strength/scope, separates cited opinions, hypotheticals, controls and author limitations, aligns claim-evidence, and files located findings across 7 facets with verbatim quotes, char offsets, 3-flag severity, and paste-ready fixes. Deterministic checker re-slices quotes; emitter seals artifacts with SHA-256 and attaches metadata/repro manifests. Use for 论文论证审查, 章节一致性, 结论超出数据, 相关性当因果, peer review.
---

# Paper argument and cross-section consistency audit

Deliver audits that are **真实** (every defect exists in the text), **可定位** (sentence + char offsets), **可执行** (paste-ready replacement or exact missing evidence), and **诚实** (unverified items labeled, never guessed). Out of scope: language polishing, reference formatting, plagiarism, raw-data re-analysis, journal selection, readability praise.

## Hard rules — read nothing under `scripts/`, `schemas/`, `references/`, `examples/`

This file is the complete contract. **Do not open `scripts/`, `schemas/`, `references/` or `examples/` during a run** unless an error names a file by path. Spend budget (64 model requests, 900 s, 16384 tokens/resp; typical run 6–12 requests) on reading the manuscript.

- Work under `/app/work`, deliverables under `/app/output`. `$SKILL_DIR` = directory of this file.
- Read `/input/case.json` and `task.md` (if present). Copy `case_id` verbatim; never invent `T01`/`demo`.
- Read `output_contract` (supports nested `required_fields`, flat map, plain list, or absent fallback).
- Read the actual manuscript file; never reconstruct content from filename, domain label, or prompt.
- Stage 1 writes an honest placeholder `result.json` immediately (early-flush). Save partial progress early.

## Workflow

### Step 0 — Prepare (one command)
```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --case /input/case.json --work /app/work --output /app/output
```
Probes PDF tools/writability, extracts manuscript to `manuscript.txt`, builds `segments.json` (`S3`, `S3-P2`, `S3-P2-s4`, char offsets, `manuscript_chars`), scans candidate signals, writes `brief.md`, `audit.skeleton.json`, and placeholder `result.json`.

If it prints **`PREPARE: NO USABLE MANUSCRIPT`**, stop auditing: emit `status: "unable-to-judge"`, empty `claims`/`findings`, all 7 facets in `coverage.facets_not_checked` with reasons, checked paths in `sources`, and reason in `not_checked`; then run Step 6.

### Step 1 — Read `brief.md`, then `manuscript.txt`
```bash
cat /app/work/brief.md
```
Check section map (with canonical parent scopes), `output_contract`, promises, carve-out sentences, and truncation flag. Then read `/app/work/manuscript.txt` end to end (signal scan cannot catch missing premises, unexcluded confounders, or undelivered promises). If **TRUNCATED**, `status` cannot be `complete` and unread spans must appear in `not_checked`.

### Step 2 — Build claim ledger (`claims`)
Classify each core claim before judging so cited opinions, hypotheticals, or controls are never blamed on authors:
- `kind`: `author_claim` (auditable) | `cited_opinion` | `stated_hypothetical` | `control_condition` | `limitation_statement`
- `strength`: `causal` | `comparative` | `associative` | `descriptive` | `speculative`
- `verdict`: `supported` | `overstated` | `unsupported` | `needs_confirmation`
- `evidence_refs[].relation`: `supports` / `insufficient` / `contradicts` (verbatim quote + locator required) | `absent` (`note` must state **where** you looked) | `external_not_verifiable` (`note` required; also list in `needs_confirmation`). Never assert what an unsupplied reference says.

### Step 3 — File findings across all 7 facets
Declare every facet in `coverage.facets_checked` or `coverage.facets_not_checked` (with reason):
1. `fact_check` — internal numbers, percentages, arithmetic contradictions
2. `citation_support` — cited source over-claimed, unanswered objection, uncited external fact
3. `method_design` — design/temporality/ascertainment flaws, unexcluded alternatives
4. `statistical_reporting` — missing denominators/model/uncertainty, direction/threshold mismatch, NS read as trend
5. `inference_chain` — premise-to-conclusion jump, correlation as causation, scope beyond sample
6. `academic_norms` — missing ethics/consent/data/funding/COI, undisclosed known limitations
7. `cross_section_consistency` — abstract vs body, promise vs delivery, methods vs results caliber, figure/table vs prose, conclusion vs results strength

Each finding needs:
- `facet`, `type` (`factual_error` | `insufficient_evidence` | `norm_issue` | `advisory`), `confidence` (`high` | `medium` | `low`)
- `locator` (`section_id`, `paragraph_id`, `sentence_id`, `char_start`, `char_end` from `segments.json`; never section-only)
- `quote`: **4–60 words**, verbatim from `manuscript.txt` (re-sliced by checker)
- `why`: judgement basis (what quote asserts vs what manuscript supplies; label any self-computed numbers)
- `cross_section` (when mismatching two places): `other_locator`, `other_quote`, `relation` (`promise_not_delivered` | `abstract_overstates_body` | `caliber_mismatch` | `figure_prose_mismatch` | `internal_contradiction`)
- `false_positive_guard`: **required** when quote contains a citation, hypothetical, or control marker

### Step 4 — Severity by rule (3 booleans in `severity_basis`)
| `affects_main_conclusion` | `affects_reproducibility` | `severity` |
|---|---|---|
| `true` | any | `critical` (`minor` forbidden) |
| `false` | `true` | `critical` or `major` |
| `false` | `false` | `major` or `minor` |

`severity_basis.note` must tie the flags to this specific finding; `fixable_by_rewording` orders the fix queue. If ≥4 findings share one severity, checker raises `W1`.

### Step 5 — Executable recommendations
`recommendation.action`: `downgrade_claim` | `add_evidence` | `rewrite_sentence` | `report_statistic` | `move_to_limitations` | `state_assumption` | `restrict_scope` | `add_citation` | `correct_value` | `report_missing_method`.
- Supply `replacement_text` (paste-ready) and/or `what_to_add` (specific statistic/citation/design detail).
- `rewrite_sentence` and `downgrade_claim` **require** `replacement_text`.
- Banned non-instructions: "建议补充论证", "建议加强逻辑", "strengthen the argument", "more evidence is needed", etc.

### Step 6 — Check, repair (≤3 rounds), emit & seal
Write `/app/work/audit.json`, then run:
```bash
python3 "$SKILL_DIR/scripts/check_audit.py" \
  --audit /app/work/audit.json --segments /app/work/segments.json
```
Exits 0; writes `/app/work/audit_check.json`. Fix every `FIX:` (`E*`) line and re-run (**stop after 3 rounds**; remaining items auto-disclose in `uncertainty`). `DISCLOSE:` (`W*`) never blocks delivery. Keep `manuscript.txt` beside `segments.json` (`check_audit.py` enforces `manuscript_chars` consistency).

Then emit (never hand-write `result.json`):
```bash
python3 "$SKILL_DIR/scripts/emit_result.py" \
  --case /input/case.json --audit /app/work/audit.json \
  --segments /app/work/segments.json --output /app/output
```
Exits 0 (even on missing/corrupt inputs, writing truthful `failed` fallback). Outputs under `/app/output`: `result.json` (contract fields + honesty fields + `run_state`/`gaps`/`handover`/`can_take_over_at` + `metadata_coverage` + `verification.verified_artifact_sha256` sealing sibling artifacts), `review_report.md`, `findings.csv`, `audit_scorecard.json`, `provenance.json`, `inventory.tsv`, and `repro_manifest.json`. (Standalone post-processor also exists: `scripts/attach_meta.py --input <in_dir> --output <out_dir>`.)

## `audit.json` schema (minimal)
```json
{
  "case_id": "<verbatim from case.json>",
  "status": "complete | partial | unable-to-judge",
  "coverage": {
    "sections_total": 18, "sections_audited": 18,
    "chars_read": 7538, "chars_total": 7538, "truncated": false,
    "facets_checked": ["fact_check", "..."],
    "facets_not_checked": [{"facet": "academic_norms", "reason": "..."}]
  },
  "claims": [{"id": "C1", "text": "...", "kind": "author_claim", "strength": "causal",
    "scope": "...", "locator": {"section_id": "S15", "paragraph_id": "S15-P2", "sentence_id": "S15-P2-s1", "char_start": 6126, "char_end": 6213},
    "quote": "verbatim span", "evidence_refs": [{"locator": {}, "quote": "...", "relation": "insufficient", "note": "..."}], "verdict": "unsupported"}],
  "findings": [{"id": "F1", "facet": "inference_chain", "type": "insufficient_evidence", "severity": "critical",
    "severity_basis": {"affects_main_conclusion": true, "fixable_by_rewording": true, "affects_reproducibility": false, "note": "..."},
    "claim_ids": ["C1"], "locator": {"section_id": "S16", "paragraph_id": "S16-P1", "sentence_id": "S16-P1-s1", "char_start": 7181, "char_end": 7315},
    "quote": "verbatim span 4-60 words", "why": "...",
    "cross_section": {"other_locator": {}, "other_quote": "...", "relation": "caliber_mismatch"},
    "recommendation": {"action": "downgrade_claim", "replacement_text": "...", "what_to_add": "..."},
    "false_positive_guard": "only when marker present", "confidence": "high"}],
  "needs_confirmation": [{"item": "...", "what_would_settle_it": "...", "locator": {}}],
  "not_checked": [{"item": "...", "reason": "..."}],
  "sources": [{"kind": "manuscript", "ref": "...", "note": "..."}],
  "change_log": [{"stage": "audit", "change": "..."}],
  "summary_note": "2-4 sentences: scope, main weakness, first fix, non-defect look-alikes"
}
```

## Checker codes (`E*` must-fix, `W*` must-disclose)
| Code | Meaning / action | Code | Disclosed in deliverable |
|---|---|---|---|
| `E1` | Missing/malformed top key, id, note, `case_id`, or `manuscript_chars` mismatch | `W1` | ≥4 findings share one severity |
| `E2` | Quote absent from `manuscript.txt` or wrong paragraph | `W2` | Number in `why` absent from manuscript (note own arithmetic) |
| `E3` | Bad locator id or char range mismatch | `W3` | Two findings share locator + facet |
| `E4` | Quote outside 4–60 words | `W4` | Overstated/unsupported claim unreferenced by findings |
| `E5` | `claim_ids` references unknown claim | `W5` | Finding with `confidence: low` |
| `E6` | Severity contradicts `severity_basis` or empty note | `W6` | Checked facet has 0 findings, or empty findings list |
| `E7` | Missing/invalid/banned recommendation | `W7` | Claim has no `evidence_refs` |
| `E8` | Citation/hypothetical/control marker lacks `false_positive_guard` | `W8` | Cross-section finding missing second quote/locator |
| `E9` | Facet omitted from coverage or not-checked lacks reason | `W9` | Quote verified by paragraph text without char offsets |
| `E10` | Truncated/unread text marked `complete` or omitted from `not_checked` | `W10` | Nothing indexed (`unable-to-judge` honest no-op) |
| `E11` | Skeleton placeholder (`<...>`, `TODO`, `TBD`) remains | `E_STALE` | `audit.json`/`segments.json`/`manuscript.txt` changed after check (emitter downgrades to `partial`) |
| `E12` | Value outside closed vocabulary | | |

## Exception handling & honesty
| Situation | Action |
|---|---|
| Scanned / no-text PDF | Stage 1 says `NO USABLE MANUSCRIPT` → `unable-to-judge`, list extractors that returned empty; never OCR-guess |
| Corrupt / encrypted PDF | Same; put extractor error in `sources` |
| No PDF tool on PATH | Use supplied text copy or harness `pdf-text-tool`, else `partial` naming missing tool |
| Longer than index cap | `truncated: true`, `status: partial`, unread span in `not_checked` |
| No reference list | Put citation-to-source fidelity in `not_checked`; audit internal logic only |
| Apparently missing section | Check section map first; if absent from excerpt, record in `not_checked` |
| Malformed/absent `case.json` | Stage 1 continues; `case_id` left `null` with note (never invented) |
| No manuscript found | `unable-to-judge`, every checked path in `sources` |

Honesty: never invent quotes/numbers/references; mark self-computed arithmetic; state **where** you looked for `absent` evidence; unread paper yields `not_assessed` (never "clean"); mention strengths only as one checkable clause in `summary_note`.

## Final handoff check
Run `check_audit.py` after the **last** edit to `audit.json`, `segments.json`, or `manuscript.txt`, then run `emit_result.py`. `emit_result.py` verifies SHA-256 of all three inputs (`E_STALE` if drifted), seals sibling deliverables in `verification.verified_artifact_sha256`, and writes `inventory.tsv` + `repro_manifest.json` + `run_state`/`handover`.
