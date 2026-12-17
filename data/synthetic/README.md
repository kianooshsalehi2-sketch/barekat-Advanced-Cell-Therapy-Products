# Synthetic CAR-T engineering cohort

Generated from src/barekat_cell_therapy/data/synthetic.py::generate_cell_therapy_data with seed 42 and 300 rows.

This is synthetic engineering/test data, not a clinical observation dataset. It includes simulated HLA alleles, tumor-antigen expression, CAR type, heuristic treatment-response values, heuristic CRS grades, and a binary Neurological_Toxicity field. That binary field is not an ICANS grade. WRS and IL-6 are not generated.

CI regenerates synthetic_patients.csv deterministically and writes a hash-bound manifest.json. Keep this cohort separate from all real cohorts. Never describe its distributions or model metrics as evidence of biological or clinical validity. clinical_use=false.
