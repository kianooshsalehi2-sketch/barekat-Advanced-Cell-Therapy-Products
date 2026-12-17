"""Pydantic schemas for the API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    version: str
    services: dict[str, str] = {}


class AntigenExpression(BaseModel):
    antigen: str
    expression_pct: float = Field(..., ge=0, le=100)


class HlaAllele(BaseModel):
    allele: str
    copies: int = Field(..., ge=0, le=2)


class PatientCreate(BaseModel):
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_id: str
    hla_profile: list[HlaAllele] = Field(default_factory=list)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list)


class PatientResponse(BaseModel):
    project_id: str | None = None
    patient_id: str
    status: str
    best_target_antigen: str | None = None
    hla_profile: list[HlaAllele] = Field(default_factory=list)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list)
    profile_object_key: str | None = None
    created_at: datetime | None = None


class CarDesignRequest(BaseModel):
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_id: str
    target_antigen: str | None = None
    car_version: str | None = None
    costimulatory_domains: list[str] = Field(default_factory=lambda: ["CD28", "4-1BB"])


class CarDesignResponse(BaseModel):
    project_id: str | None = None
    design_id: str
    patient_id: str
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
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_id: str
    design_id: str
    dose_cells: float = Field(default=1e8, gt=0)
    horizon_days: int | None = None


class LongitudinalPoint(BaseModel):
    day: int
    response: bool
    tumor_burden_pct: float | None = None


class SimulationResponse(BaseModel):
    project_id: str | None = None
    simulation_id: str
    patient_id: str
    design_id: str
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
    response_evidence_status: str = "not_independently_validated"
    response_training_data_provenance: dict = Field(default_factory=dict)
    toxicity_evidence_status: str = "heuristic_simulation_only"
    clinical_use: bool = False
    use_restriction: str = (
        "Research simulation only; not validated for patient-level clinical decisions."
    )
    created_at: datetime | None = None


class ProtocolRequest(BaseModel):
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_id: str
    design_id: str
    vector_type: Literal["lentiviral", "retroviral", "transposon"] = "lentiviral"
    target_cell_dose: float = Field(default=1e8, gt=0)


class ProtocolResponse(BaseModel):
    project_id: str | None = None
    protocol_id: str
    patient_id: str
    design_id: str
    vector_type: str
    transduction_efficiency: float | None = None
    target_cell_dose: float | None = None
    steps: list[dict] = Field(default_factory=list)
    protocol_evidence_status: str = "illustrative_template_not_GMP_validated"
    manufacturing_release_authorized: bool = False
    clinical_use: bool = False
    use_restriction: str = (
        "Research planning only; not a controlled GMP manufacturing batch record or release protocol."
    )
    created_at: datetime | None = None


class TherapyPlanRequest(BaseModel):
    """End-to-end: design CAR + simulate + produce protocol."""

    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_id: str
    target_antigen: str | None = None
    car_version: str | None = None
    dose_cells: float = Field(default=1e8, gt=0)


class TherapyPlanResponse(BaseModel):
    patient_id: str
    design: CarDesignResponse
    simulation: SimulationResponse
    protocol: ProtocolResponse


class BatchSimulateRequest(BaseModel):
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_ids: list[str] = Field(..., min_length=1, max_length=200)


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


class AdminUserCreate(BaseModel):
    email: str
    password: str = Field(..., min_length=12, max_length=128)
    full_name: str = Field(default="", max_length=255)
    role: Literal["viewer", "clinician", "scientist", "admin"] = "viewer"


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserRoleUpdate(BaseModel):
    role: Literal["viewer", "clinician", "scientist", "admin"]


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class WorkspaceResponse(BaseModel):
    workspace_id: str
    owner_user_id: str
    name: str
    description: str
    status: Literal["active", "archived"]
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ProjectCreate(BaseModel):
    workspace_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    project_id: str
    workspace_id: str
    name: str
    description: str
    status: Literal["active", "archived"]
    created_at: datetime | None = None
    updated_at: datetime | None = None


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
    project_id: str | None = None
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
    production_version: str | None = None
    versions: list[dict] = Field(default_factory=list)
