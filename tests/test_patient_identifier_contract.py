"""Strict pseudonymous patient-reference contract for all API write paths."""
import pytest
from pydantic import ValidationError

from barekat_cell_therapy.schemas import (
    BatchSimulateRequest,
    CarDesignRequest,
    PatientCreate,
    ProtocolRequest,
    SimulationRequest,
    TherapyPlanRequest,
)

VALID_REFERENCE = "CFP_0123456789abcdef0123456789abcdef"
INVALID_REFERENCES = [
    "CT_DEMO_001", "1234567890", "+4915112345678",
    "patient@example.org", "MRN-1234567", "2020-01-31",
]


def test_all_patient_request_schemas_accept_the_canonical_reference():
    PatientCreate(patient_id=VALID_REFERENCE)
    CarDesignRequest(patient_id=VALID_REFERENCE)
    SimulationRequest(patient_id=VALID_REFERENCE, design_id="CAR_TEST_001")
    ProtocolRequest(patient_id=VALID_REFERENCE, design_id="CAR_TEST_001")
    TherapyPlanRequest(patient_id=VALID_REFERENCE)
    BatchSimulateRequest(patient_ids=[VALID_REFERENCE])


@pytest.mark.parametrize("patient_id", INVALID_REFERENCES)
def test_patient_create_rejects_identifying_or_human_readable_values(patient_id):
    with pytest.raises(ValidationError):
        PatientCreate(patient_id=patient_id)


@pytest.mark.parametrize("patient_id", INVALID_REFERENCES)
def test_all_patient_write_paths_reject_non_pseudonymous_references(patient_id):
    payloads = [
        (CarDesignRequest, {"patient_id": patient_id}),
        (SimulationRequest, {"patient_id": patient_id, "design_id": "CAR_TEST_001"}),
        (ProtocolRequest, {"patient_id": patient_id, "design_id": "CAR_TEST_001"}),
        (TherapyPlanRequest, {"patient_id": patient_id}),
    ]
    for schema, payload in payloads:
        with pytest.raises(ValidationError):
            schema(**payload)
    with pytest.raises(ValidationError):
        BatchSimulateRequest(patient_ids=[patient_id])
