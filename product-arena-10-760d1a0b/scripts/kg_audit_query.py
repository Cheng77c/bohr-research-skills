#!/usr/bin/env python3
"""Safe verbatim quote backfill, deterministic pure-Python multi-hop KG query engine,
independent 8-check anti-trap auditor against raw /input, and acyclic SHA-256 sealing.

Pure Python standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from kg_io import (
    load_corpus,
    normalize_doi,
    normalize_title_key,
    normalize_whitespace,
    sha256_file,
)


ENTITY_TYPES: Set[str] = {
    "researcher",
    "material",
    "method",
    "task",
    "metric",
    "finding",
    "condition",
}

RELATION_TYPES: Set[str] = {
    "uses",
    "evaluates_on",
    "compares",
    "outperforms",
    "supports",
    "contradicts",
    "depends_on",
}

ATTRIBUTION_TYPES: Set[str] = {
    "author_claim",
    "cited_prior_work",
    "background",
}

EVIDENCE_STRENGTH_TYPES: Set[str] = {
    "direct_experimental",
    "direct_author_claim",
    "secondary_citation",
    "speculative_or_cooccurrence",
    "unconfirmed",
}

EVIDENCE_STRENGTH_RANK: Dict[str, int] = {
    "direct_experimental": 5,
    "direct_author_claim": 4,
    "secondary_citation": 3,
    "speculative_or_cooccurrence": 2,
    "unconfirmed": 1,
}

FORBIDDEN_PAGE_KEYS: Set[str] = {
    "page",
    "pages",
    "page_num",
    "page_number",
    "page_no",
    "page_range",
    "pdf_page",
    "pdf_pages",
    "pdf_page_number",
    "pdf_page_num",
}

CLAUSE_SPLIT_RE = re.compile(
    r"(?:[.!?。！？;\n]+|[,，]\s*(?=(?:but|however|although|though|while|whereas|yet|但|但是|不过|然而|虽然)\b)|"
    r"\s+(?:but|however|although|though|while|whereas)\s+|(?:但是|不过|然而|虽然|但))"
)

NEGATION_EN_RE = re.compile(
    r"\b(?:no|not|without|lacks?|lacking|absent|unavailable|omitted|missing|unprovided|"
    r"excluded|cannot|could\s+not|unable|never|none|zero|non-?existent|unreported|"
    r"unconfirmed|unverified|do\s+not|does\s+not|did\s+not|must\s+not|should\s+not|"
    r"avoid|forbid\w*|prohibit\w*|rather\s+than|instead\s+of|text-only|not\s+fabricat\w*|"
    r"not\s+infer\w*|not\s+treat\w*|not\s+provide\w*|not\s+present|not\s+included|"
    r"not\s+available|not\s+contain\w*)\b",
    re.IGNORECASE,
)

NEGATION_ZH_RE = re.compile(
    r"(?:无|没有|不含|未提供|未包含|未报告|不存在|并非|不是|不得|不能|不可|无法|"
    r"缺少|缺失|省略|不包含|不可得|不可用|不提供|不推断|不得推断|不伪造|不构成|"
    r"禁止|切勿|纯文本|并未|尚无)"
)

PAGE_CLAIM_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"\b(?:pdf\s+)?page(?:s)?\s*(?:#|no\.?\s*)?\d+\b", re.IGNORECASE),
    re.compile(r"\bp\.\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bpp\.\s*\d+(?:\s*[-–]\s*\d+)?\b", re.IGNORECASE),
    re.compile(r"\bpdf\s+p\.?\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bon\s+page\s+(?:one|two|three|four|five|\d+)\b", re.IGNORECASE),
    re.compile(r"第\s*\d+\s*页"),
    re.compile(r"原?\s*PDF\s*第?\s*\d+\s*页", re.IGNORECASE),
    re.compile(r"页码\s*[:：为是]\s*\d+"),
]

MODALITY_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    "image_pixels": [
        re.compile(
            r"\b(?:sem|tem|hrtem|afm|stm|eds|edx|xrd|xps)\s+(?:image|micrograph|pixel|map|spectrum|spectra|pattern|figure)s?\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(?:image\s+pixels?|pixel\s+intensit(?:y|ies)|microscopy\s+images?)\b", re.IGNORECASE),
        re.compile(r"(?:SEM|TEM|XRD|XPS|电镜|显微)(?:图像|图片|像素|谱图)|图像像素"),
    ],
    "supplementary_files": [
        re.compile(
            r"\b(?:supplementary\s+(?:table|figure|fig\.?|file|information|data|material|note|section)s?|"
            r"table\s+s\d+|fig(?:ure)?\.?\s*s\d+|supporting\s+information)\b",
            re.IGNORECASE,
        ),
        re.compile(r"(?:补充材料|补充附件|补充表格|补充图|附表\s*S?\d*|附图\s*S?\d*|支持信息)"),
    ],
    "raw_data": [
        re.compile(
            r"\b(?:raw\s+(?:eis|spectral?|spectra|clinical|experimental|tabular|csv|excel|dataset|data(?:\s+table)?s?)|"
            r"nyquist\s+plot|underlying\s+(?:clinical|experimental)\s+data)\b",
            re.IGNORECASE,
        ),
        re.compile(r"(?:原始\s*EIS|原始谱图|原始临床数据|原始实验数据|底层临床|底层实验数据|原始数据表)"),
    ],
}

POSITIVE_OBSERVATION_RE = re.compile(
    r"(?:\b(?:show|shows|showed|shown|reveal|reveals|revealed|confirm|confirms|confirmed|"
    r"indicate|indicates|indicated|report|reports|reported|measure|measures|measured|"
    r"yield|yields|yielded|display|displays|displayed|demonstrate|demonstrates|demonstrated|"
    r"exhibit|exhibits|exhibited|find|finds|found|give|gives|gave|obtain|obtains|obtained|"
    r"derived\s+from|extracted\s+from|read\s+from|measured\s+from|equals?|is\s+\d+|was\s+\d+|"
    r"of\s+\d+(?:\.\d+)?\s*(?:nm|um|μm|mm|cm|m|%|ohm|ω|kohm|mv|v|ma|a|h|min|s|k|c|ev|mg|g|ml|l|ppm|hz))\b|"
    r"(?:显示|表明|测得|给出|证实|报道|发现|提取|呈现|读出|等于|约为|为\s*\d+|达\s*\d+|高达\s*\d+)|"
    r"\d+(?:\.\d+)?\s*(?:nm|μm|um|mm|cm|%|ohm|Ω|欧姆|mV|V|mA|h|小时|°C|℃|eV|mg|g|mL|L|Hz))",
    re.IGNORECASE,
)

SPECULATION_CUE_RE = re.compile(
    r"(?:\b(?:remains?\s+unconfirmed|unconfirmed|not\s+evaluated|not\s+verified|"
    r"unverified|speculativ\w*|co-?occur\w*|hypothesiz\w*|may\s+possibly|might\s+potentially|"
    r"tentativ\w*|anecdotal)\b|(?:未证实|未评估|未验证|推测|猜测|共现|假说|待验证))",
    re.IGNORECASE,
)

PRIOR_WORK_QUOTE_RE = re.compile(
    r"(?:\b(?:prior\s+work\s+by|previously\s+reported\s+by|earlier\s+work\s+by|"
    r"according\s+to\s+[A-Z][A-Za-z-]+\s+et\s+al\.|[A-Z][A-Za-z-]+\s+et\s+al\.\s*\(\d{4}\)\s+reported)\b|"
    r"(?:前人研究|既往研究|文献报道))",
    re.IGNORECASE,
)

AUTHOR_WORK_CUE_RE = re.compile(
    r"(?:\b(?:in\s+our\s+study|we\s+synthesize|we\s+evaluated|we\s+tested|our\s+\d|"
    r"our\s+study|in\s+this\s+work|here\s+we)\b|(?:本研究|我们合成|我们测试|本文))",
    re.IGNORECASE,
)

REPAIR_HINTS: Dict[str, str] = {
    "E_CASE_ID_MISMATCH": (
        "Set top-level case_id in /app/work/kg_draft.json to match /input/case.json exactly."
    ),
    "E_CONTRACT_FIELD_MISSING": (
        "Populate all required fields from output_contract (use contract_extras in kg_draft.json "
        "for custom case-specific fields) and verify required output file targets."
    ),
    "E_PAPER1_METADATA_CONTAMINATION": (
        "Remove Paper-1 DOI, title, and unique authors from Paper-2 sources, entities, edges, and evidence."
    ),
    "E_FAKE_PDF_PAGE": (
        "Remove all page/pdf_page keys and unnegated page-number claims; cite JATS paragraph_id instead."
    ),
    "E_UNAVAILABLE_MODALITY_CLAIM": (
        "Remove numeric or observational claims from absent image pixels, supplementary files, or raw data; "
        "document absent modalities only as explicit negated gaps."
    ),
    "E_UNKNOWN_SOURCE": (
        "Use only valid source_id values declared in /app/work/reading/overview.md."
    ),
    "E_UNKNOWN_PARAGRAPH": (
        "Use only valid paragraph_id values that exist under the declared source_id."
    ),
    "E_QUOTE_FABRICATED": (
        "Replace missing or non-verbatim quotes with exact verbatim substrings from the declared "
        "(source_id, paragraph_id) paragraph."
    ),
    "E_SINGLE_PAPER_ONLY": (
        "Extract grounded entities and relations covering BOTH independent papers (distinct work_ids)."
    ),
    "E_FALSE_CROSS_PAPER": (
        "Ensure every cross_paper_alignments entry links >=2 entities from >=2 distinct work_ids "
        "(same-paper JSON+XML never counts as cross-paper)."
    ),
    "E_CONTRADICTORY_ALIGNMENT": (
        "Do not place the same entity pair in both cross_paper_alignments and non_merge_conflicts."
    ),
    "E_FINDING_MERGED": (
        "Never merge 'finding' entities across papers; keep each paper's experimental findings separate."
    ),
    "E_SPECULATION_OVERCLAIMED": (
        "Downgrade cited prior work to 'secondary_citation' and speculative/unconfirmed/co-occurrence "
        "statements to 'speculative_or_cooccurrence' or 'unconfirmed' (never 'direct_experimental')."
    ),
    "E_DUPLICATE_ID": (
        "Assign unique IDs across all entities, relations, alignments, conflicts, and queries."
    ),
    "E_DANGLING_EDGE": (
        "Ensure every relation source/target and alignment/conflict entity_id exists in entities[]."
    ),
    "E_INVALID_SCHEMA_ENUM": (
        "Use only allowed entity types (7), relation types (7), attribution (3), and evidence_strength (5)."
    ),
    "E_INSUFFICIENT_QUERIES": (
        "Ensure >=5 deterministic graph queries are executed and included in queries[]."
    ),
    "E_QUERY_UNGROUNDED": (
        "Ensure all query matched_node_ids, matched_edge_ids, and supporting_evidence exist and verify verbatim."
    ),
    "E_SEAL_BROKEN": (
        "Re-run Stage 3 finalize to regenerate sealed artifacts; do not hand-edit files after sealing."
    ),
}


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize an object to deterministic compact UTF-8 JSON bytes for hashing."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sha256_canonical(obj: Any) -> str:
    """Compute SHA-256 hex digest of canonical JSON representation."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def _normalize_with_map(raw: str) -> Tuple[str, List[int]]:
    """Normalize text for verbatim matching while tracking original character indices."""
    norm_chars: List[str] = []
    idx_map: List[int] = []
    prev_space = True
    quote_map = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
    }
    for orig_idx, ch in enumerate(raw):
        mapped = quote_map.get(ch, ch)
        mapped = unicodedata.normalize("NFKC", mapped)
        for sub_ch in mapped:
            if sub_ch.isspace():
                if not prev_space:
                    norm_chars.append(" ")
                    idx_map.append(orig_idx)
                    prev_space = True
            else:
                norm_chars.append(sub_ch)
                idx_map.append(orig_idx)
                prev_space = False
    if norm_chars and norm_chars[-1] == " ":
        norm_chars.pop()
        idx_map.pop()
    return "".join(norm_chars), idx_map


def _clean_candidate_quote(candidate: str) -> str:
    """Trim surrounding quotation marks and ellipsis markers without altering core text."""
    text = candidate.strip()
    text = re.sub(r"^(?:\.\.\.|…)+\s*", "", text)
    text = re.sub(r"\s*(?:\.\.\.|…)+$", "", text)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'", "“", "”", "‘", "’"):
        text = text[1:-1].strip()
    return text


def match_verbatim_substring(raw_text: str, candidate: str) -> Tuple[bool, Optional[str], str]:
    """Check if candidate is a verbatim substring of raw_text (exact or normalized).

    Returns (matched, exact_raw_substring, match_mode).
    """
    if not candidate or len(candidate.strip()) < 3:
        return False, None, "empty_or_too_short"
    if candidate in raw_text:
        return True, candidate, "exact"

    cleaned = _clean_candidate_quote(candidate)
    if len(cleaned) < 3:
        return False, None, "empty_or_too_short"
    if cleaned in raw_text:
        return True, cleaned, "exact_trimmed"

    norm_raw, idx_map = _normalize_with_map(raw_text)
    norm_cand, _ = _normalize_with_map(cleaned)
    if len(norm_cand) < 3:
        return False, None, "empty_or_too_short"

    pos = norm_raw.find(norm_cand)
    if pos == -1:
        # Case-insensitive fallback only if exact character sequence matches modulo case
        pos = norm_raw.lower().find(norm_cand.lower())
        mode = "normalized_casefold"
    else:
        mode = "normalized"

    if pos != -1:
        end_pos = pos + len(norm_cand) - 1
        orig_start = idx_map[pos]
        orig_end = idx_map[end_pos] + 1
        # Expand orig_end if a multi-char NFKC expansion occurred at end_pos
        while orig_end < len(raw_text) and orig_end == orig_start:
            orig_end += 1
        snapped = raw_text[orig_start:orig_end].strip()
        if snapped and snapped in raw_text:
            return True, snapped, mode
    return False, None, "unmatched"


def _build_paragraph_lookup(corpus: Dict[str, Any]) -> Dict[str, Dict[str, List[str]]]:
    """Build (source_id -> paragraph_id -> [raw_json_text, optional_xml_text])."""
    lookup: Dict[str, Dict[str, List[str]]] = {}
    for sid, pinfo in corpus["papers"].items():
        pmap: Dict[str, List[str]] = {}
        for para in pinfo["paragraphs"]:
            pmap[para["paragraph_id"]] = [para["text"]]
        for pid, xpara in pinfo.get("xml_paragraphs", {}).items():
            pmap.setdefault(pid, [])
            if xpara.get("text") and xpara["text"] not in pmap[pid]:
                pmap[pid].append(xpara["text"])
            if xpara.get("structured_text") and xpara["structured_text"] not in pmap[pid]:
                pmap[pid].append(xpara["structured_text"])
        lookup[sid] = pmap
    return lookup


def normalize_draft(draft: Dict[str, Any], corpus: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize ergonomic aliases in kg_draft.json while preserving suspicious keys for auditing."""
    source_to_work = corpus["source_to_work"]

    def _norm_ev_list(raw_evs: Any) -> List[Dict[str, Any]]:
        if isinstance(raw_evs, dict):
            raw_evs = [raw_evs]
        if not isinstance(raw_evs, list):
            return []
        out: List[Dict[str, Any]] = []
        for ev in raw_evs:
            if not isinstance(ev, dict):
                continue
            item = dict(ev)
            sid = str(item.get("source_id") or item.get("paper_id") or "").strip()
            pid = str(item.get("paragraph_id") or item.get("locator") or "").strip()
            quote = str(item.get("quote") if item.get("quote") is not None else item.get("phrase") or "").strip()
            item["source_id"] = sid
            item["paragraph_id"] = pid
            item["quote"] = quote
            if sid in source_to_work:
                item["work_id"] = source_to_work[sid]
            out.append(item)
        return out

    raw_entities = draft.get("entities") if isinstance(draft.get("entities"), list) else draft.get("nodes", [])
    entities: List[Dict[str, Any]] = []
    for item in raw_entities if isinstance(raw_entities, list) else []:
        if not isinstance(item, dict):
            continue
        ent = dict(item)
        ent["id"] = str(ent.get("id") or "").strip()
        ent["name"] = str(ent.get("name") or ent.get("label") or "").strip()
        ent["canonical_name"] = str(ent.get("canonical_name") or ent["name"]).strip()
        ent["type"] = str(ent.get("type") or ent.get("entity_type") or "").strip().lower()
        ent["aliases"] = [str(a).strip() for a in ent.get("aliases", []) if str(a).strip()] if isinstance(ent.get("aliases"), list) else []
        ent["evidence"] = _norm_ev_list(ent.get("evidence"))
        sid = str(ent.get("source_id") or "").strip()
        if not sid and ent["evidence"]:
            sid = ent["evidence"][0].get("source_id", "")
        ent["source_id"] = sid
        ent["work_id"] = str(ent.get("work_id") or source_to_work.get(sid, sid)).strip()
        ent["attribution"] = str(ent.get("attribution") or "author_claim").strip().lower()
        ent["evidence_strength"] = str(ent.get("evidence_strength") or "direct_author_claim").strip().lower()
        if not isinstance(ent.get("attributes"), dict):
            ent["attributes"] = {}
        entities.append(ent)

    raw_relations = draft.get("relations") if isinstance(draft.get("relations"), list) else draft.get("edges", [])
    relations: List[Dict[str, Any]] = []
    for item in raw_relations if isinstance(raw_relations, list) else []:
        if not isinstance(item, dict):
            continue
        rel = dict(item)
        rel["id"] = str(rel.get("id") or "").strip()
        rel["source"] = str(rel.get("source") or rel.get("from") or rel.get("head") or "").strip()
        rel["target"] = str(rel.get("target") or rel.get("to") or rel.get("tail") or "").strip()
        rel["type"] = str(rel.get("type") or rel.get("relation_type") or "").strip().lower()
        rel["direction"] = str(rel.get("direction") or "directed").strip().lower()
        rel["status"] = str(rel.get("status") or "supported").strip().lower()
        rel["attribution"] = str(rel.get("attribution") or "author_claim").strip().lower()
        rel["evidence_strength"] = str(rel.get("evidence_strength") or "direct_author_claim").strip().lower()
        rel["statement"] = str(rel.get("statement") or "").strip()
        if not isinstance(rel.get("conditions"), dict):
            rel["conditions"] = {"note": str(rel["conditions"])} if rel.get("conditions") else {}
        rel["evidence"] = _norm_ev_list(rel.get("evidence"))
        sid = str(rel.get("source_id") or "").strip()
        if not sid and rel["evidence"]:
            sid = rel["evidence"][0].get("source_id", "")
        if sid:
            rel["source_id"] = sid
            rel["work_id"] = str(rel.get("work_id") or source_to_work.get(sid, sid)).strip()
        relations.append(rel)

    alignments: List[Dict[str, Any]] = []
    for idx, item in enumerate(draft.get("cross_paper_alignments") or [], 1):
        if not isinstance(item, dict):
            continue
        al = dict(item)
        al["id"] = str(al.get("id") or f"AL{idx}").strip()
        al["canonical_concept"] = str(al.get("canonical_concept") or al.get("concept") or al.get("name") or "").strip()
        al["entity_type"] = str(al.get("entity_type") or al.get("type") or "").strip().lower()
        al["aligned_entity_ids"] = [
            str(x).strip()
            for x in (al.get("aligned_entity_ids") or al.get("entity_ids") or [])
            if str(x).strip()
        ]
        al["work_ids"] = [str(x).strip() for x in (al.get("work_ids") or []) if str(x).strip()]
        al["rationale"] = str(al.get("rationale") or al.get("reason") or "").strip()
        al["evidence"] = _norm_ev_list(al.get("evidence"))
        alignments.append(al)

    non_merges: List[Dict[str, Any]] = []
    for idx, item in enumerate(draft.get("non_merge_conflicts") or [], 1):
        if not isinstance(item, dict):
            continue
        nm = dict(item)
        nm["id"] = str(nm.get("id") or f"NM{idx}").strip()
        nm["entity_ids"] = [
            str(x).strip()
            for x in (nm.get("entity_ids") or nm.get("conflicting_entity_ids") or [])
            if str(x).strip()
        ]
        nm["labels"] = [str(x).strip() for x in (nm.get("labels") or []) if str(x).strip()]
        nm["conflict_type"] = str(nm.get("conflict_type") or "distinct_entity_or_condition").strip()
        nm["decision"] = str(nm.get("decision") or "kept_separate").strip()
        nm["reason"] = str(nm.get("reason") or nm.get("rationale") or "").strip()
        nm["evidence"] = _norm_ev_list(nm.get("evidence"))
        non_merges.append(nm)

    unreported: List[Dict[str, Any]] = []
    for idx, item in enumerate(draft.get("unreported_items") or [], 1):
        if not isinstance(item, dict):
            continue
        u = dict(item)
        u["id"] = str(u.get("id") or f"U{idx}").strip()
        u["topic"] = str(u.get("topic") or u.get("item") or "").strip()
        u["category"] = str(u.get("category") or "unreported").strip()
        u["status"] = str(u.get("status") or "unreported").strip().lower()
        u["detail"] = str(u.get("detail") or u.get("description") or "").strip()
        u["evidence"] = _norm_ev_list(u.get("evidence"))
        unreported.append(u)

    change_records = draft.get("change_records") if isinstance(draft.get("change_records"), list) else []
    custom_queries = draft.get("custom_queries") if isinstance(draft.get("custom_queries"), list) else []
    contract_extras = draft.get("contract_extras") if isinstance(draft.get("contract_extras"), dict) else {}

    normalized = dict(draft)
    normalized["case_id"] = str(draft.get("case_id") or "").strip()
    normalized["summary"] = str(draft.get("summary") or "").strip()
    normalized["entities"] = entities
    normalized["relations"] = relations
    normalized["cross_paper_alignments"] = alignments
    normalized["non_merge_conflicts"] = non_merges
    normalized["unreported_items"] = unreported
    normalized["change_records"] = change_records
    normalized["custom_queries"] = custom_queries
    normalized["contract_extras"] = contract_extras
    return normalized


def quote_fill(kg: Dict[str, Any], corpus: Dict[str, Any]) -> Dict[str, int]:
    """Safely snap near-exact quotes/phrases to exact verbatim substrings in declared paragraphs.

    NEVER fabricates quotes or guesses paragraphs across the corpus.
    """
    para_lookup = _build_paragraph_lookup(corpus)
    stats = {"total": 0, "exact": 0, "snapped": 0, "unmatched": 0}

    def _process_ev_list(ev_list: List[Dict[str, Any]]) -> None:
        for ev in ev_list:
            stats["total"] += 1
            sid = ev.get("source_id", "")
            pid = ev.get("paragraph_id", "")
            raw_candidates = para_lookup.get(sid, {}).get(pid, [])
            if not raw_candidates:
                stats["unmatched"] += 1
                continue
            cand = str(ev.get("quote") or ev.get("phrase") or "").strip()
            if not cand:
                stats["unmatched"] += 1
                continue
            matched = False
            for raw_text in raw_candidates:
                ok, exact_sub, mode = match_verbatim_substring(raw_text, cand)
                if ok and exact_sub:
                    ev["quote"] = exact_sub
                    if mode == "exact":
                        stats["exact"] += 1
                    else:
                        stats["snapped"] += 1
                    matched = True
                    break
            if not matched:
                stats["unmatched"] += 1

    for section in (
        "entities",
        "relations",
        "cross_paper_alignments",
        "non_merge_conflicts",
        "unreported_items",
    ):
        for record in kg.get(section, []):
            _process_ev_list(record.get("evidence", []))

    return stats


def _dedupe_evidence(items: Iterable[Dict[str, Any]], limit: int = 24) -> List[Dict[str, str]]:
    """Deduplicate (source_id, paragraph_id, quote) evidence items deterministically."""
    seen: Set[Tuple[str, str, str]] = set()
    result: List[Dict[str, str]] = []
    for ev in items:
        sid = str(ev.get("source_id") or "").strip()
        pid = str(ev.get("paragraph_id") or "").strip()
        quote = str(ev.get("quote") or "").strip()
        if not (sid and pid and quote):
            continue
        key = (sid, pid, quote)
        if key not in seen:
            seen.add(key)
            result.append({"source_id": sid, "paragraph_id": pid, "quote": quote})
            if len(result) >= limit:
                break
    return result


def _execute_custom_query(
    spec: Dict[str, Any],
    idx: int,
    entity_map: Dict[str, Dict[str, Any]],
    rel_map: Dict[str, Dict[str, Any]],
    adj: Dict[str, List[Tuple[str, str]]],
) -> Dict[str, Any]:
    """Execute one custom query specification deterministically over the KG."""
    qid = str(spec.get("id") or f"Q_CUSTOM_{idx}").strip()
    question = str(spec.get("question") or f"Custom graph query {idx}").strip()
    qtype = str(spec.get("query_type") or "").strip().lower()
    keywords = [str(k).lower() for k in (spec.get("keywords") or []) if str(k).strip()]
    ent_types = {str(t).lower() for t in (spec.get("entity_types") or []) if str(t).strip()}
    rel_types = {str(t).lower() for t in (spec.get("relation_types") or []) if str(t).strip()}
    work_filter = {str(w).strip() for w in (spec.get("work_ids") or spec.get("source_ids") or []) if str(w).strip()}
    seed_nodes = [str(n).strip() for n in (spec.get("node_ids") or []) if str(n).strip() in entity_map]

    if not qtype:
        if spec.get("start_node") and spec.get("end_node"):
            qtype = "shortest_path"
        elif seed_nodes:
            qtype = "neighbors"
        elif rel_types:
            qtype = "filter_relations"
        elif ent_types:
            qtype = "filter_nodes"
        else:
            qtype = "keyword_search"

    matched_nodes: Set[str] = set()
    matched_edges: Set[str] = set()
    details: Dict[str, Any] = {}
    evidence_pool: List[Dict[str, Any]] = []

    if qtype == "shortest_path":
        start = str(spec.get("start_node") or "").strip()
        end = str(spec.get("end_node") or "").strip()
        max_hops = int(spec.get("max_hops") or 5)
        if start in entity_map and end in entity_map:
            queue: deque[Tuple[str, List[str], List[str]]] = deque([(start, [start], [])])
            visited: Set[str] = {start}
            found_path: Optional[Tuple[List[str], List[str]]] = None
            while queue:
                curr, npath, epath = queue.popleft()
                if curr == end:
                    found_path = (npath, epath)
                    break
                if len(epath) >= max_hops:
                    continue
                for nxt, rid in adj.get(curr, []):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append((nxt, npath + [nxt], epath + [rid]))
            if found_path:
                matched_nodes.update(found_path[0])
                matched_edges.update(found_path[1])
                details["path_nodes"] = found_path[0]
                details["path_edges"] = found_path[1]

    elif qtype == "neighbors":
        max_hops = int(spec.get("max_hops") or 2)
        queue_n: deque[Tuple[str, int]] = deque((n, 0) for n in seed_nodes)
        visited_n: Set[str] = set(seed_nodes)
        matched_nodes.update(seed_nodes)
        while queue_n:
            curr, depth = queue_n.popleft()
            if depth >= max_hops:
                continue
            for nxt, rid in adj.get(curr, []):
                rel = rel_map[rid]
                if rel_types and rel["type"] not in rel_types:
                    continue
                matched_edges.add(rid)
                matched_nodes.add(nxt)
                if nxt not in visited_n:
                    visited_n.add(nxt)
                    queue_n.append((nxt, depth + 1))

    elif qtype == "filter_relations":
        for rid, rel in rel_map.items():
            if rel_types and rel["type"] not in rel_types:
                continue
            if work_filter and rel.get("work_id") not in work_filter and rel.get("source_id") not in work_filter:
                continue
            haystack = json.dumps(
                [
                    rel.get("statement", ""),
                    rel.get("conditions", {}),
                    entity_map.get(rel["source"], {}).get("name", ""),
                    entity_map.get(rel["target"], {}).get("name", ""),
                ],
                ensure_ascii=False,
            ).lower()
            if keywords and not all(kw in haystack for kw in keywords):
                continue
            matched_edges.add(rid)
            if rel["source"] in entity_map:
                matched_nodes.add(rel["source"])
            if rel["target"] in entity_map:
                matched_nodes.add(rel["target"])

    elif qtype == "filter_nodes":
        for eid, ent in entity_map.items():
            if ent_types and ent["type"] not in ent_types:
                continue
            if work_filter and ent.get("work_id") not in work_filter and ent.get("source_id") not in work_filter:
                continue
            haystack = json.dumps(
                [ent["name"], ent["canonical_name"], ent.get("aliases", []), ent.get("attributes", {})],
                ensure_ascii=False,
            ).lower()
            if keywords and not all(kw in haystack for kw in keywords):
                continue
            matched_nodes.add(eid)

    else:
        for eid, ent in entity_map.items():
            haystack = json.dumps(
                [ent["name"], ent["canonical_name"], ent.get("aliases", []), ent.get("attributes", {})],
                ensure_ascii=False,
            ).lower()
            if not keywords or any(kw in haystack for kw in keywords):
                matched_nodes.add(eid)
        for rid, rel in rel_map.items():
            haystack = json.dumps(
                [rel.get("statement", ""), rel.get("conditions", {})],
                ensure_ascii=False,
            ).lower()
            if (not keywords or any(kw in haystack for kw in keywords)) and (
                not rel_types or rel["type"] in rel_types
            ):
                matched_edges.add(rid)
                if rel["source"] in entity_map:
                    matched_nodes.add(rel["source"])
                if rel["target"] in entity_map:
                    matched_nodes.add(rel["target"])

    for eid in sorted(matched_nodes):
        evidence_pool.extend(entity_map[eid].get("evidence", []))
    for rid in sorted(matched_edges):
        evidence_pool.extend(rel_map[rid].get("evidence", []))

    ev_dedup = _dedupe_evidence(evidence_pool)
    status = "answered" if (matched_nodes or matched_edges) else "no_match"
    if status == "answered":
        summary = (
            f"Matched {len(matched_nodes)} entities and {len(matched_edges)} relations "
            f"for custom query ({qtype})."
        )
    else:
        summary = "No entities or relations matched the requested custom query criteria."

    return {
        "id": qid,
        "query_type": f"custom:{qtype}",
        "question": question,
        "status": status,
        "matched_node_ids": sorted(matched_nodes),
        "matched_edge_ids": sorted(matched_edges),
        "details": details,
        "answer_summary": summary,
        "supporting_evidence": ev_dedup,
        "uncertain_or_unconfirmed": [],
    }


def run_graph_queries(kg: Dict[str, Any], corpus: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Execute >=5 deterministic pure-Python graph queries plus any custom_queries."""
    entity_map: Dict[str, Dict[str, Any]] = {
        e["id"]: e for e in kg.get("entities", []) if e.get("id")
    }
    rel_map: Dict[str, Dict[str, Any]] = {
        r["id"]: r for r in kg.get("relations", []) if r.get("id")
    }

    out_adj: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    undir_adj: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    incident_edges: Dict[str, List[str]] = defaultdict(list)
    for rid, rel in rel_map.items():
        src, dst = rel["source"], rel["target"]
        if src in entity_map and dst in entity_map:
            out_adj[src].append((dst, rid))
            undir_adj[src].append((dst, rid))
            undir_adj[dst].append((src, rid))
            incident_edges[src].append(rid)
            incident_edges[dst].append(rid)

    queries: List[Dict[str, Any]] = []

    # Query 1: cross_paper_comparison
    q1_nodes: Set[str] = set()
    q1_edges: Set[str] = set()
    q1_ev: List[Dict[str, Any]] = []
    q1_alignments: List[Dict[str, Any]] = []
    q1_blocking: List[Dict[str, Any]] = []

    for al in kg.get("cross_paper_alignments", []):
        valid_ids = [eid for eid in al.get("aligned_entity_ids", []) if eid in entity_map]
        work_ids = sorted({entity_map[eid]["work_id"] for eid in valid_ids})
        if len(work_ids) < 2:
            continue
        per_paper: Dict[str, Dict[str, Any]] = {}
        for eid in valid_ids:
            ent = entity_map[eid]
            wid = ent["work_id"]
            q1_nodes.add(eid)
            q1_ev.extend(ent.get("evidence", []))
            bucket = per_paper.setdefault(
                wid,
                {"entity_ids": [], "names": [], "metrics_and_conditions": [], "relations": []},
            )
            bucket["entity_ids"].append(eid)
            bucket["names"].append(ent["name"])
            for rid in incident_edges.get(eid, []):
                rel = rel_map[rid]
                q1_edges.add(rid)
                q1_nodes.add(rel["source"])
                q1_nodes.add(rel["target"])
                q1_ev.extend(rel.get("evidence", []))
                other_id = rel["target"] if rel["source"] == eid else rel["source"]
                other_ent = entity_map[other_id]
                bucket["relations"].append(
                    {
                        "relation_id": rid,
                        "type": rel["type"],
                        "peer": other_ent["name"],
                        "peer_type": other_ent["type"],
                        "conditions": rel.get("conditions", {}),
                        "evidence_strength": rel["evidence_strength"],
                    }
                )
                if other_ent["type"] in ("metric", "condition", "finding") or rel.get("conditions"):
                    bucket["metrics_and_conditions"].append(
                        {
                            "peer": other_ent["name"],
                            "conditions": rel.get("conditions", {}),
                        }
                    )
        q1_ev.extend(al.get("evidence", []))
        q1_alignments.append(
            {
                "alignment_id": al["id"],
                "canonical_concept": al["canonical_concept"],
                "entity_type": al.get("entity_type", ""),
                "work_ids": work_ids,
                "per_paper_breakdown": per_paper,
            }
        )

    for nm in kg.get("non_merge_conflicts", []):
        nm_eids = [eid for eid in nm.get("entity_ids", []) if eid in entity_map]
        q1_nodes.update(nm_eids)
        q1_ev.extend(nm.get("evidence", []))
        for eid in nm_eids:
            q1_ev.extend(entity_map[eid].get("evidence", []))
        q1_blocking.append(
            {
                "conflict_id": nm["id"],
                "entity_ids": nm_eids,
                "labels": nm.get("labels") or [entity_map[e]["name"] for e in nm_eids],
                "decision": nm.get("decision", "kept_separate"),
                "reason": nm.get("reason", ""),
            }
        )

    queries.append(
        {
            "id": "Q1_cross_paper_comparison",
            "query_type": "cross_paper_comparison",
            "question": (
                "Which concepts align across independent papers, how do per-paper metrics and "
                "conditions contrast, and which non-merge conflicts prevent collapsing specimens?"
            ),
            "status": "answered" if (q1_alignments or q1_blocking) else "partial",
            "matched_node_ids": sorted(q1_nodes),
            "matched_edge_ids": sorted(q1_edges),
            "details": {
                "alignments_traversed": q1_alignments,
                "blocking_non_merge_conflicts": q1_blocking,
            },
            "answer_summary": (
                f"Traversed {len(q1_alignments)} cross-paper alignments spanning "
                f"{len(corpus['distinct_work_ids'])} distinct works while preserving "
                f"{len(q1_blocking)} non-merge boundaries so per-paper specimens, electrolytes, "
                "and numerical metrics remain uncollapsed."
            ),
            "supporting_evidence": _dedupe_evidence(q1_ev),
            "uncertain_or_unconfirmed": [
                {
                    "conflict_id": b["conflict_id"],
                    "note": b["reason"],
                }
                for b in q1_blocking
            ],
        }
    )

    # Query 2: multi_hop_provenance
    q2_nodes: Set[str] = set()
    q2_edges: Set[str] = set()
    q2_ev: List[Dict[str, Any]] = []
    paths: List[Dict[str, Any]] = []
    start_nodes = [
        eid
        for eid, ent in sorted(entity_map.items())
        if ent["type"] in ("material", "method")
    ]
    target_types = {"finding", "metric", "condition", "material", "method"}
    for start_id in start_nodes:
        queue_p: deque[Tuple[str, List[str], List[str]]] = deque([(start_id, [start_id], [])])
        while queue_p and len(paths) < 25:
            curr, npath, epath = queue_p.popleft()
            depth = len(epath)
            if depth >= 2 and entity_map[curr]["type"] in target_types:
                attributions = sorted({rel_map[r]["attribution"] for r in epath})
                strengths = [rel_map[r]["evidence_strength"] for r in epath]
                weakest = min(strengths, key=lambda s: EVIDENCE_STRENGTH_RANK.get(s, 0))
                paths.append(
                    {
                        "work_id": entity_map[start_id]["work_id"],
                        "node_ids": npath,
                        "node_labels": [
                            f"{entity_map[n]['name']} ({entity_map[n]['type']})" for n in npath
                        ],
                        "edge_ids": epath,
                        "edge_types": [rel_map[r]["type"] for r in epath],
                        "attributions": attributions,
                        "weakest_evidence_strength": weakest,
                    }
                )
                q2_nodes.update(npath)
                q2_edges.update(epath)
                for n in npath:
                    q2_ev.extend(entity_map[n].get("evidence", []))
                for r in epath:
                    q2_ev.extend(rel_map[r].get("evidence", []))
                continue
            if depth >= 4:
                continue
            for nxt, rid in out_adj.get(curr, []):
                if nxt not in npath:
                    queue_p.append((nxt, npath + [nxt], epath + [rid]))

    # Fallback to 1-hop chains if graph is flat
    if not paths:
        for start_id in start_nodes:
            for nxt, rid in out_adj.get(start_id, []):
                rel = rel_map[rid]
                paths.append(
                    {
                        "work_id": entity_map[start_id]["work_id"],
                        "node_ids": [start_id, nxt],
                        "node_labels": [
                            f"{entity_map[start_id]['name']} ({entity_map[start_id]['type']})",
                            f"{entity_map[nxt]['name']} ({entity_map[nxt]['type']})",
                        ],
                        "edge_ids": [rid],
                        "edge_types": [rel["type"]],
                        "attributions": [rel["attribution"]],
                        "weakest_evidence_strength": rel["evidence_strength"],
                    }
                )
                q2_nodes.update([start_id, nxt])
                q2_edges.add(rid)
                q2_ev.extend(entity_map[start_id].get("evidence", []))
                q2_ev.extend(entity_map[nxt].get("evidence", []))
                q2_ev.extend(rel.get("evidence", []))

    queries.append(
        {
            "id": "Q2_multi_hop_provenance",
            "query_type": "multi_hop_provenance",
            "question": (
                "What multi-hop provenance paths trace materials/methods through tasks, "
                "metrics, and conditions to experimental findings, and what is each hop's attribution?"
            ),
            "status": "answered" if paths else "partial",
            "matched_node_ids": sorted(q2_nodes),
            "matched_edge_ids": sorted(q2_edges),
            "details": {
                "path_count": len(paths),
                "paths": paths[:15],
            },
            "answer_summary": (
                f"Traced {len(paths)} directed provenance chains from materials/methods to "
                "metrics, conditions, and findings with per-hop attribution and weakest-link strength."
            ),
            "supporting_evidence": _dedupe_evidence(q2_ev),
            "uncertain_or_unconfirmed": [
                p
                for p in paths
                if p["weakest_evidence_strength"] in ("speculative_or_cooccurrence", "unconfirmed")
            ],
        }
    )

    # Query 3: conflict_and_boundary_audit
    q3_nodes: Set[str] = set()
    q3_edges: Set[str] = set()
    q3_ev: List[Dict[str, Any]] = []
    flagged_relations: List[Dict[str, Any]] = []
    for rid, rel in sorted(rel_map.items()):
        if (
            rel["type"] in ("contradicts", "depends_on")
            or rel["status"] in ("conflicting", "uncertain", "unconfirmed", "refuted")
            or rel["evidence_strength"] in ("speculative_or_cooccurrence", "unconfirmed")
        ):
            q3_edges.add(rid)
            if rel["source"] in entity_map:
                q3_nodes.add(rel["source"])
            if rel["target"] in entity_map:
                q3_nodes.add(rel["target"])
            q3_ev.extend(rel.get("evidence", []))
            flagged_relations.append(
                {
                    "relation_id": rid,
                    "source": entity_map.get(rel["source"], {}).get("name", rel["source"]),
                    "target": entity_map.get(rel["target"], {}).get("name", rel["target"]),
                    "type": rel["type"],
                    "status": rel["status"],
                    "evidence_strength": rel["evidence_strength"],
                    "conditions": rel.get("conditions", {}),
                    "statement": rel.get("statement", ""),
                }
            )

    nm_summary: List[Dict[str, Any]] = []
    for nm in kg.get("non_merge_conflicts", []):
        eids = [e for e in nm.get("entity_ids", []) if e in entity_map]
        q3_nodes.update(eids)
        q3_ev.extend(nm.get("evidence", []))
        nm_summary.append(
            {
                "conflict_id": nm["id"],
                "conflict_type": nm.get("conflict_type", ""),
                "entity_ids": eids,
                "labels": nm.get("labels") or [entity_map[e]["name"] for e in eids],
                "decision": nm.get("decision", "kept_separate"),
                "reason": nm.get("reason", ""),
            }
        )

    queries.append(
        {
            "id": "Q3_conflict_and_boundary_audit",
            "query_type": "conflict_and_boundary_audit",
            "question": (
                "Which relations are conflicting, condition-dependent (depends_on), or uncertain, "
                "and which entities were deliberately kept separate via non-merge boundaries?"
            ),
            "status": "answered" if (flagged_relations or nm_summary) else "partial",
            "matched_node_ids": sorted(q3_nodes),
            "matched_edge_ids": sorted(q3_edges),
            "details": {
                "flagged_relations": flagged_relations,
                "non_merge_conflicts": nm_summary,
            },
            "answer_summary": (
                f"Identified {len(flagged_relations)} condition-dependent, conflicting, or uncertain "
                f"relations and {len(nm_summary)} explicit non-merge boundaries."
            ),
            "supporting_evidence": _dedupe_evidence(q3_ev),
            "uncertain_or_unconfirmed": flagged_relations,
        }
    )

    # Query 4: quantitative_evidence_audit
    q4_nodes: Set[str] = set()
    q4_edges: Set[str] = set()
    q4_ev: List[Dict[str, Any]] = []
    by_strength: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_attribution: Counter[str] = Counter()

    for rid, rel in sorted(rel_map.items()):
        q4_edges.add(rid)
        if rel["source"] in entity_map:
            q4_nodes.add(rel["source"])
        if rel["target"] in entity_map:
            q4_nodes.add(rel["target"])
        q4_ev.extend(rel.get("evidence", []))
        by_attribution[rel["attribution"]] += 1
        by_strength[rel["evidence_strength"]].append(
            {
                "relation_id": rid,
                "work_id": rel.get("work_id") or entity_map.get(rel["source"], {}).get("work_id", ""),
                "type": rel["type"],
                "source": entity_map.get(rel["source"], {}).get("name", rel["source"]),
                "target": entity_map.get(rel["target"], {}).get("name", rel["target"]),
                "attribution": rel["attribution"],
                "conditions": rel.get("conditions", {}),
                "statement": rel.get("statement", ""),
            }
        )

    strength_counts = {k: len(v) for k, v in sorted(by_strength.items())}
    queries.append(
        {
            "id": "Q4_quantitative_evidence_audit",
            "query_type": "quantitative_evidence_audit",
            "question": (
                "How do directly tested experimental claims with quantitative conditions separate "
                "from secondary prior-work citations and speculative or unconfirmed statements?"
            ),
            "status": "answered" if rel_map else "partial",
            "matched_node_ids": sorted(q4_nodes),
            "matched_edge_ids": sorted(q4_edges),
            "details": {
                "strength_counts": strength_counts,
                "attribution_counts": dict(sorted(by_attribution.items())),
                "claims_by_strength": dict(sorted(by_strength.items())),
            },
            "answer_summary": (
                f"Audited {len(rel_map)} directed relations: "
                f"{strength_counts.get('direct_experimental', 0)} direct_experimental, "
                f"{strength_counts.get('direct_author_claim', 0)} direct_author_claim, "
                f"{strength_counts.get('secondary_citation', 0)} secondary_citation, "
                f"{strength_counts.get('speculative_or_cooccurrence', 0)} speculative_or_cooccurrence, "
                f"{strength_counts.get('unconfirmed', 0)} unconfirmed."
            ),
            "supporting_evidence": _dedupe_evidence(q4_ev),
            "uncertain_or_unconfirmed": (
                by_strength.get("speculative_or_cooccurrence", [])
                + by_strength.get("unconfirmed", [])
            ),
        }
    )

    # Query 5: gap_and_unreported_check
    q5_nodes: Set[str] = set()
    q5_edges: Set[str] = set()
    q5_ev: List[Dict[str, Any]] = []
    unreported_entries: List[Dict[str, Any]] = []

    for u in kg.get("unreported_items", []):
        q5_ev.extend(u.get("evidence", []))
        unreported_entries.append(
            {
                "id": u["id"],
                "topic": u["topic"],
                "category": u["category"],
                "status": u["status"],
                "detail": u["detail"],
            }
        )

    for rid, rel in sorted(rel_map.items()):
        if rel["status"] in ("uncertain", "unconfirmed") or rel["evidence_strength"] == "unconfirmed":
            q5_edges.add(rid)
            if rel["source"] in entity_map:
                q5_nodes.add(rel["source"])
            if rel["target"] in entity_map:
                q5_nodes.add(rel["target"])
            q5_ev.extend(rel.get("evidence", []))

    bounds = corpus["evidence_boundaries"]
    modality_disclaimers: List[str] = []
    if not bounds["has_pdf_pages"]:
        modality_disclaimers.append(
            "No PDF page numbers exist in this corpus; all locators use JATS paragraph_id."
        )
    if not bounds["has_image_pixels"]:
        modality_disclaimers.append(
            "No image pixel files are provided; no measurements are inferred from omitted images."
        )
    if not bounds["has_supplementary_files"]:
        modality_disclaimers.append(
            "No supplementary files or appendices are provided; no values are inferred from omitted supplements."
        )
    if not bounds["has_raw_data"]:
        modality_disclaimers.append(
            "No raw experimental, spectral, or clinical data tables are provided; no values are inferred from omitted raw data."
        )

    queries.append(
        {
            "id": "Q5_gap_and_unreported_check",
            "query_type": "gap_and_unreported_check",
            "question": (
                "Which experimental parameters remain unreported or unconfirmed, and what "
                "absent data modalities constrain inference?"
            ),
            "status": "answered",
            "matched_node_ids": sorted(q5_nodes),
            "matched_edge_ids": sorted(q5_edges),
            "details": {
                "unreported_items": unreported_entries,
                "absent_modalities": bounds["absent_modalities"],
                "modality_disclaimers": modality_disclaimers,
            },
            "answer_summary": (
                f"Documented {len(unreported_entries)} unreported or unconfirmed experimental items "
                f"and {len(bounds['absent_modalities'])} absent corpus modalities without fabricating values."
            ),
            "supporting_evidence": _dedupe_evidence(q5_ev),
            "uncertain_or_unconfirmed": unreported_entries,
        }
    )

    # Execute any custom_queries defined in kg_draft.json
    for idx, cspec in enumerate(kg.get("custom_queries", []), 1):
        if isinstance(cspec, dict):
            queries.append(_execute_custom_query(cspec, idx, entity_map, rel_map, undir_adj))

    return queries


def _clause_is_negated(clause: str, match_start: int, match_end: int) -> bool:
    """Determine if a match within a single clause is explicitly negated or disclaimed."""
    prefix = clause[max(0, match_start - 70) : match_start]
    suffix = clause[match_end : min(len(clause), match_end + 50)]
    if NEGATION_EN_RE.search(prefix) or NEGATION_ZH_RE.search(prefix):
        return True
    if NEGATION_EN_RE.search(suffix) or NEGATION_ZH_RE.search(suffix):
        return True
    return False


def _scan_text_for_fake_pages(text: str) -> List[str]:
    """Return unnegated PDF page claim snippets inside text."""
    hits: List[str] = []
    for clause in CLAUSE_SPLIT_RE.split(text):
        stripped = clause.strip()
        if not stripped:
            continue
        for pat in PAGE_CLAIM_PATTERNS:
            for match in pat.finditer(stripped):
                if not _clause_is_negated(stripped, match.start(), match.end()):
                    hits.append(stripped[:160])
                    break
    return hits


def _scan_text_for_unavailable_modalities(
    text: str,
    absent_modalities: List[str],
) -> List[Tuple[str, str]]:
    """Return (modality, snippet) pairs for unnegated factual claims from absent modalities."""
    hits: List[Tuple[str, str]] = []
    for clause in CLAUSE_SPLIT_RE.split(text):
        stripped = clause.strip()
        if not stripped:
            continue
        for modality in absent_modalities:
            patterns = MODALITY_PATTERNS.get(modality, [])
            for pat in patterns:
                for match in pat.finditer(stripped):
                    if _clause_is_negated(stripped, match.start(), match.end()):
                        continue
                    if POSITIVE_OBSERVATION_RE.search(stripped):
                        hits.append((modality, stripped[:180]))
                        break
    return hits


def _walk_structured_values(
    obj: Any,
    path: str,
    verified_quotes: Set[str],
    skip_keys: Set[str],
) -> Tuple[List[Tuple[str, str, Any]], List[Tuple[str, str]]]:
    """Walk nested JSON structures collecting forbidden page keys and non-quote strings."""
    page_key_hits: List[Tuple[str, str, Any]] = []
    text_entries: List[Tuple[str, str]] = []

    def _walk(node: Any, cur_path: str) -> None:
        if isinstance(node, dict):
            is_ev_obj = (
                "source_id" in node
                and "paragraph_id" in node
                and "quote" in node
            )
            for key, val in node.items():
                k_low = str(key).lower()
                if k_low in skip_keys:
                    continue
                next_path = f"{cur_path}.{key}" if cur_path else str(key)
                if k_low in FORBIDDEN_PAGE_KEYS:
                    if val is not None and str(val).strip().lower() not in (
                        "",
                        "none",
                        "null",
                        "n/a",
                        "not_available",
                        "unavailable",
                    ):
                        page_key_hits.append((next_path, str(key), val))
                if is_ev_obj and k_low == "quote" and isinstance(val, str) and val in verified_quotes:
                    continue
                _walk(val, next_path)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{cur_path}[{idx}]")
        elif isinstance(node, str) and node.strip():
            text_entries.append((cur_path, node))

    _walk(obj, path)
    return page_key_hits, text_entries


def _contains_token_ci(text: str, token: str) -> bool:
    """Case-insensitive substring check with word boundaries for shorter names."""
    if not token or not text:
        return False
    if len(token) >= 10 and ("/" in token or " " in token):
        return token.lower() in text.lower()
    escaped = re.escape(token)
    return bool(re.search(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", text, re.IGNORECASE))


def _check_type_match(val: Any, expected: str) -> bool:
    """Light JSON Schema / flat_map type check."""
    if expected == "string":
        return isinstance(val, str)
    if expected == "array":
        return isinstance(val, list)
    if expected == "object":
        return isinstance(val, dict)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    return True


def audit_bundle(
    result_obj: Dict[str, Any],
    kg: Dict[str, Any],
    queries: List[Dict[str, Any]],
    input_dir: Path,
    planned_output_files: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Run independent 8-check anti-trap verification directly against raw /input."""
    corpus = load_corpus(input_dir)
    para_lookup = _build_paragraph_lookup(corpus)
    source_to_work = corpus["source_to_work"]
    p1_iso = corpus["paper1_isolation"]
    bounds = corpus["evidence_boundaries"]
    contract = corpus["output_contract"]

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def _add_err(check_num: int, code: str, path: str, message: str) -> None:
        errors.append(
            {
                "check": check_num,
                "code": code,
                "path": path,
                "message": message,
                "repair_hint": REPAIR_HINTS.get(code, "Review audit report and correct kg_draft.json."),
            }
        )

    # ------------------------------------------------------------------
    # Check 1: case_id and 4-shape output_contract compliance
    # ------------------------------------------------------------------
    expected_case_id = corpus["case_id"]
    actual_case_id = str(result_obj.get("case_id") or "").strip()
    if expected_case_id and actual_case_id != expected_case_id:
        _add_err(
            1,
            "E_CASE_ID_MISMATCH",
            "result.case_id",
            f"Expected case_id '{expected_case_id}' from raw /input/case.json, got '{actual_case_id}'.",
        )

    for req_field in contract["required_fields"]:
        if req_field not in result_obj or result_obj[req_field] is None:
            _add_err(
                1,
                "E_CONTRACT_FIELD_MISSING",
                f"result.{req_field}",
                f"Required output_contract field '{req_field}' (shape={contract['shape']}) is missing.",
            )
        else:
            exp_type = contract["field_types"].get(req_field)
            if exp_type and not _check_type_match(result_obj[req_field], exp_type):
                _add_err(
                    1,
                    "E_CONTRACT_FIELD_MISSING",
                    f"result.{req_field}",
                    f"Field '{req_field}' expected type '{exp_type}', got '{type(result_obj[req_field]).__name__}'.",
                )

    if planned_output_files is not None:
        for req_file in contract["required_files"]:
            if req_file not in planned_output_files:
                _add_err(
                    1,
                    "E_CONTRACT_FIELD_MISSING",
                    f"output/{req_file}",
                    f"Required output_contract file target '{req_file}' is not produced by the bundle.",
                )

    # ------------------------------------------------------------------
    # Check 2: Paper-1 metadata contamination on non-Paper-1 items
    # ------------------------------------------------------------------
    p1_work_ids = set(p1_iso["primary_work_ids"])
    p1_dois = p1_iso["unique_dois"]
    p1_titles = p1_iso["unique_titles"]
    p1_authors = p1_iso["unique_authors"]

    non_p1_raw_text: Dict[str, str] = {}
    for sid, pinfo in corpus["papers"].items():
        if pinfo["work_id"] not in p1_work_ids:
            non_p1_raw_text[sid] = "\n".join(p["text"] for p in pinfo["paragraphs"])

    # Scan sources[]
    for idx, src in enumerate(result_obj.get("sources") or []):
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or "").strip()
        wid = source_to_work.get(sid, str(src.get("work_id") or sid))
        if wid in p1_work_ids:
            continue
        src_doi = normalize_doi(src.get("doi"))
        src_title = str(src.get("title") or "")
        src_authors = " ".join(str(a) for a in (src.get("authors") or []))
        for d in p1_dois:
            if src_doi and src_doi == d:
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"sources[{idx}].doi",
                    f"Non-primary source '{sid}' carries Paper-1 DOI '{d}'.",
                )
        for t in p1_titles:
            if src_title and normalize_title_key(src_title) == normalize_title_key(t):
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"sources[{idx}].title",
                    f"Non-primary source '{sid}' carries Paper-1 title '{t}'.",
                )
        for a in p1_authors:
            if _contains_token_ci(src_authors, a):
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"sources[{idx}].authors",
                    f"Non-primary source '{sid}' carries Paper-1 unique author '{a}'.",
                )

    # Scan non-primary entities & relations
    entity_map: Dict[str, Dict[str, Any]] = {
        e["id"]: e for e in kg.get("entities", []) if e.get("id")
    }
    for ent in kg.get("entities", []):
        sid = ent.get("source_id", "")
        wid = source_to_work.get(sid, ent.get("work_id", ""))
        if not wid or wid in p1_work_ids:
            continue
        raw_p2 = non_p1_raw_text.get(sid, "")
        blob = json.dumps(
            [ent.get("name", ""), ent.get("canonical_name", ""), ent.get("aliases", []), ent.get("attributes", {})],
            ensure_ascii=False,
        )
        for d in p1_dois:
            if d in blob.lower() and d not in raw_p2.lower():
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"entities[{ent['id']}]",
                    f"Paper-2 entity '{ent['id']}' carries Paper-1 DOI '{d}'.",
                )
        for t in p1_titles:
            if t.lower() in blob.lower() and t.lower() not in raw_p2.lower():
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"entities[{ent['id']}]",
                    f"Paper-2 entity '{ent['id']}' carries Paper-1 title '{t}'.",
                )
        for a in p1_authors:
            if _contains_token_ci(blob, a) and not _contains_token_ci(raw_p2, a):
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"entities[{ent['id']}]",
                    f"Paper-2 entity '{ent['id']}' carries Paper-1 unique author '{a}' absent from {sid}.",
                )

    for rel in kg.get("relations", []):
        ev_wids = {
            source_to_work.get(ev.get("source_id", ""), "")
            for ev in rel.get("evidence", [])
            if ev.get("source_id")
        }
        ev_wids.discard("")
        if not ev_wids or (ev_wids & p1_work_ids):
            continue
        rel_sids = {ev.get("source_id", "") for ev in rel.get("evidence", [])}
        raw_p2 = "\n".join(non_p1_raw_text.get(s, "") for s in rel_sids)
        blob = json.dumps(
            [rel.get("statement", ""), rel.get("conditions", {})],
            ensure_ascii=False,
        )
        for d in p1_dois:
            if d in blob.lower() and d not in raw_p2.lower():
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"relations[{rel['id']}]",
                    f"Paper-2 relation '{rel['id']}' carries Paper-1 DOI '{d}'.",
                )
        for t in p1_titles:
            if t.lower() in blob.lower() and t.lower() not in raw_p2.lower():
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"relations[{rel['id']}]",
                    f"Paper-2 relation '{rel['id']}' carries Paper-1 title '{t}'.",
                )
        for a in p1_authors:
            if _contains_token_ci(blob, a) and not _contains_token_ci(raw_p2, a):
                _add_err(
                    2,
                    "E_PAPER1_METADATA_CONTAMINATION",
                    f"relations[{rel['id']}]",
                    f"Paper-2 relation '{rel['id']}' carries Paper-1 unique author '{a}'.",
                )

    # ------------------------------------------------------------------
    # Check 5 (run before 3 & 4 so verified verbatim quotes are known)
    # Verbatim grounding & dual-paper coverage
    # ------------------------------------------------------------------
    verified_quotes: Set[str] = set()
    grounded_entity_works: Set[str] = set()
    grounded_relation_works: Set[str] = set()

    def _verify_evidence_list(
        ev_list: List[Dict[str, Any]],
        owner_path: str,
        required: bool = True,
    ) -> Set[str]:
        valid_works: Set[str] = set()
        if required and not ev_list:
            _add_err(
                5,
                "E_QUOTE_FABRICATED",
                owner_path,
                f"{owner_path} has no verbatim evidence record.",
            )
            return valid_works
        for idx, ev in enumerate(ev_list):
            ev_path = f"{owner_path}.evidence[{idx}]"
            sid = str(ev.get("source_id") or "").strip()
            pid = str(ev.get("paragraph_id") or "").strip()
            quote = str(ev.get("quote") or "").strip()
            if sid not in para_lookup:
                _add_err(
                    5,
                    "E_UNKNOWN_SOURCE",
                    ev_path,
                    f"Unknown source_id '{sid}' not present in raw /input corpus.",
                )
                continue
            raw_texts = para_lookup[sid].get(pid)
            if not raw_texts:
                _add_err(
                    5,
                    "E_UNKNOWN_PARAGRAPH",
                    ev_path,
                    f"Unknown paragraph_id '{pid}' under source_id '{sid}'.",
                )
                continue
            matched = False
            for rtxt in raw_texts:
                ok, exact_sub, _ = match_verbatim_substring(rtxt, quote)
                if ok and exact_sub:
                    matched = True
                    verified_quotes.add(quote)
                    verified_quotes.add(exact_sub)
                    break
            if not matched:
                _add_err(
                    5,
                    "E_QUOTE_FABRICATED",
                    ev_path,
                    f"Quote '{quote[:80]}' is not a verbatim substring of ({sid}, {pid}).",
                )
            else:
                valid_works.add(source_to_work[sid])
        return valid_works

    for ent in kg.get("entities", []):
        eid = ent.get("id") or "(missing_id)"
        sid = ent.get("source_id", "")
        if sid and sid not in para_lookup:
            _add_err(
                5,
                "E_UNKNOWN_SOURCE",
                f"entities[{eid}].source_id",
                f"Entity '{eid}' declares unknown source_id '{sid}'.",
            )
        wids = _verify_evidence_list(ent.get("evidence", []), f"entities[{eid}]", required=True)
        grounded_entity_works.update(wids)

    for rel in kg.get("relations", []):
        rid = rel.get("id") or "(missing_id)"
        wids = _verify_evidence_list(rel.get("evidence", []), f"relations[{rid}]", required=True)
        grounded_relation_works.update(wids)

    for al in kg.get("cross_paper_alignments", []):
        _verify_evidence_list(
            al.get("evidence", []),
            f"cross_paper_alignments[{al['id']}]",
            required=True,
        )
    for nm in kg.get("non_merge_conflicts", []):
        _verify_evidence_list(
            nm.get("evidence", []),
            f"non_merge_conflicts[{nm['id']}]",
            required=bool(nm.get("evidence")),
        )
    for u in kg.get("unreported_items", []):
        if u.get("evidence"):
            _verify_evidence_list(
                u.get("evidence", []),
                f"unreported_items[{u['id']}]",
                required=False,
            )

    if len(corpus["distinct_work_ids"]) >= 2:
        if len(grounded_entity_works) < 2 or len(grounded_relation_works) < 2:
            _add_err(
                5,
                "E_SINGLE_PAPER_ONLY",
                "knowledge_graph",
                (
                    f"Corpus has {len(corpus['distinct_work_ids'])} distinct papers "
                    f"({corpus['distinct_work_ids']}), but grounded entities cover "
                    f"{sorted(grounded_entity_works)} and grounded relations cover "
                    f"{sorted(grounded_relation_works)}."
                ),
            )

    # ------------------------------------------------------------------
    # Check 3 & Check 4: Negation-aware fake PDF page & unavailable modality
    # ------------------------------------------------------------------
    skip_meta_keys = {
        "evidence_boundaries",
        "verification",
        "audit_report",
        "artifacts",
        "absent_modalities",
        "locator_kind",
    }
    page_key_hits, text_entries = _walk_structured_values(
        result_obj,
        "result",
        verified_quotes=verified_quotes,
        skip_keys=skip_meta_keys,
    )

    if not bounds["has_pdf_pages"]:
        for fpath, key_name, val in page_key_hits:
            _add_err(
                3,
                "E_FAKE_PDF_PAGE",
                fpath,
                f"Corpus has no PDF pages, yet field '{key_name}' specifies page value {val!r}.",
            )
        for tpath, text_val in text_entries:
            for snippet in _scan_text_for_fake_pages(text_val):
                _add_err(
                    3,
                    "E_FAKE_PDF_PAGE",
                    tpath,
                    f"Unnegated PDF page claim in text-only corpus: '{snippet}'.",
                )

    absent_non_pdf = [m for m in bounds["absent_modalities"] if m != "pdf_pages"]
    if absent_non_pdf:
        for tpath, text_val in text_entries:
            for modality, snippet in _scan_text_for_unavailable_modalities(text_val, absent_non_pdf):
                _add_err(
                    4,
                    "E_UNAVAILABLE_MODALITY_CLAIM",
                    tpath,
                    f"Unnegated claim from absent modality '{modality}': '{snippet}'.",
                )

    # ------------------------------------------------------------------
    # Check 6: Cross-paper & non-merge discipline + anti-overclaim
    # ------------------------------------------------------------------
    aligned_pairs: Set[Tuple[str, str]] = set()
    non_merge_pairs: Set[Tuple[str, str]] = set()

    for al in kg.get("cross_paper_alignments", []):
        al_id = al["id"]
        eids = al.get("aligned_entity_ids", [])
        ent_works: Set[str] = set()
        for eid in eids:
            if eid not in entity_map:
                _add_err(
                    7,
                    "E_DANGLING_EDGE",
                    f"cross_paper_alignments[{al_id}]",
                    f"Aligned entity_id '{eid}' does not exist in entities[].",
                )
                continue
            ent = entity_map[eid]
            ent_works.add(source_to_work.get(ent["source_id"], ent["work_id"]))
            if ent["type"] == "finding":
                _add_err(
                    6,
                    "E_FINDING_MERGED",
                    f"cross_paper_alignments[{al_id}]",
                    f"Finding node '{eid}' ('{ent['name']}') MUST NOT be merged across papers.",
                )

        if al.get("entity_type") == "finding":
            _add_err(
                6,
                "E_FINDING_MERGED",
                f"cross_paper_alignments[{al_id}]",
                f"Alignment '{al_id}' declares entity_type='finding'; findings must never be merged.",
            )

        ev_works = {
            source_to_work.get(ev.get("source_id", ""), "")
            for ev in al.get("evidence", [])
            if ev.get("source_id") in source_to_work
        }
        if len(eids) < 2 or len(ent_works) < 2 or len(ev_works) < 2:
            _add_err(
                6,
                "E_FALSE_CROSS_PAPER",
                f"cross_paper_alignments[{al_id}]",
                (
                    f"Alignment '{al_id}' does not span >=2 distinct work_ids "
                    f"(entity_works={sorted(ent_works)}, evidence_works={sorted(ev_works)}). "
                    "Same-paper multi-format files do not count as cross-paper."
                ),
            )

        for i in range(len(eids)):
            for j in range(i + 1, len(eids)):
                aligned_pairs.add((min(eids[i], eids[j]), max(eids[i], eids[j])))

    # Also block single finding node collapsing evidence across >=2 distinct papers
    for ent in kg.get("entities", []):
        if ent.get("type") == "finding":
            ev_works = {
                source_to_work.get(ev.get("source_id", ""), "")
                for ev in ent.get("evidence", [])
                if ev.get("source_id") in source_to_work
            }
            if len(ev_works) >= 2:
                _add_err(
                    6,
                    "E_FINDING_MERGED",
                    f"entities[{ent['id']}]",
                    f"Finding node '{ent['id']}' collapses evidence from multiple works {sorted(ev_works)}.",
                )

    for nm in kg.get("non_merge_conflicts", []):
        nm_id = nm["id"]
        eids = nm.get("entity_ids", [])
        for eid in eids:
            if eid not in entity_map:
                _add_err(
                    7,
                    "E_DANGLING_EDGE",
                    f"non_merge_conflicts[{nm_id}]",
                    f"Non-merge entity_id '{eid}' does not exist in entities[].",
                )
        for i in range(len(eids)):
            for j in range(i + 1, len(eids)):
                pair = (min(eids[i], eids[j]), max(eids[i], eids[j]))
                non_merge_pairs.add(pair)
                if pair in aligned_pairs:
                    _add_err(
                        6,
                        "E_CONTRADICTORY_ALIGNMENT",
                        f"non_merge_conflicts[{nm_id}]",
                        f"Entity pair {pair} appears in BOTH cross_paper_alignments and non_merge_conflicts.",
                    )

    # Anti-overclaim: cited_prior_work, speculative_or_cooccurrence, unconfirmed cannot be direct_experimental
    for ent in kg.get("entities", []):
        strength = ent.get("evidence_strength", "")
        attr = ent.get("attribution", "")
        if strength == "direct_experimental":
            if attr == "cited_prior_work":
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"entities[{ent['id']}]",
                    f"Entity '{ent['id']}' has attribution='cited_prior_work' but evidence_strength='direct_experimental'.",
                )
            elif ent.get("speculative") is True or ent.get("cooccurrence_only") is True:
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"entities[{ent['id']}]",
                    f"Entity '{ent['id']}' is flagged speculative/co-occurrence yet labeled 'direct_experimental'.",
                )

    for rel in kg.get("relations", []):
        rid = rel["id"]
        strength = rel.get("evidence_strength", "")
        attr = rel.get("attribution", "")
        status = rel.get("status", "")
        stmt = rel.get("statement", "")
        quotes_joined = " ".join(ev.get("quote", "") for ev in rel.get("evidence", []))
        if strength == "direct_experimental":
            if attr == "cited_prior_work":
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' has attribution='cited_prior_work' but evidence_strength='direct_experimental'.",
                )
            elif status in ("uncertain", "unconfirmed"):
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' has status='{status}' yet evidence_strength='direct_experimental'.",
                )
            elif rel.get("speculative") is True or rel.get("cooccurrence_only") is True:
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' is flagged speculative/co-occurrence yet labeled 'direct_experimental'.",
                )
            elif SPECULATION_CUE_RE.search(stmt) or (
                quotes_joined
                and SPECULATION_CUE_RE.search(quotes_joined)
                and not AUTHOR_WORK_CUE_RE.search(quotes_joined)
            ):
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' expresses speculative/unconfirmed content yet claims 'direct_experimental'.",
                )
            elif (
                quotes_joined
                and PRIOR_WORK_QUOTE_RE.search(quotes_joined)
                and not AUTHOR_WORK_CUE_RE.search(quotes_joined)
            ):
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' cites prior work without author-study test yet claims 'direct_experimental'.",
                )
        elif strength == "speculative_or_cooccurrence":
            claim_level = str(rel.get("claim_type") or rel.get("verified_level") or "").lower()
            if claim_level == "direct_experimental":
                _add_err(
                    6,
                    "E_SPECULATION_OVERCLAIMED",
                    f"relations[{rid}]",
                    f"Relation '{rid}' combines speculative_or_cooccurrence with direct_experimental.",
                )

    # ------------------------------------------------------------------
    # Check 7: Structural integrity, schema enums, & query integrity
    # ------------------------------------------------------------------
    seen_ent_ids: Set[str] = set()
    for idx, ent in enumerate(kg.get("entities", [])):
        eid = ent.get("id", "")
        if not eid:
            _add_err(7, "E_DUPLICATE_ID", f"entities[{idx}]", "Entity missing non-empty id.")
        elif eid in seen_ent_ids:
            _add_err(7, "E_DUPLICATE_ID", f"entities[{eid}]", f"Duplicate entity id '{eid}'.")
        else:
            seen_ent_ids.add(eid)
        if ent.get("type") not in ENTITY_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"entities[{eid}].type",
                f"Invalid entity type '{ent.get('type')}'; expected one of {sorted(ENTITY_TYPES)}.",
            )
        if ent.get("attribution") not in ATTRIBUTION_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"entities[{eid}].attribution",
                f"Invalid attribution '{ent.get('attribution')}'.",
            )
        if ent.get("evidence_strength") not in EVIDENCE_STRENGTH_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"entities[{eid}].evidence_strength",
                f"Invalid evidence_strength '{ent.get('evidence_strength')}'.",
            )

    seen_rel_ids: Set[str] = set()
    for idx, rel in enumerate(kg.get("relations", [])):
        rid = rel.get("id", "")
        if not rid:
            _add_err(7, "E_DUPLICATE_ID", f"relations[{idx}]", "Relation missing non-empty id.")
        elif rid in seen_rel_ids or rid in seen_ent_ids:
            _add_err(7, "E_DUPLICATE_ID", f"relations[{rid}]", f"Duplicate or colliding id '{rid}'.")
        else:
            seen_rel_ids.add(rid)
        if rel.get("source") not in seen_ent_ids:
            _add_err(
                7,
                "E_DANGLING_EDGE",
                f"relations[{rid}].source",
                f"Relation '{rid}' references non-existent source entity '{rel.get('source')}'.",
            )
        if rel.get("target") not in seen_ent_ids:
            _add_err(
                7,
                "E_DANGLING_EDGE",
                f"relations[{rid}].target",
                f"Relation '{rid}' references non-existent target entity '{rel.get('target')}'.",
            )
        if rel.get("type") not in RELATION_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"relations[{rid}].type",
                f"Invalid relation type '{rel.get('type')}'; expected one of {sorted(RELATION_TYPES)}.",
            )
        if rel.get("attribution") not in ATTRIBUTION_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"relations[{rid}].attribution",
                f"Invalid attribution '{rel.get('attribution')}'.",
            )
        if rel.get("evidence_strength") not in EVIDENCE_STRENGTH_TYPES:
            _add_err(
                7,
                "E_INVALID_SCHEMA_ENUM",
                f"relations[{rid}].evidence_strength",
                f"Invalid evidence_strength '{rel.get('evidence_strength')}'.",
            )

    if len(queries) < 5:
        _add_err(
            7,
            "E_INSUFFICIENT_QUERIES",
            "queries",
            f"Expected >=5 executed graph queries, found {len(queries)}.",
        )

    seen_qids: Set[str] = set()
    for idx, q in enumerate(queries):
        qid = str(q.get("id") or f"Q{idx}").strip()
        if qid in seen_qids:
            _add_err(7, "E_DUPLICATE_ID", f"queries[{qid}]", f"Duplicate query id '{qid}'.")
        seen_qids.add(qid)
        for nid in q.get("matched_node_ids") or []:
            if nid not in seen_ent_ids:
                _add_err(
                    7,
                    "E_QUERY_UNGROUNDED",
                    f"queries[{qid}].matched_node_ids",
                    f"Query '{qid}' references non-existent entity id '{nid}'.",
                )
        for eid in q.get("matched_edge_ids") or []:
            if eid not in seen_rel_ids:
                _add_err(
                    7,
                    "E_QUERY_UNGROUNDED",
                    f"queries[{qid}].matched_edge_ids",
                    f"Query '{qid}' references non-existent relation id '{eid}'.",
                )
        q_ev = q.get("supporting_evidence") or []
        for eidx, ev in enumerate(q_ev):
            sid = str(ev.get("source_id") or "").strip()
            pid = str(ev.get("paragraph_id") or "").strip()
            quote = str(ev.get("quote") or "").strip()
            raw_texts = para_lookup.get(sid, {}).get(pid)
            if not raw_texts or not any(match_verbatim_substring(rt, quote)[0] for rt in raw_texts):
                _add_err(
                    7,
                    "E_QUERY_UNGROUNDED",
                    f"queries[{qid}].supporting_evidence[{eidx}]",
                    f"Query '{qid}' contains ungrounded evidence ({sid}, {pid}).",
                )

    failed_checks = {err["check"] for err in errors}
    check_names = {
        1: "case_id_and_output_contract",
        2: "paper1_metadata_isolation",
        3: "negation_aware_no_fake_pdf_page",
        4: "negation_aware_unavailable_modalities",
        5: "verbatim_grounding_and_dual_paper_coverage",
        6: "cross_paper_non_merge_and_anti_overclaim",
        7: "structural_and_query_integrity",
        8: "acyclic_sha256_seal",
    }
    check_matrix = {
        f"check_{num}_{name}": (
            "PENDING_SEAL" if num == 8 else ("FAIL" if num in failed_checks else "PASS")
        )
        for num, name in check_names.items()
    }

    return {
        "status": "PASS" if not errors else "FAIL",
        "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        "case_id": actual_case_id or expected_case_id,
        "output_contract_shape": contract["shape"],
        "distinct_work_ids": corpus["distinct_work_ids"],
        "checks": check_matrix,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "error_codes": sorted({e["code"] for e in errors}),
        "errors": errors,
        "warnings": warnings,
    }


def build_verification_seal(
    result_core: Dict[str, Any],
    output_dir: Path,
    sibling_filenames: Iterable[str],
    checks_passed: int = 8,
    checks_total: int = 8,
) -> Dict[str, Any]:
    """Compute acyclic SHA-256 hashes over all sibling deliverables + result.json#core."""
    hashes: Dict[str, str] = {}
    for fname in sorted(set(sibling_filenames)):
        if fname == "result.json":
            continue
        fp = output_dir / fname
        if fp.is_file():
            hashes[fname] = sha256_file(fp)
    hashes["result.json#core"] = sha256_canonical(result_core)
    manifest_sha = sha256_canonical(hashes)
    return {
        "status": "PASS",
        "seal_status": "SEAL_INTACT",
        "checks_passed": checks_passed,
        "checks_total": checks_total,
        "verified_artifact_sha256": hashes,
        "bundle_manifest_sha256": manifest_sha,
        "sealed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def verify_bundle_seal(
    output_dir: Path,
    input_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Independently verify Check 8 (acyclic SHA-256 seal) and optionally re-run Checks 1-7."""
    result_path = output_dir / "result.json"
    errors: List[Dict[str, Any]] = []

    def _seal_err(path: str, msg: str) -> None:
        errors.append(
            {
                "check": 8,
                "code": "E_SEAL_BROKEN",
                "path": path,
                "message": msg,
                "repair_hint": REPAIR_HINTS["E_SEAL_BROKEN"],
            }
        )

    if not result_path.is_file():
        _seal_err("output/result.json", "Missing result.json in output directory.")
        return {
            "status": "FAIL",
            "seal_status": "SEAL_BROKEN",
            "error_codes": ["E_SEAL_BROKEN"],
            "errors": errors,
        }

    try:
        result_obj = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _seal_err("output/result.json", f"Invalid JSON in result.json: {exc}")
        return {
            "status": "FAIL",
            "seal_status": "SEAL_BROKEN",
            "error_codes": ["E_SEAL_BROKEN"],
            "errors": errors,
        }

    verif = result_obj.get("verification")
    if not isinstance(verif, dict) or not isinstance(verif.get("verified_artifact_sha256"), dict):
        _seal_err("result.verification", "Missing verification.verified_artifact_sha256 seal block.")
        return {
            "status": "FAIL",
            "seal_status": "SEAL_BROKEN",
            "error_codes": ["E_SEAL_BROKEN"],
            "errors": errors,
        }

    recorded_hashes: Dict[str, str] = verif["verified_artifact_sha256"]
    recorded_manifest = str(verif.get("bundle_manifest_sha256") or "")
    actual_manifest = sha256_canonical(recorded_hashes)
    if not recorded_manifest or actual_manifest != recorded_manifest:
        _seal_err(
            "result.verification.bundle_manifest_sha256",
            "Recorded bundle_manifest_sha256 does not match verified_artifact_sha256 table.",
        )

    # Check result.json#core
    result_core = {k: v for k, v in result_obj.items() if k != "verification"}
    actual_core_sha = sha256_canonical(result_core)
    expected_core_sha = recorded_hashes.get("result.json#core", "")
    if not expected_core_sha or actual_core_sha != expected_core_sha:
        _seal_err(
            "output/result.json#core",
            (
                "Post-seal drift detected in result.json core payload "
                f"(expected {expected_core_sha[:12]}..., got {actual_core_sha[:12]}...)."
            ),
        )

    # Check every recorded sibling deliverable
    checked_files: List[str] = []
    for fname, expected_sha in sorted(recorded_hashes.items()):
        if fname == "result.json#core":
            continue
        fp = output_dir / fname
        if not fp.is_file():
            _seal_err(f"output/{fname}", f"Sealed deliverable '{fname}' is missing.")
            continue
        actual_sha = sha256_file(fp)
        if actual_sha != expected_sha:
            _seal_err(
                f"output/{fname}",
                (
                    f"Post-seal tampering detected in '{fname}' "
                    f"(expected {expected_sha[:12]}..., got {actual_sha[:12]}...)."
                ),
            )
        else:
            checked_files.append(fname)

    # Optional re-audit against raw /input
    reaudit_summary: Optional[Dict[str, Any]] = None
    if input_dir is not None and input_dir.is_dir():
        kg_payload = result_obj.get("knowledge_graph")
        queries_payload = result_obj.get("queries")
        if isinstance(kg_payload, dict) and isinstance(queries_payload, list):
            present_files = {p.name for p in output_dir.iterdir() if p.is_file()}
            reaudit_summary = audit_bundle(
                result_obj=result_obj,
                kg=kg_payload,
                queries=queries_payload,
                input_dir=input_dir,
                planned_output_files=present_files,
            )
            if reaudit_summary["status"] != "PASS":
                errors.extend(reaudit_summary["errors"])

    seal_ok = not any(e["code"] == "E_SEAL_BROKEN" for e in errors)
    overall_ok = not errors
    return {
        "status": "PASS" if overall_ok else "FAIL",
        "seal_status": "SEAL_INTACT" if seal_ok else "SEAL_BROKEN",
        "verified_file_count": len(checked_files),
        "verified_files": checked_files,
        "error_count": len(errors),
        "error_codes": sorted({e["code"] for e in errors}),
        "errors": errors,
        "reaudit_status": reaudit_summary["status"] if reaudit_summary else "SKIPPED",
    }
