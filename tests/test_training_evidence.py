"""Regression tests for JSON evidence serialization produced by model training."""
import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "train_model.py"
SPEC = importlib.util.spec_from_file_location("cellforge_train_model_script", SCRIPT_PATH)
TRAIN_SCRIPT = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(TRAIN_SCRIPT)


def test_write_json_emits_valid_json_with_real_newline(tmp_path):
    output = tmp_path / "evidence.json"
    payload = {"model_version": "v2", "sha256": "abc123", "research_only": True}

    TRAIN_SCRIPT.write_json(output, payload)

    raw = output.read_bytes()
    assert raw.endswith(b"\n")
    assert not raw.endswith(b"\\n")
    assert json.loads(raw.decode("utf-8")) == payload
