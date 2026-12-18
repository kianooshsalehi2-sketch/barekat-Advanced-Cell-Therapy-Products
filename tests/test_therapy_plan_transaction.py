"""Transaction guarantees for composed therapy-plan operations."""
import json
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from barekat_cell_therapy.core.database import Base
from barekat_cell_therapy.models.patient import CarDesign, Patient, ProductionProtocol, Simulation
from barekat_cell_therapy.schemas import TherapyPlanRequest
from barekat_cell_therapy.services import therapy

class MemoryStorage:
    def __init__(self): self.objects = {}
    def profile_key(self, pid): return f"profiles/{pid}.json"
    def car_design_key(self, did): return f"car-designs/{did}.json"
    def simulation_key(self, sid): return f"simulations/{sid}.json"
    def protocol_key(self, pid, did): return f"protocols/{pid}/{did}.json"
    def upload_json(self, payload, key):
        self.objects[key] = json.loads(json.dumps(payload))
        return f"memory://{key}"
    def delete_object(self, key): self.objects.pop(key, None)

@pytest.fixture()
def setup(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Patient(
        patient_id="CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", status="profiled",
        hla_profile_json=json.dumps([
            {"allele":"HLA-A*02:01","copies":1},
            {"allele":"HLA-DRB1*01:01","copies":1},
        ]),
        antigen_expression_json=json.dumps([
            {"antigen":"HER2","expression_pct":12},{"antigen":"EGFR","expression_pct":18},
            {"antigen":"PD-L1","expression_pct":8},{"antigen":"CD19","expression_pct":78},
            {"antigen":"CD20","expression_pct":15},{"antigen":"BCMA","expression_pct":4},
            {"antigen":"MUC1","expression_pct":21},{"antigen":"CEA","expression_pct":6},
        ]),
        best_target_antigen="CD19",
    ))
    session.commit()
    storage = MemoryStorage()
    monkeypatch.setattr(therapy, "get_storage", lambda: storage)
    yield session, storage
    session.close()
    Base.metadata.drop_all(engine)
    engine.dispose()

def simulation_stub(*args, **kwargs):
    return {
        "simulation_id":"SIM_TX_0001","patient_id":kwargs["patient_id"],
        "design_id":kwargs["design_id"],"status":"completed",
        "response_probability":0.6,"predicted_response":True,"crs_grade":1,
        "neurotoxicity_risk":0.05,"efficacy_score":0.5,"safety_score":0.8,
        "longitudinal":[],"explanation":{"model_version":"test","predicted_outcome":"responder",
        "confidence":0.6,"top_features":[],"method":"test"},
        "clinical_narrative":None,"inference_source":"heuristic_research_only",
    }

def test_failed_final_stage_rolls_back_rows_and_deletes_uploaded_objects(setup, monkeypatch):
    session, storage = setup
    monkeypatch.setattr(therapy, "simulate_therapy", simulation_stub)
    monkeypatch.setattr(therapy, "generate_protocol", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("protocol builder failed")))
    with pytest.raises(RuntimeError, match="protocol builder failed"):
        therapy.create_therapy_plan(session, TherapyPlanRequest(patient_id="CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))
    assert session.query(CarDesign).count() == 0
    assert session.query(Simulation).count() == 0
    assert session.query(ProductionProtocol).count() == 0
    assert storage.objects == {}

def test_successful_plan_commits_all_rows_and_objects(setup, monkeypatch):
    session, storage = setup
    monkeypatch.setattr(therapy, "simulate_therapy", simulation_stub)
    response = therapy.create_therapy_plan(session, TherapyPlanRequest(patient_id="CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))
    assert session.query(CarDesign).count() == 1
    assert session.query(Simulation).count() == 1
    assert session.query(ProductionProtocol).count() == 1
    assert len(storage.objects) == 3
    assert response.design.design_id and response.simulation.simulation_id and response.protocol.protocol_id
