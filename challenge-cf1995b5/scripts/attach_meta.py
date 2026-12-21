#!/usr/bin/env python3
"""Reusable pure-stdlib post-processor for Bohrium skill packages.

Generates next to result.json:
  - inventory.tsv         (path, type, bytes, sha256_16, mtime_utc, mode, depth, duplicate_of, version_chain, source)
  - repro_manifest.json   (engine_cmd, python, input_digest, full sha256 per input & output file)
And enriches result.json non-destructively with:
  - metadata_coverage (6 dimensions + honest `missing`)
  - inventory / repro_manifest / input_digest
  - run_state (中文状态) + handover / can_take_over_at pointing to real `gaps` keys

Never invents provenance (`not_recorded` when absent), never rewrites engine verdicts,
never creates a fake result.json, never modifies sealed sibling artifacts, and always
exits 0 with structured JSON summary.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

VER_TOKENS = re.compile(
    r"(?:[_\-\s]?(?:v|ver|version|rev|r|final|draft|copy|副本|终版|修改)(\d{0,3})"
    r"|\((\d{1,2})\)|(20\d{2})[-_]?(\d{2})[-_]?(\d{2})?)",
    re.I,
)
SKIP_NAMES = ("output-contract", "instruction", "skill.md", "readme", "manifest.json", "case.json")
STATE_MAP = {
    "complete": "成功",
    "completed": "成功",
    "done": "成功",
    "answered": "成功",
    "spec_ready": "成功",
    "pass": "成功",
    "partial": "部分完成",
    "needs_translation": "部分完成",
    "no_translation_input": "部分完成",
    "blocked": "部分完成",
    "insufficient_evidence": "无法判断",
    "unknown": "无法判断",
    "undetermined": "无法判断",
    "input_error": "拒答",
    "failed": "拒答",
    "refused": "拒答",
}


def sha256_file(p: Path, limit: int = 64) -> str:
    h = hashlib.sha256()
    try:
        with p.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()[:limit]
    except OSError:
        return "-"


def mode_str(p: Path) -> str:
    try:
        m = p.stat().st_mode
    except OSError:
        return "?"
    return (
        ("r" if m & stat.S_IRUSR else "-")
        + ("w" if m & stat.S_IWUSR else "-")
        + ("x" if m & stat.S_IXUSR else "-")
    )


def version_stem(name: str) -> str:
    stem = Path(name).stem
    cleaned = VER_TOKENS.sub("", stem) or stem
    return cleaned.strip(" _-.").lower()


def _source_hints(inp: Path) -> dict[str, str]:
    hints: dict[str, str] = {}
    cj = inp / "case.json"
    if not cj.is_file():
        return hints
    try:
        data = json.loads(cj.read_text(encoding="utf-8"))
    except Exception:
        return hints
    if not isinstance(data, dict):
        return hints
    for key in ("sources", "files", "metadata"):
        v = data.get(key)
        if isinstance(v, dict):
            for name, src in v.items():
                hints[str((inp / str(name)).resolve())] = str(src)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and item.get("path"):
                    hints[str((inp / str(item["path"])).resolve())] = str(
                        item.get("source") or item.get("url") or "declared_file"
                    )
    return hints


def _source_of(p: Path, hints: dict[str, str]) -> str:
    rel = hints.get(str(p.resolve()))
    if rel:
        return rel
    n = p.name.lower()
    if "download" in n:
        return "downloaded_file"
    if "export" in n:
        return "exported_file"
    if "scan" in n or "ocr" in n:
        return "scanned_document"
    return "not_recorded"


def _derive_gaps(payload: dict) -> list[str]:
    existing = payload.get("gaps")
    if isinstance(existing, list) and existing:
        return [str(x) for x in existing]
    gaps: list[str] = []
    val = payload.get("validation")
    if isinstance(val, dict):
        for x in (val.get("must_fix_failed") or []):
            gaps.append(f"must_fix:{x}")
        for x in (val.get("must_disclose_flagged") or []):
            gaps.append(f"must_disclose:{x}")
    for u in (payload.get("unknowns") or []):
        if isinstance(u, dict) and u.get("field"):
            gaps.append(f"unknown:{u['field']}")
    if not gaps:
        for lim in (payload.get("limits") or [])[:3]:
            if isinstance(lim, str) and lim.strip():
                gaps.append(lim.strip()[:120])
    return gaps


def build_inventory(inp: Path) -> list[dict]:
    if not inp.exists() or not inp.is_dir():
        return []
    hints = _source_hints(inp)
    rows: list[dict] = []
    for p in sorted(inp.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        low = p.name.lower()
        if any(k in low for k in SKIP_NAMES):
            continue
        try:
            st = p.stat()
            size = st.st_size
            mtime = dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except OSError:
            size, mtime = 0, "-"
        digest_full = sha256_file(p, 64) if size <= (64 << 20) else "-"
        rel = p.relative_to(inp)
        rows.append(
            {
                "path": rel.as_posix(),
                "type": p.suffix.lower() or "no_ext",
                "bytes": size,
                "sha256": digest_full[:16] if digest_full != "-" else "-",
                "sha256_full": digest_full,
                "mtime": mtime,
                "mode": mode_str(p),
                "depth": len(rel.parts) - 1,
                "source": _source_of(p, hints),
                "version_stem": version_stem(p.name),
            }
        )
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r["sha256_full"] != "-":
            groups.setdefault(r["sha256_full"], []).append(i)
    for idxs in groups.values():
        keep = min(idxs, key=lambda i: rows[i]["path"]) if len(idxs) > 1 else idxs[0]
        for i in idxs:
            rows[i]["duplicate_of"] = "" if i == keep else rows[keep]["path"]
    chains: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        chains.setdefault(r["version_stem"], []).append(i)
    for stem, idxs in chains.items():
        if len(idxs) > 1:
            for rank, i in enumerate(sorted(idxs, key=lambda idx: rows[idx]["mtime"]), 1):
                rows[i]["version_chain"] = f"{stem}#v{rank}"
        else:
            rows[idxs[0]]["version_chain"] = ""
    return rows


def summarize_dimensions(rows: list[dict]) -> dict:
    types = sorted({r["type"] for r in rows})
    dups = [r for r in rows if r.get("duplicate_of")]
    versions = sorted({r["version_chain"].split("#")[0] for r in rows if r.get("version_chain")})
    depths = sorted({r["depth"] for r in rows})
    unreadable = [r["path"] for r in rows if not r["mode"].startswith("r")]
    no_source = [r["path"] for r in rows if r["source"] == "not_recorded"]
    missing = []
    if not rows:
        missing.append("输入目录无可盘点文件")
    if not dups:
        missing.append("没有重复文件")
    if not versions:
        missing.append("没有版本链")
    if no_source:
        missing.append(f"来源字段未记录（{len(no_source)} 个文件）")
    return {
        "file_types": {"count": len(types), "values": types[:20]},
        "metadata_fields": {
            "available": [
                "path", "type", "bytes", "sha256", "mtime", "mode",
                "depth", "duplicate_of", "version_chain", "source",
            ],
            "count": 10,
        },
        "directory_levels": {"count": len(depths), "max_depth": max(depths) if depths else 0},
        "duplicate_files": {"groups": len({r["duplicate_of"] for r in dups}), "entries": len(dups)},
        "version_differences": {"chains": len(versions), "values": versions[:12]},
        "permissions_and_source": {
            "unreadable": unreadable,
            "source_not_recorded": no_source[:15],
            "source_not_recorded_count": len(no_source),
        },
        "missing": missing,
    }


def write_tsv(path: Path, rows: list[dict]) -> None:
    cols = ["path", "type", "bytes", "sha256", "mtime", "mode", "depth", "duplicate_of", "version_chain", "source"]
    with path.open("w", encoding="utf-8") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            fh.write("\t".join(str(r.get(c, "")).replace("\t", " ").replace("\n", " ") for c in cols) + "\n")


def attach(inp: Path, out: Path, engine_cmd: str = "") -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rows = build_inventory(inp)
    write_tsv(out / "inventory.tsv", rows)
    dims = summarize_dimensions(rows)
    dims["files"] = len(rows)

    input_digest = hashlib.sha256(
        "\n".join(sorted(f"{r['path']}:{r['sha256_full']}" for r in rows)).encode("utf-8")
    ).hexdigest()[:16]

    res_path = out / "result.json"
    info: dict = {"inventory": "inventory.tsv", "repro_manifest": "repro_manifest.json", "input_digest": input_digest}
    if res_path.is_file():
        try:
            payload = json.loads(res_path.read_text(encoding="utf-8"))
        except Exception as exc:
            payload = None
            info["result_json_error"] = f"{type(exc).__name__}: {exc}"
        if isinstance(payload, dict):
            raw_status = payload.get("status")
            if isinstance(raw_status, dict):
                st = str(raw_status.get("code") or raw_status.get("state") or "").lower()
            else:
                st = str(raw_status or "").lower()
            payload.setdefault("run_state", STATE_MAP.get(st, "部分完成"))
            derived_gaps = _derive_gaps(payload)
            payload["gaps"] = derived_gaps
            if payload["run_state"] != "成功":
                reason = (derived_gaps or payload.get("uncertainties") or payload.get("errors") or ["见 result.json"])[:5]
                payload.setdefault("run_state_reason", reason)
                payload.setdefault("handover", "未满足项见 run_state_reason / gaps；补齐材料或修复后重跑入口命令即可接管")
                payload.setdefault(
                    "can_take_over_at",
                    {"unmet": reason, "rerun": engine_cmd or "rerun skill entrypoint with same --input/--output"},
                )
            payload["metadata_coverage"] = dims
            payload.setdefault("inventory", "inventory.tsv")
            payload["repro_manifest"] = "repro_manifest.json"
            payload["input_digest"] = input_digest
            res_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            info["merged_into"] = "result.json"
            info["run_state"] = payload["run_state"]
            info["gaps_count"] = len(derived_gaps)
    else:
        info["result_json_missing"] = True

    outputs = []
    for f in sorted(out.iterdir()):
        if f.is_file() and not f.is_symlink() and f.name != "repro_manifest.json":
            outputs.append({"path": f.name, "sha256": sha256_file(f, 64), "bytes": f.stat().st_size})
    manifest = {
        "engine_command": engine_cmd or " ".join(sys.argv),
        "python": sys.version.split()[0],
        "input_digest": input_digest,
        "input": [{"path": r["path"], "sha256": r["sha256_full"], "bytes": r["bytes"]} for r in rows],
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "outputs": outputs,
    }
    (out / "repro_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    dims["reproduce"] = {
        "repro_manifest": "repro_manifest.json",
        "input_digest": input_digest,
        "outputs_recorded": len(outputs),
    }
    # Keep metadata_coverage.reproduce synced inside result.json without stale outputs_recorded
    if res_path.is_file() and info.get("merged_into") == "result.json":
        try:
            payload = json.loads(res_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and isinstance(payload.get("metadata_coverage"), dict):
                payload["metadata_coverage"]["reproduce"] = dims["reproduce"]
                res_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    # Refresh result.json sha256 in repro_manifest.json so manifest matches final disk bytes
    for item in outputs:
        if item["path"] == "result.json" and res_path.is_file():
            item["sha256"] = sha256_file(res_path, 64)
            item["bytes"] = res_path.stat().st_size
    (out / "repro_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"files": len(rows), "missing_dimensions": dims["missing"], **info}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--engine-cmd", default="")
    args = ap.parse_args(argv)
    try:
        summary = attach(Path(args.input), Path(args.output), args.engine_cmd)
    except Exception as exc:
        summary = {"error": f"{type(exc).__name__}: {exc}", "status": "attach_failed"}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
