# CellForge Local QA and Regression Test Results — 2026-12-28

## Scope
This record documents the local engineering regression run and the small fixes made to the H5AD QC path. It is not a clinical validation report or an independent security assessment.

## Verified results

- Full test suite: **273 passed, 0 failed, 0 skipped** (`python -m pytest -q`).
- Symlink security regressions: **2 passed** after enabling Windows Developer Mode.
- H5AD-related targeted regressions: **4 passed** after the QC and fixture corrections.
- Ruff: `ruff check src tests scripts` — **All checks passed**.
- `git diff --check` — **passed**.
- Pytest emitted one non-blocking scikit-learn `FutureWarning` concerning the deprecated logistic-regression `C` parameter.

## Changes included

1. Added `h5py>=3.12.0` to development dependencies so H5AD tests are available in the standard development/test environment instead of being skipped due to a missing optional dependency.
2. In `scripts/qc_zenodo_patient_h5ad.py`, copy HDF5 observation field names while the file handle is still open. This fixes a `ValueError: Invalid location identifier` caused by accessing an HDF5 object after its file had closed.
3. Added the required `Age` field to the patient-level H5AD QC test fixture so the fixture satisfies the QC input contract.

## Test environment and interpretation

- Tests were executed locally on the Windows development machine.
- Windows Developer Mode was enabled to permit the symlink regression tests to create symbolic links without the prior `WinError 1314` privilege failure.
- The full suite completed with exit code 0.

## Limitations

These results establish only that the checked-in automated software tests passed in this local environment. They do **not** establish independent third-party penetration-test completion, production infrastructure security, clinical validity, independent multicenter validation, CRS/ICANS/ICAHT clinical validation, regulatory authorization, or TRL 5. CellForge v2 remains research-only unless separately changed through the product's formal evidence and governance process.

## Reproduction commands

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check src tests scripts
git diff --check
```
