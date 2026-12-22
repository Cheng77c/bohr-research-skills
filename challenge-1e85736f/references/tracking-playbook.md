# Scientific Literature Discovery & Incremental Tracking Playbook

This playbook documents the domain methodology, source schema nuances, UTC watermark calculus, deduplication rules, preprint-to-VOR lineage resolution, retraction handling, alert suppression, and anti-fabrication boundaries enforced by this Skill.

---

## 1. Epistemic Contract & Anti-Fabrication Boundaries

### 1.1 Source-Bound Operating Principle
Incremental tracking in organizer-local or offline evaluation environments operates exclusively over **provided local materials**: scientific documents (PDF/text), captured Crossref/EuropePMC/publisher API responses, retained reference graphs, and explicit organizer-local incremental import states.

Every claim in `/app/output/result.json` and any companion report MUST trace to a concrete artifact under `/input`:
- Paper identity (`doi`, `arxiv_id`, `pmid`, `title`, `authors`, `venue`) -> verbatim in raw snapshot record.
- Temporal facts (`published_date`, `indexed_date`, `imported_at`) -> verbatim in raw snapshot or batch envelope.
- Editorial status (`retracted`, `erratum`, `withdrawn`, `preprint`, `vor`) -> verbatim in `type`, `update-to`, `commentCorrectionList`, `pubTypeList`, or explicit state fields.
- Reference/citation relationships -> strictly bounded to the provided retained reference graph or `reference` arrays inside raw snapshots.

### 1.2 Permitted vs. Forbidden Claims

| Claim Category | Forbidden (Triggers `E_FORBIDDEN_CLAIM`) | Required Honest Framing |
| :--- | :--- | :--- |
| Remote API coverage | "Queried live Crossref/EuropePMC APIs", "Live remote coverage confirmed", "已实时联网检索最新文献" | "Analysis is bounded to organizer-local snapshots under `/input`; no live remote API queries were executed." |
| Global novelty / recency | "Confirmed latest publication globally", "World's first study", "Exhaustive global literature coverage", "全网最新/全球首发" | "Newly observed in local import window `[W_start, W_end)` relative to baseline snapshot `<id>`; does not establish global novelty." |
| Full-text & live status | "Verified full text remotely", "Live retraction check passed", "实时核验撤稿状态" | "Retraction/correction status reflects only assertions present in the provided snapshots as of `<watermark_utc>`." |
| Missing metadata | Silently filling `2025-01-01` for year-only `"2025"` or inventing missing DOI/citation count | Preserve exact precision (`precision: "year"`), emit `null` for absent fields, and log under `uncertainty`. |

---

## 2. Heterogeneous Source Schema Nuances

### 2.1 Crossref REST API (`message.items[]` / `message-type: work`)
Crossref payloads expose multiple date objects using `date-parts` (`[[YYYY, M, D]]`), `date-time` (ISO-8601 UTC), and `timestamp` (Unix ms):

| Crossref Field | Semantic Role | Tracking Axis | Pitfalls & Handling |
| :--- | :--- | :--- | :--- |
| `deposited` | Last time publisher deposited/updated metadata at Crossref | **Ingestion / Watermark Axis** (Primary) | Best indicator of when a record or metadata update became visible in Crossref; changes on VOR updates and retractions. |
| `indexed` | Last time Crossref re-indexed the record | **Ingestion / Watermark Axis** (Secondary) | Bulk re-indexing sweeps can advance `indexed` without publisher content changes; compare content/version hash before alerting! |
| `created` | First time DOI was registered at Crossref | **Ingestion Axis** (Fallback) | Does not move when a preprint later adds a VOR link or receives an erratum. |
| `published-online` | First online editorial publication date | **Publication Axis** (Primary) | Preferred over `published-print` for recency because print issues often lag months behind online release. |
| `published-print` | Print issue date | **Publication Axis** (Secondary) | Frequently month-only (`[[2025, 4]]`) or year-only (`[[2025]]`). |
| `issued` | Earliest known publication date synthesized by Crossref | **Publication Axis** (Fallback) | May be year-only; never convert `[[2025]]` to `2025-01-01` without tagging `precision: "year"`. |

**Crossref Type, Relation & Update Nuances**:
- `type == "posted-content"` (often with `subtype == "preprint"` and `institution`) marks a **preprint** (e.g., bioRxiv, medRxiv, ChemRxiv, Research Square).
- `type == "journal-article"` or `"proceedings-article"` generally marks a **Version of Record (VOR)**, unless title/flags mark it as an erratum/retraction notice.
- `relation` dictionary maps link types to arrays of `{id, id-type, asserted-by}`:
  - `is-preprint-of`: Preprint record pointing forward to its VOR DOI.
  - `has-preprint`: VOR record pointing backward to its preprint DOI.
  - `is-version-of` / `has-version`: Revision chain across versions.
  - `updates` / `is-updated-by`: Links between a primary paper and an erratum, corrigendum, or retraction notice.
- `update-to` array on a correction/retraction record contains `{DOI, type, label, updated}` (e.g., `type: "retraction"`, `"erratum"`, `"corrigendum"`, `"withdrawal"`, `"expression_of_concern"`). Always extract `update-to[].DOI` into `update_targets` so the affected primary paper is flagged `retracted_or_corrected` even if the primary paper's own snapshot row was not re-emitted!
- `is-referenced-by-count` is a **snapshot-time count only**; never report it as current live citation impact.

### 2.2 EuropePMC REST API (`resultList.result[]`)
EuropePMC unifies MEDLINE/PubMed (`source: "MED"`), PMC (`source: "PMC"`), and preprints (`source: "PPR"`, e.g., bioRxiv, medRxiv, arXiv, Research Square):

| EuropePMC Field | Tracking Role | Nuances & Pitfalls |
| :--- | :--- | :--- |
| `firstIndexDate` | **Ingestion / Watermark Axis** (Primary) | Date EuropePMC first indexed the entry (`YYYY-MM-DD`). Essential for detecting delayed backfill into EuropePMC. |
| `dateOfRevision` / `dateOfCreation` | **Ingestion Axis** (Update/Fallback) | Tracks MEDLINE/PMC metadata revisions; inspect alongside `versionNumber` and `commentCorrectionList`. |
| `firstPublicationDate` | **Publication Axis** (Primary) | ISO `YYYY-MM-DD` when available; falls back to `electronicPublicationDate` or `pubYear`. |
| `pubTypeList.pubType` | Stage & Status Classification | List of strings such as `"Preprint"`, `"Journal Article"`, `"Retracted Publication"`, `"Retraction of Publication"`, `"Published Erratum"`, `"Corrected and Republished Article"`. |
| `commentCorrectionList.commentCorrection` | Retraction / Erratum Linkage | Array of `{id, source, reference, type}` (e.g. `type: "Retraction in"`, `"Retraction of"`, `"Erratum in"`, `"Erratum for"`, `"Expression of concern in"`). Links notices to primary PMIDs/PPR IDs. |
| `versionNumber` | Preprint Revision Tracking | Integer/string version on `source: "PPR"` entries; increment from `1` to `2` triggers `version_updated`. |
| `authorList.author` vs `authorString` | Author Extraction | Prefer structured `authorList.author[0].lastName` over splitting `authorString` (which uses `"Smith JA, Doe B"` format). |

### 2.3 Publisher Responses, BibTeX, CSV/TSV & Local Import States
- **Publisher JSON / JSONL**: May use `published_at`, `online_date`, `article_id`, `stage` (`accepted_manuscript`, `proof`, `vor`, `retracted`), `relations`, or nested `metadata` objects. Always record source file + line/index provenance.
- **BibTeX (`.bib`)**: Extract `@article`/`@inproceedings`/`@misc`/`@unpublished` entries; strip enclosing `{...}` and LaTeX escapes (`\&`, `\"o`, `{\o}`) during title normalization while preserving raw title verbatim for verification. Inspect `eprint` + `archiveprefix={arXiv}` and `note` (which often carries `"Retracted"` or `"Erratum"`).
- **CSV / TSV**: Normalize header names case-insensitively (`doi`, `arxiv_id`, `pmid`, `title`, `authors`, `journal`/`venue`, `published_date`, `indexed_date`/`imported_at`, `status`, `version`).
- **Organizer-Local Incremental Import States**: May encode explicit `import_state` envelopes (`batch_id`, `imported_at`, `window_start`, `window_end`, `prior_watermark`, `seen_keys`, `records`, `failed_sources`, `rate_limit_events`). Never overwrite prior watermark history; chain new watermarks explicitly from the prior state.
- **Retained Reference Graphs**: Typically contain `nodes` (papers/documents with metadata) and `edges` (`source`/`citing` -> `target`/`cited`, optional `context` or `relation`). Treat edges strictly as local graph evidence; do not assume an edge implies both endpoints are newly published in the current window!

### 2.4 Multi-Source Metadata Conflict Resolution
When Crossref, EuropePMC, and a publisher snapshot describe the same paper with conflicting metadata:
1. Retain all raw source values in `source_provenance` / `metadata_conflicts`.
2. Select primary display metadata by authority hierarchy:
   `Publisher VOR > Crossref VOR > EuropePMC (MED/PMC) > Preprint Server (arXiv/bioRxiv/PPR) > BibTeX/CSV secondary export`.
3. For **editorial status** (retraction/erratum/withdrawal), apply **safety-first union**: if ANY authoritative source flags a paper as retracted or corrected, propagate the status to the merged entity and document which source asserted it.

---

## 3. UTC Time-Window & Dual-Axis Watermark Calculus

### 3.1 Half-Open Interval Convention
Every tracking window MUST be defined as a half-open UTC interval:
```
W_k = [window_start_utc, window_end_utc)
```
- Condition for inclusion: `window_start_utc <= t < window_end_utc`.
- Adjacent windows `W_1 = [2025-03-01T00:00:00Z, 2025-03-08T00:00:00Z)` and `W_2 = [2025-03-08T00:00:00Z, 2025-03-15T00:00:00Z)` partition the timeline with zero overlap and zero gap.
- **Date-Only Boundary Rule**: When a snapshot record provides only a date `YYYY-MM-DD` (no time component), normalize start-of-day `00:00:00Z` with `precision: "day"`. If `window_end` is given as an inclusive date `2025-03-07`, explicitly convert to exclusive UTC `2025-03-08T00:00:00Z` and record `boundary_rule: "[start, end)_utc"`.
- **Timezone Drift**: Convert all offset timestamps (`+08:00`, `-05:00`) to `Z` (UTC). If an input timestamp lacks timezone info (e.g., `2025-03-08T01:30:00`), treat as UTC provisionally, set `timezone_assumed_utc: true`, and record the ambiguity in `uncertainty`.

### 3.2 Dual-Axis Classification (Ingestion vs. Publication)
Using publication date alone fails because databases index papers days to years after publication. Using ingestion date alone fails because newly-indexed 2021 papers pollute a "new in 2025" feed. Resolve this with two orthogonal axes:

1. **Watermark Axis (`t_ingest`)**: `imported_at` / `deposited` / `firstIndexDate` / `indexed` / snapshot `captured_at`. Determines **which window observed the record**.
2. **Publication Axis (`t_pub`)**: `published-online` / `firstPublicationDate` / `published-print` / `issued`. Determines **whether the work is genuinely recent or a delayed backfill**.

Decision logic for an unseen entity with `t_ingest in [W_start, W_end)`:
- Compute the **upper bound** of `t_pub` given its precision:
  - `day`: `YYYY-MM-DDT23:59:59Z`
  - `month`: last day of that month `23:59:59Z`
  - `year`: `YYYY-12-31T23:59:59Z`
- If `t_pub` is present AND `t_pub_upper < W_start` -> classify as **`delayed_backfill`** and record `indexing_lag_days = (t_ingest - t_pub_lower).days`.
- Otherwise (if `t_pub` falls in/after `W_start`, overlaps `W_start` due to coarse precision, or `t_pub` is missing with `date_uncertainty: true`) -> classify as **`new_in_window`**.
- If `t_ingest` falls outside `[W_start, W_end)` or neither axis has a parseable timestamp -> route to **`out_of_window_or_undated`** and document in `uncertainty`.

### 3.3 Continuity States & Lookback Backfill
Compare `W_start` against `prior_watermark_utc`:
- `W_start == prior_watermark_utc`: `continuity_status = "contiguous"` (ideal).
- `W_start > prior_watermark_utc`: `continuity_status = "gap_detected"`, `gap_seconds = (W_start - prior_watermark_utc)`. **Mandatory**: disclose the uninspected interval `[prior_watermark_utc, W_start)` in `uncertainty` and recommend a backfill query.
- `W_start < prior_watermark_utc`: `continuity_status = "overlap_detected"` (normal during lookback/backfill sweeps, e.g., 7–90 day lookback on `deposited`). Prior `seen_canonical_keys` guarantees overlapping unchanged papers are suppressed as `duplicate_suppressed` with zero duplicate alerts!
- No prior state exists: `continuity_status = "initial_bootstrap"`.

---

## 4. Canonical Deduplication & Entity Resolution

### 4.1 Four-Tier Key Hierarchy
Compute the primary canonical key in strict priority order:
1. **`doi:<norm_doi>`**:
   - Lowercase, trim whitespace, strip `https?://(dx\.)?doi\.org/`, `doi:`, URL query/fragment, and trailing sentence punctuation (`.`, `,`, `;`, `)`).
   - Special alias rule: if `norm_doi` starts with `10.48550/arxiv.`, extract `<base_id>` and register `arxiv:<base_id>` as an equivalent alias so arXiv-sourced and Crossref-sourced records unify cleanly!
2. **`arxiv:<base_id>`**:
   - Match modern `YYMM.NNNNN(vN)` or legacy `archive/YYMMNNN(vN)`.
   - Strip `vN` for the entity key (`arxiv:2403.12345`), storing `arxiv_version: "v2"` separately to detect version increments (`v1 -> v2`).
3. **`pmid:<digits>`**:
   - Strip `PMID:` prefix and leading/trailing whitespace; digits only.
4. **`meta:<norm_title>|<first_author_surname>|<year>`**:
   - `norm_title`: Unicode NFKC, strip HTML tags (`<i>`, `<sub>`), lowercase, replace non-alphanumeric with single space, trim.
   - `first_author_surname`: extract family name from structured `family`/`lastName`, `"Family, Given"`, or last token of `"Given Family"`, normalized ASCII/Unicode lowercase.
   - `year`: 4-digit publication year or `unknown`.

### 4.2 Safe Merge Guards
- **Within-Batch Dedup**: When two records in the same incoming batch share a canonical key or explicit alias (e.g., Crossref + EuropePMC both returning `doi:10.1038/...`), merge into one entity using the authority hierarchy (§2.4), keep both entries in `sources`, and log the secondary copy in `duplicate_suppressed` with `reason: "cross_source_duplicate_in_window"`.
- **Generic-Title Blocklist**: Never heuristically link two records by `title + first_author` if `norm_title` has `< 4` tokens, `< 20` characters, or starts with generic editorial titles (`"editorial"`, `"correction"`, `"erratum"`, `"corrigendum"`, `"retraction"`, `"letter"`, `"reply"`, `"comment"`, `"preface"`, `"introduction"`). Those require explicit DOI/PMID/relation linkage.

---

## 5. Preprint-to-VOR Lineage & Editorial Update State Machine

Track each scholarly work along a monotone editorial lifecycle:
```
preprint (v1) -> preprint (v2+) -> vor (journal/proceedings) -> corrected (erratum/corrigendum) -> retracted / withdrawn
```

### 5.1 Preprint-to-VOR Matching Priority
1. **`explicit_relation` (High Confidence)**:
   - Crossref `relation.is-preprint-of` / `relation.has-preprint` / `relation.is-version-of`.
   - Record explicitly carries both `preprint_doi` (or `arxiv_id`) and `vor_doi` (or `doi`).
   - EuropePMC `commentCorrectionList` or `links` linking `PPR` to `MED`/`PMC`.
2. **`title_author_match` (Medium Confidence — Requires Review Tag)**:
   - Incoming VOR matches a prior preprint on exact `norm_title` + `first_author_surname` (passing the §4.2 generic-title guard) and `|year_vor - year_preprint| <= 2`.
   - Always emit `link_method: "title_author_match"` and `requires_manual_check: true` so downstream reviewers can verify author-list or abstract alignment.

### 5.2 Retraction, Withdrawal & Erratum Rules
Detect editorial integrity events via ANY of:
- `type` / `pubTypeList` containing `retraction`, `retracted`, `withdrawn`, `erratum`, `corrigendum`, `correction`, `expression of concern`.
- `update-to` array entries (`type` in `{retraction, withdrawal, erratum, corrigendum, correction, expression_of_concern}`).
- EuropePMC `commentCorrectionList` entries (`Retraction in`, `Retraction of`, `Erratum in`, `Erratum for`, `Expression of concern`).
- Explicit status field (`retracted`, `withdrawn`, `corrected`, `erratum`) or title prefix (`Retracted:`, `RETRACTED:`, `Retraction Note:`, `Withdrawal:`, `Erratum:`, `Corrigendum:`, `Expression of Concern:`).
- **Linkage Rule**: When a standalone notice (new DOI) targets a prior tracked paper via `update-to[].DOI` or `commentCorrectionList`, link `affected_target_keys` so the user is alerted on the affected primary work, not just an opaque notice DOI!

---

## 6. Alert Suppression, Retry & Idempotency Protocol

### 6.1 Delivery Tiers & Anti-Noise Rules
- **P0 Immediate (`retracted_or_corrected`)**: Bypass digest batching and rate caps; include original paper key, notice key, status type, and asserting source.
- **P1 Window Digest (`new_in_window`, `version_updated`)**: Group by research sub-topic or query facet; rank by grounded relevance score (topic match + retained reference-graph proximity + stage significance); cap verbose per-item blurbs while keeping DOI/provenance intact.
- **P2 Backfill Digest (`delayed_backfill`)**: Separate visual/JSON section explicitly displaying `published_date`, `indexed_date`, and `indexing_lag_days` so readers never mistake archival backfills for breaking research.
- **P3 Suppressed (`duplicate_suppressed`, `idempotent_replay`)**: Zero user notification; retained strictly in the replayable audit log with `kept_key`, `suppressed_source`, and `reason`.

### 6.2 Failure Recovery & Idempotent Replay
- **Partial Failure / Rate Limit (`HTTP 429`, `503`, timeout, schema change)**:
  - Never advance the global watermark past a failed source or uncollected page! Maintain per-source watermarks (`source_watermarks: {"crossref": "...", "europepmc": "..."}`).
  - Set top-level `status: "partial_degraded"` and emit a concrete retry plan specifying the exact failed source, cursor/page, and UTC sub-window.
- **Idempotency Invariant**:
  - Re-running `snapshot_diff.py` on the exact same incoming snapshot after updating `watermark_state.json` MUST yield `0` items in `new_in_window`, `0` in `version_updated`, `0` in `delayed_backfill`, and place every unchanged record into `duplicate_suppressed` (`reason: "idempotent_replay"`).

---

## 7. Query, Retained Reference Graph & Quality Workflow

When a case includes iterative queries, candidate quality triage, and a retained reference graph:
1. **Query Specification Log**: Record exact query strings, boolean operators, field scopes (title/abstract/MeSH/venue), date filters, and versioned changes (`query_v1 -> query_v2`) with observable yield differences (added hits, removed false positives) measured strictly on the local snapshots.
2. **Retained Reference Graph Traversal**:
   - Distinguish **seed papers**, **1-hop cited-by / cites neighbors present in `/input`**, and **dangling external citations** (DOIs mentioned in `reference[]` whose full metadata is absent from `/input`).
   - Use local graph connectivity (co-citation, bibliographic coupling, direct citation to seed papers) as an explainable ranking signal — NEVER invent metadata or abstracts for dangling external DOIs.
3. **Quality & Relevance Audit**:
   - For every shortlisted candidate, provide structured `relevance_basis`: matched query facets, document/abstract evidence pointer, reference-graph support (if any), and explicit `exclusion_reason` for rejected candidates.
   - Surface all gaps (missing abstracts, unparsed fields, partial dates, out-of-corpus citations, truncated import batches) in `uncertainty` so an independent reviewer can replay and verify every decision.
