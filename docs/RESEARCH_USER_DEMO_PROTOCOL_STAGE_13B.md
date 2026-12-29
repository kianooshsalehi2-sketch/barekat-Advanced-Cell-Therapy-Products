# CellForge — Stage 13B: Real Research-User Demonstration Protocol

## Status and scope

**Status: READY TO SCHEDULE; HUMAN SESSION NOT YET EXECUTED.** This document prepares a supervised research-user evaluation. It does not claim that a real-user demonstration, consent, feedback, or sign-off has occurred.

This is a research software usability/workflow demonstration only. CellForge outputs must not be used for patient care, treatment selection, clinical risk prediction, or clinical decisions. Use synthetic profiles and synthetic results only. Do not enter PHI, identifiable participant information, patient records, or unpublished sensitive data.

## Required participants

- At least 2 research users independent of the development team (preferably CAR-T / cellular therapy researchers or research informatics users).
- A facilitator who is not the participant's direct supervisor where practical.
- A note-taker; record screen/audio only with explicit separate consent.
- Product engineer available to observe technical failures but not guide task completion.

Participant eligibility and affiliation should be recorded using non-identifying codes (RU-01, RU-02). Avoid collecting unnecessary personal information.

## Session setup checklist

- [ ] Use isolated staging environment; verify deployed commit SHA and build/version.
- [ ] Confirm the dashboard-only unauthenticated state and isolated network access; no user accounts are provisioned.
- [ ] Confirm only synthetic demo data is loaded; inspect workspace for PHI.
- [ ] Verify readiness/health checks, model load, and inference before participant arrives.
- [ ] Prepare reset/cleanup procedure and failure fallback.
- [ ] Provide participant information and obtain informed consent before tasks.
- [ ] Explain research-only boundary and prohibit clinical interpretation.
- [ ] Obtain separate opt-in before any recording.

## Session script (45–60 minutes)

1. **Introduction (5 min):** explain purpose is to assess workflow usability, not scientific or clinical validity; state that the user may stop at any time.
2. **Unaided walkthrough (5 min):** ask participant to describe what they believe the product does from the landing page. Do not coach.
3. **Task A — Access and orientation (5 min):** open the research dashboard in the isolated demo environment, locate the workspace and identify the research-only notice.
4. **Task B — Synthetic profile (10 min):** open the provided synthetic CAR-T research profile; identify inputs, missingness, and data provenance indicators.
5. **Task C — Research plan workflow (10 min):** run the documented synthetic CARv2 research workflow; identify version, output range, and limitations displayed.
6. **Task D — Evidence and export (5 min):** locate run ID, model/version, provenance, and sanitized evidence artifact.
7. **Task E — Recovery (5 min):** facilitator introduces a pre-approved benign interruption (e.g. browser refresh); participant resumes and explains expected behavior. Do not induce destructive faults.
8. **Feedback (10 min):** usability, trust cues, confusing labels, workflow gaps, and whether research-only boundaries are clear.

## Measurements

Capture per task: completion (yes/no), elapsed time, assistance level (none/minimal/major), observed error, severity, participant comment paraphrase, and facilitator notes. Use task codes and participant pseudonyms only.

Usability acceptance criteria (provisional; not a clinical validation threshold):
- 2/2 participants complete access/orientation and identify the research-only boundary without assistance.
- At least 1/2 participants complete the synthetic workflow and locate model version + run ID without major assistance; any failure is tracked as a blocker.
- Both participants correctly state that outputs are not clinical recommendations.
- No PHI is entered, no unexpected access is granted, and no data persists after cleanup.
- All issues are logged with severity, owner, disposition, and retest evidence. Do not claim acceptance if critical/high-severity issues remain.

## Evidence record (sanitize)

For each session record:
- Session ID (e.g. DEMO-2026-001), date/time with timezone, facilitator code, participant code and relevant role category (no names).
- Environment URL only if non-sensitive; deployed commit SHA; app/model versions.
- Tasks attempted/completed, duration, assistance, issue IDs.
- Artifact/run IDs and SHA-256 checksums for sanitized evidence.
- Consent status (yes/no), recording consent separately (yes/no); do not store signed forms in this repository.
- Feedback summary, action items, participant approval/sign-off status.

Store raw consent records and any recordings in a restricted approved location, not GitHub. Repository evidence must be sanitized and access reviewed.

## Feedback rubric (1–5)

Rate clarity of purpose, ease of navigation, input comprehensibility, output interpretation, provenance visibility, limitation notice clarity, recovery, and overall usefulness for research workflow. Include a free-text “what would prevent use?” response. Ratings are usability feedback only.

## Invite text (draft)

Subject: Invitation to evaluate CellForge research workflow (synthetic-data demo)

We are inviting research users to participate in a 45–60 minute supervised usability walkthrough of CellForge, a research software prototype for CAR-T-related workflows. The session uses synthetic data only and is intended to assess workflow clarity and usability—not clinical validity or treatment decisions. Participation is voluntary; you may stop at any time. We will not ask you to provide patient information. With your permission, we will capture de-identified task observations and feedback. Any recording requires separate opt-in. Please let us know if you are interested and your research role/experience relevant to cellular therapy or research informatics.

## Closeout / sign-off

- [ ] Session conducted with at least two independent research users.
- [ ] Sanitized task observations and evidence attached to controlled evidence location.
- [ ] Findings prioritized; critical/high issues resolved or demonstration explicitly marked failed.
- [ ] Retest performed where fixes were made.
- [ ] Research-user feedback and voluntary sign-off recorded (participant code only).
- [ ] Facilitator and technical observer sign-off recorded.
- [ ] Stage 13 demo report updated with evidence links, checksums, and limitations.

**Current gate:** This protocol cannot be marked complete until human sessions have actually occurred and verifiable sanitized evidence is recorded. Automated CI or synthetic end-to-end testing is not a substitute.
