"""Pydantic schemas for the API."""

from datetime import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


PSEUDONYMOUS_PATIENT_ID_PATTERN = r"^CFP_[0-9a-f]{32}$"


class APIInputModel(BaseModel):
    """Strict request contract: reject unknown fields and non-finite numbers."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


class HealthResponse(BaseModel):
    status: Literal["healthy", "unhealthy"]
    version: str
    services: dict[str, str] = {}


class AntigenExpression(APIInputModel):
    antigen: Literal["HER2", "EGFR", "PD-L1", "CD19", "CD20", "BCMA", "MUC1", "CEA"]
    expression_pct: float = Field(..., ge=0, le=100)


class HlaAllele(APIInputModel):
    # These are the only HLA inputs currently present in the v2 model schema.
    allele: Literal["HLA-A*02:01", "HLA-DRB1*01:01"]
    copies: int = Field(..., ge=0, le=2, strict=True)


class PatientCreate(APIInputModel):
    patient_id: str = Field(..., min_length=1, max_length=64, pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)
    hla_profile: list[HlaAllele] = Field(default_factory=list, max_length=2)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def unique_profile_features(self):
        hla = [item.allele for item in self.hla_profile]
        antigens = [item.antigen for item in self.antigen_expression]
        if len(hla) != len(set(hla)):
            raise ValueError("hla_profile must not contain duplicate alleles")
        if len(antigens) != len(set(antigens)):
            raise ValueError("antigen_expression must not contain duplicate antigens")
        return self


class PatientResponse(BaseModel):
    patient_id: str
    status: Literal["registered", "profiled"]
    best_target_antigen: str | None = None
    hla_profile: list[HlaAllele] = Field(default_factory=list)
    antigen_expression: list[AntigenExpression] = Field(default_factory=list)
    profile_object_key: str | None = None
    created_at: datetime | None = None


class CarDesignRequest(APIInputModel):
    patient_id: str = Field(..., min_length=1, max_length=64, pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)
    target_antigen: Literal["HER2", "EGFR", "PD-L1", "CD19", "CD20", "BCMA", "MUC1", "CEA"] | None = None
    car_version: Literal["CARv1", "CARv2", "CARv3"] | None = None
    costimulatory_domains: list[Literal["CD28", "4-1BB"]] = Field(
        default_factory=lambda: ["CD28", "4-1BB"], min_length=1, max_length=2
    )

    @model_validator(mode="after")
    def unique_costimulatory_domains(self):
        if len(self.costimulatory_domains) != len(set(self.costimulatory_domains)):
            raise ValueError("costimulatory_domains must not contain duplicates")
        return self


class CarDesignResponse(BaseModel):
    design_id: str
    patient_id: str
    target_antigen: str
    car_version: str
    scfv_affinity: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    costimulatory_domains: list[str] = Field(default_factory=list)
    design_summary: dict = Field(default_factory=dict)
    research_only: bool = True
    clinical_use_allowed: bool = False
    treatment_decision_support_allowed: bool = False
    validation_status: str = "not_established"
    use_notice: str = "RESEARCH ONLY: not validated for diagnosis or treatment decisions."
    created_at: datetime | None = None


class FeatureContribution(BaseModel):
    feature: str
    value: float = Field(allow_inf_nan=False)
    contribution: float = Field(allow_inf_nan=False)
    direction: Literal["positive", "negative"]


class ModelExplanation(BaseModel):
    model_version: str
    predicted_outcome: Literal["responder", "non_responder"]
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    top_features: list[FeatureContribution] = Field(default_factory=list)
    method: str = "feature_importance"


class SimulationRequest(APIInputModel):
    patient_id: str = Field(..., min_length=1, max_length=64, pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)
    design_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    dose_cells: float = Field(default=1e8, gt=0, le=1e12)
    horizon_days: int | None = Field(default=None, ge=1, le=90)


class LongitudinalPoint(BaseModel):
    day: int = Field(ge=1, le=90)
    response: bool
    tumor_burden_pct: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class SimulationResponse(BaseModel):
    simulation_id: str
    patient_id: str
    design_id: str
    status: Literal["pending", "running", "completed", "failed"]
    response_probability: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    predicted_response: bool | None = None
    crs_grade: int | None = Field(default=None, ge=0, le=4)
    neurotoxicity_risk: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    efficacy_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    safety_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    longitudinal: list[LongitudinalPoint] = Field(default_factory=list)
    explanation: ModelExplanation | None = None
    clinical_narrative: str | None = None
    inference_source: str | None = None
    research_only: bool = True
    clinical_use_allowed: bool = False
    treatment_decision_support_allowed: bool = False
    validation_status: str = "not_established"
    use_notice: str = "RESEARCH ONLY: not validated for diagnosis or treatment decisions."
    created_at: datetime | None = None


class ProtocolRequest(APIInputModel):
    patient_id: str = Field(..., min_length=1, max_length=64, pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)
    design_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    vector_type: Literal["lentiviral", "retroviral", "transposon"] = "lentiviral"
    target_cell_dose: float = Field(default=1e8, gt=0, le=1e12)


class ProtocolResponse(BaseModel):
    protocol_id: str
    patient_id: str
    design_id: str
    vector_type: str
    transduction_efficiency: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    target_cell_dose: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    steps: list[dict] = Field(default_factory=list)
    research_only: bool = True
    clinical_use_allowed: bool = False
    treatment_decision_support_allowed: bool = False
    validation_status: str = "not_established"
    use_notice: str = "RESEARCH ONLY: not validated for diagnosis or treatment decisions."
    created_at: datetime | None = None


class TherapyPlanRequest(APIInputModel):
    """End-to-end: design CAR + simulate + produce protocol."""

    patient_id: str = Field(..., min_length=1, max_length=64, pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)
    target_antigen: Literal["HER2", "EGFR", "PD-L1", "CD19", "CD20", "BCMA", "MUC1", "CEA"] | None = None
    car_version: Literal["CARv1", "CARv2", "CARv3"] | None = None
    dose_cells: float = Field(default=1e8, gt=0, le=1e12)


class TherapyPlanResponse(BaseModel):
    patient_id: str
    design: CarDesignResponse
    simulation: SimulationResponse
    protocol: ProtocolResponse
    research_only: bool = True
    clinical_use_allowed: bool = False
    treatment_decision_support_allowed: bool = False
    validation_status: str = "not_established"
    use_notice: str = "RESEARCH ONLY: not validated for diagnosis or treatment decisions."


class BatchSimulateRequest(APIInputModel):
    patient_ids: list[str] = Field(
        ..., min_length=1, max_length=200,
    )

    @model_validator(mode="after")
    def validate_patient_ids(self):
        for patient_id in self.patient_ids:
            if not isinstance(patient_id, str) or re.fullmatch(
                PSEUDONYMOUS_PATIENT_ID_PATTERN, patient_id
            ) is None:
                raise ValueError(
                    "patient_ids must contain CSPRNG-generated CFP_ pseudonymous references"
                )
        if len(self.patient_ids) != len(set(self.patient_ids)):
            raise ValueError("patient_ids must not contain duplicates")
        return self


class BatchJobResponse(BaseModel):
    job_id: str
    job_type: str
    status: str
    total_items: int
    completed_items: int
    results: list[SimulationResponse] = Field(default_factory=list)


class UserRegister(APIInputModel):
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=255)
    role: Literal["viewer", "clinician", "scientist", "admin"] = "clinician"


class UserLogin(APIInputModel):
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=1, max_length=128)


class HumanChallengeResponse(BaseModel):
    challenge_id: str = Field(..., min_length=20, max_length=64)
    question: str = Field(..., min_length=1, max_length=160)
    expires_in: int = Field(..., ge=1, le=300)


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
    accuracy: float = Field(ge=0, le=1, allow_inf_nan=False)
    sensitivity: dict
    specificity: dict
    precision: float = Field(ge=0, le=1, allow_inf_nan=False)
    f1_score: float = Field(ge=0, le=1, allow_inf_nan=False)
    roc_auc: float = Field(ge=0, le=1, allow_inf_nan=False)
    confusion_matrix: dict
    cross_validation: list[dict] = Field(default_factory=list)
    n_samples: int = Field(ge=1)
    feature_columns: list[str] = Field(default_factory=list)


class ModelRegistryResponse(BaseModel):
    production_version: str | None = None
    versions: list[dict] = Field(default_factory=list)
    governance: dict = Field(default_factory=dict)
