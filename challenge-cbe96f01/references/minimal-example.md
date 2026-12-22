# Minimal End-to-End Example (SYNTHETIC EXAMPLE)

> **Notice**: All inputs, filenames, quotes, and outputs below are **synthetic illustrative examples** created solely to demonstrate the interface and workflow. They are **not** formal contest cases or benchmark outputs.

## 1. Synthetic Input

`/input/case.json`:

```json
{
  "case_id": "synth-demo-001",
  "output_contract": {
    "required_fields": ["case_id", "status", "summary", "findings", "sources", "uncertainty"]
  }
}
```

`/input/manuscript.md`:

```markdown
# Efficacy of Compound X in Mice

## Results
In the treated cohort (n = 24), mean tumor volume decreased by 18% relative to controls (n = 24; p = 0.04).
Prior work by Smith et al. (2023) established safety in healthy human volunteers.

## Discussion
Our findings prove that Compound X achieves complete remission across all human patient subgroups.
```

`/input/ref_smith_2023.txt`:

```text
Smith et al. (2023) Phase I trial evaluated Compound X in 16 healthy adult volunteers over 14 days.
No serious adverse events were observed; efficacy in oncology patients was not assessed.
```

## 2. Step 1 — Run `init`

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode init --input /input --output /app/output
```

Representative stdout (abbreviated):

```json
{
  "mode": "init",
  "status": "OK",
  "case_id": "synth-demo-001",
  "required_fields": ["case_id", "status", "summary", "findings", "sources", "uncertainty"],
  "input_files": [
    {"path": "case.json", "size_bytes": 144, "sha256": "...", "ext": ".json", "readable_text": true},
    {"path": "manuscript.md", "size_bytes": 335, "sha256": "...", "ext": ".md", "readable_text": true},
    {"path": "ref_smith_2023.txt", "size_bytes": 175, "sha256": "...", "ext": ".txt", "readable_text": true}
  ],
  "result_path": "/app/output/result.json"
}
```

## 3. Step 2 — Agent Writes Audited `/app/output/result.json`

```json
{
  "case_id": "synth-demo-001",
  "status": "completed",
  "summary": "Identified one high-severity over-inference in Discussion relative to mouse results and Phase I safety reference; ethics and data availability statements are absent from the excerpt.",
  "findings": [
    {
      "id": "F1",
      "facet": "argumentation_chain",
      "source_file": "manuscript.md",
      "location": "Section: Discussion, sentence 1",
      "quote": "Our findings prove that Compound X achieves complete remission across all human patient subgroups.",
      "verdict": "unsupported",
      "category": "factual_error",
      "severity": "high",
      "rationale": "Results report only an 18% mean tumor volume reduction in mice (n = 24 per group), and ref_smith_2023.txt explicitly states efficacy in oncology patients was not assessed.",
      "suggestion": "Restrict the conclusion to partial tumor volume reduction in the tested mouse model and note that human efficacy remains untested."
    },
    {
      "id": "F2",
      "facet": "academic_norms",
      "source_file": "manuscript.md",
      "location": "Section: Results",
      "quote": "In the treated cohort (n = 24), mean tumor volume decreased by 18% relative to controls (n = 24; p = 0.04).",
      "verdict": "unable_to_determine",
      "category": "insufficient_evidence",
      "severity": "medium",
      "rationale": "Animal ethics approval, randomization/blinding details, and statistical test specification are not present in the provided text.",
      "suggestion": "Add IACUC/ethics approval ID, randomization/blinding procedures, and exact statistical test and dispersion measures."
    }
  ],
  "sources": [
    {"path": "manuscript.md", "role": "target manuscript"},
    {"path": "ref_smith_2023.txt", "role": "cited reference excerpt"}
  ],
  "uncertainty": [
    "Only synthetic excerpts are provided; full methods, supplementary tables, and ethics statements cannot be confirmed."
  ],
  "change_records": [
    "init: created partial skeleton",
    "audit: completed 6-facet review and anchored verbatim quotes"
  ]
}
```

## 4. Step 3 — Run `verify` & Seal

```bash
python3 -B "$SKILL_DIR/scripts/verify_audit.py" --mode verify --input /input --output /app/output
```

Representative stdout (exit code `0`):

```json
{
  "mode": "verify",
  "status": "PASS",
  "case_id": "synth-demo-001",
  "seal_status": "sealed",
  "checked_findings": 2,
  "verified_quotes": 2,
  "verified_artifact_sha256": {
    "result.json": "<64-hex-sha256>"
  },
  "errors": [],
  "warnings": []
}
```

If a finding quote does not exist verbatim in its cited file, or if `result.json` is tampered with after sealing (`E_SEAL_BROKEN`), `--mode verify` exits with code `2` and prints structured diagnostics.
