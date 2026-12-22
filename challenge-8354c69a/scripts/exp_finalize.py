#!/usr/bin/env python3
"""Stage 3 (finalize): Independent verification gate, multi-format deliverable
bundle export, 300-DPI diagnostic plotting, and acyclic SHA-256 sealing.

Usage:
    python3 -B exp_finalize.py --input /input --work /app/work --output /app/output
    python3 -B exp_finalize.py --verify-seal --output /app/output

Exit codes:
    0  PASS (all checks passed and artifacts sealed; or --verify-seal SEAL_INTACT)
    2  FAIL (verification gate failure or E_SEAL_BROKEN; see work/audit_report.json)
    3  INPUT_ERROR (missing/corrupt input, data_audit.json, or interpretation_draft.json)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from exp_common import (
    SIX_ELEMENT_KEYS,
    TASK_BLOCK_KEYS,
    atomic_write_bytes,
    atomic_write_json,
    atomic_write_text,
    canonical_json_bytes,
    decode_output_contract,
    extract_case_id,
    extract_source_path,
    is_safe_relative_output_path,
    match_inventory_path,
    read_json_safe,
    sanitize_for_json,
    sha256_bytes,
    sha256_file,
    split_path_and_locator,
    tsv_escape,
)


VAGUE_VERIFICATION_PATTERNS = (
    re.compile(r"^(?:please\s+)?(?:check|verify|review|inspect|validate|examine)\s+(?:the\s+)?(?:data|results?|quality|anomalies|outliers?|numbers?|values?)\.?$", re.IGNORECASE),
    re.compile(r"^(?:check\s+data\s+quality|verify\s+results|review\s+anomalies|inspect\s+data)\.?$", re.IGNORECASE),
    re.compile(r"^(?:请)?(?:检查|核查|复查|确认|查看)(?:一下)?(?:数据质量|数据|结果|异常|异常点|数值)[。.]?$"),
)

DECISION_CRITERION_SIGNAL_RE = re.compile(
    r"(?:[<>=≤≥≠±%]|\d+(?:\.\d+)?|\b(?:pass|fail|reject|accept|exclude|quarantine|retain|confirm|match|equal|within|exceed|below|above|zero|true|false|yes|no)\b|"
    r"通过|失败|不通过|排除|隔离|保留|确认|一致|不一致|偏差|阈值|大于|小于|超过|低于|等于|为零)",
    re.IGNORECASE,
)

EXCEL_SHEET_REF_RE = re.compile(
    r"(?:sheet\s*[`'\"「『]([A-Za-z0-9_ .-]{2,64})[`'\"」』]|"
    r"工作表\s*[`'\"「『]([A-Za-z0-9_\u4e00-\u9fff .-]{2,40})[`'\"」』]|"
    r"工作表\s+([A-Za-z][A-Za-z0-9_-]{2,40}))",
    re.IGNORECASE,
)

FILE_TOKEN_RE = re.compile(
    r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:csv|tsv|txt|dat|xlsx|xlsm|xls|pdf|mat|m|py|json)",
    re.IGNORECASE,
)


def _walk_raw_inventory(input_dir: Path) -> List[str]:
    paths: List[str] = []
    for root, dirs, files in os.walk(input_dir, followlinks=False):
        dirs.sort()
        rp = Path(root)
        for fn in sorted(files):
            fp = rp / fn
            if not fp.is_symlink():
                paths.append(str(fp.relative_to(input_dir)).replace("\\", "/"))
    return paths


def _check_json_type(value: Any, expected_type: str) -> bool:
    t = expected_type.lower()
    if t == "string":
        return isinstance(value, str)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


def _normalize_tier(raw_tier: Any) -> Optional[str]:
    if isinstance(raw_tier, int) and raw_tier in (1, 2, 3):
        return f"Tier-{raw_tier}"
    if isinstance(raw_tier, str):
        cleaned = raw_tier.strip().lower().replace("_", "-").replace(" ", "-")
        if cleaned in ("tier-1", "tier1", "1", "t1", "primary"):
            return "Tier-1"
        if cleaned in ("tier-2", "tier2", "2", "t2", "secondary"):
            return "Tier-2"
        if cleaned in ("tier-3", "tier3", "3", "t3", "tertiary"):
            return "Tier-3"
    return None


def _collect_strings(obj: Any, skip_keys: Set[str] | None = None) -> List[str]:
    out: List[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if skip_keys and k in skip_keys:
                continue
            out.extend(_collect_strings(v, skip_keys))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(_collect_strings(v, skip_keys))
    return out


def _get_block(draft: Dict[str, Any], key: str) -> Any:
    if key in draft and draft[key] is not None:
        return draft[key]
    res = draft.get("result")
    if isinstance(res, dict) and key in res and res[key] is not None:
        return res[key]
    return None


def _is_non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, (list, dict)):
        return len(val) > 0
    return True


def _infer_id_patterns(known_ids: Sequence[str]) -> List[re.Pattern[str]]:
    """Infer prefix+digit regex patterns from real corpus IDs (e.g. T001 -> \\bT\\d{3}\\b)."""
    prefixes: Dict[str, Set[int]] = {}
    for item in known_ids:
        m = re.match(r"^([A-Za-z]{1,4})(\d{2,5})$", str(item).strip())
        if m:
            prefixes.setdefault(m.group(1), set()).add(len(m.group(2)))
    patterns: List[re.Pattern[str]] = []
    for pref, lengths in prefixes.items():
        if len(known_ids) >= 3:
            lo, hi = min(lengths), max(lengths)
            patterns.append(re.compile(rf"\b{re.escape(pref)}\d{{{lo},{hi}}}\b"))
    return patterns


def verify_draft(
    draft: Dict[str, Any],
    audit: Dict[str, Any],
    case_data: Dict[str, Any],
    raw_inventory: List[str],
    output_dir: Path,
) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, Any]]:
    """Run all independent verification checks against draft + raw /input/ + data_audit.json."""
    errors: List[Dict[str, Any]] = []
    checks_passed: List[str] = []

    def _fail(code: str, message: str, hint: str, location: str = "") -> None:
        errors.append(
            {
                "code": code,
                "location": location,
                "message": message,
                "repair_hint": hint,
            }
        )

    # --- Check 1: case_id & 4-shape output_contract ---
    expected_case_id = extract_case_id(case_data)
    draft_case_id = str(draft.get("case_id") or "").strip()
    contract = decode_output_contract(case_data)

    case_ok = True
    if expected_case_id and draft_case_id != expected_case_id:
        case_ok = False
        _fail(
            "E_CASE_ID_MISMATCH",
            f"Draft case_id '{draft_case_id}' does not match /input/case.json case_id '{expected_case_id}'.",
            f"Set draft['case_id'] = '{expected_case_id}'.",
            "case_id",
        )
    if case_ok:
        checks_passed.append("case_id_exact_match")

    # Verify required_files for multi_file_bundle
    extra_files = draft.get("extra_files") if isinstance(draft.get("extra_files"), dict) else {}
    standard_names = {
        "result.json",
        "interpretation_report.md",
        "trends.tsv",
        "anomalies.tsv",
        "causes.tsv",
        "verification_checklist.tsv",
        "followup_plan.tsv",
        "audit_report.json",
        "diagnostic_overview.png",
    }
    contract_files_ok = True
    for req_file in contract.get("required_files", []):
        norm_f = req_file.strip().lstrip("./")
        if is_safe_relative_output_path(norm_f, output_dir) is None:
            contract_files_ok = False
            _fail(
                "E_CONTRACT_UNSAFE_FILE",
                f"Contract required_file '{req_file}' is not a safe relative output path.",
                "Ensure required file stays inside /app/output/.",
                f"output_contract:{req_file}",
            )
            continue
        if norm_f not in standard_names and norm_f not in extra_files:
            contract_files_ok = False
            _fail(
                "E_CONTRACT_MISSING_FILE",
                f"Contract requires output file '{norm_f}', which is neither a standard deliverable nor supplied in draft['extra_files'].",
                f"Provide content under draft['extra_files']['{norm_f}'] or match standard deliverable filenames.",
                f"output_contract:{norm_f}",
            )
    if contract_files_ok:
        checks_passed.append(f"output_contract_files({contract.get('shape')})")

    # --- Check 2: Safe source path verification (handles str & dict safely) ---
    raw_sources = draft.get("sources")
    sources_ok = True
    normalized_sources: List[Dict[str, Any]] = []
    if not isinstance(raw_sources, list) or len(raw_sources) == 0:
        sources_ok = False
        _fail(
            "E_MISSING_SOURCES",
            "Draft 'sources' must be a non-empty list of input file references.",
            "List every raw /input/ file cited in your analysis.",
            "sources",
        )
    else:
        for idx, entry in enumerate(raw_sources):
            raw_p = extract_source_path(entry)
            if not raw_p:
                sources_ok = False
                _fail(
                    "E_INVALID_SOURCE_ENTRY",
                    f"sources[{idx}] has no valid string path (checked keys: path/file/source/filename/name/uri/ref/location).",
                    "Provide a string path or a dict with a non-empty 'path'/'file'/'source' key.",
                    f"sources[{idx}]",
                )
                continue
            matched = match_inventory_path(raw_p, raw_inventory)
            if matched is None:
                sources_ok = False
                _fail(
                    "E_UNKNOWN_SOURCE_PATH",
                    f"sources[{idx}] references '{raw_p}', which does not exist in raw /input/ inventory.",
                    "Use only verified relative paths from /app/work/data_audit.json provenance_index.input_rel_paths.",
                    f"sources[{idx}]",
                )
            else:
                _, frag = split_path_and_locator(raw_p)
                norm_entry: Dict[str, Any] = {"path": matched}
                if frag:
                    norm_entry["locator"] = frag
                if isinstance(entry, dict):
                    for extra_k in ("role", "note", "sheet", "pages", "section"):
                        if entry.get(extra_k) is not None:
                            norm_entry[extra_k] = entry[extra_k]
                normalized_sources.append(norm_entry)

    # Also verify provenance paths inside trends & anomalies when they look like file paths
    for section_name, key_name in (("trends", "file"), ("anomalies", "provenance")):
        items = draft.get(section_name)
        if not isinstance(items, list):
            continue
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            val = item.get(key_name)
            if not isinstance(val, str) or not val.strip():
                continue
            # Extract file-like tokens (ending in known extensions)
            for token in FILE_TOKEN_RE.findall(val):
                # Allow expected missing trace file referenced by workbook (e.g. T023.csv)
                missing_ids = set(audit.get("provenance_index", {}).get("missing_trace_ids", []))
                if Path(token).stem in missing_ids:
                    continue
                if match_inventory_path(token, raw_inventory) is None:
                    sources_ok = False
                    _fail(
                        "E_UNKNOWN_SOURCE_PATH",
                        f"{section_name}[{idx}].{key_name} cites '{token}', which does not exist in /input/.",
                        "Replace with an actual /input/ file path from data_audit.json.",
                        f"{section_name}[{idx}].{key_name}",
                    )
    if sources_ok:
        checks_passed.append("source_paths_verified_against_raw_input")

    # --- Check 3: Trace ID & Excel Sheet provenance ---
    prov_idx = audit.get("provenance_index", {})
    known_traces: Set[str] = set(prov_idx.get("trace_ids", [])) | set(prov_idx.get("missing_trace_ids", []))
    known_samples: Set[str] = set(prov_idx.get("sample_ids", []))
    known_sheets: Set[str] = set(prov_idx.get("excel_sheets", []))
    known_sheets_lower: Set[str] = {s.lower() for s in known_sheets}

    trace_ok = True
    if known_traces:
        trace_patterns = _infer_id_patterns(list(known_traces))
        sample_patterns = _infer_id_patterns(list(known_samples))
        sections_to_scan = {
            "anomalies": draft.get("anomalies"),
            "trends": draft.get("trends"),
            "causes": draft.get("causes"),
            "verification_steps": draft.get("verification_steps"),
            "followup_experiments": draft.get("followup_experiments"),
        }
        for sec_name, sec_val in sections_to_scan.items():
            # Explicit structured object_id / trace_id checks
            if isinstance(sec_val, list):
                for idx, entry in enumerate(sec_val):
                    if isinstance(entry, dict):
                        for id_field in ("trace_id", "object_id"):
                            cand = entry.get(id_field)
                            if isinstance(cand, str):
                                c_stem = Path(cand.strip()).stem
                                for pat in trace_patterns:
                                    if pat.fullmatch(c_stem) and c_stem not in known_traces:
                                        trace_ok = False
                                        _fail(
                                            "E_FABRICATED_TRACE_ID",
                                            f"{sec_name}[{idx}].{id_field} references unknown trace ID '{c_stem}'.",
                                            f"Use only real trace IDs from data_audit.json ({sorted(known_traces)[:8]}...).",
                                            f"{sec_name}[{idx}].{id_field}",
                                        )
            # Regex scan across all text in section (excluding internal synthetic record IDs)
            all_txt = "\n".join(_collect_strings(sec_val, skip_keys={"anomaly_id", "cause_id", "step_id", "exp_id"}))
            for pat in trace_patterns:
                for tok in sorted(set(pat.findall(all_txt))):
                    if tok not in known_traces:
                        trace_ok = False
                        _fail(
                            "E_FABRICATED_TRACE_ID",
                            f"Section '{sec_name}' cites fabricated trace ID '{tok}' not present in /input/ or workbook.",
                            "Remove fabricated trace IDs and cite only audited trace IDs.",
                            sec_name,
                        )
            for pat in sample_patterns:
                for tok in sorted(set(pat.findall(all_txt))):
                    if tok not in known_samples:
                        trace_ok = False
                        _fail(
                            "E_FABRICATED_TRACE_ID",
                            f"Section '{sec_name}' cites unknown sample ID '{tok}' not present in sample workbook.",
                            "Cite only audited sample IDs from data_audit.json.",
                            sec_name,
                        )
    if trace_ok:
        checks_passed.append("trace_and_sample_provenance_verified")

    sheet_ok = True
    if known_sheets:
        sheet_refs_found: List[Tuple[str, str]] = []

        def _scan_sheet_refs(obj: Any, loc: str) -> None:
            if isinstance(obj, dict):
                for sk in ("sheet", "sheet_name"):
                    sv = obj.get(sk)
                    if isinstance(sv, str) and sv.strip():
                        sheet_refs_found.append((sv.strip(), f"{loc}.{sk}"))
                for k, v in obj.items():
                    _scan_sheet_refs(v, f"{loc}.{k}")
            elif isinstance(obj, list):
                for i, v in enumerate(obj):
                    _scan_sheet_refs(v, f"{loc}[{i}]")
            elif isinstance(obj, str):
                # Pattern 1: workbook.xlsx#SheetName (handles quoted names, known spaced sheets, or non-space tokens)
                for m in re.finditer(r"\.xls[xm]?#", obj, flags=re.IGNORECASE):
                    rest = obj[m.end() :]
                    if not rest:
                        continue
                    sname = ""
                    if rest[0] in ("'", '"', "`"):
                        qch = rest[0]
                        end_q = rest.find(qch, 1)
                        if end_q > 1:
                            sname = rest[1:end_q].strip()
                    else:
                        # Prefer exact prefix match against any known sheet (including sheets containing spaces)
                        for ks in sorted(known_sheets, key=len, reverse=True):
                            if rest.lower().startswith(ks.lower()):
                                after = rest[len(ks) : len(ks) + 1]
                                if not after or after in " \t\n\r,;:!.)]}>/":
                                    sname = ks
                                    break
                        if not sname:
                            tok_m = re.match(r"^([A-Za-z0-9_.-]+)", rest)
                            if tok_m:
                                sname = tok_m.group(1).rstrip(".,;:")
                    if sname:
                        sheet_refs_found.append((sname, loc))
                # Pattern 2: explicit "sheet 'Name'" / 工作表「Name」
                for m in EXCEL_SHEET_REF_RE.finditer(obj):
                    sname = (m.group(1) or m.group(2) or m.group(3) or "").strip()
                    if sname:
                        sheet_refs_found.append((sname, loc))

        _scan_sheet_refs(draft, "draft")
        seen_bad_sheets: Set[str] = set()
        for sname, loc in sheet_refs_found:
            if sname.lower() not in known_sheets_lower and sname not in seen_bad_sheets:
                seen_bad_sheets.add(sname)
                sheet_ok = False
                _fail(
                    "E_UNKNOWN_EXCEL_SHEET",
                    f"Referenced Excel sheet '{sname}' at {loc} does not exist in audited workbooks (known: {sorted(known_sheets)}).",
                    f"Use only verified workbook sheet names: {sorted(known_sheets)}.",
                    loc,
                )
    if sheet_ok:
        checks_passed.append("excel_sheet_provenance_verified")

    # --- Check 4: Five-part completeness, 6 elements, 3 task blocks, tiers, executability, confirmation ---
    trends = draft.get("trends")
    anomalies = draft.get("anomalies")
    causes = draft.get("causes")
    ver_steps = draft.get("verification_steps")
    followups = draft.get("followup_experiments")

    five_part_ok = True
    if not isinstance(trends, list) or len(trends) == 0:
        five_part_ok = False
        _fail(
            "E_MISSING_TRENDS",
            "Section 'trends' must be a non-empty list of quantified trend tuples.",
            "Add structured trends with file, scope, interval, baseline, delta_slope_fit, fit_metric, notes.",
            "trends",
        )

    scr = audit.get("anomaly_screening", {})
    expected_anom_count = (
        len(scr.get("consensus_anomalies", []))
        + len(scr.get("borderline_threshold_sensitive", []))
        + len(scr.get("integrity_and_discrepancies", []))
    )
    if not isinstance(anomalies, list) or (expected_anom_count > 0 and len(anomalies) == 0):
        five_part_ok = False
        _fail(
            "E_MISSING_ANOMALIES",
            f"Section 'anomalies' is empty, but Stage-1 audit flagged {expected_anom_count} real anomalies/integrity findings.",
            "Document consensus anomalies, threshold-sensitive borderline points, and integrity/discrepancy findings.",
            "anomalies",
        )
    elif isinstance(anomalies, list) and scr.get("borderline_threshold_sensitive"):
        anom_text = "\n".join(_collect_strings(anomalies)).lower()
        if not any(k in anom_text for k in ("borderline", "threshold", "sensitive", "临界", "边界", "阈值敏感")):
            five_part_ok = False
            _fail(
                "E_BORDERLINE_NOT_DISTINGUISHED",
                "Stage-1 audit found threshold-sensitive borderline points, but 'anomalies' does not distinguish borderline from consensus anomalies.",
                "Mark single-criterion points with category='borderline_threshold_sensitive' and note cutoff sensitivity.",
                "anomalies",
            )

    if not isinstance(causes, list) or len(causes) == 0:
        five_part_ok = False
        _fail(
            "E_CAUSE_STRUCTURE",
            "Section 'causes' must be a non-empty list of evidence-ranked candidate causes.",
            "Provide Tier-1/Tier-2/Tier-3 hypotheses with supporting_evidence, eliminating_evidence, and causation_risk.",
            "causes",
        )
    else:
        seen_tiers: Set[str] = set()
        for idx, c in enumerate(causes):
            if not isinstance(c, dict):
                five_part_ok = False
                _fail("E_CAUSE_STRUCTURE", f"causes[{idx}] must be an object.", "Use structured cause objects.", f"causes[{idx}]")
                continue
            tier = _normalize_tier(c.get("tier"))
            if not tier:
                five_part_ok = False
                _fail(
                    "E_CAUSE_STRUCTURE",
                    f"causes[{idx}] missing valid tier (expected Tier-1, Tier-2, or Tier-3).",
                    "Assign tier='Tier-1', 'Tier-2', or 'Tier-3' based on evidence strength.",
                    f"causes[{idx}].tier",
                )
            else:
                seen_tiers.add(tier)
            hyp = c.get("hypothesis") or c.get("cause") or c.get("description")
            sup = c.get("supporting_evidence")
            elim = c.get("eliminating_evidence") or c.get("excluding_evidence") or c.get("missing_evidence")
            risk = c.get("causation_risk") or c.get("correlation_vs_causation") or c.get("confounding_risk")
            if not _is_non_empty(hyp) or not _is_non_empty(sup) or not _is_non_empty(elim) or not _is_non_empty(risk):
                five_part_ok = False
                _fail(
                    "E_CAUSE_STRUCTURE",
                    f"causes[{idx}] must include hypothesis, supporting_evidence, eliminating_evidence, and causation_risk.",
                    "Populate all four fields so correlation is never presented as proven causation.",
                    f"causes[{idx}]",
                )
        if len(causes) >= 2 and len(seen_tiers) < 2:
            five_part_ok = False
            _fail(
                "E_CAUSE_STRUCTURE",
                f"Causes lack stratified evidence ranking (only {sorted(seen_tiers)} used across {len(causes)} causes).",
                "Stratify hypotheses across at least two evidence tiers (e.g., Tier-1 direct evidence vs Tier-2/Tier-3 hypotheses).",
                "causes",
            )

    if not isinstance(ver_steps, list) or len(ver_steps) == 0:
        five_part_ok = False
        _fail(
            "E_VAGUE_VERIFICATION_STEP",
            "Section 'verification_steps' must be a non-empty list of second-person executable audit steps.",
            "Add steps with exact target, action, and quantitative pass/fail decision_criterion.",
            "verification_steps",
        )
    else:
        for idx, step in enumerate(ver_steps):
            if isinstance(step, str):
                stripped = step.strip()
                if any(pat.match(stripped) for pat in VAGUE_VERIFICATION_PATTERNS) or len(stripped) < 25:
                    five_part_ok = False
                    _fail(
                        "E_VAGUE_VERIFICATION_STEP",
                        f"verification_steps[{idx}] is vague/non-executable: '{stripped}'.",
                        "Replace with an object specifying target, concrete action, and quantitative pass/fail decision_criterion.",
                        f"verification_steps[{idx}]",
                    )
                continue
            if not isinstance(step, dict):
                five_part_ok = False
                _fail(
                    "E_VAGUE_VERIFICATION_STEP",
                    f"verification_steps[{idx}] must be an object.",
                    "Use {step_id, target, action, decision_criterion, effort, resolves_cause}.",
                    f"verification_steps[{idx}]",
                )
                continue
            target = str(step.get("target") or "").strip()
            action = str(step.get("action") or step.get("step") or "").strip()
            criterion = str(
                step.get("decision_criterion") or step.get("pass_fail_criterion") or step.get("criterion") or ""
            ).strip()
            combined_low = f"{target} {action}".strip()
            is_vague_phrase = any(
                pat.match(text) for text in (action, combined_low) for pat in VAGUE_VERIFICATION_PATTERNS
            )
            if is_vague_phrase or len(target) < 4 or len(action) < 12 or len(criterion) < 8:
                five_part_ok = False
                _fail(
                    "E_VAGUE_VERIFICATION_STEP",
                    f"verification_steps[{idx}] is vague or incomplete (target='{target}', action='{action}', criterion='{criterion}').",
                    "Specify an exact target (file/sheet/trace/channel), a reproducible action, and a quantitative pass/fail criterion.",
                    f"verification_steps[{idx}]",
                )
            elif not DECISION_CRITERION_SIGNAL_RE.search(criterion):
                five_part_ok = False
                _fail(
                    "E_VAGUE_VERIFICATION_STEP",
                    f"verification_steps[{idx}].decision_criterion lacks an objective/quantitative pass-fail rule: '{criterion}'.",
                    "Include a numeric cutoff, comparison operator, or explicit binary pass/fail decision outcome.",
                    f"verification_steps[{idx}].decision_criterion",
                )

    if not isinstance(followups, list) or len(followups) == 0:
        five_part_ok = False
        _fail(
            "E_FOLLOWUP_UNCONFIRMED",
            "Section 'followup_experiments' must be a non-empty list of gap-linked proposals.",
            "Add gap-linked follow-up experiments with requires_confirmation: true.",
            "followup_experiments",
        )
    else:
        for idx, fu in enumerate(followups):
            if not isinstance(fu, dict):
                five_part_ok = False
                _fail(
                    "E_FOLLOWUP_UNCONFIRMED",
                    f"followup_experiments[{idx}] must be an object with requires_confirmation: true.",
                    "Use structured follow-up objects.",
                    f"followup_experiments[{idx}]",
                )
                continue
            if fu.get("requires_confirmation") is not True:
                five_part_ok = False
                _fail(
                    "E_FOLLOWUP_UNCONFIRMED",
                    f"followup_experiments[{idx}] must explicitly set requires_confirmation: true.",
                    "Never present unconfirmed follow-up proposals as pre-approved facts.",
                    f"followup_experiments[{idx}].requires_confirmation",
                )
            mod = fu.get("modification") or fu.get("action") or fu.get("proposal")
            gap = fu.get("gap_ref") or fu.get("resolves_cause") or fu.get("addresses")
            if not _is_non_empty(mod) or not _is_non_empty(gap):
                five_part_ok = False
                _fail(
                    "E_FOLLOWUP_UNCONFIRMED",
                    f"followup_experiments[{idx}] must link to a specific gap_ref and specify modification.",
                    "Populate gap_ref, modification, parameter_window, control, replicates, and requires_confirmation: true.",
                    f"followup_experiments[{idx}]",
                )

    if five_part_ok:
        checks_passed.append("five_part_completeness_and_executability")

    # Six elements & three official task blocks
    six_el = _get_block(draft, "six_elements")
    six_ok = True
    if not isinstance(six_el, dict):
        six_ok = False
        _fail(
            "E_MISSING_SIX_ELEMENTS",
            "Missing 'six_elements' object covering all 6 mandatory experimental design dimensions.",
            f"Include six_elements with non-empty keys: {list(SIX_ELEMENT_KEYS)}.",
            "six_elements",
        )
    else:
        missing_six = [k for k in SIX_ELEMENT_KEYS if not _is_non_empty(six_el.get(k))]
        if missing_six:
            six_ok = False
            _fail(
                "E_MISSING_SIX_ELEMENTS",
                f"six_elements missing non-empty coverage for: {missing_six}.",
                "Populate all 6 required elements: hypotheses_and_variables, controls, equipment_and_materials, time_and_cost, parameter_ranges, risks_and_anomalies.",
                "six_elements",
            )
    if six_ok:
        checks_passed.append("six_elements_covered")

    blocks_ok = True
    missing_blocks = [bk for bk in TASK_BLOCK_KEYS if not _is_non_empty(_get_block(draft, bk))]
    if missing_blocks:
        blocks_ok = False
        _fail(
            "E_MISSING_TASK_BLOCKS",
            f"Missing required official task block(s): {missing_blocks}.",
            "Populate experimental_plan, basis_and_risks, and confirmations (top-level or inside result).",
            "task_blocks",
        )
    if blocks_ok:
        checks_passed.append("three_task_blocks_covered")

    # --- Check 5: Ambiguity & audit-finding honesty ---
    honesty_ok = True
    anom_blob = "\n".join(_collect_strings(anomalies or [])).lower()
    unc_blob = "\n".join(
        _collect_strings(draft.get("uncertainty") or [])
        + _collect_strings(_get_block(draft, "confirmations") or [])
        + _collect_strings(_get_block(draft, "basis_and_risks") or [])
    ).lower()
    combined_blob = anom_blob + "\n" + unc_blob

    # Saturated traces must be reported in anomalies
    for c_anom in scr.get("consensus_anomalies", []):
        if c_anom.get("saturated"):
            oid = str(c_anom.get("object_id", ""))
            if oid and oid.lower() not in anom_blob:
                honesty_ok = False
                _fail(
                    "E_UNREPORTED_AUDIT_FINDING",
                    f"Saturated trace '{oid}' detected in Stage-1 audit is missing from draft 'anomalies'.",
                    f"Include '{oid}' (rail saturation) in anomalies with provenance.",
                    f"anomalies:{oid}",
                )

    # Orphan and missing traces must be reported
    jr = audit.get("trace_join", {})
    for orph in jr.get("orphan_traces", []):
        oid = str(orph.get("trace_id", ""))
        if oid and oid.lower() not in combined_blob:
            honesty_ok = False
            _fail(
                "E_UNREPORTED_AUDIT_FINDING",
                f"Orphan trace '{oid}' detected in Stage-1 audit is not acknowledged in anomalies or uncertainty.",
                f"Document orphan trace '{oid}' in anomalies (category='data_integrity') and/or uncertainty.",
                f"trace_join:{oid}",
            )
    for miss in jr.get("missing_traces", []):
        sid = str(miss.get("sample_id", ""))
        tid = str(miss.get("expected_trace_id", ""))
        if (sid and sid.lower() not in combined_blob) and (tid and tid.lower() not in combined_blob):
            honesty_ok = False
            _fail(
                "E_UNREPORTED_AUDIT_FINDING",
                f"Missing trace for sample '{sid}' ({tid}) detected in Stage-1 audit is not acknowledged.",
                f"Document missing trace '{sid}' / '{tid}' in anomalies and uncertainty.",
                f"trace_join:{sid}",
            )

    # Workbook discrepancies must be acknowledged
    for disc in audit.get("workbook_discrepancies", []):
        sheet_l = str(disc.get("sheet", "")).lower()
        grp_l = str(disc.get("group", "")).lower()
        if sheet_l and sheet_l not in combined_blob and grp_l not in combined_blob:
            honesty_ok = False
            _fail(
                "E_UNREPORTED_AUDIT_FINDING",
                f"Workbook summary discrepancy in '{disc.get('sheet')}' ({disc.get('group')}) is not acknowledged.",
                "Report workbook summary vs raw recomputation discrepancies in anomalies and uncertainty.",
                f"workbook_discrepancy:{disc.get('sheet')}:{disc.get('group')}",
            )

    # Detected source ambiguity categories must be preserved honestly
    amb_categories = {a.get("category") for a in audit.get("ambiguities", [])}
    category_keywords = {
        "units": ("unit", "kn", "u_unit_ambiguity", "单位", "量纲"),
        "anomaly_threshold": ("threshold", "cutoff", "borderline", "u_threshold_sensitive", "阈值", "截断"),
        "missing_control": ("blank", "zero-load", "zero load", "calibration", "missing control", "u_missing_control", "空白", "校准", "对照缺失"),
    }
    for cat, kws in category_keywords.items():
        if cat in amb_categories and not any(kw in unc_blob for kw in kws):
            honesty_ok = False
            _fail(
                "E_UNREPORTED_AUDIT_FINDING",
                f"Stage-1 audit detected source ambiguity category '{cat}', but it is not preserved in uncertainty/confirmations.",
                f"Preserve verbatim '{cat}' ambiguity from data_audit.json in draft['uncertainty'] and confirmations.",
                f"uncertainty:{cat}",
            )
    if honesty_ok:
        checks_passed.append("audit_findings_and_ambiguities_preserved")

    meta_out = {
        "case_id": expected_case_id or draft_case_id,
        "contract": contract,
        "normalized_sources": normalized_sources,
    }
    return errors, checks_passed, meta_out


def assemble_result_core(
    draft: Dict[str, Any],
    meta: Dict[str, Any],
    audit: Dict[str, Any],
    contract: Dict[str, Any],
    errors: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assemble final result.json core object (excluding verification seal) and validate required_fields."""
    cid = meta["case_id"]
    status_val = str(draft.get("status") or "ok").strip()
    if status_val not in ("ok", "partial"):
        status_val = "ok"

    exp_plan = _get_block(draft, "experimental_plan") or {}
    basis_risks = _get_block(draft, "basis_and_risks") or {}
    confirmations = _get_block(draft, "confirmations") or []
    six_elements = _get_block(draft, "six_elements") or {}
    exec_summary = (
        draft.get("executive_summary")
        or (draft.get("result", {}).get("summary") if isinstance(draft.get("result"), dict) else None)
        or (draft.get("result") if isinstance(draft.get("result"), str) else None)
        or f"Audited experimental interpretation completed for {cid}."
    )

    # Normalize causes tiers cleanly
    norm_causes: List[Dict[str, Any]] = []
    for idx, c in enumerate(draft.get("causes") or [], 1):
        if isinstance(c, dict):
            cc = dict(c)
            cc.setdefault("cause_id", f"C{idx:02d}")
            nt = _normalize_tier(cc.get("tier"))
            if nt:
                cc["tier"] = nt
            norm_causes.append(cc)

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    change_records = list(draft.get("change_records") or [])
    change_records.append(
        {
            "timestamp": now_iso,
            "stage": "stage3_finalize",
            "tool": "exp_finalize.py",
            "action": "verified_exported_and_sealed",
            "input_files_audited": len(audit.get("inventory", [])),
        }
    )

    result_block: Dict[str, Any] = {
        "summary": exec_summary,
        "experimental_plan": exp_plan,
        "basis_and_risks": basis_risks,
        "confirmations": confirmations,
        "six_elements": six_elements,
    }
    if isinstance(draft.get("result"), dict):
        for k, v in draft["result"].items():
            if k not in result_block:
                result_block[k] = v

    core: Dict[str, Any] = {
        "case_id": cid,
        "status": status_val,
        "result": result_block,
        "experimental_plan": exp_plan,
        "basis_and_risks": basis_risks,
        "confirmations": confirmations,
        "six_elements": six_elements,
        "trends": draft.get("trends") or [],
        "anomalies": draft.get("anomalies") or [],
        "causes": norm_causes,
        "verification_steps": draft.get("verification_steps") or [],
        "followup_experiments": draft.get("followup_experiments") or [],
        "sources": meta["normalized_sources"],
        "uncertainty": draft.get("uncertainty") or [],
        "change_records": change_records,
    }

    # Carry over any additional top-level custom fields from draft (for custom flat_map / json_schema contracts)
    skip_internal = {"extra_files", "_contract_hint", "verification"}
    for k, v in draft.items():
        if k not in core and k not in skip_internal:
            core[k] = v

    # Validate every required_field from decoded 4-shape output_contract
    ftypes = contract.get("field_types", {})
    for req_field in contract.get("required_fields", []):
        if req_field not in core or not _is_non_empty(core[req_field]):
            # Check if it's an expected empty list only when genuinely allowed (never for required core fields)
            if req_field in core and isinstance(core[req_field], list) and req_field == "uncertainty":
                continue
            errors.append(
                {
                    "code": "E_CONTRACT_MISSING_FIELD",
                    "location": f"result.json:{req_field}",
                    "message": f"Required output_contract field '{req_field}' is missing or empty.",
                    "repair_hint": f"Add non-empty field '{req_field}' in interpretation_draft.json.",
                }
            )
            continue
        exp_t = ftypes.get(req_field)
        if exp_t and not _check_json_type(core[req_field], exp_t):
            errors.append(
                {
                    "code": "E_CONTRACT_TYPE_MISMATCH",
                    "location": f"result.json:{req_field}",
                    "message": f"Field '{req_field}' has type {type(core[req_field]).__name__}, expected '{exp_t}'.",
                    "repair_hint": f"Convert '{req_field}' to match output_contract type '{exp_t}'.",
                }
            )

    return core


def render_tsv(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["\t".join(headers)]
    for row in rows:
        lines.append("\t".join(tsv_escape(cell) for cell in row))
    return "\n".join(lines) + "\n"


def export_tsv_tables(core: Dict[str, Any], output_dir: Path) -> List[str]:
    """Export all 5 structured audit TSV tables atomically."""
    written: List[str] = []

    # 1. trends.tsv
    t_rows = []
    for item in core.get("trends", []):
        if isinstance(item, dict):
            t_rows.append(
                [
                    item.get("file", ""),
                    item.get("scope", item.get("group", "")),
                    item.get("interval", ""),
                    item.get("baseline", ""),
                    item.get("delta_slope_fit", item.get("delta", "")),
                    item.get("fit_metric", ""),
                    item.get("notes", ""),
                ]
            )
        else:
            t_rows.append(["", "", "", "", str(item), "", ""])
    atomic_write_text(
        output_dir / "trends.tsv",
        render_tsv(["file", "scope", "interval", "baseline", "delta_slope_fit", "fit_metric", "notes"], t_rows),
    )
    written.append("trends.tsv")

    # 2. anomalies.tsv
    a_rows = []
    for idx, item in enumerate(core.get("anomalies", []), 1):
        if isinstance(item, dict):
            a_rows.append(
                [
                    item.get("anomaly_id", f"A{idx:02d}"),
                    item.get("object_id", ""),
                    item.get("batch", ""),
                    item.get("channel", ""),
                    item.get("dimension", ""),
                    item.get("observed", ""),
                    item.get("baseline", ""),
                    item.get("criteria_triggered", ""),
                    item.get("category", ""),
                    item.get("provenance", ""),
                ]
            )
        else:
            a_rows.append([f"A{idx:02d}", str(item), "", "", "", "", "", "", "", ""])
    atomic_write_text(
        output_dir / "anomalies.tsv",
        render_tsv(
            [
                "anomaly_id",
                "object_id",
                "batch",
                "channel",
                "dimension",
                "observed",
                "baseline",
                "criteria_triggered",
                "category",
                "provenance",
            ],
            a_rows,
        ),
    )
    written.append("anomalies.tsv")

    # 3. causes.tsv
    c_rows = []
    for idx, item in enumerate(core.get("causes", []), 1):
        c_rows.append(
            [
                item.get("cause_id", f"C{idx:02d}"),
                item.get("tier", ""),
                item.get("hypothesis", item.get("cause", "")),
                item.get("supporting_evidence", ""),
                item.get("eliminating_evidence", item.get("excluding_evidence", "")),
                item.get("causation_risk", item.get("correlation_vs_causation", "")),
            ]
        )
    atomic_write_text(
        output_dir / "causes.tsv",
        render_tsv(
            ["cause_id", "tier", "hypothesis", "supporting_evidence", "eliminating_evidence", "causation_risk"],
            c_rows,
        ),
    )
    written.append("causes.tsv")

    # 4. verification_checklist.tsv
    v_rows = []
    for idx, item in enumerate(core.get("verification_steps", []), 1):
        if isinstance(item, dict):
            v_rows.append(
                [
                    item.get("step_id", f"V{idx:02d}"),
                    item.get("target", ""),
                    item.get("action", item.get("step", "")),
                    item.get("decision_criterion", item.get("pass_fail_criterion", "")),
                    item.get("effort", ""),
                    item.get("resolves_cause", ""),
                ]
            )
        else:
            v_rows.append([f"V{idx:02d}", "", str(item), "", "", ""])
    atomic_write_text(
        output_dir / "verification_checklist.tsv",
        render_tsv(["step_id", "target", "action", "decision_criterion", "effort", "resolves_cause"], v_rows),
    )
    written.append("verification_checklist.tsv")

    # 5. followup_plan.tsv
    f_rows = []
    for idx, item in enumerate(core.get("followup_experiments", []), 1):
        f_rows.append(
            [
                item.get("exp_id", f"F{idx:02d}"),
                item.get("gap_ref", item.get("resolves_cause", "")),
                item.get("modification", item.get("proposal", "")),
                item.get("parameter_window", ""),
                item.get("control", ""),
                item.get("replicates", ""),
                str(bool(item.get("requires_confirmation", True))).lower(),
            ]
        )
    atomic_write_text(
        output_dir / "followup_plan.tsv",
        render_tsv(
            ["exp_id", "gap_ref", "modification", "parameter_window", "control", "replicates", "requires_confirmation"],
            f_rows,
        ),
    )
    written.append("followup_plan.tsv")

    return written


def _fmt_md_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return "; ".join(
            json.dumps(sanitize_for_json(x), ensure_ascii=False) if isinstance(x, dict) else str(x)
            for x in val
        )
    if isinstance(val, dict):
        return json.dumps(sanitize_for_json(val), ensure_ascii=False)
    return str(val)


def render_interpretation_report(core: Dict[str, Any], audit: Dict[str, Any]) -> str:
    """Render structured human-readable Markdown report covering 3 blocks, 5 parts, and 6 elements."""
    lines: List[str] = []
    cid = core.get("case_id", "")
    lines.append(f"# Experimental Result Interpretation & Anomaly Analysis — `{cid}`")
    lines.append("")
    lines.append(f"- **Status**: `{core.get('status')}`")
    lines.append(f"- **Input files audited**: {len(audit.get('inventory', []))}")
    lines.append(f"- **Executive Summary**: {core.get('result', {}).get('summary', '')}")
    lines.append("")

    # Official 3 Task Blocks
    lines.append("## 一、实验方案 (Experimental Plan)")
    ep = core.get("experimental_plan", {})
    if isinstance(ep, dict):
        for k, v in ep.items():
            lines.append(f"- **{k}**: {_fmt_md_value(v)}")
    else:
        lines.append(_fmt_md_value(ep))
    lines.append("")

    lines.append("## 二、依据与风险 (Basis & Risks)")
    br = core.get("basis_and_risks", {})
    if isinstance(br, dict):
        for k, v in br.items():
            lines.append(f"- **{k}**: {_fmt_md_value(v)}")
    else:
        lines.append(_fmt_md_value(br))
    lines.append("")

    lines.append("## 三、确认项 (Confirmations — Requires Expert/Operator Sign-off)")
    confs = core.get("confirmations", [])
    if isinstance(confs, list):
        for idx, c in enumerate(confs, 1):
            if isinstance(c, dict):
                lines.append(
                    f"{idx}. **[{c.get('category', 'confirm')}]** {c.get('item', _fmt_md_value(c))} "
                    f"(source: `{c.get('source_ref', '')}`, requires_confirmation=`{c.get('requires_confirmation', True)}`)"
                )
            else:
                lines.append(f"{idx}. {c}")
    else:
        lines.append(_fmt_md_value(confs))
    lines.append("")

    # Five-Part Auditable Conclusions
    lines.append("## 1. 结果趋势 (Trends)")
    lines.append("| File | Scope | Interval | Baseline | Delta / Slope / Fit | Fit Metric | Notes |")
    lines.append("|---|---|---|---|---|---|---|")
    for t in core.get("trends", []):
        if isinstance(t, dict):
            lines.append(
                f"| {tsv_escape(t.get('file'))} | {tsv_escape(t.get('scope', t.get('group')))} | "
                f"{tsv_escape(t.get('interval'))} | {tsv_escape(t.get('baseline'))} | "
                f"{tsv_escape(t.get('delta_slope_fit', t.get('delta')))} | {tsv_escape(t.get('fit_metric'))} | "
                f"{tsv_escape(t.get('notes'))} |"
            )
    lines.append("")

    lines.append("## 2. 异常点 (Anomalies — Consensus vs Borderline & Integrity)")
    lines.append("| ID | Object | Batch | Channel | Dimension | Observed | Baseline | Criteria | Category | Provenance |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for idx, a in enumerate(core.get("anomalies", []), 1):
        if isinstance(a, dict):
            lines.append(
                f"| {tsv_escape(a.get('anomaly_id', f'A{idx:02d}'))} | {tsv_escape(a.get('object_id'))} | "
                f"{tsv_escape(a.get('batch'))} | {tsv_escape(a.get('channel'))} | {tsv_escape(a.get('dimension'))} | "
                f"{tsv_escape(a.get('observed'))} | {tsv_escape(a.get('baseline'))} | "
                f"{tsv_escape(a.get('criteria_triggered'))} | {tsv_escape(a.get('category'))} | "
                f"{tsv_escape(a.get('provenance'))} |"
            )
    lines.append("")

    lines.append("## 3. 可能原因 (Evidence-Ranked Candidate Causes)")
    for idx, c in enumerate(core.get("causes", []), 1):
        lines.append(
            f"### {c.get('cause_id', f'C{idx:02d}')} [{c.get('tier', '')}] — {c.get('hypothesis', '')}"
        )
        lines.append(f"- **Supporting Evidence**: {_fmt_md_value(c.get('supporting_evidence'))}")
        lines.append(f"- **Eliminating / Missing Evidence**: {_fmt_md_value(c.get('eliminating_evidence', c.get('excluding_evidence')))}")
        lines.append(f"- **Correlation vs Causation Risk**: {_fmt_md_value(c.get('causation_risk', c.get('correlation_vs_causation')))}")
        lines.append("")

    lines.append("## 4. 可执行复核步骤 (Second-Person Executable Verification Checklist)")
    for idx, v in enumerate(core.get("verification_steps", []), 1):
        if isinstance(v, dict):
            lines.append(
                f"- **{v.get('step_id', f'V{idx:02d}')}** (target: `{v.get('target', '')}`, resolves: `{v.get('resolves_cause', '')}`, effort: `{v.get('effort', '')}`): "
                f"{v.get('action', '')} — **Pass/Fail**: {v.get('decision_criterion', v.get('pass_fail_criterion', ''))}"
            )
    lines.append("")

    lines.append("## 5. 后续实验建议 (Gap-Linked Follow-Up Experiments — Requires Confirmation)")
    for idx, f in enumerate(core.get("followup_experiments", []), 1):
        lines.append(
            f"- **{f.get('exp_id', f'F{idx:02d}')}** (gap: `{f.get('gap_ref', '')}`, requires_confirmation=`{f.get('requires_confirmation', True)}`): "
            f"{f.get('modification', '')} | window: {f.get('parameter_window', '')} | control: {f.get('control', '')} | replicates: {f.get('replicates', '')}"
        )
    lines.append("")

    lines.append("## 六类要素覆盖矩阵 (Six-Element Coverage)")
    six = core.get("six_elements", {})
    lines.append("| Element | Coverage |")
    lines.append("|---|---|")
    for k in SIX_ELEMENT_KEYS:
        lines.append(f"| `{k}` | {tsv_escape(six.get(k, ''))} |")
    lines.append("")

    lines.append("## 不确定性与源歧义 (Uncertainty & Verbatim Ambiguities)")
    for u in core.get("uncertainty", []):
        if isinstance(u, dict):
            lines.append(
                f"- `[{u.get('code', 'U_GENERAL')}]` ({u.get('category', '')}, `{u.get('source', '')}`): {u.get('detail', _fmt_md_value(u))}"
            )
        else:
            lines.append(f"- {u}")
    lines.append("")

    return "\n".join(lines)


def generate_diagnostic_plot(audit: Dict[str, Any], output_path: Path) -> Tuple[bool, str]:
    """Deterministically generate a 300-DPI diagnostic_overview.png from data_audit.json.

    Uses headless Agg backend and ASCII labels so zero font/display issues occur.
    Gracefully skips if matplotlib is unavailable or no numeric distributions exist.
    """
    traces = audit.get("traces", [])
    workbooks = audit.get("workbooks", [])
    tabular_files = audit.get("tabular_files", [])

    has_trace_data = len(traces) >= 2
    has_tabular_data = any(
        any(p.get("dtype") == "numeric" for p in tf.get("columns", {}).values())
        for tf in tabular_files
    )
    has_wb_num = any(
        any(bool(sdata.get("numeric_columns")) for sdata in wb.get("sheets", {}).values())
        for wb in workbooks
    )

    if not (has_trace_data or has_tabular_data or has_wb_num):
        return False, "skipped: no numeric trace or tabular distributions available"

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:
        return False, f"skipped: matplotlib unavailable ({exc})"

    scr = audit.get("anomaly_screening", {})
    cid = audit.get("case_id") or "Experimental Audit"

    if has_trace_data:
        fig, axes = plt.subplots(2, 2, figsize=(13, 9.5), dpi=300)
        fig.suptitle(f"Diagnostic Overview — {cid} (Ground-Truth Raw Audit)", fontsize=13, fontweight="bold")

        consensus_ids = {a["object_id"] for a in scr.get("consensus_anomalies", [])}
        borderline_ids = {a["object_id"] for a in scr.get("borderline_threshold_sensitive", [])}
        orphan_ids = {o["trace_id"] for o in audit.get("trace_join", {}).get("orphan_traces", [])}

        groups = sorted({t.get("group", "UNGROUPED") for t in traces})
        palette = ["#2563eb", "#059669", "#7c3aed", "#0891b2", "#4f46e5", "#65a30d"]
        g_color = {g: palette[i % len(palette)] for i, g in enumerate(groups)}

        # Panel A: Raw XY traces (normal muted vs anomalies highlighted)
        ax_a = axes[0, 0]
        sat_vals: Set[float] = set()
        for tr in traces:
            prev = tr.get("curve_preview", {})
            xs, ys = prev.get("x", []), prev.get("y", [])
            if not xs:
                continue
            tid = tr["trace_id"]
            grp = tr.get("group", "UNGROUPED")
            if tr.get("saturated"):
                ax_a.plot(xs, ys, color="#dc2626", lw=2.0, ls="--", label=f"{tid} (saturated)", zorder=5)
                if tr.get("saturation_value") is not None:
                    sat_vals.add(float(tr["saturation_value"]))
            elif tid in consensus_ids:
                ax_a.plot(xs, ys, color="#ea580c", lw=2.0, label=f"{tid} (consensus)", zorder=4)
            elif tid in borderline_ids:
                ax_a.plot(xs, ys, color="#d97706", lw=1.6, ls="-.", label=f"{tid} (borderline)", zorder=3)
            elif tid in orphan_ids:
                ax_a.plot(xs, ys, color="#9333ea", lw=1.6, ls=":", label=f"{tid} (orphan)", zorder=3)
            else:
                ax_a.plot(xs, ys, color=g_color.get(grp, "#64748b"), lw=0.8, alpha=0.35, zorder=1)

        for sv in sorted(sat_vals):
            ax_a.axhline(sv, color="#991b1b", lw=1.0, ls=":", alpha=0.8)
            ax_a.text(ax_a.get_xlim()[0], sv, f" Rail={sv:.1f}", va="bottom", ha="left", fontsize=8, color="#991b1b")
        ax_a.set_title("A. Raw Trace Overlay (Normal vs Flagged)", fontsize=10, fontweight="bold")
        ax_a.set_xlabel(traces[0].get("x_col", "X"))
        ax_a.set_ylabel(traces[0].get("y_col", "Y"))
        ax_a.grid(True, alpha=0.25)
        handles, labels = ax_a.get_legend_handles_labels()
        if handles:
            ax_a.legend(handles[:8], labels[:8], fontsize=7.5, loc="best", framealpha=0.85)

        # Panel B: Group peak distribution + reported summary markers
        ax_b = axes[0, 1]
        data_by_g = []
        pos_list = list(range(1, len(groups) + 1))
        for g in groups:
            vals = [t["peak_y_corr"] for t in traces if t.get("group") == g and t.get("join_status") != "orphan" and t.get("peak_y_corr") is not None]
            data_by_g.append(vals or [0.0])
        ax_b.boxplot(data_by_g, positions=pos_list, widths=0.45, showfliers=False)
        for idx_g, g in enumerate(groups, 1):
            for t in traces:
                if t.get("group") != g or t.get("peak_y_corr") is None:
                    continue
                tid = t["trace_id"]
                val = t["peak_y_corr"]
                if tid in consensus_ids:
                    ax_b.scatter([idx_g], [val], color="#dc2626", s=45, zorder=5)
                    ax_b.annotate(tid, (idx_g, val), xytext=(5, 3), textcoords="offset points", fontsize=7.5, color="#dc2626", fontweight="bold")
                elif tid in borderline_ids:
                    ax_b.scatter([idx_g], [val], color="#d97706", s=40, marker="^", zorder=4)
                    ax_b.annotate(tid, (idx_g, val), xytext=(5, 3), textcoords="offset points", fontsize=7.5, color="#b45309")
                elif tid in orphan_ids:
                    ax_b.scatter([idx_g], [val], color="#9333ea", s=40, marker="s", zorder=4)
                    ax_b.annotate(f"{tid}(orph)", (idx_g, val), xytext=(5, -8), textcoords="offset points", fontsize=7, color="#7e22ce")
                else:
                    ax_b.scatter([idx_g], [val], color=g_color[g], s=22, alpha=0.65, zorder=3)

        # Overlay Summary_Stats reported means if present
        discs = audit.get("workbook_discrepancies", [])
        rep_plotted = False
        for d in discs:
            grp = d.get("group")
            rmean = (d.get("reported") or {}).get("mean")
            if grp in groups and rmean is not None:
                gx = groups.index(grp) + 1
                ax_b.scatter(
                    [gx - 0.18],
                    [rmean],
                    color="#0f172a",
                    marker="D",
                    s=45,
                    zorder=6,
                    label="Workbook reported mean" if not rep_plotted else None,
                )
                rep_plotted = True
        if rep_plotted:
            ax_b.legend(fontsize=7.5, loc="best")
        ax_b.set_xticks(pos_list)
        ax_b.set_xticklabels(groups, fontsize=9)
        ax_b.set_title("B. Baseline-Corrected Peak Load by Group", fontsize=10, fontweight="bold")
        ax_b.set_ylabel("Peak Load (baseline-corrected)")
        ax_b.grid(True, axis="y", alpha=0.25)

        # Panel C: Initial Slope vs Peak Load scatter by Channel
        ax_c = axes[1, 0]
        channels = sorted({t.get("channel", "UNKNOWN") for t in traces})
        markers = ["o", "s", "^", "D", "v", "P"]
        ch_marker = {ch: markers[i % len(markers)] for i, ch in enumerate(channels)}
        plotted_ch: Set[str] = set()
        for t in traces:
            sl = t.get("initial_slope")
            pk = t.get("peak_y_corr")
            if sl is None or pk is None:
                continue
            grp = t.get("group", "UNGROUPED")
            ch = t.get("channel", "UNKNOWN")
            tid = t["trace_id"]
            lbl = f"{ch}" if ch not in plotted_ch else None
            plotted_ch.add(ch)
            edge = "#dc2626" if tid in consensus_ids else ("#d97706" if tid in borderline_ids else "#1e293b")
            lw = 1.6 if (tid in consensus_ids or tid in borderline_ids) else 0.5
            ax_c.scatter([sl], [pk], c=g_color[grp], marker=ch_marker[ch], s=42, edgecolors=edge, linewidths=lw, label=lbl, alpha=0.85)
            if tid in consensus_ids or tid in borderline_ids or tid in orphan_ids:
                ax_c.annotate(tid, (sl, pk), xytext=(4, 3), textcoords="offset points", fontsize=7.5)
        ax_c.set_title("C. Initial Slope vs Peak Load (Shape=Channel, Color=Group)", fontsize=10, fontweight="bold")
        ax_c.set_xlabel(f"Initial Slope (window {traces[0].get('slope_window', '')})")
        ax_c.set_ylabel("Peak Load (corrected)")
        ax_c.grid(True, alpha=0.25)
        ax_c.legend(title="Channel", fontsize=7.5, title_fontsize=8, loc="best")

        # Panel D: Dimensional anomaly & integrity counts
        ax_d = axes[1, 1]
        clust = scr.get("dimensional_clustering", {})
        cat_counts = clust.get("by_category", {})
        ch_counts = {k: v for k, v in clust.get("by_channel", {}).items() if k not in ("ALL", "UNKNOWN")}
        bat_counts = {k: v for k, v in clust.get("by_batch", {}).items() if k not in ("ALL", "UNKNOWN")}
        bar_labels: List[str] = []
        bar_vals: List[int] = []
        bar_cols: List[str] = []
        for k, v in sorted(cat_counts.items()):
            bar_labels.append(f"cat:{k[:14]}")
            bar_vals.append(int(v))
            bar_cols.append("#dc2626" if "consensus" in k else ("#d97706" if "border" in k else "#475569"))
        for k, v in sorted(bat_counts.items()):
            bar_labels.append(f"batch:{k}")
            bar_vals.append(int(v))
            bar_cols.append("#2563eb")
        for k, v in sorted(ch_counts.items()):
            bar_labels.append(f"ch:{k}")
            bar_vals.append(int(v))
            bar_cols.append("#059669")
        if bar_labels:
            y_pos = list(range(len(bar_labels)))
            ax_d.barh(y_pos, bar_vals, color=bar_cols, alpha=0.85)
            ax_d.set_yticks(y_pos)
            ax_d.set_yticklabels(bar_labels, fontsize=8)
            ax_d.invert_yaxis()
            for yp, val in zip(y_pos, bar_vals):
                ax_d.text(val + 0.08, yp, str(val), va="center", fontsize=8)
        else:
            ax_d.text(0.5, 0.5, "No anomalies flagged", ha="center", va="center", transform=ax_d.transAxes)
        ax_d.set_title("D. Anomaly & Integrity Clustering Counts", fontsize=10, fontweight="bold")
        ax_d.set_xlabel("Count")
        ax_d.grid(True, axis="x", alpha=0.25)

        fig.tight_layout(rect=[0, 0, 1, 0.96])
    else:
        # Tabular / Workbook distribution chart (1x2 panels)
        fig, axes = plt.subplots(1, 2, figsize=(12, 5.0), dpi=300)
        fig.suptitle(f"Diagnostic Overview — {cid} (Tabular/Workbook Audit)", fontsize=12, fontweight="bold")

        # Panel A: Numeric column medians + IQR bars across first available tabular or workbook source
        ax_a = axes[0]
        labels_a: List[str] = []
        medians_a: List[float] = []
        iqrs_a: List[float] = []
        if has_tabular_data:
            for tf in tabular_files:
                for col, prof in tf.get("columns", {}).items():
                    if prof.get("dtype") == "numeric" and prof.get("stats", {}).get("n", 0) > 0:
                        labels_a.append(f"{Path(tf['rel_path']).stem}:{col}"[:24])
                        medians_a.append(float(prof["stats"]["median"]))
                        iqrs_a.append(float(prof["stats"]["iqr"]))
        else:
            for wb in workbooks:
                for sname, sdata in wb.get("sheets", {}).items():
                    for col, st in sdata.get("numeric_columns", {}).items():
                        if st.get("n", 0) > 0:
                            labels_a.append(f"{sname}:{col}"[:24])
                            medians_a.append(float(st["median"]))
                            iqrs_a.append(float(st["iqr"]))
        labels_a, medians_a, iqrs_a = labels_a[:12], medians_a[:12], iqrs_a[:12]
        if labels_a:
            y_pos = list(range(len(labels_a)))
            ax_a.barh(y_pos, medians_a, xerr=[v / 2.0 for v in iqrs_a], color="#2563eb", alpha=0.8, capsize=3)
            ax_a.set_yticks(y_pos)
            ax_a.set_yticklabels(labels_a, fontsize=8)
            ax_a.invert_yaxis()
        ax_a.set_title("A. Audited Numeric Columns (Median ± IQR/2)", fontsize=10, fontweight="bold")
        ax_a.grid(True, axis="x", alpha=0.25)

        # Panel B: Anomaly & ambiguity counts
        ax_b = axes[1]
        cat_counts = scr.get("dimensional_clustering", {}).get("by_category", {})
        summary_bars = {
            "consensus": len(scr.get("consensus_anomalies", [])),
            "borderline": len(scr.get("borderline_threshold_sensitive", [])),
            "integrity": len(scr.get("integrity_and_discrepancies", [])),
            "ambiguities": len(audit.get("ambiguities", [])),
        }
        keys_b = list(summary_bars.keys())
        vals_b = [summary_bars[k] for k in keys_b]
        ax_b.bar(keys_b, vals_b, color=["#dc2626", "#d97706", "#475569", "#7c3aed"], alpha=0.85)
        for xi, val in enumerate(vals_b):
            ax_b.text(xi, val + 0.05, str(val), ha="center", va="bottom", fontsize=9)
        ax_b.set_title("B. Screening & Ambiguity Summary", fontsize=10, fontweight="bold")
        ax_b.set_ylabel("Count")
        ax_b.grid(True, axis="y", alpha=0.25)
        fig.tight_layout(rect=[0, 0, 1, 0.94])

    import io

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=300)
    plt.close(fig)
    atomic_write_bytes(output_path, buf.getvalue())
    return True, "generated:300dpi"


def verify_seal(output_dir: Path) -> int:
    """Independently verify result.json#core and every sibling deliverable SHA-256."""
    res_path = output_dir / "result.json"
    data, err = read_json_safe(res_path)
    if err or not isinstance(data, dict):
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "error_code": "E_SEAL_BROKEN",
                    "message": err or "result.json is not a JSON object",
                },
                ensure_ascii=False,
            )
        )
        return 2

    ver = data.get("verification")
    hashes = ver.get("verified_artifact_sha256") if isinstance(ver, dict) else None
    if not isinstance(hashes, dict) or "result.json#core" not in hashes:
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "error_code": "E_SEAL_BROKEN",
                    "message": "Missing verification.verified_artifact_sha256 or result.json#core hash.",
                },
                ensure_ascii=False,
            )
        )
        return 2

    mismatches: List[Dict[str, Any]] = []
    missing: List[str] = []

    # 1. Verify result.json#core (canonical JSON of result.json excluding "verification")
    core_copy = {k: v for k, v in data.items() if k != "verification"}
    actual_core_hash = sha256_bytes(canonical_json_bytes(core_copy))
    expected_core_hash = str(hashes["result.json#core"])
    if actual_core_hash != expected_core_hash:
        mismatches.append(
            {
                "artifact": "result.json#core",
                "expected": expected_core_hash,
                "actual": actual_core_hash,
            }
        )

    # 2. Verify every sibling file hash on disk
    for rel_name, expected_sha in sorted(hashes.items()):
        if rel_name == "result.json#core":
            continue
        safe_path = is_safe_relative_output_path(rel_name, output_dir)
        if safe_path is None:
            mismatches.append({"artifact": rel_name, "error": "unsafe_path"})
            continue
        if not safe_path.is_file():
            missing.append(rel_name)
            continue
        actual_sha = sha256_file(safe_path)
        if actual_sha != str(expected_sha):
            mismatches.append(
                {
                    "artifact": rel_name,
                    "expected": str(expected_sha),
                    "actual": actual_sha,
                }
            )

    if mismatches or missing:
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "error_code": "E_SEAL_BROKEN",
                    "mismatches": mismatches,
                    "missing": missing,
                },
                ensure_ascii=False,
            )
        )
        return 2

    print(
        json.dumps(
            {
                "status": "SEAL_INTACT",
                "case_id": data.get("case_id"),
                "verified_entries": len(hashes),
                "artifacts": sorted(hashes.keys()),
            },
            ensure_ascii=False,
        )
    )
    return 0


def run_finalize(input_dir: Path, work_dir: Path, output_dir: Path) -> int:
    if not input_dir.is_dir():
        print(json.dumps({"status": "INPUT_ERROR", "error": f"Input directory missing: {input_dir}"}))
        return 3

    audit, audit_err = read_json_safe(work_dir / "data_audit.json")
    if audit_err or not isinstance(audit, dict):
        print(json.dumps({"status": "INPUT_ERROR", "error": audit_err or "Invalid data_audit.json"}))
        return 3

    draft, draft_err = read_json_safe(work_dir / "interpretation_draft.json")
    if draft_err or not isinstance(draft, dict):
        print(json.dumps({"status": "INPUT_ERROR", "error": draft_err or "Invalid interpretation_draft.json"}))
        return 3

    case_data, _ = read_json_safe(input_dir / "case.json")
    if not isinstance(case_data, dict):
        case_data = {}

    raw_inventory = _walk_raw_inventory(input_dir)
    if not raw_inventory:
        print(json.dumps({"status": "INPUT_ERROR", "error": f"Input directory is empty: {input_dir}"}))
        return 3

    output_dir.mkdir(parents=True, exist_ok=True)
    errors, checks_passed, meta = verify_draft(draft, audit, case_data, raw_inventory, output_dir)
    core = assemble_result_core(draft, meta, audit, meta["contract"], errors)

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    audit_report: Dict[str, Any] = {
        "status": "PASS" if not errors else "FAIL",
        "verified_at": now_iso,
        "case_id": meta["case_id"],
        "contract_shape": meta["contract"].get("shape"),
        "checks_passed": checks_passed,
        "error_count": len(errors),
        "errors": errors,
        "counts": {
            "input_files": len(raw_inventory),
            "trends": len(core.get("trends", [])),
            "anomalies": len(core.get("anomalies", [])),
            "causes": len(core.get("causes", [])),
            "verification_steps": len(core.get("verification_steps", [])),
            "followup_experiments": len(core.get("followup_experiments", [])),
            "sources": len(core.get("sources", [])),
            "uncertainty": len(core.get("uncertainty", [])),
        },
        "diagnostic_plot": None,
    }

    if errors:
        atomic_write_json(work_dir / "audit_report.json", audit_report)
        print(json.dumps(sanitize_for_json(audit_report), ensure_ascii=False))
        return 2

    # --- Export all sibling deliverables atomically BEFORE sealing result.json ---
    exported_files: List[str] = []

    # 1. Markdown report
    report_md = render_interpretation_report(core, audit)
    atomic_write_text(output_dir / "interpretation_report.md", report_md)
    exported_files.append("interpretation_report.md")

    # 2–6. Five TSV tables
    exported_files.extend(export_tsv_tables(core, output_dir))

    # 7. Optional 300-DPI diagnostic chart
    plot_ok, plot_note = generate_diagnostic_plot(audit, output_dir / "diagnostic_overview.png")
    audit_report["diagnostic_plot"] = plot_note
    if plot_ok:
        exported_files.append("diagnostic_overview.png")

    # Extra files requested by multi_file_bundle contract
    extra_files = draft.get("extra_files")
    if isinstance(extra_files, dict):
        for rel_name, content in extra_files.items():
            safe_p = is_safe_relative_output_path(str(rel_name), output_dir)
            if safe_p is None or rel_name == "result.json":
                continue
            if isinstance(content, (dict, list)):
                atomic_write_json(safe_p, content)
            else:
                atomic_write_text(safe_p, str(content))
            if rel_name not in exported_files:
                exported_files.append(rel_name)

    # 8. Write audit_report.json to BOTH work_dir and output_dir
    audit_report["exported_siblings"] = sorted(exported_files)
    atomic_write_json(work_dir / "audit_report.json", audit_report)
    atomic_write_json(output_dir / "audit_report.json", audit_report)
    exported_files.append("audit_report.json")

    # 9. Compute acyclic SHA-256 hashes of every sibling file + result.json#core, then write result.json LAST
    core["artifacts"] = sorted(set(exported_files + ["result.json"]))
    verified_hashes: Dict[str, str] = {}
    for rel_name in sorted(set(exported_files)):
        verified_hashes[rel_name] = sha256_file(output_dir / rel_name)
    verified_hashes["result.json#core"] = sha256_bytes(canonical_json_bytes(core))

    final_result = dict(core)
    final_result["verification"] = {
        "status": "PASS",
        "sealed_at": now_iso,
        "verifier": "exp_finalize.py",
        "checks_passed": checks_passed,
        "diagnostic_plot": plot_note,
        "verified_artifact_sha256": verified_hashes,
    }
    atomic_write_json(output_dir / "result.json", final_result)

    summary = {
        "status": "PASS",
        "case_id": meta["case_id"],
        "output_dir": str(output_dir),
        "deliverables": sorted(set(exported_files + ["result.json"])),
        "diagnostic_plot": plot_note,
        "sealed_entries": len(verified_hashes),
    }
    print(json.dumps(sanitize_for_json(summary), ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 3 verification gate, multi-format exporter & SHA-256 sealer.")
    parser.add_argument("--input", help="Path to /input directory")
    parser.add_argument("--work", help="Path to /app/work directory")
    parser.add_argument("--output", required=True, help="Path to /app/output directory")
    parser.add_argument("--verify-seal", action="store_true", help="Verify SHA-256 seal integrity of /app/output/")
    args = parser.parse_args()

    if args.verify_seal:
        return verify_seal(Path(args.output))

    if not args.input or not args.work:
        print(json.dumps({"status": "INPUT_ERROR", "error": "--input and --work are required unless --verify-seal is set"}))
        return 3

    return run_finalize(Path(args.input), Path(args.work), Path(args.output))


if __name__ == "__main__":
    sys.exit(main())
