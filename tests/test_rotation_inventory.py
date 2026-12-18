"""Regression guard for the complete database PHI key-rotation field inventory."""
import runpy
from pathlib import Path

from barekat_cell_therapy.models.encrypted_types import _EncryptedBase
from barekat_cell_therapy.models.patient import BatchJob, CarDesign, Patient, ProductionProtocol, Simulation

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
ROTATION_SCRIPT = SCRIPTS / "rotate_phi_encryption.py"


def test_key_rotation_inventory_covers_every_encrypted_database_column(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    inventory = runpy.run_path(str(ROTATION_SCRIPT))["DB_FIELDS"]

    expected_models = {Patient, CarDesign, Simulation, ProductionProtocol, BatchJob}
    assert set(inventory) == expected_models
    for model, fields in inventory.items():
        encrypted_columns = {
            prop.key for prop in model.__mapper__.column_attrs
            if isinstance(prop.columns[0].type, _EncryptedBase)
        }
        assert set(fields) == encrypted_columns, (
            model.__name__,
            sorted(encrypted_columns - set(fields)),
            sorted(set(fields) - encrypted_columns),
        )
    assert "patient_ids_json" in inventory[BatchJob]
