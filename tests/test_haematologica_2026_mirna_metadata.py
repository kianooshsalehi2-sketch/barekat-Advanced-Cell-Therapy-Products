import hashlib

import pytest
from defusedxml.common import DefusedXmlException
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.download_haematologica_2026_mirna_metadata import (
    MANIFEST_FIELDS,
    audit_records,
    parse_biosample_xml,
    write_outputs,
)


def _record(index: int) -> dict[str, str]:
    number = index + 2
    return {
        "biosample_accession": f"SAMN{39307284 + index}",
        "sample_name": f"LNHC{number:02d}",
        "sra_sample_accession": f"SRS{20087000 + index}",
        "patient_code": f"{number:03d}",
        "specimen": "plasma",
        "disease": "DLBCL" if index % 2 == 0 else "PMBCL",
    }


def _biosample_xml(records: list[dict[str, str]]) -> bytes:
    items = []
    for row in records:
        items.append(
            f"""
            <BioSample accession="{row['biosample_accession']}">
              <Ids>
                <Id db_label="Sample name">{row['sample_name']}</Id>
                <Id db="SRA">{row['sra_sample_accession']}</Id>
              </Ids>
              <Attributes>
                <Attribute attribute_name="isolate">CAR-T patient {row['patient_code']}</Attribute>
                <Attribute attribute_name="tissue">{row['specimen']}</Attribute>
                <Attribute attribute_name="disease">{row['disease']}</Attribute>
                <Attribute attribute_name="age">65.3</Attribute>
                <Attribute attribute_name="sex">female</Attribute>
                <Attribute attribute_name="contact">must not be exported</Attribute>
              </Attributes>
            </BioSample>
            """
        )
    return ("<BioSampleSet>" + "".join(items) + "</BioSampleSet>").encode("utf-8")


def test_parser_extracts_only_minimized_pseudonymous_manifest_fields():
    parsed = parse_biosample_xml(_biosample_xml([_record(0), _record(1)]))
    assert len(parsed) == 2
    assert parsed[0] == _record(0)
    assert set(parsed[0]) == set(MANIFEST_FIELDS)
    assert "age" not in parsed[0]
    assert "sex" not in parsed[0]
    assert "contact" not in parsed[0]


def test_audit_flags_61_unique_sra_codes_against_53_published_patients():
    records = [_record(index) for index in range(61)]
    audit = audit_records(records)
    assert audit["biosample_record_count"] == 61
    assert audit["unique_sample_name_count"] == 61
    assert audit["unique_sra_sample_accession_count"] == 61
    assert audit["unique_pseudonymous_patient_code_count"] == 61
    assert audit["published_clinical_patient_count"] == 53
    assert audit["unreconciled_patient_code_count"] == 8
    assert audit["clinical_cohort_reconciliation"].startswith("blocked_")
    assert audit["model_training_eligible"] is False
    assert audit["clinical_use"] is False


def test_write_outputs_creates_manifest_and_hash_bound_audit(tmp_path):
    records = [_record(index) for index in range(61)]
    xml_bytes = _biosample_xml(records)
    audit = write_outputs(xml_bytes, tmp_path)
    manifest = tmp_path / "biosample_manifest.tsv"
    audit_path = tmp_path / "biosample_audit.json"
    assert manifest.exists()
    assert audit_path.exists()
    assert audit["raw_biosample_xml_sha256"] == hashlib.sha256(xml_bytes).hexdigest()
    assert audit["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert audit["unreconciled_patient_code_count"] == 8
    first_audit_bytes = audit_path.read_bytes()
    write_outputs(xml_bytes, tmp_path)
    assert audit_path.read_bytes() == first_audit_bytes
    assert "age" not in manifest.read_text(encoding="utf-8").splitlines()[0]



def test_parser_rejects_dtd_and_external_entity_payloads():
    malicious = (
        b'<!DOCTYPE BioSampleSet [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b'<BioSampleSet>&xxe;</BioSampleSet>'
    )
    with pytest.raises(DefusedXmlException):
        parse_biosample_xml(malicious)
