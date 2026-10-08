# Milestone 2 verification: steps 46–56

Validated locally on October 7, 2026 (UTC runs dated October 8). Branch: `feature/standings-and-validation`. Scope: [validation, storage, historical queries, and standings](../docs/historical-standings.md). This completes query contracts and their acceptance checks; prediction implementation starts at step 57.

## Checks and evidence

`python -m unittest discover -s tests` passes **98 tests**. The suite covers text/CSV parsing and annotated scores, explicit aliases and distinct identities, historical division changes, exclusive registration/loan/manager boundaries, DST ambiguity/gaps and date-only precision, fixture postponements, correction eligibility, canonical rollback, malformed/nonfinite quarantine records, storage collisions, and competition-specific ranking.

Standings tests cover configurable points, Premier League shared/decisive positions, Germany's aggregate direct score rather than direct points, incomplete direct-leg policies, France's direct criteria and missing fair play, Spanish subgroup restarts, Italy's final playoff requirement, dated sanction/appeal deltas, missing rules, separate score periods, legacy statistics, and deterministic snapshot/export paths.

The retained raw files replayed offline into `data/derived/imports/runs/20261008T043525412257Z`. Canonical converter `canonical-v2` reparsed and validated **92,632 matches**, accepted all of them, quarantined **0**, and created **0 new entity revisions** against the existing canonical database. The attempt's validation and quarantine reports are retained under:

```text
data/output/canonical/20261008T043525412257Z/20261008T043829482627Z/
```

The importer subsequently replayed the same 92,632 records with published import reports under `data/output/imports/20261008T044238773385Z/`; its staged inputs live in the corresponding `data/derived/imports/runs/` directory. Earlier import runs remain retained. Final promotion again accepted all 92,632 matches with zero quarantine and zero new revisions; its reports are under `data/output/canonical/20261008T044238773385Z/20261008T044633508979Z/`.

`python -m backend.verify_milestone2 --adjustments config/standings-adjustments.json` imports the reviewed Premier League events and repeats the real-data checks. A subsequent verification without the import flag also passed. Machine-readable evidence is in `data/output/milestone2-verification.json`; reproducible JSON tables and published CSVs are saved separately.

| Competition, 2023/24 | Inclusive cutoff | League matches | Clubs | Computed leader | Computed points |
| --- | --- | ---: | ---: | --- | ---: |
| Premier League | 2024-05-20 | 380 | 20 | Manchester City | 91 |
| Bundesliga | 2024-05-20 | 306 | 18 | Bayer Leverkusen | 90 |
| La Liga | 2024-05-27 | 380 | 20 | Real Madrid | 95 |
| Ligue 1 | 2024-05-20 | 306 | 18 | Paris Saint-Germain | 76 |
| Serie A | 2024-06-03 | 380 | 20 | Internazionale | 94 |

These are computed from retained canonical results with dated rules, not independent full-table audits for every league. All tables have complete two-leg schedules. Serie A includes a postponed match actually played on June 2; a May 27 cutoff correctly remains incomplete.

All 20 Premier League positions and points were checked against the [official handbook's historical 2023/24 table, PDF page 401](https://resources.premierleague.pulselive.com/premierleague/document/2025/07/24/99839920-d274-42aa-a2ac-e5612b4f6c61/PL_Handbook_25-26_Digital_24.07.pdf). Everton finishes 15th on 40 points after a net eight-point deduction; Nottingham Forest finishes 17th on 32 after four deducted points. The reference fixture and dated sanction declarations are source-controlled for repeat verification.

| Leicester historical query | Returned competition | Coverage flags |
| --- | --- | --- |
| 2009-04-25 | League One | Observed membership boundaries; squad and manager unavailable |
| 2023-05-01 | Premier League | Observed membership boundaries; squad and manager unavailable |
| 2024-05-01 | Championship | Observed membership boundaries; squad and manager unavailable |

The Premier League query through September 1, 2023 returns **30 matches retrospectively**. Adding `known_at=2023-09-01T23:59:59Z` returns **0** and an explicit availability flag because the retained evidence was observed in 2026. Synthetic correction tests independently establish that eligible earlier revisions of matches, memberships, squads, managers, and standings remain stable when later information arrives.

The real database has **92,632 fixtures**, **92,632 results**, **4,730 observed club memberships**, **0 players**, and **0 managers**. Its foreign-key check returned no violations. Loan and manager behavior is verified with synthetic records rather than fabricated imported personnel.

## Remaining coverage limitations

Shipped rule profiles are explicitly limited to audited 2023/24 competitions. EFL, Serie B, and other historical seasons return missing-rule flags and null points/ranks until dated profiles are supplied. Sanction coverage is audited for the supplied Premier League final table; other league tables flag unverified point adjustments. Unknown fair-play values, unresolved playoffs/lots, observed membership boundaries, and missing historical personnel remain visible. Premier League qualification boundaries depend on season/cup outcomes and can be supplied explicitly.

These gaps are data/evidence limitations exposed by the implemented milestone, not claims that every historical official table or squad is already available. See [provider requirements](../docs/provider-audit.md) and [rule scope](../docs/historical-standings.md).
