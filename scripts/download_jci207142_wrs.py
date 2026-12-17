#!/usr/bin/env python3
"""Download and curate the JCI207142 supporting values workbook with pinned provenance."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from defusedxml import ElementTree as ET

SOURCE_URL = "https://dm5migu4zj3pb.cloudfront.net/manuscripts/207000/207142/JCI207142.sdval.xlsx"
ARTICLE_URL = "https://www.jci.org/articles/view/207142"
SUPPLEMENT_URL = "https://www.jci.org/articles/view/207142/sd/3"
SOURCE_SHA256 = "e4e3890fd885dce8f1a5480018f13027b6844f3605ee735a45966f1a01e5cd58"
SOURCE_BYTES = 1_194_594
HOST = "dm5migu4zj3pb.cloudfront.net"
NS = {"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main","r":"http://schemas.openxmlformats.org/officeDocument/2006/relationships","p":"http://schemas.openxmlformats.org/package/2006/relationships"}

class AllowlistedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or parsed.hostname != HOST:
            raise urllib.error.HTTPError(newurl, code, "Redirect host is not allowlisted", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)



def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def col_number(ref: str) -> int:
    match = re.match(r"[A-Z]+", ref)
    if not match:
        raise ValueError(f"Invalid XLSX cell reference: {ref}")
    value = 0
    for char in match.group(0):
        value = value * 26 + ord(char) - 64
    return value


def parse_xlsx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("XLSX ZIP integrity check failed")
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {r.attrib["Id"]: r.attrib["Target"] for r in rels.findall("p:Relationship", NS)}
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in item.findall(".//m:t", NS)) for item in root.findall("m:si", NS)]
        result = {}
        for sheet in workbook.findall("m:sheets/m:sheet", NS):
            target = targets[sheet.attrib[f"{{{NS['r']}}}id"]].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            root = ET.fromstring(archive.read(target))
            cells = {}
            for cell in root.findall(".//m:sheetData/m:row/m:c", NS):
                ref = cell.attrib["r"]
                row_match = re.search(r"\d+$", ref)
                if not row_match:
                    raise ValueError(f"Invalid XLSX row reference: {ref}")
                row, col = int(row_match.group()), col_number(ref)
                kind = cell.attrib.get("t")
                if kind == "inlineStr":
                    value = "".join(t.text or "" for t in cell.findall(".//m:t", NS))
                else:
                    node = cell.find("m:v", NS)
                    value = None if node is None else node.text
                    if kind == "s" and value is not None:
                        value = shared[int(value)]
                    elif value is not None:
                        try:
                            number = float(value)
                            value = int(number) if number.is_integer() else number
                        except ValueError:
                            pass
                cells[(row, col)] = value
            result[sheet.attrib["name"]] = cells
        return result


def column_values(cells: dict, col: int, first: int, count: int, label: str) -> list[float]:
    output = []
    for row in range(first, first + count):
        raw = cells.get((row, col))
        if raw is None or isinstance(raw, bool):
            raise ValueError(f"Missing {label} at source row {row}")
        number = float(raw)
        if not math.isfinite(number):
            raise ValueError(f"Non-finite {label} at source row {row}")
        output.append(number)
    return output


def validate_records(rows: list[dict]) -> None:
    if len(rows) != 41:
        raise ValueError(f"Expected 41 source records, got {len(rows)}")
    keys = [r["cellforge_row_key"] for r in rows]
    if len(set(keys)) != 41:
        raise ValueError("Duplicate technical row keys")
    for row in rows:
        if row["crs_grade_source"] not in range(5) or row["icans_grade_source"] not in range(5):
            raise ValueError("CRS/ICANS source grade outside 0..4")
        if row["clinical_use"] != "false":
            raise ValueError("Source observations must remain research-only")


def extract(path: Path) -> tuple[list[dict], dict]:
    sheets = parse_xlsx(path)
    required = {"Figure 1H","Figure 1K","Figure 2B","Figure 3A","Figure 3C"}
    if required - set(sheets):
        raise ValueError(f"Missing source worksheets: {sorted(required - set(sheets))}")
    expected = {
        "Figure 1H": (3, ["Pre-infusion","Post-infusion"]),
        "Figure 1K": (2, ["WRS level","CRS grade"]),
        "Figure 2B": (2, ["WRS level","ICANS grade"]),
        "Figure 3A": (3, ["pre-infusion","post-infusion"]),
        "Figure 3C": (2, ["WRS level","IL-6 level"]),
    }
    for name,(row,wanted) in expected.items():
        got = [str(sheets[name].get((row,c),"")).strip() for c in (1,2)]
        if got != wanted:
            raise ValueError(f"Header mismatch in {name}: {got}")
    h,k,b,a,c = (sheets[n] for n in ("Figure 1H","Figure 1K","Figure 2B","Figure 3A","Figure 3C"))
    pre_wrs,post_wrs = column_values(h,1,4,41,"pre WRS"),column_values(h,2,4,41,"post WRS")
    crs_wrs,crs_raw = column_values(k,1,3,41,"CRS WRS"),column_values(k,2,3,41,"CRS grade")
    icans_wrs,icans_raw = column_values(b,1,3,41,"ICANS WRS"),column_values(b,2,3,41,"ICANS grade")
    pre_il6,post_il6 = column_values(a,1,4,41,"pre IL-6"),column_values(a,2,4,41,"post IL-6")
    wrs_il6,il6_corr = column_values(c,1,3,41,"WRS/IL-6 WRS"),column_values(c,2,3,41,"WRS/IL-6 IL-6")
    def aligned(x,y,label):
        if any(not math.isclose(a,b,rel_tol=0,abs_tol=1e-10) for a,b in zip(x,y)):
            raise ValueError(f"Source row alignment failed: {label}")
    aligned(post_wrs,crs_wrs,"post WRS vs CRS panel")
    aligned(post_wrs,icans_wrs,"post WRS vs ICANS panel")
    aligned(post_wrs,wrs_il6,"post WRS vs WRS/IL-6 panel")
    aligned(post_il6,il6_corr,"post IL-6 vs WRS/IL-6 panel")
    if any(v != int(v) or int(v) not in range(5) for v in crs_raw+icans_raw):
        raise ValueError("CRS/ICANS source grades must be integer values 0..4")
    rows = [{
        "study_id":"JCI207142","dataset_id":"JCI207142-WRS","source_record_index":i+1,
        "cellforge_row_key":f"JCI207142-ROW-{i+1:03d}",
        "plasma_wrs_pre_infusion":pre_wrs[i],"plasma_wrs_post_infusion":post_wrs[i],
        "crs_grade_source":int(crs_raw[i]),"icans_grade_source":int(icans_raw[i]),
        "plasma_il6_pre_infusion":pre_il6[i],"plasma_il6_post_infusion":post_il6[i],
        "clinical_use":"false",
    } for i in range(41)]
    validate_records(rows)
    def stats(items):
        return {"min":min(items),"median":statistics.median(items),"max":max(items)}
    report = {
        "schema_version":1,"study_id":"JCI207142","dataset_id":"JCI207142-WRS",
        "status":"PASS","scope":"41 anonymous ordered patient-level supporting values",
        "clinical_use":False,"record_count":41,
        "unit_status":"not explicitly stated in workbook cells; values preserved without unit conversion",
        "source_row_keys_are_publisher_patient_ids":False,
        "row_alignment_checks":{
            "wrs_post_matches_crs_panel":True,"wrs_post_matches_icans_panel":True,
            "wrs_post_matches_wrs_il6_panel":True,"il6_post_matches_wrs_il6_panel":True,
            "unique_publisher_patient_ids_available":False,
        },
        "grade_counts":{
            "crs":{str(k):v for k,v in sorted(Counter(int(x) for x in crs_raw).items())},
            "icans":{str(k):v for k,v in sorted(Counter(int(x) for x in icans_raw).items())},
        },
        "descriptive_values_as_reported":{
            "plasma_wrs_pre_infusion":stats(pre_wrs),"plasma_wrs_post_infusion":stats(post_wrs),
            "plasma_il6_pre_infusion":stats(pre_il6),"plasma_il6_post_infusion":stats(post_il6),
        },
        "limitations":[
            "No publisher-issued patient ID or row-level identity crosswalk is supplied.",
            "CellForge row keys are internal row-order keys only; they are not patient identifiers.",
            "Center, indication, CAR target/product, demographics and collection day are not present at row level.",
            "This is a post-infusion biomarker cohort, not a pretreatment response cohort.",
            "HLA and tumor-antigen expression are not measured in these extracted tables.",
            "Units are not explicit in the numerical workbook tabs; no unit conversion is performed.",
        ],
    }
    return rows,report


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",default="data/real/JCI207142_WRS")
    args=parser.parse_args()
    output=Path(args.output_dir)
    output.mkdir(parents=True,exist_ok=True)
    source=output/"JCI207142.sdval.xlsx"
    request=urllib.request.Request(SOURCE_URL,headers={"User-Agent":"CellForge-Research-Data-Ingestion/1.0"})
    opener = urllib.request.build_opener(AllowlistedRedirect())
    with opener.open(request, timeout=90) as response:
        final = urllib.parse.urlsplit(response.geturl())
        if response.status != 200 or final.scheme != "https" or final.hostname != HOST:
            raise ValueError("JCI source download failed the pinned HTTPS host check")
        payload = response.read(SOURCE_BYTES + 1)
    if len(payload)!=SOURCE_BYTES or sha256(payload)!=SOURCE_SHA256:
        raise ValueError("JCI source failed pinned byte-size/SHA-256 verification")
    source.write_bytes(payload)
    rows,report=extract(source)
    csv_path=output/"JCI207142_WRS_patient_level.csv"
    with csv_path.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report["acquired_at_utc"]=datetime.now(timezone.utc).isoformat()
    report["source"]={
        "article_url":ARTICLE_URL,"source_url":SOURCE_URL,"supplement_page":SUPPLEMENT_URL,
        "supporting_data_values_doi":"10.1172/JCI207142DS1","filename":source.name,
        "bytes":len(payload),"sha256":sha256(payload),
    }
    report["derived_csv"]={"filename":csv_path.name,"bytes":csv_path.stat().st_size,"sha256":sha256(csv_path.read_bytes())}
    (output/"validation_report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"status":"PASS","rows":len(rows),"clinical_use":False,"csv_sha256":report["derived_csv"]["sha256"]},indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
