# ADR-0008: Clean room: no code, texts or data from the products we studied

- Status: accepted
- Date: 2026-11-07

## Context
Open Company Facts rebuilds features that commercial filing and research platforms offer, and takes ideas from a regulation tracker. Those products are proprietary: one has no licence (all rights reserved), one forbids scraping, one restricts extraction in its terms.

## Decision
Open Company Facts is independent of all of them. Features are rebuilt from public descriptions and our own specs. No code, copy, assets, per-company classifications or API outputs are copied. We use only publicly documented facts, for example which official regulator endpoints exist, and openly licensed standards such as OICS (CC BY 4.0, ADR-0010).

## Consequences
Every label and component is written fresh. The research notes stay in the maintainers' planning folder, which is not part of the release.
