# Milestones 5 and 6 verification

Validated October 9, 2026 from retained canonical results. This is explicit
retrospective reconstruction; original historical publication availability is unproven.
Contracts and limits: [tactical analytics](../docs/tactical-analytics.md).

## Chronological experiment

Training precedes 2023-10-01. Validation ends before 2024-01-01.
Reserved final test ends before 2024-06-01. Models freeze on train data;
the calibrated goal candidate reserves a chronological inner calibration holdout.
Selection uses validation log loss, then Brier, then stable candidate name.
Repeated validation, feature ablations, and selected test forecasts match exactly.

| League | Train | Validation | Test | Selected | Validation log loss | Test log loss | Test Brier |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| eng-premier-league | 447 | 129 | 184 | calibrated_goals | 1.000898 | 0.994539 | 0.592500 |
| ger-bundesliga | 358 | 91 | 163 | poisson | 0.984834 | 1.063966 | 0.641401 |
| esp-la-liga | 454 | 106 | 200 | poisson | 0.979136 | 0.975443 | 0.580122 |
| fra-ligue-one | 437 | 96 | 153 | logistic | 0.972029 | 1.126279 | 0.681548 |
| ita-serie-a | 443 | 117 | 199 | poisson | 0.990945 | 1.040081 | 0.629942 |

## Validation model comparisons

| League | Frequency | Poisson | Logistic | Gradient boosting | Calibrated goals |
| --- | ---: | ---: | ---: | ---: | ---: |
| eng-premier-league | 1.025382 | 1.021276 | 1.053932 | 1.147339 | 1.000898 |
| ger-bundesliga | 1.046594 | 0.984834 | 1.070118 | 1.140190 | 1.018544 |
| esp-la-liga | 1.092716 | 0.979136 | 1.037203 | 1.085840 | 1.022856 |
| fra-ligue-one | 1.068888 | 1.022559 | 0.972029 | 1.107341 | 1.020614 |
| ita-serie-a | 1.067517 | 0.990945 | 1.065010 | 1.156350 | 1.035537 |

## Reserved test baseline comparisons

| League | Selected log loss | Frequency log loss | Poisson log loss |
| --- | ---: | ---: | ---: |
| eng-premier-league | 0.994539 | 1.073904 | 0.966704 |
| ger-bundesliga | 1.063966 | 1.099991 | 1.063966 |
| esp-la-liga | 0.975443 | 1.072757 | 0.975443 |
| fra-ligue-one | 1.126279 | 1.089007 | 1.052332 |
| ita-serie-a | 1.040081 | 1.101026 | 1.040081 |

Final test results never change validation selection. A selected model may perform
worse than a baseline on this held-out period; France is an observed example.

## Measured feature contributions

Paired validation log-loss deltas against results-only logistic regression.
Negative values favor added features. The same fixtures are used for every variant.

| League | Tactical delta | Rating delta | Condition delta | All groups delta | Tactical / rating supported fixtures |
| --- | ---: | ---: | ---: | ---: | --- |
| eng-premier-league | 0.000000 | 0.000000 | 0.045562 | 0.045562 | 0 / 0 |
| ger-bundesliga | 0.000000 | 0.000000 | 0.046651 | 0.046651 | 0 / 0 |
| esp-la-liga | 0.000000 | 0.000000 | 0.004184 | 0.004184 | 0 / 0 |
| fra-ligue-one | 0.000000 | 0.000000 | -0.014553 | -0.014553 | 0 / 0 |
| ita-serie-a | 0.000000 | 0.000000 | 0.023302 | 0.023302 | 0 / 0 |

Total: **539 validation fixtures and 899 reserved test fixtures**.
Real tactical and rating coverage is absent; zero deltas do not establish their usefulness.
Condition deltas measure the available subset, mainly imported rest/congestion history.
Weather, pitch, travel and supported personnel inputs require reviewed exports.
Cup, continental, friendly and lower-division contexts have synthetic boundary tests;
their real predictive accuracy remains unmeasured where provider coverage is missing.
These frozen comparisons differ from the earlier daily-refit baseline experiment.

## Audit artifacts

The full suite passes **218 tests**. Additional retained-data CLI checks reproduce
a 20-club Premier League standings report, a 76-match club condition group, and
an explicit unavailable rating-history report. No evaluation targets are skipped.

Ignored `data/derived/context/evaluation.json` retains full metrics, calibration bins,
rolling performance, descriptive drift, segmented sample counts, paired delta intervals,
original feature snapshots and selected test forecasts. The registry stores all five
artifact types with exact dataset rows, split boundaries, source hashes and fitted models.
Test data never selects or tunes the chosen model. Test forecast replay also verifies
registered model artifact serialization. Lifecycle tests cover immutable originals,
revisions, idempotent settlement and result corrections.

- eng-premier-league: evaluation SHA-256 `f04b7a492e154639e6cc5d071d0d1e2878bd9309fd6193530fcf0305b4b50841`; dataset `evaluation-85aaf4c63c0b848ef235a0a5`; selected registry model `model-0b9ce9bbd776a49cb954f136`.
- ger-bundesliga: evaluation SHA-256 `b07255183270d0a88dc9fd8e2798d1405a0f7527a9c525605c7cb5a5c1f13bab`; dataset `evaluation-d061beb47413a99e928448be`; selected registry model `model-238a7eecf41e88de246823f1`.
- esp-la-liga: evaluation SHA-256 `913d0b27cf4443767232ac45e49757c381896656829a9694b767540f5df78737`; dataset `evaluation-2cf2052ff5832e8d7abdf106`; selected registry model `model-ae6dc5c8edbdae800073f1da`.
- fra-ligue-one: evaluation SHA-256 `63366773e169d81eccf23453f94292635679d0505cdbe1fdbd39dd25b11c9f38`; dataset `evaluation-2f8a45835c55f90cd9bf21fb`; selected registry model `model-461f263188d3d09464ac8f40`.
- ita-serie-a: evaluation SHA-256 `6cc238abd3d98a1fa7eaa5733cde4f10386d5598f548774540983d4c424914f2`; dataset `evaluation-c550120e4e843f1b36f91c5e`; selected registry model `model-8dea54e5bb71e3a47a728517`.
