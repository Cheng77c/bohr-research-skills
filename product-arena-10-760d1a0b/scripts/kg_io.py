#!/usr/bin/env python3
"""Corpus I/O, strict per-paper metadata isolation, JATS XML formula extraction,
output_contract parsing (4 shapes), and evidence boundary detection.

Pure Python standard library (with optional pypdf/pdftotext fallback when actual
PDF files are present in /input).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


class InputError(Exception):
    """Raised when required input corpus files are missing, unreadable, or empty."""


IMAGE_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".webp",
    ".bmp",
    ".gif",
    ".svg",
}
RAW_DATA_EXTS = {
    ".csv",
    ".tsv",
    ".xlsx",
    ".xls",
    ".parquet",
    ".h5",
    ".hdf5",
    ".mzml",
    ".cif",
    ".dat",
}
SUPP_EXTS = {".xlsx", ".xls", ".docx", ".doc", ".zip", ".tar", ".gz"}
SUPP_NAME_RE = re.compile(
    r"(?:supp(?:lement(?:ary|al)?)?|appendix|supporting[_-]?info|\bsi[_-])",
    re.IGNORECASE,
)

EXCLUDED_FALLBACK_FILES = {
    "case.json",
    "corpus-manifest.json",
    "task.md",
    "readme.md",
    "expected.md",
}

TOKEN_STOPWORDS = {
    "THE",
    "AND",
    "FOR",
    "WITH",
    "FROM",
    "THAT",
    "THIS",
    "WERE",
    "WAS",
    "ARE",
    "OUR",
    "NOT",
    "BUT",
    "ALL",
    "CAN",
    "HAS",
    "HAD",
    "ITS",
    "INTO",
    "UNDER",
    "AFTER",
    "OVER",
    "ALSO",
    "THAN",
    "BOTH",
    "SUCH",
    "ONLY",
    "USED",
    "USING",
    "BASED",
    "STUDY",
    "WORK",
    "PRIOR",
    "CELL",
    "PURE",
    "HIGH",
    "LOW",
    "TEXT",
    "DATA",
}


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_whitespace(text: str) -> str:
    """Collapse internal whitespace and normalize Unicode NFKC."""
    normalized = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_title_key(title: str) -> str:
    """Produce a stable comparison key for paper titles."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", normalize_whitespace(title).lower())
    return cleaned.strip()


def normalize_doi(doi: Optional[str]) -> str:
    """Normalize DOI string by stripping URL prefixes and lowercasing."""
    if not doi:
        return ""
    val = normalize_whitespace(str(doi)).lower()
    val = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val)
    val = re.sub(r"^doi:\s*", "", val)
    return val.strip()


def normalize_authors(raw_authors: Any) -> List[str]:
    """Normalize author lists from strings or structured dicts."""
    if not raw_authors:
        return []
    if isinstance(raw_authors, str):
        parts = [p.strip() for p in re.split(r";|,(?=\s*[A-Z])", raw_authors) if p.strip()]
        return parts
    result: List[str] = []
    if isinstance(raw_authors, list):
        for item in raw_authors:
            if isinstance(item, str) and item.strip():
                result.append(normalize_whitespace(item))
            elif isinstance(item, dict):
                given = normalize_whitespace(str(item.get("given") or item.get("given_names") or ""))
                surname = normalize_whitespace(str(item.get("surname") or item.get("family") or ""))
                name = normalize_whitespace(str(item.get("name") or item.get("full_name") or ""))
                full = name or f"{given} {surname}".strip()
                if full:
                    result.append(full)
    return result


def read_json_file(path: Path) -> Any:
    """Read a UTF-8 JSON file and raise InputError on decode failures."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputError(f"Failed to read JSON file {path.name}: {exc}") from exc


def parse_output_contract(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Parse all 4 output_contract shapes plus graceful default.

    Supported shapes:
      1. flat_map: {"case_id": "string", "knowledge_graph": "object", ...}
      2. json_schema: {"type": "object", "required": [...], "properties": {...}}
      3. field_list: ["case_id", ...] OR {"required_fields": [...]}
      4. multi_file_bundle: {"files": [...]} OR {"artifacts": {...}}
    """
    raw = case_data.get("output_contract")
    default_fields = [
        "case_id",
        "status",
        "result",
        "sources",
        "knowledge_graph",
        "queries",
        "uncertainty",
        "change_records",
    ]
    if raw is None:
        return {
            "shape": "default",
            "required_fields": list(default_fields),
            "field_types": {},
            "required_files": ["result.json"],
            "file_field_requirements": {"result.json": list(default_fields)},
            "raw": None,
        }

    # Shape 3a: plain field_list
    if isinstance(raw, list):
        fields = [str(item).strip() for item in raw if isinstance(item, str) and item.strip()]
        return {
            "shape": "field_list",
            "required_fields": fields,
            "field_types": {},
            "required_files": ["result.json"],
            "file_field_requirements": {"result.json": fields},
            "raw": raw,
        }

    if not isinstance(raw, dict):
        return {
            "shape": "default",
            "required_fields": list(default_fields),
            "field_types": {},
            "required_files": ["result.json"],
            "file_field_requirements": {"result.json": list(default_fields)},
            "raw": raw,
        }

    # Shape 4: multi_file_bundle
    bundle_key = None
    for candidate_key in ("files", "artifacts", "deliverables", "bundle"):
        if candidate_key in raw and isinstance(raw[candidate_key], (list, dict)):
            bundle_key = candidate_key
            break
    if bundle_key is not None:
        required_files: List[str] = []
        file_field_reqs: Dict[str, List[str]] = {}
        top_fields = [
            str(x).strip()
            for x in raw.get("required_fields", [])
            if isinstance(x, str) and x.strip()
        ]
        entries = raw[bundle_key]
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, str) and entry.strip():
                    fname = Path(entry.strip()).name
                    required_files.append(fname)
                elif isinstance(entry, dict):
                    raw_path = entry.get("path") or entry.get("file") or entry.get("name") or ""
                    fname = Path(str(raw_path).strip()).name
                    if fname:
                        required_files.append(fname)
                        sub_req = entry.get("required_fields") or entry.get("required") or []
                        if isinstance(sub_req, list) and sub_req:
                            file_field_reqs[fname] = [
                                str(x).strip() for x in sub_req if isinstance(x, str) and x.strip()
                            ]
        elif isinstance(entries, dict):
            for fname_key, spec in entries.items():
                fname = Path(str(fname_key).strip()).name
                if not fname:
                    continue
                required_files.append(fname)
                if isinstance(spec, dict):
                    sub_req = spec.get("required_fields") or spec.get("required") or []
                    if isinstance(sub_req, list) and sub_req:
                        file_field_reqs[fname] = [
                            str(x).strip() for x in sub_req if isinstance(x, str) and x.strip()
                        ]
                elif isinstance(spec, list):
                    file_field_reqs[fname] = [
                        str(x).strip() for x in spec if isinstance(x, str) and x.strip()
                    ]

        result_fields = file_field_reqs.get("result.json") or top_fields or list(default_fields)
        if "result.json" not in file_field_reqs and top_fields:
            file_field_reqs["result.json"] = list(top_fields)
        if not required_files:
            required_files = ["result.json"]
        return {
            "shape": "multi_file_bundle",
            "required_fields": result_fields,
            "field_types": {},
            "required_files": sorted(set(required_files)),
            "file_field_requirements": file_field_reqs,
            "raw": raw,
        }

    # Shape 2: json_schema
    if (
        "properties" in raw
        or "$schema" in raw
        or (raw.get("type") == "object" and "required" in raw)
    ):
        props = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
        req_list = raw.get("required")
        if isinstance(req_list, list):
            required_fields = [str(x).strip() for x in req_list if isinstance(x, str) and x.strip()]
        else:
            required_fields = [str(k).strip() for k in props.keys()]
        field_types: Dict[str, str] = {}
        for k, spec in props.items():
            if isinstance(spec, dict) and isinstance(spec.get("type"), str):
                field_types[str(k)] = spec["type"].lower()
        return {
            "shape": "json_schema",
            "required_fields": required_fields,
            "field_types": field_types,
            "required_files": ["result.json"],
            "file_field_requirements": {"result.json": required_fields},
            "raw": raw,
        }

    # Shape 3b: nested required_fields / fields
    wrapper_keys = {"required_fields", "fields", "optional_fields", "description", "format"}
    if ("required_fields" in raw or "fields" in raw) and set(raw.keys()).issubset(wrapper_keys):
        raw_list = raw.get("required_fields") or raw.get("fields") or []
        fields = [str(x).strip() for x in raw_list if isinstance(x, str) and x.strip()]
        return {
            "shape": "field_list",
            "required_fields": fields,
            "field_types": {},
            "required_files": ["result.json"],
            "file_field_requirements": {"result.json": fields},
            "raw": raw,
        }

    # Shape 1: flat_map
    required_fields = [str(k).strip() for k in raw.keys() if str(k).strip()]
    field_types = {}
    type_aliases = {
        "str": "string",
        "string": "string",
        "list": "array",
        "array": "array",
        "dict": "object",
        "object": "object",
        "int": "integer",
        "integer": "integer",
        "float": "number",
        "number": "number",
        "bool": "boolean",
        "boolean": "boolean",
    }
    for k, v in raw.items():
        if isinstance(v, str):
            norm = v.strip().lower()
            if norm in type_aliases:
                field_types[str(k)] = type_aliases[norm]
        elif isinstance(v, dict) and isinstance(v.get("type"), str):
            norm = v["type"].strip().lower()
            if norm in type_aliases:
                field_types[str(k)] = type_aliases[norm]
    return {
        "shape": "flat_map",
        "required_fields": required_fields,
        "field_types": field_types,
        "required_files": ["result.json"],
        "file_field_requirements": {"result.json": required_fields},
        "raw": raw,
    }


def detect_evidence_boundaries(input_dir: Path, files: List[Path]) -> Dict[str, Any]:
    """Detect what evidentiary modalities actually exist in raw /input."""
    has_pdf_pages = False
    has_image_pixels = False
    has_supplementary_files = False
    has_raw_data = False
    present_files: List[str] = []

    for fp in files:
        if not fp.is_file():
            continue
        rel = str(fp.relative_to(input_dir))
        present_files.append(rel)
        ext = fp.suffix.lower()
        name_lower = fp.name.lower()
        if ext == ".pdf":
            has_pdf_pages = True
        if ext in IMAGE_EXTS:
            has_image_pixels = True
        if ext in RAW_DATA_EXTS:
            has_raw_data = True
        if ext in SUPP_EXTS or SUPP_NAME_RE.search(name_lower):
            has_supplementary_files = True

    absent_modalities: List[str] = []
    if not has_pdf_pages:
        absent_modalities.append("pdf_pages")
    if not has_image_pixels:
        absent_modalities.append("image_pixels")
    if not has_supplementary_files:
        absent_modalities.append("supplementary_files")
    if not has_raw_data:
        absent_modalities.append("raw_data")

    locator_kind = "pdf_page" if has_pdf_pages else "jats_paragraph_id"
    return {
        "has_pdf_pages": has_pdf_pages,
        "has_image_pixels": has_image_pixels,
        "has_supplementary_files": has_supplementary_files,
        "has_raw_data": has_raw_data,
        "locator_kind": locator_kind,
        "absent_modalities": absent_modalities,
        "input_files": sorted(present_files),
    }


def _local_tag(tag: str) -> str:
    """Strip XML namespace prefix from an ElementTree tag."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _xml_linear_text(elem: ET.Element) -> str:
    """Extract plain linearized text from a JATS XML element."""
    parts: List[str] = []

    def _walk(node: ET.Element) -> None:
        tag = _local_tag(node.tag)
        if tag == "tex-math":
            if node.tail:
                parts.append(node.tail)
            return
        if node.text:
            parts.append(node.text)
        for child in node:
            _walk(child)
        if node.tail:
            parts.append(node.tail)

    _walk(elem)
    return normalize_whitespace("".join(parts))


def _xml_structured_text(elem: ET.Element) -> str:
    """Extract formula-aware structured notation preserving sub/sup/tex-math."""
    parts: List[str] = []

    def _walk(node: ET.Element) -> None:
        tag = _local_tag(node.tag)
        if tag == "sub":
            inner = normalize_whitespace("".join(node.itertext()))
            parts.append(f"_{{{inner}}}")
        elif tag == "sup":
            inner = normalize_whitespace("".join(node.itertext()))
            parts.append(f"^{{{inner}}}")
        elif tag == "tex-math":
            inner = normalize_whitespace("".join(node.itertext()))
            parts.append(f"${inner}$")
        elif tag in ("inline-formula", "disp-formula"):
            tex_nodes = [c for c in node.iter() if _local_tag(c.tag) == "tex-math"]
            if tex_nodes:
                tex_val = normalize_whitespace("".join(tex_nodes[0].itertext()))
                parts.append(f"${tex_val}$")
            else:
                if node.text:
                    parts.append(node.text)
                for child in node:
                    _walk(child)
        else:
            if node.text:
                parts.append(node.text)
            for child in node:
                _walk(child)
        if node.tail:
            parts.append(node.tail)

    _walk(elem)
    return normalize_whitespace("".join(parts))


def _extract_token_spans(structured_text: str) -> List[str]:
    """Extract compact formula/sub/sup tokens from structured JATS text."""
    pattern = re.compile(
        r"(?:\$[^$]+\$|[A-Za-z0-9()./+-]*(?:_\{[^}]+\}|\^\{[^}]+\})[A-Za-z0-9()./+_{}^-]*)"
    )
    tokens: List[str] = []
    seen: Set[str] = set()
    for match in pattern.finditer(structured_text):
        tok = match.group(0).strip(".,;:()[]")
        if tok and tok not in seen:
            seen.add(tok)
            tokens.append(tok)
    return tokens


def parse_jats_xml(xml_path: Path) -> Dict[str, Any]:
    """Parse JATS XML metadata, paragraphs, and inline/disp formulas + sub/sup."""
    try:
        raw_text = xml_path.read_text(encoding="utf-8")
        root = ET.fromstring(raw_text)
    except (OSError, UnicodeDecodeError, ET.ParseError) as exc:
        raise InputError(f"Failed to parse JATS XML {xml_path.name}: {exc}") from exc

    doi = ""
    title = ""
    authors: List[str] = []

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag == "article-id" and elem.attrib.get("pub-id-type", "").lower() == "doi":
            doi = normalize_whitespace("".join(elem.itertext()))
        elif tag == "article-title" and not title:
            title = _xml_linear_text(elem)
        elif tag == "contrib" and elem.attrib.get("contrib-type", "author").lower() == "author":
            given = ""
            surname = ""
            string_name = ""
            for child in elem.iter():
                ctag = _local_tag(child.tag)
                if ctag == "given-names":
                    given = normalize_whitespace("".join(child.itertext()))
                elif ctag == "surname":
                    surname = normalize_whitespace("".join(child.itertext()))
                elif ctag == "string-name":
                    string_name = normalize_whitespace("".join(child.itertext()))
            full = string_name or f"{given} {surname}".strip()
            if full:
                authors.append(full)

    paragraphs: List[Dict[str, Any]] = []
    formulas: List[Dict[str, Any]] = []
    auto_idx = 0

    def _collect_section(node: ET.Element, current_section: str) -> None:
        nonlocal auto_idx
        tag = _local_tag(node.tag)
        sec_title = current_section
        if tag in ("sec", "abstract"):
            found_title = ""
            for child in node:
                if _local_tag(child.tag) == "title":
                    found_title = _xml_linear_text(child)
                    break
            sec_title = found_title or ("Abstract" if tag == "abstract" else current_section)

        if tag == "p":
            auto_idx += 1
            pid = node.attrib.get("id") or f"{xml_path.stem}-p{auto_idx}"
            linear = _xml_linear_text(node)
            structured = _xml_structured_text(node)
            if linear:
                paragraphs.append(
                    {
                        "paragraph_id": pid,
                        "section": sec_title or "Body",
                        "text": linear,
                        "structured_text": structured,
                        "origin_file": xml_path.name,
                    }
                )
            has_formula_tags = any(
                _local_tag(d.tag) in ("sub", "sup", "inline-formula", "disp-formula", "tex-math", "math")
                for d in node.iter()
            )
            if has_formula_tags:
                tex_exprs = [
                    normalize_whitespace("".join(d.itertext()))
                    for d in node.iter()
                    if _local_tag(d.tag) == "tex-math" and "".join(d.itertext()).strip()
                ]
                sub_items = [
                    normalize_whitespace("".join(d.itertext()))
                    for d in node.iter()
                    if _local_tag(d.tag) == "sub" and "".join(d.itertext()).strip()
                ]
                sup_items = [
                    normalize_whitespace("".join(d.itertext()))
                    for d in node.iter()
                    if _local_tag(d.tag) == "sup" and "".join(d.itertext()).strip()
                ]
                formulas.append(
                    {
                        "file": xml_path.name,
                        "paragraph_id": pid,
                        "section": sec_title or "Body",
                        "linearized_text": linear,
                        "structured_notation": structured,
                        "formula_tokens": _extract_token_spans(structured),
                        "tex_math": tex_exprs,
                        "subscripts": sub_items,
                        "superscripts": sup_items,
                        "raw_xml": ET.tostring(node, encoding="unicode").strip(),
                    }
                )
            return

        if tag == "disp-formula":
            auto_idx += 1
            pid = node.attrib.get("id") or f"{xml_path.stem}-formula-{auto_idx}"
            linear = _xml_linear_text(node)
            structured = _xml_structured_text(node)
            tex_exprs = [
                normalize_whitespace("".join(d.itertext()))
                for d in node.iter()
                if _local_tag(d.tag) == "tex-math" and "".join(d.itertext()).strip()
            ]
            formulas.append(
                {
                    "file": xml_path.name,
                    "paragraph_id": pid,
                    "section": sec_title or "Formula",
                    "linearized_text": linear,
                    "structured_notation": structured,
                    "formula_tokens": _extract_token_spans(structured),
                    "tex_math": tex_exprs,
                    "subscripts": [],
                    "superscripts": [],
                    "raw_xml": ET.tostring(node, encoding="unicode").strip(),
                }
            )
            return

        for child in node:
            _collect_section(child, sec_title)

    for top_name in ("abstract", "body", "back"):
        for node in root.iter():
            if _local_tag(node.tag) == top_name:
                _collect_section(node, "Abstract" if top_name == "abstract" else "Body")

    # Fallback if XML had <p> directly under root without <body>
    if not paragraphs:
        _collect_section(root, "Body")

    return {
        "file": xml_path.name,
        "doi": doi,
        "title": title,
        "authors": authors,
        "paragraphs": paragraphs,
        "formulas": formulas,
    }


def _extract_paragraphs_from_json_doc(doc: Dict[str, Any], origin_file: str) -> List[Dict[str, Any]]:
    """Extract normalized paragraph entries from a paper JSON dict."""
    paragraphs: List[Dict[str, Any]] = []
    if isinstance(doc.get("paragraphs"), list):
        for idx, item in enumerate(doc["paragraphs"], 1):
            if isinstance(item, dict):
                pid = str(item.get("paragraph_id") or item.get("id") or item.get("pid") or f"{Path(origin_file).stem}-p{idx}")
                text = str(item.get("text") or item.get("content") or item.get("body") or "").strip()
                section = str(item.get("section") or item.get("heading") or "Body").strip()
                if text:
                    paragraphs.append(
                        {
                            "paragraph_id": pid,
                            "section": section,
                            "text": text,
                            "origin_file": origin_file,
                        }
                    )
            elif isinstance(item, str) and item.strip():
                paragraphs.append(
                    {
                        "paragraph_id": f"{Path(origin_file).stem}-p{idx}",
                        "section": "Body",
                        "text": item.strip(),
                        "origin_file": origin_file,
                    }
                )
    elif isinstance(doc.get("sections"), list):
        counter = 0
        for sec in doc["sections"]:
            if not isinstance(sec, dict):
                continue
            sec_name = str(sec.get("section") or sec.get("title") or sec.get("heading") or "Body").strip()
            sec_paras = sec.get("paragraphs") or []
            if isinstance(sec_paras, list):
                for item in sec_paras:
                    counter += 1
                    if isinstance(item, dict):
                        pid = str(item.get("paragraph_id") or item.get("id") or f"{Path(origin_file).stem}-p{counter}")
                        text = str(item.get("text") or item.get("content") or "").strip()
                    else:
                        pid = f"{Path(origin_file).stem}-p{counter}"
                        text = str(item).strip()
                    if text:
                        paragraphs.append(
                            {
                                "paragraph_id": pid,
                                "section": sec_name,
                                "text": text,
                                "origin_file": origin_file,
                            }
                        )
            elif isinstance(sec.get("text"), str) and sec["text"].strip():
                counter += 1
                paragraphs.append(
                    {
                        "paragraph_id": str(sec.get("paragraph_id") or sec.get("id") or f"{Path(origin_file).stem}-p{counter}"),
                        "section": sec_name,
                        "text": sec["text"].strip(),
                        "origin_file": origin_file,
                    }
                )
    else:
        idx = 0
        for key, section_label in (("abstract", "Abstract"), ("body", "Body"), ("text", "Body"), ("content", "Body")):
            val = doc.get(key)
            if isinstance(val, str) and val.strip():
                for chunk in re.split(r"\n\s*\n+", val.strip()):
                    if chunk.strip():
                        idx += 1
                        paragraphs.append(
                            {
                                "paragraph_id": f"{Path(origin_file).stem}-p{idx}",
                                "section": section_label,
                                "text": chunk.strip(),
                                "origin_file": origin_file,
                            }
                        )
    return paragraphs


def _extract_pdf_paragraphs(pdf_path: Path) -> List[Dict[str, Any]]:
    """Fallback PDF extractor using pypdf or pdftotext when an actual PDF exists."""
    paragraphs: List[Dict[str, Any]] = []
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(pdf_path))
        for page_idx, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            if text:
                paragraphs.append(
                    {
                        "paragraph_id": f"{pdf_path.stem}-page-{page_idx}",
                        "section": f"Page {page_idx}",
                        "text": text,
                        "origin_file": pdf_path.name,
                        "verified_pdf_page": page_idx,
                    }
                )
        if paragraphs:
            return paragraphs
    except Exception:
        pass

    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                pages = proc.stdout.split("\x0c")
                for page_idx, page_text in enumerate(pages, 1):
                    cleaned = page_text.strip()
                    if cleaned:
                        paragraphs.append(
                            {
                                "paragraph_id": f"{pdf_path.stem}-page-{page_idx}",
                                "section": f"Page {page_idx}",
                                "text": cleaned,
                                "origin_file": pdf_path.name,
                                "verified_pdf_page": page_idx,
                            }
                        )
        except Exception:
            pass
    return paragraphs


def _extract_text_file_paragraphs(text_path: Path) -> List[Dict[str, Any]]:
    """Fallback extractor for Markdown or plain text files."""
    try:
        content = text_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    paragraphs: List[Dict[str, Any]] = []
    current_section = "Body"
    p_idx = 0
    for block in re.split(r"\n\s*\n+", content):
        stripped = block.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            current_section = stripped.lstrip("#").strip() or current_section
            continue
        p_idx += 1
        paragraphs.append(
            {
                "paragraph_id": f"{text_path.stem}-p{p_idx}",
                "section": current_section,
                "text": stripped,
                "origin_file": text_path.name,
            }
        )
    return paragraphs


def _assign_canonical_work_ids(papers: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """Deduplicate same-paper multi-format entries into canonical work_id groups.

    Returns (source_id_to_work_id, work_id_to_source_ids).
    """
    doi_to_work: Dict[str, str] = {}
    title_to_work: Dict[str, str] = {}
    source_to_work: Dict[str, str] = {}
    work_to_sources: Dict[str, List[str]] = defaultdict(list)

    # Process primary first so primary source_id becomes canonical work_id cleanly.
    ordered_sids = sorted(
        papers.keys(),
        key=lambda sid: (0 if papers[sid].get("role") == "primary" else 1, sid),
    )

    for sid in ordered_sids:
        entry = papers[sid]
        norm_doi = normalize_doi(entry.get("doi"))
        norm_title = normalize_title_key(entry.get("title", ""))
        explicit_work = str(entry.get("work_id") or "").strip()

        work_id = ""
        if norm_doi and norm_doi in doi_to_work:
            work_id = doi_to_work[norm_doi]
        elif norm_title and len(norm_title) >= 12 and norm_title in title_to_work:
            work_id = title_to_work[norm_title]
        else:
            work_id = explicit_work or sid
            if norm_doi:
                doi_to_work[norm_doi] = work_id
            if norm_title and len(norm_title) >= 12:
                title_to_work[norm_title] = work_id

        entry["work_id"] = work_id
        source_to_work[sid] = work_id
        if sid not in work_to_sources[work_id]:
            work_to_sources[work_id].append(sid)

    return source_to_work, dict(work_to_sources)


def load_corpus(input_dir: Path) -> Dict[str, Any]:
    """Load raw /input corpus with strict Paper-1 vs Paper-2 metadata isolation."""
    if not input_dir.is_dir():
        raise InputError(f"Input directory does not exist: {input_dir}")

    all_files = sorted(
        [p for p in input_dir.rglob("*") if p.is_file() and p.name.lower() != "expected.md"]
    )
    if not all_files:
        raise InputError(f"Input directory is empty: {input_dir}")

    case_path = input_dir / "case.json"
    case_data: Dict[str, Any] = read_json_file(case_path) if case_path.is_file() else {}
    if case_data and not isinstance(case_data, dict):
        raise InputError("case.json must be a JSON object")

    case_id = str(case_data.get("case_id") or case_data.get("id") or "").strip()
    output_contract = parse_output_contract(case_data)
    evidence_boundaries = detect_evidence_boundaries(input_dir, all_files)

    # Root metadata on case.json belongs ONLY to Paper 1 (primary).
    case_root_meta = {
        "doi": str(case_data.get("doi") or "").strip(),
        "title": str(case_data.get("title") or "").strip(),
        "authors": normalize_authors(case_data.get("authors")),
    }

    papers: Dict[str, Dict[str, Any]] = {}
    file_to_source: Dict[str, List[str]] = defaultdict(list)

    def _ensure_paper(sid: str, role: str = "") -> Dict[str, Any]:
        if sid not in papers:
            papers[sid] = {
                "source_id": sid,
                "work_id": sid,
                "role": role or ("primary" if sid.upper() == "P1" else "secondary"),
                "doi": "",
                "title": "",
                "authors": [],
                "license": "",
                "files": [],
                "paragraphs": {},
                "paragraph_order": [],
                "xml_paragraphs": {},
            }
        elif role and not papers[sid].get("role"):
            papers[sid]["role"] = role
        return papers[sid]

    def _add_paragraphs(
        paper: Dict[str, Any],
        paras: List[Dict[str, Any]],
        is_xml: bool = False,
    ) -> None:
        for para in paras:
            pid = para["paragraph_id"]
            if is_xml:
                paper["xml_paragraphs"][pid] = para
                if pid not in paper["paragraphs"]:
                    paper["paragraphs"][pid] = {
                        "paragraph_id": pid,
                        "section": para.get("section", "Body"),
                        "text": para["text"],
                        "origin_file": para.get("origin_file", ""),
                    }
                    paper["paragraph_order"].append(pid)
            else:
                if pid not in paper["paragraphs"]:
                    paper["paragraphs"][pid] = para
                    paper["paragraph_order"].append(pid)
                else:
                    # Preserve longest verbatim text if duplicated across primary-material & material.json
                    existing = paper["paragraphs"][pid]
                    if len(para["text"]) > len(existing["text"]):
                        existing["text"] = para["text"]

    # Step 1: Parse corpus-manifest.json if present (authoritative per-paper metadata).
    manifest_path = input_dir / "corpus-manifest.json"
    if manifest_path.is_file():
        manifest = read_json_file(manifest_path)
        entries = []
        if isinstance(manifest, dict):
            for key in ("papers", "documents", "sources", "works", "items", "corpus"):
                if isinstance(manifest.get(key), list):
                    entries = manifest[key]
                    break
        elif isinstance(manifest, list):
            entries = manifest
        for idx, item in enumerate(entries, 1):
            if not isinstance(item, dict):
                continue
            sid = str(
                item.get("source_id")
                or item.get("id")
                or item.get("paper_id")
                or f"P{idx}"
            ).strip()
            role = str(item.get("role") or ("primary" if idx == 1 else "secondary")).strip().lower()
            paper = _ensure_paper(sid, role=role)
            if item.get("work_id"):
                paper["work_id"] = str(item["work_id"]).strip()
            if item.get("doi"):
                paper["doi"] = str(item["doi"]).strip()
            if item.get("title"):
                paper["title"] = str(item["title"]).strip()
            if item.get("authors"):
                paper["authors"] = normalize_authors(item["authors"])
            if item.get("license"):
                paper["license"] = str(item["license"]).strip()
            declared_files: List[str] = []
            if isinstance(item.get("files"), list):
                declared_files.extend(str(f).strip() for f in item["files"] if str(f).strip())
            if isinstance(item.get("file"), str) and item["file"].strip():
                declared_files.append(item["file"].strip())
            for fname in declared_files:
                base = Path(fname).name
                if base not in paper["files"]:
                    paper["files"].append(base)
                if sid not in file_to_source[base]:
                    file_to_source[base].append(sid)

    # Step 2: Load primary-material.json & secondary-material.json (and *-material.json).
    dedicated_material_files = sorted(
        p
        for p in input_dir.glob("*-material.json")
        if p.is_file()
    )
    for mat_path in dedicated_material_files:
        doc = read_json_file(mat_path)
        if not isinstance(doc, dict):
            continue
        is_primary_file = mat_path.name.lower().startswith("primary")
        default_sid = "P1" if is_primary_file else "P2"
        if file_to_source.get(mat_path.name):
            default_sid = file_to_source[mat_path.name][0]
        sid = str(doc.get("source_id") or doc.get("id") or default_sid).strip()
        role = "primary" if (is_primary_file or sid.upper() == "P1") else "secondary"
        paper = _ensure_paper(sid, role=role)
        if mat_path.name not in paper["files"]:
            paper["files"].append(mat_path.name)
        if doc.get("doi") and not paper["doi"]:
            paper["doi"] = str(doc["doi"]).strip()
        if doc.get("title") and not paper["title"]:
            paper["title"] = str(doc["title"]).strip()
        if doc.get("authors") and not paper["authors"]:
            paper["authors"] = normalize_authors(doc["authors"])
        if doc.get("license") and not paper["license"]:
            paper["license"] = str(doc["license"]).strip()
        _add_paragraphs(paper, _extract_paragraphs_from_json_doc(doc, mat_path.name))

    # Step 3: Load material.json (STRICT: root doi/title/authors belong ONLY to Paper 1!).
    material_path = input_dir / "material.json"
    material_root_meta = {"doi": "", "title": "", "authors": []}
    if material_path.is_file():
        mat = read_json_file(material_path)
        if isinstance(mat, dict):
            material_root_meta = {
                "doi": str(mat.get("doi") or "").strip(),
                "title": str(mat.get("title") or "").strip(),
                "authors": normalize_authors(mat.get("authors")),
            }
            sub_docs = None
            for key in ("documents", "papers", "sources"):
                if isinstance(mat.get(key), list):
                    sub_docs = mat[key]
                    break
            if sub_docs is not None:
                for idx, sdoc in enumerate(sub_docs, 1):
                    if not isinstance(sdoc, dict):
                        continue
                    sid = str(sdoc.get("source_id") or sdoc.get("id") or f"P{idx}").strip()
                    role = "primary" if (idx == 1 and sid.upper() != "P2") else "secondary"
                    paper = _ensure_paper(sid, role=role)
                    if material_path.name not in paper["files"]:
                        paper["files"].append(material_path.name)
                    # Only take explicit per-document metadata; NEVER copy root onto non-primary!
                    if sdoc.get("doi") and not paper["doi"]:
                        paper["doi"] = str(sdoc["doi"]).strip()
                    if sdoc.get("title") and not paper["title"]:
                        paper["title"] = str(sdoc["title"]).strip()
                    if sdoc.get("authors") and not paper["authors"]:
                        paper["authors"] = normalize_authors(sdoc["authors"])
                    if paper["role"] == "primary":
                        if not paper["doi"] and material_root_meta["doi"]:
                            paper["doi"] = material_root_meta["doi"]
                        if not paper["title"] and material_root_meta["title"]:
                            paper["title"] = material_root_meta["title"]
                        if not paper["authors"] and material_root_meta["authors"]:
                            paper["authors"] = list(material_root_meta["authors"])
                    _add_paragraphs(paper, _extract_paragraphs_from_json_doc(sdoc, material_path.name))
            else:
                paper = _ensure_paper("P1", role="primary")
                if material_path.name not in paper["files"]:
                    paper["files"].append(material_path.name)
                if not paper["doi"] and material_root_meta["doi"]:
                    paper["doi"] = material_root_meta["doi"]
                if not paper["title"] and material_root_meta["title"]:
                    paper["title"] = material_root_meta["title"]
                if not paper["authors"] and material_root_meta["authors"]:
                    paper["authors"] = list(material_root_meta["authors"])
                _add_paragraphs(paper, _extract_paragraphs_from_json_doc(mat, material_path.name))

    # Apply case.json root metadata ONLY to primary paper if missing.
    primary_candidates = [p for p in papers.values() if p.get("role") == "primary"]
    if primary_candidates:
        p1 = primary_candidates[0]
        if not p1["doi"] and case_root_meta["doi"]:
            p1["doi"] = case_root_meta["doi"]
        if not p1["title"] and case_root_meta["title"]:
            p1["title"] = case_root_meta["title"]
        if not p1["authors"] and case_root_meta["authors"]:
            p1["authors"] = list(case_root_meta["authors"])

    # Step 4: Parse JATS XML files (*.xml, *.nxml) and attach to matching paper without cross-contamination.
    jats_formulas: List[Dict[str, Any]] = []
    xml_files = sorted(
        p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".xml", ".nxml")
    )
    for xml_path in xml_files:
        parsed_xml = parse_jats_xml(xml_path)
        matched_sid = ""
        # Match 1: manifest file mapping
        if file_to_source.get(xml_path.name):
            matched_sid = file_to_source[xml_path.name][0]
        # Match 2: DOI match
        if not matched_sid and parsed_xml["doi"]:
            xdoi = normalize_doi(parsed_xml["doi"])
            for sid, pinfo in papers.items():
                if normalize_doi(pinfo.get("doi")) == xdoi:
                    matched_sid = sid
                    break
        # Match 3: normalized title match
        if not matched_sid and parsed_xml["title"]:
            xtitle = normalize_title_key(parsed_xml["title"])
            for sid, pinfo in papers.items():
                if normalize_title_key(pinfo.get("title", "")) == xtitle:
                    matched_sid = sid
                    break
        # Match 4: filename hint
        if not matched_sid:
            low = xml_path.name.lower()
            if "secondary" in low and "P2" in papers:
                matched_sid = "P2"
            elif "primary" in low and "P1" in papers:
                matched_sid = "P1"
            else:
                matched_sid = xml_path.stem.upper()

        role = "secondary" if "secondary" in xml_path.name.lower() else (
            "primary" if not papers else "secondary"
        )
        paper = _ensure_paper(matched_sid, role=role)
        if xml_path.name not in paper["files"]:
            paper["files"].append(xml_path.name)
        if parsed_xml["doi"] and not paper["doi"]:
            paper["doi"] = parsed_xml["doi"]
        if parsed_xml["title"] and not paper["title"]:
            paper["title"] = parsed_xml["title"]
        if parsed_xml["authors"] and not paper["authors"]:
            paper["authors"] = parsed_xml["authors"]
        _add_paragraphs(paper, parsed_xml["paragraphs"], is_xml=True)

        for formula_item in parsed_xml["formulas"]:
            pid = formula_item["paragraph_id"]
            json_para = paper["paragraphs"].get(pid, {})
            json_text = json_para.get("text", "")
            linear_text = formula_item["linearized_text"]
            formula_item["source_id"] = paper["source_id"]
            formula_item["json_paragraph_found"] = bool(json_text)
            formula_item["linearized_matches_json"] = (
                normalize_whitespace(json_text) == normalize_whitespace(linear_text)
                if json_text
                else None
            )
            jats_formulas.append(formula_item)

    # Step 5: Fallback loaders for standalone JSON, MD, TXT, PDF files not yet loaded.
    loaded_names: Set[str] = set()
    for pinfo in papers.values():
        loaded_names.update(pinfo["files"])
    for fp in all_files:
        name_low = fp.name.lower()
        if name_low in EXCLUDED_FALLBACK_FILES or fp.name in loaded_names:
            continue
        ext = fp.suffix.lower()
        extracted: List[Dict[str, Any]] = []
        extra_meta: Dict[str, Any] = {}
        if ext == ".json":
            try:
                raw_obj = read_json_file(fp)
            except InputError:
                continue
            if isinstance(raw_obj, dict):
                extracted = _extract_paragraphs_from_json_doc(raw_obj, fp.name)
                extra_meta = {
                    "source_id": str(raw_obj.get("source_id") or "").strip(),
                    "doi": str(raw_obj.get("doi") or "").strip(),
                    "title": str(raw_obj.get("title") or "").strip(),
                    "authors": normalize_authors(raw_obj.get("authors")),
                }
        elif ext in (".md", ".txt"):
            extracted = _extract_text_file_paragraphs(fp)
        elif ext == ".pdf":
            extracted = _extract_pdf_paragraphs(fp)

        if extracted:
            sid = extra_meta.get("source_id") or (
                file_to_source[fp.name][0] if file_to_source.get(fp.name) else fp.stem.upper()
            )
            role = "primary" if not papers else "secondary"
            paper = _ensure_paper(sid, role=role)
            if fp.name not in paper["files"]:
                paper["files"].append(fp.name)
            if extra_meta.get("doi") and not paper["doi"]:
                paper["doi"] = extra_meta["doi"]
            if extra_meta.get("title") and not paper["title"]:
                paper["title"] = extra_meta["title"]
            if extra_meta.get("authors") and not paper["authors"]:
                paper["authors"] = extra_meta["authors"]
            _add_paragraphs(paper, extracted)

    total_paragraphs = sum(len(p["paragraphs"]) for p in papers.values())
    if not papers or total_paragraphs == 0:
        raise InputError(f"No readable scientific paragraphs found in {input_dir}")

    # Step 6: Assign canonical work_id deduplicating same-paper multi-format files.
    source_to_work, work_to_sources = _assign_canonical_work_ids(papers)

    # Update jats_formulas with resolved work_id.
    for formula_item in jats_formulas:
        sid = formula_item.get("source_id", "")
        formula_item["work_id"] = source_to_work.get(sid, sid)

    # Step 7: Build Paper-1 isolation profile for strict anti-contamination auditing.
    primary_papers = [p for p in papers.values() if p.get("role") == "primary"]
    if not primary_papers:
        primary_papers = [papers[sorted(papers.keys())[0]]]
    p1_work_ids = {p["work_id"] for p in primary_papers}
    other_papers = [p for p in papers.values() if p["work_id"] not in p1_work_ids]

    p1_dois = {
        normalize_doi(p["doi"])
        for p in primary_papers
        if p.get("doi")
    }
    if case_root_meta["doi"]:
        p1_dois.add(normalize_doi(case_root_meta["doi"]))
    if material_root_meta["doi"]:
        p1_dois.add(normalize_doi(material_root_meta["doi"]))
    other_dois = {normalize_doi(p["doi"]) for p in other_papers if p.get("doi")}
    p1_unique_dois = sorted(d for d in p1_dois if d and d not in other_dois)

    p1_titles = {p["title"] for p in primary_papers if p.get("title")}
    if case_root_meta["title"]:
        p1_titles.add(case_root_meta["title"])
    if material_root_meta["title"]:
        p1_titles.add(material_root_meta["title"])
    other_title_keys = {normalize_title_key(p["title"]) for p in other_papers if p.get("title")}
    p1_unique_titles = sorted(
        t for t in p1_titles if t and normalize_title_key(t) not in other_title_keys
    )

    p1_authors: Set[str] = set()
    for p in primary_papers:
        p1_authors.update(p.get("authors", []))
    p1_authors.update(case_root_meta["authors"])
    p1_authors.update(material_root_meta["authors"])
    other_authors_lower = {
        a.lower() for p in other_papers for a in p.get("authors", [])
    }
    p1_unique_authors = sorted(
        a for a in p1_authors if a and a.lower() not in other_authors_lower
    )

    # Convert paragraphs dicts cleanly for JSON serialization while keeping fast lookup.
    serializable_papers: Dict[str, Any] = {}
    for sid, pdata in sorted(papers.items()):
        ordered_paras = [pdata["paragraphs"][pid] for pid in pdata["paragraph_order"]]
        serializable_papers[sid] = {
            "source_id": pdata["source_id"],
            "work_id": pdata["work_id"],
            "role": pdata["role"],
            "doi": pdata["doi"],
            "title": pdata["title"],
            "authors": pdata["authors"],
            "license": pdata["license"],
            "files": sorted(set(pdata["files"])),
            "paragraph_count": len(ordered_paras),
            "paragraphs": ordered_paras,
            "xml_paragraphs": pdata["xml_paragraphs"],
        }

    return {
        "case_id": case_id,
        "case_data": case_data,
        "output_contract": output_contract,
        "evidence_boundaries": evidence_boundaries,
        "papers": serializable_papers,
        "source_to_work": source_to_work,
        "work_to_sources": work_to_sources,
        "distinct_work_ids": sorted(work_to_sources.keys()),
        "paper1_isolation": {
            "primary_work_ids": sorted(p1_work_ids),
            "unique_dois": p1_unique_dois,
            "unique_titles": p1_unique_titles,
            "unique_authors": p1_unique_authors,
        },
        "jats_xml_formulas": jats_formulas,
    }


def _extract_candidate_terms(text: str) -> Set[str]:
    """Extract technical acronyms, chemical/material symbols, and capitalized terms."""
    candidates: Set[str] = set()
    # Acronyms, formulas, hyphenated catalyst/method identifiers
    patterns = [
        r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b",  # Cu-Ag, Cu85Ag15-NF, OD-Cu-GDE, H-cell
        r"\b(?:[A-Z][a-z]?\d+){1,}[A-Za-z0-9-]*\b",  # CO2RR, C2H4, KHCO3, Cu85Ag15
        r"\b[A-Z]{2,6}\b",  # FE, RHE, GDE, KOH, EIS, SEM
        r"\b\d+(?:\.\d+)?\s*M\s+[A-Z][A-Za-z0-9]+\b",  # 0.1 M KHCO3, 1.0 M KOH
        r"\b(?:flow[- ]cell|H-cell|gas-diffusion electrode|nanofoam|bimetallic catalyst)\b",
    ]
    for pat in patterns:
        for match in re.finditer(pat, text):
            tok = match.group(0).strip()
            if len(tok) >= 2 and tok.upper() not in TOKEN_STOPWORDS:
                candidates.add(tok)
    return candidates


def build_alignment_candidates(corpus: Dict[str, Any]) -> Dict[str, Any]:
    """Build deterministic cross-paper shared-term and non-merge candidate hints."""
    term_occurrences: Dict[str, Dict[str, List[Dict[str, str]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    work_terms: Dict[str, Set[str]] = defaultdict(set)

    for sid, pinfo in corpus["papers"].items():
        wid = pinfo["work_id"]
        for para in pinfo["paragraphs"]:
            terms = _extract_candidate_terms(para["text"])
            for term in terms:
                norm_key = term.lower()
                work_terms[wid].add(term)
                term_occurrences[norm_key][wid].append(
                    {
                        "surface": term,
                        "source_id": sid,
                        "work_id": wid,
                        "paragraph_id": para["paragraph_id"],
                    }
                )

    shared_surface_candidates: List[Dict[str, Any]] = []
    for norm_key, by_work in sorted(term_occurrences.items()):
        if len(by_work) >= 2:
            surfaces = sorted(
                {occ["surface"] for occs in by_work.values() for occ in occs}
            )
            shared_surface_candidates.append(
                {
                    "normalized_term": norm_key,
                    "surface_forms": surfaces,
                    "work_ids": sorted(by_work.keys()),
                    "occurrences": {wid: occs[:5] for wid, occs in sorted(by_work.items())},
                    "caution": (
                        "Shared surface terminology across papers does NOT imply identical "
                        "physical specimen, dataset, model instance, or experimental condition."
                    ),
                }
            )

    # Identify cross-paper terms that share a root family but differ in numeric/suffix specifiers
    # (strong candidates for non_merge_conflicts).
    def _skeleton(term: str) -> str:
        letters = re.sub(r"[^A-Za-z]+", "", term).lower()
        return letters

    possible_non_merge_pairs: List[Dict[str, Any]] = []
    work_ids = sorted(work_terms.keys())
    seen_pairs: Set[Tuple[str, str]] = set()
    for i in range(len(work_ids)):
        for j in range(i + 1, len(work_ids)):
            w1, w2 = work_ids[i], work_ids[j]
            for t1 in sorted(work_terms[w1]):
                for t2 in sorted(work_terms[w2]):
                    if t1.lower() == t2.lower():
                        continue
                    pair_key = (min(t1, t2), max(t1, t2))
                    if pair_key in seen_pairs:
                        continue
                    # Flag chemical/specimen variants sharing major prefix (e.g. Cu85Ag15-NF vs Cu70Ag30-GDE)
                    # or different molarity electrolytes / cell types.
                    s1, s2 = _skeleton(t1), _skeleton(t2)
                    prefix_match = (
                        len(s1) >= 4
                        and len(s2) >= 4
                        and s1[:4] == s2[:4]
                        and (any(ch.isdigit() for ch in t1) or any(ch.isdigit() for ch in t2))
                    )
                    electrolyte_diff = bool(
                        re.match(r"^\d+(?:\.\d+)?\s*M\s+", t1)
                        and re.match(r"^\d+(?:\.\d+)?\s*M\s+", t2)
                    )
                    reactor_diff = (
                        ("cell" in t1.lower() and "cell" in t2.lower())
                        and t1.lower() != t2.lower()
                    )
                    if prefix_match or electrolyte_diff or reactor_diff:
                        seen_pairs.add(pair_key)
                        possible_non_merge_pairs.append(
                            {
                                "term_a": t1,
                                "work_a": w1,
                                "term_b": t2,
                                "work_b": w2,
                                "reason_hint": (
                                    "Distinct stoichiometry, specimen form, electrolyte, or reactor "
                                    "across papers; evaluate as non_merge_conflict."
                                ),
                            }
                        )

    return {
        "distinct_work_ids": corpus["distinct_work_ids"],
        "shared_surface_candidates": shared_surface_candidates,
        "possible_non_merge_pairs": possible_non_merge_pairs[:30],
    }


def write_reading_pack(corpus: Dict[str, Any], work_dir: Path) -> List[Path]:
    """Write compact Stage-2 reading markdown files and draft skeleton into /app/work."""
    reading_dir = work_dir / "reading"
    reading_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    bounds = corpus["evidence_boundaries"]
    contract = corpus["output_contract"]
    overview_lines = [
        "# Corpus Reading Overview",
        "",
        f"- **case_id**: `{corpus['case_id'] or '(none)'}`",
        f"- **distinct_work_ids**: `{', '.join(corpus['distinct_work_ids'])}`",
        f"- **output_contract shape**: `{contract['shape']}`",
        f"- **required_fields**: `{', '.join(contract['required_fields'])}`",
        f"- **required_files**: `{', '.join(contract['required_files'])}`",
        f"- **locator_kind**: `{bounds['locator_kind']}`",
        f"- **has_pdf_pages**: `{bounds['has_pdf_pages']}`",
        f"- **has_image_pixels**: `{bounds['has_image_pixels']}`",
        f"- **has_supplementary_files**: `{bounds['has_supplementary_files']}`",
        f"- **has_raw_data**: `{bounds['has_raw_data']}`",
        f"- **absent_modalities**: `{', '.join(bounds['absent_modalities']) or 'none'}`",
        "",
        "## Strict Metadata Isolation Table",
        "",
        "| source_id | work_id | role | doi | title | authors | paragraphs |",
        "|---|---|---|---|---|---|---|",
    ]
    for sid, pinfo in sorted(corpus["papers"].items()):
        authors_str = ", ".join(pinfo["authors"]) if pinfo["authors"] else "(not reported)"
        overview_lines.append(
            f"| {sid} | {pinfo['work_id']} | {pinfo['role']} | {pinfo['doi'] or '(none)'} "
            f"| {pinfo['title'] or '(none)'} | {authors_str} | {pinfo['paragraph_count']} |"
        )
    overview_lines.extend(
        [
            "",
            "> **Anti-Contamination Rule**: Paper 1 DOI, title, and unique authors MUST NEVER "
            "be copied onto Paper 2 sources, entities, edges, or evidence.",
            "> **Modality Rule**: Do NOT invent PDF page numbers or numerical values from "
            "absent image pixels, supplementary files, or raw data tables.",
        ]
    )
    overview_path = reading_dir / "overview.md"
    overview_path.write_text("\n".join(overview_lines) + "\n", encoding="utf-8")
    written.append(overview_path)

    for sid, pinfo in sorted(corpus["papers"].items()):
        safe_sid = re.sub(r"[^A-Za-z0-9._-]+", "_", sid)
        paper_lines = [
            f"# Paper `{sid}` (work_id: `{pinfo['work_id']}`, role: `{pinfo['role']}`)",
            "",
            f"- **DOI**: {pinfo['doi'] or '(not reported)'}",
            f"- **Title**: {pinfo['title'] or '(not reported)'}",
            f"- **Authors**: {', '.join(pinfo['authors']) if pinfo['authors'] else '(not reported)'}",
            f"- **License**: {pinfo['license'] or '(not reported)'}",
            f"- **Files**: {', '.join(pinfo['files'])}",
            "",
            "## Verbatim Paragraphs (use exact `source_id`, `paragraph_id`, and verbatim `quote`)",
            "",
        ]
        xml_map = pinfo.get("xml_paragraphs", {})
        for para in pinfo["paragraphs"]:
            pid = para["paragraph_id"]
            paper_lines.append(f"### `[{sid} / {pid}]` ({para.get('section', 'Body')})")
            paper_lines.append("")
            paper_lines.append(para["text"])
            if pid in xml_map and xml_map[pid].get("structured_text"):
                paper_lines.append("")
                paper_lines.append(f"- *JATS XML formula check*: `{xml_map[pid]['structured_text']}`")
            paper_lines.append("")
        paper_path = reading_dir / f"{safe_sid}.md"
        paper_path.write_text("\n".join(paper_lines), encoding="utf-8")
        written.append(paper_path)

    return written


def build_draft_template(corpus: Dict[str, Any]) -> Dict[str, Any]:
    """Generate a concise structural skeleton for /app/work/kg_draft.json."""
    return {
        "case_id": corpus["case_id"],
        "summary": "Concise cross-paper scientific summary grounded strictly in raw corpus text.",
        "entities": [
            {
                "id": "E1",
                "name": "Example entity name from Paper 1",
                "canonical_name": "Example entity name",
                "type": "material|method|task|metric|finding|condition|researcher",
                "aliases": [],
                "source_id": sorted(corpus["papers"].keys())[0],
                "attribution": "author_claim|cited_prior_work|background",
                "evidence_strength": (
                    "direct_experimental|direct_author_claim|secondary_citation|"
                    "speculative_or_cooccurrence|unconfirmed"
                ),
                "attributes": {},
                "evidence": [
                    {
                        "source_id": sorted(corpus["papers"].keys())[0],
                        "paragraph_id": corpus["papers"][sorted(corpus["papers"].keys())[0]]["paragraphs"][0]["paragraph_id"],
                        "quote": "exact verbatim substring from that paragraph",
                    }
                ],
            }
        ],
        "relations": [
            {
                "id": "R1",
                "source": "E1",
                "target": "E2",
                "type": "uses|evaluates_on|compares|outperforms|supports|contradicts|depends_on",
                "direction": "directed",
                "status": "supported|conflicting|uncertain|unconfirmed",
                "attribution": "author_claim|cited_prior_work|background",
                "evidence_strength": (
                    "direct_experimental|direct_author_claim|secondary_citation|"
                    "speculative_or_cooccurrence|unconfirmed"
                ),
                "conditions": {},
                "statement": "Concise grounded relation statement.",
                "evidence": [
                    {
                        "source_id": sorted(corpus["papers"].keys())[0],
                        "paragraph_id": corpus["papers"][sorted(corpus["papers"].keys())[0]]["paragraphs"][0]["paragraph_id"],
                        "quote": "exact verbatim substring from that paragraph",
                    }
                ],
            }
        ],
        "cross_paper_alignments": [],
        "non_merge_conflicts": [],
        "unreported_items": [],
        "change_records": [],
        "custom_queries": [],
        "contract_extras": {},
    }
