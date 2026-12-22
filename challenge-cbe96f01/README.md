# Citation & Fact Audit — Light Verify-Only Guard

Minimal-instruction Skill paired with a single pure-stdlib Python verify-only guard (`scripts/verify_audit.py`) for scientific citation and fact verification (`引用与事实核验`).

## Design Principle

- **100% LLM Semantic Review**: All full-text reading, claim-citation alignment, statistical cross-checking, and review judgment are performed directly by the Agent on actual `/input` files — never by heuristic regexes or pre-baked answers.
- **Zero Forced Defect Verdicts**: `scripts/verify_audit.py` never creates, mutates, or forces findings. Clean manuscripts with `findings: []` pass verification cleanly.
- **Deterministic Guardrails**: One compact script (Python 3.9+ stdlib, zero external dependencies) enforces early skeleton persistence, `output_contract` conformance, verbatim quote grounding, enum validity, and SHA-256 tamper-evident sealing.

## Package Layout (5 Files)

- `SKILL.md` — Concise 3-step Agent execution protocol covering all 6 review facets and anti-false-positive rules.
- `scripts/verify_audit.py` — Pure-stdlib `init` + `verify` guard (`<= 300` lines).
- `README.md` — Usage, interfaces, contract shapes, exit codes, and limitations.
- `SUBMISSION.md` — Contest delivery summary (`好任务` / `好作品` / `好效果`).
- `references/minimal-example.md` — Clearly labeled synthetic end-to-end example.

## Requirements

- Python `>= 3.9` (standard library only; no `pip install` needed).

## Usage

### 1. Initialize Output Skeleton (`--mode init`)

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode init --input /input --output /app/output
```

- Parses `/input/case.json` and extracts exact `case_id`.
- Supports all 4 `output_contract` shapes:
  1. Nested `required_fields` (list or dict, or nested inside a sub-object / JSON Schema `required`)
  2. Flat map (`{field_name: type_or_spec}`)
  3. Plain list (`["case_id", "findings", ...]`)
  4. Absent / empty (defaults to `["case_id", "status", "findings"]`)
- Inventories all real files in `/input` with byte sizes, SHA-256 hashes, and text-readability flags.
- Flushes an initial `/app/output/result.json` (`status: "partial"`) so timeouts never leave empty output.

### 2. Run Full-Text Audit

The Agent reads `/input/task.md`, `/input/case.json`, and all source materials in `/input`, conducts semantic review across the 6 facets (citation support, source reliability, evidence localization, numerical/statistical consistency, argumentation chain, academic norms), and writes `/app/output/result.json` (plus optional companion reports such as `/app/output/report.md`).

### 3. Verify & Seal (`--mode verify`)

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode verify --input /input --output /app/output
```

Verification checks:
1. **Contract & ID**: Exact `case_id` match and presence of all non-null `output_contract` required fields (plus valid UTF-8/JSON and `case_id` consistency for companion artifacts).
2. **Verbatim Quote Grounding**: Every finding's `quote` / `excerpt` appears verbatim (normalized whitespace and Unicode punctuation) in its cited real source file under `/input` (`.txt`, `.md`, `.json`, `.xml`, `.html`, etc.). Binary/unreadable files such as `.pdf` are checked for existence and flagged with a warning (`W_BINARY_SOURCE_SKIPPED`) rather than causing false failures.
3. **Enum Sanity**:
   - `verdict` / `claim_verdict` / `support_verdict`: `supported | partially_supported | unsupported | unable_to_determine`
   - `category` / `finding_type` / `issue_type`: `factual_error | insufficient_evidence | normative_issue | suggestion`
   - `severity`: `critical | high | major | medium | minor | low | info`
4. **SHA-256 Sealing**: On pass, writes `verified_artifact_sha256` into `result.json` and `.verify_seal.json`. Subsequent unsealed edits trigger `E_SEAL_BROKEN` (exit `2`). Use `--reseal` only after intentional legitimate revisions.

## Exit Codes

| Code | Meaning | Action |
|---|---|---|
| `0` | Pass (`init` succeeded or `verify` passed & sealed/intact) | Proceed / stop |
| `2` | Critical verification error (missing field, wrong `case_id`, ungrounded quote, invalid enum, `E_SEAL_BROKEN`) | Fix reported issues once and re-verify |
| `3` | Input error (missing `/input`, missing/invalid `case.json`, missing `case_id`) | Record blocker honestly and stop |

## Scope & Limitations

- Does not perform paper polishing, literature review writing, or statistical re-modeling.
- Pure-stdlib guard does not parse binary PDFs; PDF content must be inspected directly by the Agent's PDF/reading tools, and unreadable scans must be marked `unable_to_determine`.
- External citation verification beyond provided `/input` files depends on available runtime permissions; unavailable sources are recorded in `uncertainty`.
