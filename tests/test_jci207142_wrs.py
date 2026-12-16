"""Unit tests for the JCI207142 ingestion validation contract."""
import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"scripts"/"download_jci207142_wrs.py"
SPEC=importlib.util.spec_from_file_location("download_jci207142_wrs",SCRIPT)
MODULE=importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)

def rows(count=41):
    return [{
        "study_id":"JCI207142","dataset_id":"JCI207142-WRS","source_record_index":i,
        "cellforge_row_key":f"JCI207142-ROW-{i:03d}","crs_grade_source":0,
        "icans_grade_source":0,"clinical_use":"false",
    } for i in range(1,count+1)]

def test_accepts_41_research_only_rows():
    MODULE.validate_records(rows())

def test_rejects_wrong_row_count():
    with pytest.raises(ValueError,match="Expected 41"):
        MODULE.validate_records(rows(40))

def test_rejects_duplicate_technical_row_keys():
    data=rows()
    data[-1]["cellforge_row_key"]=data[0]["cellforge_row_key"]
    with pytest.raises(ValueError,match="Duplicate"):
        MODULE.validate_records(data)

def test_rejects_out_of_range_toxicity_grade():
    data=rows()
    data[0]["icans_grade_source"]=5
    with pytest.raises(ValueError,match="outside 0..4"):
        MODULE.validate_records(data)

def test_rejects_clinical_use_flag():
    data=rows()
    data[0]["clinical_use"]="true"
    with pytest.raises(ValueError,match="research-only"):
        MODULE.validate_records(data)
