"""ORM models for patients, CAR designs, and simulations."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.core.phi import EncryptedJSON, EncryptedString, EncryptedText


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(EncryptedString("patients.patient_id"), unique=True, index=True)
    patient_id_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Nullable only for pre-project legacy rows; API access must fail closed for these rows.
    project_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("projects.project_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="registered")
    hla_profile_json: Mapped[str | None] = mapped_column(EncryptedText("patients.hla_profile_json"), nullable=True)
    antigen_expression_json: Mapped[str | None] = mapped_column(EncryptedText("patients.antigen_expression_json"), nullable=True)
    best_target_antigen: Mapped[str | None] = mapped_column(EncryptedString("patients.best_target_antigen"), nullable=True)
    profile_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CarDesign(Base):
    __tablename__ = "car_designs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    design_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    project_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("projects.project_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    patient_id: Mapped[str] = mapped_column(EncryptedString("car_designs.patient_id"), index=True)
    patient_id_hash: Mapped[str] = mapped_column(String(64), index=True)
    target_antigen: Mapped[str] = mapped_column(EncryptedString("car_designs.target_antigen"))
    car_version: Mapped[str] = mapped_column(String(16))
    scfv_affinity: Mapped[float | None] = mapped_column(EncryptedJSON("car_designs.scfv_affinity"), nullable=True)
    costimulatory_domains: Mapped[str | None] = mapped_column(EncryptedString("car_designs.costimulatory_domains"), nullable=True)
    design_json: Mapped[str | None] = mapped_column(EncryptedText("car_designs.design_json"), nullable=True)
    design_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Simulation(Base):
    __tablename__ = "simulations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    project_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("projects.project_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    patient_id: Mapped[str] = mapped_column(EncryptedString("simulations.patient_id"), index=True)
    patient_id_hash: Mapped[str] = mapped_column(String(64), index=True)
    design_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    response_probability: Mapped[float | None] = mapped_column(EncryptedJSON("simulations.response_probability"), nullable=True)
    predicted_response: Mapped[bool | None] = mapped_column(EncryptedJSON("simulations.predicted_response"), nullable=True)
    crs_grade: Mapped[int | None] = mapped_column(EncryptedJSON("simulations.crs_grade"), nullable=True)
    neurotoxicity_risk: Mapped[float | None] = mapped_column(EncryptedJSON("simulations.neurotoxicity_risk"), nullable=True)
    efficacy_score: Mapped[float | None] = mapped_column(EncryptedJSON("simulations.efficacy_score"), nullable=True)
    safety_score: Mapped[float | None] = mapped_column(EncryptedJSON("simulations.safety_score"), nullable=True)
    longitudinal_json: Mapped[str | None] = mapped_column(EncryptedText("simulations.longitudinal_json"), nullable=True)
    explanation_json: Mapped[str | None] = mapped_column(EncryptedText("simulations.explanation_json"), nullable=True)
    result_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductionProtocol(Base):
    __tablename__ = "production_protocols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    protocol_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    project_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("projects.project_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    patient_id: Mapped[str] = mapped_column(EncryptedString("production_protocols.patient_id"), index=True)
    patient_id_hash: Mapped[str] = mapped_column(String(64), index=True)
    design_id: Mapped[str] = mapped_column(String(64), index=True)
    vector_type: Mapped[str] = mapped_column(EncryptedString("production_protocols.vector_type"), default="lentiviral")
    transduction_efficiency: Mapped[float | None] = mapped_column(EncryptedJSON("production_protocols.transduction_efficiency"), nullable=True)
    target_cell_dose: Mapped[float | None] = mapped_column(EncryptedJSON("production_protocols.target_cell_dose"), nullable=True)
    protocol_json: Mapped[str | None] = mapped_column(EncryptedText("production_protocols.protocol_json"), nullable=True)
    protocol_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class BatchJob(Base):
    __tablename__ = "batch_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    project_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("projects.project_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    job_type: Mapped[str] = mapped_column(String(32), default="simulate")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    completed_items: Mapped[int] = mapped_column(Integer, default=0)
    results_json: Mapped[str | None] = mapped_column(EncryptedText("batch_jobs.results_json"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
