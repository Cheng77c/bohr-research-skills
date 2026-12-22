# Minimal Usage Example

> **[SYNTHETIC EXAMPLE — ILLUSTRATIVE ONLY, NOT FORMAL CASE DATA]**
> All DOIs (`10.99999/example.*`), arXiv IDs, titles, and timestamps below are fabricated synthetic fixtures created solely to demonstrate the interface, CLI workflow, and output schema. They are NOT derived from any formal evaluation case.

---

## 1. Synthetic Input Layout (`/input`)

### `/input/case.json`
```json
{
  "case_id": "synthetic-demo-001",
  "topic": "Solid-state electrolyte interface tracking",
  "window": {
    "start_utc": "2025-03-01T00:00:00Z",
    "end_utc": "2025-03-08T00:00:00Z"
  },
  "output_contract": {
    "required_fields": [
      "case_id",
      "status",
      "summary",
      "tracking_diff",
      "watermark",
      "alert_plan",
      "sources",
      "uncertainty"
    ]
  }
}
```

### `/input/prev_state.json` (Baseline Import State)
```json
{
  "state_role": "previous",
  "watermark_utc": "2025-03-01T00:00:00Z",
  "records": [
    {
      "arxiv_id": "2409.00001v1",
      "title": "Synthetic Interphase Stability in Halide Solid Electrolytes",
      "authors": ["Lin, Wei", "Patel, Asha"],
      "stage": "preprint",
      "published_at": "2024-09-12",
      "indexed_at": "2024-09-13T08:00:00Z"
    },
    {
      "doi": "10.99999/example.old.002",
      "title": "Synthetic Conductivity Measurements of Sulfide Electrolytes",
      "authors": ["Chen, Bo"],
      "stage": "vor",
      "published_at": "2024-11-20",
      "indexed_at": "2024-11-22T10:00:00Z"
    }
  ]
}
```

### `/input/curr_crossref.json` (Incoming Crossref-Style Snapshot)
```json
{
  "status": "ok",
  "message-type": "work-list",
  "message": {
    "items": [
      {
        "DOI": "10.99999/example.new.003",
        "type": "journal-article",
        "title": ["Synthetic Operando Imaging of Solid Electrolyte Dendrites"],
        "author": [{"family": "Kovacs", "given": "Elena"}],
        "container-title": ["Synthetic Energy Materials"],
        "published-online": {"date-parts": [[2025, 3, 3]]},
        "deposited": {"date-time": "2025-03-04T09:15:00Z"}
      },
      {
        "DOI": "10.99999/example.vor.001",
        "type": "journal-article",
        "title": ["Synthetic Interphase Stability in Halide Solid Electrolytes"],
        "author": [{"family": "Lin", "given": "Wei"}, {"family": "Patel", "given": "Asha"}],
        "container-title": ["Synthetic Nature Energy"],
        "published-online": {"date-parts": [[2025, 3, 2]]},
        "deposited": {"date-time": "2025-03-03T12:00:00Z"},
        "relation": {"has-preprint": [{"id": "2409.00001", "id-type": "arxiv"}]}
      },
      {
        "DOI": "10.99999/example.backfill.004",
        "type": "journal-article",
        "title": ["Synthetic Archival Review of Garnet Electrolytes"],
        "author": [{"family": "Sato", "given": "Ken"}],
        "published-print": {"date-parts": [[2023, 6, 15]]},
        "deposited": {"date-time": "2025-03-05T14:00:00Z"}
      },
      {
        "DOI": "10.99999/example.retract.002",
        "type": "journal-article",
        "title": ["Retraction Note: Synthetic Conductivity Measurements of Sulfide Electrolytes"],
        "author": [{"family": "Chen", "given": "Bo"}],
        "published-online": {"date-parts": [[2025, 3, 6]]},
        "deposited": {"date-time": "2025-03-06T16:00:00Z"},
        "update-to": [{"DOI": "10.99999/example.old.002", "type": "retraction"}]
      }
    ]
  }
}
```

---

## 2. CLI Invocation Sequence

```bash
# 1. Run deterministic incremental diff and flush initial result.json skeleton
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --state-file /app/work/watermark_state.json

# 2. Verify idempotent replay against updated watermark state
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/work/replay_out \
  --state-file /app/work/watermark_state.json \
  --replay

# 3. After enriching narrative synthesis, re-seal result.json + companion files
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --seal-only

# 4. Run independent read-only audit (must exit 0)
python3 -B "$SKILL_DIR/scripts/verify_tracking.py" \
  --input-dir /input \
  --output-dir /app/output \
  --replay-result /app/work/replay_out/result.json
```

---

## 3. Illustrative Output (`result.json` Excerpt — Synthetic)

```json
{
  "case_id": "synthetic-demo-001",
  "status": "completed",
  "scope_boundary": "offline_local_snapshots_only: bounded to /input snapshots; no live remote coverage or global novelty claim.",
  "tracking_diff": {
    "counts": {
      "new_in_window": 1,
      "version_updated": 1,
      "retracted_or_corrected": 1,
      "delayed_backfill": 1,
      "duplicate_suppressed": 0
    },
    "new_in_window": [
      {"canonical_key": "doi:10.99999/example.new.003", "published_date": "2025-03-03", "indexed_date": "2025-03-04T09:15:00Z"}
    ],
    "version_updated": [
      {"canonical_key": "doi:10.99999/example.vor.001", "previous_key": "arxiv:2409.00001", "transition": "preprint_to_vor", "link_method": "explicit_relation"}
    ],
    "retracted_or_corrected": [
      {"canonical_key": "doi:10.99999/example.retract.002", "affected_target_keys": ["doi:10.99999/example.old.002"], "alert_priority": "P0_immediate"}
    ],
    "delayed_backfill": [
      {"canonical_key": "doi:10.99999/example.backfill.004", "published_date": "2023-06-15", "indexed_date": "2025-03-05T14:00:00Z", "indexing_lag_days": 629}
    ],
    "duplicate_suppressed": []
  },
  "watermark": {
    "prior_watermark_utc": "2025-03-01T00:00:00Z",
    "window_start_utc": "2025-03-01T00:00:00Z",
    "window_end_utc": "2025-03-08T00:00:00Z",
    "continuity_status": "contiguous",
    "boundary_rule": "[start, end)_utc"
  }
}
```

### Illustrative Verifier Output (`verify_tracking.py`)
```json
{
  "status": "PASS",
  "exit_code": 0,
  "checks": {
    "case_id": true,
    "output_contract": true,
    "provenance_grounding": true,
    "watermark_continuity": true,
    "replay_idempotency": true,
    "anti_fabrication_claims": true,
    "artifact_seal": true
  },
  "errors": [],
  "warnings": []
}
```
