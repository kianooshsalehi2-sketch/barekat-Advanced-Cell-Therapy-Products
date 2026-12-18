#!/usr/bin/env python3
"""Screen public ImmunoCAR Atlas and Zenodo metadata without downloading expression matrices.

The script downloads only discoverable, bounded metadata tables. It does not retrieve h5ad,
loom, matrix, count, FASTQ, BAM, or other large expression/raw-data assets. It writes a
field-level evidence inventory and a P0-02 compatibility report; it never assumes compatibility.
"""

from __future__ import annotations

import argparse
import ast
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

IMMUNOCAR_URL = "https://car-t-atlas.igib.res.in/"
ZENODO_LANDING_URL = "https://zenodo.org/records/22903018"
ZENODO_API_URL = "https://zenodo.org/api/records/22903018"
ZENODO_LINKED_REPO = "https://github.com/ML4BM-Lab/Functional-cart-atlas"
ZENODO_LINKED_RAW_BASE = "https://raw.githubusercontent.com/ML4BM-Lab/Functional-cart-atlas/main"
ZENODO_LINKED_WORKFLOW_FILES = (
    "Article/3_Plotting/3.6_Supplementary/3.6.11_Supplementary_Notes/"
    "3.6.11.2_Supplementary_Note_2/01_Prepare_ICANS_Data.py",
    "Article/3_Plotting/3.7_Additional_Scripts/IP_Composition_Patient_Analysis.py",
)
REPORT_TITLE = "Priority P0-02 — ImmunoCAR Atlas and Open CAR-T single-cell atlas screening"
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_METADATA_BYTES = 25 * 1024 * 1024
MAX_IMMUNOCAR_TOTAL_METADATA_BYTES = 128 * 1024 * 1024
MAX_IMMUNOCAR_DETAIL_PAGES = 60
MAX_ATLAS_PAGES = 20
MAX_JS_ASSETS = 8
MAX_API_ENDPOINTS = 8
HTTP_TIMEOUT_SECONDS = 30
MAX_TABLE_ROWS = 100_000
MAX_PATIENTS_FOR_AGGREGATION = 20_000
USER_AGENT = "CellForge-ImmunoCAR-Atlas-Screening/1.3 (+research metadata screening)"
METADATA_EXTENSIONS = (
    ".csv", ".csv.gz", ".tsv", ".tsv.gz", ".txt", ".txt.gz", ".json", ".json.gz",
    ".xlsx",
)
METADATA_NAME_TOKENS = (
    "metadata", "clinical", "patient", "participant", "subject", "sample",
    "annotation", "phenotype", "outcome", "response", "toxicity", "survival",
    "manifest", "readme",
)
EXCLUDE_NAME_TOKENS = (
    "h5ad", "loom", "matrix", "count", "counts", "expression", "rawdata",
    "raw_data", "fastq", "fastq.gz", "bam", "cram", "fragment", "fragments",
    "mtx", "feature_bc", "barcodes", "filtered_feature", "tar.gz", ".rds",
)
ANTIGENS = {
    "HER2": ("her2", "erbb2"),
    "EGFR": ("egfr",),
    "PD-L1": ("pdl1", "cd274", "programmeddeathligand1"),
    "CD19": ("cd19",),
    "CD20": ("cd20", "ms4a1"),
    "BCMA": ("bcma", "tnfrsf17", "cd269"),
    "MUC1": ("muc1",),
    "CEA": ("cea", "ceacam5"),
}
REQUIRED_HLA = ("hla-a*02:01", "hla-dr b1*01:01")
V2_REQUIRED_ANTIGENS = ("HER2", "EGFR", "PD-L1", "CD19", "CD20", "BCMA", "MUC1", "CEA")


def normalize_name(value: str) -> str:
    """Normalize a header for lexical matching without changing the displayed field name."""
    return re.sub(r"[^a-z0-9*]", "", str(value).lower())


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def request_bytes(url: str, max_bytes: int, method: str = "GET") -> tuple[bytes, dict[str, Any]]:
    """Fetch one public HTTP resource with an explicit size bound and response provenance."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json,text/csv,text/tab-separated-values,*/*;q=0.5",
        },
        method=method,
    )
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
        final_url = response.geturl()
        headers = dict(response.headers.items())
        declared = headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise ValueError(f"Resource exceeds configured limit ({declared} > {max_bytes}): {url}")
        payload = response.read(max_bytes + 1)
        if len(payload) > max_bytes:
            raise ValueError(f"Resource exceeds configured limit ({len(payload)} > {max_bytes}): {url}")
        if not payload:
            raise ValueError(f"Empty response body: {url}")
        info = {
            "requested_url": url,
            "final_url": final_url,
            "http_status": getattr(response, "status", 200),
            "content_type": headers.get("Content-Type", ""),
            "content_length_header": declared,
            "downloaded_bytes": len(payload),
            "sha256": sha256_bytes(payload),
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        return payload, info


class PageParser(HTMLParser):
    """Extract links, scripts, headings, text, and simple HTML tables without browser JS."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self.scripts: list[str] = []
        self.tables: list[dict[str, Any]] = []
        self.meta: list[dict[str, str]] = []
        self.text_parts: list[str] = []
        self._anchor: dict[str, str] | None = None
        self._script_depth = 0
        self._table: list[list[str]] | None = None
        self._table_id = ""
        self._row: list[str] | None = None
        self._cell_parts: list[str] | None = None
        self._cell_kind = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag == "a" and values.get("href"):
            self._anchor = {"href": values["href"], "text": ""}
        elif tag == "script":
            self._script_depth += 1
            if values.get("src"):
                self.scripts.append(values["src"])
        elif tag == "meta":
            self.meta.append({
                "name": values.get("name", values.get("property", "")),
                "content": values.get("content", ""),
            })
        elif tag == "table":
            self._table = []
            self._table_id = values.get("id", "")
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"th", "td"} and self._row is not None:
            self._cell_parts = []
            self._cell_kind = tag
        elif tag in {"iframe", "source"} and values.get("src"):
            self.links.append({"href": values["src"], "text": tag})

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor is not None:
            self._anchor["text"] = self._anchor["text"].strip()
            self.links.append(self._anchor)
            self._anchor = None
        elif tag == "script" and self._script_depth:
            self._script_depth -= 1
        elif tag in {"th", "td"} and self._cell_parts is not None and self._row is not None:
            self._row.append(" ".join(" ".join(self._cell_parts).split()))
            self._cell_parts = None
            self._cell_kind = ""
        elif tag == "tr" and self._row is not None and self._table is not None:
            if any(cell.strip() for cell in self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if len(self._table) >= 2:
                self.tables.append({
                    "header": self._table[0],
                    "rows": self._table[1:],
                    "table_id": self._table_id,
                })
            self._table = None
            self._table_id = ""

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.text_parts.append(text)
        if self._anchor is not None:
            self._anchor["text"] += " " + data
        if self._cell_parts is not None:
            self._cell_parts.append(data)


def is_same_origin(url: str, origin_url: str) -> bool:
    left, right = urllib.parse.urlsplit(url), urllib.parse.urlsplit(origin_url)
    return left.scheme == "https" and left.netloc.lower() == right.netloc.lower()


def has_metadata_filename(url: str, hint: str = "") -> bool:
    path = urllib.parse.urlsplit(url).path.lower()
    name = (Path(path).name + " " + hint).lower()
    if any(token in name for token in EXCLUDE_NAME_TOKENS):
        return False
    extension_match = any(path.endswith(ext) for ext in METADATA_EXTENSIONS)
    name_match = any(token in name for token in METADATA_NAME_TOKENS)
    return extension_match and name_match


def safe_filename(url: str, fallback: str) -> str:
    name = Path(urllib.parse.urlsplit(url).path).name or fallback
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return name[:160] or fallback


def decode_tabular_bytes(payload: bytes, filename: str) -> bytes:
    if filename.lower().endswith(".gz") or payload[:2] == bytes((31, 139)):
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
            decoded = stream.read(MAX_METADATA_BYTES + 1)
        if len(decoded) > MAX_METADATA_BYTES:
            raise ValueError(
                f"Expanded metadata file exceeds configured limit ({MAX_METADATA_BYTES} bytes): {filename}"
            )
        return decoded
    if len(payload) > MAX_METADATA_BYTES:
        raise ValueError(f"Metadata file exceeds configured limit: {filename}")
    return payload


def parse_csv_table(payload: bytes, filename: str) -> list[dict[str, Any]]:
    decoded = decode_tabular_bytes(payload, filename)
    text = decoded.decode("utf-8-sig", errors="replace")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel_tab if "\t" in sample.splitlines()[0] else csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames or len(reader.fieldnames) < 2:
        return []
    rows = []
    for index, row in enumerate(reader):
        if index >= MAX_TABLE_ROWS:
            break
        rows.append({str(key or "").strip(): str(value or "").strip() for key, value in row.items()})
    return [{
        "table_name": filename,
        "columns": [str(item).strip() for item in reader.fieldnames],
        "rows": rows,
    }]


def parse_json_tables(payload: bytes, filename: str) -> list[dict[str, Any]]:
    decoded = decode_tabular_bytes(payload, filename)
    parsed = json.loads(decoded.decode("utf-8-sig", errors="replace"))
    found: list[dict[str, Any]] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, list):
            dict_rows = [item for item in value[:MAX_TABLE_ROWS] if isinstance(item, dict)]
            if dict_rows:
                keys = sorted({str(key) for row in dict_rows for key in row})
                found.append({
                    "table_name": f"{filename}:{path or 'root'}",
                    "columns": keys,
                    "rows": [
                        {str(key): str(row.get(key, "")) for key in keys}
                        for row in dict_rows
                    ],
                })
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(item, (dict, list)):
                    walk(item, f"{path}.{key}" if path else str(key))

    walk(parsed, "")
    return found


def parse_xlsx_tables(payload: bytes, filename: str) -> list[dict[str, Any]]:
    """Read worksheet cells with Python stdlib only; no spreadsheet payload is retained."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        rel_map = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in rels
            if "Id" in rel.attrib and "Target" in rel.attrib
        }
        namespaces = {
            "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        }
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [
                "".join(node.itertext())
                for node in root.findall("m:si", namespaces)
            ]
        sheets = workbook.findall("m:sheets/m:sheet", namespaces)
        output = []
        for sheet in sheets[:8]:
            rel_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
            target = rel_map.get(rel_id, "")
            if not target:
                continue
            path = target if target.startswith("xl/") else "xl/" + target.lstrip("/")
            root = ElementTree.fromstring(archive.read(path))
            grid = []
            for row in root.findall(".//m:sheetData/m:row", namespaces):
                cells = []
                for cell in row.findall("m:c", namespaces):
                    value_node = cell.find("m:v", namespaces)
                    value = value_node.text if value_node is not None and value_node.text else ""
                    if cell.attrib.get("t") == "s" and value:
                        value = shared[int(value)]
                    inline = cell.find("m:is", namespaces)
                    if inline is not None:
                        value = "".join(inline.itertext())
                    cells.append(value)
                if cells:
                    grid.append(cells)
                if len(grid) >= MAX_TABLE_ROWS + 1:
                    break
            if len(grid) >= 2:
                header = [str(x).strip() for x in grid[0]]
                output.append({
                    "table_name": f"{filename}:{sheet.attrib.get('name', 'sheet')}",
                    "columns": header,
                    "rows": [
                        {header[i] if i < len(header) else f"column_{i+1}": str(v)
                         for i, v in enumerate(row)}
                        for row in grid[1:]
                    ],
                })
        return output


def parse_payload(payload: bytes, filename: str) -> list[dict[str, Any]]:
    lower = filename.lower()
    if lower.endswith(".json") or lower.endswith(".json.gz"):
        return parse_json_tables(payload, filename)
    if lower.endswith(".xlsx"):
        return parse_xlsx_tables(payload, filename)
    if lower.endswith((".csv", ".csv.gz", ".tsv", ".tsv.gz", ".txt", ".txt.gz")):
        return parse_csv_table(payload, filename)
    return []


def row_grain(columns: list[str], rows: list[dict[str, Any]]) -> tuple[str, str | None, int | None]:
    normalized = {column: normalize_name(column) for column in columns}
    patient_fields = [
        column for column, value in normalized.items()
        if value in {
            "patientid", "subjectid", "participantid", "patient",
            "subject", "participant", "normpatientname",
        }
        or value.endswith(("patientid", "subjectid", "participantid", "normpatientname"))
    ]
    cell_fields = [
        column for column, value in normalized.items()
        if value in {"cellbarcode", "barcode", "cellid", "cellbarcodeid"}
        or "cellbarcode" in value
    ]
    sample_fields = [
        column for column, value in normalized.items()
        if value in {"sampleid", "geoaccession", "gsm", "specimenid", "biosampleid"}
        or value.endswith(("sampleid", "specimenid"))
    ]
    patient_column = patient_fields[0] if patient_fields else None
    unique_patients = None
    if patient_column:
        unique_patients = len({
            str(row.get(patient_column, "")).strip()
            for row in rows
            if str(row.get(patient_column, "")).strip()
        })
    if patient_column and cell_fields:
        grain = "single-cell rows with patient linkage"
    elif patient_column and sample_fields:
        grain = "sample-level rows with patient linkage"
    elif cell_fields:
        grain = "single-cell rows"
    elif patient_column:
        grain = "patient-level rows (explicit patient/subject identifier)"
    elif sample_fields:
        grain = "sample-level rows; patient linkage not demonstrated"
    else:
        grain = "unknown; no explicit patient/sample identifier"
    return grain, patient_column, unique_patients


def is_patient_level(table: dict[str, Any]) -> bool:
    return str(table.get("row_grain", "")).startswith("patient-level rows")


def matching_fields(columns: list[str], aliases: tuple[str, ...]) -> list[str]:
    result = []
    for column in columns:
        normalized = normalize_name(column)
        if any(normalized == normalize_name(alias) or normalize_name(alias) in normalized for alias in aliases):
            result.append(column)
    return result


def examples_for(rows: list[dict[str, Any]], column: str, maximum: int = 8) -> list[str]:
    values = []
    for row in rows:
        value = str(row.get(column, "")).strip()
        if not value or len(value) > 80:
            continue
        if value not in values:
            values.append(value)
        if len(values) >= maximum:
            break
    return values


def classify_table(table: dict[str, Any]) -> dict[str, Any]:
    columns = table["columns"]
    rows = table["rows"]
    grain, patient_column, patient_count = row_grain(columns, rows)
    normalized_columns = {column: normalize_name(column) for column in columns}
    method_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in ("assay", "method", "platform", "technology", "protocol", "measurement"))
    ]
    unit_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in ("unit", "scale", "measureunit", "measurementunit"))
    ]
    modality_values = " ".join(
        value
        for column in method_fields
        for value in examples_for(rows, column, 5)
    ) if method_fields else ""
    modality_text = (" ".join(columns) + " " + modality_values).lower()
    if any(term in modality_text for term in ("cite-seq", "adt", "surface protein", "flow cytometry", "flow-cytometry", "protein")):
        modality = "protein/surface assay indicated by metadata"
    elif any(term in modality_text for term in ("scrna", "single-cell rna", "rna-seq", "transcript", "gene expression")):
        modality = "RNA/transcript expression indicated by metadata"
    else:
        modality = "measurement modality not explicit in available fields"

    antigen_results = []
    for antigen, aliases in ANTIGENS.items():
        fields = matching_fields(columns, aliases)
        if fields:
            for field in fields:
                antigen_results.append({
                    "antigen": antigen,
                    "field": field,
                    "method_fields": method_fields,
                    "unit_fields": unit_fields,
                    "method_values": {
                        key: examples_for(rows, key, 5) for key in method_fields
                    },
                    "unit_values": {
                        key: examples_for(rows, key, 5) for key in unit_fields
                    },
                    "value_examples": examples_for(rows, field, 5),
                    "modality_interpretation": modality,
                })

    qualitative_antigen_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in (
            "relapsephenotype", "antigenstatus", "tumorphenotype",
            "tumourphenotype", "antigenexpression", "immunohistochemistry",
        ))
    ]
    qualitative_antigen_values = {
        field: examples_for(rows, field, 12) for field in qualitative_antigen_fields
    }
    qualitative_antigen_labels = []
    for field, values in qualitative_antigen_values.items():
        for value in values:
            normalized_value = normalize_name(value)
            for antigen, aliases in ANTIGENS.items():
                if any(alias in normalized_value for alias in aliases):
                    qualitative_antigen_labels.append({
                        "antigen": antigen,
                        "field": field,
                    })
    qualitative_assessment_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in (
            "relapseassessment", "antigenassessment", "immunohistochemistry",
            "ihc", "stainingmethod",
        ))
    ]

    hla_fields = [
        column for column, norm in normalized_columns.items()
        if "hla" in norm
    ]
    hla_context = " ".join(
        value
        for field in hla_fields
        for value in examples_for(rows, field, 5)
    ).lower()
    hla_names = " ".join(hla_fields).lower()
    if hla_fields and any(term in (hla_names + " " + hla_context) for term in ("genotype", "allele", "typing", "dosage", "sequence", "wgs", "wes")):
        hla_kind = "genotype/allele typing fields indicated"
    elif hla_fields and any(term in (hla_names + " " + hla_context) for term in ("expression", "transcript", "rna", "counts")):
        hla_kind = "HLA expression/transcript fields only; not genotype"
    elif hla_fields:
        hla_kind = "HLA-related field exists; genotype versus expression not resolved"
    else:
        hla_kind = "no HLA field observed"

    product_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in (
            "carproduct", "product", "productnorm", "construct", "cartype",
            "scfv", "treatment", "intervention", "therapy", "treatmentarm",
        ))
        or norm in {"cartarget", "cartargets", "targetantigen"}
    ]
    target_fields = [
        column for column, norm in normalized_columns.items()
        if norm in {"target", "targetantigen", "cartarget", "cartargets"}
        or norm.endswith("targetantigen")
    ]
    endpoint_terms = (
        "response", "bestresponse", "overallresponse", "responsecategory",
        "responder", "nonresponder", "remission", "progressionfree",
        "eventfree", "overallsurvival", "diseasesurvival", "objectiveresponse",
        "orr", "recist", "lugano",
    )
    response_fields = [
        column for column, norm in normalized_columns.items()
        if (
            any(term in norm for term in endpoint_terms)
            or norm in {"os", "pfs"}
            or norm.startswith(("osstatus", "ostime", "pfsstatus", "pfstime"))
        )
        and not any(term in norm for term in ("crs", "icans", "neurotoxicity"))
    ]
    toxicity_fields = [
        column for column, norm in normalized_columns.items()
        if (
            (
                norm == "crs"
                or norm.startswith(("crs", "crsgrade", "crsseverity"))
                or norm.endswith("crs")
                or "gradecrs" in norm
                or "severitycrs" in norm
                or "cytokinereleasesyndrome" in norm
            )
            or "icans" in norm
            or "neurotoxicity" in norm
            or "icaht" in norm
        )
    ]
    generic_toxicity_fields = [
        column for column, norm in normalized_columns.items()
        if (
            norm in {"toxicity", "adverseevent", "adverseevents", "ae", "aes"}
            or any(term in norm for term in (
                "toxicitystatus", "toxicityevent", "toxicitytype",
                "adverseeventstatus", "adverseeventtype",
            ))
        )
        and column not in toxicity_fields
    ]
    generic_toxicity_values = {
        field: examples_for(rows, field, 12) for field in generic_toxicity_fields
    }
    grade_fields = [
        column for column, norm in normalized_columns.items()
        if "grade" in norm or "severity" in norm or "astct" in norm
    ]
    # Only explicit CRS/ICANS-specific timing fields satisfy this criterion.
    # Generic response times (e.g. Broad ResponseTime (M)), visit timepoints,
    # and unspecific follow-up variables must not be treated as toxicity onset.
    toxicity_specific_markers = (
        "crs", "icans", "cytokinerelease", "neurotoxicity",
    )
    toxicity_time_markers = (
        "onset", "eventdate", "dateofevent", "timeto", "duration",
        "followup", "daysafter", "daypost", "toxicitytime",
    )
    timing_fields = [
        column for column, norm in normalized_columns.items()
        if (
            any(marker in norm for marker in toxicity_specific_markers)
            and any(marker in norm for marker in toxicity_time_markers)
        )
    ]
    timepoint_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in (
            "timepoint", "visit", "collectiondate", "sampledate", "biopsydate",
        ))
    ]
    pre_treatment_fields = []
    for column, norm in normalized_columns.items():
        name_signal = any(term in norm for term in (
            "pretreatment", "preinfusion", "baseline", "pretherapy", "pretx",
            "precar", "beforeinfusion",
        ))
        value_signal = any(
            any(
                term in value.lower().replace(" ", "").replace("_", "").replace("-", "")
                for term in ("pretreatment", "preinfusion", "baseline", "beforeinfusion", "pretherapy")
            )
            for value in examples_for(rows, column, 8)
        )
        if name_signal or value_signal:
            pre_treatment_fields.append(column)
    response_assessment_time_fields = [
        column for column, norm in normalized_columns.items()
        if any(term in norm for term in (
            "responseassessmentdate", "responseassessmentday", "dateofresponse",
            "responseday", "responsetime", "bestresponsedate",
            "assessmentdate", "assessmentday", "dayofresponse",
        ))
    ]

    source_path = urllib.parse.urlsplit(str(table.get("source_url", ""))).path.lower()
    catalogue_examples = []
    if source_path.rstrip("/") == "/download":
        catalogue_columns = [
            column for column, norm in normalized_columns.items()
            if any(token in norm for token in ("dataset", "integration", "size", "md5", "checksum", "download"))
        ]
        for row in rows[:12]:
            catalogue_examples.append({
                column: str(row.get(column, ""))[:180]
                for column in catalogue_columns
            })

    return {
        "table_name": table["table_name"],
        "source_url": table.get("source_url"),
        "table_kind": (
            "download catalogue" if source_path.rstrip("/") == "/download"
            else "browse catalogue" if "/browse/" in source_path
            else "API response" if "/api/" in source_path
            else "metadata table"
        ),
        "catalogue_row_examples": catalogue_examples,
        "row_count": len(rows),
        "column_count": len(columns),
        "columns": columns,
        "row_grain": grain,
        "patient_identifier_field": patient_column,
        "unique_patient_count": patient_count,
        "sample_identifier_fields": [
            column for column, norm in normalized_columns.items()
            if "sample" in norm or norm in {"gsm", "geoaccession", "biosampleid"}
        ],
        "antigen_measurements": antigen_results,
        "qualitative_tumor_antigen_assessment": {
            "fields": qualitative_antigen_fields,
            "value_examples": qualitative_antigen_values,
            "antigen_labels_observed_in_qualitative_fields": qualitative_antigen_labels,
            "assessment_method_or_context_fields": qualitative_assessment_fields,
            "interpretation": (
                "Qualitative phenotype/assessment annotations only. These are not direct "
                "quantitative surface-protein measurements and do not satisfy the v2 "
                "percentage-positive antigen input contract."
            ),
        },
        "hla": {
            "fields": hla_fields,
            "interpretation": hla_kind,
            "required_v2_hla_fields_found": {
                "HLA-A*02:01": any("hlaa02" in normalize_name(field) for field in hla_fields),
                "HLA-DRB1*01:01": any("hladrb101" in normalize_name(field) for field in hla_fields),
            },
        },
        "car_product": {
            "fields": product_fields,
            "value_examples": {field: examples_for(rows, field, 8) for field in product_fields},
            "catalogue_target_fields": target_fields,
            "catalogue_target_value_examples": {
                field: examples_for(rows, field, 12) for field in target_fields
            },
            "product_or_construct_field_present": bool(product_fields),
            "legacy_class_mapping_values_present": any(
                any(f"carv{version}" in value.lower().replace(" ", "") for version in (1, 2, 3))
                for field in product_fields for value in examples_for(rows, field, 20)
            ),
        },
        "endpoints": {
            "response_fields": response_fields,
            "toxicity_fields": toxicity_fields,
            "generic_unclassified_toxicity_fields": generic_toxicity_fields,
            "generic_unclassified_toxicity_value_examples": generic_toxicity_values,
            "grade_or_severity_fields": grade_fields,
            "timing_fields": timing_fields,
            "timepoint_fields": timepoint_fields,
            "pre_treatment_fields": pre_treatment_fields,
            "response_assessment_time_fields": response_assessment_time_fields,
            "response_value_examples": {
                field: examples_for(rows, field, 8) for field in response_fields
            },
            "toxicity_value_examples": {
                field: examples_for(rows, field, 8) for field in toxicity_fields
            },
            "grade_value_examples": {
                field: examples_for(rows, field, 8) for field in grade_fields
            },
        },
        "measurement_context": {
            "interpreted_modality": modality,
            "method_fields": method_fields,
            "unit_fields": unit_fields,
            "method_values": {field: examples_for(rows, field, 8) for field in method_fields},
            "unit_values": {field: examples_for(rows, field, 8) for field in unit_fields},
        },
    }


def table_from_html(table: dict[str, Any], source_url: str, index: int) -> dict[str, Any] | None:
    header = [re.sub(r"\s+", " ", str(item)).strip() for item in table.get("header", [])]
    if len(header) < 2:
        return None
    rows = []
    for raw_row in table.get("rows", [])[:MAX_TABLE_ROWS]:
        if len(raw_row) < 2:
            continue
        rows.append({
            header[i] if i < len(header) else f"column_{i+1}": str(value).strip()
            for i, value in enumerate(raw_row)
        })
    if not rows:
        return None
    return {
        "table_name": f"{urllib.parse.urlsplit(source_url).path or '/'}: HTML table {index}",
        "source_url": source_url,
        "table_id": table.get("table_id", ""),
        "columns": header,
        "rows": rows,
    }


def parse_immunocar_detail_html(payload: bytes, source_url: str) -> list[dict[str, Any]]:
    """Extract patient-linked clinical rows embedded in an ImmunoCAR detail-page HTML table."""
    parser = PageParser()
    parser.feed(payload.decode("utf-8-sig", errors="replace"))
    extracted: list[dict[str, Any]] = []
    for index, html_table in enumerate(parser.tables, 1):
        table = table_from_html(html_table, source_url, index)
        if not table:
            continue
        normalized = {normalize_name(column) for column in table["columns"]}
        has_patient_id = any(
            value in {
                "patientid", "subjectid", "participantid", "patient",
                "subject", "participant", "normpatientname",
            }
            or value.endswith(("patientid", "subjectid", "participantid", "normpatientname"))
            for value in normalized
        )
        has_sample_id = any(
            value in {"sampleid", "specimenid", "biosampleid", "gsm", "geoaccession"}
            or value.endswith(("sampleid", "specimenid"))
            for value in normalized
        )
        if table.get("table_id") == "clinical-table" or (has_patient_id and has_sample_id):
            if has_patient_id:
                extracted.append(table)
    return extracted


def parse_js_resource_refs(text: str, base_url: str) -> list[str]:
    refs = set()
    patterns = (
        r"""https?://[^\s"'<>\\]+""",
        r"""["'](/[^"']*(?:api|data|download|file|dataset|metadata)[^"']*)["']""",
        r"""["']([^"']+\.(?:csv|tsv|json|xlsx)(?:\?[^"']*)?)["']""",
    )
    for pattern in patterns:
        for match in re.findall(pattern, text, flags=re.IGNORECASE):
            candidate = urllib.parse.urljoin(base_url, match.rstrip("),;"))
            if is_same_origin(candidate, base_url):
                refs.add(candidate)
    return sorted(refs)


def parse_documented_api_routes(document: str, base_url: str) -> list[dict[str, str]]:
    """Extract explicit API method/path pairs from first-party API documentation."""
    routes: dict[tuple[str, str], dict[str, str]] = {}
    pattern = re.compile(
        r"\b(GET|POST|PUT|PATCH|DELETE)\s+"
        r"((?:https?://[^/\s]+)?/api/[A-Za-z0-9_./{}?=&%:-]+)",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(document):
        method = match.group(1).upper()
        raw_path = match.group(2).rstrip("),;.")
        url = urllib.parse.urljoin(base_url, raw_path)
        if not is_same_origin(url, IMMUNOCAR_URL):
            continue
        routes[(method, url)] = {"method": method, "url": url}
    return list(routes.values())




def _dataset_route_key(dataset_name: str) -> str:
    """Return the dataset route key used by the Atlas detail pages."""
    value = str(dataset_name).strip()
    parenthetical = re.search(r"\(([^()]+)\)\s*$", value)
    if parenthetical and value.lower().startswith(("clinical trial", "clinical dataset")):
        value = parenthetical.group(1).strip()
    return value


def discover_immunocar_detail_candidates(tables: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Build per-study detail routes from the public Browse-by-Study catalogue."""
    grouped: dict[str, set[str]] = {}
    seen_pairs: set[tuple[str, str]] = set()
    for table in tables:
        columns = table.get("columns", [])
        normalized = {column: normalize_name(column) for column in columns}
        dataset_field = next(
            (
                column for column, value in normalized.items()
                if value in {"dataset", "datasetname", "study", "studyid", "geoaccession"}
            ),
            None,
        )
        therapy_field = next(
            (
                column for column, value in normalized.items()
                if value in {"therapy", "cartherapy", "carttherapy", "therapytype", "product"}
            ),
            None,
        )
        if not dataset_field or not therapy_field:
            continue
        for row in table.get("rows", []):
            dataset = _dataset_route_key(str(row.get(dataset_field, "")).strip())
            therapy = str(row.get(therapy_field, "")).strip()
            if not dataset or not therapy or dataset.lower() in {"nan", "none", "dataset"}:
                continue
            pair = (dataset, therapy)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            grouped.setdefault(dataset, set()).add(therapy)

    candidates: list[dict[str, str]] = []
    for dataset, therapies in grouped.items():
        for therapy in sorted(therapies):
            slug = dataset
            if len(therapies) > 1:
                product_suffix = re.sub(r"\s+therapy$", "", therapy, flags=re.IGNORECASE).strip()
                product_suffix = re.sub(r"[^A-Za-z0-9._-]+", "-", product_suffix).strip("-")
                slug = f"{dataset}_{product_suffix}"
            if not slug or "/" in slug or "\\" in slug:
                continue
            candidates.append({
                "dataset": dataset,
                "therapy": therapy,
                "slug": slug,
                "detail_url": urllib.parse.urljoin(
                    IMMUNOCAR_URL, f"dataset/{urllib.parse.quote(slug, safe='._-')}"
                ),
                "clinical_table_selector": "#clinical-table",
            })
    return candidates[:MAX_IMMUNOCAR_DETAIL_PAGES]


def aggregate_patient_table_from_samples(table: dict[str, Any]) -> dict[str, Any] | None:
    """Create a de-identified patient summary only for patients with one sample ID."""
    patient_field = table.get("patient_identifier_field")
    if not patient_field or not str(table.get("row_grain", "")).startswith(
        "sample-level rows with patient linkage"
    ):
        return None

    columns = list(table.get("columns", []))
    normalized = {column: normalize_name(column) for column in columns}
    sample_fields = [
        column for column, value in normalized.items()
        if value in {"sampleid", "specimenid", "biosampleid", "gsm", "geoaccession"}
        or value.endswith(("sampleid", "specimenid"))
    ]
    if not sample_fields:
        return None
    sample_id_field = sample_fields[0]
    excluded = {patient_field, *sample_fields}
    excluded_names = {
        "sno", "rownumber", "rawdata", "cellsbeforeprocessing",
        "cellsafterprocessing", "cellnumber", "cellcount",
    }
    excluded.update(column for column, value in normalized.items() if value in excluded_names)

    grouped: dict[str, dict[str, set[str]]] = {}
    patient_sample_ids: dict[str, set[str]] = {}
    patient_missing_sample_rows: dict[str, int] = {}
    for row in table.get("rows", []):
        patient_key = str(row.get(patient_field, "")).strip()
        if not patient_key or patient_key.lower() in {"nan", "none", "<na>"}:
            continue
        patient_values = grouped.get(patient_key)
        if patient_values is None:
            if len(grouped) >= MAX_PATIENTS_FOR_AGGREGATION:
                return None
            patient_values = {column: set() for column in columns if column not in excluded}
            grouped[patient_key] = patient_values
            patient_sample_ids[patient_key] = set()
            patient_missing_sample_rows[patient_key] = 0

        sample_value = str(row.get(sample_id_field, "") or "").strip()
        if sample_value.lower() in {"", "nan", "none", "<na>"}:
            patient_missing_sample_rows[patient_key] += 1
        else:
            patient_sample_ids[patient_key].add(sample_value)

        for column in patient_values:
            raw = row.get(column, "")
            value = "" if raw is None else str(raw).strip()
            if value.lower() in {"", "nan", "none", "<na>"}:
                continue
            observed = patient_values[column]
            if value in observed or len(observed) < 2:
                observed.add(value)

    source_patient_count = len(grouped)
    eligible_patient_keys = [
        patient_key
        for patient_key in grouped
        if len(patient_sample_ids.get(patient_key, set())) == 1
        and patient_missing_sample_rows.get(patient_key, 0) == 0
    ]
    if not eligible_patient_keys:
        return None

    patient_count = len(eligible_patient_keys)
    patients_with_multiple_samples = sum(
        len(patient_sample_ids.get(patient_key, set())) > 1
        for patient_key in grouped
    )
    patients_with_missing_sample_id = sum(
        len(patient_sample_ids.get(patient_key, set())) == 0
        or patient_missing_sample_rows.get(patient_key, 0) > 0
        for patient_key in grouped
    )

    coverage: dict[str, dict[str, int]] = {}
    stable_fields: list[str] = []
    for column in columns:
        if column in excluded:
            continue
        consistent = 0
        conflicts = 0
        missing = 0
        for patient_key in eligible_patient_keys:
            observed = grouped[patient_key].get(column, set())
            if len(observed) == 1:
                consistent += 1
            elif len(observed) > 1:
                conflicts += 1
            else:
                missing += 1
        if consistent:
            stable_fields.append(column)
        coverage[column] = {
            "patients_with_one_consistent_value": consistent,
            "patients_with_conflicting_values": conflicts,
            "patients_missing": missing,
            "patient_count": patient_count,
        }

    patient_rows = []
    for index, patient_key in enumerate(eligible_patient_keys, start=1):
        output_row: dict[str, str] = {patient_field: f"SCREEN_PATIENT_{index:08d}"}
        for column in stable_fields:
            observed = grouped[patient_key].get(column, set())
            output_row[column] = next(iter(observed)) if len(observed) == 1 else ""
        patient_rows.append(output_row)

    return {
        "table_name": f"{table.get('table_name', 'clinical_features')}: patient-level aggregation",
        "source_url": table.get("source_url", ""),
        "columns": [patient_field, *stable_fields],
        "rows": patient_rows,
        "table_kind": "de-identified patient-level aggregation from per-sample metadata",
        "patient_level_field_coverage": coverage,
        "patient_aggregation_source_row_count": len(table.get("rows", [])),
        "patient_sample_selection": {
            "sample_identifier_field": sample_id_field,
            "source_patient_count": source_patient_count,
            "retained_patient_count": patient_count,
            "patients_with_multiple_samples": patients_with_multiple_samples,
            "patients_with_missing_sample_id": patients_with_missing_sample_id,
            "patients_excluded_for_sample_ambiguity": source_patient_count - patient_count,
            "all_retained_patients_have_exactly_one_sample": True,
            "prespecified_sample_selection_rule_documented": False,
        },
        "patient_aggregation_method": (
            "Grouped by source Patient ID in memory; emitted synthetic SCREEN_PATIENT keys only. "
            "Only patients with exactly one distinct sample identifier and no rows missing that "
            "identifier were retained. No protocol-level prespecified sample-selection rule was "
            "inferred. A field is populated only when exactly one non-missing value occurs across "
            "that patient's rows. Varying sample/timepoint fields are blanked."
        ),
    }



def screen_immunocar_dataset_pages(source: dict[str, Any]) -> None:
    """Read bounded, server-rendered per-study Clinical Features tables from detail pages."""
    candidates = discover_immunocar_detail_candidates(source.get("tables", []))
    source["dataset_detail_candidates"] = candidates
    source["dataset_detail_attempts"] = []
    transferred = 0

    for candidate in candidates:
        remaining = MAX_IMMUNOCAR_TOTAL_METADATA_BYTES - transferred
        if remaining <= 0:
            source["errors"].append({
                "url": candidate["detail_url"],
                "error": (
                    "Cumulative ImmunoCAR clinical-metadata page budget exhausted; "
                    "remaining study detail pages were not requested."
                ),
            })
            break
        try:
            payload, info = request_bytes(
                candidate["detail_url"], min(MAX_PAGE_BYTES, remaining)
            )
            transferred += info["downloaded_bytes"]
            filename = f"{candidate['slug']}_clinical_features.html"
            tables = parse_immunocar_detail_html(payload, candidate["detail_url"])
            if not tables:
                source["dataset_detail_attempts"].append({
                    **candidate,
                    "status": "detail_page_without_patient_linked_clinical_table",
                    "downloaded_bytes": info["downloaded_bytes"],
                    "sha256": info["sha256"],
                    "parsed_table_count": 0,
                    "content_type": info.get("content_type", ""),
                })
                continue

            for table in tables:
                table["source_url"] = candidate["detail_url"]
                table["table_name"] = filename
                table["table_kind"] = (
                    "downloaded per-study Clinical Features HTML table (sample-level)"
                )
                table["dataset_slug"] = candidate["slug"]
                table["catalogue_therapy"] = candidate["therapy"]
                table["extraction_method"] = (
                    "Parsed the server-rendered #clinical-table from the public dataset detail HTML; "
                    "the CSV button is client-side DataTables export."
                )
                source["tables"].append(table)
                patient_aggregate = aggregate_patient_table_from_samples(
                    {**table, **classify_table(table)}
                )
                if patient_aggregate:
                    patient_aggregate["dataset_slug"] = candidate["slug"]
                    patient_aggregate["catalogue_therapy"] = candidate["therapy"]
                    source["tables"].append(patient_aggregate)

            source["metadata_downloads"].append({
                **info,
                "filename": filename,
                "download_type": "per-study clinical-features HTML",
                "dataset_slug": candidate["slug"],
                "catalogue_therapy": candidate["therapy"],
                "parsed_table_count": len(tables),
                "patient_linked_table_count": len(tables),
                "table_row_counts": [len(table.get("rows", [])) for table in tables],
                "clinical_table_selector": candidate["clinical_table_selector"],
            })
            source["dataset_detail_attempts"].append({
                **candidate,
                "status": "clinical_features_html_table_extracted",
                "downloaded_bytes": info["downloaded_bytes"],
                "sha256": info["sha256"],
                "parsed_table_count": len(tables),
                "table_row_counts": [len(table.get("rows", [])) for table in tables],
                "content_type": info.get("content_type", ""),
            })
        except urllib.error.HTTPError as exc:
            source["dataset_detail_attempts"].append({
                **candidate,
                "status": f"http_error_{exc.code}",
                "error": f"HTTP {exc.code}: {exc.reason}",
            })
            source["errors"].append({
                "url": candidate["detail_url"],
                "error": f"HTTP {exc.code}: {exc.reason}",
            })
        except Exception as exc:
            source["dataset_detail_attempts"].append({
                **candidate,
                "status": "download_or_parse_error",
                "error": f"{type(exc).__name__}: {exc}",
            })
            source["errors"].append({
                "url": candidate["detail_url"],
                "error": f"{type(exc).__name__}: {exc}",
            })

    source["immunocar_clinical_metadata_download_bytes"] = transferred
    source["immunocar_clinical_metadata_download_budget_bytes"] = MAX_IMMUNOCAR_TOTAL_METADATA_BYTES

def discover_immunocar_resources() -> dict[str, Any]:
    """Inspect first-party Atlas pages and bounded public metadata endpoints."""
    source: dict[str, Any] = {
        "name": "ImmunoCAR Atlas",
        "landing_url": IMMUNOCAR_URL,
        "access_status": "not_attempted",
        "page_evidence": [],
        "metadata_downloads": [],
        "dataset_detail_candidates": [],
        "dataset_detail_attempts": [],
        "immunocar_clinical_metadata_download_bytes": 0,
        "immunocar_clinical_metadata_download_budget_bytes": MAX_IMMUNOCAR_TOTAL_METADATA_BYTES,
        "discovered_metadata_links": [],
        "discovered_api_references": [],
        "documented_api_endpoints": [],
        "catalogue_pages": [],
        "tables": [],
        "errors": [],
    }
    queue = [
        IMMUNOCAR_URL,
        urllib.parse.urljoin(IMMUNOCAR_URL, "browse/by_study"),
        urllib.parse.urljoin(IMMUNOCAR_URL, "help"),
        urllib.parse.urljoin(IMMUNOCAR_URL, "api-docs"),
        urllib.parse.urljoin(IMMUNOCAR_URL, "download"),
    ]
    visited: set[str] = set()
    candidate_files: dict[str, str] = {}
    api_candidates: set[str] = set()
    js_assets: list[str] = []

    def eligible_metadata_file(target: str, hint: str, page_url: str) -> bool:
        if has_metadata_filename(target, hint):
            return True
        path = urllib.parse.urlsplit(target).path.lower()
        page_path = urllib.parse.urlsplit(page_url).path.lower()
        extension_match = any(path.endswith(ext) for ext in METADATA_EXTENSIONS)
        excluded = any(token in (Path(path).name + " " + hint).lower() for token in EXCLUDE_NAME_TOKENS)
        # On the explicit download catalogue only, permit small tabular files
        # whose names are generic (e.g. cohort.csv); matrices/counts/raw files
        # are still excluded and every download remains byte-bounded.
        return page_path.rstrip("/") == "/download" and extension_match and not excluded

    def add_api_reference(target: str, reason: str) -> None:
        parsed = urllib.parse.urlsplit(target)
        if not is_same_origin(target, IMMUNOCAR_URL):
            return
        if "{" in parsed.path or "}" in parsed.path or "<" in parsed.path or ">" in parsed.path:
            return
        api_candidates.add(target)
        source["discovered_api_references"].append({
            "url": target,
            "discovered_from": reason,
        })

    while queue and len(visited) < MAX_ATLAS_PAGES:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            payload, info = request_bytes(url, MAX_PAGE_BYTES)
        except Exception as exc:
            source["errors"].append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
            continue
        if url == IMMUNOCAR_URL:
            source["access_status"] = "landing_page_reachable"
        info["resource_type"] = "html_or_page"
        info["page_url"] = url
        parser = PageParser()
        content_type = info.get("content_type", "").lower()
        body_text = payload.decode("utf-8", errors="replace")
        if "json" in content_type or body_text.lstrip().startswith(("{", "[")):
            try:
                tables = parse_json_tables(payload, safe_filename(url, "atlas-page.json"))
                for table in tables:
                    table["source_url"] = url
                source["tables"].extend(tables)
                source["page_evidence"].append({**info, "json_tables": len(tables)})
                continue
            except Exception:
                pass

        parser.feed(body_text)
        page_path = urllib.parse.urlsplit(url).path.lower()
        documented_api_routes = parse_documented_api_routes(
            body_text + "\n" + " ".join(parser.text_parts), url
        )
        for route in documented_api_routes:
            source["documented_api_endpoints"].append({
                **route,
                "documented_on": url,
                "attempted": False,
            })
            if route["method"] == "GET":
                parsed_route = urllib.parse.urlsplit(route["url"])
                if not parsed_route.query and not any(
                    marker in parsed_route.path for marker in ("{", "}", "<", ">")
                ):
                    add_api_reference(route["url"], f"documented GET route at {url}")
        is_documentation_page = any(token in page_path for token in (
            "/help", "/api-docs", "/references", "/team", "/feedback",
        ))
        html_tables = []
        if not is_documentation_page:
            for index, table in enumerate(parser.tables, 1):
                converted = table_from_html(table, url, index)
                if converted:
                    html_tables.append(converted)
        source["tables"].extend(html_tables)

        api_refs = parse_js_resource_refs(" ".join(parser.text_parts), url)
        download_links = []
        link_records = []
        for link in parser.links:
            target = urllib.parse.urljoin(url, link.get("href", "").strip())
            hint = link.get("text", "").strip()
            if not target.startswith("https://"):
                continue
            link_records.append({"url": target, "text": hint[:160]})
            path = urllib.parse.urlsplit(target).path.lower()
            likely_download = (
                "download" in hint.lower()
                or any(path.endswith(ext) for ext in METADATA_EXTENSIONS)
                or any(token in path for token in ("download", "export", "clinical", "metadata", "cohort"))
            )
            if likely_download:
                download_links.append({"url": target, "text": hint})
            if eligible_metadata_file(target, hint, url):
                candidate_files[target] = hint or f"linked from {url}"
            elif is_same_origin(target, IMMUNOCAR_URL):
                link_hint = (hint + " " + target).lower()
                if (
                    any(term in link_hint for term in (
                        "download", "clinical", "patient", "metadata", "sample", "cohort",
                        "study", "data", "atlas", "about", "documentation", "browse",
                    ))
                    or (
                        urllib.parse.urlsplit(target).path.lower() == "/browse/by_timepoint"
                        and "timepoint=" in urllib.parse.urlsplit(target).query.lower()
                    )
                ) and target not in visited and target not in queue:
                    queue.append(target)

        for route in documented_api_routes:
            if route["method"] == "GET":
                add_api_reference(route["url"], f"documented GET route at {url}")

        for ref in api_refs:
            if has_metadata_filename(ref):
                candidate_files[ref] = "metadata file reference in page JavaScript/text"
            elif any(token in urllib.parse.urlsplit(ref).path.lower() for token in (
                "/api", "data", "dataset", "download", "export", "clinical", "metadata",
            )):
                add_api_reference(ref, url)

        if page_path.rstrip("/") in {"/download", "/api-docs"} or "/browse/" in page_path:
            source["catalogue_pages"].append({
                "url": url,
                "page_type": (
                    "download_catalogue" if page_path.rstrip("/") == "/download"
                    else "api_documentation" if page_path.rstrip("/") == "/api-docs"
                    else "browse_catalogue"
                ),
                "html_table_count": len(html_tables),
                "download_like_links": download_links[:100],
                "links": link_records[:120],
                "api_references": api_refs[:100],
                "documented_api_endpoints": documented_api_routes[:100],
            })

        source["page_evidence"].append({
            **info,
            "page_kind": (
                "documentation" if is_documentation_page
                else "download_catalogue" if page_path.rstrip("/") == "/download"
                else "browse_catalogue" if "/browse/" in page_path
                else "public_atlas_page"
            ),
            "title_or_text_excerpt": " ".join(parser.text_parts[:40])[:1200],
            "link_count": len(parser.links),
            "script_count": len(parser.scripts),
            "html_table_count": len(html_tables),
            "documentation_tables_excluded": len(parser.tables) if is_documentation_page else 0,
            "download_like_links": download_links[:80],
            "inline_api_reference_count": len(api_refs),
            "documented_api_endpoints": documented_api_routes[:80],
            "meta": parser.meta[:40],
        })

        for script in parser.scripts:
            target = urllib.parse.urljoin(url, script)
            if (
                is_same_origin(target, IMMUNOCAR_URL)
                and target not in js_assets
                and len(js_assets) < MAX_JS_ASSETS
            ):
                js_assets.append(target)

    # Examine first-party JS assets referenced by data/download/API pages.
    for js_url in js_assets:
        try:
            payload, info = request_bytes(js_url, MAX_PAGE_BYTES)
            refs = parse_js_resource_refs(payload.decode("utf-8", errors="replace"), js_url)
            source["page_evidence"].append({
                **info,
                "resource_type": "javascript_asset",
                "discovered_resource_reference_count": len(refs),
            })
            for ref in refs:
                if eligible_metadata_file(ref, "", js_url):
                    candidate_files[ref] = "discovered in first-party JavaScript"
                elif any(token in urllib.parse.urlsplit(ref).path.lower() for token in (
                    "/api", "data", "dataset", "download", "export", "clinical", "metadata",
                )):
                    add_api_reference(ref, js_url)
        except Exception as exc:
            source["errors"].append({"url": js_url, "error": f"{type(exc).__name__}: {exc}"})

    # Fetch only public, same-origin API references, bounded to 5 MB per response.
    # An endpoint requiring an unsupported POST/session parameter is recorded as inaccessible.
    for ref in sorted(api_candidates)[:MAX_API_ENDPOINTS]:
        if ref in visited:
            continue
        try:
            payload, info = request_bytes(ref, MAX_PAGE_BYTES)
            for endpoint in source["documented_api_endpoints"]:
                if endpoint["url"] == ref and endpoint["method"] == "GET":
                    endpoint["attempted"] = True
                    endpoint["http_status"] = info.get("http_status")
                    endpoint["response_sha256"] = info.get("sha256")
                    endpoint["downloaded_bytes"] = info.get("downloaded_bytes")
            content_type = info.get("content_type", "").lower()
            body = payload.decode("utf-8", errors="replace")
            api_tables = []
            if "json" in content_type or body.lstrip().startswith(("{", "[")):
                api_tables = parse_json_tables(payload, safe_filename(ref, "atlas-api.json"))
            else:
                api_parser = PageParser()
                api_parser.feed(body)
                for index, html_table in enumerate(api_parser.tables, 1):
                    converted = table_from_html(html_table, ref, index)
                    if converted:
                        api_tables.append(converted)
            for table in api_tables:
                table["source_url"] = ref
                table["table_name"] = f"{ref}: {table['table_name']}"
            source["tables"].extend(api_tables)
            source["page_evidence"].append({
                **info,
                "resource_type": "discovered_api_endpoint",
                "parsed_table_count": len(api_tables),
            })
        except Exception as exc:
            source["errors"].append({"url": ref, "error": f"{type(exc).__name__}: {exc}"})

    for index, (url, hint) in enumerate(sorted(candidate_files.items()), 1):
        try:
            payload, info = request_bytes(url, MAX_METADATA_BYTES)
            filename = safe_filename(url, f"immunocar-metadata-{index}.csv")
            tables = parse_payload(payload, filename)
            if not tables:
                source["metadata_downloads"].append({
                    **info,
                    "filename": filename,
                    "parsed_table_count": 0,
                    "screening_note": "downloaded but no supported tabular structure was parsed",
                })
                continue
            for table in tables:
                table["source_url"] = url
                table["table_name"] = table.get("table_name", filename)
            source["tables"].extend(tables)
            source["metadata_downloads"].append({
                **info,
                "filename": filename,
                "link_text": hint,
                "parsed_table_count": len(tables),
            })
        except Exception as exc:
            source["errors"].append({"url": url, "error": f"{type(exc).__name__}: {exc}"})

    screen_immunocar_dataset_pages(source)
    source["table_summaries"] = []
    for table in source.pop("tables"):
        summary = classify_table(table)
        for key in (
            "table_kind", "dataset_slug", "catalogue_therapy",
            "patient_level_field_coverage", "patient_aggregation_source_row_count",
            "patient_sample_selection", "patient_aggregation_method",
        ):
            if key in table:
                summary[key] = table[key]
        source["table_summaries"].append(summary)
    if source["access_status"] == "not_attempted":
        source["access_status"] = "landing_page_unavailable"
    source["patient_linked_sample_metadata_found"] = any(
        str(table.get("row_grain", "")).startswith(
            ("sample-level rows with patient linkage", "single-cell rows with patient linkage")
        )
        for table in source["table_summaries"]
    )
    source["patient_level_metadata_found"] = any(
        is_patient_level(table) for table in source["table_summaries"]
    )
    source["patient_level_metadata_note"] = (
        "At least one tabular record set with an explicit patient/subject/participant identifier was observed."
        if source["patient_level_metadata_found"]
        else "No screened table exposed an explicit patient/subject/participant identifier; sample or cell-level labels do not establish patient-level metadata."
    )
    return source


def zenodo_metadata_candidate(file_record: dict[str, Any]) -> bool:
    key = str(file_record.get("key", ""))
    size = int(file_record.get("size", 0) or 0)
    return (
        has_metadata_filename(key)
        and 0 < size <= MAX_METADATA_BYTES
    )


def _literal_module_assignments(source_text: str) -> tuple[dict[str, Any], dict[str, int]]:
    """Read top-level literal Python assignments without executing repository code."""
    tree = ast.parse(source_text)
    values: dict[str, Any] = {}
    lines: dict[str, int] = {}
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value_node = node.value
        if value_node is None:
            continue
        try:
            literal_value = ast.literal_eval(value_node)
        except (ValueError, TypeError, SyntaxError):
            literal_value = None
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and literal_value is not None:
                values[target.id] = literal_value
                lines[target.id] = node.lineno
            elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value_node, (ast.Tuple, ast.List)):
                try:
                    for name_node, value_item in zip(target.elts, value_node.elts):
                        if isinstance(name_node, ast.Name):
                            values[name_node.id] = ast.literal_eval(value_item)
                            lines[name_node.id] = node.lineno
                except (ValueError, TypeError, SyntaxError):
                    continue
    return values, lines


def extract_workflow_script_schema(source_text: str, source_file: str) -> dict[str, Any]:
    """Extract field names and literal categories from a linked workflow without executing it."""
    tree = ast.parse(source_text)
    values, line_numbers = _literal_module_assignments(source_text)
    metadata_columns = values.get("metadata_columns", {})
    if not isinstance(metadata_columns, dict):
        metadata_columns = {}

    patient_id_field = values.get("patient_id") or values.get("PATIENT")
    response_field = values.get("RESPONSE")
    study_field = values.get("STUDY")
    sample_field = values.get("SAMPLE")
    filters = values.get("FILTERS", {})
    if not isinstance(filters, dict):
        filters = {}

    string_literals = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    costimulation_domains = [
        value for value in ("CD28", "4-1BB") if value in string_literals
    ]
    response_categories = []
    response_category_match = re.search(
        r"categories\s*=\s*\[\s*['\"]NR['\"]\s*,\s*['\"]CR['\"]\s*\]",
        source_text,
    )
    if response_category_match:
        response_categories = ["NR", "CR"]

    icans_categories = values.get("icans_categories", set())
    if isinstance(icans_categories, (set, list, tuple)):
        icans_categories = sorted(str(value) for value in icans_categories)
    else:
        icans_categories = []

    needed_columns_fields = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "needed_columns"
            for target in node.targets
        ) and isinstance(node.value, (ast.List, ast.Tuple)):
            needed_columns_fields = [
                item.value for item in node.value.elts
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            ]
            break
    metadata_fields = list(dict.fromkeys(
        str(value) for value in metadata_columns.values() if isinstance(value, str)
    ))
    patient_fields = list(dict.fromkeys(
        ([str(patient_id_field)] if patient_id_field else [])
        + metadata_fields
        + ([str(sample_field)] if sample_field else [])
        + ([str(study_field)] if study_field else [])
        + ([str(response_field)] if response_field else [])
        + needed_columns_fields
        + [str(key) for key in filters]
    ))
    clinical_fields = [
        field for field in patient_fields
        if any(token in normalize_name(field) for token in (
            "icans", "crs", "response", "age", "sex", "disease", "study",
            "patient", "construct", "scfv",
        ))
    ]
    product_fields = list(dict.fromkeys(
        field for field in patient_fields
        if any(token in normalize_name(field) for token in ("construct", "scfv", "product"))
    ))
    endpoint_fields = list(dict.fromkeys(
        field for field in patient_fields
        if any(token in normalize_name(field) for token in (
            "icans", "crs", "response", "maxresponse",
        ))
    ))

    return {
        "source_file": source_file,
        "patient_identifier_field": patient_id_field,
        "sample_field": sample_field,
        "study_field": study_field,
        "response_field": response_field,
        "patient_metadata_field_map": metadata_columns,
        "patient_metadata_fields": patient_fields,
        "clinical_metadata_fields": clinical_fields,
        "toxicity_endpoint_fields": [
            field for field in endpoint_fields
            if "icans" in normalize_name(field) or "crs" in normalize_name(field)
        ],
        "response_endpoint_fields": [
            field for field in endpoint_fields
            if "response" in normalize_name(field)
        ],
        "car_product_fields": product_fields,
        "timepoint_filter": {
            "field": next(
                (str(key) for key in filters if normalize_name(str(key)) == "timepointranges"),
                None,
            ),
            "value": next(
                (str(value) for key, value in filters.items()
                 if normalize_name(str(key)) == "timepointranges"),
                None,
            ),
        },
        "filters": {str(key): str(value) for key, value in filters.items()},
        "icans_grade_categories": icans_categories,
        "response_analysis_categories": response_categories,
        "costimulation_domains_in_source_logic": costimulation_domains,
        "patient_level_grouping_logic_present": (
            "groupby(patient_id" in source_text
            or "groupby(PATIENT" in source_text
        ),
        "patient_metadata_consistency_checks_present": (
            "check_patient_variable" in source_text
            or "nunique().eq(1)" in source_text
        ),
        "crs_missingness_handling_note_present": (
            "CRS is excluded from imputation" in source_text
        ),
        "line_references": {
            key: line_numbers[key]
            for key in ("patient_id", "metadata_columns", "icans_categories", "PATIENT", "RESPONSE", "FILTERS")
            if key in line_numbers
        },
        "explicit_HLA_genotype_fields_in_patient_contract": any(
            "hla" in normalize_name(field) for field in patient_fields
        ),
        "explicit_eight_antigen_surface_panel_fields_in_patient_contract": all(
            any(alias in normalize_name(field) for field in patient_fields)
            for alias in (
                "her2", "egfr", "cd274", "cd19", "cd20", "tnfrsf17",
                "muc1", "ceacam5",
            )
        ),
    }


def discover_zenodo_linked_workflow_schema(
    zenodo_files: list[dict[str, Any]],
) -> dict[str, Any]:
    """Inspect small linked source-code files; never fetch the linked large H5AD payload."""
    result: dict[str, Any] = {
        "repository": ZENODO_LINKED_REPO,
        "repository_linked_from_zenodo_description": True,
        "status": "not_attempted",
        "source_scripts": [],
        "direct_payload_schema_verification": False,
        "note": (
            "This is source-code schema documentation from the repository linked by the Zenodo record. "
            "It is not a direct extraction of the compressed H5AD rows."
        ),
    }
    schemas = []
    for path in ZENODO_LINKED_WORKFLOW_FILES:
        url = f"{ZENODO_LINKED_RAW_BASE}/{path}"
        try:
            payload, info = request_bytes(url, MAX_PAGE_BYTES)
            text_body = payload.decode("utf-8-sig", errors="replace")
            schema = extract_workflow_script_schema(text_body, path)
            result["source_scripts"].append({
                **info,
                "path": path,
                "schema": schema,
            })
            schemas.append(schema)
        except Exception as exc:
            result["source_scripts"].append({
                "path": path,
                "url": url,
                "error": f"{type(exc).__name__}: {exc}",
            })

    def unique(items: list[Any]) -> list[Any]:
        return list(dict.fromkeys(item for item in items if item not in (None, "")))

    all_fields = unique([
        field for schema in schemas for field in schema.get("patient_metadata_fields", [])
    ])
    patient_id_fields = unique([
        schema.get("patient_identifier_field") for schema in schemas
    ])
    toxicity_fields = unique([
        field for schema in schemas for field in schema.get("toxicity_endpoint_fields", [])
    ])
    response_fields = unique([
        field for schema in schemas for field in schema.get("response_endpoint_fields", [])
    ])
    product_fields = unique([
        field for schema in schemas for field in schema.get("car_product_fields", [])
    ])
    icans_categories = unique([
        value for schema in schemas for value in schema.get("icans_grade_categories", [])
    ])
    response_analysis_categories = unique([
        value for schema in schemas for value in schema.get("response_analysis_categories", [])
    ])
    costimulation_domains = unique([
        value for schema in schemas
        for value in schema.get("costimulation_domains_in_source_logic", [])
    ])
    zenodo_names = {str(item.get("key", "")) for item in zenodo_files}
    matched_file = (
        "Python_scVI_adata_big_V4_state4.h5ad.gz"
        if "Python_scVI_adata_big_V4_state4.h5ad.gz" in zenodo_names
        else None
    )
    result.update({
        "status": "linked_workflow_schema_found" if schemas else "linked_workflow_unavailable",
        "patient_identifier_fields": patient_id_fields,
        "patient_metadata_fields": all_fields,
        "toxicity_endpoint_fields": toxicity_fields,
        "response_endpoint_fields": response_fields,
        "car_product_fields": product_fields,
        "icans_grade_categories": icans_categories,
        "response_analysis_categories": response_analysis_categories,
        "costimulation_domains_in_source_logic": costimulation_domains,
        "matched_zenodo_payload_file": matched_file,
        "matched_payload_is_gzip_compressed": bool(matched_file and matched_file.endswith(".gz")),
        "matched_payload_size_bytes": next(
            (item.get("size") for item in zenodo_files if item.get("key") == matched_file),
            None,
        ),
        "matched_payload_checksum": next(
            (item.get("checksum") for item in zenodo_files if item.get("key") == matched_file),
            None,
        ),
        "direct_patient_rows_read_from_matched_gzip_payload": False,
        "explicit_HLA_genotype_fields_in_linked_patient_contract": any(
            schema.get("explicit_HLA_genotype_fields_in_patient_contract") for schema in schemas
        ),
        "explicit_eight_antigen_surface_panel_fields_in_linked_patient_contract": any(
            schema.get("explicit_eight_antigen_surface_panel_fields_in_patient_contract") for schema in schemas
        ),
        "source_workflow_documents_patient_level_grouping": any(
            schema.get("patient_level_grouping_logic_present") for schema in schemas
        ),
        "source_workflow_documents_patient_metadata_consistency_checks": any(
            schema.get("patient_metadata_consistency_checks_present") for schema in schemas
        ),
        "source_workflow_documents_CRS_missingness_handling": any(
            schema.get("crs_missingness_handling_note_present") for schema in schemas
        ),
    })
    return result


def discover_zenodo_resources() -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    source: dict[str, Any] = {
        "name": "Open CAR-T single-cell atlas",
        "landing_url": ZENODO_LANDING_URL,
        "api_url": ZENODO_API_URL,
        "access_status": "not_attempted",
        "record_metadata": {},
        "file_inventory": [],
        "metadata_downloads": [],
        "table_summaries": [],
        "errors": [],
    }
    try:
        payload, info = request_bytes(ZENODO_API_URL, MAX_PAGE_BYTES)
        record = json.loads(payload.decode("utf-8", errors="replace"))
        meta = record.get("metadata", {})
        license_info = meta.get("license") or {}
        source["access_status"] = "record_api_reachable"
        source["record_metadata"] = {
            "id": record.get("id"),
            "doi": meta.get("doi"),
            "title": meta.get("title"),
            "publication_date": meta.get("publication_date"),
            "creators": [item.get("name") for item in meta.get("creators", []) if isinstance(item, dict)],
            "description_excerpt": re.sub(r"<[^>]+>", " ", str(meta.get("description", "")))[:1600],
            "keywords": meta.get("keywords", []),
            "access_right": meta.get("access_right"),
            "license_id": license_info.get("id") if isinstance(license_info, dict) else None,
            "license_title": license_info.get("title") if isinstance(license_info, dict) else None,
            "related_identifiers": meta.get("related_identifiers", []),
        }
        source["record_response"] = info
        files = record.get("files", [])
        for item in files:
            links = item.get("links", {}) if isinstance(item, dict) else {}
            source["file_inventory"].append({
                "key": item.get("key"),
                "size_bytes": item.get("size"),
                "checksum": item.get("checksum"),
                "type": item.get("type"),
                "metadata_candidate": zenodo_metadata_candidate(item),
                "download_url_available": bool(links.get("self") or links.get("download")),
            })
        candidates = [item for item in files if isinstance(item, dict) and zenodo_metadata_candidate(item)]
        for index, item in enumerate(candidates, 1):
            links = item.get("links", {})
            download_url = links.get("self") or links.get("download")
            if not download_url:
                source["errors"].append({
                    "filename": item.get("key"),
                    "error": "Zenodo API did not provide a file download URL",
                })
                continue
            try:
                file_bytes, file_info = request_bytes(download_url, MAX_METADATA_BYTES)
                filename = str(item.get("key") or f"zenodo-metadata-{index}.csv")
                tables = parse_payload(file_bytes, filename)
                for table in tables:
                    table["source_url"] = download_url
                    table["table_name"] = table.get("table_name", filename)
                source["table_summaries"].extend(classify_table(table) for table in tables)
                source["metadata_downloads"].append({
                    **file_info,
                    "filename": filename,
                    "zenodo_checksum": item.get("checksum"),
                    "parsed_table_count": len(tables),
                })
            except Exception as exc:
                source["errors"].append({
                    "filename": item.get("key"),
                    "url": download_url,
                    "error": f"{type(exc).__name__}: {exc}",
                })
    except urllib.error.HTTPError as exc:
        source["access_status"] = f"http_error_{exc.code}"
        source["errors"].append({"url": ZENODO_API_URL, "error": f"HTTP {exc.code}: {exc.reason}"})
    except Exception as exc:
        source["access_status"] = "record_api_unavailable"
        source["errors"].append({"url": ZENODO_API_URL, "error": f"{type(exc).__name__}: {exc}"})
    range_target = next(
        (
            item for item in files
            if str(item.get("key", "")).lower() == "scvi_hub_adata.h5ad"
            and int(item.get("size", 0) or 0) > 0
        ),
        None,
    )
    if range_target is not None:
        try:
            from zenodo_h5ad_obs_reader import read_patient_obs_metadata
        except ModuleNotFoundError:
            from scripts.zenodo_h5ad_obs_reader import read_patient_obs_metadata
        range_result = read_patient_obs_metadata(range_target)
        patient_table = range_result.pop("table", None)
        source["patient_level_metadata_extraction"] = range_result
        if patient_table:
            patient_summary = classify_table(patient_table)
            patient_summary["table_kind"] = (
                "patient-level metadata aggregated from single-cell obs"
            )
            patient_summary["source_row_grain"] = (
                "single-cell obs rows grouped by patient"
            )
            source["table_summaries"].append(patient_summary)
    else:
        source["patient_level_metadata_extraction"] = {
            "status": "uncompressed_scvi_hub_h5ad_not_listed",
            "full_h5ad_downloaded": False,
        }

    source["patient_level_metadata_found"] = any(
        str(table.get("row_grain", "")).startswith("patient-level rows")
        for table in source["table_summaries"]
    )
    source["linked_workflow_schema"] = discover_zenodo_linked_workflow_schema(files)
    source["patient_level_metadata_documented_in_linked_workflow"] = bool(
        source["linked_workflow_schema"].get("patient_identifier_fields")
    )
    return source


def aggregate_tables(source: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        table for table in source.get("table_summaries", [])
        if isinstance(table, dict)
    ]


def source_v2_assessment(source: dict[str, Any]) -> dict[str, Any]:
    tables = aggregate_tables(source)
    patient_tables = [
        table for table in tables
        if str(table.get("row_grain", "")).startswith("patient-level rows")
    ]
    antigen_fields: dict[str, list[dict[str, Any]]] = {name: [] for name in V2_REQUIRED_ANTIGENS}
    hla_fields: list[str] = []
    product_fields: list[str] = []
    response_fields: list[str] = []
    patient_contract_tables = []
    for table in tables:
        local_antigens: dict[str, list[dict[str, Any]]] = {name: [] for name in V2_REQUIRED_ANTIGENS}
        for item in table.get("antigen_measurements", []):
            evidence = {
                "table": table["table_name"],
                "field": item["field"],
                "modality": item["modality_interpretation"],
                "method_fields": item["method_fields"],
                "unit_fields": item["unit_fields"],
                "unit_values": item.get("unit_values", {}),
                "value_examples": item["value_examples"],
            }
            antigen_fields.setdefault(item["antigen"], []).append(evidence)
            local_antigens.setdefault(item["antigen"], []).append(evidence)
        local_hla = table.get("hla", {})
        hla_fields.extend(local_hla.get("fields", []))
        local_product = table.get("car_product", {})
        product_fields.extend(local_product.get("fields", []))
        local_endpoints = table.get("endpoints", {})
        response_fields.extend(local_endpoints.get("response_fields", []))
        local_pre_treatment_fields = local_endpoints.get("pre_treatment_fields", [])
        local_response_time_fields = local_endpoints.get("response_assessment_time_fields", [])

        observed_surface = {
            antigen for antigen, items in local_antigens.items()
            if any("protein/surface" in item["modality"] for item in items)
        }
        surface_percent_complete = observed_surface == set(V2_REQUIRED_ANTIGENS) and all(
            any(
                (
                    bool(item["method_fields"])
                    and any(item.get("method_values", {}).values())
                    and (
                        any(
                            "%" in str(value)
                            or "percent" in str(value).lower()
                            or "percentage" in str(value).lower()
                            for value in item.get("unit_values", {}).values()
                        )
                        or any(
                            "percent" in field.lower() or "pct" in field.lower() or "%" in field
                            for field in item["unit_fields"] + [item["field"]]
                        )
                    )
                )
                for item in local_antigens[antigen]
            )
            for antigen in V2_REQUIRED_ANTIGENS
        )
        normalized_hla = " ".join(local_hla.get("fields", [])).lower()
        normalized_hla = re.sub(r"[^a-z0-9]", "", normalized_hla)
        hla_a = "hlaa0201" in normalized_hla
        hla_drb1 = "hladrb10101" in normalized_hla or "hladrb101" in normalized_hla
        hla_is_genotype = local_hla.get("interpretation", "").startswith("genotype/")
        local_product_fields = local_product.get("fields", [])
        local_endpoint_fields = local_endpoints.get("response_fields", [])
        if is_patient_level(table):
            sample_selection = table.get("patient_sample_selection", {})
            patient_contract_tables.append({
                "table": table["table_name"],
                "patient_level_records": True,
                "one_unique_sample_per_patient": bool(
                    sample_selection.get("all_retained_patients_have_exactly_one_sample", False)
                ),
                "prespecified_sample_selection_rule_documented": bool(
                    sample_selection.get("prespecified_sample_selection_rule_documented", False)
                ),
                "all_eight_direct_surface_antigens_with_percent_scale": surface_percent_complete,
                "HLA_A_02_01_and_HLA_DRB1_01_01_genotype_or_dosage": (
                    hla_a and hla_drb1 and hla_is_genotype
                ),
                "CAR_product_or_construct_field": bool(local_product_fields),
                "legacy_CARv1_v2_v3_mapping_evidenced": local_product.get(
                    "legacy_class_mapping_values_present", False
                ),
                "clinical_response_endpoint_field": bool(local_endpoint_fields),
                "pre_treatment_specimen_or_timepoint_field": bool(local_pre_treatment_fields),
                "response_endpoint_assessment_time_field": bool(local_response_time_fields),
            })

    def uniq(items: list[str]) -> list[str]:
        return list(dict.fromkeys(items))

    required = (
        "patient_level_records",
        "one_unique_sample_per_patient",
        "prespecified_sample_selection_rule_documented",
        "all_eight_direct_surface_antigens_with_percent_scale",
        "HLA_A_02_01_and_HLA_DRB1_01_01_genotype_or_dosage",
        "CAR_product_or_construct_field",
        "legacy_CARv1_v2_v3_mapping_evidenced",
        "clinical_response_endpoint_field",
        "pre_treatment_specimen_or_timepoint_field",
        "response_endpoint_assessment_time_field",
    )
    complete_table = next(
        (
            item for item in patient_contract_tables
            if all(item.get(key, False) for key in required)
        ),
        None,
    )
    aggregate_conditions = {
        key: any(item.get(key, False) for item in patient_contract_tables)
        for key in required
    }
    patient_level_product_fields = uniq([
        field
        for table in patient_tables
        for field in table.get("car_product", {}).get("fields", [])
    ])
    return {
        "patient_level_table_count": len(patient_tables),
        "all_table_count": len(tables),
        "observed_surface_antigen_fields": {
            name: antigen_fields.get(name, []) for name in V2_REQUIRED_ANTIGENS
        },
        "observed_protein_surface_antigens": [
            name for name, items in antigen_fields.items()
            if any("protein/surface" in item["modality"] for item in items)
        ],
        "observed_hla_fields": uniq(hla_fields),
        "car_product_fields": uniq(product_fields),
        "patient_level_car_product_fields": patient_level_product_fields,
        "response_endpoint_fields": uniq(response_fields),
        "timepoint_fields": list(dict.fromkeys(
            field for table in tables
            for field in table.get("endpoints", {}).get("timepoint_fields", [])
        )),
        "pre_treatment_fields": list(dict.fromkeys(
            field for table in tables
            for field in table.get("endpoints", {}).get("pre_treatment_fields", [])
        )),
        "response_assessment_time_fields": list(dict.fromkeys(
            field for table in tables
            for field in table.get("endpoints", {}).get("response_assessment_time_fields", [])
        )),
        "patient_table_contract_checks": patient_contract_tables,
        "v2_conditions": aggregate_conditions,
        "all_required_fields_observed_together_in_one_patient_table": complete_table,
        "v2_status": "COMPLETE_ON_METADATA_FIELDS" if complete_table else "INCOMPLETE_ON_AVAILABLE_METADATA",
        "v2_status_note": (
            "A complete result requires all fields on the same patient-level table. Field-name "
            "screening still does not verify non-missing values, assay validation, timepoint alignment, "
            "product mapping provenance, data rights, or independent clinical validity."
        ),
    }


def toxicity_assessment(source: dict[str, Any]) -> dict[str, Any]:
    tables = aggregate_tables(source)
    table_checks = []
    all_tox_fields: list[str] = []
    all_generic_toxicity_fields: list[str] = []
    all_generic_toxicity_values: dict[str, dict[str, list[str]]] = {}
    all_grade_fields: list[str] = []
    all_timing_fields: list[str] = []
    all_product_fields: list[str] = []
    for table in tables:
        endpoints = table.get("endpoints", {})
        tox_fields = endpoints.get("toxicity_fields", [])
        generic_toxicity_fields = endpoints.get("generic_unclassified_toxicity_fields", [])
        grade_fields = endpoints.get("grade_or_severity_fields", [])
        timing_fields = endpoints.get("timing_fields", [])
        product_fields = table.get("car_product", {}).get("fields", [])
        all_tox_fields.extend(tox_fields)
        all_generic_toxicity_fields.extend(generic_toxicity_fields)
        if generic_toxicity_fields:
            all_generic_toxicity_values[table["table_name"]] = endpoints.get(
                "generic_unclassified_toxicity_value_examples", {}
            )
        all_grade_fields.extend(grade_fields)
        all_timing_fields.extend(timing_fields)
        all_product_fields.extend(product_fields)
        has_crs = any("crs" in field.lower() or "cytokine" in field.lower() for field in tox_fields)
        has_icans = any("icans" in field.lower() or "neurotoxicity" in field.lower() for field in tox_fields)
        table_checks.append({
            "table": table["table_name"],
            "patient_level_records": is_patient_level(table),
            "CRS_endpoint_field": has_crs,
            "ICANS_endpoint_field": has_icans,
            "generic_unclassified_toxicity_fields": generic_toxicity_fields,
            "generic_toxicity_is_not_CRS_or_ICANS_evidence": bool(generic_toxicity_fields),
            "grade_or_severity_field": bool(grade_fields),
            "onset_or_followup_time_field": bool(timing_fields),
            "CAR_product_or_construct_field": bool(product_fields),
        })
    required = (
        "patient_level_records",
        "CRS_endpoint_field",
        "ICANS_endpoint_field",
        "grade_or_severity_field",
        "onset_or_followup_time_field",
        "CAR_product_or_construct_field",
    )
    patient_table_checks = [
        item for item in table_checks if item.get("patient_level_records", False)
    ]
    complete = any(
        all(item.get(key, False) for key in required)
        for item in patient_table_checks
    )
    conditions = {
        key: any(item.get(key, False) for item in patient_table_checks)
        for key in required
    }
    patient_product_fields = list(dict.fromkeys(
        field
        for item in patient_table_checks
        for field in (
            next(
                (
                    table.get("car_product", {}).get("fields", [])
                    for table in tables
                    if table.get("table_name") == item["table"]
                ),
                [],
            )
        )
    ))
    return {
        "observed_toxicity_fields": list(dict.fromkeys(all_tox_fields)),
        "observed_generic_unclassified_toxicity_fields": list(dict.fromkeys(all_generic_toxicity_fields)),
        "generic_unclassified_toxicity_value_examples": all_generic_toxicity_values,
        "observed_grade_fields": list(dict.fromkeys(all_grade_fields)),
        "observed_timing_fields": list(dict.fromkeys(all_timing_fields)),
        "observed_car_product_fields": list(dict.fromkeys(all_product_fields)),
        "patient_level_car_product_fields": patient_product_fields,
        "patient_table_contract_checks": table_checks,
        "conditions": conditions,
        "all_toxicity_fields_observed_together_in_one_patient_table": complete,
        "field_level_screening": "STRUCTURAL_FIELDS_PRESENT" if complete else "INSUFFICIENT_FIELDS_IN_SCREENED_METADATA",
        "clinical_validation_sufficiency": "NO — metadata screening alone cannot establish endpoint adjudication, grading standard/version, onset window, follow-up completeness, cohort independence, or validation performance.",
    }

def format_list(values: list[str]) -> str:
    return ", ".join(f"`{value}`" for value in values) if values else "Not observed in screened metadata"


def format_field_examples(values_by_field: dict[str, list[str]]) -> str:
    pieces = []
    for field, values in values_by_field.items():
        compact_values = [str(value).replace("|", "/") for value in values[:8]]
        pieces.append(f"{field}: {', '.join(compact_values) if compact_values else 'no non-missing values'}")
    return "; ".join(pieces) if pieces else "Not observed in screened metadata"


def render_source_section(source: dict[str, Any], assessment: dict[str, Any]) -> list[str]:
    lines = [
        f"### {source['name']}",
        "",
        f"- Landing page/API: {source['landing_url']}",
        f"- Access status: `{source.get('access_status')}`",
        f"- Parsed public HTML/API/download tables: {len(source.get('table_summaries', []))}",
        f"- Separately downloaded metadata files: {len(source.get('metadata_downloads', []))}",
        f"- Patient-level metadata found: `{source.get('patient_level_metadata_found', False)}`",
    ]
    range_result = source.get("patient_level_metadata_extraction", {})
    if range_result:
        lines.extend([
            f"- H5AD obs-only range extraction: `{range_result.get('status')}`",
            f"- Full H5AD downloaded: `{range_result.get('full_h5ad_downloaded', False)}`",
            f"- Expression matrix X read: `{range_result.get('expression_matrix_read', False)}`",
            f"- HTTP range bytes transferred: {range_result.get('range_bytes_transferred', 0)}",
            f"- Unique patients in selected obs metadata: {range_result.get('unique_patient_count', 'not available')}",
            f"- Patient-field conflicts across cells: {range_result.get('patient_field_conflict_total', 'not available')}",
        ])
        if range_result.get("error"):
            lines.append(f"- Range extraction note: {range_result['error']}")
    meta = source.get("record_metadata", {})
    if meta:
        lines.extend([
            f"- Title: {meta.get('title') or 'not exposed by API'}",
            f"- DOI: {meta.get('doi') or 'not exposed by API'}",
            f"- Access right: {meta.get('access_right') or 'not exposed by API'}",
            f"- License: {meta.get('license_id') or meta.get('license_title') or 'not exposed by API'}",
        ])
    if source.get("file_inventory"):
        lines.extend([
            "",
            "**Zenodo record file inventory (inventory only; no large H5AD payload download)**",
            "",
            "| File | Size (bytes) | Checksum | Eligible small metadata file |",
            "|---|---:|---|---|",
        ])
        for item in source["file_inventory"]:
            lines.append(
                f"| {item.get('key')} | {item.get('size_bytes')} | "
                f"{item.get('checksum')} | {'Yes' if item.get('metadata_candidate') else 'No'} |"
            )
    if source.get("metadata_downloads"):
        lines.extend(["", "| Metadata file | Size (bytes) | SHA-256 | Tables parsed |", "|---|---:|---|---:|"])
        for item in source["metadata_downloads"]:
            lines.append(
                f"| {item.get('filename', 'page')} | {item.get('downloaded_bytes')} | "
                f"`{item.get('sha256')}` | {item.get('parsed_table_count', 0)} |"
            )
    else:
        lines.append("- No downloadable patient/clinical metadata table was identified and parsed.")
    if source.get("table_summaries"):
        lines.extend([
            "",
            "| Table | Rows | Patient field | Unique patients | Row grain |",
            "|---|---:|---|---:|---|",
        ])
        for table in source["table_summaries"]:
            lines.append(
                f"| {table['table_name']} | {table['row_count']} | "
                f"{table.get('patient_identifier_field') or 'none'} | "
                f"{table.get('unique_patient_count') if table.get('unique_patient_count') is not None else 'not available'} | "
                f"{table['row_grain']} |"
            )
        patient_aggregates = [
            table for table in source["table_summaries"]
            if isinstance(table.get("patient_level_field_coverage"), dict)
        ]
        if patient_aggregates:
            lines.extend([
                "",
                "**Patient-level fields after within-patient aggregation**",
                "",
                "Identifiers are replaced with synthetic screen keys. A field is called patient-stable only "
                "when one non-missing value remains across that patient's sample rows; varying fields are "
                "left blank in the aggregate and reported separately.",
                "",
                "| Study export | Unique patients | Source sample rows | Fields with a consistent patient value (patients with value / total) | Fields varying within at least one patient |",
                "|---|---:|---:|---|---|",
            ])
            for table in patient_aggregates:
                coverage = table["patient_level_field_coverage"]
                patient_total = table.get("unique_patient_count") or next(
                    (item.get("patient_count") for item in coverage.values()), 0
                )
                stable = [
                    f"{field} ({item.get('patients_with_one_consistent_value', 0)}/{patient_total})"
                    for field, item in coverage.items()
                    if item.get("patients_with_one_consistent_value", 0) > 0
                ]
                varying = [
                    f"{field} ({item.get('patients_with_conflicting_values', 0)})"
                    for field, item in coverage.items()
                    if item.get("patients_with_conflicting_values", 0) > 0
                ]
                lines.append(
                    f"| {table['table_name']} | {patient_total} | "
                    f"{table.get('patient_aggregation_source_row_count', 'not available')} | "
                    f"{'; '.join(stable) or 'none'} | {', '.join(varying) or 'none'} |"
                )
        download_rows = [
            (table["table_name"], row)
            for table in source["table_summaries"]
            for row in table.get("catalogue_row_examples", [])
        ]
        if download_rows:
            lines.extend([
                "",
                "**Public download-catalogue entries (catalogue metadata only)**",
                "",
                "| Catalogue table | Dataset / integration | Approx. size | MD5 / checksum ID |",
                "|---|---|---:|---|",
            ])
            for table_name, row in download_rows[:24]:
                dataset_name = next((value for key, value in row.items() if "dataset" in normalize_name(key) or "integration" in normalize_name(key)), "")
                size = next((value for key, value in row.items() if "size" in normalize_name(key)), "")
                checksum = next((value for key, value in row.items() if "md5" in normalize_name(key) or "checksum" in normalize_name(key)), "")
                lines.append(f"| {table_name} | {dataset_name} | {size} | {checksum} |")

        lines.extend([
            "",
            "**Observed fields**",
            "",
            "- Antigen fields: " + format_list(sorted({
                item["field"] for table in source["table_summaries"]
                for item in table.get("antigen_measurements", [])
            })),
            "- HLA fields: " + format_list(sorted({
                field for table in source["table_summaries"]
                for field in table.get("hla", {}).get("fields", [])
            })),
            "- HLA interpretation: " + format_list(sorted({
                table.get("hla", {}).get("interpretation", "")
                for table in source["table_summaries"]
                if table.get("hla", {}).get("interpretation")
            })),
            "- CAR/product/therapy fields in screened tables (not necessarily patient-level): " + format_list(assessment["car_product_fields"]),
            "- CAR product/construct fields on patient-level tables: " + format_list(assessment.get("patient_level_car_product_fields", [])),
            "- CAR catalogue target fields: " + format_list(sorted({
                field for table in source["table_summaries"]
                for field in table.get("car_product", {}).get("catalogue_target_fields", [])
            })),
            "- CAR catalogue target labels (not measured patient antigen levels): " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("car_product", {}).get("catalogue_target_value_examples", {}).values()
                for value in field_values
            })),
            "- CAR product value examples: " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("car_product", {}).get("value_examples", {}).values()
                for value in field_values
            })),
            "- Response endpoint fields: " + format_list(assessment["response_endpoint_fields"]),
            "- Response endpoint values: " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("endpoints", {}).get("response_value_examples", {}).values()
                for value in field_values
            })),
            "- CRS/ICANS-specific fields: " + format_list(assessment["observed_toxicity_fields"]),
            "- Generic, unclassified toxicity fields (not proof of CRS/ICANS or a grade): " + format_list(sorted({
                field for table in source["table_summaries"]
                for field in table.get("endpoints", {}).get("generic_unclassified_toxicity_fields", [])
            })),
            "- Generic toxicity value examples: " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("endpoints", {}).get("generic_unclassified_toxicity_value_examples", {}).values()
                for value in field_values
            })),
            "- CRS/ICANS-specific values: " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("endpoints", {}).get("toxicity_value_examples", {}).values()
                for value in field_values
            })),
            "- Grade/severity fields: " + format_list(assessment.get("grade_or_severity_fields", assessment.get("observed_grade_fields", []))),
            "- Grade/severity values: " + format_list(sorted({
                str(value)
                for table in source["table_summaries"]
                for field_values in table.get("endpoints", {}).get("grade_value_examples", {}).values()
                for value in field_values
            })),
            "- Timing/follow-up fields: " + format_list(assessment.get("timing_fields", assessment.get("observed_timing_fields", []))),
            "",
            "**Antigen measurement method and units**",
            "",
        ])
        qualitative_tables = [
            table for table in source["table_summaries"]
            if table.get("qualitative_tumor_antigen_assessment", {}).get("fields")
        ]
        if qualitative_tables:
            lines.extend([
                "",
                "**Qualitative tumor-antigen / relapse-phenotype annotations (not quantitative antigen assays)**",
                "",
                "| Study table | Qualitative fields | Antigen labels in field values | Observed value categories | Assessment/context fields and values |",
                "|---|---|---|---|---|",
            ])
            for table in qualitative_tables:
                qualitative = table["qualitative_tumor_antigen_assessment"]
                labels = list(dict.fromkeys(
                    item["antigen"]
                    for item in qualitative.get("antigen_labels_observed_in_qualitative_fields", [])
                ))
                lines.append(
                    f"| {table['table_name']} | {format_list(qualitative.get('fields', []))} | "
                    f"{format_list(labels)} | "
                    f"{format_field_examples(qualitative.get('value_examples', {}))} | "
                    f"{format_list(qualitative.get('assessment_method_or_context_fields', []))} |"
                )
            lines.extend([
                "",
                "These fields are kept separate from direct antigen measurement. For example, an "
                "IHC-tagged relapse phenotype or a CD19-positive/weak phenotype does not provide "
                "an eight-antigen flow-cytometry percentage-positive panel, calibrated density, "
                "or a complete assay/unit contract.",
            ])
        antigen_items = [
            (table["table_name"], item)
            for table in source["table_summaries"]
            for item in table.get("antigen_measurements", [])
        ]
        if antigen_items:
            lines.extend([
                "| Antigen | Field | Modality evidence | Method fields and values | Unit fields and values |",
                "|---|---|---|---|---|",
            ])
            for table_name, item in antigen_items:
                lines.append(
                    f"| {item['antigen']} | {item['field']} | {item['modality_interpretation']} | "
                    f"{', '.join(item['method_fields']) or 'not explicit'}; "
                    f"{str(item.get('method_values', {}))[:180]} | "
                    f"{', '.join(item['unit_fields']) or 'not explicit'}; "
                    f"{str(item.get('unit_values', {}))[:180]} |"
                )
        else:
            lines.append("No canonical v2 antigen-named measurement columns were observed.")
    range_result = source.get("patient_level_metadata_extraction", {})
    cell_categories = range_result.get("cell_level_category_counts", {})
    if cell_categories:
        lines.extend([
            "",
            "**Directly range-read cell-level categories from uncompressed scVI-Hub H5AD obs (not patient-level)**",
            "",
            f"- Cell metadata rows represented: {range_result.get('cell_metadata_row_count', 'not available')}",
            "- Product annotation values (cell-level): " + format_list([
                f"{item['value']} (n={item['count']})"
                for item in cell_categories.get("Product", [])
            ]),
            "- Product_norm annotation values (cell-level): " + format_list([
                f"{item['value']} (n={item['count']})"
                for item in cell_categories.get("Product_norm", [])
            ]),
            "- Timepoint values: " + format_list([
                f"{item['value']} (n={item['count']})"
                for item in cell_categories.get("timepoint", [])
            ]),
            "- Study/origin values: " + format_list([
                f"{item['value']} (n={item['count']})"
                for item in cell_categories.get("orig_ident", [])
            ]),
            "- These are cell-level sample/product/study annotations; they are not patient identifiers or standardized CAR medicinal-product names.",
            "- The Infusion timepoint label is not a CRS/ICANS onset or follow-up clock.",
        ])
    if source.get("documented_api_endpoints"):
        lines.extend([
            "",
            "**API endpoints explicitly documented by the Atlas**",
            "",
            "| Method | Endpoint | Attempted | HTTP status |",
            "|---|---|---|---|",
        ])
        for endpoint in source["documented_api_endpoints"]:
            lines.append(
                f"| {endpoint.get('method')} | {endpoint.get('url')} | "
                f"{endpoint.get('attempted')} | {endpoint.get('http_status', 'not called')} |"
            )
    else:
        lines.extend([
            "",
            "- Explicit HTTP method/path endpoint pairs were not extractable from the accessible API documentation page.",
        ])
    if source.get("errors"):
        lines.extend(["", "**Retrieval/parsing notes**", ""])
        for error in source["errors"][:12]:
            lines.append(f"- {error.get('url') or error.get('filename')}: {error.get('error')}")
    lines.append("")
    return lines


def render_zenodo_workflow_schema(schema: dict[str, Any]) -> list[str]:
    if not schema:
        return []
    lines = [
        "",
        "## 3. Zenodo-linked analysis workflow: documented schema, not direct payload extraction",
        "",
        f"- Linked repository: {schema.get('repository')}",
        f"- Schema inspection status: `{schema.get('status')}`",
        f"- Matching Zenodo file: `{schema.get('matched_zenodo_payload_file') or 'not found in record inventory'}`",
        f"- Matched file gzip-compressed: `{schema.get('matched_payload_is_gzip_compressed', False)}`",
        f"- Direct patient rows read from that compressed file: `{schema.get('direct_patient_rows_read_from_matched_gzip_payload', False)}`",
        f"- Patient identifier field(s) in linked workflow: {format_list(schema.get('patient_identifier_fields', []))}",
        f"- Patient metadata fields documented in linked workflow: {format_list(schema.get('patient_metadata_fields', []))}",
        f"- Product/construct fields documented: {format_list(schema.get('car_product_fields', []))}",
        f"- Toxicity fields documented: {format_list(schema.get('toxicity_endpoint_fields', []))}",
        f"- Response fields documented: {format_list(schema.get('response_endpoint_fields', []))}",
        f"- ICANS grade categories used in linked code: {format_list(schema.get('icans_grade_categories', []))}",
        f"- Response-analysis categories used in linked code: {format_list(schema.get('response_analysis_categories', []))}",
        f"- Costimulation domains recognized in linked code: {format_list(schema.get('costimulation_domains_in_source_logic', []))}",
        f"- Patient-level grouping logic present: `{schema.get('source_workflow_documents_patient_level_grouping', False)}`",
        f"- Within-patient metadata consistency checks present: `{schema.get('source_workflow_documents_patient_metadata_consistency_checks', False)}`",
        f"- CRS missingness handling explicitly noted: `{schema.get('source_workflow_documents_CRS_missingness_handling', False)}`",
        f"- Explicit v2 HLA-genotype fields in linked patient contract: `{schema.get('explicit_HLA_genotype_fields_in_linked_patient_contract', False)}`",
        f"- Explicit eight-antigen surface panel fields in linked patient contract: `{schema.get('explicit_eight_antigen_surface_panel_fields_in_linked_patient_contract', False)}`",
        "",
        "**Field provenance by linked script**",
        "",
        "| Source script | Patient ID | Metadata fields | Response alias | Filter |",
        "|---|---|---|---|---|",
    ]
    for item in schema.get("source_scripts", []):
        parsed = item.get("schema", {})
        lines.append(
            f"| `{item.get('path')}` | {parsed.get('patient_identifier_field') or '—'} | "
            f"{', '.join(parsed.get('patient_metadata_fields', [])) or '—'} | "
            f"{parsed.get('response_field') or '—'} | "
            f"{str(parsed.get('filters', {}))[:180]} |"
        )
    lines.extend([
        "",
        "The linked workflow's Antigen field is used with the filter value Blood; this is sample/source metadata, not evidence of a measured tumor-antigen panel. Its Time_Point_Ranges filter selects Infusion_Product; this is an infusion-product sample category, not proof of a pretreatment tumor specimen or a CRS/ICANS onset/follow-up timestamp.",
        "",
        "The linked analysis uses Max_Response and a response analysis subset with CR and NR categories; the source code does not document a response assessment day/date. It defines ICANS_Grade_Range categories as 0, 1-2, and 3-4, but the retrieved scripts do not establish an ASTCT grading standard/version or a time-to-toxicity field. The CRS_Grade_Range field is referenced, while the code explicitly notes CRS missingness overlaps with ICANS missingness and excludes CRS from imputation.",
        "",
        "The Zenodo record contains the compressed file matching the patient-level workflow's expected "
        "uncompressed basename. The linked scripts document the fields they select and aggregate, "
        "including patient identifier, CAR construct/ScFv, CRS/ICANS grades and response. This is "
        "schema evidence from the linked analysis code; the compressed H5AD rows were not downloaded "
        "or directly parsed, so value completeness, missingness and patient-level row counts remain "
        "unverified against that specific Zenodo payload.",
        "",
        "The separately range-inspected uncompressed `scVI_hub_adata.h5ad` is a different file in the "
        "same Zenodo record. Its `obs` group exposes cell-level product/timepoint/study/barcode "
        "annotations but no patient identifier or CRS/ICANS endpoint columns. It must not be used as "
        "a substitute for the patient-level V4 file.",
        "",
    ])
    return lines


def render_report(result: dict[str, Any]) -> str:
    immunocar = result["sources"]["immunocar"]
    zenodo = result["sources"]["zenodo"]
    assessments = result["assessments"]
    sources = []
    for key in ("immunocar", "zenodo"):
        source = result["sources"][key]
        assessment = assessments[key]["v2"]
        toxicity = assessments[key]["toxicity"]
        combined = {
            **assessment,
            "observed_toxicity_fields": toxicity["observed_toxicity_fields"],
            "observed_grade_fields": toxicity["observed_grade_fields"],
            "observed_timing_fields": toxicity["observed_timing_fields"],
        }
        sources.extend(render_source_section(source, combined))
    sources.extend(
        render_zenodo_workflow_schema(
            result["sources"]["zenodo"].get("linked_workflow_schema", {})
        )
    )

    lines = [
        f"# {REPORT_TITLE}",
        "",
        f"**Assessment date:** {result['assessment_date_utc']}",
        "**Branch:** `security/stage-9-hardening`",
        "**Scope:** Public catalogues, small metadata endpoints, linked source-code schema, and bounded HTTP Range inspection of selected H5AD obs metadata only; no full H5AD or expression matrix retrieval.",
        "",
        "## Decision",
        "",
        f"- ImmunoCAR Atlas v2 metadata result: **{assessments['immunocar']['v2']['v2_status']}**.",
        f"- Open CAR-T single-cell atlas v2 metadata result: **{assessments['zenodo']['v2']['v2_status']}**.",
        f"- CRS/ICANS field-level screening: ImmunoCAR **{assessments['immunocar']['toxicity']['field_level_screening']}**; Zenodo **{assessments['zenodo']['toxicity']['field_level_screening']}**.",
        "- Standalone CRS/ICANS toxicity-pathway sufficiency: **NO**; generic Toxicity/Adverse Event fields are not reclassified as CRS or ICANS, the linked field schema is not direct patient-row evidence, and onset/follow-up timing and grading-standard details are not established.",
        "- Clinical or biological validity is not inferred from the presence of metadata field names.",
        "",
        "The decision above is calculated from tables actually retrieved during this screening run. "
        "A missing field means it was not present in the metadata tables screened; it does not prove "
        "that the underlying study never collected that variable.",
        "",
        "## 1. Exact legacy-v2 inputs used as the comparison contract",
        "",
        "| Input group | Required data | Screening rule |",
        "|---|---|---|",
        "| Tumor surface antigen | HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1, CEA | Direct protein/surface measurement, documented method and percentage-positive scale; transcript counts are not treated as surface protein. |",
        "| HLA genotype | HLA-A*02:01, HLA-DRB1*01:01 | Allele/genotype or sequence-based dosage fields; HLA expression alone is not genotype. |",
        "| CAR product | Product/construct, target(s), actual treatment | Product-level fields must be observed; legacy CARv1/v2/v3 mapping is separately checked. |",
        "| Patient/timepoint | Patient-level identifier and explicit pretreatment/baseline specimen or visit | Generic timepoint labels (e.g. infusion-product or post-infusion) do not by themselves establish a pretreatment tumor specimen. |",
        "| Response endpoint | Clinical response field/definition and assessment day/date | A response-category field without an assessment day/date does not satisfy the full legacy-v2 endpoint contract. |",
        "",
        "## 2. Source-by-source observed metadata",
        "",
    ] + sources + [
        "## 4. Exact v2 compatibility determination",
        "",
        "| v2 criterion | ImmunoCAR Atlas | Open CAR-T single-cell atlas |",
        "|---|---|---|",
    ]
    condition_names = [
        ("patient_level_records", "Patient-level records"),
        ("one_unique_sample_per_patient", "One unique sample ID per retained patient"),
        ("prespecified_sample_selection_rule_documented", "Protocol-level prespecified sample selection"),
        ("all_eight_direct_surface_antigens_with_percent_scale", "All eight direct surface antigens on percentage scale"),
        ("HLA_A_02_01_and_HLA_DRB1_01_01_genotype_or_dosage", "Both required HLA genotype/dosage fields"),
        ("CAR_product_or_construct_field", "CAR product/construct field"),
        ("legacy_CARv1_v2_v3_mapping_evidenced", "Evidence mapping product to legacy CARv1/v2/v3"),
        ("clinical_response_endpoint_field", "Clinical response endpoint field"),
        ("pre_treatment_specimen_or_timepoint_field", "Explicit pretreatment/baseline specimen or visit field"),
        ("response_endpoint_assessment_time_field", "Response endpoint assessment day/date field"),
    ]
    for key, label in condition_names:
        values = []
        for source_key in ("immunocar", "zenodo"):
            check = assessments[source_key]["v2"]["v2_conditions"][key]
            values.append("Observed" if check else "Not observed / not established")
        lines.append(f"| {label} | {values[0]} | {values[1]} |")
    lines.extend([
        "",
        "A cohort is not declared v2-compatible merely because it contains CAR-T patients, "
        "single-cell measurements, or clinical annotations. The same patient-level table must "
        "contain the required feature, product, timing, and endpoint fields together; observations "
        "spread across separate tables do not count as a complete contract. This screening does "
        "not convert RNA expression into antigen percentage-positive or HLA genotype.",
        "",
        "## 5. CRS/ICANS toxicity-pathway assessment",
        "",
        "| Toxicity criterion | ImmunoCAR Atlas | Open CAR-T single-cell atlas |",
        "|---|---|---|",
    ])
    tox_names = [
        ("patient_level_records", "Patient-level records"),
        ("CRS_endpoint_field", "CRS endpoint"),
        ("ICANS_endpoint_field", "ICANS endpoint"),
        ("grade_or_severity_field", "Grade/severity field"),
        ("onset_or_followup_time_field", "Onset/follow-up timing"),
        ("CAR_product_or_construct_field", "CAR product/construct"),
    ]
    for key, label in tox_names:
        values = []
        for source_key in ("immunocar", "zenodo"):
            check = assessments[source_key]["toxicity"]["conditions"][key]
            values.append("Observed" if check else "Not observed / not established")
        lines.append(f"| {label} | {values[0]} | {values[1]} |")
    lines.extend([
        "",
        f"- ImmunoCAR Atlas: **{assessments['immunocar']['toxicity']['field_level_screening']}**.",
        f"- Open CAR-T single-cell atlas: **{assessments['zenodo']['toxicity']['field_level_screening']}**.",
        "",
        "Even when all field-level toxicity columns are present, this screening alone is not sufficient "
        "for clinical validation. Endpoint grading standard (for example ASTCT), onset window, "
        "follow-up completeness, competing events, product/construct details, cohort independence, "
        "access authorization, and independent validation performance must be verified.",
        "",
        "## 6. Data access, license and download boundary",
        "",
        (
            f"- ImmunoCAR per-study Clinical Features HTML pages downloaded and screened: "
            f"{sum(1 for item in immunocar.get('metadata_downloads', []) if item.get('download_type') == 'per-study clinical-features HTML')}; "
            f"total transfer {immunocar.get('immunocar_clinical_metadata_download_bytes', 0)} bytes. "
            "The server-rendered #clinical-table rows are sample-level and Patient-ID-linked. The CSV button is a "
            "client-side DataTables export; this screener parses the source HTML table directly. "
            "A separate de-identified patient summary retains only rows with one distinct sample ID and stable fields."
        ),
        (
            f"- Zenodo small standalone metadata files downloaded and parsed: "
            f"{len(zenodo.get('metadata_downloads', []))}. "
            "H5AD expression matrices were not downloaded; the uncompressed H5AD metadata path, when available, "
            "uses bounded HTTP Range reads of selected /obs columns only."
        ),
        "- Large expression matrices and sequencing/raw-data formats were excluded by filename, format, and byte-budget rules.",
        "- Zenodo access right and license are reported only when returned by the record API.",
        "- A publicly reachable page or file is not by itself a redistribution license or permission for PHI processing.",
        "- The screening stores file sizes and SHA-256 fingerprints, not patient-level row values or raw clinical files in the report.",
        "",
        "## 7. Gate status",
        "",
        "| Gate | Result from this screen |",
        "|---|---|",
        f"| ImmunoCAR Atlas patient-level metadata | {'Found' if immunocar.get('patient_level_metadata_found') else 'Not established'} |",
        f"| Zenodo atlas patient-level metadata | {'Found' if zenodo.get('patient_level_metadata_found') else 'Not established'} |",
        f"| ImmunoCAR Atlas complete legacy-v2 metadata contract | {assessments['immunocar']['v2']['v2_status']} |",
        f"| Zenodo atlas complete legacy-v2 metadata contract | {assessments['zenodo']['v2']['v2_status']} |",
        f"| ImmunoCAR Atlas CRS/ICANS field-level structure | {assessments['immunocar']['toxicity']['field_level_screening']} |",
        f"| Zenodo atlas CRS/ICANS field-level structure | {assessments['zenodo']['toxicity']['field_level_screening']} |",
        "| Clinical validation or treatment-decision use | Not established by metadata screening |",
        "",
        "## 8. Reproducibility",
        "",
        f"- Screening script version: `{result['script_version']}`.",
        f"- ImmunoCAR landing-page SHA-256: `{result['sources']['immunocar'].get('page_evidence', [{}])[0].get('sha256', 'not available')}`.",
        f"- Zenodo API response SHA-256: `{result['sources']['zenodo'].get('record_response', {}).get('sha256', 'not available')}`.",
        "- Full machine-readable table/field inventory: `immunocar_atlas_screening.json` in the workflow artifact.",
        "",
    ])
    return "\n".join(lines)


def run_screening() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cellforge-atlas-screen-") as temp_dir:
        scratch = Path(temp_dir)
        immunocar = discover_immunocar_resources()
        zenodo = discover_zenodo_resources()
        # Downloaded metadata exists only in temporary storage; summaries and checksums remain.
        _ = scratch
    sources = {"immunocar": immunocar, "zenodo": zenodo}
    assessments = {}
    for key, source in sources.items():
        assessments[key] = {
            "v2": source_v2_assessment(source),
            "toxicity": toxicity_assessment(source),
        }
    return {
        "schema_version": 1,
        "script_version": "1.3.1",
        "assessment_date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sources": sources,
        "assessments": assessments,
        "download_policy": {
            "metadata_only": True,
            "maximum_page_bytes": MAX_PAGE_BYTES,
            "maximum_metadata_file_bytes": MAX_METADATA_BYTES,
            "large_expression_and_raw_files_excluded": True,
            "raw_patient_rows_written_to_report": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("atlas-screening-evidence"))
    parser.add_argument(
        "--report-path",
        type=Path,
        default=Path("docs/P0_02_IMMUNOCAR_ATLAS_SCREENING.md"),
    )
    args = parser.parse_args()
    result = run_screening()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "immunocar_atlas_screening.json"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = render_report(result)
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(report, encoding="utf-8")
    print(json.dumps({
        "report_path": str(args.report_path),
        "json_path": str(json_path),
        "immunocar_access_status": result["sources"]["immunocar"].get("access_status"),
        "zenodo_access_status": result["sources"]["zenodo"].get("access_status"),
        "immunocar_tables": len(result["sources"]["immunocar"].get("table_summaries", [])),
        "zenodo_tables": len(result["sources"]["zenodo"].get("table_summaries", [])),
        "immunocar_v2_status": result["assessments"]["immunocar"]["v2"]["v2_status"],
        "zenodo_v2_status": result["assessments"]["zenodo"]["v2"]["v2_status"],
        "immunocar_toxicity_status": result["assessments"]["immunocar"]["toxicity"]["field_level_screening"],
        "zenodo_toxicity_status": result["assessments"]["zenodo"]["toxicity"]["field_level_screening"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ImmunoCAR Atlas screening failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
