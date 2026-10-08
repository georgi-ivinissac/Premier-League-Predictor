# Results features verification: steps 57–60

Validated October 8, 2026. Scope: [pre-match results feature contracts](../docs/result-features.md). Each milestone step is committed separately on `feature/historical-form-features`.

## Automated checks

The full suite passes **114 tests**, including **16 feature tests**. Feature tests cover chronological windows across seasons, independent venue windows, neutral/unknown venue handling, goal orientation and denominators, incomplete halftime coverage, missing and sparse histories, malformed forecast/window cutoffs, information and recording eligibility, later result corrections, excluded competitions/awards/playoffs/extra periods, subject-excluded opposition estimates, encounter weighting, and incomplete opposition coverage.

Target, same-day, and future outcomes never enter feature samples. Adding a later-known correction to a club or opponent's result leaves contemporary feature JSON unchanged. Explicit retrospective reconstruction can see currently available corrected historical scores and carries the corresponding warning flag.

## Retained-data samples

Using the existing canonical database, sample the first fixture in each 2023/24 top division dated on/after October 1, 2023. All five selected fixtures are dated October 1. Forecast at `2023-10-01T00:00:00Z`, with a five-match window and explicit retrospective mode. The inclusive history cutoff is September 30.

| Competition | Target fixture | Home regular goals/game | Away regular goals/game | Independent opposition coverage, both clubs |
| --- | --- | ---: | ---: | --- |
| Premier League | `match-2f765f385a046767db856626` | 1.2 | 1.4 | 100% |
| Bundesliga | `match-82f405bfb4154219daf16af9` | 1.2 | 1.6 | 100% |
| La Liga | `match-0e57430de02cc83da2f46170` | 2.4 | 1.0 | 100% |
| Ligue 1 | `match-240164bfd68148798b74ad7e` | 2.0 | 0.4 | 100% |
| Serie A | `match-17048401a02588a13dd00e5c` | 0.6 | 0.2 | 100% |

For all ten clubs, overall form and each separate venue block have five eligible matches. An assertion walked every block's fixture/result evidence, including all opponents, and checked that every played date precedes the forecast/target day and no evidence references the target fixture. A contemporary query for the historical Serie A target correctly fails because its retained source was not available at that 2023 information cutoff. Machine-readable local evidence is retained in ignored `data/output/results-feature-verification.json`.

Repeat the sample query:

```powershell
python -m backend.features --fixture match-2f765f385a046767db856626 --forecast-at 2023-10-01T00:00:00Z --window 5 --retrospective
```

## Limits

These are computed features, not forecasts or accuracy measurements. Default queries enforce known-information eligibility; explicit retrospective mode supports match-date reconstruction from the 2026 sources but does not establish their availability or original score revisions in 2023. All same-day results are excluded. Target kickoff instants and some neutral-site/halftime values remain unknown and flagged.

Opposition strength is an uncalibrated prior-results proxy at the target forecast cutoff. It excludes games against the subject and uses only the queried league; it does not invent cross-division strength for newly promoted clubs. Aggregate strength remains null if any recent encounter lacks independent opponent history. Model fitting, chronological splits, backtests, and the broader leakage audit remain subsequent milestones.
