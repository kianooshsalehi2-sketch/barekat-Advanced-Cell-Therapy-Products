#!/usr/bin/env python3
"""Train CAR-T response model after strict patient-level data validation."""
import argparse
import hashlib
from pathlib import Path
import pandas as pd
from barekat_cell_therapy.ml.trainer import train_response_model

def main() -> None:
    parser = argparse.ArgumentParser(description="Train CAR-T response model")
    parser.add_argument("--input", type=str, default="data/raw/synthetic_patients.csv")
    parser.add_argument("--output-dir", type=str, default="data/models")
    parser.add_argument("--data-provenance",
        choices=["synthetic_simulator", "real_research", "unknown"], default="unknown",
        help="Declared origin; unknown data can never qualify for production promotion")
    args = parser.parse_args()
    path = Path(args.input)
    if not path.exists():
        raise SystemExit(f"Input not found: {path}. Run scripts/generate_data.py first.")
    payload = path.read_bytes()
    df = pd.read_csv(path)
    df.attrs["data_provenance"] = args.data_provenance
    df.attrs["source_file_sha256"] = hashlib.sha256(payload).hexdigest()
    metrics = train_response_model(
        df, output_dir=args.output_dir, data_provenance=args.data_provenance
    )
    print("Training complete:")
    for key, value in metrics.items():
        print(f"  {key}: {value}")

if __name__ == "__main__":
    main()
