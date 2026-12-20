# ADR-0004: No automated retrieval from the Unternehmensregister

- Status: accepted
- Date: 2026-11-07

## Context
German annual financial reports are published in the Unternehmensregister / Bundesanzeiger. Retrieval of accounting documents requires solving a CAPTCHA; there is no official API or bulk access; the terms (§ 7(3)) forbid using register data to build a parallel register.

## Decision
Open Company Facts never automates the Unternehmensregister or Bundesanzeiger and never bypasses CAPTCHAs or bot protection. German coverage comes from issuers' own websites (ADR-0005) and, from July 2027, ESAP.

## Consequences
German coverage depends on what issuers publish (mostly PDF, rarely ESEF); some companies stay uncovered. An official data agreement with the Bundesanzeiger Verlag can be added later as a source plugin.
