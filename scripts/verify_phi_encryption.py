"""Black-box verification that database PHI and stored JSON objects are encrypted at rest."""
from __future__ import annotations

import json
import os
import re

import boto3
from botocore.client import Config
from sqlalchemy import create_engine, text

from barekat_cell_therapy.core.encryption import decrypt_text


def main() -> None:
    patient_id = os.environ.get("CELLFORGE_PATIENT_ID", "")
    if re.fullmatch(r"CFP_[0-9a-f]{32}", patient_id) is None:
        raise SystemExit("CELLFORGE_PATIENT_ID must be the CFP_ reference created by the staging run")
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as connection:
        patient = connection.execute(
            text(
                "SELECT hla_profile_json, antigen_expression_json, best_target_antigen "
                "FROM patients WHERE patient_id=:patient_id"
            ),
            {"patient_id": patient_id},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in patient)
        design = connection.execute(
            text(
                "SELECT target_antigen, scfv_affinity, costimulatory_domains, design_json "
                "FROM car_designs WHERE patient_id=:patient_id"
            ),
            {"patient_id": patient_id},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in design)
        simulation = connection.execute(
            text(
                "SELECT response_probability, predicted_response, crs_grade, "
                "neurotoxicity_risk, efficacy_score, safety_score, longitudinal_json, explanation_json "
                "FROM simulations WHERE patient_id=:patient_id"
            ),
            {"patient_id": patient_id},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in simulation)
        protocol = connection.execute(
            text(
                "SELECT vector_type, transduction_efficiency, target_cell_dose, protocol_json "
                "FROM production_protocols WHERE patient_id=:patient_id"
            ),
            {"patient_id": patient_id},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in protocol)
    print("DATABASE PHI AT-REST PASS")

    client = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
        region_name=os.environ.get("S3_REGION", "us-east-1"),
        config=Config(signature_version="s3v4"),
    )
    bucket = os.environ.get("S3_BUCKET", "barekat-cell-therapy")
    paginator = client.get_paginator("list_objects_v2")
    objects = [
        item["Key"]
        for page in paginator.paginate(Bucket=bucket)
        for item in page.get("Contents", [])
    ]
    expected = [
        f"profiles/{patient_id}.json",
        "car-designs/",
        "simulations/",
        f"protocols/{patient_id}/",
    ]
    missing = [prefix for prefix in expected if not any(key.startswith(prefix) for key in objects)]
    assert not missing, {"missing_object_prefixes": missing}
    for key in objects:
        envelope = client.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
        assert envelope.startswith("cfenc:v1:"), "Stored JSON object was not encrypted"
        plaintext = decrypt_text(envelope, f"s3-json:{bucket}:{key}")
        json.loads(plaintext)
    print("S3 ENCRYPTION/DECRYPTION PASS")


if __name__ == "__main__":
    main()
