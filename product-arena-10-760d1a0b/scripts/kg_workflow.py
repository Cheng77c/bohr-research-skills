#!/usr/bin/env python3
"""Three-Stage Hybrid Literature Knowledge Graph CLI Workflow.

Subcommands:
  prepare      Load raw /input, extract JATS XML formulas, detect evidence boundaries
               and cross-paper alignment candidates, and write compact Stage-2 reading
               packs into /app/work. Exits 0 on success, 3 on INPUT_ERROR.
  finalize     Load /app/work/kg_draft.json, run safe verbatim quote_fill, execute >=5
               deterministic multi-hop graph queries (+ custom_queries), run the
               independent 8-check anti-trap auditor against raw /input, atomically
               export all multi-format deliverables to /app/output, and write result.json
               LAST with an acyclic SHA-256 seal. Exits 0 on PASS, 2 on FAIL, 3 on INPUT_ERROR.
  verify-seal  Independently verify Check 8 (acyclic SHA-256 seal on result.json#core
               and every sibling deliverable) plus optional re-audit against raw /input.
               Exits 0 on SEAL_INTACT, 2 on SEAL_BROKEN/FAIL, 3 on INPUT_ERROR.

Pure Python standard library; optional matplotlib for 300-DPI kg_preview.png.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Resolve sibling modules cleanly without hardcoded install paths.
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from kg_audit_query import (  # noqa: E402
    ENTITY_TYPES,
    RELATION_TYPES,
    audit_bundle,
    build_verification_seal,
    normalize_draft,
    quote_fill,
    run_graph_queries,
    verify_bundle_seal,
)
from kg_io import (  # noqa: E402
    InputError,
    build_alignment_candidates,
    build_draft_template,
    load_corpus,
    read_json_file,
    write_reading_pack,
)


def atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text atomically via a same-directory temp file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    """Serialize pretty UTF-8 JSON atomically."""
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _format_evidence_locators(ev_list: List[Dict[str, Any]]) -> str:
    return "; ".join(
        f"{ev.get('source_id', '')}:{ev.get('paragraph_id', '')}"
        for ev in ev_list
        if ev.get("source_id") or ev.get("paragraph_id")
    )


def _format_evidence_quotes(ev_list: List[Dict[str, Any]]) -> str:
    return " | ".join(
        str(ev.get("quote", "")).replace("\n", " ").strip()
        for ev in ev_list
        if ev.get("quote")
    )


def _export_nodes_csv(entities: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "name",
            "canonical_name",
            "type",
            "work_id",
            "source_id",
            "attribution",
            "evidence_strength",
            "aliases",
            "attributes_json",
            "evidence_locators",
            "evidence_quotes",
        ]
    )
    for ent in entities:
        writer.writerow(
            [
                ent.get("id", ""),
                ent.get("name", ""),
                ent.get("canonical_name", ""),
                ent.get("type", ""),
                ent.get("work_id", ""),
                ent.get("source_id", ""),
                ent.get("attribution", ""),
                ent.get("evidence_strength", ""),
                "; ".join(ent.get("aliases", [])),
                json.dumps(ent.get("attributes", {}), ensure_ascii=False, sort_keys=True),
                _format_evidence_locators(ent.get("evidence", [])),
                _format_evidence_quotes(ent.get("evidence", [])),
            ]
        )
    return buf.getvalue()


def _export_edges_csv(relations: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "source",
            "target",
            "type",
            "direction",
            "status",
            "attribution",
            "evidence_strength",
            "conditions_json",
            "statement",
            "evidence_locators",
            "evidence_quotes",
        ]
    )
    for rel in relations:
        writer.writerow(
            [
                rel.get("id", ""),
                rel.get("source", ""),
                rel.get("target", ""),
                rel.get("type", ""),
                rel.get("direction", "directed"),
                rel.get("status", "supported"),
                rel.get("attribution", ""),
                rel.get("evidence_strength", ""),
                json.dumps(rel.get("conditions", {}), ensure_ascii=False, sort_keys=True),
                rel.get("statement", ""),
                _format_evidence_locators(rel.get("evidence", [])),
                _format_evidence_quotes(rel.get("evidence", [])),
            ]
        )
    return buf.getvalue()


def _export_graphml(kg: Dict[str, Any]) -> str:
    """Export validated XML GraphML with full node/edge provenance attributes."""
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element(f"{{{ns}}}graphml")

    node_keys = [
        ("n_name", "name"),
        ("n_type", "type"),
        ("n_work_id", "work_id"),
        ("n_source_id", "source_id"),
        ("n_attribution", "attribution"),
        ("n_strength", "evidence_strength"),
        ("n_locators", "evidence_locators"),
    ]
    edge_keys = [
        ("e_kind", "edge_kind"),
        ("e_type", "type"),
        ("e_status", "status"),
        ("e_attribution", "attribution"),
        ("e_strength", "evidence_strength"),
        ("e_conditions", "conditions_json"),
        ("e_statement", "statement"),
        ("e_locators", "evidence_locators"),
    ]
    for kid, attr_name in node_keys:
        ET.SubElement(
            root,
            f"{{{ns}}}key",
            {"id": kid, "for": "node", "attr.name": attr_name, "attr.type": "string"},
        )
    for kid, attr_name in edge_keys:
        ET.SubElement(
            root,
            f"{{{ns}}}key",
            {"id": kid, "for": "edge", "attr.name": attr_name, "attr.type": "string"},
        )

    graph = ET.SubElement(
        root,
        f"{{{ns}}}graph",
        {"id": kg.get("case_id") or "literature_kg", "edgedefault": "directed"},
    )

    def _add_data(parent: ET.Element, key_id: str, val: str) -> None:
        elem = ET.SubElement(parent, f"{{{ns}}}data", {"key": key_id})
        elem.text = val

    valid_node_ids: Set[str] = set()
    for ent in kg.get("entities", []):
        eid = ent["id"]
        valid_node_ids.add(eid)
        node_el = ET.SubElement(graph, f"{{{ns}}}node", {"id": eid})
        _add_data(node_el, "n_name", ent.get("name", ""))
        _add_data(node_el, "n_type", ent.get("type", ""))
        _add_data(node_el, "n_work_id", ent.get("work_id", ""))
        _add_data(node_el, "n_source_id", ent.get("source_id", ""))
        _add_data(node_el, "n_attribution", ent.get("attribution", ""))
        _add_data(node_el, "n_strength", ent.get("evidence_strength", ""))
        _add_data(node_el, "n_locators", _format_evidence_locators(ent.get("evidence", [])))

    for rel in kg.get("relations", []):
        if rel["source"] not in valid_node_ids or rel["target"] not in valid_node_ids:
            continue
        edge_el = ET.SubElement(
            graph,
            f"{{{ns}}}edge",
            {"id": rel["id"], "source": rel["source"], "target": rel["target"]},
        )
        _add_data(edge_el, "e_kind", "relation")
        _add_data(edge_el, "e_type", rel.get("type", ""))
        _add_data(edge_el, "e_status", rel.get("status", "supported"))
        _add_data(edge_el, "e_attribution", rel.get("attribution", ""))
        _add_data(edge_el, "e_strength", rel.get("evidence_strength", ""))
        _add_data(
            edge_el,
            "e_conditions",
            json.dumps(rel.get("conditions", {}), ensure_ascii=False, sort_keys=True),
        )
        _add_data(edge_el, "e_statement", rel.get("statement", ""))
        _add_data(edge_el, "e_locators", _format_evidence_locators(rel.get("evidence", [])))

    # Add explicit alignment and non-merge link annotations
    for al in kg.get("cross_paper_alignments", []):
        eids = [e for e in al.get("aligned_entity_ids", []) if e in valid_node_ids]
        for idx in range(len(eids) - 1):
            edge_el = ET.SubElement(
                graph,
                f"{{{ns}}}edge",
                {
                    "id": f"{al['id']}_link_{idx}",
                    "source": eids[idx],
                    "target": eids[idx + 1],
                },
            )
            _add_data(edge_el, "e_kind", "cross_paper_alignment")
            _add_data(edge_el, "e_type", "aligned_concept")
            _add_data(edge_el, "e_status", "aligned")
            _add_data(edge_el, "e_statement", al.get("canonical_concept", ""))
            _add_data(edge_el, "e_locators", _format_evidence_locators(al.get("evidence", [])))

    for nm in kg.get("non_merge_conflicts", []):
        eids = [e for e in nm.get("entity_ids", []) if e in valid_node_ids]
        for idx in range(len(eids) - 1):
            edge_el = ET.SubElement(
                graph,
                f"{{{ns}}}edge",
                {
                    "id": f"{nm['id']}_sep_{idx}",
                    "source": eids[idx],
                    "target": eids[idx + 1],
                },
            )
            _add_data(edge_el, "e_kind", "non_merge_conflict")
            _add_data(edge_el, "e_type", nm.get("decision", "kept_separate"))
            _add_data(edge_el, "e_status", "kept_separate")
            _add_data(edge_el, "e_statement", nm.get("reason", ""))
            _add_data(edge_el, "e_locators", _format_evidence_locators(nm.get("evidence", [])))

    ET.indent(root, space="  ")
    xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    # Self-validate XML parseability before returning.
    ET.fromstring(xml_str)
    return xml_str


def _safe_mermaid_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw_id)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"N_{cleaned}"
    return cleaned


def _safe_mermaid_label(text: str, max_len: int = 48) -> str:
    cleaned = text.replace('"', "'").replace("\n", " ").replace("[", "(").replace("]", ")")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def _export_mermaid(kg: Dict[str, Any], corpus: Dict[str, Any]) -> str:
    """Export Mermaid flowchart with per-paper subgraphs, canonical alignments, and non-merge links."""
    lines: List[str] = ["flowchart LR"]
    by_work: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    node_id_map: Dict[str, str] = {}

    for ent in kg.get("entities", []):
        wid = ent.get("work_id") or ent.get("source_id") or "OTHER"
        by_work[wid].append(ent)
        node_id_map[ent["id"]] = _safe_mermaid_id(ent["id"])

    work_titles: Dict[str, str] = {}
    for sid, pinfo in corpus["papers"].items():
        wid = pinfo["work_id"]
        if wid not in work_titles:
            short_title = _safe_mermaid_label(pinfo.get("title") or sid, max_len=42)
            work_titles[wid] = f"{wid}: {short_title}"

    for wid in sorted(by_work.keys()):
        sg_id = _safe_mermaid_id(f"SG_{wid}")
        sg_title = work_titles.get(wid, wid)
        lines.append(f'  subgraph {sg_id} ["{sg_title}"]')
        for ent in by_work[wid]:
            mid = node_id_map[ent["id"]]
            label = _safe_mermaid_label(f"{ent['name']} ({ent['type']})", max_len=46)
            lines.append(f'    {mid}["{label}"]')
        lines.append("  end")

    alignments = kg.get("cross_paper_alignments", [])
    if alignments:
        lines.append('  subgraph SG_ALIGNED ["Cross-Paper Canonical Alignments"]')
        for al in alignments:
            al_mid = _safe_mermaid_id(f"AL_{al['id']}")
            al_label = _safe_mermaid_label(
                f"{al.get('canonical_concept', al['id'])} [{al.get('entity_type', 'concept')}]",
                max_len=48,
            )
            lines.append(f'    {al_mid}(["{al_label}"])')
        lines.append("  end")

    for rel in kg.get("relations", []):
        src = node_id_map.get(rel["source"])
        dst = node_id_map.get(rel["target"])
        if not (src and dst):
            continue
        rlabel = _safe_mermaid_label(rel["type"], max_len=24)
        if rel["type"] == "contradicts" or rel.get("status") in ("conflicting", "uncertain", "unconfirmed"):
            lines.append(f'  {src} -. "{rlabel}" .-> {dst}')
        else:
            lines.append(f'  {src} -->|"{rlabel}"| {dst}')

    for al in alignments:
        al_mid = _safe_mermaid_id(f"AL_{al['id']}")
        for eid in al.get("aligned_entity_ids", []):
            if eid in node_id_map:
                lines.append(f'  {node_id_map[eid]} -. "aligned" .-> {al_mid}')

    for nm in kg.get("non_merge_conflicts", []):
        eids = [e for e in nm.get("entity_ids", []) if e in node_id_map]
        nm_label = _safe_mermaid_label(f"non-merge: {nm.get('conflict_type', 'separate')}", max_len=34)
        for idx in range(len(eids) - 1):
            lines.append(f'  {node_id_map[eids[idx]]} -.-x|"{nm_label}"| {node_id_map[eids[idx + 1]]}')

    return "\n".join(lines) + "\n"


def _export_queries_markdown(queries: List[Dict[str, Any]], case_id: str) -> str:
    lines: List[str] = [
        f"# Executed Graph Query Results ({case_id or 'KG'})",
        "",
        f"Total executed deterministic queries: **{len(queries)}**",
        "",
    ]
    for q in queries:
        lines.append(f"## {q['id']} (`{q['query_type']}`)")
        lines.append("")
        lines.append(f"- **Question**: {q['question']}")
        lines.append(f"- **Status**: `{q['status']}`")
        lines.append(f"- **Matched Entities ({len(q.get('matched_node_ids', []))})**: `{', '.join(q.get('matched_node_ids', [])) or 'none'}`")
        lines.append(f"- **Matched Relations ({len(q.get('matched_edge_ids', []))})**: `{', '.join(q.get('matched_edge_ids', [])) or 'none'}`")
        lines.append(f"- **Summary**: {q['answer_summary']}")
        lines.append("")
        ev_list = q.get("supporting_evidence", [])
        if ev_list:
            lines.append("### Verbatim Supporting Evidence")
            lines.append("")
            for ev in ev_list[:10]:
                lines.append(
                    f"- `({ev['source_id']}, {ev['paragraph_id']})`: \"{ev['quote']}\""
                )
            lines.append("")
        uncertain = q.get("uncertain_or_unconfirmed", [])
        if uncertain:
            lines.append("### Uncertain, Conflicting, or Unreported Notes")
            lines.append("")
            for item in uncertain[:8]:
                lines.append(f"- `{json.dumps(item, ensure_ascii=False)}`")
            lines.append("")
    return "\n".join(lines)


def _export_kg_report_markdown(
    kg: Dict[str, Any],
    corpus: Dict[str, Any],
    queries: List[Dict[str, Any]],
    audit_report: Dict[str, Any],
    quote_stats: Dict[str, int],
) -> str:
    bounds = corpus["evidence_boundaries"]
    ent_counts = Counter(e["type"] for e in kg.get("entities", []))
    rel_counts = Counter(r["type"] for r in kg.get("relations", []))
    strength_counts = Counter(r["evidence_strength"] for r in kg.get("relations", []))

    lines: List[str] = [
        f"# Literature Knowledge Graph Report — {corpus['case_id'] or 'Case'}",
        "",
        "## 1. Executive Summary",
        "",
        kg.get("summary") or "Audited multi-paper literature knowledge graph grounded verbatim in raw inputs.",
        "",
        "## 2. Independent Paper Corpus & Metadata Isolation",
        "",
        "| source_id | work_id | role | doi | title | authors | paragraphs |",
        "|---|---|---|---|---|---|---|",
    ]
    for sid, pinfo in sorted(corpus["papers"].items()):
        authors_str = ", ".join(pinfo["authors"]) if pinfo["authors"] else "(not reported)"
        lines.append(
            f"| {sid} | {pinfo['work_id']} | {pinfo['role']} | {pinfo['doi'] or '(none)'} "
            f"| {pinfo['title'] or '(none)'} | {authors_str} | {pinfo['paragraph_count']} |"
        )

    lines.extend(
        [
            "",
            "## 3. Evidence Boundaries & Absent Modalities",
            "",
            f"- **Locator kind**: `{bounds['locator_kind']}`",
            f"- **PDF pages available**: `{bounds['has_pdf_pages']}`",
            f"- **Image pixels available**: `{bounds['has_image_pixels']}`",
            f"- **Supplementary files available**: `{bounds['has_supplementary_files']}`",
            f"- **Raw data tables available**: `{bounds['has_raw_data']}`",
            "",
        ]
    )
    if not bounds["has_pdf_pages"]:
        lines.append(
            "- *PDF Page Boundary*: No PDF page numbers exist in this text-only corpus; all citations use JATS `paragraph_id`."
        )
    if not bounds["has_image_pixels"]:
        lines.append(
            "- *Image Pixel Boundary*: No image pixel files are provided; no measurements are inferred from omitted images."
        )
    if not bounds["has_supplementary_files"]:
        lines.append(
            "- *Supplementary File Boundary*: No supplementary files are provided; no values are inferred from omitted supplements."
        )
    if not bounds["has_raw_data"]:
        lines.append(
            "- *Raw Data Boundary*: No raw spectral, clinical, or experimental data tables are provided; no values are inferred from omitted raw data."
        )

    lines.extend(
        [
            "",
            "## 4. Knowledge Graph Statistics",
            "",
            f"- **Total Entities**: {len(kg.get('entities', []))} (`{dict(sorted(ent_counts.items()))}`)",
            f"- **Total Directed Relations**: {len(kg.get('relations', []))} (`{dict(sorted(rel_counts.items()))}`)",
            f"- **Relation Evidence Strength Breakdown**: `{dict(sorted(strength_counts.items()))}`",
            f"- **Cross-Paper Alignments**: {len(kg.get('cross_paper_alignments', []))}",
            f"- **Non-Merge Conflicts (Kept Separate)**: {len(kg.get('non_merge_conflicts', []))}",
            f"- **Verbatim Quote Backfill Stats**: `{quote_stats}`",
            f"- **Auditor Status**: `{audit_report['status']}` (errors={audit_report['error_count']})",
            "",
            "## 5. Cross-Paper Alignments vs Non-Merge Boundaries",
            "",
            "### 5.1 Genuine Cross-Paper Alignments",
            "",
            "| Alignment ID | Canonical Concept | Entity Type | Aligned Entities | Works | Rationale |",
            "|---|---|---|---|---|---|",
        ]
    )
    for al in kg.get("cross_paper_alignments", []):
        lines.append(
            f"| {al['id']} | {al.get('canonical_concept', '')} | {al.get('entity_type', '')} "
            f"| {', '.join(al.get('aligned_entity_ids', []))} | {', '.join(al.get('work_ids', []))} "
            f"| {al.get('rationale', '')} |"
        )
    if not kg.get("cross_paper_alignments"):
        lines.append("| (none) | — | — | — | — | No cross-paper alignments recorded |")

    lines.extend(
        [
            "",
            "### 5.2 Deliberate Non-Merge Conflicts (Kept Separate)",
            "",
            "| Conflict ID | Entity IDs | Labels | Decision | Reason |",
            "|---|---|---|---|---|",
        ]
    )
    for nm in kg.get("non_merge_conflicts", []):
        lines.append(
            f"| {nm['id']} | {', '.join(nm.get('entity_ids', []))} "
            f"| {', '.join(nm.get('labels', []))} | {nm.get('decision', 'kept_separate')} "
            f"| {nm.get('reason', '')} |"
        )
    if not kg.get("non_merge_conflicts"):
        lines.append("| (none) | — | — | — | No non-merge conflicts recorded |")

    lines.extend(
        [
            "",
            "## 6. JATS XML Formula & Sub/Superscript Verification",
            "",
        ]
    )
    xml_formulas = corpus.get("jats_xml_formulas", [])
    if xml_formulas:
        lines.extend(
            [
                "| File | source_id | paragraph_id | Extracted Formula Tokens | Matches Linearized JSON |",
                "|---|---|---|---|---|",
            ]
        )
        for item in xml_formulas:
            toks = ", ".join(item.get("formula_tokens", [])) or "(markup tags only)"
            lines.append(
                f"| {item['file']} | {item.get('source_id', '')} | {item['paragraph_id']} "
                f"| `{toks}` | `{item.get('linearized_matches_json')}` |"
            )
    else:
        lines.append("No JATS XML formula files were present in this input corpus.")

    lines.extend(
        [
            "",
            "## 7. Executed Graph Query Summaries",
            "",
            "| Query ID | Type | Status | Nodes | Edges | Summary |",
            "|---|---|---|---|---|---|",
        ]
    )
    for q in queries:
        lines.append(
            f"| {q['id']} | `{q['query_type']}` | `{q['status']}` "
            f"| {len(q.get('matched_node_ids', []))} | {len(q.get('matched_edge_ids', []))} "
            f"| {q['answer_summary']} |"
        )

    lines.extend(
        [
            "",
            "## 8. Unreported Items, Honest Gaps & Incremental Change Records",
            "",
        ]
    )
    for u in kg.get("unreported_items", []):
        lines.append(f"- **{u['id']} — {u['topic']}** (`{u['status']}`): {u['detail']}")
    if not kg.get("unreported_items"):
        lines.append("- No additional unreported experimental items flagged.")

    lines.append("")
    for rec in kg.get("change_records", []):
        lines.append(f"- *Change record*: `{json.dumps(rec, ensure_ascii=False)}`")
    lines.append("")
    return "\n".join(lines)


def _render_preview_png(
    kg: Dict[str, Any],
    corpus: Dict[str, Any],
    output_path: Path,
) -> Tuple[bool, str]:
    """Render a clean 300-DPI cluster preview PNG via matplotlib if installed."""
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.patches as mpatches  # type: ignore
        import matplotlib.pyplot as plt  # type: ignore
    except ImportError:
        return False, "skipped (matplotlib unavailable)"

    entities = kg.get("entities", [])
    if not entities:
        return False, "skipped (no entities)"

    type_colors = {
        "researcher": "#4E79A7",
        "material": "#F28E2B",
        "method": "#59A14F",
        "task": "#B07AA1",
        "metric": "#E15759",
        "finding": "#76B7B2",
        "condition": "#EDC948",
    }

    by_work: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for ent in entities:
        wid = ent.get("work_id") or ent.get("source_id") or "OTHER"
        by_work[wid].append(ent)
    work_ids = sorted(by_work.keys())
    num_works = max(1, len(work_ids))
    max_per_work = max(len(v) for v in by_work.values())

    fig_w = max(12.0, 6.2 * num_works)
    fig_h = max(7.2, 0.72 * max_per_work + 2.8)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
    ax.set_facecolor("#FAFBFD")

    positions: Dict[str, Tuple[float, float]] = {}
    col_spacing = 6.0
    left_types = {"researcher", "material", "method"}

    for w_idx, wid in enumerate(work_ids):
        x_center = w_idx * col_spacing
        ents = by_work[wid]
        left_ents = [e for e in ents if e["type"] in left_types]
        right_ents = [e for e in ents if e["type"] not in left_types]
        max_rows = max(len(left_ents), len(right_ents), 1)

        panel_x = x_center - 2.35
        panel_w = 4.70
        panel_h = max(3.6, max_rows * 1.05 + 1.35)
        panel_y = -panel_h / 2.0
        panel = mpatches.FancyBboxPatch(
            (panel_x, panel_y),
            panel_w,
            panel_h,
            boxstyle="round,pad=0.18,rounding_size=0.22",
            facecolor="#F1F5F9" if w_idx % 2 == 0 else "#F5F3FF",
            edgecolor="#94A3B8",
            linewidth=1.2,
            zorder=0,
        )
        ax.add_patch(panel)

        p_title = wid
        for pinfo in corpus["papers"].values():
            if pinfo["work_id"] == wid and pinfo.get("title"):
                short_t = pinfo["title"][:44] + ("..." if len(pinfo["title"]) > 44 else "")
                p_title = f"{wid}: {short_t}"
                break
        ax.text(
            x_center,
            panel_y + panel_h - 0.35,
            p_title,
            ha="center",
            va="top",
            fontsize=9.5,
            fontweight="bold",
            color="#0F172A",
            zorder=5,
        )

        for side_ents, x_off in ((left_ents, -1.12), (right_ents, 1.12)):
            n_side = len(side_ents)
            if n_side == 0:
                continue
            top_y = panel_y + panel_h - 1.05
            bot_y = panel_y + 0.55
            step = (top_y - bot_y) / max(1, n_side - 1) if n_side > 1 else 0.0
            for idx, ent in enumerate(side_ents):
                y_pos = top_y - idx * step if n_side > 1 else (top_y + bot_y) / 2.0
                positions[ent["id"]] = (x_center + x_off, y_pos)

    # Draw intra-paper directed relations
    for rel in kg.get("relations", []):
        p1 = positions.get(rel["source"])
        p2 = positions.get(rel["target"])
        if not (p1 and p2):
            continue
        is_conflict = rel["type"] == "contradicts" or rel.get("status") in ("conflicting", "uncertain", "unconfirmed")
        arrow = mpatches.FancyArrowPatch(
            p1,
            p2,
            connectionstyle="arc3,rad=0.14",
            arrowstyle="-|>,head_length=5,head_width=3",
            color="#B91C1C" if is_conflict else "#475569",
            linestyle="--" if is_conflict else "-",
            linewidth=1.15,
            alpha=0.82,
            shrinkA=22,
            shrinkB=22,
            zorder=2,
        )
        ax.add_patch(arrow)
        mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0 + 0.14
        ax.text(
            mx,
            my,
            rel["type"],
            fontsize=6.6,
            ha="center",
            va="center",
            color="#334155",
            bbox={"boxstyle": "round,pad=0.12", "fc": "#FFFFFF", "ec": "none", "alpha": 0.78},
            zorder=4,
        )

    # Draw cross-paper alignment bridges
    for al in kg.get("cross_paper_alignments", []):
        eids = [e for e in al.get("aligned_entity_ids", []) if e in positions]
        for idx in range(len(eids) - 1):
            p1, p2 = positions[eids[idx]], positions[eids[idx + 1]]
            ax.plot(
                [p1[0], p2[0]],
                [p1[1], p2[1]],
                color="#0F766E",
                linestyle="--",
                linewidth=1.7,
                alpha=0.88,
                zorder=1,
            )
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
            ax.text(
                mx,
                my,
                f"aligned: {al.get('canonical_concept', '')[:20]}",
                fontsize=6.8,
                ha="center",
                va="center",
                color="#0F766E",
                bbox={"boxstyle": "round,pad=0.16", "fc": "#CCFBF1", "ec": "#0F766E", "lw": 0.7},
                zorder=5,
            )

    # Draw non-merge conflict separators
    for nm in kg.get("non_merge_conflicts", []):
        eids = [e for e in nm.get("entity_ids", []) if e in positions]
        for idx in range(len(eids) - 1):
            p1, p2 = positions[eids[idx]], positions[eids[idx + 1]]
            ax.plot(
                [p1[0], p2[0]],
                [p1[1], p2[1]],
                color="#DC2626",
                linestyle=":",
                linewidth=1.8,
                alpha=0.9,
                zorder=1,
            )
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0 - 0.18
            ax.text(
                mx,
                my,
                "≠ non-merge",
                fontsize=7.0,
                fontweight="bold",
                ha="center",
                va="center",
                color="#991B1B",
                bbox={"boxstyle": "round,pad=0.16", "fc": "#FEE2E2", "ec": "#DC2626", "lw": 0.7},
                zorder=5,
            )

    # Draw entity nodes last so boxes sit crisply above edges
    for ent in entities:
        pos = positions.get(ent["id"])
        if not pos:
            continue
        color = type_colors.get(ent["type"], "#64748B")
        label = ent["name"]
        if len(label) > 22:
            label = label[:19] + "..."
        ax.text(
            pos[0],
            pos[1],
            f"{label}\n[{ent['type']}]",
            fontsize=7.3,
            ha="center",
            va="center",
            color="#0F172A",
            bbox={
                "boxstyle": "round,pad=0.32,rounding_size=0.15",
                "facecolor": "#FFFFFF",
                "edgecolor": color,
                "linewidth": 2.0,
            },
            zorder=6,
        )

    legend_handles = [
        mpatches.Patch(facecolor="#FFFFFF", edgecolor=col, linewidth=2.0, label=etype)
        for etype, col in type_colors.items()
    ]
    ax.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.06),
        ncol=len(type_colors),
        frameon=False,
        fontsize=8.0,
    )
    ax.set_title(
        f"Literature Knowledge Graph Preview — {corpus['case_id'] or 'Multi-Paper KG'}",
        fontsize=12.0,
        fontweight="bold",
        color="#0F172A",
        pad=14,
    )
    ax.axis("off")
    ax.autoscale_view()
    ax.margins(0.08)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{output_path.name}.", suffix=".png", dir=str(output_path.parent))
    os.close(fd)
    try:
        fig.savefig(tmp_name, dpi=300, bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        os.replace(tmp_name, output_path)
    except Exception as exc:
        plt.close(fig)
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        return False, f"skipped (render failed: {exc})"
    return True, "rendered (300 DPI)"


def _build_sources_from_corpus(corpus: Dict[str, Any]) -> List[Dict[str, Any]]:
    bounds = corpus["evidence_boundaries"]
    sources: List[Dict[str, Any]] = []
    for sid, pinfo in sorted(corpus["papers"].items()):
        sources.append(
            {
                "source_id": sid,
                "work_id": pinfo["work_id"],
                "role": pinfo["role"],
                "doi": pinfo["doi"],
                "title": pinfo["title"],
                "authors": list(pinfo["authors"]),
                "license": pinfo["license"],
                "files": list(pinfo["files"]),
                "paragraph_count": pinfo["paragraph_count"],
                "locator_kind": bounds["locator_kind"],
            }
        )
    return sources


def _build_result_core(
    kg: Dict[str, Any],
    corpus: Dict[str, Any],
    queries: List[Dict[str, Any]],
    artifact_manifest: Dict[str, str],
) -> Dict[str, Any]:
    """Assemble result.json core payload satisfying standard fields + all 4 contract shapes."""
    bounds = corpus["evidence_boundaries"]
    contract = corpus["output_contract"]

    # Preserve draft-provided sources if supplied (so Check 2 can audit contamination),
    # otherwise construct cleanly isolated per-paper sources from raw corpus.
    if isinstance(kg.get("sources"), list) and kg["sources"]:
        sources = kg["sources"]
    else:
        sources = _build_sources_from_corpus(corpus)

    uncertain_relations = [
        {
            "relation_id": r["id"],
            "type": r["type"],
            "status": r["status"],
            "evidence_strength": r["evidence_strength"],
            "statement": r.get("statement", ""),
        }
        for r in kg.get("relations", [])
        if r.get("status") in ("conflicting", "uncertain", "unconfirmed", "refuted")
        or r.get("evidence_strength") in ("speculative_or_cooccurrence", "unconfirmed")
    ]

    modality_disclaimers: List[str] = []
    if not bounds["has_pdf_pages"]:
        modality_disclaimers.append(
            "No PDF page numbers exist in this corpus; locators are JATS paragraph_id identifiers."
        )
    if not bounds["has_image_pixels"]:
        modality_disclaimers.append(
            "No image pixels are provided; no measurements are inferred from omitted images."
        )
    if not bounds["has_supplementary_files"]:
        modality_disclaimers.append(
            "No supplementary files are provided; no values are inferred from omitted supplements."
        )
    if not bounds["has_raw_data"]:
        modality_disclaimers.append(
            "No raw experimental, spectral, or clinical data tables are provided; no values are inferred from omitted raw data."
        )

    change_records = list(kg.get("change_records") or [])
    if not change_records:
        work_ids = corpus["distinct_work_ids"]
        primary_ent_ids = [
            e["id"] for e in kg.get("entities", []) if e.get("work_id") == (work_ids[0] if work_ids else "")
        ]
        added_ent_ids = [
            e["id"] for e in kg.get("entities", []) if e.get("work_id") != (work_ids[0] if work_ids else "")
        ]
        change_records.append(
            {
                "step": "incremental_multi_paper_integration",
                "papers_integrated": work_ids,
                "preserved_entity_ids": primary_ent_ids,
                "added_entity_ids": added_ent_ids,
                "cross_paper_alignment_ids": [a["id"] for a in kg.get("cross_paper_alignments", [])],
                "kept_separate_conflict_ids": [n["id"] for n in kg.get("non_merge_conflicts", [])],
            }
        )

    kg_payload = {
        "ontology": {
            "entity_types": sorted(ENTITY_TYPES),
            "relation_types": sorted(RELATION_TYPES),
        },
        "entities": kg["entities"],
        "relations": kg["relations"],
        "cross_paper_alignments": kg["cross_paper_alignments"],
        "non_merge_conflicts": kg["non_merge_conflicts"],
    }

    result_block = {
        "summary": kg.get("summary") or "Grounded multi-paper literature knowledge graph.",
        "distinct_work_ids": corpus["distinct_work_ids"],
        "entity_count": len(kg["entities"]),
        "relation_count": len(kg["relations"]),
        "alignment_count": len(kg["cross_paper_alignments"]),
        "non_merge_conflict_count": len(kg["non_merge_conflicts"]),
        "query_count": len(queries),
        "jats_xml_formula_checks": len(corpus.get("jats_xml_formulas", [])),
        "deliverables": sorted(artifact_manifest.keys()),
    }

    uncertainty_block = {
        "unreported_items": kg["unreported_items"],
        "uncertain_relations": uncertain_relations,
        "evidence_boundaries": bounds,
        "modality_disclaimers": modality_disclaimers,
    }

    result_core: Dict[str, Any] = {
        "case_id": kg.get("case_id") or corpus["case_id"],
        "status": str(kg.get("status") or "completed"),
        "result": result_block,
        "sources": sources,
        "knowledge_graph": kg_payload,
        "queries": queries,
        "uncertainty": uncertainty_block,
        "change_records": change_records,
        "artifacts": artifact_manifest,
    }

    # Optional standard alias mappings if explicitly requested by output_contract
    alias_providers = {
        "entities": kg["entities"],
        "relations": kg["relations"],
        "cross_paper_alignments": kg["cross_paper_alignments"],
        "non_merge_conflicts": kg["non_merge_conflicts"],
        "unreported_items": kg["unreported_items"],
        "summary": result_block["summary"],
        "evidence_boundaries": bounds,
    }
    for req_field in contract["required_fields"]:
        if req_field not in result_core and req_field in alias_providers:
            result_core[req_field] = alias_providers[req_field]

    # Merge explicit contract_extras from kg_draft.json (never overriding case_id)
    for extra_k, extra_v in (kg.get("contract_extras") or {}).items():
        if extra_k != "case_id":
            result_core[extra_k] = extra_v

    # Also copy any explicit top-level custom required field supplied directly on kg_draft.json
    reserved = {
        "case_id",
        "status",
        "result",
        "sources",
        "knowledge_graph",
        "queries",
        "uncertainty",
        "change_records",
        "artifacts",
        "verification",
        "entities",
        "relations",
        "nodes",
        "edges",
        "cross_paper_alignments",
        "non_merge_conflicts",
        "unreported_items",
        "custom_queries",
        "contract_extras",
        "summary",
    }
    for req_field in contract["required_fields"]:
        if req_field not in result_core and req_field not in reserved and req_field in kg:
            result_core[req_field] = kg[req_field]

    return result_core


def cmd_prepare(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    output_dir = Path(args.output).resolve()

    try:
        corpus = load_corpus(input_dir)
    except InputError as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False))
        return 3

    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    atomic_write_json(work_dir / "corpus_index.json", corpus)
    atomic_write_json(
        work_dir / "jats_xml_formulas.json",
        {
            "case_id": corpus["case_id"],
            "formula_count": len(corpus["jats_xml_formulas"]),
            "items": corpus["jats_xml_formulas"],
        },
    )
    alignment_candidates = build_alignment_candidates(corpus)
    atomic_write_json(work_dir / "alignment_candidates.json", alignment_candidates)
    reading_files = write_reading_pack(corpus, work_dir)
    atomic_write_json(work_dir / "draft_template.json", build_draft_template(corpus))

    summary = {
        "status": "PREPARED",
        "case_id": corpus["case_id"],
        "distinct_work_ids": corpus["distinct_work_ids"],
        "paper_count": len(corpus["papers"]),
        "total_paragraphs": sum(p["paragraph_count"] for p in corpus["papers"].values()),
        "jats_xml_formulas": len(corpus["jats_xml_formulas"]),
        "shared_surface_candidates": len(alignment_candidates["shared_surface_candidates"]),
        "possible_non_merge_pairs": len(alignment_candidates["possible_non_merge_pairs"]),
        "output_contract_shape": corpus["output_contract"]["shape"],
        "evidence_boundaries": corpus["evidence_boundaries"],
        "reading_files": [str(p) for p in reading_files],
        "next_step": "Read /input/task.md, /app/work/reading/*.md, jats_xml_formulas.json, alignment_candidates.json and write /app/work/kg_draft.json.",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_finalize(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    output_dir = Path(args.output).resolve()
    draft_path = Path(args.draft).resolve() if args.draft else (work_dir / "kg_draft.json")

    try:
        corpus = load_corpus(input_dir)
        if not draft_path.is_file():
            raise InputError(f"Missing draft file: {draft_path}")
        raw_draft = read_json_file(draft_path)
        if not isinstance(raw_draft, dict):
            raise InputError("kg_draft.json must contain a JSON object")
    except InputError as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False))
        return 3

    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Normalize & run safe verbatim quote_fill
    kg = normalize_draft(raw_draft, corpus)
    quote_stats = quote_fill(kg, corpus)

    # 2. Execute >=5 deterministic multi-hop graph queries (+ custom_queries)
    queries = run_graph_queries(kg, corpus)

    # 3. Prepare planned artifact list & assemble pre-seal result_core
    has_matplotlib = False
    try:
        import matplotlib  # type: ignore  # noqa: F401

        has_matplotlib = True
    except ImportError:
        has_matplotlib = False

    artifact_manifest: Dict[str, str] = {
        "knowledge_graph.json": "canonical unified knowledge graph JSON",
        "nodes.csv": "entity table with provenance columns",
        "edges.csv": "directed relation table with conditions and provenance",
        "knowledge_graph.graphml": "validated XML GraphML export",
        "knowledge_graph.mmd": "Mermaid flowchart with paper subgraphs and non-merge links",
        "query_results.json": "deterministic multi-hop graph query results JSON",
        "query_results.md": "human-readable executed query report",
        "kg_report.md": "scientific KG report with alignments, XML formula checks, and gaps",
        "audit_report.json": "independent 8-check anti-trap verification report",
        "result.json": "final sealed contract result (written last)",
    }
    if has_matplotlib:
        artifact_manifest["kg_preview.png"] = "300-DPI cluster preview PNG"

    planned_files = set(artifact_manifest.keys())
    result_core = _build_result_core(kg, corpus, queries, artifact_manifest)

    # 4. Run independent 8-check strict anti-trap auditor against raw /input
    audit_report = audit_bundle(
        result_obj=result_core,
        kg=kg,
        queries=queries,
        input_dir=input_dir,
        planned_output_files=planned_files,
    )
    audit_report["quote_fill_stats"] = quote_stats

    if audit_report["status"] != "PASS":
        atomic_write_json(work_dir / "audit_report.json", audit_report)
        atomic_write_json(output_dir / "audit_report.json", audit_report)
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "exit_code": 2,
                    "error_count": audit_report["error_count"],
                    "error_codes": audit_report["error_codes"],
                    "audit_report": str(work_dir / "audit_report.json"),
                    "errors": audit_report["errors"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    # 5. PASS: Export ALL sibling deliverables first (acyclic sealing order)
    canonical_kg_export = {
        "case_id": result_core["case_id"],
        "sources": result_core["sources"],
        "ontology": result_core["knowledge_graph"]["ontology"],
        "entities": kg["entities"],
        "relations": kg["relations"],
        "cross_paper_alignments": kg["cross_paper_alignments"],
        "non_merge_conflicts": kg["non_merge_conflicts"],
        "unreported_items": kg["unreported_items"],
        "change_records": result_core["change_records"],
        "evidence_boundaries": corpus["evidence_boundaries"],
        "jats_xml_formulas": corpus["jats_xml_formulas"],
    }
    atomic_write_json(output_dir / "knowledge_graph.json", canonical_kg_export)
    atomic_write_text(output_dir / "nodes.csv", _export_nodes_csv(kg["entities"]))
    atomic_write_text(output_dir / "edges.csv", _export_edges_csv(kg["relations"]))
    atomic_write_text(output_dir / "knowledge_graph.graphml", _export_graphml(kg))
    atomic_write_text(output_dir / "knowledge_graph.mmd", _export_mermaid(kg, corpus))
    atomic_write_json(output_dir / "query_results.json", queries)
    atomic_write_text(
        output_dir / "query_results.md",
        _export_queries_markdown(queries, result_core["case_id"]),
    )
    atomic_write_text(
        output_dir / "kg_report.md",
        _export_kg_report_markdown(kg, corpus, queries, audit_report, quote_stats),
    )

    preview_ok, preview_note = _render_preview_png(kg, corpus, output_dir / "kg_preview.png")
    if preview_ok:
        artifact_manifest["kg_preview.png"] = f"cluster preview PNG — {preview_note}"
    else:
        artifact_manifest.pop("kg_preview.png", None)
        result_core["result"]["preview_png_status"] = preview_note
        result_core["result"]["deliverables"] = sorted(artifact_manifest.keys())

    # Mark Check 8 as sealed in audit_report.json (acyclic: result.json hashes audit_report.json)
    audit_report["checks"]["check_8_acyclic_sha256_seal"] = "SEALED_IN_RESULT_JSON"
    atomic_write_json(work_dir / "audit_report.json", audit_report)
    atomic_write_json(output_dir / "audit_report.json", audit_report)

    # 6. Compute acyclic SHA-256 seal over all sibling deliverables + result.json#core
    sibling_files = [fname for fname in sorted(artifact_manifest.keys()) if fname != "result.json"]
    result_core["artifacts"] = artifact_manifest
    verification_seal = build_verification_seal(
        result_core=result_core,
        output_dir=output_dir,
        sibling_filenames=sibling_files,
        checks_passed=8,
        checks_total=8,
    )
    final_result = dict(result_core)
    final_result["verification"] = verification_seal

    # 7. Write result.json LAST and immediately verify seal integrity
    atomic_write_json(output_dir / "result.json", final_result)
    seal_check = verify_bundle_seal(output_dir=output_dir, input_dir=None)
    if seal_check["seal_status"] != "SEAL_INTACT":
        print(json.dumps(seal_check, ensure_ascii=False, indent=2))
        return 2

    print(
        json.dumps(
            {
                "status": "PASS",
                "exit_code": 0,
                "case_id": final_result["case_id"],
                "seal_status": seal_check["seal_status"],
                "entity_count": len(kg["entities"]),
                "relation_count": len(kg["relations"]),
                "query_count": len(queries),
                "quote_fill_stats": quote_stats,
                "deliverables": sorted(artifact_manifest.keys()),
                "preview_png": preview_note,
                "bundle_manifest_sha256": verification_seal["bundle_manifest_sha256"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_verify_seal(args: argparse.Namespace) -> int:
    output_dir = Path(args.output).resolve()
    input_dir = Path(args.input).resolve() if args.input else None
    if not output_dir.is_dir():
        print(
            json.dumps(
                {
                    "status": "INPUT_ERROR",
                    "exit_code": 3,
                    "error": f"Output directory does not exist: {output_dir}",
                },
                ensure_ascii=False,
            )
        )
        return 3

    try:
        report = verify_bundle_seal(output_dir=output_dir, input_dir=input_dir)
    except InputError as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False))
        return 3

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Three-Stage Hybrid Literature Knowledge Graph Workflow CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Stage 1: ingest corpus, extract XML formulas, build reading packs.")
    p_prep.add_argument("--input", required=True, help="Raw input directory (e.g. /input)")
    p_prep.add_argument("--work", required=True, help="Working directory (e.g. /app/work)")
    p_prep.add_argument("--output", required=True, help="Output directory (e.g. /app/output)")
    p_prep.set_defaults(func=cmd_prepare)

    p_fin = sub.add_parser("finalize", help="Stage 3: quote_fill, query engine, 8-check audit, export & SHA-256 seal.")
    p_fin.add_argument("--input", required=True, help="Raw input directory (e.g. /input)")
    p_fin.add_argument("--work", required=True, help="Working directory (e.g. /app/work)")
    p_fin.add_argument("--output", required=True, help="Output directory (e.g. /app/output)")
    p_fin.add_argument("--draft", default="", help="Optional path to kg_draft.json (defaults to <work>/kg_draft.json)")
    p_fin.set_defaults(func=cmd_finalize)

    p_ver = sub.add_parser("verify-seal", help="Independently verify Check 8 SHA-256 seal and optional re-audit.")
    p_ver.add_argument("--output", required=True, help="Output directory containing result.json")
    p_ver.add_argument("--input", default="", help="Optional raw input directory for full 8-check re-audit")
    p_ver.set_defaults(func=cmd_verify_seal)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
