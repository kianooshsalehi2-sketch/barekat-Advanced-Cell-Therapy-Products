"""Pydantic schemas for the API."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


PatientId = Annotated[
    str,
    Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"),
]
RecordId = Annotated[
    str,
    Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"),
]


class HealthResponse(BaseModel):
    status: str
    version: str
    services: dict[str, str] = {}


class AntigenExpression(BaseModel):
    antigen: str = Field(..., min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    expression_pct: float = Field(..., ge=0, le=100)


class HlaAllele(BaseModel):
    allele: str = Field(..., min_length=5, max_length=32, pattern=r"^HLA-[A-Za-z0-9*:-]+$")
    copies: int = Field(..., ge=0, le=2)


class PatientCreate(BaseModel):
    patient_id: PatientId
    hla_profile: list[HlaAllele] = Field(default_factory=list, max_length=100)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list, max_length=32)


class PatientResponse(BaseModel):
    patient_id: PatientId
    status: str
    best_target_antigen: str | None = None
    hla_profile: list[HlaAllele] = Field(default_factory=list)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list)
    profile_object_key: str | None = None
    created_at: datetime | None = None


class CarDesignRequest(BaseModel):
    patient_id: PatientId
    target_antigen: str | None = None
    car_version: str | None = None
    costimulatory_domains: list[str] = Field(default_factory=lambda: ["CD28", "4-1BB"])


class CarDesignResponse(BaseModel):
    design_id: RecordId
    patient_id: PatientId
    target_antigen: str
    car_version: str
    scfv_affinity: float | None = None
    costimulatory_domains: list[str] = Field(default_factory=list)
    design_summary: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class FeatureContribution(BaseModel):
    feature: str
    value: float
    contribution: float
    direction: Literal["positive", "negative"]


class ModelExplanation(BaseModel):
    model_version: str
    predicted_outcome: str
    confidence: float
    top_features: list[FeatureContribution] = Field(default_factory=list)
    method: str = "feature_importance"


class SimulationRequest(BaseModel):
    patient_id: PatientId
    design_id: RecordId
    dose_cells: float = Field(default=1e8, gt=0, le=1e10)
    horizon_days: int | None = Field(default=None, ge=1, le=365)


class LongitudinalPoint(BaseModel):
    day: int
    response: bool
    tumor_burden_pct: float | None = None


class SimulationResponse(BaseModel):
    simulation_id: str
    patient_id: PatientId
    design_id: RecordId
    status: str
    response_probability: float | None = None
    predicted_response: bool | None = None
    crs_grade: int | None = None
    neurotoxicity_risk: float | None = None
    efficacy_score: float | None = None
    safety_score: float | None = None
    longitudinal: list[LongitudinalPoint] = Field(default_factory=list)
    explanation: ModelExplanation | None = None
    clinical_narrative: str | None = None
    inference_source: str | None = None
    created_at: datetime | None = None


class ProtocolRequest(BaseModel):
    patient_id: PatientId
    design_id: RecordId
    vector_type: Literal["lentiviral", "retroviral", "transposon"] = "lentiviral"
    target_cell_dose: float = Field(default=1e8, gt=0, le=1e10)


class ProtocolResponse(BaseModel):
    protocol_id: str
    patient_id: PatientId
    design_id: RecordId
    vector_type: str
    transduction_efficiency: float | None = None
    target_cell_dose: float | None = None
    steps: list[dict] = Field(default_factory=list)
    created_at: datetime | None = None


class TherapyPlanRequest(BaseModel):
    """End-to-end: design CAR + simulate + produce protocol."""

    patient_id: PatientId
    target_antigen: str | None = None
    car_version: str | None = None
    dose_cells: float = Field(default=1e8, gt=0, le=1e10)


class TherapyPlanResponse(BaseModel):
    patient_id: PatientId
    design: CarDesignResponse
    simulation: SimulationResponse
    protocol: ProtocolResponse


class BatchSimulateRequest(BaseModel):
    patient_ids: list[PatientId] = Field(..., min_length=1, max_length=200)


class BatchJobResponse(BaseModel):
    job_id: str
    job_type: str
    status: str
    total_items: int
    completed_items: int
    results: list[SimulationResponse] = Field(default_factory=list)


class UserRegister(BaseModel):
    email: str
    password: str = Field(..., min_length=12, max_length=128)
    full_name: str = ""
    role: Literal["viewer", "clinician", "scientist", "admin"] = "clinician"


class UserLogin(BaseModel):
    email: str
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: str


class UserResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: str
    is_active: bool


class AuditLogResponse(BaseModel):
    id: int
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    detail_json: str | None = None
    created_at: datetime | None = None


class EvaluationResponse(BaseModel):
    accuracy: float
    sensitivity: dict
    specificity: dict
    precision: float
    f1_score: float
    roc_auc: float
    confusion_matrix: dict
    cross_validation: list[dict] = Field(default_factory=list)
    n_samples: int
    feature_columns: list[str] = Field(default_factory=list)


class ModelRegistryResponse(BaseModel):
    production_version: str
    versions: list[dict] = Field(default_factory=list)
