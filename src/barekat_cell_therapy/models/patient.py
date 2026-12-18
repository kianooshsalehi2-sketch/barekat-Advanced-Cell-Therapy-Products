"""ORM models for patients, CAR designs, and simulations."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.core.phi_encryption import EncryptedValue


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="registered")
    hla_profile_json: Mapped[str | None] = mapped_column(
        EncryptedValue("patients.hla_profile_json", "json"), nullable=True
    )
    antigen_expression_json: Mapped[str | None] = mapped_column(
        EncryptedValue("patients.antigen_expression_json", "json"), nullable=True
    )
    best_target_antigen: Mapped[str | None] = mapped_column(
        EncryptedValue("patients.best_target_antigen", "str"), nullable=True
    )
    profile_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CarDesign(Base):
    __tablename__ = "car_designs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    design_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    target_antigen: Mapped[str] = mapped_column(
        EncryptedValue("car_designs.target_antigen", "str")
    )
    car_version: Mapped[str] = mapped_column(String(16))
    scfv_affinity: Mapped[float | None] = mapped_column(
        EncryptedValue("car_designs.scfv_affinity", "float"), nullable=True
    )
    costimulatory_domains: Mapped[str | None] = mapped_column(
        EncryptedValue("car_designs.costimulatory_domains", "str"), nullable=True
    )
    design_json: Mapped[str | None] = mapped_column(
        EncryptedValue("car_designs.design_json", "json"), nullable=True
    )
    design_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Simulation(Base):
    __tablename__ = "simulations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    design_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    response_probability: Mapped[float | None] = mapped_column(
        EncryptedValue("simulations.response_probability", "float"), nullable=True
    )
    predicted_response: Mapped[bool | None] = mapped_column(
        EncryptedValue("simulations.predicted_response", "bool"), nullable=True
    )
    crs_grade: Mapped[int | None] = mapped_column(
        EncryptedValue("simulations.crs_grade", "int"), nullable=True
    )
    neurotoxicity_risk: Mapped[float | None] = mapped_column(
        EncryptedValue("simulations.neurotoxicity_risk", "float"), nullable=True
    )
    efficacy_score: Mapped[float | None] = mapped_column(
        EncryptedValue("simulations.efficacy_score", "float"), nullable=True
    )
    safety_score: Mapped[float | None] = mapped_column(
        EncryptedValue("simulations.safety_score", "float"), nullable=True
    )
    longitudinal_json: Mapped[str | None] = mapped_column(
        EncryptedValue("simulations.longitudinal_json", "json"), nullable=True
    )
    explanation_json: Mapped[str | None] = mapped_column(
        EncryptedValue("simulations.explanation_json", "json"), nullable=True
    )
    result_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductionProtocol(Base):
    __tablename__ = "production_protocols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    protocol_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    design_id: Mapped[str] = mapped_column(String(64), index=True)
    vector_type: Mapped[str] = mapped_column(
        EncryptedValue("production_protocols.vector_type", "str"), default="lentiviral"
    )
    transduction_efficiency: Mapped[float | None] = mapped_column(
        EncryptedValue("production_protocols.transduction_efficiency", "float"), nullable=True
    )
    target_cell_dose: Mapped[float | None] = mapped_column(
        EncryptedValue("production_protocols.target_cell_dose", "float"), nullable=True
    )
    protocol_json: Mapped[str | None] = mapped_column(
        EncryptedValue("production_protocols.protocol_json", "json"), nullable=True
    )
    protocol_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class BatchJob(Base):
    __tablename__ = "batch_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    job_type: Mapped[str] = mapped_column(String(32), default="simulate")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    completed_items: Mapped[int] = mapped_column(Integer, default=0)
    results_json: Mapped[str | None] = mapped_column(
        EncryptedValue("batch_jobs.results_json", "json"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
