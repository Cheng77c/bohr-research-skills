# Literature Tracking Handbook Skill (`literature-tracking-handbook`)

A source-bound scientific literature discovery and incremental tracking Skill combining a deep domain methodology handbook with two compact, pure-stdlib Python utilities for deterministic snapshot diffing and independent verification.

## Package Layout (7 Files)

| File | Role |
| :--- | :--- |
| `SKILL.md` | Agent-facing execution guide: epistemic boundaries, 6-stage workflow, dedup/window/alert quick reference, exception handling |
| `references/tracking-playbook.md` | Deep domain handbook: Crossref/EuropePMC/publisher schemas, UTC dual-axis watermarks, preprint-to-VOR lineage, retraction priority, alert suppression, retained reference graphs |
| `references/minimal-example.md` | Clearly labeled synthetic end-to-end example (input, CLI commands, illustrative output) |
| `scripts/snapshot_diff.py` | Heterogeneous snapshot parser (Crossref, EuropePMC, JSON/JSONL, BibTeX, CSV/TSV, local import states, reference graphs), deterministic 5-bucket diff engine, 4-shape `output_contract` skeleton writer, and SHA-256 artifact sealer |
| `scripts/verify_tracking.py` | Independent read-only auditor: verbatim `/input` provenance verification, watermark continuity, idempotent replay check, anti-live-remote / anti-global-novelty claim detector, 4-shape `output_contract` validator, and `E_SEAL_BROKEN` tamper detection |
| `README.md` | Package overview, requirements, CLI usage, and exit codes |
| `SUBMISSION.md` | Contest submission narrative (`好任务`, `好作品`, `好效果`) |

## Requirements

- Python 3.8+ standard library only (zero third-party packages, zero network access required).
- Invoke scripts with `python3 -B` to prevent `__pycache__` writes in read-only or clean skill directories.

## Quick Usage

```bash
# 1. Compute deterministic incremental diff and flush initial result.json skeleton
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --state-file /app/work/watermark_state.json

# 2. Verify idempotent replay on the same snapshot
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/work/replay_out \
  --state-file /app/work/watermark_state.json \
  --replay

# 3. Re-seal after completing narrative synthesis or companion files
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --seal-only

# 4. Run independent read-only verification
python3 -B "$SKILL_DIR/scripts/verify_tracking.py" \
  --input-dir /input \
  --output-dir /app/output \
  --replay-result /app/work/replay_out/result.json
```

## Supported `output_contract` Shapes

Both `snapshot_diff.py` and `verify_tracking.py` support all 4 `case.json` contract shapes:
1. **List**: `["field_a", "field_b"]` or `[{"name": "field_a", "type": "array", "required": true}]`.
2. **Schema Object**: `{"required": [...], "properties": {...}}` or `{"required_fields": [...], "optional_fields": [...]}`.
3. **Flat Field Map**: `{"summary": "string", "items": "array", "watermark": "object"}`.
4. **Artifact Envelope**: `{"result_json": {...}, "artifacts": [{"path": "report.md", "required": true}]}`.

## Verifier Exit Codes

| Exit Code | Meaning |
| :--- | :--- |
| `0` | PASS — all provenance, watermark, idempotency, claim-boundary, contract, and seal checks passed |
| `2` | FAIL — one or more audit violations detected (e.g., `E_FABRICATED_DOI`, `E_WATERMARK_CONTINUITY`, `E_REPLAY_NOT_IDEMPOTENT`, `E_FORBIDDEN_CLAIM`, `E_SEAL_BROKEN`) |
| `3` | UNUSABLE INPUT — missing/unreadable input directory, corrupt JSON, or missing `result.json` |

## Explicit Limitations

- Operates strictly on provided local snapshots, scientific documents, reference graphs, and organizer-local import states; does not perform live remote crawling or claim global novelty.
- Heuristic preprint-to-VOR links (`title_author_match`) are explicitly flagged for reviewer verification rather than silently treated as publisher-asserted relations.
