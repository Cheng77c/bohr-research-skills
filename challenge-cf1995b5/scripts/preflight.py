#!/usr/bin/env python3
"""Stage 1 of the experiment-plan Skill: deterministic pre-flight.

What it does, in order, and nothing else:
  1. Probes the environment (interpreter, writable dirs, optional CLI tools).
  2. Reads the case contract (default ``/input/case.json``) with a documented
     fallback chain; it never halts because the contract is absent.
  3. Inventories every regular file the case references plus everything under
     the input root: relative path, bytes, SHA-256, sniffed kind, readability.
  4. Writes a paste-ready ``plan_skeleton.json`` with case_id, the
     ``output_contract`` keys and the six mandatory plan elements pre-slotted.
  5. Writes an early honest partial ``result.json`` so that a crash in any
     later stage still leaves a truthful deliverable behind.

Pure standard library. Never writes inside the input tree. Never network.
Always exits 0: the verdict lives in ``<work>/preflight.json``.

Usage:
    python3 scripts/preflight.py [--case /input/case.json]
                                 [--input-root /input]
                                 [--work /app/work] [--out /app/output]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import time

sys.dont_write_bytecode = True

SKILL_DIR = os.environ.get("SKILL_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

try:
    from contract_utils import parse_contract  # noqa: E402
except ImportError:
    parse_contract = None

# Documented fallback used only when no output_contract can be read from the
# case. Mirrors templates/plan_skeleton.json and is reported as a fallback.
FALLBACK_OUTPUT_CONTRACT = {
    "plan": {"type": "path", "required": True, "value": "plan.md"},
    "result": {"type": "path", "required": True, "value": "result.json"},
}

SIX_ELEMENTS = [
    ("hypothesis_and_variables", "假设与变量"),
    ("controls", "对照组"),
    ("equipment_and_materials", "设备材料"),
    ("time_and_cost", "时间成本"),
    ("parameter_ranges", "参数范围"),
    ("risks_and_exceptions", "风险和异常"),
]

OPTIONAL_TOOLS = ["pdftotext", "pdftoppm", "python3", "tesseract", "soffice"]

TEXT_EXT = {".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".xml"}


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(262144), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def sniff_kind(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
    except OSError:
        return "unreadable"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG") or head[:3] == b"\xff\xd8\xff":
        return "image"
    if head.startswith(b"PK\x03\x04"):
        return "zip-container"
    if b"\x00" in head:
        return "binary"
    if ext in TEXT_EXT:
        return "text" + ext
    return "text"


def load_json(path):
    """Return (data, note). Never raises."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), "read"
    except FileNotFoundError:
        return None, "missing"
    except UnicodeDecodeError as exc:
        return None, "not-utf8: %s" % exc.__class__.__name__
    except json.JSONDecodeError as exc:
        return None, "invalid-json: line %d col %d" % (exc.lineno, exc.colno)
    except OSError as exc:
        return None, "oserror: %s" % exc.__class__.__name__


def resolve_case(case_path, input_root):
    """Fallback chain for the case contract. Documented in README.md section 3."""
    trail = []
    data, note = load_json(case_path)
    trail.append({"candidate": case_path, "outcome": note})
    if isinstance(data, dict):
        return data, trail, "case_file"
    # Fallback 1: any *.json directly under the input root that carries a
    # case_id or an output_contract.
    if os.path.isdir(input_root):
        for name in sorted(os.listdir(input_root)):
            if not name.lower().endswith(".json"):
                continue
            cand = os.path.join(input_root, name)
            if os.path.abspath(cand) == os.path.abspath(case_path):
                continue
            alt, alt_note = load_json(cand)
            trail.append({"candidate": cand, "outcome": alt_note})
            if isinstance(alt, dict) and (
                "output_contract" in alt or "case_id" in alt
            ):
                return alt, trail, "sibling_json_fallback"
    # Fallback 2: contractless mode.
    trail.append({"candidate": "<fallback output_contract>", "outcome": "used"})
    return {}, trail, "fallback_contract"


def walk_inputs(input_root, limit=400):
    rows = []
    if not os.path.isdir(input_root):
        return rows
    for dirpath, dirnames, filenames in os.walk(input_root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                rows.append({"path": os.path.relpath(full, input_root),
                             "kind": "symlink", "readable": False})
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                size = None
            rows.append({
                "path": os.path.relpath(full, input_root),
                "bytes": size,
                "sha256": sha256_file(full),
                "kind": sniff_kind(full),
                "readable": os.access(full, os.R_OK),
            })
            if len(rows) >= limit:
                return rows
    return rows


def declared_inputs(case, input_root, inventory):
    """Cross-check case-declared input_files against what is really there."""
    have = {r["path"]: r for r in inventory}
    out = []
    for entry in case.get("input_files") or []:
        if isinstance(entry, str):
            entry = {"path": entry}
        if not isinstance(entry, dict):
            continue
        p = entry.get("path") or ""
        # The case declares platform-absolute paths (/input/x). When the input
        # root is elsewhere (local rehearsal), fall back to a basename match so
        # the cross-check still works instead of reporting everything absent.
        cands = []
        if os.path.isabs(p):
            rel = os.path.relpath(p, input_root)
            cands = [rel, p.lstrip("/"), os.path.basename(p)]
            for prefix in ("input/", "app/input/"):
                if p.lstrip("/").startswith(prefix):
                    cands.append(p.lstrip("/")[len(prefix):])
        else:
            rel = p
            cands = [p, os.path.basename(p)]
        found = None
        for c in cands:
            if c in have:
                found, rel = have[c], c
                break
        if found is None and os.path.isabs(p):
            # Report the name, not a ../../.. walk out of the input root.
            rel = os.path.basename(p)
        row = {"declared_path": p, "rel": rel}
        if found is None:
            row["status"] = "declared_but_absent"
        else:
            row["status"] = "present"
            row["bytes_actual"] = found.get("bytes")
            row["sha256_actual"] = found.get("sha256")
            if entry.get("sha256") and found.get("sha256"):
                row["sha256_matches_declared"] = (
                    entry["sha256"].lower() == found["sha256"].lower()
                )
            if entry.get("bytes") is not None and found.get("bytes") is not None:
                row["bytes_matches_declared"] = (
                    int(entry["bytes"]) == int(found["bytes"])
                )
        out.append(row)
    return out


def probe_env(work, out):
    report = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cwd": os.getcwd(),
        "skill_dir": SKILL_DIR,
        "skill_dir_from_env": bool(os.environ.get("SKILL_DIR")),
        "tools": {t: (shutil.which(t) or "absent") for t in OPTIONAL_TOOLS},
        "writable": {},
    }
    for label, path in (("work", work), ("out", out)):
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, ".preflight_write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            report["writable"][label] = True
        except OSError as exc:
            report["writable"][label] = "no: %s" % exc.__class__.__name__
    return report


def contract_keys(case):
    if not isinstance(case, dict):
        return FALLBACK_OUTPUT_CONTRACT, "fallback"
    oc = case.get("output_contract")
    if oc is None or oc == {} or oc == []:
        return FALLBACK_OUTPUT_CONTRACT, "fallback"
    if isinstance(oc, dict) and not isinstance(oc.get("required_fields"), list):
        norm = {}
        for key, spec in oc.items():
            if not isinstance(key, str) or not key or key.startswith("_"):
                continue
            if isinstance(spec, dict) and spec.get("type") == "path":
                norm[key] = spec
            elif isinstance(spec, str) and spec.strip():
                vs = spec.strip()
                if "/" in vs or vs.lower().endswith(
                    (".json", ".md", ".txt", ".csv", ".tsv", ".png", ".svg", ".pdf")
                ):
                    norm[key] = {"type": "path", "required": True, "value": vs}
                else:
                    norm[key] = {"type": "string", "required": True}
            elif isinstance(spec, dict):
                pv = spec.get("path") or spec.get("filename") or spec.get("file")
                if isinstance(pv, str) and pv.strip():
                    norm[key] = {
                        "type": "path",
                        "required": spec.get("required", True),
                        "value": pv.strip(),
                    }
                else:
                    norm[key] = spec
            else:
                norm[key] = {}
        return (norm, "case") if norm else (FALLBACK_OUTPUT_CONTRACT, "fallback")
    if parse_contract is not None:
        parsed = parse_contract(case, default_fields=tuple(FALLBACK_OUTPUT_CONTRACT.keys()))
        if parsed["source"].endswith("fallback"):
            return FALLBACK_OUTPUT_CONTRACT, "fallback"
        norm = {key: FALLBACK_OUTPUT_CONTRACT.get(key, {}) for key in parsed["fields"]}
        for key, target in parsed["file_targets"].items():
            norm[key] = {"type": "path", "required": True, "value": target}
        return (norm, "case") if norm else (FALLBACK_OUTPUT_CONTRACT, "fallback")
    if isinstance(oc, dict) and isinstance(oc.get("required_fields"), list):
        oc = oc["required_fields"]
    if isinstance(oc, list):
        oc = {key: FALLBACK_OUTPUT_CONTRACT.get(key, {}) for key in oc
              if isinstance(key, str) and key}
    if isinstance(oc, dict) and oc:
        return oc, "case"
    return FALLBACK_OUTPUT_CONTRACT, "fallback"


def build_skeleton(case, oc, oc_source, inventory):
    case_id = case.get("case_id")
    locators = [r["path"] for r in inventory if r.get("readable")][:12]
    skel = {
        "_instructions": (
            "Replace every <...> with your own content. Delete nothing. "
            "A value you cannot derive from the input files goes in "
            "\"unknowns\" with a recovery_request — never a typical "
            "laboratory default."
        ),
        "case_id": case_id or "<copy case_id verbatim from the case file; "
                              "if the case has none, set status=partial>",
        "plan_version": "v1",
        "output_contract_keys": sorted(oc.keys()),
        "output_contract_source": oc_source,
        "objective_verbatim": "<quote the objective exactly as the task states it>",
        "research_question": {
            "question": "<one falsifiable question>",
            "hypothesis": "<H1, stated so that a measurement can refute it>",
            "null_hypothesis": "<H0>",
            "falsification": "<the observation that would refute H1>",
            "time_window": "<from the case, or unknowns>",
        },
        "variables": [{
            "id": "iv1", "role": "independent",
            "name": "<name>", "operational_definition": "<how it is set>",
            "measurement": "<instrument/method>", "unit": "<unit>",
            "range": {"min": None, "max": None},
            "source": "<file#locator | assumption | unknown>",
        }, {
            "id": "dv1", "role": "dependent",
            "name": "<name>", "operational_definition": "<how it is read>",
            "measurement": "<instrument/method>", "unit": "<unit>",
            "range": None,
            "source": "<file#locator | assumption | unknown>",
        }],
        "controls": [{
            "id": "c1", "type": "<blank|negative|positive|vehicle|dose_gradient|historical>",
            "confounder_addressed": "<which confounder this removes>",
            "held_constant": ["<variable ids held constant>"],
            "differs_in": "iv1",
            "source": "<file#locator | assumption | unknown>",
        }],
        "steps": [{
            "id": "s1", "title": "<short title>", "action": "<what the operator does>",
            "requires": [], "consumes": [], "produces": [],
            "duration_min": None, "parallel_group": None,
            "device_id": None, "params": [], "readout": None,
        }],
        "parameters": [{
            "id": "p1", "name": "<parameter>", "value": None, "unit": "<unit>",
            "allowed": None,
            "basis": "<case_locator|device_manual|pilot|literature|assumption|unknown>",
            "source": "<file#locator>", "device_id": None,
        }],
        "resources": {
            "devices": [{"id": "d1", "model": "<model>", "range": None,
                         "booking_window": None, "source": "<locator>"}],
            "materials": [{"id": "m1", "name": "<name>", "spec": "<spec>",
                           "qty": None, "unit": "<unit>", "unit_price": None,
                           "currency": None, "lead_time_days": None,
                           "prepared_by_step": None, "source": "<locator>"}],
            "budget": {"limit": None, "currency": None, "source": "<locator>"},
        },
        "schedule": {"time_window_days": None, "working_hours_per_day": None,
                     "sample_count": None, "replicates": None,
                     "source": "<locator>"},
        "decision_rules": [{"endpoint": "dv1", "threshold": None,
                            "comparator": "<gt|lt|ge|le|eq|qualitative>",
                            "action_if_met": "<action>",
                            "action_if_not": "<action>"}],
        "risks": [{"failure_mode": "<contamination|no_signal|low_repeatability|"
                                   "sample_shortage|device_unavailable|...>",
                   "detection": "<what you observe>", "criterion": "<numeric or categorical trip point>",
                   "stop_point": "<when to stop>", "fallback": "<alternative path>",
                   "owner": "<role, not a person's name>"}],
        "constraint_conflicts": [],
        "evidence": [{"claim": "<claim>", "locator": "<file#page/section/table>",
                      "kind": "<fact|inference|assumption|unknown>",
                      "quote": "<short verbatim span if available>"}],
        "confirmation_items": [{"item": "<safety/ethics/booking/expert decision>",
                                "why": "<why it is not yet a fact>",
                                "owner": "<role>"}],
        "unknowns": [{"field": "<json pointer or field name>",
                      "why": "<why it is not derivable from the input>",
                      "recovery_request": "<the exact question or file needed>"}],
        "change_record": [],
        "_available_locators": locators,
    }
    return skel


def early_partial_result(case, oc, oc_source, inventory, trail, env):
    case_id = case.get("case_id")
    return {
        "case_id": case_id if case_id else "NOT_REPORTED",
        "status": "partial",
        "stage": "preflight_only",
        "limits": [
            "This file was written by scripts/preflight.py before any plan "
            "existed. It records the inputs actually read, not an experimental "
            "plan. If it is still the final result.json, the run stopped "
            "before stage 2 and no plan was produced.",
        ],
        "output_contract_keys": sorted(oc.keys()),
        "output_contract_source": oc_source,
        "input_summary": {
            "case_resolution_trail": trail,
            "files_seen": len(inventory),
            "files_readable": sum(1 for r in inventory if r.get("readable")),
        },
        "sources": [{"path": r["path"], "sha256": r.get("sha256"),
                     "kind": r.get("kind"), "access": "readable"
                     if r.get("readable") else "unreadable"}
                    for r in inventory],
        "uncertainty": {
            "confidence": "not_verifiable",
            "missing": ["experimental plan not generated yet"],
        },
        "confirmation_items": [],
        "change_record": [{"stage": "preflight", "wrote": "early partial result.json",
                           "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}],
        "environment": env,
    }


def render_brief_md(brief):
    L = []
    A = L.append
    A("# Pre-flight brief (deterministic; no model judgement in this file)")
    A("")
    A("case_id: `%s`  |  contract source: `%s`  |  resolution: `%s`"
      % (brief["case_id"] or "NOT_REPORTED", brief["output_contract_source"],
         brief["case_resolution"]))
    A("")
    A("## 1. Required output keys")
    for k in brief["output_contract_keys"]:
        spec = brief["output_contract"][k]
        A("- `%s` -> %s" % (k, json.dumps(spec, ensure_ascii=False)))
    A("")
    A("## 2. Input files actually on disk")
    A("| path | bytes | kind | sha256[:12] | readable |")
    A("|-|-|-|-|-|")
    for r in brief["inventory"]:
        A("| `%s` | %s | %s | `%s` | %s |" % (
            r["path"], r.get("bytes"), r.get("kind"),
            (r.get("sha256") or "-")[:12], r.get("readable")))
    if brief["declared_inputs"]:
        A("")
        A("## 3. Case-declared inputs vs disk")
        for r in brief["declared_inputs"]:
            A("- `%s`: %s%s" % (
                r["rel"], r["status"],
                "" if r.get("sha256_matches_declared") is None
                else " (sha256 match=%s)" % r["sha256_matches_declared"]))
    A("")
    A("## 4. Environment probe")
    A("python %s; work writable=%s; output writable=%s" % (
        brief["environment"]["python"], brief["environment"]["writable"].get("work"),
        brief["environment"]["writable"].get("out")))
    A("tools: %s" % ", ".join(
        "%s=%s" % (k, "yes" if v != "absent" else "no")
        for k, v in brief["environment"]["tools"].items()))
    A("")
    A("## 5. Six mandatory plan elements")
    for key, zh in SIX_ELEMENTS:
        A("- `%s` (%s)" % (key, zh))
    A("")
    A("## 6. Next action")
    A("Open `plan_skeleton.json` in this directory, copy it to `plan.json`, and")
    A("replace every `<...>`. Then run `scripts/check_plan.py`. Do NOT open the")
    A("scripts: SKILL.md is the complete contract.")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--case", default="/input/case.json",
                    help="case contract path (default /input/case.json)")
    ap.add_argument("--input-root", default=None,
                    help="input tree root (default: dirname of --case)")
    ap.add_argument("--work", default="/app/work", help="scratch dir")
    ap.add_argument("--out", default="/app/output", help="deliverable dir")
    args = ap.parse_args(argv)

    input_root = args.input_root or os.path.dirname(os.path.abspath(args.case)) or "/input"
    env = probe_env(args.work, args.out)
    case, trail, resolution = resolve_case(args.case, input_root)
    oc, oc_source = contract_keys(case)
    inventory = walk_inputs(input_root)
    decl = declared_inputs(case, input_root, inventory)

    brief = {
        "stage": "preflight",
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "case_id": case.get("case_id"),
        "case_resolution": resolution,
        "case_resolution_trail": trail,
        "task_file": case.get("task_file"),
        "output_contract": oc,
        "output_contract_source": oc_source,
        "output_contract_keys": sorted(oc.keys()),
        "output_root": case.get("output_root") or args.out,
        "inventory": inventory,
        "declared_inputs": decl,
        "six_elements": [k for k, _ in SIX_ELEMENTS],
        "environment": env,
        "notes": [],
    }
    if resolution == "fallback_contract":
        brief["notes"].append(
            "No readable case contract. Using the documented fallback "
            "output_contract; result.json must record status=partial and say so.")
    if any(r["status"] == "declared_but_absent" for r in decl):
        brief["notes"].append(
            "The case declares input files that are not on disk. Treat their "
            "content as unknown; do not reconstruct it from the file name.")
    if any(r.get("sha256_matches_declared") is False for r in decl):
        brief["notes"].append(
            "At least one input file's SHA-256 differs from the case "
            "declaration. Record this in uncertainty.")

    os.makedirs(args.work, exist_ok=True)
    with open(os.path.join(args.work, "preflight.json"), "w", encoding="utf-8") as fh:
        json.dump(brief, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.work, "brief.md"), "w", encoding="utf-8") as fh:
        fh.write(render_brief_md(brief))
    skel = build_skeleton(case, oc, oc_source, inventory)
    with open(os.path.join(args.work, "plan_skeleton.json"), "w", encoding="utf-8") as fh:
        json.dump(skel, fh, ensure_ascii=False, indent=2)
    try:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(early_partial_result(case, oc, oc_source, inventory, trail, env),
                      fh, ensure_ascii=False, indent=2)
        wrote_early = True
    except OSError:
        wrote_early = False

    print("PREFLIGHT ok  case_id=%s  contract=%s(%s)  input_files=%d  "
          "early_partial_result=%s" % (
              brief["case_id"] or "NOT_REPORTED", ",".join(brief["output_contract_keys"]),
              oc_source, len(inventory), wrote_early))
    for n in brief["notes"]:
        print("NOTE: %s" % n)
    print("WROTE %s/preflight.json %s/brief.md %s/plan_skeleton.json"
          % (args.work, args.work, args.work))
    print("NEXT  copy plan_skeleton.json -> plan.json, fill every <...>, then "
          "run scripts/check_plan.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({"stage": "preflight", "status": "failed",
                          "error": "%s: %s" % (exc.__class__.__name__, exc)},
                         ensure_ascii=False))
        sys.exit(0)
