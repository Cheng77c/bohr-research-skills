---
name: literature-tracking-handbook
description: >-
  Source-bound scientific literature discovery and incremental tracking workflow
  for Crossref, EuropePMC, publisher snapshots, retained reference graphs, and
  organizer-local import states. Enforces canonical deduplication, UTC watermark
  windowing, preprint-to-VOR lineage linking, retraction priority alerting,
  idempotent replay, and zero-fabrication auditing.
---

# Latest Literature Discovery & Incremental Tracking Handbook

## 1. Mission and Epistemic Scope

This Skill executes a **replayable, source-bound incremental literature tracking pipeline** over provided scientific documents, Crossref/EuropePMC/publisher API snapshots, retained reference graphs, and organizer-local incremental import states. It treats literature tracking as a stateful change-detection problem rather than a one-shot keyword search.

### Non-Negotiable Epistemic Boundaries
1. **Source-Bound Grounding Only**: Every paper identifier (DOI, arXiv ID, PMID), title, author, venue, date, version stage, editorial status, and reference edge MUST appear verbatim in `/input` artifacts. Never invent missing metadata, abstracts, full-text quotes, or citation counts.
2. **No Live Remote Coverage Claims**: Never claim to have queried live Crossref, EuropePMC, PubMed, arXiv, or publisher endpoints when executing on local snapshots. Explicitly declare `offline_local_snapshots_only`.
3. **No Global Novelty or Exhaustiveness Claims**: Never claim a paper is "the latest publication globally", "world's first", or that results represent exhaustive global literature coverage. Frame findings strictly as **incremental deltas relative to the provided baseline snapshot and local import window**.
4. **No Full-Text or Live-Status Extrapolation**: Do not infer unstated experimental conclusions from titles/abstracts alone, and do not claim live retraction verification beyond statuses present in `/input`.

| Forbidden Claim Pattern | Required Honest Scope Framing |
| :--- | :--- |
| "Queried live Crossref/EuropePMC APIs" / "已实时联网检索" | "Bounded to organizer-local snapshots under `/input`; no live remote API calls were executed." |
| "Latest publication globally" / "全网最新" / "全球首发" | "Newly observed in window `[W_start, W_end)` relative to baseline snapshot; does not assert global novelty." |
| "Live retraction check passed" / "已在线核验全文" | "Editorial statuses reflect only assertions recorded in the local snapshots as of `<watermark_utc>`." |

## 2. Trigger Conditions & Subscription Operations

Activate this Skill for any task involving:
- **Subscription Lifecycle**: Adding a new topic subscription (initial bootstrap watermark), pausing/resuming a subscription (preserving `prior_watermark_utc` without silent gap masking), and inspecting a single incremental window delta.
- **Windowed Incremental Diffing**: Comparing sequential snapshots or organizer-local incremental import batches across fixed half-open UTC intervals `[W_start, W_end)`.
- **Deduplication & Version Lineage**: Merging multi-source hits (Crossref + EuropePMC + publisher + BibTeX/CSV), linking preprints to Versions of Record (VOR), and elevating retractions/errata.
- **Delayed-Indexing & Replay Audits**: Separating newly published papers from late-indexed archival papers (`delayed_backfill`), checking continuity gaps/overlaps, and proving idempotent replay.
- **Query, Reference-Graph & Quality Iteration**: Refining queries across iterations, traversing a retained local reference graph, and logging auditable relevance/exclusion decisions.

## 3. Input Inspection & 4-Shape `output_contract` Protocol

Before running any transformation or drafting conclusions, inspect all files under `/input`:
1. Read `/input/case.json` and `/input/task.md` verbatim. Extract exact `case_id`, `output_contract`, topic/query specifications, and any explicit window or batch pointers.
2. Identify which of the **4 `output_contract` shapes** `/input/case.json` declares (handled automatically by both scripts):
   - **Shape 1 (List)**: `["field_a", "field_b"]` or `[{"name": "...", "type": "...", "required": true}]`.
   - **Shape 2 (Schema)**: `{"required": [...], "properties": {...}}` or `{"required_fields": [...], "optional_fields": [...]}`.
   - **Shape 3 (Field Map)**: `{"summary": "string", "items": "array", "watermark": "object"}`.
   - **Shape 4 (Artifact Envelope)**: `{"result_json": {...}, "artifacts": [{"path": "report.md", "required": true}]}`.
3. Inspect actual data files under `/input` (scientific PDFs/documents, Crossref `message.items`, EuropePMC `resultList.result`, publisher JSON/JSONL, BibTeX, CSV/TSV, local import state JSONs, retained reference graphs). Never infer file contents from filenames or external labels.
4. Separate **publication dates** (`published-online`, `published-print`, `firstPublicationDate`, `issued`) from **ingestion/watermark timestamps** (`deposited`, `indexed`, `firstIndexDate`, `imported_at`).

## 4. Six-Stage Execution Workflow

Execute stages in order; flush honest partial deliverables early under `/app/output` and refine incrementally within budget.

### Stage 1 — Inventory & Watermark Alignment
- Map `/input` files to roles: `previous/baseline` import state vs. `current/incoming` snapshot vs. `retained reference graph` vs. `primary scientific documents`.
- Confirm half-open UTC bounds `[window_start_utc, window_end_utc)`. If any timestamp lacks timezone info, flag `tz_assumed: true` and disclose in `uncertainty`.

### Stage 2 — Deterministic Incremental Diff & Skeleton Flush
Run `$SKILL_DIR/scripts/snapshot_diff.py` to parse heterogeneous snapshots, normalize keys, compute the 5 deterministic delta buckets, and flush an initial contract-compliant `/app/output/result.json`:

```bash
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --state-file /app/work/watermark_state.json
```

Useful overrides when batch roles or windows are implicit:
- `--prev <path>` / `--curr <path>` (repeatable) to bind baseline vs. incoming files explicitly.
- `--window-start <ISO_UTC>` / `--window-end <ISO_UTC>` to pin half-open UTC bounds `[start, end)`.
- `--case-json <path>` if case metadata resides outside `/input/case.json`.

### Stage 3 — Domain Triage, Reference Graph & Scientific Synthesis
Consult `$SKILL_DIR/references/tracking-playbook.md` for deep schema nuances, then enrich `/app/output/result.json` (and any required companion markdown/JSONL reports):
1. **Cross-Source Metadata Conflicts**: When Crossref, EuropePMC, and publisher snapshots disagree on dates, authors, or venues, preserve all source values, choose primary fields by authority (`Publisher VOR > Crossref VOR > EuropePMC > Preprint`), apply safety-first union for retractions/errata, and record conflicts in `uncertainty`.
2. **Preprint-to-VOR Lineage Audit**: Confirm `explicit_relation` upgrades (`is-preprint-of`, `has-preprint`, `update-to`, arXiv-DOI aliases) and review any `title_author_match` heuristic links (`requires_manual_check: true`) before finalizing upgrade claims.
3. **Retained Reference Graph & Query Iteration**:
   - Record exact query strings, boolean filters, and iteration diffs (`query_v1 -> query_v2`) evaluated strictly on `/input` snapshots.
   - Traverse only retained local edges (`citing -> cited`) for candidate discovery and bibliographic coupling; label unretrieved external DOIs as out-of-corpus without fabricating titles, abstracts, or citation counts.
   - Attach structured `relevance_basis` (matched query facet + document/snapshot pointer) for shortlisted papers and `exclusion_reason` for filtered candidates.
4. **Actual Scientific Document Grounding**: Read provided scientific PDFs/texts directly to verify domain relevance and methodological fit without inventing unstated metrics or full-text claims.

### Stage 4 — Alert Routing & Noise Suppression
Map every delta bucket to its deterministic delivery tier:

| Delta Bucket | Alert Priority | Delivery Rule | Suppression Policy |
| :--- | :--- | :--- | :--- |
| `retracted_or_corrected` | `P0_immediate` | Immediate alert linking notice DOI/PMID to affected primary paper | **Never suppress** (bypasses quiet/digest caps) |
| `new_in_window` | `P1_window_digest` | Actionable topic-grouped digest with verbatim relevance evidence | Suppress only if explicitly out-of-scope with logged reason |
| `version_updated` | `P1_window_digest` | Highlight lifecycle transition (`preprint -> vor`, `v1 -> v2`) & link method | Collapse minor metadata-only refreshes into one entry |
| `delayed_backfill` | `P2_backfill_digest` | Separate collapsible section showing original pub date & `indexing_lag_days` | Never present as newly published research |
| `duplicate_suppressed` | `P3_suppressed` | Silent replayable audit log (`kept_key`, `reason`, `suppressed_source`) | Always suppress user notification |

### Stage 5 — Idempotency Replay Proof & SHA-256 Output Sealing
1. Re-run `snapshot_diff.py --replay` against `/app/work/watermark_state.json` on the same incoming snapshot; confirm `0` items in `new_in_window`, `version_updated`, `delayed_backfill`, and `retracted_or_corrected`:

```bash
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/work/replay_out \
  --state-file /app/work/watermark_state.json \
  --replay
```

2. After finalizing `/app/output/result.json` and all companion deliverables, recompute and stamp the SHA-256 `artifact_seal`:

```bash
python3 -B "$SKILL_DIR/scripts/snapshot_diff.py" \
  --input-dir /input \
  --output-dir /app/output \
  --seal-only
```

### Stage 6 — Independent Read-Only Verification
Run `$SKILL_DIR/scripts/verify_tracking.py` and require exit code `0` before finalizing delivery:

```bash
python3 -B "$SKILL_DIR/scripts/verify_tracking.py" \
  --input-dir /input \
  --output-dir /app/output \
  --replay-result /app/work/replay_out/result.json
```

| Verifier Exit / Error Code | Meaning | Required Remediation |
| :--- | :--- | :--- |
| Exit `0` (`PASS`) | All provenance, continuity, replay, claim, contract, and seal checks passed | Ready for final delivery |
| `E_FABRICATED_DOI` / `E_FABRICATED_ID` / `E_FABRICATED_TITLE` / `E_FABRICATED_DATE` | Claimed paper metadata absent verbatim from raw `/input` | Remove or correct to exact verbatim `/input` values; never guess |
| `E_WATERMARK_CONTINUITY` | Invalid/regressed UTC bounds or undisclosed gap between `prior_watermark` and `W_start` | Fix UTC bounds or set `continuity_status: "gap_detected"` + disclose in `uncertainty` |
| `E_REPLAY_NOT_IDEMPOTENT` | Duplicate key in `new_in_window` or non-empty replay delta | Deduplicate entities and verify watermark state persistence |
| `E_FORBIDDEN_CLAIM` | Positive claim of live remote API coverage, global novelty, or live retraction check | Rewrite using honest `offline_local_snapshots_only` scope framing |
| `E_CONTRACT_*` / `E_CASE_ID_MISMATCH` | Missing `output_contract` field, wrong type, missing companion file, or wrong `case_id` | Match `/input/case.json` contract verbatim |
| `E_SEAL_BROKEN` | `result.json`, `/input`, or companion file modified after sealing | Re-run `snapshot_diff.py --seal-only` and re-verify |
| Exit `3` (`ERROR`) | Missing or corrupt `/input` directory or unreadable JSON | Document exact input defect honestly in `status` and `uncertainty` |

## 5. Core Domain Rules Quick Reference

### Source Schema & Axis Mapping
| Source Format | Primary Ingestion Timestamp (Watermark Axis) | Primary Publication Date (Recency Axis) | Version / Integrity Link Fields |
| :--- | :--- | :--- | :--- |
| Crossref (`message.items`) | `deposited` > `indexed` > `created` | `published-online` > `published-print` > `issued` | `type`, `relation` (`has-preprint`/`is-preprint-of`), `update-to` |
| EuropePMC (`resultList.result`) | `firstIndexDate` > `dateOfRevision` > `dateOfCreation` | `firstPublicationDate` > `electronicPublicationDate` > `pubYear` | `source="PPR"`, `versionNumber`, `pubTypeList`, `commentCorrectionList` |
| Local Import State / Publisher | `imported_at` > `indexed_at` > `captured_at` | `published_at` > `published_date` > `year` | `stage`, `status`, `preprint_doi`, `vor_doi`, `update_targets` |

### Lifecycle Transition Matrix
| Prior State | Incoming Record | Classification | Required Metadata |
| :--- | :--- | :--- | :--- |
| `absent` | In-window `t_ingest`, `t_pub_upper >= W_start` | `new_in_window` | `canonical_key`, verbatim `sources`, relevance basis |
| `absent` | In-window `t_ingest`, `t_pub_upper < W_start` | `delayed_backfill` | `published_date`, `indexed_date`, `indexing_lag_days` |
| `preprint` (`v1`) | `preprint` (`v2`) or `vor` via relation/title+author | `version_updated` | `previous_key`, `transition`, `link_method`, `requires_manual_check` |
| `active` / `absent` | Retraction, withdrawal, erratum, or `update-to` notice | `retracted_or_corrected` | `affected_target_keys`, `status_flags`, `alert_priority: P0_immediate` |
| `seen` (unchanged) | Identical entity or cross-source duplicate | `duplicate_suppressed` | `kept_key`, `reason`, `suppressed_source` |

### Canonical Deduplication Key Priority
1. `doi:<lowercase_norm_doi>` (strip `https://doi.org/`, `doi:`, trailing punctuation; alias `10.48550/arxiv.<id>` to `arxiv:<base_id>`).
2. `arxiv:<base_id>` (strip `vN` revision suffix for canonical key; preserve `arxiv_version` to detect `v1 -> v2` updates).
3. `pmid:<digits>` (digits only after stripping `PMID:`).
4. `meta:<norm_title>|<first_author_surname>|<year>` (NFKC lowercase, strip HTML/braces/punctuation; block heuristic merges on short/generic titles like `"Editorial"`, `"Correction"`, `"Erratum"`, `"Reply"`).

### Dual-Axis Watermark & Partial-Date Precision
- Use half-open UTC intervals `[W_start, W_end)` so consecutive windows `[T0, T1)` and `[T1, T2)` neither double-count nor drop boundary records.
- Advance watermarks along the **ingestion axis** (`t_ingest`), never `published_date`.
- Classify unseen in-window records as `delayed_backfill` only when the **upper bound** of `published_date` (respecting `year`/`month`/`day` precision) is strictly `< W_start`; never fabricate `-01-01` for year-only dates.

## 6. Exception & Degraded-Mode Handling

- **Empty Window**: Emit `status: "completed_empty_window"`, advance contiguous watermark cleanly, keep delta lists empty, and never invent filler entries.
- **Window Gap or Overlap**: If `W_start > prior_watermark`, set `continuity_status: "gap_detected"`, record `gap_seconds`, and explicitly disclose the uncovered span in `uncertainty`. For lookback overlaps (`W_start < prior_watermark`), rely on prior `seen_canonical_keys` to suppress unchanged records without duplicate alerts.
- **Rate-Limit / Timeout / Partial Import State**: When input state reports HTTP 429, timeout, or failed sources, set `status: "partial_degraded"`, keep watermark pinned to the last verified cursor/timestamp, and output an explicit retry plan.
- **Undated or Schema-Drifted Records**: Route unparseable/undated entries to `out_of_window_or_undated` and log exact field gaps in `uncertainty`.

## 7. Pre-Delivery Audit & Provenance Checklist

Before terminating, verify all of the following items are satisfied under `/app/output`:
1. **Exact `case_id` & `output_contract` Compliance**: `/app/output/result.json` contains the exact `case_id` from `/input/case.json`, every required contract field with matching JSON type, and all required companion artifacts (when Shape 4 envelope is declared).
2. **Verbatim Source Provenance**: Every reported DOI, arXiv ID, PMID, title, venue, date, editorial flag, and retained reference-graph edge appears verbatim in raw `/input` files with `(file, record_index, raw_id)` provenance recorded.
3. **Replayable Watermark Ledger**: `watermark` records `prior_watermark_utc`, `window_start_utc`, `window_end_utc`, `current_watermark_utc`, `continuity_status`, `boundary_rule: "[start, end)_utc"`, `seen_canonical_keys_count`, and deterministic `replay_signature`.
4. **Proven Idempotency**: Replaying the same incoming snapshot against the updated state file yields zero items in `new_in_window`, `version_updated`, `delayed_backfill`, and `retracted_or_corrected`.
5. **Honest Scope & Limitations**: `scope_boundary` explicitly states `offline_local_snapshots_only` with no live remote coverage or global novelty claims, and `uncertainty` documents any missing dates, naive timezones, heuristic `title_author_match` links, out-of-corpus citations, or degraded source logs.
6. **Sealed & Independently Verified**: `snapshot_diff.py --seal-only` ran after the final edit, and `verify_tracking.py` returned exit code `0` (`PASS`).

## 8. Bundled Skill Resources

- Deep methodology & schema handbook: `$SKILL_DIR/references/tracking-playbook.md`
- Synthetic end-to-end walkthrough (illustrative only): `$SKILL_DIR/references/minimal-example.md`
- Deterministic snapshot diff & sealer: `$SKILL_DIR/scripts/snapshot_diff.py`
- Independent read-only auditor: `$SKILL_DIR/scripts/verify_tracking.py`
