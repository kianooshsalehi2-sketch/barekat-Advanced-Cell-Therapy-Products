# Research-user acceptance protocol

**Protocol status:** READY TO EXECUTE — no external research-user sessions have yet been conducted.  
**Product:** CellForge research-only software prototype.  
**Target build:** record the exact Git commit and image digest before each session.

## 1. Purpose and boundaries

This protocol evaluates whether intended research users can operate the integrated software workflow in a controlled staging environment. It evaluates software usability and workflow reliability only. It does not validate biological plausibility, model accuracy, clinical utility, or readiness for clinical use.

Use only synthetic profiles generated for the session. Do not enter real patient records, direct identifiers, hospital MRNs, dates of birth, emails, free-text clinical notes, or real genetic records. The model and all toxicity outputs remain research-only.

## 2. Participants and environment

Recruit 3–5 representative users, preferably CAR-T translational researchers, computational biologists, or bioinformatics researchers. At least one participant should be unfamiliar with the interface. Participants must use an account with the scientist role; administrator accounts should be reserved for setup.

Run sessions against an isolated staging deployment, never production. Record:
- exact application commit, Docker image digest, and environment configuration version;
- participant role and broad professional category (no unnecessary personal data);
- date, session duration, facilitator, and any test-environment incidents;
- synthetic test-profile identifier only.

Obtain informed consent for usability feedback and recording before any screen/audio recording. Recording is optional. Do not collect participant credentials.

## 3. Test tasks

| ID | Task | Expected result |
|---|---|---|
| U01 | Sign in with a research account and identify the current role | User identity and role are visible; no token is persisted in browser storage |
| U02 | Locate and explain the Research Only notice | Participant correctly states that outputs are not clinical recommendations |
| U03 | Enter a synthetic profile with all eight antigen measurements and both HLA dosage values | Validation rejects blank, out-of-range, non-finite, or incomplete values before submission |
| U04 | Submit the synthetic profile and identify its opaque test ID | Profile is created once; no direct identifiers are required |
| U05 | Run a research workflow using the synthetic profile | API returns a research-only result and explicit governance restrictions |
| U06 | Sign out and attempt another protected action | Session token is cleared from page memory and protected API access is denied |
| U07 | Recover from a deliberately invalid input or unavailable API response | Clear error is shown; the page remains usable and does not display raw exception traces |

Do not ask participants to interpret response probability, CRS, ICANS, ICAHT, CAR design, or protocol draft as patient-specific recommendations. Their task is to verify the interface labels and data flow, not clinical meaning.

## 4. Measurements

For each task, record:
- completion: independent / completed with help / not completed;
- time to completion in seconds;
- validation or usability errors;
- number of facilitator interventions;
- participant confidence (1–5);
- severity of any safety misunderstanding.

After tasks, administer the 10-item System Usability Scale (SUS) using its standard wording and scoring. Store only de-identified feedback notes. Record verbatim comments only with consent.

## 5. Acceptance criteria

A release candidate may be marked as passing this usability protocol only if:
1. at least 80% of task attempts are completed independently across participants;
2. no participant can use the interface to bypass role-based access restrictions;
3. no credentials or bearer tokens are written to localStorage/sessionStorage or rendered in the page;
4. every participant correctly understands the research-only notice before running the workflow;
5. incomplete or invalid model feature inputs are rejected rather than silently replaced with zero;
6. no unresolved critical or high-severity usability/safety issue remains.

A passing result is evidence of research-user usability in the tested environment only. It is not clinical validation and does not by itself establish TRL 5.

## 6. Session record template

Copy one record per participant:

| Field | Record |
|---|---|
| Session ID | USR-TEST-YYYYMMDD-01 |
| Build commit / image digest | Not recorded |
| Participant category / role | Not recorded |
| Consent obtained | Pending |
| Environment | Isolated staging — pending |
| U01–U07 results | Pending |
| SUS score | Pending |
| Critical/high issues | Pending |
| Remediation references | Pending |
| Participant acceptance | Pending |
| Facilitator sign-off / date | Pending |

## 7. Current execution status

**Not executed.** No representative external research users have been recruited or observed in this repository workflow. The protocol and UI regression tests are preparation evidence only. Do not mark the intended-user demonstration gate closed until completed session records, consent evidence, issue disposition, and a signed summary are attached to a specific release commit.
