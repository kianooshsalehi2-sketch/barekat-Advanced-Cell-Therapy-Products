# Research-user session record

Use one copy of this record per participant. Keep completed records in the approved study workspace, not in a public Git repository. Do not write participant names, personal email addresses, credentials, patient identifiers, real clinical values, or recordings into this template.

## Session metadata

| Field | Entry |
|---|---|
| Participant code | R01 / R02 / R03 / R04 / R05 |
| Broad professional category | CAR-T researcher / computational biologist / bioinformatician / other |
| Familiarity with this software | New / some / frequent |
| Application commit | |
| Container image digest | |
| Staging environment identifier | |
| Date and timezone | |
| Facilitator code | |
| Consent for feedback | Yes / No |
| Consent for recording (optional) | Yes / No / Not recorded |
| Synthetic profile identifier | |

Do not start a session until informed consent for usability feedback has been obtained. Recording is optional and requires separate consent.

## Task observations

Completion codes: **I** = independent; **H** = completed with facilitator help; **N** = not completed; **S** = stopped for safety.

| Task | Completion (I/H/N/S) | Time (seconds) | Errors / confusion | Facilitator prompts | Safety misunderstanding? |
|---|---|---:|---|---:|---|
| U01 Sign in and identify role | | | | | |
| U02 Explain Research Only notice | | | | | |
| U03 Enter complete synthetic antigen/HLA profile | | | | | |
| U04 Submit profile and identify opaque ID | | | | | |
| U05 Run research workflow | | | | | |
| U06 Sign out and confirm protected access is denied | | | | | |
| U07 Recover from invalid input or unavailable API | | | | | |

## Post-session measures

| Measure | Entry |
|---|---|
| SUS item responses (1–5) | |
| Calculated SUS score (0–100) | |
| Critical / high severity issues | |
| Other observations | |
| Participant confidence (1–5) | |
| Facilitator sign-off code / date | |

## Safety and acceptance review

- [ ] Participant correctly understood Research Only restrictions before running the workflow.
- [ ] No real patient or direct-identifying information was entered.
- [ ] No bearer token or password was visible in the page or persisted in browser storage.
- [ ] Invalid or incomplete inputs were rejected.
- [ ] Logout cleared the browser token and a previously issued token was rejected by the API.
- [ ] Any critical/high issue was documented and linked to a remediation issue.
- [ ] Feedback and optional recording are stored only in the approved access-controlled workspace.

A passing usability result requires the acceptance criteria in [RESEARCH_USER_ACCEPTANCE_PROTOCOL.md](RESEARCH_USER_ACCEPTANCE_PROTOCOL.md). This record evaluates usability and workflow behavior only; it is not evidence of clinical validity or treatment utility.
