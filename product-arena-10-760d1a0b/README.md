# Literature Knowledge Graph Skill (`Arm A+E Hybrid`: Deep KG Methodology + Single Thin Anti-Trap Gate)

A pure Python 3.9+ standard-library Skill for **Reading 15 · Scientific Literature Knowledge Graph Construction (`阅读15｜文献知识图谱构建`)**.

## Design Philosophy (`Arm A+E Hybrid`)
This Skill pairs **Arm A's deep domain methodology** (`SKILL.md` + `references/kg-methodology.md`, freeing the Agent's full semantic reasoning for nuanced scientific entities, quantitative experimental conditions, author-claim vs. secondary-citation boundaries, comparative/contradiction edges, and analytical multi-hop queries) with **exactly one thin stdlib verification gate** (`scripts/kg_gate.py`, ≤ 280 lines) that deterministically enforces intake isolation, 4-shape `output_contract` compliance, all 5 official anti-trap checks against raw `/input` files, and SHA-256 artifact sealing.

## Package Layout (6 Text Files)
- `SKILL.md` — End-to-end 6-step workflow (Steps 0–5), 4-shape contract rules, and anti-trap recovery table.
- `references/kg-methodology.md` — 7-type entity/relation ontology, evidence-strength & attribution rubric, cross-paper alignment vs. non-merge decision matrix, JATS/XML formula guide, and multi-hop query patterns.
- `references/minimal-example.md` — Clearly labeled synthetic 2-paper input/output example (`示意输出`).
- `scripts/kg_gate.py` — Single pure-stdlib intake initializer (`--mode init`) and independent raw-corpus anti-trap verifier + SHA-256 sealer (`--mode verify`).
- `README.md` — Usage, dependencies, exit codes, and self-check instructions.
- `SUBMISSION.md` — Contest submission overview (`好任务`, `好作品`, `好效果`).

## Dependencies & Runtime Constraints
- Python 3.9+ standard library only (`argparse`, `hashlib`, `json`, `pathlib`, `re`, `sys`, `typing`, `unicodedata`, `xml.etree.ElementTree`).
- Zero third-party dependencies, zero network access, zero writes to `/input` or `$SKILL_DIR`.

## Usage
```bash
# Step 0: Deterministic inventory, Paper-1/Paper-2 isolation & Early-Flush result.json
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode init --input /input --output /app/output

# Steps 1-4: Agent reads both papers + secondary-publisher.xml deeply, builds KG + executes >=3 queries,
#            and writes /app/output/result.json (plus companion kg.json / queries.json if requested)

# Step 5: Independent raw-corpus anti-trap verification & SHA-256 artifact sealing
python3 -B "$SKILL_DIR/scripts/kg_gate.py" --mode verify --input /input --output /app/output
```

## Exit Codes (`scripts/kg_gate.py`)
- `0` — `INIT_OK` (in `--mode init`) or `PASS` with `seal.status == "SEAL_INTACT"` (in `--mode verify`).
- `2` — Critical verification or post-seal drift failure (`E_PAPER1_METADATA_CONTAMINATION`, `E_FAKE_PDF_PAGE`, `E_UNAVAILABLE_MODALITY_CLAIM`, `E_FALSE_CROSS_PAPER`, `E_CONTRADICTORY_ALIGNMENT`, `E_DANGLING_EDGE`, `E_INSUFFICIENT_QUERIES`, `E_QUOTE_FABRICATED`, `E_SINGLE_PAPER_ONLY`, `E_CASE_ID_MISMATCH`, `E_CONTRACT_FIELD_MISSING`, `E_SEAL_BROKEN`).
- `3` — Missing or unreadable `/input` corpus (`E_INPUT_ERROR`).

## Scope, Limitations & Self-Check
- Built for offline multi-paper JSON / JATS-XML / text research corpora; does not perform OCR or infer numeric readings from absent image pixels, supplementary attachments, or raw clinical/experimental tables.
- Re-run `--mode verify` on any finished output directory to verify zero regressions and intact SHA-256 seals (pass `--reseal` only when intentionally updating an already-sealed deliverable).
